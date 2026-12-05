"""Extra features: problem reports, driver statistics, real location, QR check-in,
installing the app on a phone and the busy-hours heatmap."""
import analytics
from models import ChargerIssue, ChargerStatus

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
