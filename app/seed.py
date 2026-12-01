from .extensions import db
from .models import Hall

HALLS = [
     {
            "id": 1,
            "code": "HL001",
            "name": "Grand Hall",
            "capacity": 400,
            "min_guests": 150,
            "category": "large hall",
            "facilities": ["stage", "sound system", "air conditioning", "projector"],
            "prices": {"Full meal": 45, "Snacks": 25, "Drinks only": 10}
        },

        {
            "id": 2,
                    "code": "HL002",
                    "name": "graduation Hall",
                    "capacity": 600,
                    "min_guests": 300,
                    "category": "large hall",
                    "facilities": ["stage", "sound system", "air conditioning", "projector"],
                    "prices": {"Full meal": 40, "Snacks": 20, "Drinks only": 10}
        },
        {
            "id": 3,
                    "code": "HL003",
                    "name": "Conference Hall",
                    "capacity": 250,
                    "min_guests": 150,
                    "category": "large hall",
                    "facilities": ["stage", "sound system", "air conditioning", "projector"],
                    "prices": {"Full meal": 35, "Snacks": 18, "Drinks only": 8}
        },
]

def seed_halls():
    if db.session.scalar(db.select(db.func.count(Hall.id))) > 0:
            return
    for h in HALLS:
            hall = Hall(
                id=h["id"],
                code=h["code"],
                name=h["name"],
                category=h["category"],
                min_guests=h["min_guests"],
                capacity=h["capacity"],
                facilities_text=",".join(h["facilities"]),
                price_full_meal=h["prices"]["Full meal"],
                price_snacks=h["prices"]["Snacks"],
                price_drinks=h["prices"]["Drinks only"],
            )
            db.session.add(hall)
    db.session.commit()