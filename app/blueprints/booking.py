from datetime import datetime, date, timedelta
from flask import Blueprint, render_template, request, redirect, url_for, current_app, flash, abort 
from flask_login import login_required, current_user
from ..extensions import db
from ..models import Hall, Booking
from ..utils import add_months

bp = Blueprint("booking", __name__)

@bp.route("/halls/<int:hall_id>/book", methods=["GET", "POST"])
@login_required
def book_hall(hall_id):
  if not current_user.phone_verified:
      flash("Please verify your phone number before booking.")
      return redirect(url_for("auth.verify"))
  cfg = current_app.config
  hall = db.get_or_404(Hall, hall_id)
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
 
             # Rule BR-03: an event lasts at least 2 hours.
             if end_at - start_at < timedelta(hours=cfg["MIN_EVENT_HOURS"]):
                 # Subtracting two datetimes gives a timedelta (a length of time), which we can compare.
                 errors.append("Events must last at least 2 hours.")
 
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
         db.session.commit()
 
         return redirect(url_for("booking.booking_summary", reference=booking.reference))
  form = {"name": current_user.full_name, "phone": current_user.phone}
  return render_template("book.html", hall=hall, errors=[], form=form)


@bp.route("/bookings/<reference>")
@login_required
def booking_summary(reference):
    booking = db.first_or_404(db.select(Booking).filter_by(reference=reference))
    if booking.user_id != current_user.id and not current_user.is_admin:
        abort(404)
    return render_template("booking_summary.html", booking=booking)

@bp.route("/my-bookings")
@login_required
def my_bookings():
    bookings = db.session.scalars(
        db.select(Booking)
        .filter_by(user_id=current_user.id)
        .order_by(Booking.start_at.desc())
    ).all()
    return render_template("my_bookings.html", bookings=bookings)
