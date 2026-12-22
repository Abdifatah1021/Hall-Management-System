from app.extensions import db
from app.models import Hall
from conftest import booking_form

NEW_HALL = {
    "code": "hl004", "name": "Garden Hall", "category": "outdoor hall",
    "min_guests": "50", "capacity": "200", "facilities": "lawn , lights,, stage",
    "price_full_meal": "30", "price_snacks": "15", "price_drinks": "6",
}


def test_admin_adds_a_hall(admin_client):
    response = admin_client.post("/admin/halls/new", data=NEW_HALL)

    assert response.status_code == 302
    hall = db.session.scalar(db.select(Hall).filter_by(code="HL004"))
    # Saved in capitals, even though "hl004" was typed.
    assert hall.name == "Garden Hall"
    assert hall.facilities == ["lawn", "lights", "stage"]
    # The messy facilities text was cleaned up.


def test_hall_code_must_be_unique(admin_client):
    response = admin_client.post("/admin/halls/new", data={**NEW_HALL, "code": "HL001"})
    # {**NEW_HALL, "code": ...} = a copy of NEW_HALL with only the code changed.

    assert b"already uses the code HL001" in response.data


def test_minimum_guests_cannot_be_above_capacity(admin_client):
    response = admin_client.post("/admin/halls/new",
                                 data={**NEW_HALL, "min_guests": "300", "capacity": "200"})

    assert b"more than the capacity" in response.data


def test_admin_edits_hall_prices(admin_client):
    admin_client.post("/admin/halls/1/edit", data={
        "code": "HL001", "name": "Grand Hall", "category": "large hall",
        "min_guests": "150", "capacity": "400", "facilities": "stage",
        "price_full_meal": "50", "price_snacks": "25", "price_drinks": "10",
    })

    assert db.session.get(Hall, 1).price_full_meal == 50


def test_hidden_hall_cannot_be_seen_or_booked(client, customer):
    hall = db.session.get(Hall, 1)
    hall.is_active = False
    db.session.commit()

    assert b"Grand Hall" not in client.get("/halls").data
    assert client.get("/halls/1").status_code == 404
    assert client.post("/halls/1/book", data=booking_form()).status_code == 404


def test_customer_cannot_manage_halls(client, customer):
    assert client.get("/admin/halls").status_code == 404
    assert client.post("/admin/halls/new", data=NEW_HALL).status_code == 404
    assert client.post("/admin/halls/1/toggle").status_code == 404