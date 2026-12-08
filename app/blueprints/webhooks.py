import stripe
from flask import Blueprint, request, current_app

from ..extensions import db
from ..models import Booking
from ..payments import confirm_deposit

bp = Blueprint("webhooks", __name__)


@bp.route("/stripe/webhook", methods=["POST"])
# Stripe sends its messages here. No @login_required: Stripe isn't a signed-in user.
# The signature check below is what protects this route.
def stripe_webhook():
    payload = request.get_data()
    # The message EXACTLY as Stripe sent it (raw bytes). The signature check needs the original,
    # so we don't use request.json here.
    signature = request.headers.get("Stripe-Signature", "")
    # Stripe puts its signature in this header.
    secret = current_app.config["STRIPE_WEBHOOK_SECRET"]

    try:
        event = stripe.Webhook.construct_event(payload, signature, secret)
        # Checks the signature with our secret, and only then reads the message.
        # If anyone else sent this, or changed one character, the check fails.
    except (ValueError, stripe.SignatureVerificationError):
        # ValueError = the message isn't valid JSON. SignatureVerificationError = wrong or missing signature.
        return "Invalid request", 400
        # 400 = "bad request". Nothing in the database changes.

    if event["type"] == "checkout.session.completed":
        # The event Stripe sends when a Checkout payment page finishes.
        session = event["data"]["object"]
        # The payment session it's about.

        if session["payment_status"] == "paid":
            booking = db.session.scalar(
                db.select(Booking).filter_by(stripe_session_id=session["id"])
            )
            # Finds OUR booking using the session id we saved in create_checkout().
            if booking is not None:
                confirm_deposit(booking)

    return "OK", 200
    # Always answer 200 to messages we accepted, even ones we ignore.
    # If Stripe doesn't get a 200, it keeps re-sending the same message for days.