from datetime import datetime

from flask import Blueprint, render_template, request, redirect, url_for, flash, current_app

from ..extensions import db
from ..models import Booking
from ..decorators import admin_required
from ..sms import send_sms
from ..payments import expire_unpaid_bookings
from ..audit import log
from ..models import AuditLog

bp = Blueprint("admin", __name__, url_prefix="/admin")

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
        hours = current_app.config["PAYMENT_HOLD_HOURS"]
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