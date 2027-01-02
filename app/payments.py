from datetime import datetime, timedelta
import stripe
from flask import current_app, url_for

from .extensions import db
from .models import Booking

from .sms import send_sms
from .audit import log
from .booking_rules import find_clash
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

def create_checkout(booking, kind="deposit"):
    # kind="deposit" (the default, so the existing Pay deposit button doesn't change) or kind="balance".
    stripe.api_key = current_app.config["STRIPE_SECRET_KEY"]

    if kind == "balance":
        amount_sen = booking.balance_sen
        item_name = f"Balance for {booking.hall.name}"
        success_page = "booking.balance_paid"
    elif kind == "reschedule":
        amount_sen = booking.reschedule_fee_sen
        item_name = f"Reschedule fee for {booking.hall.name}"
        success_page = "booking.reschedule_paid"
    else:
        amount_sen = booking.deposit_sen
        item_name = f"Deposit for {booking.hall.name}"
        success_page = "booking.payment_success"
    # Everything else about the payment page is the same for both kinds.

    success_url = url_for(success_page, reference=booking.reference, _external=True)
    cancel_url = url_for("booking.booking_summary", reference=booking.reference, _external=True)

    session = stripe.checkout.Session.create(
        mode="payment",
        line_items=[{
            "price_data": {
                "currency": current_app.config["CURRENCY"],
                "unit_amount": amount_sen,
                "product_data": {
                    "name": item_name,
                    "description": f"Booking {booking.reference} · {booking.start_at:%d %b %Y}",
                },
            },
            "quantity": 1,
        }],
        client_reference_id=booking.reference,
        metadata={"kind": kind},
        # metadata = our own notes saved on the payment. It shows in the Stripe dashboard as "deposit" or "balance".
        success_url=success_url + "?session_id={CHECKOUT_SESSION_ID}",
        cancel_url=cancel_url,
    )

    if kind == "balance":
        booking.balance_session_id = session.id
    elif kind == "reschedule":
        booking.reschedule_session_id = session.id
    else:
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

def confirm_balance(booking):
    # Marks the balance as paid.
    if booking.balance_paid_at is not None:
        return False
    if booking.status != "Confirmed":
        print(f"WARNING: balance received for {booking.reference} but its status is "
              f"{booking.status}. Check it and refund if needed.")
        return False

    booking.balance_paid_at = datetime.now()
    log("Balance paid", booking, f"{booking.balance_sen / 100:,.2f}")
    db.session.commit()
    send_sms(booking.phone, f"Balance received. Booking {booking.reference} at "
                            f"{booking.hall.name} is now paid in full.")
    return True


def apply_reschedule(booking):
    # Moves the booking to its held new time. Used by the success page AND the webhook.
    # Returns True (moved), False (the new time was taken meanwhile) or None (nothing waiting).
    if booking.new_start_at is None:
        return None
        # Already done, e.g. the webhook arrived first. Don't move it twice.

    old_start = booking.start_at
    new_start, new_end = booking.new_start_at, booking.new_end_at
    # Two variables set in one line.
    booking.new_start_at = None
    booking.new_end_at = None
    # Clear the held time whatever happens next.

    clash = find_clash(booking.hall_id, new_start, new_end, rules()["GAP_HOURS"],
                       ignore_booking_id=booking.id)
    # Check AGAIN: someone may have booked that slot while this customer was paying.
    if clash:
        log("Reschedule failed", booking, f"{new_start:%d %b %Y %H:%M} was taken. Refund the fee.")
        db.session.commit()
        print(f"WARNING: reschedule fee paid for {booking.reference} but the new time was taken. "
              f"Refund {booking.reschedule_fee_sen / 100:,.2f}.")
        send_sms(booking.phone, f"Sorry, the new time for {booking.reference} was just taken. "
                                f"Your booking keeps its original date and the fee will be refunded.")
        return False

    booking.start_at = new_start
    booking.end_at = new_end
    booking.reschedule_count += 1
    log("Booking rescheduled", booking, f"{old_start:%d %b %Y %H:%M} to {new_start:%d %b %Y %H:%M}")
    db.session.commit()
    send_sms(booking.phone, f"Booking {booking.reference} at {booking.hall.name} is moved to "
                            f"{new_start:%d %b %Y, %I:%M %p}.")
    return True