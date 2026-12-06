"""ChargeSpot entry point. Run with: python app.py"""
import os
import secrets
from urllib.parse import urlsplit

from flask import Flask, abort, redirect, render_template, request, session, url_for
from markupsafe import Markup

import admin
import auth
import config as rules
import driver
import reservations
import scheduler
import translations as tr
from icons import icon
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


def safe_next_page(target):
    """Only go back to a page of this site (never to another website)."""
    if not target or not target.startswith("/"):
        return "/"
    # Browsers ignore tabs and new lines, and read "\" as "/", so "/<tab>/site.com"
    # would become "//site.com" (another website). Refuse such addresses.
    if "\\" in target or any(ord(character) < 32 for character in target):
        return "/"
    if urlsplit(target).netloc:  # "//site.com" also means another website
        return "/"
    return target


def create_app(config=None):
    # Keep the database next to this file, whatever folder the app is started from
    app = Flask(__name__, instance_path=os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "instance"))
    os.makedirs(app.instance_path, exist_ok=True)
    app.config.update(
        SQLALCHEMY_DATABASE_URI="sqlite:///chargespot_data.db",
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

    # Functions and filters that every page can use
    app.jinja_env.globals.update(csrf_token=csrf_token, csrf_field=csrf_field, icon=icon,
                                 _=tr.translate, grace_minutes=rules.GRACE_MINUTES)
    app.jinja_env.filters.update(money=tr.format_money, kwh=tr.format_energy,
                                 dt=tr.format_datetime, dt_short=tr.format_short,
                                 day=tr.format_day, month=tr.format_month,
                                 hm=tr.format_time, minutes=tr.format_duration,
                                 clock=tr.format_clock)

    @app.context_processor
    def language_values():
        lang = tr.current_language()
        return {"lang": lang, "text_direction": "rtl" if lang == "ar" else "ltr"}

    @app.route("/language/<code>")
    def set_language(code):
        """Remember the chosen language in a cookie, then go back to the same page."""
        response = redirect(safe_next_page(request.args.get("next")))
        if code in tr.LANGUAGES:
            response.set_cookie("lang", code, max_age=365 * 24 * 3600, samesite="Lax")
        return response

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

    @app.after_request
    def security_headers(response):
        # Other websites cannot show our pages inside a frame (protects against click tricks)
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response

    @app.route("/")
    def index():
        return redirect(url_for(auth.home_endpoint()))

    # Install on the phone like an app (manifest.json in the static folder)
    @app.route("/sw.js")
    def service_worker():
        """Served from the root address, so it can work for every page of the site."""
        response = app.send_static_file("sw.js")
        response.headers["Cache-Control"] = "no-cache"
        return response

    @app.route("/offline")
    def offline():
        return render_template("offline.html")

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(405)
    def show_error(error):
        titles = {400: "Invalid Request", 403: "Access Denied", 404: "Page Not Found",
                  405: "Invalid Request"}
        return render_template("error.html", title=titles[error.code],
                               message=error.description), error.code

    @app.errorhandler(500)
    def server_error(error):
        db.session.rollback()  # forget the half-finished change
        return render_template("error.html", title="Something went wrong",
                               message="Please go back and try again."), 500

    with app.app_context():
        db.create_all()
        seed_if_empty(history=app.config.get("SEED_HISTORY", True))
    return app


if __name__ == "__main__":
    application = create_app()
    scheduler.start(application)
    # HOST=0.0.0.0 lets a phone on the same Wi-Fi open the site (see README.md)
    application.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", 5000)))
