from flask_login import current_user
from .extensions import db
from .models import AuditLog

def log(action, booking=None, details="", system=False):

    if system or not current_user.is_authenticated:
        actor_id = None
    else:
        actor_id = current_user.id

    entry = AuditLog(
        actor_id=actor_id,
        action=action,
        booking_id=booking.id if booking else None,
        details=details,
    )
    db.session.add(entry)