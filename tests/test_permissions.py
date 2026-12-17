from conftest import make_booking, make_user, sign_in


def test_signed_out_visitor_must_sign_in_to_book(client):
    # Only "client", no "customer": nobody is signed in.
    response = client.get("/halls/1/book")

    assert response.status_code == 302
    assert "/signin" in response.headers["Location"]
    # Location = where the redirect goes.


def test_unverified_customer_must_verify_before_booking(client):
    make_user("+60122222222", verified=False)
    sign_in(client, "+60122222222")

    response = client.get("/halls/1/book")

    assert "/verify" in response.headers["Location"]


def test_customer_cannot_see_another_customers_booking(app, client, customer):
    other = make_user("+60133333333")
    booking = make_booking(other)
    # A booking that belongs to SOMEONE ELSE.

    response = client.get(f"/bookings/{booking.reference}")

    assert response.status_code == 404


def test_customer_cannot_open_admin_pages(client, customer):
    for page in ["/admin/", "/admin/bookings", "/admin/audit", "/admin/cancellations"]:
        assert client.get(page).status_code == 404
        # One test checks all 4 admin pages with a loop.


def test_admin_can_open_admin_pages(admin_client):
    for page in ["/admin/", "/admin/bookings", "/admin/audit", "/admin/cancellations"]:
        assert admin_client.get(page).status_code == 200


def test_admin_approves_a_pending_booking(admin_client, customer):
    booking = make_booking(customer)

    admin_client.post(f"/admin/bookings/{booking.id}/approve")

    assert booking.status == "Approved"
    assert booking.approved_at is not None
    # The 12-hour payment clock started.


def test_a_booking_cannot_be_decided_twice(admin_client, customer):
    booking = make_booking(customer, status="Rejected")

    admin_client.post(f"/admin/bookings/{booking.id}/approve")

    assert booking.status == "Rejected"
    # Unchanged.