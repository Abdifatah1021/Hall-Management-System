from flask import Blueprint, render_template

from ..extensions import db
from ..models import Hall

bp = Blueprint("public", __name__)

@bp.route("/")
def home():
    return render_template("home.html")


@bp.route("/halls")
def halls():
    all_halls = db.session.scalars(db.select(Hall).order_by(Hall.id)).all()
    return render_template("halls.html", halls=all_halls)


@bp.route("/halls/<int:hall_id>")
def hall_detail(hall_id):
    hall = db.get_or_404(Hall, hall_id)
    return render_template("hall_detail.html", hall=hall)