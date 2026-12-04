"""Background jobs (the "Scheduler" in the architecture, Figure 10)."""
import os
import threading
import time
from datetime import datetime, timedelta

import settings
from models import (db, BackupRecord, BackupStatus, BackupType, Charger, ChargerStatus,
                    ChargingSession, Reservation, ReservationStatus, SessionStatus)

INTERVAL_SECONDS = 10
BACKUP_EVERY = timedelta(days=1)  # A14: daily scheduled backup


def run_jobs():
    # UC-09: release reservations whose driver did not check in
    for reservation in Reservation.query.filter_by(status=ReservationStatus.CONFIRMED).all():
        reservation.releaseNoShow()
    # D8: end sessions that are full or whose booked time is over
    for session in ChargingSession.query.filter_by(status=SessionStatus.CHARGING).all():
        session.autoComplete()
    # Show chargers as Reserved while a booked window is running
    # A4: also flag chargers whose sensor has been silent for too long
    timeout = settings.load()["sensor_timeout_minutes"]
    for charger in Charger.query.all():
        charger.refreshStatus()
        charger.checkStale(timeout)
    db.session.commit()


def backup_folder(app):
    return app.config.get("BACKUP_FOLDER") or os.path.join(app.instance_path, "backups")


def run_scheduled_backup(app):
    recent = BackupRecord.query.filter(
        BackupRecord.type == BackupType.SCHEDULED, BackupRecord.status == BackupStatus.SUCCESS,
        BackupRecord.createdAt > datetime.now() - BACKUP_EVERY).first()
    if recent is None:
        BackupRecord.create(BackupType.SCHEDULED, backup_folder(app))


def reconnect_sensors():
    """The simulated sensors report again when the app starts, so that chargers do not
    all become Unknown only because the app was closed for a day."""
    for charger in Charger.query.filter(Charger.status.in_(
            [ChargerStatus.AVAILABLE, ChargerStatus.RESERVED, ChargerStatus.OCCUPIED])):
        charger.lastSensorUpdate = datetime.now()
    db.session.commit()


def start(app):
    with app.app_context():
        reconnect_sensors()

    def loop():
        while True:
            try:
                with app.app_context():
                    run_jobs()
                    run_scheduled_backup(app)
            except Exception:
                app.logger.exception("Background job failed")
            time.sleep(INTERVAL_SECONDS)

    threading.Thread(target=loop, daemon=True).start()
