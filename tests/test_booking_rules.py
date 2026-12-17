from app.extensions import db
from app.models import Booking
from app.utils import add_months
from datetime import date

from conftest import booking_form

def test_valid_booking_is_saved_as_pending(client, customer):
    # Asking for "client" and "customer" = a fake browser with a signed-in customer.
    response = client.post("/halls/1/book", data=booking_form())
    # Act: send a normal, valid booking.

    assert response.status_code == 302
    # 302 = redirected to the summary page, meaning it worked.
    booking = db.session.scalar(db.select(Booking))
    assert booking.status == "Pending"
    assert booking.user_id == customer.id


def test_price_and_deposit_are_calculated(client, customer):
    client.post("/halls/1/book", data=booking_form(guests="200", meal="Full meal"))

    booking = db.session.scalar(db.select(Booking))
    assert booking.price_per_seat_sen == 4500
    # Grand Hall full meal = RM 45 = 4500 sen.
    assert booking.total_sen == 900000
    # 200 × 4500.
    assert booking.deposit_sen == 315000
    # 35% of 900000.
    assert booking.balance_sen == 585000


def test_event_shorter_than_two_hours_is_refused(client, customer):
    response = client.post("/halls/1/book", data=booking_form(start="10:00", end="11:00"))

    assert b"at least 2 hours" in response.data
    # b"..." = bytes. response.data is the page as bytes, so we search it with bytes.
    assert db.session.scalar(db.select(Booking)) is None
    # Nothing was saved.


def test_booking_less_than_ten_days_ahead_is_refused(client, customer):
    response = client.post("/halls/1/book", data=booking_form(days_ahead=9))

    assert b"at least 10 days" in response.data


def test_booking_more_than_seven_months_ahead_is_refused(client, customer):
    days = (add_months(date.today(), 8) - date.today()).days
    # How many days 8 months from today is, which is past the 7-month limit.
    response = client.post("/halls/1/book", data=booking_form(days_ahead=days))

    assert b"up to 7 months" in response.data


def test_guests_outside_hall_limits_are_refused(client, customer):
    response = client.post("/halls/1/book", data=booking_form(guests="50"))

    assert b"takes 150 to 400 guests" in response.data


def test_events_need_five_hours_between_them(client, customer):
    client.post("/halls/1/book", data=booking_form(start="10:00", end="14:00"))
    response = client.post("/halls/1/book", data=booking_form(start="16:00", end="20:00"))
    # Only 2 hours after the first event ends.

    assert b"too close to another event" in response.data
    assert db.session.scalar(db.select(db.func.count(Booking.id))) == 1
    # Still only the first booking.


def test_a_cancelled_booking_frees_the_slot(client, customer):
    client.post("/halls/1/book", data=booking_form(start="10:00", end="14:00"))
    first = db.session.scalar(db.select(Booking))
    first.status = "Cancelled"
    db.session.commit()

    client.post("/halls/1/book", data=booking_form(start="10:00", end="14:00"))
    # The same time again.

    assert db.session.scalar(db.select(db.func.count(Booking.id))) == 2