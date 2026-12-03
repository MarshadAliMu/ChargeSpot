"""Admin dashboard. Management and report pages are added in stage 3."""
from flask import Blueprint, render_template

from auth import admin_required
from models import Charger, ChargerStatus, ChargingStation, Driver, StationStatus

bp = Blueprint("admin", __name__, url_prefix="/admin")

# page key -> (title, required permission)
SECTIONS = {
    "stations": ("Stations and Chargers", "manage_stations"),
    "accounts": ("Accounts and Roles", "manage_accounts"),
    "reports": ("Reports", "view_reports"),
    "backups": ("Backups", "manage_backups"),
}


@bp.app_context_processor
def inject_sections():
    return {"admin_sections": SECTIONS}


@bp.route("/")
@admin_required("view_dashboard")
def dashboard():
    stats = [
        ("Active stations",
         ChargingStation.query.filter_by(status=StationStatus.ACTIVE).count()),
        ("Chargers", Charger.query.count()),
        ("Out of service",
         Charger.query.filter_by(status=ChargerStatus.OUT_OF_SERVICE).count()),
        ("Drivers", Driver.query.count()),
    ]
    return render_template("admin/dashboard.html", stats=stats)


def add_section(key, title, permission):
    @admin_required(permission)
    def view():
        return render_template("admin/section.html", title=title)
    bp.add_url_rule(f"/{key}", key, view)


for _key, (_title, _permission) in SECTIONS.items():
    add_section(_key, _title, _permission)
