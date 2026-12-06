"""Admin web dashboard: stations and chargers (UC-14, UC-15, UC-16), IoT simulator (UC-17),
monitoring (UC-18), reports (UC-19, UC-20), accounts and roles (UC-21), backups (UC-22)."""
import math
from datetime import date, datetime, timedelta

from flask import (Blueprint, Response, abort, current_app, flash, g, jsonify, redirect,
                   render_template, request, url_for)

import analytics
import scheduler
import settings
from auth import admin_required, validate_registration
from reservations import charging_numbers
from models import (db, AuditLog, BackupRecord, BackupType, Charger, ChargerIssue, ChargerStatus,
                    ChargingStation, ConnectorType, DomainError, Driver, IssueStatus,
                    PowerType, Report, ReportFormat, ReportType, Reservation,
                    ReservationStatus, Role, StationStatus, SystemAdmin, User)

bp = Blueprint("admin", __name__, url_prefix="/admin")

# Side menu: page -> (title, required permission, icon, other pages that belong to it)
SECTIONS = {
    "dashboard": ("Dashboard", "view_dashboard", "grid", ("admin.detail", "admin.live")),
    "stations": ("Stations and Chargers", "manage_stations", "plug",
                 ("admin.station", "admin.station_form", "admin.charger", "admin.station_qr")),
    "issues": ("Out of Service", "manage_chargers", "alert", ()),
    "reservations": ("Reservations", "manage_chargers", "calendar", ()),
    "iot": ("IoT Simulator", "manage_chargers", "radio", ()),
    "monitoring": ("Usage Monitoring", "view_dashboard", "activity", ()),
    "trends": ("Reservation Trends", "view_dashboard", "chart", ()),
    "reports": ("Reports", "view_reports", "file", ()),
    "accounts": ("Accounts and Roles", "manage_accounts", "users",
                 ("admin.account", "admin.new_admin")),
    "audit": ("Audit Log", "manage_accounts", "shield", ()),
    "backups": ("Backups", "manage_backups", "database", ()),
}
PERMISSION_NAMES = {
    "view_dashboard": "View dashboard", "manage_stations": "Manage stations",
    "manage_chargers": "Manage chargers", "manage_accounts": "Manage accounts",
    "manage_roles": "Manage roles", "view_reports": "View reports",
    "manage_backups": "Manage backups",
}
SUSPEND_REASONS = ["Unpaid sessions", "Repeated no-shows", "Misuse of the platform",
                   "Requested by the driver"]
PERIODS = {"daily": ("Daily (today)", 1), "weekly": ("Weekly (last 7 days)", 7),
           "monthly": ("Monthly (last 30 days)", 30), "custom": ("Custom dates", None)}


@bp.app_context_processor
def inject_sections():
    return {"admin_sections": SECTIONS, "permission_names": PERMISSION_NAMES}


def get_or_404(model, key):
    item = db.session.get(model, key)
    if item is None:
        abort(404, "This record does not exist.")
    return item


def download(content, mimetype, filename):
    return Response(content, mimetype=mimetype,
                    headers={"Content-Disposition": f"attachment; filename={filename}"})


# ---------- Validation (UC-16 / A15) ----------
def number(text, errors, field, name, low, high):
    """A specific message for every rejected value."""
    if not text.strip():
        errors[field] = f"{name} is required."
        return None
    try:
        value = float(text)
    except ValueError:
        value = math.nan  # "not a number"
    if not math.isfinite(value):
        errors[field] = f"{name} must be a number."
        return None
    if not low <= value <= high:
        errors[field] = f"{name} must be between {low} and {high}."
        return None
    return value


def validate_station(form, station_id=None):
    errors = {}
    if len(form["name"]) < 3:
        errors["name"] = "Station name is required (at least 3 characters)."
    if len(form["address"]) < 5:
        errors["address"] = "Street address is required (at least 5 characters)."
    lat = number(form["latitude"], errors, "latitude", "Latitude", -90, 90)
    lng = number(form["longitude"], errors, "longitude", "Longitude", -180, 180)
    if lat is not None and lng is not None:
        if ChargingStation.findDuplicate(lat, lng, station_id):
            errors["latitude"] = "A station already exists at this location."
    if errors:
        return errors, None
    return errors, (form["name"], form["address"], lat, lng)


def validate_charger(connector, power, price, errors, prefix=""):
    if connector not in ConnectorType.__members__:
        errors[prefix + "connector"] = "Select a connector type."
    if power not in PowerType.__members__:
        errors[prefix + "power"] = "Select AC or DC."
    value = number(price, errors, prefix + "price", "Price per kWh", 0.01, 1000)
    if value is not None and value != round(value, 2):
        errors[prefix + "price"] = "Price per kWh can have at most 2 decimal places."
    if any(key.startswith(prefix) for key in errors):
        return None
    return ConnectorType[connector], PowerType[power], value


# ---------- UC-18 dashboard ----------
def broken_chargers():
    """Chargers that are Out of Service or Unknown."""
    broken = [ChargerStatus.OUT_OF_SERVICE, ChargerStatus.UNKNOWN]
    return Charger.query.filter(Charger.status.in_(broken))


def summary():
    today = date.today()
    sessions = analytics.completed_sessions(today, today)
    return {
        "active": ChargingStation.query.filter_by(status=StationStatus.ACTIVE).count(),
        "sessions": len(sessions),
        "revenue": f"{analytics.total_revenue(sessions):.2f}",
        "out": broken_chargers().count(),
    }


@bp.route("/")
@admin_required("view_dashboard")
def dashboard():
    # How many chargers are in each status (for the coloured bar)
    status_counts = []
    for status in ChargerStatus:
        status_counts.append((status, Charger.query.filter_by(status=status).count()))
    return render_template("admin/dashboard.html", data=summary(), settings=settings.load(),
                           status_counts=status_counts)


@bp.route("/stats.json")
@admin_required("view_dashboard")
def stats():
    return jsonify(summary())


@bp.route("/live")
@admin_required("view_dashboard")
def live():
    """Live screen for a big screen or projector: every charger and the next reservations.

    static/app.js (part 16) asks for ?part=board every 5 seconds and swaps the board in.
    """
    now = datetime.now()
    tiles = {}
    for charger in Charger.query.all():
        mine = [r for r in charger.reservations
                if r.status == ReservationStatus.CONFIRMED and r.checkInDeadline >= now]
        charging = next((r for r in charger.reservations
                         if r.status == ReservationStatus.CHECKED_IN), None)
        numbers = charging_numbers(charging) if charging else None
        tiles[charger.chargerId] = {
            "level": numbers["level"] if numbers else None,
            "next": min(mine, key=lambda r: r.startTime) if mine else None}
    counts = {status.name: Charger.query.filter_by(status=status).count()
              for status in ChargerStatus}
    upcoming = (Reservation.query.filter(Reservation.status == ReservationStatus.CONFIRMED,
                                         Reservation.startTime >= now - timedelta(minutes=15))
                .order_by(Reservation.startTime).limit(6).all())
    board = {"stations": ChargingStation.query.order_by(ChargingStation.name).all(),
             "tiles": tiles, "counts": counts, "upcoming": upcoming, "data": summary(),
             "now": now}
    if request.args.get("part") == "board":
        return render_template("admin/live_board.html", **board)
    return render_template("admin/live.html", **board)


@bp.route("/refresh", methods=["POST"])
@admin_required("view_dashboard")
def refresh_interval():
    seconds = request.form.get("seconds", type=int)
    if seconds is None or not 5 <= seconds <= 3600:
        flash("The refresh interval must be between 5 and 3600 seconds.", "error")
    else:
        settings.save(refresh_seconds=seconds)
        flash("Refresh interval saved.", "success")
    return redirect(url_for("admin.dashboard"))


@bp.route("/detail/<kind>")
@admin_required("view_dashboard")
def detail(kind):
    """A5.3: the detailed view behind each dashboard statistic."""
    if kind == "active":
        title, headers = "Active stations", ["Station", "Address", "Chargers"]
        rows = [[s.name, s.streetAddress, len(s.chargers)] for s in
                ChargingStation.query.filter_by(status=StationStatus.ACTIVE)]
    elif kind in ("sessions", "revenue"):
        title = "Sessions completed today"
        headers = ["Ended", "Station", "Driver", "Energy (kWh)", "Total", "Payment"]
        rows = [[s.endTime.strftime("%H:%M"), s.reservation.charger.station.name,
                 s.reservation.driver.name, f"{s.energyDeliveredKWh:.2f}", f"{s.totalCost:.2f}",
                 s.payment.status.label if s.payment else "Not paid"]
                for s in analytics.completed_sessions(date.today(), date.today())]
    elif kind == "out":
        title, headers = "Out of service and unknown chargers", ["Station", "Charger", "Status"]
        rows = [[c.station.name, analytics.label(c), c.status.label]
                for c in broken_chargers()]
    else:
        abort(404)
    return render_template("admin/detail.html", title=title, headers=headers, rows=rows)


def selected_period():
    """Read start/end dates from the query string (default: last 30 days)."""
    today = date.today()
    try:
        start = date.fromisoformat(request.args.get("start") or str(today - timedelta(days=29)))
        end = date.fromisoformat(request.args.get("end") or str(today))
    except ValueError:
        return None, None, "Enter valid dates."
    if start > end:
        return None, None, "The start date must not be after the end date."
    if (end - start).days > 730:
        return None, None, "Choose a period of at most two years."
    return start, end, None


@bp.route("/monitoring")
@admin_required("view_dashboard")
def monitoring():
    values = settings.load()
    start, end, error = selected_period()
    low = request.args.get("low", values["usage_min_percent"], type=float)
    high = request.args.get("high", values["usage_max_percent"], type=float)
    if not 0 <= low < high <= 100:
        error = "Thresholds must satisfy 0 <= minimum < maximum <= 100."
    elif not error:
        settings.save(usage_min_percent=low, usage_max_percent=high)
    chargers = [] if error else analytics.charger_stats(start, end)
    return render_template("admin/monitoring.html", chargers=chargers, error=error, low=low,
                           high=high, start=start, end=end,
                           stations=analytics.station_stats(chargers) if chargers else [])


@bp.route("/trends")
@admin_required("view_dashboard")
def trends():
    days = request.args.get("days", 30, type=int)
    days = days if days in (30, 60, 90) else 30
    data = analytics.trends(days)
    if request.args.get("download"):
        headers, rows = analytics.trend_table(data)
        return download(analytics.to_csv(headers, rows), "text/csv", f"trends-{days}-days.csv")

    # The height of the tallest bar in the chart
    top = 1
    for day in data:
        total = day["kept"] + day["driver"] + day["noshow"] + day["admin"]
        top = max(top, total)
    headers, rows = analytics.trend_table(list(reversed(data)))  # newest first

    # Busy hours: the darkest cell of the heatmap is the busiest hour of the week
    grid = analytics.busy_hours(days)
    busiest = max((grid[day][hour], day, hour) for day in range(7) for hour in range(24))
    return render_template("admin/trends.html", data=data, days=days, top=top,
                           series=analytics.TREND_SERIES, headers=headers, rows=rows,
                           grid=grid, busiest=busiest, week=analytics.WEEK)


# ---------- UC-14 stations ----------
@bp.route("/stations")
@admin_required("manage_stations")
def stations():
    return render_template("admin/stations.html",
                           stations=ChargingStation.query.order_by(ChargingStation.name).all())


@bp.route("/stations/new", methods=["GET", "POST"])
@bp.route("/stations/<station_id>/edit", methods=["GET", "POST"])
@admin_required("manage_stations")
def station_form(station_id=None):
    station = get_or_404(ChargingStation, station_id) if station_id else None
    form = {"name": station.name, "address": station.streetAddress,
            "latitude": str(station.latitude), "longitude": str(station.longitude),
            "status": station.status.name} if station else \
        dict.fromkeys(("name", "address", "latitude", "longitude", "status"), "")
    errors = {}
    if request.method == "POST":
        form = {key: request.form.get(key, "").strip() for key in form}
        errors, values = validate_station(form, station_id)
        if not errors:
            try:
                if station:
                    station.manageDetails(*values, status=StationStatus.__members__.get(form["status"]))
                    g.user.manageInfrastructure(station, "STATION_UPDATED")
                    db.session.commit()
                    flash("Station updated.", "success")
                    return redirect(url_for("admin.station", station_id=station.stationId))
                name, address, lat, lng = values
                new = ChargingStation(name=name, streetAddress=address, latitude=lat,
                                      longitude=lng, status=StationStatus.INACTIVE)
                db.session.add(new)
                db.session.flush()
                g.user.manageInfrastructure(new, "STATION_CREATED")
                db.session.commit()
                flash("Station saved (Inactive). Now add its charger ports.", "success")
                return redirect(url_for("admin.station", station_id=new.stationId))
            except DomainError as problem:
                db.session.rollback()
                errors["status"] = str(problem)
    return render_template("admin/station_form.html", station=station, form=form, errors=errors)


@bp.route("/stations/<station_id>")
@admin_required("manage_stations")
def station(station_id):
    item = get_or_404(ChargingStation, station_id)
    history = (AuditLog.query.filter_by(entityType="ChargingStation", entityId=station_id)
               .order_by(AuditLog.timestamp.desc()).all())
    return render_template("admin/station.html", station=item, history=history,
                           connectors=ConnectorType, powers=PowerType, errors={}, form={})


@bp.route("/stations/<station_id>/qr")
@admin_required("manage_stations")
def station_qr(station_id):
    """QR codes to print and stick on the chargers. Scanning one opens the driver's reservation."""
    item = get_or_404(ChargingStation, station_id)
    codes = [(charger, url_for("reservations.at_charger", charger_id=charger.chargerId,
                               _external=True)) for charger in item.chargers]
    return render_template("admin/qr.html", station=item, codes=codes)


@bp.route("/stations/<station_id>/delete", methods=["POST"])
@admin_required("manage_stations")
def delete_station(station_id):
    item = get_or_404(ChargingStation, station_id)
    try:
        result = item.remove()
        g.user.log(f"STATION_{result.upper()}: {item.name}", "ChargingStation", station_id)
        db.session.commit()
        flash(f"Station {result}.", "success")
        return redirect(url_for("admin.stations"))
    except DomainError as problem:
        db.session.rollback()
        flash(str(problem), "error")
        return redirect(url_for("admin.station", station_id=station_id))


# ---------- UC-15 chargers ----------
@bp.route("/stations/<station_id>/chargers", methods=["POST"])
@admin_required("manage_chargers")
def add_chargers(station_id):
    """A3.2: several ports can be added at once; empty rows are ignored."""
    item = get_or_404(ChargingStation, station_id)
    errors, valid = {}, []
    for row in range(4):
        values = [request.form.get(f"{row}-{key}", "").strip()
                  for key in ("connector", "power", "price")]
        if any(values):
            charger = validate_charger(*values, errors, prefix=f"{row}-")
            if charger:
                valid.append((*charger, request.form.get(f"{row}-checked") == "1"))
    if not errors and not valid:
        errors["0-price"] = "Fill in at least one charger port."
    if errors:
        history = AuditLog.query.filter_by(entityId=station_id).all()
        return render_template("admin/station.html", station=item, history=history,
                               connectors=ConnectorType, powers=PowerType, errors=errors,
                               form=request.form)
    for values in valid:
        charger = item.addCharger(*values)
        db.session.flush()
        g.user.manageInfrastructure(charger, "CHARGER_ADDED")
    g.user.log(f"CHARGERS_ADDED: {len(valid)}", "ChargingStation", station_id)
    db.session.commit()
    flash(f"{len(valid)} charger port(s) added.", "success")
    return redirect(url_for("admin.station", station_id=station_id))


@bp.route("/chargers/<charger_id>", methods=["GET", "POST"])
@admin_required("manage_chargers")
def charger(charger_id):
    item = get_or_404(Charger, charger_id)
    form = {"connector": item.connectorType.name, "power": item.powerType.name,
            "price": f"{item.pricePerKWh:.2f}"}
    errors = {}
    if request.method == "POST":
        form = {key: request.form.get(key, "").strip() for key in form}
        values = validate_charger(form["connector"], form["power"], form["price"], errors)
        if values:
            item.connectorType, item.powerType, item.pricePerKWh = values
            g.user.manageInfrastructure(item, "CHARGER_UPDATED")
            db.session.commit()
            flash("Charger updated.", "success")
            return redirect(url_for("admin.charger", charger_id=charger_id))
    active = sorted((r for r in item.reservations if r.status == ReservationStatus.CONFIRMED),
                    key=lambda r: r.startTime)
    return render_template("admin/charger.html", charger=item, form=form, errors=errors,
                           connectors=ConnectorType, powers=PowerType, active=active)


@bp.route("/chargers/<charger_id>/service", methods=["POST"])
@admin_required("manage_chargers")
def charger_service(charger_id):
    item = get_or_404(Charger, charger_id)
    if request.form.get("action") == "return":
        item.returnToService()
        g.user.manageInfrastructure(item, "CHARGER_RETURNED_TO_SERVICE")
        flash("The charger is back in service.", "success")
    else:
        item.markOutOfService("Marked Out of Service by an administrator")
        g.user.manageInfrastructure(item, "CHARGER_OUT_OF_SERVICE")
        flash("The charger is Out of Service. Check its reservations.", "success")
    db.session.commit()
    return redirect(url_for("admin.charger", charger_id=charger_id))


@bp.route("/issues")
@admin_required("manage_chargers")
def issues():
    queue = broken_chargers().all()
    all_issues = ChargerIssue.query.order_by(ChargerIssue.detectedAt.desc()).limit(100).all()
    return render_template("admin/issues.html", queue=queue,
                           open_issues=[i for i in all_issues if i.status == IssueStatus.OPEN],
                           resolved=[i for i in all_issues if i.status == IssueStatus.RESOLVED])


@bp.route("/issues/<issue_id>/resolve", methods=["POST"])
@admin_required("manage_chargers")
def resolve_issue(issue_id):
    item = get_or_404(ChargerIssue, issue_id)
    item.resolve()
    g.user.log("ISSUE_RESOLVED", "ChargerIssue", issue_id)
    db.session.commit()
    flash("Issue resolved.", "success")
    return redirect(url_for("admin.issues"))


@bp.route("/reservations")
@admin_required("manage_chargers")
def reservations():
    status = ReservationStatus.__members__.get(request.args.get("status", ""))
    query = Reservation.query.filter_by(status=status) if status else Reservation.query
    return render_template("admin/reservations.html", statuses=ReservationStatus,
                           items=query.order_by(Reservation.startTime.desc()).limit(100).all())


@bp.route("/reservations/<reservation_id>/cancel", methods=["POST"])
@admin_required("manage_chargers")
def cancel_reservation(reservation_id):
    item = get_or_404(Reservation, reservation_id)
    try:
        item.cancel(byAdmin=True)
        g.user.log("RESERVATION_CANCELED_BY_ADMIN", "Reservation", reservation_id)
        db.session.commit()
        flash("Reservation canceled. The driver was notified.", "success")
    except DomainError as problem:
        flash(str(problem), "error")
    return redirect(url_for("admin.reservations"))


# ---------- UC-17 IoT simulator ----------
def change_sensor_timeout():
    minutes = request.form.get("minutes", type=int)
    if minutes is None or not 1 <= minutes <= 100000:
        flash("The timeout must be a whole number of minutes (1 or more).", "error")
        return
    settings.save(sensor_timeout_minutes=minutes)
    flash("Sensor timeout saved.", "success")


def send_heartbeat():
    """Every working sensor reports that its charger is available."""
    working = [ChargerStatus.AVAILABLE, ChargerStatus.RESERVED, ChargerStatus.UNKNOWN]
    for item in Charger.query.filter(Charger.status.in_(working)):
        item.updateStatus(ChargerStatus.AVAILABLE)
    flash("All working sensors sent a signal.", "success")


def make_sensor_silent(item):
    """Pretend the last signal is older than the timeout."""
    limit = settings.load()["sensor_timeout_minutes"]
    item.lastSensorUpdate = datetime.now() - timedelta(minutes=limit + 1)
    db.session.commit()
    scheduler.run_jobs()
    flash(f"Charger {item.shortId} has been silent longer than the timeout.", "success")


def send_signal(item, status_name):
    try:
        item.updateStatus(ChargerStatus[status_name])
        flash(f"Signal received. Charger {item.shortId} is now {item.status.label}.", "success")
    except DomainError as problem:
        db.session.rollback()
        flash(str(problem), "error")


@bp.route("/iot", methods=["GET", "POST"])
@admin_required("manage_chargers")
def iot():
    if request.method == "POST":  # one of the buttons was pressed
        action = request.form.get("action", "")
        if action == "timeout":
            change_sensor_timeout()
        elif action == "heartbeat":
            send_heartbeat()
        else:  # a button of one charger
            item = get_or_404(Charger, request.form.get("charger", ""))
            if action == "silent":
                make_sensor_silent(item)
            elif action in ChargerStatus.__members__:
                send_signal(item, action)
        return redirect(url_for("admin.iot"))

    chargers = Charger.query.all()
    chargers.sort(key=lambda c: (c.station.name, c.chargerId))
    return render_template("admin/iot.html", chargers=chargers, settings=settings.load())

# ---------- UC-19, UC-20 reports ----------
@bp.route("/reports")
@admin_required("view_reports")
def reports():
    args = request.args
    kind = ReportType.__members__.get(args.get("type", ""))
    period = args.get("period") if args.get("period") in PERIODS else "monthly"
    table = start = end = error = None
    if kind:
        days = PERIODS[period][1]
        if days:
            end = date.today()
            start = end - timedelta(days=days - 1)
        else:
            start, end, error = selected_period()
        if not error:
            wanted = ReportFormat.__members__.get(args.get("export", ""))
            report = g.user.generateReport(kind, start, end, wanted)
            table = report.generate(connector=ConnectorType.__members__.get(args.get("connector", "")),
                                    order=args.get("order", "desc"))
            db.session.add(report)
            db.session.commit()
            if wanted:
                content, mimetype = report.export(table)
                name = f"{kind.name.lower()}-{start}-{end}.{wanted.name.lower()}"
                return download(content, mimetype, name)
    history = Report.query.order_by(Report.periodEnd.desc()).limit(10).all()
    return render_template("admin/reports.html", types=ReportType, periods=PERIODS, kind=kind,
                           period=period, table=table, error=error, start=start, end=end,
                           connectors=ConnectorType, history=history)


# ---------- UC-21 accounts and roles ----------
@bp.route("/accounts")
@admin_required("manage_accounts")
def accounts():
    return render_template("admin/accounts.html", drivers=Driver.query.order_by(Driver.name).all(),
                           admins=SystemAdmin.query.order_by(SystemAdmin.name).all())


@bp.route("/accounts/<user_id>", methods=["GET", "POST"])
@admin_required("manage_accounts")
def account(user_id):
    user = get_or_404(User, user_id)
    if request.method == "POST":
        action = request.form.get("action")
        if isinstance(user, SystemAdmin) and not g.user.hasPermission("manage_roles"):
            abort(403, "Your role cannot change administrator accounts.")
        try:
            if action == "suspend":
                reason = request.form.get("reason")
                if reason not in SUSPEND_REASONS:
                    raise DomainError("Select a reason before suspending the account.")
                g.user.manageAccounts(user, action, reason=reason)
                flash("Account suspended.", "success")
            elif action == "reinstate":
                g.user.manageAccounts(user, action)
                flash("Account reinstated.", "success")
            elif action == "role" and isinstance(user, SystemAdmin):
                role = get_or_404(Role, request.form.get("role", ""))
                g.user.manageAccounts(user, action, role=role)
                flash("Role changed.", "success")
        except DomainError as problem:
            db.session.rollback()
            flash(str(problem), "error")
        return redirect(url_for("admin.account", user_id=user_id))
    history = (AuditLog.query.filter((AuditLog.entityId == user_id) | (AuditLog.actorId == user_id))
               .order_by(AuditLog.timestamp.desc()).limit(20).all())
    return render_template("admin/account.html", user=user, history=history,
                           reasons=SUSPEND_REASONS, roles=Role.query.all(),
                           is_driver=isinstance(user, Driver))


@bp.route("/accounts/new-admin", methods=["GET", "POST"])
@admin_required("manage_roles")
def new_admin():
    form = {key: request.form.get(key, "").strip() for key in ("name", "email", "phone", "role")}
    form["email"] = form["email"].lower()
    errors = {}
    if request.method == "POST":
        errors = validate_registration({**form, "password": request.form.get("password", ""),
                                        "confirm": request.form.get("confirm", "")})
        role = db.session.get(Role, form["role"])
        if role is None:
            errors["role"] = "Select exactly one role."
        if not errors:
            user = SystemAdmin(name=form["name"], email=form["email"], phone=form["phone"],
                               role=role)
            user.setPassword(request.form["password"])
            db.session.add(user)
            db.session.flush()
            g.user.log(f"ADMIN_CREATED with role {role.name}", "User", user.userId)
            db.session.commit()
            flash("Administrator account created.", "success")
            return redirect(url_for("admin.accounts"))
    return render_template("admin/new_admin.html", form=form, errors=errors, roles=Role.query.all())


@bp.route("/audit")
@admin_required("manage_accounts")
def audit():
    items = AuditLog.query.order_by(AuditLog.timestamp.desc()).limit(200).all()
    return render_template("admin/audit.html", items=items)


# ---------- UC-22 backups ----------
@bp.route("/backups", methods=["GET", "POST"])
@admin_required("manage_backups")
def backups():
    if request.method == "POST":
        action = request.form.get("action")
        folder = scheduler.backup_folder(current_app)
        try:
            if action == "create":
                record = BackupRecord.create(BackupType.MANUAL, folder)
                g.user.log(f"BACKUP_CREATED: {record.status.label}", "BackupRecord", record.backupId)
                flash(f"Manual backup: {record.status.label}.", "success")
            else:
                record = get_or_404(BackupRecord, request.form.get("backup", ""))
                if action == "test":
                    counts = record.testRecovery()
                    g.user.log("RECOVERY_TEST_PASSED", "BackupRecord", record.backupId)
                    flash("Recovery test passed (live data not touched): "
                          + ", ".join(f"{n} {t}" for t, n in counts.items()), "success")
                elif action == "restore":
                    if request.form.get("confirm") != "1":
                        raise DomainError("Tick the confirmation box before restoring.")
                    restore_backup(record, folder)
                    flash("Data restored. A safety backup of the previous data was made first.",
                          "success")
                    return redirect(url_for("admin.backups"))
            db.session.commit()
        except DomainError as problem:
            flash(str(problem), "error")
        return redirect(url_for("admin.backups"))
    items = BackupRecord.query.order_by(BackupRecord.createdAt.desc()).all()
    return render_template("admin/backups.html", items=items)


def restore_backup(record, folder):
    """Take a safety backup, restore, then keep the list of backups complete."""
    admin_id, restored_id = g.user.userId, record.backupId
    record.testRecovery()
    BackupRecord.create(BackupType.MANUAL, folder)
    columns = ("backupId", "type", "createdAt", "status", "storageLocation")
    known = [{c: getattr(b, c) for c in columns} for b in BackupRecord.query.all()]
    db.session.get(BackupRecord, restored_id).restore()
    for values in known:
        if db.session.get(BackupRecord, values["backupId"]) is None:
            db.session.add(BackupRecord(**values))
    db.session.add(AuditLog(actorId=admin_id, action="DATA_RESTORED",
                            entityType="BackupRecord", entityId=restored_id))
    db.session.commit()
