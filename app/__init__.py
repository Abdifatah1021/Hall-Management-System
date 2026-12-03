from flask import Flask, render_template
from config import Config
from .extensions import db, login_manager, migrate

def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    db.init_app(app)
    migrate.init_app(app, db)
    # Connects the database to the app and Flask-Migrate to the app and database.
    login_manager.init_app(app)

    from .utils import format_rm
    app.add_template_filter(format_rm, "rm")

    from .blueprints.public import bp as public_bp
    from .blueprints.booking import bp as booking_bp
    from .blueprints.auth import bp as auth_bp
    app.register_blueprint(public_bp)
    app.register_blueprint(booking_bp)
    app.register_blueprint(auth_bp)

    @app.errorhandler(404)
    def page_not_found(error):
        return render_template("404.html"), 404

    from . import models

    @app.cli.command("seed")
    def seed_command():
        from .seed import seed_halls
        seed_halls()
        print("Seed finished.")

    return app