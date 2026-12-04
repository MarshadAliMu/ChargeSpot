"""UC-14 to UC-22: the admin dashboard."""
from models import (db, AccountStatus, AuditLog, BackupRecord, BackupType, ChargerStatus,
                    ChargingStation, Reservation, ReservationStatus, Role, StationStatus)

from .base import BaseTest

STATION = {"name": "New Station", "address": "King Fahd Road",
           "latitude": "24.75", "longitude": "46.66"}


class InfrastructureTests(BaseTest):
    def setUp(self):
        super().setUp()
        self.client = self.admin()

    def create_station(self):
        self.post(self.client, "/admin/stations/new", STATION)
        return ChargingStation.query.filter_by(name="New Station").one()

    def test_35_register_station(self):
        """TC-35 | UC-14 | A new station is Inactive and linked to the admin."""
        station = self.create_station()
        self.assertEqual(station.status, StationStatus.INACTIVE)
        log = AuditLog.query.filter_by(entityId=station.stationId).one()
        self.assertEqual(log.actor.email, "admin@chargespot.test")

    def test_36_station_validation(self):
        """TC-36 | UC-16 | Missing and wrong values give specific messages."""
        page = self.post(self.client, "/admin/stations/new",
                         {"name": "", "latitude": "abc", "longitude": "999"})
        for message in ("Station name is required", "Latitude must be a number",
                        "between -180 and 180"):
            self.assertIn(message, page)

    def test_37_duplicate_station(self):
        """TC-37 | UC-14 | A second station at the same location is refused."""
        self.create_station()
        page = self.post(self.client, "/admin/stations/new", {**STATION, "name": "Copy"})
        self.assertIn("already exists at this location", page)

    def test_38_add_chargers(self):
        """TC-38 | UC-15 | New ports are Out of Service unless checked; station activates."""
        url = f"/admin/stations/{self.create_station().stationId}/chargers"
        self.post(self.client, url, {
            "0-connector": "CCS2", "0-power": "DC", "0-price": "1.5",
            "1-connector": "TYPE2", "1-power": "AC", "1-price": "0.8", "1-checked": "1"})
        station = ChargingStation.query.filter_by(name="New Station").one()
        self.assertEqual(station.status, StationStatus.ACTIVE)
        self.assertEqual(sorted(c.status.name for c in station.chargers),
                         ["AVAILABLE", "OUT_OF_SERVICE"])

    def test_39_negative_price(self):
        """TC-39 | UC-16 | A negative price is rejected and nothing is saved."""
        station = self.create_station()
        page = self.post(self.client, f"/admin/stations/{station.stationId}/chargers",
                         {"0-connector": "CCS2", "0-power": "DC", "0-price": "-3"})
        self.assertIn("between 0.01", page)
        self.assertEqual(ChargingStation.query.filter_by(name="New Station").one().chargers, [])

    def test_40_remove_with_reservation(self):
        """TC-40 | UC-14 | A station with an active reservation cannot be removed."""
        charger = self.charger()
        self.book(self.driver(), charger, self.when(days=1))
        page = self.post(self.client, f"/admin/stations/{charger.stationId}/delete")
        self.assertIn("active reservation", page)

    def test_41_admin_override(self):
        """TC-41 | UC-15 | The admin cancels a reservation."""
        self.book(self.driver(), self.charger(), self.when(days=1))
        reservation = Reservation.query.one()
        self.post(self.client, f"/admin/reservations/{reservation.reservationId}/cancel")
        self.assertEqual(Reservation.query.one().status, ReservationStatus.CANCELED_BY_ADMIN)


class SensorTests(BaseTest):
    def setUp(self):
        super().setUp()
        self.client = self.admin()

    def signal(self, action):
        return self.post(self.client, "/admin/iot",
                         {"charger": self.charger().chargerId, "action": action})

    def test_42_status_updates(self):
        """TC-42 | UC-17 | Sensor signals change the charger status."""
        self.signal("OCCUPIED")
        self.assertEqual(self.charger().status, ChargerStatus.OCCUPIED)
        self.signal("AVAILABLE")
        self.assertEqual(self.charger().status, ChargerStatus.AVAILABLE)

    def test_43_conflict_logged(self):
        """TC-43 | UC-17 | A signal that conflicts with a reservation creates an issue."""
        self.book(self.driver(), self.charger(), self.when(days=1))
        self.signal("OUT_OF_SERVICE")
        self.assertTrue(any(i.reason.startswith("Conflict")
                            for i in self.charger().openIssues))

    def test_44_silent_sensor(self):
        """TC-44 | UC-17 | A silent sensor shows Unknown and is flagged; a signal recovers."""
        self.signal("silent")
        self.assertEqual(self.charger().status, ChargerStatus.UNKNOWN)
        self.assertTrue(self.charger().openIssues)
        self.signal("AVAILABLE")
        self.assertEqual(self.charger().status, ChargerStatus.AVAILABLE)


class ReportTests(BaseTest):
    HISTORY = True

    def setUp(self):
        super().setUp()
        self.client = self.admin()

    def test_45_dashboard(self):
        """TC-45 | UC-18 | The dashboard gives the summary figures."""
        data = self.client.get("/admin/stats.json").get_json()
        self.assertEqual(data["active"], 4)
        self.assertEqual(set(data), {"active", "sessions", "revenue", "out"})

    def test_46_monitoring_and_trends(self):
        """TC-46 | UC-18 | Utilization is marked and trends download as a spreadsheet."""
        self.assertIn("Under-used", self.get(self.client, "/admin/monitoring"))
        response = self.client.get("/admin/trends?download=1")
        self.assertEqual(len(response.data.splitlines()), 31)  # header + 30 days

    def test_47_reports(self):
        """TC-47 | UC-19 | Usage, revenue and analysis reports are generated."""
        for kind, column in (("USAGE", "Total sessions"), ("REVENUE", "Service charge"),
                             ("ANALYSIS", "Utilization (%)")):
            self.assertIn(column, self.get(self.client, f"/admin/reports?type={kind}"))

    def test_48_zero_activity(self):
        """TC-48 | UC-19 | A period without sessions shows a zero activity message."""
        page = self.get(self.client, "/admin/reports?type=REVENUE&period=custom"
                                     "&start=2020-01-01&end=2020-01-31")
        self.assertIn("Zero activity", page)

    def test_49_export(self):
        """TC-49 | UC-20 | A report is exported as CSV and PDF."""
        base = "/admin/reports?type=USAGE&period=monthly&export="
        self.assertEqual(self.client.get(base + "CSV").mimetype, "text/csv")
        self.assertTrue(self.client.get(base + "PDF").data.startswith(b"%PDF"))


class AccountAndBackupTests(BaseTest):
    def setUp(self):
        super().setUp()
        self.client = self.admin()

    def account(self, email, **data):
        return self.post(self.client, f"/admin/accounts/{self.user(email).userId}", data)

    def test_50_suspend_and_reinstate(self):
        """TC-50 | UC-21 | Suspension needs a reason; a suspended driver cannot log in."""
        email = "driver2@chargespot.test"
        self.assertIn("Select a reason", self.account(email, action="suspend", reason=""))
        self.account(email, action="suspend", reason="Misuse of the platform")
        self.assertEqual(self.user(email).accountStatus, AccountStatus.SUSPENDED)
        self.driver(email)
        self.account(email, action="reinstate")
        self.assertEqual(self.user(email).accountStatus, AccountStatus.ACTIVE)

    def test_51_change_role(self):
        """TC-51 | UC-21 | A higher-level admin changes a role and it is audited."""
        role = Role.query.filter_by(name="Analyst").one()
        self.account("operator@chargespot.test", action="role", role=role.roleId)
        self.assertEqual(self.user("operator@chargespot.test").role.name, "Analyst")
        self.assertTrue(AuditLog.query.filter_by(action="ROLE_ASSIGNED: Analyst").count())

    def test_52_backup_and_restore(self):
        """TC-52 | UC-22 | Manual backup, recovery test and restore."""
        self.post(self.client, "/admin/backups", {"action": "create"})
        backup = BackupRecord.query.filter_by(type=BackupType.MANUAL).one().backupId
        page = self.post(self.client, "/admin/backups", {"action": "test", "backup": backup})
        self.assertIn("Recovery test passed", page)
        self.post(self.client, "/admin/stations/new", STATION)
        page = self.post(self.client, "/admin/backups",
                         {"action": "restore", "backup": backup, "confirm": "1"})
        self.assertIn("Data restored", page)
        db.session.remove()
        self.assertEqual(ChargingStation.query.filter_by(name="New Station").count(), 0)
