from datetime import date, datetime, timedelta
from types import SimpleNamespace

import stripe

from conftest import make_booking
from test_payments import signed_event


def new_time(days, start="10:00", end="14:00"):
    # The reschedule form's data for a date this many days from today.
    return {"event_date": (date.today() + timedelta(days=days)).isoformat(),
            "start_time": start, "end_time": end}


def confirmed_booking(customer, **extra):
    return make_booking(customer, status="Confirmed", days_ahead=20,
                        deposit_paid_at=datetime.now(), stripe_session_id="cs_deposit", **extra)


def fake_stripe(monkeypatch):
    # Every Stripe payment page in these tests gets the id "cs_reschedule".
    monkeypatch.setattr(stripe.checkout.Session, "create",
                        lambda **kwargs: SimpleNamespace(id="cs_reschedule", url="https://checkout.stripe.com/test"))


def test_reschedule_asks_for_the_fee_first(client, customer, monkeypatch):
    fake_stripe(monkeypatch)
    booking = confirmed_booking(customer)

    response = client.post(f"/bookings/{booking.reference}/reschedule", data=new_time(40))

    assert response.status_code == 303
    # Sent to Stripe.
    assert booking.reschedule_fee_sen == 10000
    # RM 100 default fee.
    assert booking.start_at.date() == date.today() + timedelta(days=20)
    # NOT moved yet, because nothing is paid.


def test_paid_reschedule_moves_the_booking(client, customer, monkeypatch):
    fake_stripe(monkeypatch)
    booking = confirmed_booking(customer)
    client.post(f"/bookings/{booking.reference}/reschedule", data=new_time(40))

    body, headers = signed_event("cs_reschedule")
    client.post("/stripe/webhook", data=body, headers=headers)

    assert booking.start_at.date() == date.today() + timedelta(days=40)
    assert booking.reschedule_count == 1


def test_new_time_must_follow_the_booking_rules(client, customer):
    booking = confirmed_booking(customer)

    response = client.post(f"/bookings/{booking.reference}/reschedule", data=new_time(3))

    assert b"at least 10 days" in response.data


def test_booking_can_only_be_rescheduled_once(client, customer):
    booking = confirmed_booking(customer, reschedule_count=1)

    response = client.get(f"/bookings/{booking.reference}/reschedule", follow_redirects=True)

    assert b"already been rescheduled once" in response.data