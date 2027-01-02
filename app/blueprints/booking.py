from datetime import datetime, date, timedelta
from flask import Blueprint, render_template, request, redirect, url_for, current_app, flash, abort 
from flask_login import login_required, current_user
from ..extensions import db
from ..models import Hall, Booking
from ..utils import add_months, qr_svg 
import stripe
# Needed to catch Stripe's errors.

from ..payments import (expire_unpaid_bookings, create_checkout, payment_succeeded,
                        confirm_deposit, confirm_balance, apply_reschedule,
                        refund_for, refund_deposit)
# Brackets let a long import continue on the next line.
from ..sms import send_sms
from ..audit import log
from ..settings import rules

from ..booking_rules import time_rule_errors

bp = Blueprint("booking", __name__)

@bp.route("/halls/<int:hall_id>/book", methods=["GET", "POST"])
@login_required
def book_hall(hall_id):
  if not current_user.phone_verified:
      flash("Please verify your phone number before booking.")
      return redirect(url_for("auth.verify"))
  cfg = rules()
  hall = db.get_or_404(Hall, hall_id)
  if not hall.is_active:
      abort(404)
      # maybe someone can type the URL of a hall that is hidden so we must hide it.
  if request.method == "POST":
         form = request.form
         errors = []
         for field, label in [("name", "Full name"), ("phone", "Phone number"),
                              ("event_date", "Event date"), ("start_time", "Start time"),
                              ("end_time", "End time"), ("guests", "Number of guests"),
                              ("meal", "Meal option")]:
             if not form.get(field, "").strip():
                 errors.append(f"{label} is required.")
         guests = 0
         if form.get("guests", "").strip():
             if not form["guests"].isdigit():
                 errors.append("Number of guests must be a whole number.")
             else:
                 guests = int(form["guests"])
                 if guests < hall.min_guests or guests > hall.capacity:
                     errors.append(f"{hall.name} takes {hall.min_guests} to {hall.capacity} guests.")
 
         meal = form.get("meal", "")
         if meal and meal not in hall.prices:
             errors.append("Please choose a valid meal option.")
 
         start_at = end_at = None
 
         if form.get("event_date") and form.get("start_time") and form.get("end_time"):
             try:
 
                 start_at = datetime.strptime(f'{form["event_date"]} {form["start_time"]}', "%Y-%m-%d %H:%M")
 
                 end_at = datetime.strptime(f'{form["event_date"]} {form["end_time"]}', "%Y-%m-%d %H:%M")
                 if end_at <= start_at:
                     end_at += timedelta(days=1)
             except ValueError:
                 errors.append("Please enter a valid date and times.")
 
         #NEW: booking rules, checked only if the date and times were valid ---
         if start_at and end_at:
             errors += time_rule_errors(hall, start_at, end_at, cfg)
 
             # Rule BR-03: an event lasts at least 2 hours.
             if end_at - start_at < timedelta(hours=cfg["MIN_EVENT_HOURS"]):
                 # Subtracting two datetimes gives a timedelta (a length of time), which we can compare.
                 errors.append(f"Events must last at least {cfg['MIN_EVENT_HOURS']} hours.")
 
             # Rule BR-04: book at least 10 days and at most 7 months before the event.
             today = date.today()
             if start_at.date() < today + timedelta(days=cfg["MIN_DAYS_AHEAD"]):
                 errors.append("Bookings must be made at least 10 days before the event.")
             if start_at.date() > add_months(today, cfg["MAX_MONTHS_AHEAD"]):
                 errors.append("Bookings can be made up to 7 months ahead.")
 
             # Rule BR-01: at least 5 hours between two events in the same hall.
             gap = timedelta(hours=cfg ["GAP_HOURS"])
             clash = db.session.scalar(
                 db.select(Booking).where(
                     Booking.hall_id == hall.id,
                     # Same hall...
                     Booking.status.not_in(["Expired", "Rejected", "Cancelled"]),
                     Booking.start_at < end_at + gap,
                     Booking.end_at > start_at - gap,
                 )
             )
             if clash:
                 errors.append(
                     f"This time is too close to another event "
                     f"({clash.start_at:%d %b, %I:%M %p} – {clash.end_at:%I:%M %p}). "
                     f"Halls need 5 hours between events."
                 )
         if errors:
             return render_template("book.html", hall=hall, errors=errors, form=form)
 
         price_per_seat_sen = hall.prices[meal] * 100
         total_sen = price_per_seat_sen * guests
         deposit_sen = round(total_sen * cfg["DEPOSIT_RATE"])
         balance_sen = total_sen - deposit_sen
 
         booking = Booking(
             hall_id=hall.id,
             user_id=current_user.id,
             customer_name=form["name"].strip(),
             phone=form["phone"].strip(),
             event_type=form["event_type"],
             start_at=start_at,
             end_at=end_at,
             guests=guests,
             meal=meal,
             price_per_seat_sen=price_per_seat_sen,
             total_sen=total_sen,
             deposit_sen=deposit_sen,
             balance_sen=balance_sen,
         )
         db.session.add(booking)
         db.session.flush()
         booking.reference = f"HB-{booking.created_at.year}-{booking.id:05d}"
         log("Booking created", booking, f"{booking.guests} guests, total {booking.total_sen / 100:,.2f}")
         db.session.commit()
 
         return redirect(url_for("booking.booking_summary", reference=booking.reference))
  form = {"name": current_user.full_name, "phone": current_user.phone}
  return render_template("book.html", hall=hall, errors=[], form=form)


@bp.route("/bookings/<reference>")
@login_required
def booking_summary(reference):
    expire_unpaid_bookings()
    # Update statuses first, so the page never shows an out-of-date "Approved".
    booking = db.first_or_404(db.select(Booking).filter_by(reference=reference))
    if booking.user_id != current_user.id and not current_user.is_admin:
        abort(404)
    deadline = booking.payment_deadline(rules()["PAYMENT_HOLD_HOURS"])
    # The "pay before" time shown on the page (None if not approved yet).
    return render_template("booking_summary.html", booking=booking, deadline=deadline)


def get_own_booking(reference):
    # A helper (not a page): finds the booking and makes sure it belongs to the signed-in customer.
    # Used by both payment routes, so the check is written only once.
    booking = db.first_or_404(db.select(Booking).filter_by(reference=reference))
    if booking.user_id != current_user.id:
        abort(404)
    return booking


@bp.route("/bookings/<reference>/pay", methods=["POST"])
@login_required
def pay_deposit(reference):
    expire_unpaid_bookings()
    booking = get_own_booking(reference)

    if booking.status != "Approved":
        # Only approved bookings can be paid: not Pending, not Expired, not already Confirmed.
        flash(f"This booking can't be paid now. Its status is {booking.status}.")
        return redirect(url_for("booking.booking_summary", reference=reference))

    checkout_url = create_checkout(booking)
    return redirect(checkout_url, code=303)
    # Sends the customer to Stripe's page. 303 = "go there with GET", which Stripe expects after a POST.


@bp.route("/bookings/<reference>/paid")
@login_required
def payment_success(reference):
    # Where Stripe sends the customer back after paying.
    booking = get_own_booking(reference)
    session_id = request.args.get("session_id", "")

    if booking.status == "Confirmed":
        # Already confirmed (e.g. they refreshed the page): just show the booking.
        return redirect(url_for("booking.booking_summary", reference=reference))

    if session_id and session_id == booking.stripe_session_id and payment_succeeded(session_id):
        confirm_deposit(booking)
        # The shared function does the status, the time and the SMS.
        flash("Deposit received. Your booking is confirmed!")
    else:
        flash("We couldn't confirm your payment yet. If you paid, please contact us.")

    return redirect(url_for("booking.booking_summary", reference=reference))

@bp.route("/my-bookings") 
@login_required
def my_bookings():
    expire_unpaid_bookings()
    bookings = db.session.scalars(
        db.select(Booking)
        .filter_by(user_id=current_user.id)
        .order_by(Booking.start_at.desc())
    ).all()
    return render_template("my_bookings.html", bookings=bookings)

CANCELLABLE = ("Pending", "Approved", "Confirmed")

@bp.route("/bookings/<reference>/cancel", methods=["GET", "POST"])
@login_required
def cancel_booking(reference):
    expire_unpaid_bookings()
    booking = get_own_booking(reference)
    if booking.balance_paid_at:
        flash("This booking is paid in full. Please contact the hall to cancel it.")
        return redirect(url_for("booking.booking_summary", reference=reference))

    if booking.status not in CANCELLABLE or booking.start_at <= datetime.now():
        flash("This booking can't be cancelled.")
        return redirect(url_for("booking.booking_summary", reference=reference))

        current_rules = rules()
        percent, refund_sen = refund_for(booking, current_rules["REFUND_RULES"])
    if request.method == "POST":
        if refund_sen > 0:
            try:
                booking.stripe_refund_id = refund_deposit(booking, refund_sen)
            except stripe.StripeError:
                flash("The refund could not be made right now, so the booking was NOT cancelled. Please try again later.")
                return redirect(url_for("booking.booking_summary", reference=reference))

        booking.status = "Cancelled"
        booking.cancelled_at = datetime.now()
        booking.refund_sen = refund_sen
        log("Booking cancelled", booking, f"Refund {refund_sen / 100:,.2f} ({percent}%)")
        db.session.commit()
        message = f"Your booking {booking.reference} at {booking.hall.name} is cancelled."
        if refund_sen > 0:
            message += f" A refund of RM {refund_sen / 100:,.2f} is on its way to your card."
        send_sms(booking.phone, message)

        flash("Your booking is cancelled.")
        return redirect(url_for("booking.booking_summary", reference=reference))
    return render_template("cancel_booking.html", booking=booking,
                           percent=percent, refund_sen=refund_sen, rules=current_rules)

@bp.route("/bookings/<reference>/receipt")
@login_required
def receipt(reference):
    booking = db.first_or_404(db.select(Booking).filter_by(reference=reference))
    if booking.user_id != current_user.id and not current_user.is_admin:
        abort(404)

    if booking.status != "Confirmed":
        # Only paid bookings get a receipt.
        flash("A receipt is available once the deposit is paid.")
        return redirect(url_for("booking.booking_summary", reference=reference))

    token = booking.ensure_checkin_token()
    db.session.commit()
    # Bookings confirmed BEFORE today have no code yet, so this gives them one now.

    checkin_url = url_for("admin.checkin", token=token, _external=True)
    return render_template("receipt.html", booking=booking,
                           qr=qr_svg(checkin_url), checkin_url=checkin_url)

@bp.route("/bookings/<reference>/pay-balance", methods=["POST"])
@login_required
def pay_balance(reference):
    booking = get_own_booking(reference)

    if not booking.can_pay_balance:
        # The one property from Part 1 holds every rule, so this check is a single line.
        flash("There's no balance to pay on this booking right now.")
        return redirect(url_for("booking.booking_summary", reference=reference))

    checkout_url = create_checkout(booking, kind="balance")
    return redirect(checkout_url, code=303)


@bp.route("/bookings/<reference>/balance-paid")
@login_required
def balance_paid(reference):
    booking = get_own_booking(reference)
    session_id = request.args.get("session_id", "")

    if booking.balance_paid_at is None:
        if session_id and session_id == booking.balance_session_id and payment_succeeded(session_id):
            confirm_balance(booking)
        else:
            flash("We couldn't confirm your payment yet. If you paid, please contact us.")
            return redirect(url_for("booking.booking_summary", reference=reference))

    flash("Balance received. Your booking is paid in full!")
    return redirect(url_for("booking.booking_summary", reference=reference))

MAX_RESCHEDULES = 1
# A customer can move a booking once online. More changes go through the hall.


@bp.route("/bookings/<reference>/reschedule", methods=["GET", "POST"])
@login_required
def reschedule_booking(reference):
    booking = get_own_booking(reference)
    cfg = rules()
    fee_sen = cfg["RESCHEDULE_FEE"] * 100
    # The setting is in RM. Stripe and our database use sen.

    if booking.status != "Confirmed" or booking.start_at <= datetime.now():
        flash("Only confirmed bookings that haven't started yet can be rescheduled.")
        return redirect(url_for("booking.booking_summary", reference=reference))

    if booking.reschedule_count >= MAX_RESCHEDULES:
        flash("This booking has already been rescheduled once. Please contact the hall to change it again.")
        return redirect(url_for("booking.booking_summary", reference=reference))

    if request.method == "POST":
        form = request.form
        errors = []
        start_at = end_at = None

        try:
            start_at = datetime.strptime(f'{form.get("event_date", "")} {form.get("start_time", "")}', "%Y-%m-%d %H:%M")
            end_at = datetime.strptime(f'{form.get("event_date", "")} {form.get("end_time", "")}', "%Y-%m-%d %H:%M")
            if end_at <= start_at:
                end_at += timedelta(days=1)
                # Ends after midnight, the same as in book_hall.
        except ValueError:
            errors.append("Please enter a valid date and times.")

        if start_at and end_at:
            errors += time_rule_errors(booking.hall, start_at, end_at, cfg, ignore_booking_id=booking.id)
            # The SAME rules as a new booking. It just doesn't clash with itself.

        if errors:
            return render_template("reschedule.html", booking=booking, fee_sen=fee_sen,
                                   errors=errors, form=form)

        booking.new_start_at = start_at
        booking.new_end_at = end_at
        booking.reschedule_fee_sen = fee_sen
        db.session.commit()
        # Held, NOT moved yet.

        if fee_sen == 0:
            # The owner made rescheduling free: move it now, no payment needed.
            if apply_reschedule(booking):
                flash("Your booking is moved to the new date.")
            else:
                flash("Sorry, that time was just taken. Your booking keeps its original date.")
            return redirect(url_for("booking.booking_summary", reference=reference))

        checkout_url = create_checkout(booking, kind="reschedule")
        return redirect(checkout_url, code=303)

    return render_template("reschedule.html", booking=booking, fee_sen=fee_sen, errors=[], form={})


@bp.route("/bookings/<reference>/reschedule-paid")
@login_required
def reschedule_paid(reference):
    # Where Stripe sends the customer back after paying the fee.
    booking = get_own_booking(reference)
    session_id = request.args.get("session_id", "")

    if booking.new_start_at is not None:
        if session_id and session_id == booking.reschedule_session_id and payment_succeeded(session_id):
            if apply_reschedule(booking):
                flash("Fee received. Your booking is moved to the new date.")
            else:
                flash("Sorry, that time was just taken while you paid. Your booking keeps its "
                      "original date and the fee will be refunded.")
        else:
            flash("We couldn't confirm your payment yet. If you paid, please contact us.")

    return redirect(url_for("booking.booking_summary", reference=reference))