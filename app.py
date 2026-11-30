from flask import Flask, render_template, abort, request, redirect, url_for 
from flask_sqlalchemy import SQLAlchemy
# request: handles incoming data from forms, 
# redirect: redirects users to a different route,
# url_for: generates URLs for routes based on their function names.
app = Flask(__name__)

app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///hoolka.db"
db = SQLAlchemy(app)

class Hall(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(10), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    category = db.Column(db.String(50), nullable=False)
    min_guests = db.Column(db.Integer, nullable=False)
    capacity = db.Column(db.Integer, nullable=False)
    facilities_text = db.Column(db.String(300), default="")
    price_full_meal = db.Column(db.Integer, nullable=False)
    price_snacks = db.Column(db.Integer, nullable=False)
    price_drinks = db.Column(db.Integer, nullable=False)

    @property
    def facilities(self):
        return [f for f in self.facilities_text.split(",") if f]

    @property
    def prices(self):
        return {"Full meal": self.price_full_meal, "Snacks": self.price_snacks, "Drinks only": self.price_drinks}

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
HALLS =  [
    {
        "id": 1,
        "code": "HL001",
        "name": "Grand Hall",
        "capacity": 400,
        "min_guests": 150,
        "category": "large hall",
        "facilities": ["stage", "sound system", "air conditioning", "projector"],
        "prices": {"full meal": 45, "snack": 25, "drinks": 10}
    },

    {
        "id": 2,
                "code": "HL002",
                "name": "graduation Hall",
                "capacity": 600,
                "min_guests": 300,
                "category": "large hall",
                "facilities": ["stage", "sound system", "air conditioning", "projector"],
                "prices": {"full meal": 40, "snack": 20, "drinks": 10}
    },
    {
        "id": 3,
                "code": "HL003",
                "name": "Conference Hall",
                "capacity": 250,
                "min_guests": 150,
                "category": "large hall",
                "facilities": ["stage", "sound system", "air conditioning", "projector"],
                "prices": {"full meal": 35, "snack": 18, "drinks": 8}
    },
]
BOOKINGS = []
DEPOSIT_RATE = 0.35

@app.route("/")
def home():
    return render_template("home.html")

@app.route("/halls")
def halls():
    return render_template("halls.html", halls=HALLS)

@app.route("/halls/<int:hall_id>")
def hall_detail(hall_id):
    hall = next((h for h in HALLS if h["id"] == hall_id), None)
    if hall is None:
        abort(404)
    return render_template("hall_detail.html", hall=hall)

@app.route("/halls/<int:hall_id>/book", methods=["GET", "POST"])
def book_hall(hall_id):
     hall = next((h for h in HALLS if h["id"] == hall_id), None)
     if hall is None:
         abort(404)
     if request.method == "POST":
        form = request.form
        errors = []
        for field, label in [("name", "Full name"), ("phone", "Phone number"),
                             ("event_date", "Event date"), ("start_time", "Start time"),
                             ("end_time", "End time"), ("guests", "Number of guests"),
                             ("meal", "Meal option")]:
            if not form.get(field, "").strip():
                errors.append(f"{label} is required.")

        guests = 0
        if form.get("guests", "").strip():
            if not form["guests"].isdigit():
                errors.append("Number of guests must be a whole number.")
            else:
                guests = int(form["guests"])    
                if guests < hall["min_guests"] or guests > hall["capacity"]:
                    errors.append(f"{hall['name']} takes {hall['min_guests']} to {hall['capacity']} guests.")

        meal = form.get("meal", "")
        if meal and meal not in hall["prices"]:
            errors.append("Please choose a valid meal option.")

        if form.get("start_time") and form.get("end_time") and form["end_time"] <= form["start_time"]:
            errors.append("End time must be after the start time.")

        if errors:
            return render_template("book.html", hall=hall, errors=errors, form=form)
        
        price_per_seat = hall["prices"][meal]
        total = price_per_seat * guests
        deposit = round(total * DEPOSIT_RATE, 2)
        balance = round(total - deposit, 2)

        reference = f"HB-2026-{len(BOOKINGS) + 1:05d}"

        booking = {
            "reference": reference,
            "hall_id": hall["id"],
            "hall_name": hall["name"],
            "name": form["name"].strip(),
            "phone": form["phone"].strip(),
            "event_type": form["event_type"],
            "event_date": form["event_date"],
            "start_time": form["start_time"],
            "end_time": form["end_time"],
            "guests": guests,
            "meal": meal,
            "price_per_seat": price_per_seat,
            "total": total,
            "deposit": deposit,
            "balance": balance,
            "status": "Pending",
        }
        BOOKINGS.append(booking)

        return redirect(url_for("booking_summary", reference=reference))
     return render_template("book.html", hall=hall, errors=[], form={})

@app.route("/booking/<reference>")
def booking_summary(reference):
    booking = next((b for b in BOOKINGS if b["reference"] == reference), None)
    if booking is None:
        abort(404)
    return render_template("booking_summary.html", booking=booking)

@app.errorhandler(404)
def page_not_found(error):
    return render_template("404.html"), 404

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
        seed_halls()
    app.run(debug=True)


    