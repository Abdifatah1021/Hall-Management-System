from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_user, logout_user, current_user
from ..extensions import db
from ..models import User

bp = Blueprint("auth", __name__)

def clean_phone(raw):
    phone = raw.replace(" ", "").replace("-", "")
    return phone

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
#searches for the number in the database, if it finds one, message appears saying that the number is already in use.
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
        flash(f"Welcome, {user.first_name}! Your account is ready.")
        return redirect(url_for("public.home"))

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


@bp.route("/signout")
def signout():
    logout_user()
    flash("You have signed out.")
    return redirect(url_for("public.home"))