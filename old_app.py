from flask import Flask, render_template, abort, request, redirect, url_for 
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, date, timedelta
import calendar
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


class Booking(db.Model):

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(20), unique=True)
    hall_id = db.Column(db.Integer, db.ForeignKey("hall.id"), nullable=False)
    hall = db.relationship("Hall", backref="bookings")
    customer_name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(30), nullable=False)
    event_type = db.Column(db.String(50), nullable=False)
    start_at = db.Column(db.DateTime, nullable=False)
    end_at = db.Column(db.DateTime, nullable=False)
    guests = db.Column(db.Integer, nullable=False)
    meal = db.Column(db.String(30), nullable=False)
    price_per_seat_sen = db.Column(db.Integer, nullable=False)
    total_sen = db.Column(db.Integer, nullable=False)
    deposit_sen = db.Column(db.Integer, nullable=False)
    balance_sen = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="Pending")
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)

@app.template_filter("rm")
def format_rm(sen):
    return f"RM {sen / 100:,.2f}"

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
DEPOSIT_RATE = 0.35

@app.route("/")
def home():
    return render_template("home.html")

@app.route("/halls")
def halls():
    all_halls = db.session.scalars(db.select(Hall).order_by(Hall.id)).all()
    return render_template("halls.html", halls=all_halls)

@app.route("/halls/<int:hall_id>")
def hall_detail(hall_id):
    hall = db.get_or_404(Hall, hall_id)
    return render_template("hall_detail.html", hall=hall)

def add_months(d, months):
    # Returns the date "months" later, e.g. 30 Nov 2026 + 7 months = 30 Jun 2027.
    month_index = d.month - 1 + months
    # Months counted from 0 (Jan = 0) so the maths works across years.
    year = d.year + month_index // 12
    # // is whole-number division: every 12 months adds a year.
    month = month_index % 12 + 1
    # % is the remainder: the month within that year, back to 1–12.
    day = min(d.day, calendar.monthrange(year, month)[1])
    # monthrange(...)[1] = the number of days in that month. min() stops "31 June" from happening.
    return date(year, month, day)

@app.route("/halls/<int:hall_id>/book", methods=["GET", "POST"])
def book_hall(hall_id):
    hall = db.get_or_404(Hall, hall_id)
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
                if guests < hall.min_guests or guests > hall.capacity:
                    errors.append(f"{hall.name} takes {hall.min_guests} to {hall.capacity} guests.")

        meal = form.get("meal", "")
        if meal and meal not in hall.prices:
            errors.append("Please choose a valid meal option.")

        start_at = end_at = None

        if form.get("event_date") and form.get("start_time") and form.get("end_time"):
            try:

                start_at = datetime.strptime(f'{form["event_date"]} {form["start_time"]}', "%Y-%m-%d %H:%M")

                end_at = datetime.strptime(f'{form["event_date"]} {form["end_time"]}', "%Y-%m-%d %H:%M")
                if end_at <= start_at:
                    end_at += timedelta(days=1)
            except ValueError:
                errors.append("Please enter a valid date and times.")

        #NEW: booking rules, checked only if the date and times were valid ---
        if start_at and end_at:

            # Rule BR-03: an event lasts at least 2 hours.
            if end_at - start_at < timedelta(hours=2):
                # Subtracting two datetimes gives a timedelta (a length of time), which we can compare.
                errors.append("Events must last at least 2 hours.")

            # Rule BR-04: book at least 10 days and at most 7 months before the event.
            today = date.today()
            if start_at.date() < today + timedelta(days=10):
                errors.append("Bookings must be made at least 10 days before the event.")
            if start_at.date() > add_months(today, 7):
                errors.append("Bookings can be made up to 7 months ahead.")

            # Rule BR-01: at least 5 hours between two events in the same hall.
            gap = timedelta(hours=5)
            clash = db.session.scalar(
                db.select(Booking).where(
                    Booking.hall_id == hall.id,
                    # Same hall...
                    Booking.status.not_in(["Expired", "Rejected", "Cancelled"]),
                    Booking.start_at < end_at + gap,
                    Booking.end_at > start_at - gap,
                )
            )
            if clash:
                errors.append(
                    f"This time is too close to another event "
                    f"({clash.start_at:%d %b, %I:%M %p} – {clash.end_at:%I:%M %p}). "
                    f"Halls need 5 hours between events."
                )
        if errors:
            return render_template("book.html", hall=hall, errors=errors, form=form)

        price_per_seat_sen = hall.prices[meal] * 100
        total_sen = price_per_seat_sen * guests
        deposit_sen = round(total_sen * DEPOSIT_RATE)
        balance_sen = total_sen - deposit_sen

        booking = Booking(
            hall_id=hall.id,
            customer_name=form["name"].strip(),
            phone=form["phone"].strip(),
            event_type=form["event_type"],
            start_at=start_at,
            end_at=end_at,
            guests=guests,
            meal=meal,
            price_per_seat_sen=price_per_seat_sen,
            total_sen=total_sen,
            deposit_sen=deposit_sen,
            balance_sen=balance_sen,
        )
        db.session.add(booking)
        db.session.flush()
        booking.reference = f"HB-{booking.created_at.year}-{booking.id:05d}"
        db.session.commit()

        return redirect(url_for("booking_summary", reference=booking.reference))
    return render_template("book.html", hall=hall, errors=[], form={})


@app.route("/bookings/<reference>")
def booking_summary(reference):
    booking = db.first_or_404(db.select(Booking).filter_by(reference=reference))
    return render_template("booking_summary.html", booking=booking)

@app.errorhandler(404)
def page_not_found(error):
    return render_template("404.html"), 404

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
        seed_halls()
    app.run(debug=True)


    