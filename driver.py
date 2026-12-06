"""Driver pages: profile (UC-02), vehicle (UC-03), payment methods (UC-04),
station search (UC-05), history (UC-13) and confirmations (UC-12)."""
import math
import re

from flask import (Blueprint, abort, flash, g, redirect, render_template, request, session,
                   url_for)

import analytics
from adapters import LOCATIONS, MapsAdapter
from auth import EMAIL_PATTERN, PHONE_PATTERN, driver_required, log_action
from models import (db, ACTIVE_STATUSES, Charger, ChargingStation, ConnectorType, DigitalConfirmation, PaymentMethod,
                    PaymentStatus, Reservation, SessionStatus,
                    StationStatus, User, Vehicle, ChargerStatus)

bp = Blueprint("driver", __name__, url_prefix="/driver")

CARD_TYPES = ["Mada", "Visa", "Mastercard"]
# What a driver can report about a charger (sent to the admin's Out of Service page)
PROBLEMS = ["Charger does not start", "Cable or connector is damaged",
            "Screen or card reader does not work", "Parking spot is blocked"]


def positive_number(text, name, errors):
    """A15: reject text and negative values with a clear message."""
    try:
        value = float(text)
    except ValueError:
        value = -1  # not a number
    if math.isfinite(value) and value >= 0:
        return value
    errors[name] = "Enter a number that is zero or more."
    return None


@bp.route("/")
@driver_required
def home():
    upcoming = sorted((r for r in g.user.reservations if r.status in ACTIVE_STATUSES),
                      key=lambda r: r.startTime)
    unpaid = [r for r in g.user.reservations
              if r.session and r.session.status == SessionStatus.COMPLETED
              and (not r.session.payment or r.session.payment.status != PaymentStatus.PAID)]
    return render_template("driver/home.html", upcoming=upcoming, unpaid=unpaid)


# ---------- UC-02 profile ----------
@bp.route("/profile", methods=["GET", "POST"])
@driver_required
def profile():
    user = g.user
    form = {f: request.form.get(f, getattr(user, f)).strip() for f in ("name", "email", "phone")}
    form["email"] = form["email"].lower()
    errors = {}
    if request.method == "POST":
        current = request.form.get("current", "")
        new = request.form.get("password", "")
        if len(form["name"]) < 2:
            errors["name"] = "Enter your full name (at least 2 characters)."
        if not EMAIL_PATTERN.match(form["email"]):
            errors["email"] = "Enter a valid e-mail address."
        elif User.query.filter(User.email == form["email"], User.userId != user.userId).first():
            errors["email"] = "Another account already uses this e-mail."
        if not PHONE_PATTERN.match(form["phone"]):
            errors["phone"] = "Enter a phone number of 9 to 15 digits."
        if new and len(new) < 8:
            errors["password"] = "The new password must be at least 8 characters."
        elif new and not user.login(current):
            errors["current"] = "The current password is not correct."
        if not errors:
            user.updateProfile(form["name"], form["email"], form["phone"])
            if new:
                user.setPassword(new)
            db.session.commit()
            flash("Your profile was updated.", "success")
            return redirect(url_for("driver.profile"))
    return render_template("driver/profile.html", form=form, errors=errors)


# ---------- UC-03 vehicle ----------
@bp.route("/vehicle", methods=["GET", "POST"])
@driver_required
def vehicle():
    car = g.user.vehicle
    form = {"plate": car.plateNumber if car else "",
            "battery": f"{car.batteryCapacityKWh:g}" if car else "",
            "connector": car.connectorType.name if car else ""}
    errors = {}
    if request.method == "POST":
        form = {f: request.form.get(f, "").strip() for f in form}
        plate = " ".join(form["plate"].upper().split())
        if not re.fullmatch(r"[A-Z0-9؀-ۿ ]{2,12}", plate):
            errors["plate"] = "Enter the plate number (2 to 12 letters and digits)."
        else:
            other = Vehicle.query.filter_by(plateNumber=plate).first()
            if other and other.driverId != g.user.userId:
                errors["plate"] = "This plate number is already registered."
        battery = positive_number(form["battery"], "battery", errors)
        if battery is not None and not 1 <= battery <= 300:
            errors["battery"] = "The battery capacity must be between 1 and 300 kWh."
        if form["connector"] not in ConnectorType.__members__:
            errors["connector"] = "Select a connector type."
        if not errors:
            if car is None:
                car = Vehicle(driver=g.user)
            car.updateDetails(plate, battery, ConnectorType[form["connector"]])
            db.session.add(car)
            db.session.commit()
            flash("Your vehicle was saved.", "success")
            return redirect(url_for("driver.home"))
    return render_template("driver/vehicle.html", form=form, errors=errors,
                           connectors=ConnectorType)


# ---------- UC-04 payment methods ----------
def own_method(method_id):
    method = db.session.get(PaymentMethod, method_id)
    if method is None or method not in g.user.activeMethods:
        abort(404, "This payment method does not exist.")
    return method


@bp.route("/payments", methods=["GET", "POST"])
@bp.route("/payments/<method_id>", methods=["GET", "POST"])
@driver_required
def payments(method_id=None):
    editing = own_method(method_id) if method_id else None
    errors = {}
    if request.method == "POST":
        card_type = request.form.get("type", "")
        number = request.form.get("number", "").replace(" ", "")
        if card_type not in CARD_TYPES:
            errors["type"] = "Select the card type."
        if (number or not editing) and not re.fullmatch(r"[0-9]{16}", number):
            errors["number"] = "Enter a card number of exactly 16 digits."
        if not errors:
            method = editing or PaymentMethod(driver=g.user)
            method.manage(type=card_type, cardNumber=number or None)
            db.session.add(method)
            db.session.commit()
            flash("The payment method was saved.", "success")
            return redirect(url_for("driver.payments"))
    return render_template("driver/payments.html", editing=editing, errors=errors,
                           card_types=CARD_TYPES)


@bp.route("/payments/<method_id>/delete", methods=["POST"])
@driver_required
def delete_payment(method_id):
    method = own_method(method_id)
    # The report (D3.1): the driver must always keep at least one payment method.
    if len(g.user.activeMethods) == 1:
        flash("You cannot delete your only payment method. Add another card first, or edit this one.",
              "error")
    else:
        method.manage(remove=True)
        db.session.commit()
        flash("The payment method was deleted.", "success")
    return redirect(url_for("driver.payments"))


# ---------- UC-05 search ----------
def selected_place():
    """Where the driver is: a place from the list, or the phone's real GPS position."""
    place = request.args.get("location", "imsiu")
    if place == "gps" and "gps" in session:
        latitude, longitude = session["gps"]
        return place, latitude, longitude
    if place not in LOCATIONS:
        place = "imsiu"
    name, latitude, longitude = LOCATIONS[place]
    return place, latitude, longitude


@bp.route("/stations")
@driver_required
def stations():
    args = request.args
    place, latitude, longitude = selected_place()
    connector = ConnectorType.__members__.get(args.get("connector", ""))
    errors = {}
    price = positive_number(args["price"], "price", errors) if args.get("price") else None
    distance = positive_number(args["distance"], "distance", errors) if args.get("distance") else None
    results = [] if errors else g.user.searchStations(
        latitude, longitude, connector, price, distance, args.get("available") == "1")
    return render_template("driver/stations.html", results=results, errors=errors,
                           locations=LOCATIONS, place=place, connectors=ConnectorType,
                           me=(latitude, longitude))


@bp.route("/location", methods=["POST"])
@driver_required
def real_location():
    """The browser sent the phone's real GPS position (button "Use my real location")."""
    try:
        latitude = float(request.form.get("lat", ""))
        longitude = float(request.form.get("lng", ""))
    except ValueError:
        latitude = longitude = math.nan  # "not a number" fails the check below
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        flash("Your location could not be read. Choose a place from the list.", "error")
        return redirect(url_for("driver.stations"))
    session["gps"] = [latitude, longitude]  # kept until the driver logs out
    return redirect(url_for("driver.stations", location="gps"))


@bp.route("/stations/<station_id>")
@driver_required
def station(station_id):
    """Chargers of one station (Table 6, step 2)."""
    item = db.session.get(ChargingStation, station_id)
    if item is None or item.status != StationStatus.ACTIVE:
        abort(404, "This station is not available.")
    place, latitude, longitude = selected_place()
    distance = MapsAdapter.distance_km(latitude, longitude, item.latitude, item.longitude)
    chargers = sorted((c for c in item.chargers if c.status != ChargerStatus.OUT_OF_SERVICE),
                      key=lambda c: (c.connectorType.name, c.pricePerKWh))
    booked = {c.chargerId: sorted((r for r in c.reservations if r.status in ACTIVE_STATUSES),
                                  key=lambda r: r.startTime) for c in chargers}
    return render_template("driver/station.html", station=item, chargers=chargers,
                           distance=distance, booked=booked, problems=PROBLEMS, place=place)


@bp.route("/chargers/<charger_id>/report", methods=["POST"])
@driver_required
def report_problem(charger_id):
    """The driver reports a broken charger. It goes to the admin's Out of Service page."""
    charger = db.session.get(Charger, charger_id)
    if charger is None:
        abort(404, "This charger does not exist.")
    problem = request.form.get("problem")
    if problem not in PROBLEMS:
        flash("Choose what is wrong with the charger.", "error")
    else:
        charger.flagForInspection("Driver report: " + problem)  # the same problem is kept once
        log_action(g.user, "PROBLEM_REPORTED", "Charger", charger.chargerId)
        db.session.commit()
        flash("Thank you. Your report was sent to the station team.", "success")
    return redirect(url_for("driver.station", station_id=charger.stationId,
                            location=request.form.get("location"),
                            _anchor="c-" + charger.shortId))


# ---------- UC-12 / UC-13 history ----------
@bp.route("/history")
@driver_required
def history():
    reservations = (Reservation.query.filter_by(driverId=g.user.userId)
                    .order_by(Reservation.startTime.desc()).all())
    confirmations = (DigitalConfirmation.query.join(Reservation)
                     .filter(Reservation.driverId == g.user.userId)
                     .order_by(DigitalConfirmation.generatedAt.desc()).all())
    sessions = [r.session for r in reservations
                if r.session and r.session.status == SessionStatus.COMPLETED]
    return render_template("driver/history.html", confirmations=confirmations,
                           past=[r for r in reservations if r.status not in ACTIVE_STATUSES],
                           sessions=sessions, impact=analytics.driver_impact(sessions))


@bp.route("/confirmations/<confirmation_id>")
@driver_required
def confirmation(confirmation_id):
    item = db.session.get(DigitalConfirmation, confirmation_id)
    if item is None or item.reservation.driverId != g.user.userId:
        abort(404, "This confirmation does not exist.")
    return render_template("driver/confirmation.html", item=item)
