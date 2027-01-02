from datetime import date, timedelta

from .extensions import db
from .models import Booking
from .utils import add_months
def find_clash(hall_id, start_at, end_at, gap_hours, ignore_booking_id=None):
    gap = timedelta(hours=gap_hours)
    query = db.select(Booking).where(
        Booking.hall_id == hall_id,
        Booking.status.not_in(["Expired", "Rejected", "Cancelled"]),
        Booking.start_at < end_at + gap,
        Booking.end_at > start_at - gap,
    )
    if ignore_booking_id is not None:
        query = query.where(Booking.id != ignore_booking_id)
    return db.session.scalar(query)


def time_rule_errors(hall, start_at, end_at, cfg, ignore_booking_id=None):
    # An empty list means the time is fine.
    errors = []

    if end_at - start_at < timedelta(hours=cfg["MIN_EVENT_HOURS"]):
        errors.append(f"Events must last at least {cfg['MIN_EVENT_HOURS']} hours.")

    today = date.today()
    if start_at.date() < today + timedelta(days=cfg["MIN_DAYS_AHEAD"]):
        errors.append(f"Bookings must be made at least {cfg['MIN_DAYS_AHEAD']} days before the event.")
    if start_at.date() > add_months(today, cfg["MAX_MONTHS_AHEAD"]):
        errors.append(f"Bookings can be made up to {cfg['MAX_MONTHS_AHEAD']} months ahead.")

    clash = find_clash(hall.id, start_at, end_at, cfg["GAP_HOURS"], ignore_booking_id)
    if clash:
        errors.append(
            f"This time is too close to another event "
            f"({clash.start_at:%d %b, %I:%M %p} – {clash.end_at:%I:%M %p}). "
            f"Halls need {cfg['GAP_HOURS']} hours between events."
        )

    return errors