from flask import Blueprint, render_template, request, redirect, url_for, flash, current_app, session
from flask_login import login_user, logout_user, current_user, login_required
# current_app (to read settings) and login_required.

from ..extensions import db
from ..models import User
from ..sms import send_sms
from ..audit import log

bp = Blueprint("auth", __name__)


def clean_phone(raw):
    phone = raw.replace(" ", "").replace("-", "")
    return phone


def send_verification(user):
    minutes = current_app.config["VERIFY_CODE_MINUTES"]
    code = user.new_verify_code(minutes)
    db.session.commit()
    send_sms(user.phone, f"Your Hoolka code is {code}. It expires in {minutes} minutes.")


@bp.route("/signup", methods=["GET", "POST"])
def signup():
    if current_user.is_authenticated:
        return redirect(url_for("public.home"))

    if request.method == "POST":
        form = request.form
        errors = []

        first_name = form.get("first_name", "").strip()
        last_name = form.get("last_name", "").strip()
        phone = clean_phone(form.get("phone", ""))
        password = form.get("password", "")
        confirm = form.get("confirm", "")

        if not first_name:
            errors.append("First name is required.")
        if not last_name:
            errors.append("Last name is required.")

        digits = phone.lstrip("+")
        if not digits.isdigit() or not 7 <= len(digits) <= 15:
            errors.append("Enter a valid phone number, e.g. +60123456789.")
        elif db.session.scalar(db.select(User).filter_by(phone=phone)):
            errors.append("An account with this phone number already exists.")

        if len(password) < 8:
            errors.append("Password must be at least 8 characters.")
        if password != confirm:
            errors.append("The two passwords don't match.")

        if errors:
            return render_template("signup.html", errors=errors, form=form)

        user = User(first_name=first_name, last_name=last_name, phone=phone)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()

        login_user(user)
        send_verification(user)
        flash(f"Welcome, {user.first_name}! We sent a 6-digit code to {user.phone}.")
        return redirect(url_for("auth.verify"))

    return render_template("signup.html", errors=[], form={})


@bp.route("/signin", methods=["GET", "POST"])
def signin():
    if current_user.is_authenticated:
        return redirect(url_for("public.home"))

    if request.method == "POST":
        form = request.form
        phone = clean_phone(form.get("phone", ""))
        password = form.get("password", "")

        user = db.session.scalar(db.select(User).filter_by(phone=phone))

        if user is None or not user.check_password(password):
            return render_template(
                "signin.html",
                errors=["Wrong phone number or password."],
                form=form,
            )

        login_user(user, remember=bool(form.get("remember")))
        flash(f"Welcome back, {user.first_name}.")

        next_page = request.args.get("next")
        if next_page and next_page.startswith("/") and not next_page.startswith("//"):
            return redirect(next_page)
        return redirect(url_for("public.home"))

    return render_template("signin.html", errors=[], form={})


@bp.route("/signout", methods=["POST"])
def signout():
    logout_user()
    flash("You have signed out.")
    return redirect(url_for("public.home"))


@bp.route("/verify", methods=["GET", "POST"])
@login_required
def verify():
    if current_user.phone_verified:
        return redirect(url_for("public.home"))

    if request.method == "POST":
        code = request.form.get("code", "").strip()
        max_attempts = current_app.config["VERIFY_MAX_ATTEMPTS"]
        error = None

        if current_user.verify_attempts >= max_attempts:
            error = "Too many wrong tries. Please send a new code."
        elif current_user.verify_code_expired():
            error = "This code has expired. Please send a new code."
        elif not current_user.check_verify_code(code):
            current_user.verify_attempts += 1
            db.session.commit()
            tries_left = max_attempts - current_user.verify_attempts
            error = f"Wrong code. {tries_left} tries left."

        if error:
            return render_template("verify.html", errors=[error])

        current_user.phone_verified = True
        current_user.verify_code_hash = None
        current_user.verify_code_expires_at = None
        db.session.commit()
        flash("Your phone number is verified.")
        return redirect(url_for("public.home"))

    return render_template("verify.html", errors=[])


@bp.route("/verify/resend", methods=["POST"])
@login_required
def resend_code():
    if not current_user.phone_verified:
        send_verification(current_user)
        flash(f"We sent a new code to {current_user.phone}.")
    return redirect(url_for("auth.verify"))

@bp.route("/account", methods=["GET", "POST"])
@login_required
def account():
    if request.method == "POST":
        first_name = request.form.get("first_name", "").strip()
        last_name = request.form.get("last_name", "").strip()

        errors = []
        if not first_name:
            errors.append("First name is required.")
        if not last_name:
            errors.append("Last name is required.")

        if errors:
            return render_template("account.html", errors=errors, form=request.form)

        current_user.first_name = first_name
        current_user.last_name = last_name
        db.session.commit()
        flash("Your details are saved.")
        return redirect(url_for("auth.account"))

    form = {"first_name": current_user.first_name, "last_name": current_user.last_name}
    return render_template("account.html", errors=[], form=form)

def check_new_password(password, confirm):
    # The rules for a new password, written once and used by BOTH change and reset.
    errors = []
    if len(password) < 8:
        errors.append("The new password must be at least 8 characters.")
    if password != confirm:
        errors.append("The two new passwords don't match.")
    return errors


@bp.route("/account/password", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        current = request.form.get("current_password", "")
        new = request.form.get("new_password", "")
        confirm = request.form.get("confirm", "")

        errors = []
        if not current_user.check_password(current):
            # Asking for the current password stops someone who finds your phone unlocked,
            # already signed in, from changing it.
            errors.append("Your current password is wrong.")
        errors += check_new_password(new, confirm)
        # += adds the items from the second list onto the first.

        if errors:
            return render_template("change_password.html", errors=errors)

        current_user.set_password(new)
        log("Password changed")
        db.session.commit()
        send_sms(current_user.phone, "Your Hoolka password was changed. If this wasn't you, contact us now.")
        # A security alert: if someone else changed it, the real owner finds out straight away.
        flash("Your password is changed.")
        return redirect(url_for("auth.account"))

    return render_template("change_password.html", errors=[])


@bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if current_user.is_authenticated:
        # Already signed in? Changing the password is the right page.
        return redirect(url_for("auth.change_password"))

    if request.method == "POST":
        phone = clean_phone(request.form.get("phone", ""))
        user = db.session.scalar(db.select(User).filter_by(phone=phone))

        if user is not None:
            minutes = current_app.config["VERIFY_CODE_MINUTES"]
            code = user.new_verify_code(minutes)
            db.session.commit()
            send_sms(user.phone, f"Your Hoolka password reset code is {code}. "
                                 f"It expires in {minutes} minutes.")

        session["reset_phone"] = phone
        # Remember which number is being reset, for the next page.
        flash("If an account uses that number, we sent it a 6-digit code.")
        # The SAME message whether the account exists or not. Otherwise strangers could type
        # numbers to find out who has an account.
        return redirect(url_for("auth.reset_password"))

    return render_template("forgot_password.html")


@bp.route("/reset-password", methods=["GET", "POST"])
def reset_password():
    phone = session.get("reset_phone")
    if not phone:
        # Nobody asked for a code yet: go to the first step.
        return redirect(url_for("auth.forgot_password"))

    if request.method == "POST":
        code = request.form.get("code", "").strip()
        new = request.form.get("new_password", "")
        confirm = request.form.get("confirm", "")
        user = db.session.scalar(db.select(User).filter_by(phone=phone))
        max_attempts = current_app.config["VERIFY_MAX_ATTEMPTS"]

        errors = check_new_password(new, confirm)
        if user is None:
            errors.append("That code is wrong.")
            # Unknown number: the same message as a wrong code, so nothing is revealed.
        elif user.verify_attempts >= max_attempts:
            errors.append("Too many wrong tries. Please ask for a new code.")
        elif user.verify_code_expired():
            errors.append("That code has expired. Please ask for a new one.")
        elif not errors and not user.check_verify_code(code):
            # The code is only checked (and a wrong one counted) when the passwords are fine.
            user.verify_attempts += 1
            db.session.commit()
            errors.append("That code is wrong.")

        if errors:
            return render_template("reset_password.html", errors=errors, phone=phone)

        user.set_password(new)
        user.verify_code_hash = None
        user.verify_code_expires_at = None
        # The code is used up and can never work again.
        user.phone_verified = True
        # They just proved they have this phone.
        log("Password reset", details=user.phone)
        db.session.commit()
        session.pop("reset_phone", None)
        # Forget the phone: the reset is finished.
        send_sms(user.phone, "Your Hoolka password was reset. If this wasn't you, contact us now.")
        flash("Your password is reset. Please sign in with your new password.")
        return redirect(url_for("auth.signin"))

    return render_template("reset_password.html", errors=[], phone=phone)