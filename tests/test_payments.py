import hashlib
import hmac
import json
import time
from datetime import datetime, timedelta

from app.payments import expire_unpaid_bookings, refund_for
from conftest import make_booking

RULES = [(30, 100), (14, 50)]
# The same refund rules as config.py.


def test_full_refund_thirty_days_or_more_before(customer):
    booking = make_booking(customer, status="Confirmed", days_ahead=40)
    assert refund_for(booking, RULES) == (100, 315000)
    # This tests the FUNCTION directly, without any page. 100% of the 315000 sen deposit.


def test_half_refund_fourteen_to_twenty_nine_days_before(customer):
    booking = make_booking(customer, status="Confirmed", days_ahead=20)
    assert refund_for(booking, RULES) == (50, 157500)


def test_no_refund_less_than_fourteen_days_before(customer):
    booking = make_booking(customer, status="Confirmed", days_ahead=10)
    assert refund_for(booking, RULES) == (0, 0)


def test_no_refund_when_nothing_was_paid(customer):
    booking = make_booking(customer, status="Approved", days_ahead=40)
    assert refund_for(booking, RULES) == (0, 0)


def test_unpaid_approved_booking_expires_after_twelve_hours(customer):
    late = make_booking(customer, status="Approved", days_ahead=40,
                        approved_at=datetime.now() - timedelta(hours=13))
    # Approved 13 hours ago: past the 12-hour window.
    on_time = make_booking(customer, status="Approved", days_ahead=60,
                           approved_at=datetime.now() - timedelta(hours=2))

    expire_unpaid_bookings()

    assert late.status == "Expired"
    assert on_time.status == "Approved"


def signed_event(session_id, secret="whsec_test_secret"):
    # Builds a webhook message and signs it EXACTLY the way Stripe does,
    # so the real signature check in our webhook runs. No internet needed.
    event = {
        "id": "evt_test", "object": "event", "type": "checkout.session.completed",
        "data": {"object": {"id": session_id, "object": "checkout.session", "payment_status": "paid"}},
    }
    body = json.dumps(event)
    # The event as JSON text.
    timestamp = int(time.time())
    signature = hmac.new(secret.encode(), f"{timestamp}.{body}".encode(), hashlib.sha256).hexdigest()
    # Stripe's method: HMAC-SHA256 of "timestamp.body" using the webhook secret.
    return body, {"Stripe-Signature": f"t={timestamp},v1={signature}"}


def test_webhook_with_valid_signature_confirms_booking(client, customer):
    booking = make_booking(customer, status="Approved", approved_at=datetime.now(),
                           stripe_session_id="cs_test_1")
    body, headers = signed_event("cs_test_1")

    response = client.post("/stripe/webhook", data=body, headers=headers)

    assert response.status_code == 200
    assert booking.status == "Confirmed"
    assert booking.checkin_token is not None
    # It also got its QR check-in code.


def test_webhook_with_wrong_signature_is_refused(client, customer):
    booking = make_booking(customer, status="Approved", approved_at=datetime.now(),
                           stripe_session_id="cs_test_1")
    body, headers = signed_event("cs_test_1", secret="whsec_attacker")
    # Signed with the WRONG secret, like an attacker would.

    response = client.post("/stripe/webhook", data=body, headers=headers)

    assert response.status_code == 400
    assert booking.status == "Approved"
    # NOT confirmed. The fake "paid" message was refused.