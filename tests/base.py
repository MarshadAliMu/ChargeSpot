"""Shared test setup. Every test gets its own temporary database."""
import os
import re
import tempfile
import unittest
from datetime import datetime, timedelta

import seed
from app import create_app
from models import db, Charger, ChargingStation, ConnectorType, User


class BaseTest(unittest.TestCase):
    HISTORY = False  # set True to add the sample past sessions

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        path = os.path.join(self.folder.name, "test.db").replace("\\", "/")
        self.app = create_app({
            "SQLALCHEMY_DATABASE_URI": "sqlite:///" + path,
            "SECRET_KEY": "test",
            "SEED_HISTORY": self.HISTORY,
            "SETTINGS_FILE": os.path.join(self.folder.name, "settings.json"),
            "BACKUP_FOLDER": os.path.join(self.folder.name, "backups"),
        })
        self.context = self.app.app_context()
        self.context.push()

    def tearDown(self):
        db.session.remove()
        db.engine.dispose()
        self.context.pop()
        self.folder.cleanup()

    # ---------- helpers ----------
    def post(self, client, url, data=None):
        """Send a form with the CSRF token and follow redirects. Returns the page text."""
        with client.session_transaction() as session:
            token = session.setdefault("csrf", "token")
        response = client.post(url, data={**(data or {}), "csrf_token": token},
                               follow_redirects=True)
        db.session.expire_all()
        return response.get_data(as_text=True)

    def get(self, client, url):
        response = client.get(url, follow_redirects=True)
        db.session.expire_all()
        return response.get_data(as_text=True)

    def login(self, email, password):
        client = self.app.test_client()
        page = self.post(client, "/login", {"email": email, "password": password})
        return client, page

    def driver(self, email="driver@chargespot.test"):
        return self.login(email, seed.DRIVER_PASSWORD)[0]

    def admin(self, email="admin@chargespot.test"):
        client, page = self.login(email, seed.ADMIN_PASSWORD)
        code = re.search(r'id="demo-code">(\d{6})', page).group(1)
        self.post(client, "/verify", {"code": code})
        return client

    def user(self, email):
        return User.query.filter_by(email=email).one()

    def charger(self, station="Al Olaya Hub", connector=ConnectorType.CCS2):
        return Charger.query.join(ChargingStation).filter(
            ChargingStation.name == station, Charger.connectorType == connector).one()

    @staticmethod
    def when(**offset):
        """A time relative to now, rounded to the minute."""
        return datetime.now().replace(second=0, microsecond=0) + timedelta(**offset)

    @staticmethod
    def form_time(value):
        return value.strftime("%Y-%m-%dT%H:%M")

    def book(self, client, charger, start, minutes=60):
        return self.post(client, f"/reservations/new/{charger.chargerId}",
                         {"start": self.form_time(start), "minutes": str(minutes)})
