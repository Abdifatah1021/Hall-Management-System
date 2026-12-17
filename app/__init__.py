from flask import Flask, render_template, flash, redirect, request, url_for
from flask_wtf.csrf import CSRFError
from config import Config

from .extensions import db, login_manager, migrate, csrf


def create_app(config_class=Config):
    # config_class=Config: the normal app uses Config, and tests pass TestConfig instead.
    app = Flask(__name__)
    app.config.from_object(config_class)

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)

    from .utils import format_rm
    app.add_template_filter(format_rm, "rm")

    from .blueprints.public import bp as public_bp
    from .blueprints.booking import bp as booking_bp
    from .blueprints.auth import bp as auth_bp
    from .blueprints.admin import bp as admin_bp
    from .blueprints.webhooks import bp as webhooks_bp
    app.register_blueprint(public_bp)
    app.register_blueprint(booking_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(webhooks_bp)
    csrf.exempt(webhooks_bp)

    @app.errorhandler(404)
    def page_not_found(error):
        return render_template("404.html"), 404
    
    @app.errorhandler(CSRFError)
    # Runs when a form arrives without a valid token.
    def csrf_failed(error):
        flash("Your form expired or was not valid. Please try again.")
        return redirect(request.referrer or url_for("public.home"))

    from . import models

    @app.cli.command("seed")
    def seed_command():
        from .seed import seed_halls
        seed_halls()
        print("Seed finished.")

    @app.cli.command("create-admin")
    def create_admin_command():
        import click
        from .models import User

        first_name = click.prompt("First name")
        last_name = click.prompt("Last name")
        phone = click.prompt("Phone (with country code)").replace(" ", "").replace("-", "")
        password = click.prompt("Password", hide_input=True, confirmation_prompt=True)

        if len(password) < 8:
            print("Password must be at least 8 characters. Nothing was saved.")
            return

        user = db.session.scalar(db.select(User).filter_by(phone=phone))
        if user is None:
            user = User(first_name=first_name, last_name=last_name, phone=phone)
            db.session.add(user)

        user.role = "admin"
        user.phone_verified = True
        user.set_password(password)
        db.session.commit()
        print(f"{user.full_name} is now an admin.")

    return app