import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    # All settings for the app live in this one class.

    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-me")
    # It reads SECRET_KEY from the environment; if there isn't one, it uses the dev value.
    # Before going live, a real random secret goes in a .env file, never on GitHub.

    SQLALCHEMY_DATABASE_URI = "sqlite:///hoolka.db"
    # Where the database is: same file as before, in the instance folder.

    #Booking rules, in one place
    DEPOSIT_RATE = 0.35        # BR-09: 35% deposit
    MIN_EVENT_HOURS = 2        # BR-03: events last at least 2 hours
    MIN_DAYS_AHEAD = 10        # BR-04: book at least 10 days before
    MAX_MONTHS_AHEAD = 7       # BR-04: book at most 7 months ahead
    GAP_HOURS = 5              # BR-01: 5 hours between events in the same hall

        # Phone verification
    SMS_BACKEND = "console"
    # "console" = print the SMS in the terminal (for development).
    # Later: "telesom" or "somtel" for real messages.

    VERIFY_CODE_MINUTES = 10
    # A code works for 10 minutes.

    VERIFY_MAX_ATTEMPTS = 5
    # After 5 wrong tries, the customer must ask for a new code (stops guessing).
    STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "")
    STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")
    #it uses to SIGN webhook messages (starts with whsec_).
    CURRENCY = "myr"
    # using myr for testing as i'm in malaysia, but this can be changed to somaliland shilling when is needed.
    PAYMENT_HOLD_HOURS = 12
    #after approval the user has 12 hours to pay the deposit, if not it will be cancelled due to the rules.
    REFUND_RULES = [(30, 100), (14, 50)]
    RESCHEDULE_FEE = 100

    

class TestConfig(Config):
    # (Config) = "start with everything from Config, then change these settings for tests".
    TESTING = True
    # Flask's test mode: errors show clearly instead of the error page.

    SQLALCHEMY_DATABASE_URI = "sqlite://"
    # No file name = a database that lives ONLY in memory and disappears after each test.
    # Your real hoolka.db is never touched.

    WTF_CSRF_ENABLED = False
    # Tests send forms directly, without opening the page first, so they can't have tokens.
    # CSRF stays ON for the real app.

    SECRET_KEY = "test-secret"
    STRIPE_SECRET_KEY = "sk_test_fake"
    STRIPE_WEBHOOK_SECRET = "whsec_test_secret"
    # Fake keys: tests never contact the real Stripe.