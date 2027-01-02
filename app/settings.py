from flask import current_app

from .extensions import db
from .models import Setting

SETTINGS = {
    # Every setting the owner can change
    "DEPOSIT_PERCENT": ("Deposit (% of the total price)", 1, 100),
    "PAYMENT_HOLD_HOURS": ("Hours the customer has to pay the deposit after approval", 1, 72),
    "MIN_EVENT_HOURS": ("Shortest event allowed (hours)", 1, 24),
    "MIN_DAYS_AHEAD": ("Customers must book at least this many days before the event", 0, 365),
    "MAX_MONTHS_AHEAD": ("Customers can book at most this many months ahead", 1, 24),
    "GAP_HOURS": ("Hours needed between two events in the same hall", 0, 24),
    "REFUND_FULL_DAYS": ("Full refund if cancelled at least this many days before", 0, 365),
    "REFUND_PARTIAL_DAYS": ("Partial refund if cancelled at least this many days before", 0, 365),
    "REFUND_PARTIAL_PERCENT": ("Partial refund (% of the deposit)", 0, 100),
    "RESCHEDULE_FEE": ("Reschedule fee (RM, 0 = free)", 0, 10000),
}

def default_values():
    # The factory defaults.
    c = current_app.config
    return {
        "DEPOSIT_PERCENT": round(c["DEPOSIT_RATE"] * 100),
        # config stores 0.35, but the page shows 35.
        "PAYMENT_HOLD_HOURS": c["PAYMENT_HOLD_HOURS"],
        "MIN_EVENT_HOURS": c["MIN_EVENT_HOURS"],
        "MIN_DAYS_AHEAD": c["MIN_DAYS_AHEAD"],
        "MAX_MONTHS_AHEAD": c["MAX_MONTHS_AHEAD"],
        "GAP_HOURS": c["GAP_HOURS"],
        "REFUND_FULL_DAYS": c["REFUND_RULES"][0][0],
        "REFUND_PARTIAL_DAYS": c["REFUND_RULES"][1][0],
        "REFUND_PARTIAL_PERCENT": c["REFUND_RULES"][1][1],
        "RESCHEDULE_FEE": c["RESCHEDULE_FEE"],
    }


def rules():
    # THE function every part of the app uses to read a rule.
    values = default_values()
    for setting in db.session.scalars(db.select(Setting)):
        if setting.key in values:
            values[setting.key] = int(setting.value)
            # The owner's saved value replaces the default.
            
    values["DEPOSIT_RATE"] = values["DEPOSIT_PERCENT"] / 100
    # 40 becomes 0.40: the same name and format the booking code already uses.
    values["REFUND_RULES"] = [
        (values["REFUND_FULL_DAYS"], 100),
        (values["REFUND_PARTIAL_DAYS"], values["REFUND_PARTIAL_PERCENT"]),
    ]
    # Rebuilt in the same shape as before, so refund_for() doesn't need to change.
    return values


def save_settings(form):
    # Checks the form. If everything is valid, stores the values and returns [].
    # Otherwise returns the list of errors and saves nothing.
    errors = []
    new_values = {}

    for key, (label, low, high) in SETTINGS.items():
        # Each item unpacks into its key and its (label, low, high).
        raw = form.get(key, "").strip()
        if not raw.isdigit() or not low <= int(raw) <= high:
            # low <= x <= high: Python can check "between" in one go.
            errors.append(f"{label}: enter a whole number from {low} to {high}.")
        else:
            new_values[key] = int(raw)

    if not errors and new_values["REFUND_PARTIAL_DAYS"] > new_values["REFUND_FULL_DAYS"]:
        errors.append("The partial-refund days can't be more than the full-refund days.")

    if errors:
        return errors

    for key, value in new_values.items():
        setting = db.session.get(Setting, key)
        # Find the stored row for this key (or None).
        if setting is None:
            db.session.add(Setting(key=key, value=str(value)))
        else:
            setting.value = str(value)
    return []
    # No commit here: the route commits, together with the audit log entry.