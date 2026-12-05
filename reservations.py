"""Reservations: book (UC-06, UC-07), manage (UC-08), check in (UC-10) and pay (UC-11)."""
from datetime import datetime, timedelta

from flask import (Blueprint, abort, current_app, flash, g, jsonify, redirect,
                   render_template, request, url_for)

import config
import translations as tr
from auth import driver_required
from models import (db, ACTIVE_STATUSES, Charger, DomainError, Payment, PaymentStatus,
                    Reservation, ReservationStatus, SessionStatus, lock_charger)

bp = Blueprint("reservations", __name__, url_prefix="/reservations")


def own_reservation(reservation_id):
    item = db.session.get(Reservation, reservation_id)
    if item is None or item.driverId != g.user.userId:
        abort(404, "This reservation does not exist.")
    return item


def get_charger(charger_id):
    charger = db.session.get(Charger, charger_id)
    if charger is None:
        abort(404, "This charger does not exist.")
    return charger


def back_to(reservation_id):
    return redirect(url_for("reservations.detail", reservation_id=reservation_id))


@bp.route("/")
@driver_required
def index():
    items = (Reservation.query.filter_by(driverId=g.user.userId)
             .order_by(Reservation.startTime.desc()).all())
    return render_template("reservations/index.html",
                           active=[r for r in reversed(items) if r.status in ACTIVE_STATUSES],
                           past=[r for r in items if r.status not in ACTIVE_STATUSES])


def read_start_time(text):
    """Turn the text of the date field into a datetime."""
    try:
        return datetime.fromisoformat(text).replace(tzinfo=None)
    except ValueError:
        raise DomainError("Enter a valid date and time.")


def save_booking(charger, reservation, start, minutes):
    """Confirm a new reservation, or save the changes to an existing one."""
    if reservation:
        reservation_id = reservation.reservationId
        reservation.modify(start, minutes, charger.chargerId)
        flash("Your reservation was changed. A new confirmation was sent.", "success")
    else:
        saved = g.user.reserveCharger(charger.chargerId, start, minutes)
        reservation_id = saved.reservationId
        flash("Reservation confirmed. A booking confirmation was sent. It will be canceled "
              f"automatically if you do not check in within {config.GRACE_MINUTES} minutes "
              "of the start time.", "success")
    return back_to(reservation_id)


def find_alternatives(charger, error, start, minutes, exclude):
    """Table 6, extension 4a: other times, or other chargers at the same station."""
    times, others = [], []
    charger_problem = ("not available" in error or "currently" in error
                       or "connector" in error)
    if not charger_problem:
        return times, others  # for example a past time: nothing to suggest

    duration = timedelta(minutes=minutes)
    if "not available" in error:
        times = charger.nextFreeTimes(start, duration, exclude)
    for other in charger.station.chargers:
        if other.chargerId == charger.chargerId:
            continue
        if other.unavailableReason(start, start + duration, g.user.vehicle, exclude) is None:
            others.append(other)
    return times, others


def booking_page(charger, reservation=None):
    """Shared by new booking and modification.

    GET with a time shows the summary (nothing is saved). POST confirms and saves.
    """
    data = request.form if request.method == "POST" else request.args
    exclude = reservation.reservationId if reservation else None

    # Values shown in the form before the driver types anything
    if reservation:
        default_start = reservation.startTime
        default_minutes = int(reservation.estimatedDuration.total_seconds() // 60)
    else:
        default_start = datetime.now()
        default_minutes = 60
    start_text = data.get("start") or default_start.strftime("%Y-%m-%dT%H:%M")
    minutes = data.get("minutes", default=default_minutes, type=int)
    summary = error = None
    suggestions, others = [], []

    if "start" in data:
        start = None
        try:
            start = read_start_time(start_text)
            if request.method == "POST":  # step 2: the driver confirmed
                return save_booking(charger, reservation, start, minutes)
            # step 1: only check and show the summary
            Reservation.check(g.user, charger, start, minutes, exclude)
            summary = {"start": start, "minutes": minutes,
                       "cost": charger.estimateCost(minutes, g.user.vehicle)}
        except DomainError as problem:
            error = str(problem)
            if start:
                suggestions, others = find_alternatives(charger, error, start, minutes, exclude)

    return render_template("reservations/book.html", charger=charger, reservation=reservation,
                           start_text=start_text, minutes=minutes, durations=config.DURATIONS,
                           summary=summary, error=error, suggestions=suggestions, others=others)


@bp.route("/new/<charger_id>", methods=["GET", "POST"])
@driver_required
def new(charger_id):
    return booking_page(get_charger(charger_id))


@bp.route("/<reservation_id>/modify", methods=["GET", "POST"])
@driver_required
def modify(reservation_id):
    item = own_reservation(reservation_id)
    if not item.canChange:
        flash("A reservation can only be changed before its start time.", "error")
        return back_to(reservation_id)
    charger_id = request.values.get("charger", item.chargerId)
    charger = get_charger(charger_id)
    if charger.stationId != item.charger.stationId:
        abort(400, "Choose a charger at the same station.")
    return booking_page(charger, item)


@bp.route("/<reservation_id>")
@driver_required
def detail(reservation_id):
    item = own_reservation(reservation_id)
    return render_template("reservations/detail.html", item=item, charging=item.session,
                           progress=charging_numbers(item), now=datetime.now(),
                           demo=current_app.config["DEMO_TOOLS"])


def charging_numbers(item):
    """Live numbers of a running session, or None when the car is not charging."""
    charging = item.session
    if charging is None or charging.status != SessionStatus.CHARGING:
        return None
    energy, needed = charging.progress()
    battery = item.driver.vehicle.batteryCapacityKWh
    level = (config.START_BATTERY_LEVEL + energy / battery) * 100  # the car arrives at 20%
    cost = round(energy * item.charger.pricePerKWh + config.SERVICE_CHARGE, 2)
    return {"energy": energy, "needed": needed, "level": min(100, int(level)), "cost": cost}


@bp.route("/<reservation_id>/progress.json")
@driver_required
def progress_json(reservation_id):
    """Read every 2 seconds by static/app.js to move the battery on the charging page."""
    numbers = charging_numbers(own_reservation(reservation_id))
    if numbers is None:
        return jsonify(charging=False)
    return jsonify(charging=True, level=numbers["level"],
                   energy=tr.format_energy(numbers["energy"]),
                   cost=tr.format_money(numbers["cost"]))


@bp.route("/<reservation_id>/cancel", methods=["POST"])
@driver_required
def cancel(reservation_id):
    try:
        own_reservation(reservation_id).cancel()
        flash("Your reservation was canceled.", "success")
    except DomainError as problem:
        flash(str(problem), "error")
    return back_to(reservation_id)


@bp.route("/<reservation_id>/check-in", methods=["POST"])
@driver_required
def check_in(reservation_id):
    try:
        g.user.checkIn(own_reservation(reservation_id))
        flash("You are checked in. Charging has started.", "success")
    except DomainError as problem:
        flash(str(problem), "error")
    return back_to(reservation_id)


@bp.route("/<reservation_id>/disconnect", methods=["POST"])
@driver_required
def disconnect(reservation_id):
    item = own_reservation(reservation_id)
    if item.session:
        item.session.complete()
        flash("Charging has ended. Please pay for your session.", "success")
    return back_to(reservation_id)


@bp.route("/<reservation_id>/pay", methods=["POST"])
@driver_required
def pay(reservation_id):
    item = own_reservation(reservation_id)
    # Lock first, so two clicks on "Pay" at the same moment can never charge twice.
    # The lock is kept until payment.process() saves the result.
    db.session.rollback()
    lock_charger(item.chargerId)
    session = item.session
    if session is None or session.status != SessionStatus.COMPLETED:
        db.session.rollback()
        abort(400, "There is no completed session to pay for.")
    if session.payment and session.payment.status == PaymentStatus.PAID:
        db.session.rollback()
        flash("This session is already paid.", "error")
        return back_to(reservation_id)
    method = next((m for m in g.user.activeMethods
                   if m.paymentMethodId == request.form.get("method")), None)
    if method is None:
        db.session.rollback()
        flash("Select a payment method. You can add one in Payment Methods.", "error")
        return back_to(reservation_id)
    base, service = session.calculateCost()
    payment = session.payment or Payment(session=session)
    payment.status = PaymentStatus.PENDING
    payment.paymentMethod = method
    payment.baseAmount, payment.serviceCharge = base, service
    payment.totalAmount = session.totalCost
    db.session.add(payment)
    if payment.process():
        flash("Payment successful. A payment confirmation was sent.", "success")
    else:
        flash("The payment was declined. Your session is saved; try another payment method.",
              "error")
    return back_to(reservation_id)


@bp.route("/<reservation_id>/demo-no-show", methods=["POST"])
@driver_required
def demo_no_show(reservation_id):
    """Demo only: move the start time back so the 15-minute rule can be shown quickly."""
    item = own_reservation(reservation_id)
    if not current_app.config["DEMO_TOOLS"] or item.status != ReservationStatus.CONFIRMED:
        abort(404)
    item.startTime = datetime.now() - timedelta(minutes=item.gracePeriodMinutes + 1)
    db.session.commit()
    if item.releaseNoShow():
        flash("The grace period passed without check-in, so the reservation was canceled "
              "and you were notified.", "error")
    return back_to(reservation_id)
