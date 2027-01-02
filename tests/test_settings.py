from app.extensions import db
from app.models import Booking, Setting
from app.payments import refund_for
from app.settings import rules
from conftest import booking_form, make_booking

ALL_SETTINGS = {
    "DEPOSIT_PERCENT": "40", "PAYMENT_HOLD_HOURS": "24", "MIN_EVENT_HOURS": "3",
    "MIN_DAYS_AHEAD": "5", "MAX_MONTHS_AHEAD": "12", "GAP_HOURS": "4",
    "REFUND_FULL_DAYS": "45", "REFUND_PARTIAL_DAYS": "20", "REFUND_PARTIAL_PERCENT": "25",
    "RESCHEDULE_FEE": "50",
}


def change(key, value):
    # Saves one setting directly in the database for a test.
    db.session.add(Setting(key=key, value=str(value)))
    db.session.commit()


def test_defaults_come_from_config(app):
    assert rules()["DEPOSIT_RATE"] == 0.35
    assert rules()["REFUND_RULES"] == [(30, 100), (14, 50)]


def test_admin_saves_settings(admin_client):
    admin_client.post("/admin/settings", data=ALL_SETTINGS)

    assert rules()["DEPOSIT_RATE"] == 0.40
    assert rules()["REFUND_RULES"] == [(45, 100), (20, 25)]


def test_invalid_settings_are_refused(admin_client):
    response = admin_client.post("/admin/settings", data={**ALL_SETTINGS, "DEPOSIT_PERCENT": "0"})

    assert b"enter a whole number from 1 to 100" in response.data
    assert rules()["DEPOSIT_RATE"] == 0.35
    # Nothing was saved, not even the valid values.


def test_reset_goes_back_to_defaults(admin_client):
    admin_client.post("/admin/settings", data=ALL_SETTINGS)
    admin_client.post("/admin/settings", data={"reset": "yes"})

    assert rules()["DEPOSIT_RATE"] == 0.35


def test_new_minimum_days_applies_to_bookings(client, customer):
    change("MIN_DAYS_AHEAD", 5)

    response = client.post("/halls/1/book", data=booking_form(days_ahead=7))
    # 7 days ahead: refused with the default of 10, allowed with the new 5.

    assert response.status_code == 302


def test_messages_use_the_setting(client, customer):
    change("MIN_EVENT_HOURS", 3)

    response = client.post("/halls/1/book", data=booking_form(start="10:00", end="12:00"))

    assert b"at least 3 hours" in response.data


def test_new_deposit_percent_applies_to_new_bookings(client, customer):
    change("DEPOSIT_PERCENT", 50)

    client.post("/halls/1/book", data=booking_form())

    booking = db.session.scalar(db.select(Booking))
    assert booking.deposit_sen == 450000
    # 50% of 900000.


def test_refund_rules_come_from_settings(customer):
    change("REFUND_FULL_DAYS", 60)
    booking = make_booking(customer, status="Confirmed", days_ahead=40)

    assert refund_for(booking, rules()["REFUND_RULES"]) == (50, 157500)
    # 40 days is now below 60, so it's the partial 50% refund.


def test_customer_cannot_open_settings(client, customer):
    assert client.get("/admin/settings").status_code == 404