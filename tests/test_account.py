import re

from app.extensions import db
from app.models import User
from conftest import make_user


def code_from(output):
    # Finds the 6-digit code in what send_sms printed to the terminal.
    return re.search(r"code is (\d{6})", output).group(1)
    # re = regular expressions: (\d{6}) means "exactly 6 digits".


def test_customer_updates_their_name(client, customer):
    client.post("/account", data={"first_name": "Amina", "last_name": "Hassan"})

    assert customer.last_name == "Hassan"


def test_change_password_needs_the_current_password(client, customer):
    response = client.post("/account/password", data={
        "current_password": "wrong", "new_password": "newpass123", "confirm": "newpass123"})

    assert b"current password is wrong" in response.data
    assert customer.check_password("password123")
    # Unchanged.


def test_customer_changes_password(client, customer):
    client.post("/account/password", data={
        "current_password": "password123", "new_password": "newpass123", "confirm": "newpass123"})

    assert customer.check_password("newpass123")


def test_forgot_password_does_not_reveal_unknown_numbers(client, capsys):
    # capsys = a pytest fixture that captures everything printed, including our "SMS".
    response = client.post("/forgot-password", data={"phone": "+60000000000"}, follow_redirects=True)

    assert b"If an account uses that number" in response.data
    assert "SMS to" not in capsys.readouterr().out
    # No SMS was sent, but the page looks exactly the same.


def test_reset_password_with_the_sms_code(client, capsys):
    make_user("+60122222222")
    client.post("/forgot-password", data={"phone": "+60122222222"})
    code = code_from(capsys.readouterr().out)

    client.post("/reset-password", data={
        "code": code, "new_password": "brandnew123", "confirm": "brandnew123"})

    user = db.session.scalar(db.select(User).filter_by(phone="+60122222222"))
    assert user.check_password("brandnew123")


def test_wrong_reset_code_is_refused(client, capsys):
    make_user("+60122222222")
    client.post("/forgot-password", data={"phone": "+60122222222"})
    real_code = code_from(capsys.readouterr().out)
    wrong_code = "000000" if real_code != "000000" else "111111"

    response = client.post("/reset-password", data={
        "code": wrong_code, "new_password": "brandnew123", "confirm": "brandnew123"})

    assert b"That code is wrong" in response.data
    user = db.session.scalar(db.select(User).filter_by(phone="+60122222222"))
    assert user.check_password("password123")
    # The password is still the old one.