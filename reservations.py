"""Reservations. Booking, check-in and payment are added in stage 2."""
from flask import Blueprint, g, render_template

from auth import driver_required
from models import Reservation

bp = Blueprint("reservations", __name__, url_prefix="/reservations")


@bp.route("/")
@driver_required
def index():
    items = (Reservation.query.filter_by(driverId=g.user.userId)
             .order_by(Reservation.startTime.desc()).all())
    return render_template("reservations/index.html", reservations=items)
