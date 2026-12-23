from datetime import datetime, timedelta
import stripe
from flask import current_app, url_for

from .extensions import db
from .models import Booking

from .sms import send_sms
from .audit import log
from .settings import rules

def expire_unpaid_bookings():
    hours = rules()["PAYMENT_HOLD_HOURS"]
    cutoff = datetime.now() - timedelta(hours=hours)

    overdue = db.session.scalars(
        db.select(Booking).where(
            Booking.status == "Approved",
            Booking.approved_at < cutoff,
        )
    ).all()

    for booking in overdue:
        booking.status = "Expired"
        log("Booking expired", booking, "Deposit not paid in time", system=True)
        # system=True: show "System", not the person whose page load happened to run this check.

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

def confirm_deposit(booking):
    # Marks the deposit as paid. Used by BOTH the success page and the webhook.
    # Returns True if it confirmed the booking now, False if nothing changed.

    if booking.status == "Confirmed":
        # Already done, e.g. the webhook arrived first and then the customer came back.
        # Doing nothing means the customer never gets two SMS messages.
        return False

    if booking.status != "Approved":
        # Rare case: paid but the booking is no longer Approved (e.g. it expired while they were paying).
        # We don't confirm it, because the slot may be taken. We leave a warning for the admin to refund.
        print(f"WARNING: payment received for {booking.reference} but its status is "
              f"{booking.status}. Check it and refund if needed.")
        return False

    booking.status = "Confirmed"
    booking.deposit_paid_at = datetime.now()
    booking.ensure_checkin_token()
    #every confirmed booking gets it's own check-in code straight away.
    log("Deposit paid", booking, f"{booking.deposit_sen / 100:,.2f}")
    db.session.commit()
    send_sms(booking.phone, f"Deposit received. Your booking {booking.reference} "
                            f"at {booking.hall.name} is confirmed.")
    return True
def refund_for(booking, rules):
    # Works out the refund for cancelling NOW. Returns two values: (percent, amount in sen).
    if booking.status != "Confirmed":
        # Nothing was paid (Pending or Approved), so there's nothing to give back.
        return 0, 0

    days_left = (booking.start_at.date() - datetime.now().date()).days
    # Event date minus today's date gives a timedelta. .days = the number of whole days between them.

    for min_days, percent in rules:
        # Goes through the rules from the top: first (30, 100), then (14, 50).
        if days_left >= min_days:
            return percent, round(booking.deposit_sen * percent / 100)
            # The first rule that fits wins. 50% of 140000 sen = 70000 sen.

    return 0, 0
    # No rule fitted: too close to the event, so no refund.


def refund_deposit(booking, amount_sen):
    # Sends the money back through Stripe and returns Stripe's refund id.
    stripe.api_key = current_app.config["STRIPE_SECRET_KEY"]
    session = stripe.checkout.Session.retrieve(booking.stripe_session_id)
    # The payment page we saved. From it we get the actual payment ("payment intent").
    refund = stripe.Refund.create(
        payment_intent=session.payment_intent,
        # Which payment to refund.
        amount=amount_sen,
        # How much, in sen. Can be less than what was paid (a partial refund).
    )
    return refund.id