import secrets
#can never be used cause they are easy to guess. 
from datetime import datetime, timedelta
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from .extensions import db, login_manager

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

    is_active = db.Column(db.Boolean, nullable=False, default=True, server_default="1")
    # if it's true the customer can see it on the booking page. false it is hidden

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
     user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
     user = db.relationship("User", backref="bookings")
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
     approved_at = db.Column(db.DateTime)
     # When the admin approved it. The 12-hour payment clock starts here.

     deposit_paid_at = db.Column(db.DateTime)
     # When the deposit was paid.

     stripe_session_id = db.Column(db.String(255))
     # The id of the Stripe payment page we created, used to check the payment afterwards.

     cancelled_at = db.Column(db.DateTime)
     # When the customer cancelled.

     refund_sen = db.Column(db.Integer, nullable=False, default=0, server_default="0")
     # How much was refunded,

     stripe_refund_id = db.Column(db.String(255))
     # Stripe's id for the refund (starts with re_), so the admin can find it in the dashboard.


     checkin_token = db.Column(db.String(64), unique=True)

     checked_in_at = db.Column(db.DateTime)


     balance_paid_at = db.Column(db.DateTime)

     balance_session_id = db.Column(db.String(255))



     reschedule_count = db.Column(db.Integer, nullable=False, default=0, server_default="0")
     # How many times it has been moved. We allow 1.

     new_start_at = db.Column(db.DateTime)
     new_end_at = db.Column(db.DateTime)
     # The NEW time, held here while the fee is being paid. Empty when no reschedule is waiting.

     reschedule_fee_sen = db.Column(db.Integer, nullable=False, default=0, server_default="0")
     # The fee charged, saved at the time (like the price), in case the owner changes it later.

     reschedule_session_id = db.Column(db.String(255))
     # The Stripe payment page for the fee: the THIRD kind of payment, after deposit and balance.

     @property
     def balance_due_at(self):
         return self.start_at - timedelta(hours=24)

     @property
     def can_pay_balance(self):
         return (self.status == "Confirmed" and self.balance_paid_at is None
                 and self.balance_sen > 0 and datetime.now() < self.start_at)

     def ensure_checkin_token(self): 
         if not self.checkin_token:
             self.checkin_token = secrets.token_urlsafe(24)
         return self.checkin_token

     def payment_deadline(self, hours):
         if self.approved_at is None:
             return None
         return self.approved_at + timedelta(hours=hours)

class User(UserMixin, db.Model):

    id = db.Column(db.Integer, primary_key=True)
    first_name = db.Column(db.String(50), nullable=False)
    last_name = db.Column(db.String(50), nullable=False)
    phone = db.Column(db.String(20), unique=True, nullable=False)
    # the person can't use the same phone number to create two accounts.

    password_hash = db.Column(db.String(255), nullable=False)
    # hash password is stored instead of the real password.

    role = db.Column(db.String(20), nullable=False, default="customer")

    phone_verified = db.Column(db.Boolean, nullable=False, default=False)

    verify_code_hash = db.Column(db.String(255))

    verify_code_expires_at = db.Column(db.DateTime)

    verify_attempts = db.Column(db.Integer, nullable=False, default=0, server_default="0")
   #how many times the user has tried to enter the code. 

    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def new_verify_code(self, minutes):
        # Makes a new 6-digit code, saves its scrambled version, and returns the real code to send.
        code = f"{secrets.randbelow(1_000_000):06d}"
        self.verify_code_hash = generate_password_hash(code)
        self.verify_code_expires_at = datetime.now() + timedelta(minutes=minutes)
        self.verify_attempts = 0
        return code

    def verify_code_expired(self):
        return self.verify_code_expires_at is None or datetime.now() > self.verify_code_expires_at

    def check_verify_code(self, code):
        return self.verify_code_hash is not None and check_password_hash(self.verify_code_hash, code)

    @property
    def is_admin(self):
        # True if this user's role is "admin". Used as current_user.is_admin.
        return self.role == "admin"  
     
@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

class AuditLog(db.Model):
    # One row per important action: "who did what, to which booking, when".
    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)

    actor_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    # WHO did it. Empty (None) = the system did it, e.g. auto-expiry or a Stripe webhook.
    actor = db.relationship("User")
    # entry.actor -> the User object, to show their name.

    action = db.Column(db.String(50), nullable=False)
    # WHAT happened, e.g. "Booking approved".

    booking_id = db.Column(db.Integer, db.ForeignKey("booking.id"), nullable=True)
    booking = db.relationship("Booking", backref="audit_entries")
    # WHICH booking. backref also gives booking.audit_entries = that booking's history.

    details = db.Column(db.String(300), default="")
    # Extra information, e.g. the refund amount.    

class Setting(db.Model):
    # One row per setting the owner changed, e.g. key="DEPOSIT_PERCENT", value="40".
    key = db.Column(db.String(50), primary_key=True)
    # The key itself is the primary key: each setting can only be stored once.
    value = db.Column(db.String(100), nullable=False)
    # Stored as text and turned into a number when read.