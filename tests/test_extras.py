"""Extra features: problem reports, driver statistics, real location, QR check-in,
installing the app on a phone, the busy-hours heatmap, best times to charge, the charge
calculator, phone reminders, the admin live screen and the reading options."""
import analytics
import config
import seed
from models import Charger, ChargerIssue, ChargerStatus, Reservation

from .base import BaseTest


class ProblemReportTests(BaseTest):
    def test_55_report_problem(self):
        """TC-55 | UC-17 | A driver reports a broken charger; the admin sees it in Out of Service."""
        client = self.driver()
        url = f"/driver/chargers/{self.charger().chargerId}/report"
        self.assertIn("Choose what is wrong", self.post(client, url, {"problem": "anything"}))
        for _ in range(2):  # the same problem sent twice is kept once
            page = self.post(client, url, {"problem": "Charger does not start"})
        self.assertIn("Your report was sent", page)
        self.assertIn("A problem was reported", page)
        reason = "Driver report: Charger does not start"
        self.assertEqual(ChargerIssue.query.filter_by(reason=reason).count(), 1)
        self.assertEqual(self.charger().status, ChargerStatus.AVAILABLE)  # the admin decides
        self.assertIn(reason, self.get(self.admin(), "/admin/issues"))


class ImpactTests(BaseTest):
    HISTORY = True

    def test_56_my_impact(self):
        """TC-56 | UC-13 | The history page sums the driver's energy, payments and CO2 saved."""
        page = self.get(self.driver("history@chargespot.test"), "/driver/history")
        self.assertIn("My impact", page)
        driver = self.user("history@chargespot.test")
        impact = analytics.driver_impact([r.session for r in driver.reservations if r.session])
        self.assertIn(f"{impact['energy']:.1f}", page)
        self.assertAlmostEqual(impact["km"], impact["energy"] / 0.18)
        self.assertAlmostEqual(sum(m["energy"] for m in impact["months"]), impact["energy"])
        self.assertNotIn("My impact", self.get(self.driver(), "/driver/history"))  # no sessions yet


class LocationTests(BaseTest):
    def test_57_real_location(self):
        """TC-57 | UC-05 | The phone's real position sorts the stations; a wrong one is refused."""
        client = self.driver()
        page = self.post(client, "/driver/location", {"lat": "24.7340", "lng": "46.5750"})
        self.assertIn("My real location (GPS)", page)
        self.assertIn("data-map", page)
        self.assertLess(page.index("Diriyah Gate Station"), page.index("Al Olaya Hub"))
        for wrong in ({"lat": "abc", "lng": "46"}, {"lat": "95", "lng": "46"},
                      {"lat": "nan", "lng": "46"}):
            self.assertIn("could not be read", self.post(client, "/driver/location", wrong))


class InstallTests(BaseTest):
    def read(self, client, url):
        """Download a file and close it (the icons are pictures, so the content stays bytes)."""
        response = client.get(url)
        data = response.get_data()
        response.close()
        return response, data

    def test_58_install_app(self):
        """TC-58 | All | The site can be installed on a phone and has an offline page."""
        client = self.app.test_client()
        response, _ = self.read(client, "/static/manifest.json")
        manifest = response.get_json()
        self.assertEqual(manifest["display"], "standalone")
        for item in manifest["icons"]:
            self.assertEqual(self.read(client, item["src"])[0].status_code, 200)
        response, worker = self.read(client, "/sw.js")
        self.assertIn("javascript", response.content_type)
        self.assertIn(b'caches.match("/offline")', worker)
        self.assertIn("You are offline", self.get(client, "/offline"))
        self.assertIn('rel="manifest"', self.get(client, "/login"))


class QrTests(BaseTest):
    def test_59_qr_check_in(self):
        """TC-59 | UC-10 | Scanning a charger's QR code opens the driver's reservation for it."""
        charger = self.charger()
        url = f"/reservations/at/{charger.chargerId}"
        page = self.get(self.admin(), f"/admin/stations/{charger.stationId}/qr")
        self.assertIn("http://localhost" + url, page)  # the link inside the QR code

        client = self.app.test_client()  # scanned before logging in
        self.assertEqual(client.get(url).location, "/login")
        self.post(client, "/login", {"email": "driver@chargespot.test",
                                     "password": seed.DRIVER_PASSWORD})
        self.assertIn("You have no reservation for this charger", self.get(client, url))

        self.book(client, charger, self.when())
        page = self.get(client, url)
        self.assertIn("Check In and Start Charging", page)
        self.assertIn("Scan the QR code", page)


class BusyHoursTests(BaseTest):
    HISTORY = True

    def test_60_busy_hours(self):
        """TC-60 | UC-18 | The trends page shows the busiest hour of the week as a heatmap."""
        grid = analytics.busy_hours(30)
        self.assertEqual((len(grid), len(grid[0])), (7, 24))
        top = max(max(row) for row in grid)
        self.assertGreater(top, 0)
        page = self.get(self.admin("analyst@chargespot.test"), "/admin/trends?days=30")
        self.assertIn(f"({top} reservations)", page)
        self.assertEqual(page.count("<td style=\"--v:"), 7 * 24)


class BestTimeTests(BaseTest):
    HISTORY = True

    def test_61_best_times(self):
        """TC-61 | UC-06 | The booking page suggests free hours when the station is least busy."""
        client, charger = self.driver(), self.charger()
        vehicle = self.user("driver@chargespot.test").vehicle
        tomorrow = self.when(days=1).date()
        found = analytics.quiet_times(charger, tomorrow, 60, vehicle)
        starts = [item["start"] for item in found]
        self.assertTrue(1 <= len(starts) <= 3)
        self.assertEqual(starts, sorted(starts))  # shown in time order
        self.assertIn("Best times to charge", self.get(client, f"/reservations/new/{charger.chargerId}"))

        self.book(client, charger, starts[0])  # a booked hour is not suggested again
        again = [item["start"] for item in analytics.quiet_times(charger, tomorrow, 60, vehicle)]
        self.assertNotIn(starts[0], again)


class CalculatorTests(BaseTest):
    def test_62_charge_calculator(self):
        """TC-62 | UC-06 | The charge calculator gets the car battery, charger power and price."""
        client, charger = self.driver(), self.charger()
        vehicle = self.user("driver@chargespot.test").vehicle
        page = self.get(client, f"/reservations/new/{charger.chargerId}")
        self.assertIn("Charge calculator", page)
        self.assertIn(f'data-battery="{vehicle.batteryCapacityKWh}"', page)
        self.assertIn(f'data-power="{config.POWER_KW[charger.powerType.value]}"', page)
        self.assertIn(f'data-price="{charger.pricePerKWh}"', page)
        self.assertIn('data-durations="' + ",".join(map(str, config.DURATIONS)) + '"', page)


class ReminderTests(BaseTest):
    def events(self, client):
        response = client.get("/reservations/reminders.json")
        data = response.get_json()
        response.close()
        return {event["id"].split("-")[-1]: event for event in data["events"]}

    def test_63_phone_reminders(self):
        """TC-63 | UC-08 | Reminders before the start and before check-in closes, in both languages."""
        client = self.driver()
        self.book(client, self.charger(), self.when(minutes=10))
        self.assertIn("data-notify-box", self.get(client, "/reservations/"))
        events = self.events(client)
        self.assertEqual(set(events), {"soon", "open", "last"})
        self.assertLess(events["soon"]["in"], 0)  # 15 minutes before a start in 10 = already due
        self.assertTrue(0 < events["open"]["in"] <= 600)
        self.assertEqual(events["open"]["in"] - events["soon"]["in"], 15 * 60)
        self.assertEqual(events["last"]["in"] - events["open"]["in"], 10 * 60)
        self.assertEqual(events["soon"]["title"], "Your charging time is near")

        self.get(client, "/language/ar")
        self.assertEqual(self.events(client)["soon"]["title"], "اقترب موعد الشحن")

        reservation = Reservation.query.one()
        self.post(client, f"/reservations/{reservation.reservationId}/cancel")
        self.assertEqual(self.events(client), {})  # nothing to remind after a cancel


class LiveScreenTests(BaseTest):
    def test_64_live_screen(self):
        """TC-64 | UC-18 | The live screen shows every charger and changes when a driver charges."""
        admin = self.admin()
        page = self.get(admin, "/admin/live")
        self.assertIn("Live screen", page)
        for charger in Charger.query.all():
            self.assertIn(f'data-tile="{charger.chargerId}"', page)
        client, charger = self.driver(), self.charger()
        board = self.get(admin, "/admin/live?part=board")
        self.assertNotIn("<html", board)  # only the changing part
        self.assertIn(f'data-tile="{charger.chargerId}" data-state="AVAILABLE"', board)

        self.book(client, charger, self.when())
        reservation = Reservation.query.one()
        self.post(client, f"/reservations/{reservation.reservationId}/check-in")
        board = self.get(admin, "/admin/live?part=board")
        self.assertIn(f'data-tile="{charger.chargerId}" data-state="OCCUPIED"', board)
        self.assertEqual(self.app.test_client().get("/admin/live").location, "/login")
        self.assertNotIn("Next reservations", self.get(client, "/admin/live"))  # drivers: no


class ReadingOptionsTests(BaseTest):
    def test_65_reading_options(self):
        """TC-65 | All | Every page has bigger text and high contrast options."""
        client = self.app.test_client()
        page = self.get(client, "/login")
        for part in ("data-a11y", 'data-text-size="large"', "data-contrast-toggle", 'getItem("cs-text")'):
            self.assertIn(part, page)
        response = client.get("/static/style.css")
        style = response.get_data(as_text=True)
        response.close()
        self.assertIn('html[data-text="large"]', style)
        self.assertIn(':root[data-theme="dark"][data-contrast="high"]', style)
        self.get(client, "/language/ar")
        self.assertIn("خيارات القراءة", self.get(client, "/login"))
