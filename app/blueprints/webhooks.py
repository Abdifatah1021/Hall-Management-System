import stripe
from flask import Blueprint, request, current_app

from ..extensions import db
from ..models import Booking
from ..payments import confirm_deposit, confirm_balance, apply_reschedule
bp = Blueprint("webhooks", __name__)


@bp.route("/stripe/webhook", methods=["POST"])
def stripe_webhook():
    payload = request.get_data()
    signature = request.headers.get("Stripe-Signature", "")
    secret = current_app.config["STRIPE_WEBHOOK_SECRET"]

    try:
        event = stripe.Webhook.construct_event(payload, signature, secret)
    except (ValueError, stripe.SignatureVerificationError):
        return "Invalid request", 400
        

    if event["type"] == "checkout.session.completed":
        
        session = event["data"]["object"]


        if session["payment_status"] == "paid":
            deposit_booking = db.session.scalar(
                db.select(Booking).filter_by(stripe_session_id=session["id"])
            )
            balance_booking = db.session.scalar(
                db.select(Booking).filter_by(balance_session_id=session["id"])
            )
            reschedule_booking = db.session.scalar(
                db.select(Booking).filter_by(reschedule_session_id=session["id"])
            )
            if deposit_booking is not None:
                confirm_deposit(deposit_booking)
            elif balance_booking is not None:
                confirm_balance(balance_booking)
            elif reschedule_booking is not None:
                apply_reschedule(reschedule_booking)

    return "OK", 200
  