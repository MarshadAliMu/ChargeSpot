"""ChargeSpot entry point. Run with: python app.py"""
import os
import secrets

from flask import Flask, abort, redirect, render_template, request, session, url_for
from markupsafe import Markup

import admin
import auth
import config as rules
import driver
import reservations
import scheduler
from models import db
from seed import seed_if_empty


def load_secret_key(folder):
    """Create a random secret key once and keep it in the instance folder."""
    path = os.path.join(folder, "secret.key")
    if not os.path.exists(path):
        with open(path, "w") as file:
            file.write(secrets.token_hex(32))
    with open(path) as file:
        return file.read()


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


def csrf_field():
    return Markup(f'<input type="hidden" name="csrf_token" value="{csrf_token()}">')


def create_app(config=None):
    # Keep the database next to this file, whatever folder the app is started from
    app = Flask(__name__, instance_path=os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "instance"))
    os.makedirs(app.instance_path, exist_ok=True)
    app.config.update(
        SQLALCHEMY_DATABASE_URI="sqlite:///chargespot.db",
        SESSION_COOKIE_SAMESITE="Lax",
        CSRF_ENABLED=True,
        ADMIN_TIMEOUT_MINUTES=15,     # A13: session expires after inactivity
        DRIVER_TIMEOUT_MINUTES=60,
        MAX_LOGIN_ATTEMPTS=5,         # A13: temporary lock-out
        LOCKOUT_MINUTES=15,
        DEMO_TOOLS=True,              # buttons that help to demonstrate time-based rules
    )
    app.config.update(config or {})
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = load_secret_key(app.instance_path)

    db.init_app(app)
    app.register_blueprint(auth.bp)
    app.register_blueprint(driver.bp)
    app.register_blueprint(reservations.bp)
    app.register_blueprint(admin.bp)

    app.jinja_env.globals.update(csrf_token=csrf_token, csrf_field=csrf_field,
                                 currency=rules.CURRENCY)
    app.jinja_env.filters.update(
        money=lambda value: f"{value:.2f} {rules.CURRENCY}",
        dt=lambda value: value.strftime("%d %b %Y, %H:%M"),
        minutes=lambda value: f"{int(value.total_seconds() // 60)} min")

    @app.before_request
    def check_csrf():
        if request.method == "POST" and app.config["CSRF_ENABLED"]:
            sent = request.form.get("csrf_token", "")
            if not secrets.compare_digest(sent.encode(), session.get("csrf", "-").encode()):
                abort(400, "The form has expired. Please go back, refresh the page and try again.")

    @app.before_request
    def apply_time_rules():
        # Apply no-show and session rules before showing any page that depends on them
        if request.blueprint in ("driver", "reservations", "admin"):
            scheduler.run_jobs()

    @app.route("/")
    def index():
        return redirect(url_for(auth.home_endpoint()))

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    def show_error(error):
        titles = {400: "Invalid Request", 403: "Access Denied", 404: "Page Not Found"}
        return render_template("error.html", title=titles[error.code],
                               message=error.description), error.code

    with app.app_context():
        db.create_all()
        seed_if_empty(history=app.config.get("SEED_HISTORY", True))
    return app


if __name__ == "__main__":
    application = create_app()
    scheduler.start(application)
    application.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)))
