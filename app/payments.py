from datetime import datetime, timedelta
import stripe
from flask import current_app, url_for

from .extensions import db
from .models import Booking


def expire_unpaid_bookings():
    hours = current_app.config["PAYMENT_HOLD_HOURS"]
    cutoff = datetime.now() - timedelta(hours=hours)

    overdue = db.session.scalars(
        db.select(Booking).where(
            Booking.status == "Approved",
            Booking.approved_at < cutoff,
        )
    ).all()

    for booking in overdue:
        booking.status = "Expired"

    if overdue:
        # saves only when there are changes, to avoid unnecessary database writes.
        db.session.commit()

def create_checkout(booking):
    stripe.api_key = current_app.config["STRIPE_SECRET_KEY"]

    success_url = url_for("booking.payment_success", reference=booking.reference, _external=True)
    cancel_url = url_for("booking.booking_summary", reference=booking.reference, _external=True)
    # sends the customer back from its own website and needs the complete link.

    session = stripe.checkout.Session.create(
        mode="payment",
        # A one-time payment
        line_items=[{
            "price_data": {
                "currency": current_app.config["CURRENCY"],
                "unit_amount": booking.deposit_sen,
            
                "product_data": {
                    "name": f"Deposit for {booking.hall.name}",
                    "description": f"Booking {booking.reference} · {booking.start_at:%d %b %Y}",
                },
            },
            "quantity": 1,
        }],
        client_reference_id=booking.reference,
        success_url=success_url + "?session_id={CHECKOUT_SESSION_ID}",
        cancel_url=cancel_url,
    )

    booking.stripe_session_id = session.id
    db.session.commit()
    return session.url

def payment_succeeded(session_id):
    # Asks STRIPE directly whether this payment was completed.
    stripe.api_key = current_app.config["STRIPE_SECRET_KEY"]
    session = stripe.checkout.Session.retrieve(session_id)
    return session.payment_status == "paid"