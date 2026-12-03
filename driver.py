"""Driver pages. Search, vehicle, payment methods and history are added in stage 2."""
from flask import Blueprint, render_template

from auth import driver_required

bp = Blueprint("driver", __name__, url_prefix="/driver")


@bp.route("/")
@driver_required
def home():
    return render_template("driver/home.html")
