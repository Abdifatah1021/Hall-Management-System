from datetime import datetime

from .extensions import db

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
 