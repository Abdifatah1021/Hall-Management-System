from datetime import datetime, timedelta
from flask import Blueprint, render_template, request, redirect, url_for, flash, current_app

from ..extensions import db
from ..models import Booking, Hall
from ..decorators import admin_required
from ..sms import send_sms
from ..payments import expire_unpaid_bookings
from ..audit import log
from ..settings import SETTINGS, rules, save_settings
from ..models import Setting
from ..models import AuditLog

bp = Blueprint("admin", __name__, url_prefix="/admin")
@bp.route("/")
# url_prefix is "/admin", so this page is /admin/
@admin_required
def dashboard():
    expire_unpaid_bookings()
    # Update statuses first, so the numbers are correct.

    now = datetime.now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    # .replace() makes a copy with some parts changed: today at 00:00.
    tomorrow_start = today_start + timedelta(days=1)
    month_start = today_start.replace(day=1)
    # The 1st of this month at 00:00.
    hold_hours = rules()["PAYMENT_HOLD_HOURS"]

    def count(status):
        # A small helper INSIDE the route: how many bookings have this status?
        return db.session.scalar(
            db.select(db.func.count(Booking.id)).filter_by(status=status)
            # db.func.count = SQL's COUNT(): the database counts. Faster than loading every booking.
        )

    deposits_month = db.session.scalar(
        db.select(db.func.coalesce(db.func.sum(Booking.deposit_sen), 0))
        # db.func.sum = SQL's SUM(): adds them up in the database.
        # coalesce(..., 0) = "if there's nothing to add up, give 0 instead of None".
        .where(Booking.deposit_paid_at >= month_start)
        # Only deposits paid since the 1st of this month.
    )
    refunds_month = db.session.scalar(
        db.select(db.func.coalesce(db.func.sum(Booking.refund_sen), 0))
        .where(Booking.cancelled_at >= month_start)
    )

    todays_events = db.session.scalars(
        db.select(Booking)
        .where(Booking.status == "Confirmed",
               Booking.start_at >= today_start,
               Booking.start_at < tomorrow_start)
               # From 00:00 today up to (but not including) 00:00 tomorrow = today.
        .order_by(Booking.start_at)
        # Earliest event first.
    ).all()

    pending = db.session.scalars(
        db.select(Booking).filter_by(status="Pending")
        .order_by(Booking.created_at).limit(5)
        # The 5 OLDEST requests: those customers have waited longest for an answer.
    ).all()

    awaiting_payment = db.session.scalars(
        db.select(Booking).filter_by(status="Approved")
        .order_by(Booking.approved_at).limit(5)
        # Approved longest ago = closest to their payment deadline.
    ).all()

    return render_template(
        "admin/dashboard.html",
        pending_count=count("Pending"),
        approved_count=count("Approved"),
        confirmed_count=count("Confirmed"),
        deposits_month=deposits_month,
        refunds_month=refunds_month,
        todays_events=todays_events,
        pending=pending,
        awaiting_payment=awaiting_payment,
        hold_hours=hold_hours,
        month_name=now.strftime("%B %Y"),
        # %B = the full month name: "December 2026".
    )

STATUSES = ["Pending", "Approved", "Confirmed", "Rejected", "Cancelled", "Expired"]

@bp.route("/bookings")
@admin_required
def bookings():
    expire_unpaid_bookings()
    status = request.args.get("status", "")

    query = db.select(Booking).order_by(Booking.created_at.desc())
    if status in STATUSES:
        query = query.filter_by(status=status)

    all_bookings = db.session.scalars(query).all()
    return render_template(
        "admin/bookings.html",
        bookings=all_bookings,
        statuses=STATUSES,
        current_status=status,
    )


@bp.route("/bookings/<int:booking_id>/<action>", methods=["POST"])
@admin_required
def decide(booking_id, action):
    booking = db.get_or_404(Booking, booking_id)

    if action not in ("approve", "reject"):
        flash("Unknown action.")
        return redirect(url_for("admin.bookings"))

    if booking.status != "Pending":
        flash(f"{booking.reference} is already {booking.status}.")
        return redirect(url_for("admin.bookings"))

    if action == "approve":
        booking.status = "Approved"
        booking.approved_at = datetime.now()
        hours = rules()["PAYMENT_HOLD_HOURS"]
        message = (f"Good news! Your booking {booking.reference} at {booking.hall.name} "
                   f"is approved. Pay the deposit within {hours} hours to confirm it.")
    else:
        booking.status = "Rejected"
        message = (f"Sorry, your booking {booking.reference} at {booking.hall.name} "
                   f"could not be approved. Please contact us or choose another date.")
    log(f"Booking {booking.status.lower()}", booking)
    # Becomes "Booking approved" or "Booking rejected". .lower() makes "Approved" into "approved".
    db.session.commit()
    send_sms(booking.phone, message)

    db.session.commit()
    send_sms(booking.phone, message)
    flash(f"{booking.reference} is now {booking.status}.")
    return redirect(url_for("admin.bookings", status=request.args.get("status", "")))

@bp.route("/cancellations")
@admin_required
def cancellations():
    cancelled = db.session.scalars(
        db.select(Booking)
        .filter_by(status="Cancelled")
        .order_by(Booking.cancelled_at.desc())
        # Most recently cancelled first.
    ).all()
    total_refunded = sum(b.refund_sen for b in cancelled)
    # Adds up every booking's refund_sen. sum(... for ... in ...) loops and adds in one line.
    return render_template("admin/cancellations.html",
                           bookings=cancelled, total_refunded=total_refunded)

@bp.route("/audit")
@admin_required
def audit():
    entries = db.session.scalars(
        db.select(AuditLog).order_by(AuditLog.created_at.desc()).limit(200)
        # .limit(200) = only the newest 200, so the page stays fast as the log grows.
    ).all()
    return render_template("admin/audit.html", entries=entries)

@bp.route("/checkin/<token>", methods=["GET", "POST"])
@admin_required
# Only staff (admins) can check people in. A customer who scans their own QR gets a 404.
def checkin(token):
    booking = db.first_or_404(db.select(Booking).filter_by(checkin_token=token))
    # A wrong or made-up code: 404.
    is_today = booking.start_at.date() == datetime.now().date()
    # True if the event is today, used to warn staff about the wrong day.

    if request.method == "POST":
        if booking.status != "Confirmed":
            # E.g. cancelled after the receipt was printed.
            flash(f"Can't check in: this booking is {booking.status}.")
        elif booking.checked_in_at:
            # Stops the same receipt being used twice.
            flash("Already checked in.")
        else:
            booking.checked_in_at = datetime.now()
            log("Checked in", booking)
            db.session.commit()
            flash(f"{booking.customer_name} is checked in.")
        return redirect(url_for("admin.checkin", token=token))

    return render_template("admin/checkin.html", booking=booking, is_today=is_today)

HALL_FIELDS = ["code", "name", "category", "min_guests", "capacity",
               "facilities", "price_full_meal", "price_snacks", "price_drinks"]

def read_hall_form(form, hall=None):
    errors = []
    data = {field: form.get(field, "").strip() for field in HALL_FIELDS}

    for field in ["code", "name", "category"]:
        if not data[field]:
            errors.append(f"{field.capitalize()} is required.")

    data["code"] = data["code"].upper()
    if data["code"]:
        existing = db.session.scalar(db.select(Hall).filter_by(code=data["code"]))
        if existing and existing is not hall:
            errors.append(f"Another hall already uses the code {data['code']}.")

    numbers = {
        "min_guests": "Minimum guests",
        "capacity": "Capacity",
        "price_full_meal": "Full meal price",
        "price_snacks": "Snacks price",
        "price_drinks": "Drinks only price",
    }
    for field, label in numbers.items():
        if not data[field].isdigit() or int(data[field]) == 0:
            errors.append(f"{label} must be a whole number above 0.")
        else:
            data[field] = int(data[field])

    if not errors and data["min_guests"] > data["capacity"]:
        errors.append("Minimum guests can't be more than the capacity.")

    facilities = [f.strip() for f in data["facilities"].split(",") if f.strip()]
    data["facilities_text"] = ",".join(facilities)
    del data["facilities"]
    return data, errors


@bp.route("/halls")
@admin_required
def halls():
    all_halls = db.session.scalars(db.select(Hall).order_by(Hall.code)).all()
    return render_template("admin/halls.html", halls=all_halls)


@bp.route("/halls/new", methods=["GET", "POST"])
@admin_required
def new_hall():
    if request.method == "POST":
        data, errors = read_hall_form(request.form)
        if errors:
            return render_template("admin/hall_form.html", hall=None, form=request.form, errors=errors)

        hall = Hall(**data)
        db.session.add(hall)
        db.session.flush()
        log("Hall created", details=f"{hall.code} {hall.name}")
        db.session.commit()
        flash(f"{hall.name} was added.")
        return redirect(url_for("admin.halls"))

    return render_template("admin/hall_form.html", hall=None, form={}, errors=[])


@bp.route("/halls/<int:hall_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_hall(hall_id):
    hall = db.get_or_404(Hall, hall_id)

    if request.method == "POST":
        data, errors = read_hall_form(request.form, hall=hall)
        if errors:
            return render_template("admin/hall_form.html", hall=hall, form=request.form, errors=errors)

        for field, value in data.items():
            setattr(hall, field, value)
        log("Hall updated", details=f"{hall.code} {hall.name}")
        db.session.commit()
        flash(f"{hall.name} was updated.")
        return redirect(url_for("admin.halls"))

    form = {
        "code": hall.code, "name": hall.name, "category": hall.category,
        "min_guests": hall.min_guests, "capacity": hall.capacity,
        "facilities": ", ".join(hall.facilities),
        "price_full_meal": hall.price_full_meal, "price_snacks": hall.price_snacks,
        "price_drinks": hall.price_drinks,
    }
    return render_template("admin/hall_form.html", hall=hall, form=form, errors=[])


@bp.route("/halls/<int:hall_id>/toggle", methods=["POST"])
@admin_required
def toggle_hall(hall_id):
    hall = db.get_or_404(Hall, hall_id)
    hall.is_active = not hall.is_active
    action = "Hall shown" if hall.is_active else "Hall hidden"
    log(action, details=f"{hall.code} {hall.name}")
    db.session.commit()
    flash(f"{hall.name} is now {'visible to customers' if hall.is_active else 'hidden from customers'}.")
    return redirect(url_for("admin.halls"))

@bp.route("/settings", methods=["GET", "POST"])
@admin_required
def settings():
    if request.method == "POST":
        if request.form.get("reset"):
            # The "Reset to defaults" button sends reset=yes.
            db.session.execute(db.delete(Setting))
            # Deletes every saved setting, so rules() falls back to config.py.
            log("Settings reset", details="Back to the default rules")
            db.session.commit()
            flash("Settings are back to the defaults.")
            return redirect(url_for("admin.settings"))

        errors = save_settings(request.form)
        if errors:
            return render_template("admin/settings.html", settings=SETTINGS,
                                   values=request.form, errors=errors)
            # values=request.form: the form comes back with what the admin typed.

        log("Settings changed", details=", ".join(f"{k}={request.form[k]}" for k in SETTINGS))
        # Records every value, e.g. "DEPOSIT_PERCENT=40, PAYMENT_HOLD_HOURS=24, ...".
        db.session.commit()
        flash("Settings saved. They apply to new bookings from now on.")
        return redirect(url_for("admin.settings"))

    return render_template("admin/settings.html", settings=SETTINGS, values=rules(), errors=[])
    # values=rules(): the form opens filled with the values in use right now.