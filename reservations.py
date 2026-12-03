"""Reservations: book (UC-06, UC-07), manage (UC-08), check in (UC-10) and pay (UC-11)."""
from datetime import datetime, timedelta

from flask import (Blueprint, abort, current_app, flash, g, redirect, render_template,
                   request, url_for)

import config
from auth import driver_required
from models import (db, Charger, ChargerStatus, DomainError, Payment, PaymentStatus,
                    Reservation, ReservationStatus, SessionStatus)

bp = Blueprint("reservations", __name__, url_prefix="/reservations")

ACTIVE_STATUSES = (ReservationStatus.CONFIRMED, ReservationStatus.CHECKED_IN)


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


def booking_page(charger, reservation=None):
    """Shared by new booking and modification.

    GET with a time shows the summary (nothing is saved). POST confirms and saves.
    """
    data = request.form if request.method == "POST" else request.args
    exclude = reservation.reservationId if reservation else None
    now = datetime.now().replace(second=0, microsecond=0)
    start_text = data.get("start") or (
        reservation.startTime if reservation else now).strftime("%Y-%m-%dT%H:%M")
    default_minutes = int(reservation.estimatedDuration.total_seconds() // 60) if reservation else 60
    minutes = data.get("minutes", default=default_minutes, type=int)
    summary = error = None
    suggestions, others = [], []

    if "start" in data:
        try:
            try:
                start = datetime.fromisoformat(start_text).replace(tzinfo=None)
            except ValueError:
                raise DomainError("Enter a valid date and time.")
            if request.method == "POST":
                if reservation:
                    reservation.modify(start, minutes, charger.chargerId)
                    flash("Your reservation was changed. A new confirmation was sent.", "success")
                    return back_to(exclude)
                saved = g.user.reserveCharger(charger.chargerId, start, minutes)
                flash("Reservation confirmed. A booking confirmation was sent. It will be canceled "
                      f"automatically if you do not check in within {config.GRACE_MINUTES} minutes "
                      "of the start time.", "success")
                return back_to(saved.reservationId)
            Reservation.check(g.user, charger, start, minutes, exclude)
            summary = {"start": start, "minutes": minutes,
                       "cost": charger.estimateCost(minutes, g.user.vehicle)}
        except DomainError as problem:
            error = str(problem)
            # Suggest other times / chargers when the problem is availability (extension 4a)
            if "not available" in error or "currently" in error or "connector" in error:
                duration = timedelta(minutes=minutes)
                if "not available" in error:
                    suggestions = charger.nextFreeTimes(start, duration, exclude)
                others = [c for c in charger.station.chargers
                          if c.chargerId != charger.chargerId and not c.unavailableReason(
                              start, start + duration, g.user.vehicle, exclude)]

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
    charging = item.session
    progress = None
    if charging and charging.status == SessionStatus.CHARGING:
        energy, needed = charging.progress()
        progress = {"energy": energy, "needed": needed,
                    "percent": int(energy / needed * 100)}
    return render_template("reservations/detail.html", item=item, charging=charging,
                           progress=progress, demo=current_app.config["DEMO_TOOLS"])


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
    session = own_reservation(reservation_id).session
    if session is None or session.status != SessionStatus.COMPLETED:
        abort(400, "There is no completed session to pay for.")
    method = next((m for m in g.user.activeMethods
                   if m.paymentMethodId == request.form.get("method")), None)
    if method is None:
        flash("Select a payment method. You can add one in Payment Methods.", "error")
        return back_to(reservation_id)
    base, service = session.calculateCost()
    payment = session.payment or Payment(session=session, status=PaymentStatus.PENDING)
    if payment.status == PaymentStatus.PAID:
        flash("This session is already paid.", "error")
        return back_to(reservation_id)
    payment.paymentMethod = method
    payment.baseAmount, payment.serviceCharge = base, service
    payment.totalAmount = session.totalCost
    db.session.add(payment)
    db.session.commit()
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
