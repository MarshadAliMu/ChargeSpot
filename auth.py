"""Authentication (UC-01), driver registration (UC-02) and access control (A12, A13)."""
import re
import secrets
import time
from datetime import datetime, timedelta
from functools import wraps

from flask import (Blueprint, abort, current_app, flash, g, redirect, render_template,
                   request, session, url_for)

from models import db, AccountStatus, AuditLog, Driver, SystemAdmin, User

bp = Blueprint("auth", __name__)

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_PATTERN = re.compile(r"^\+?\d{9,15}$")
CODE_MINUTES = 5
pending_codes = {}  # admin userId -> (code, expiry). Kept in memory only.


# ---------- Helpers ----------
def log_action(actor, action, entity_type="User", entity_id=None):
    db.session.add(AuditLog(actorId=actor.userId, action=action, entityType=entity_type,
                            entityId=entity_id or actor.userId))


def is_locked(user):
    """Locked after too many failed attempts since the last successful login."""
    since = datetime.now() - timedelta(minutes=current_app.config["LOCKOUT_MINUTES"])
    last_success = (AuditLog.query.filter_by(actorId=user.userId, action="LOGIN_SUCCESS")
                    .order_by(AuditLog.timestamp.desc()).first())
    if last_success:
        since = max(since, last_success.timestamp)
    failures = AuditLog.query.filter(AuditLog.actorId == user.userId,
                                     AuditLog.action == "LOGIN_FAILED",
                                     AuditLog.timestamp > since).count()
    return failures >= current_app.config["MAX_LOGIN_ATTEMPTS"]


def locked_message():
    minutes = current_app.config["LOCKOUT_MINUTES"]
    return f"Too many failed attempts. The account is locked for {minutes} minutes."


def home_endpoint():
    if isinstance(g.get("user"), SystemAdmin):
        return "admin.dashboard"
    if isinstance(g.get("user"), Driver):
        return "driver.home"
    return "auth.login"


def start_session(user):
    session.clear()
    session["userId"] = user.userId
    session["lastSeen"] = time.time()
    log_action(user, "LOGIN_SUCCESS")
    db.session.commit()


@bp.before_app_request
def load_user():
    g.user = None
    if request.endpoint == "static" or "userId" not in session:
        return None
    user = db.session.get(User, session["userId"])
    if user is None or user.accountStatus != AccountStatus.ACTIVE:
        session.clear()
        return None
    key = "ADMIN_TIMEOUT_MINUTES" if isinstance(user, SystemAdmin) else "DRIVER_TIMEOUT_MINUTES"
    if time.time() - session.get("lastSeen", 0) > current_app.config[key] * 60:
        session.clear()
        flash("Your session expired because of inactivity. Please log in again.", "error")
        return redirect(url_for("auth.login"))
    if request.endpoint != "admin.stats":  # auto refresh must not count as activity
        session["lastSeen"] = time.time()
    g.user = user
    return None


def driver_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if g.user is None:
            if request.method == "GET" and not request.path.endswith(".json"):
                session["afterLogin"] = request.path  # for example a scanned QR code
            return redirect(url_for("auth.login"))
        if not isinstance(g.user, Driver):
            abort(403, "This page is for drivers only.")
        return view(*args, **kwargs)
    return wrapper


def admin_required(permission):
    """A12: only admins whose role has the permission may open the page."""
    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if g.user is None:
                return redirect(url_for("auth.login"))
            if not isinstance(g.user, SystemAdmin) or not g.user.hasPermission(permission):
                abort(403, "Your role is not allowed to use this function.")
            return view(*args, **kwargs)
        return wrapper
    return decorator


def validate_registration(form):
    """Return a dict of field -> clear error message."""
    errors = {}
    if len(form["name"]) < 2:
        errors["name"] = "Enter your full name (at least 2 characters)."
    if not EMAIL_PATTERN.match(form["email"]):
        errors["email"] = "Enter a valid e-mail address, for example name@example.com."
    elif User.query.filter_by(email=form["email"]).first():
        errors["email"] = "An account with this e-mail already exists."
    if not PHONE_PATTERN.match(form["phone"]):
        errors["phone"] = "Enter a phone number of 9 to 15 digits."
    if len(form["password"]) < 8:
        errors["password"] = "The password must be at least 8 characters."
    elif form["password"] != form["confirm"]:
        errors["confirm"] = "The two passwords do not match."
    return errors


# ---------- Pages ----------
@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for(home_endpoint()))
    email = request.form.get("email", "").strip().lower()
    if request.method == "POST":
        user = User.query.filter_by(email=email).first()
        if user and is_locked(user):
            flash(locked_message(), "error")
        elif user is None or not user.login(request.form.get("password", "")):
            if user:
                log_action(user, "LOGIN_FAILED")
                db.session.commit()
            flash(locked_message() if user and is_locked(user)
                  else "Incorrect e-mail or password.", "error")
        elif user.accountStatus != AccountStatus.ACTIVE:
            flash("This account is suspended. Please contact the system administrator.", "error")
        elif isinstance(user, SystemAdmin):
            # Second verification step. The e-mail is simulated: the code is shown on screen.
            code = f"{secrets.randbelow(10 ** 6):06d}"
            pending_codes[user.userId] = (code, time.time() + CODE_MINUTES * 60)
            session.clear()
            session["pendingAdminId"] = user.userId
            print(f"[Simulated e-mail] Verification code for {user.email}: {code}")
            return redirect(url_for("auth.verify"))
        else:
            page = session.get("afterLogin")  # the driver page asked for before logging in
            start_session(user)
            return redirect(page or url_for("driver.home"))
    return render_template("auth/login.html", email=email)


@bp.route("/verify", methods=["GET", "POST"])
def verify():
    user = db.session.get(SystemAdmin, session.get("pendingAdminId", ""))
    if user is None or user.userId not in pending_codes:
        return redirect(url_for("auth.login"))
    code, expires = pending_codes[user.userId]
    if time.time() > expires or is_locked(user) or user.accountStatus != AccountStatus.ACTIVE:
        pending_codes.pop(user.userId, None)
        session.clear()
        flash(locked_message() if is_locked(user)
              else "The verification code expired. Please log in again.", "error")
        return redirect(url_for("auth.login"))
    if request.method == "POST":
        if secrets.compare_digest(request.form.get("code", "").strip().encode(), code.encode()):
            pending_codes.pop(user.userId, None)
            start_session(user)
            return redirect(url_for("admin.dashboard"))
        log_action(user, "LOGIN_FAILED")
        db.session.commit()
        flash("Incorrect verification code.", "error")
        if is_locked(user):
            return redirect(url_for("auth.verify"))
    return render_template("auth/verify.html", demo_code=code, email=user.email)


@bp.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for(home_endpoint()))
    form = {field: request.form.get(field, "").strip() for field in ("name", "email", "phone")}
    form["email"] = form["email"].lower()
    errors = {}
    if request.method == "POST":
        form["password"] = request.form.get("password", "")
        form["confirm"] = request.form.get("confirm", "")
        errors = validate_registration(form)
        if not errors:
            user = Driver(name=form["name"], email=form["email"], phone=form["phone"])
            user.setPassword(form["password"])
            db.session.add(user)
            db.session.commit()
            start_session(user)
            flash("Your account was created. Welcome to ChargeSpot!", "success")
            return redirect(url_for("driver.home"))
    return render_template("auth/register.html", form=form, errors=errors)


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have logged out.", "success")
    return redirect(url_for("auth.login"))
