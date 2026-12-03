"""Background jobs (the "Scheduler" in the architecture, Figure 10)."""
import threading
import time

from models import (db, Charger, ChargingSession, Reservation, ReservationStatus,
                    SessionStatus)

INTERVAL_SECONDS = 10


def run_jobs():
    # UC-09: release reservations whose driver did not check in
    for reservation in Reservation.query.filter_by(status=ReservationStatus.CONFIRMED).all():
        reservation.releaseNoShow()
    # D8: end sessions that are full or whose booked time is over
    for session in ChargingSession.query.filter_by(status=SessionStatus.CHARGING).all():
        session.autoComplete()
    # Show chargers as Reserved while a booked window is running
    for charger in Charger.query.all():
        charger.refreshStatus()
    db.session.commit()


def start(app):
    def loop():
        while True:
            try:
                with app.app_context():
                    run_jobs()
            except Exception:
                app.logger.exception("Background job failed")
            time.sleep(INTERVAL_SECONDS)

    threading.Thread(target=loop, daemon=True).start()
