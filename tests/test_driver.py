"""UC-02 to UC-05: profile, vehicle, payment methods and station search."""
from models import PaymentMethod

from .base import BaseTest


class DriverDataTests(BaseTest):
    def test_10_edit_profile(self):
        """TC-10 | UC-02 | The driver edits the profile."""
        page = self.post(self.driver(), "/driver/profile",
                         {"name": "Khalid A", "email": "driver@chargespot.test",
                          "phone": "0551111111"})
        self.assertIn("profile was updated", page)
        self.assertEqual(self.user("driver@chargespot.test").phone, "0551111111")

    def test_11_vehicle_saved(self):
        """TC-11 | UC-03 | The driver saves vehicle information."""
        page = self.post(self.driver(), "/driver/vehicle",
                         {"plate": "ksa 99", "battery": "80", "connector": "TYPE2"})
        self.assertIn("vehicle was saved", page)
        self.assertEqual(self.user("driver@chargespot.test").vehicle.plateNumber, "KSA 99")

    def test_12_vehicle_invalid(self):
        """TC-12 | UC-03 | A negative battery value and a used plate are rejected."""
        page = self.post(self.driver(), "/driver/vehicle",
                         {"plate": "XYZ 5678", "battery": "-4", "connector": "CCS2"})
        self.assertIn("zero or more", page)
        self.assertIn("already registered", page)

    def test_13_payment_method(self):
        """TC-13 | UC-04 | Add and delete a card; only a token and 4 digits are stored;
        the last card cannot be deleted."""
        client = self.driver()
        self.post(client, "/driver/payments", {"type": "Visa", "number": "1" * 12 + "2222"})
        method = PaymentMethod.query.filter_by(lastFour="2222").one()
        self.assertNotIn("1" * 12, method.gatewayToken)
        page = self.post(client, f"/driver/payments/{method.paymentMethodId}/delete")
        self.assertIn("was deleted", page)
        last = PaymentMethod.query.filter_by(lastFour="4242").one()
        page = self.post(client, f"/driver/payments/{last.paymentMethodId}/delete")
        self.assertIn("only payment method", page)

    def test_14_payment_invalid(self):
        """TC-14 | UC-04 | A short card number is rejected."""
        page = self.post(self.driver(), "/driver/payments", {"type": "Visa", "number": "12"})
        self.assertIn("16 digits", page)


class SearchTests(BaseTest):
    def test_15_sorted_by_distance(self):
        """TC-15 | UC-05 | Stations are ordered by distance; inactive ones are hidden."""
        page = self.get(self.driver(), "/driver/stations?location=imsiu")
        order = [page.index(name) for name in
                 ("IMSIU Campus Station", "Granada Mall Chargers", "Al Olaya Hub")]
        self.assertEqual(order, sorted(order))
        self.assertNotIn("Airport Road Station", page)

    def test_16_combined_filters(self):
        """TC-16 | UC-05 | Connector, price and availability filters work together."""
        page = self.get(self.driver(),
                        "/driver/stations?connector=CCS2&price=1.45&available=1")
        self.assertIn("IMSIU Campus Station", page)
        self.assertNotIn("Al Olaya Hub", page)

    def test_17_bad_filter(self):
        """TC-17 | UC-05 | A non-numeric filter value shows an error."""
        self.assertIn("zero or more", self.get(self.driver(), "/driver/stations?price=abc"))
