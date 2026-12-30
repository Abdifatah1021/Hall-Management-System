from datetime import datetime
from types import SimpleNamespace

import stripe

from conftest import make_booking
from test_payments import signed_event
# Reuses the Stripe-style signing helper from Step 19's test file.


def confirmed_booking(customer, **extra):
    # A booking whose deposit is paid, the starting point for every balance test.
    return make_booking(customer, status="Confirmed", deposit_paid_at=datetime.now(),
                        stripe_session_id="cs_deposit", **extra)


def test_pay_balance_opens_stripe_for_the_balance(client, customer, monkeypatch):
    sent = {}

    def fake_create(**kwargs):
        sent.update(kwargs)
        # Remember what our code asked Stripe for.
        return SimpleNamespace(id="cs_balance", url="https://checkout.stripe.com/test")

    monkeypatch.setattr(stripe.checkout.Session, "create", fake_create)
    # monkeypatch = swap the REAL Stripe call for our fake one, only during this test.
    booking = confirmed_booking(customer)

    response = client.post(f"/bookings/{booking.reference}/pay-balance")

    assert response.status_code == 303
    assert sent["line_items"][0]["price_data"]["unit_amount"] == 585000
    # The balance, not the deposit.
    assert booking.balance_session_id == "cs_balance"


def test_balance_webhook_marks_booking_paid_in_full(client, customer):
    booking = confirmed_booking(customer, balance_session_id="cs_balance")
    body, headers = signed_event("cs_balance")

    client.post("/stripe/webhook", data=body, headers=headers)

    assert booking.balance_paid_at is not None
    assert booking.status == "Confirmed"


def test_balance_cannot_be_paid_before_the_deposit(client, customer):
    booking = make_booking(customer, status="Approved", approved_at=datetime.now())

    response = client.post(f"/bookings/{booking.reference}/pay-balance", follow_redirects=True)

    assert b"no balance to pay" in response.data


def test_fully_paid_booking_cannot_be_cancelled_online(client, customer):
    booking = confirmed_booking(customer, balance_paid_at=datetime.now())

    response = client.get(f"/bookings/{booking.reference}/cancel", follow_redirects=True)

    assert b"paid in full" in response.data
    assert booking.status == "Confirmed"