from datetime import date, datetime, timedelta

import pytest

from app import create_app
from app.extensions import db
from app.models import Booking, User
from app.seed import seed_halls
from config import TestConfig


@pytest.fixture
# A fixture: any test with a parameter named "app" gets this.
def app():
    app = create_app(TestConfig)
    with app.app_context():
        db.create_all()
        # A fresh, empty in-memory database for EVERY test, so tests can't affect each other.
        seed_halls()
        # The same 3 halls as your real app.
        yield app
        # yield = "give this to the test, and when the test finishes, carry on below".
        db.session.remove()
        db.drop_all()
        # Clean up after each test.


@pytest.fixture
def client(app):
    # A fake browser that can visit pages and send forms.
    return app.test_client()


def make_user(phone, role="customer", verified=True):
    # A helper (not a fixture) that creates an account directly in the database.
    user = User(first_name="Test", last_name="User", phone=phone,
                role=role, phone_verified=verified)
    user.set_password("password123")
    db.session.add(user)
    db.session.commit()
    return user


def sign_in(client, phone):
    # Sends the real sign-in form, the same as a person would.
    return client.post("/signin", data={"phone": phone, "password": "password123"})


@pytest.fixture
def customer(client):
    # A verified customer, ALREADY signed in on "client".
    user = make_user("+60111111111")
    sign_in(client, user.phone)
    return user


@pytest.fixture
def admin_client(app):
    # A SECOND fake browser, signed in as an admin.
    make_user("+60999999999", role="admin")
    admin = app.test_client()
    sign_in(admin, "+60999999999")
    return admin


def booking_form(days_ahead=30, start="10:00", end="14:00", guests="200", meal="Full meal"):
    # The booking form's data. Each test changes only what it's testing,
    # e.g. booking_form(start="10:00", end="11:00") for the 2-hour rule.
    event_date = (date.today() + timedelta(days=days_ahead)).isoformat()
    # .isoformat() = "2027-01-15", the format the date input sends.
    return {
        "name": "Test User", "phone": "+60111111111", "event_type": "Wedding",
        "event_date": event_date, "start_time": start, "end_time": end,
        "guests": guests, "meal": meal,
    }


def make_booking(user, status="Pending", days_ahead=30, **extra):
    # Creates a booking directly in the database with any status, so a test can start
    # from e.g. "an Approved booking" without clicking through the whole flow.
    # **extra = any other fields, e.g. approved_at=... or stripe_session_id=...
    start = datetime.combine(date.today() + timedelta(days=days_ahead), datetime.min.time()).replace(hour=10)
    # The event day at 10:00.
    booking = Booking(
        hall_id=1, user_id=user.id, customer_name="Test User", phone=user.phone,
        event_type="Wedding", start_at=start, end_at=start + timedelta(hours=4),
        guests=200, meal="Full meal", price_per_seat_sen=4500,
        total_sen=900000, deposit_sen=315000, balance_sen=585000, status=status, **extra,
    )
    db.session.add(booking)
    db.session.flush()
    booking.reference = f"HB-TEST-{booking.id:05d}"
    db.session.commit()
    return booking