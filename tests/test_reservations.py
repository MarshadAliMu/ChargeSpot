"""UC-06 to UC-13: reserve, manage, no-show, check in, pay, confirmations and history."""
import threading
from datetime import datetime, timedelta

import scheduler
from models import (db, ChargerStatus, ConfirmationType, DigitalConfirmation, DomainError,
                    Driver, PaymentStatus, Reservation, ReservationStatus)

from .base import BaseTest


class BookingTests(BaseTest):
    def test_18_reserve(self):
        """TC-18 | UC-06 | A confirmed reservation is saved with a booking confirmation."""
        page = self.book(self.driver(), self.charger(), self.when(days=1))
        self.assertIn("Reservation confirmed", page)
        reservation = Reservation.query.one()
        self.assertEqual(reservation.status, ReservationStatus.CONFIRMED)
        self.assertEqual(reservation.confirmations[0].type, ConfirmationType.BOOKING)

    def test_19_summary_saves_nothing(self):
        """TC-19 | UC-06 | Seeing the summary does not save a reservation."""
        start = self.form_time(self.when(days=1))
        page = self.get(self.driver(), f"/reservations/new/{self.charger().chargerId}"
                                       f"?start={start}&minutes=60")
        self.assertIn("Reservation summary", page)
        self.assertEqual(Reservation.query.count(), 0)

    def test_20_past_time(self):
        """TC-20 | UC-06 | A start time in the past is rejected."""
        page = self.book(self.driver(), self.charger(), self.when(hours=-2))
        self.assertIn("in the past", page)

    def test_21_conflict(self):
        """TC-21 | UC-07 | An overlapping time is refused and other times are suggested."""
        start = self.when(days=1)
        charger = self.charger()
        self.book(self.driver(), charger, start)
        second = self.driver("driver2@chargespot.test")
        self.post(second, "/driver/vehicle",
                  {"plate": "XYZ 5678", "battery": "60", "connector": "CCS2"})
        page = self.book(second, charger, start + timedelta(minutes=30))
        self.assertIn("not available at the selected time", page)
        self.assertIn("Same charger at", page)

    def test_22_simultaneous_booking(self):
        """TC-22 | UC-07 | Two drivers confirm at the same moment: only one succeeds."""
        second = self.user("driver2@chargespot.test")
        second.vehicle.connectorType = self.charger().connectorType
        db.session.commit()
        drivers = [d.userId for d in Driver.query.all()]
        charger_id, start = self.charger().chargerId, self.when(days=2)
        gate, results = threading.Barrier(2), []

        def reserve(user_id):
            with self.app.app_context():
                driver = db.session.get(Driver, user_id)
                gate.wait()
                try:
                    driver.reserveCharger(charger_id, start, 60)
                    results.append("saved")
                except DomainError:
                    results.append("refused")

        threads = [threading.Thread(target=reserve, args=(d,)) for d in drivers]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(results), ["refused", "saved"])


class ManageTests(BaseTest):
    def make(self, start):
        self.client = self.driver()
        self.book(self.client, self.charger(), start)
        return Reservation.query.one()

    def test_23_modify(self):
        """TC-23 | UC-08 | The driver changes the time of a reservation."""
        reservation = self.make(self.when(days=1))
        new = self.when(days=1, hours=3)
        page = self.post(self.client, f"/reservations/{reservation.reservationId}/modify",
                         {"charger": reservation.chargerId, "start": self.form_time(new),
                          "minutes": "30"})
        self.assertIn("reservation was changed", page)
        self.assertEqual(Reservation.query.one().startTime, new)

    def test_24_cancel(self):
        """TC-24 | UC-08 | The driver cancels before the start time."""
        reservation = self.make(self.when(days=1))
        self.post(self.client, f"/reservations/{reservation.reservationId}/cancel")
        self.assertEqual(Reservation.query.one().status, ReservationStatus.CANCELED_BY_DRIVER)

    def test_25_cancel_after_start(self):
        """TC-25 | UC-08 | Cancellation is refused after the start time."""
        reservation = self.make(self.when())
        page = self.post(self.client, f"/reservations/{reservation.reservationId}/cancel")
        self.assertIn("only be canceled before", page)

    def shift(self, reservation, minutes):
        db.session.get(Reservation, reservation.reservationId).startTime = (
            datetime.now() - timedelta(minutes=minutes))
        db.session.commit()
        scheduler.run_jobs()

    def test_26_kept_during_grace(self):
        """TC-26 | UC-09 | After 14 minutes the reservation is still held."""
        self.shift(self.make(self.when()), 14)
        self.assertEqual(Reservation.query.one().status, ReservationStatus.CONFIRMED)

    def test_27_no_show(self):
        """TC-27 | UC-09 | After 15 minutes it is canceled, released and the driver told."""
        self.shift(self.make(self.when()), 16)
        reservation = Reservation.query.one()
        self.assertEqual(reservation.status, ReservationStatus.CANCELED_NO_SHOW)
        self.assertEqual(reservation.charger.status, ChargerStatus.AVAILABLE)
        notice = DigitalConfirmation.query.filter_by(type=ConfirmationType.CANCELLATION).one()
        self.assertEqual(notice.deliveryChannel, "E-mail")


class ChargingTests(BaseTest):
    def charge(self, seconds=12):
        """Reserve now, check in, wait (simulated) and disconnect."""
        self.client = self.driver()
        self.book(self.client, self.charger(), self.when())
        self.url = f"/reservations/{Reservation.query.one().reservationId}"
        self.assertIn("Charging has started", self.post(self.client, self.url + "/check-in"))
        self.assertEqual(self.charger().status, ChargerStatus.OCCUPIED)
        session = Reservation.query.one().session
        session.checkInTime = datetime.now() - timedelta(seconds=seconds)
        db.session.commit()
        self.post(self.client, self.url + "/disconnect")
        return Reservation.query.one().session

    def method(self, last_four="4242"):
        driver = self.user("driver@chargespot.test")
        return next(m for m in driver.activeMethods if m.lastFour == last_four)

    def test_28_check_in_too_early(self):
        """TC-28 | UC-10 | Check-in before the start time is refused."""
        client = self.driver()
        self.book(client, self.charger(), self.when(days=1))
        url = f"/reservations/{Reservation.query.one().reservationId}/check-in"
        self.assertIn("Check-in is open", self.post(client, url))

    def test_29_cost(self):
        """TC-29 | UC-10, UC-11 | Cost = kWh x price per kWh + service charge."""
        session = self.charge()
        base = round(session.energyDeliveredKWh * 1.60, 2)
        self.assertAlmostEqual(session.totalCost, base + 2.00, places=2)
        self.assertEqual(self.charger().status, ChargerStatus.AVAILABLE)

    def test_30_full_battery(self):
        """TC-30 | UC-10 | The session ends by itself when the battery is full."""
        client = self.driver()
        self.book(client, self.charger(), self.when(), 240)
        reservation = Reservation.query.one()
        self.post(client, f"/reservations/{reservation.reservationId}/check-in")
        reservation = Reservation.query.one()
        reservation.session.checkInTime = datetime.now() - timedelta(seconds=100)
        db.session.commit()
        scheduler.run_jobs()
        self.assertEqual(Reservation.query.one().session.energyDeliveredKWh, 60)

    def test_31_payment(self):
        """TC-31 | UC-11, UC-12 | Payment succeeds and sends a confirmation."""
        self.charge()
        page = self.post(self.client, self.url + "/pay",
                         {"method": self.method().paymentMethodId})
        self.assertIn("Payment successful", page)
        confirmation = DigitalConfirmation.query.filter_by(type=ConfirmationType.PAYMENT).one()
        page = self.get(self.client, f"/driver/confirmations/{confirmation.confirmationId}")
        self.assertIn("Energy used", page)
        self.assertIn("Amount charged", page)

    def test_32_payment_declined(self):
        """TC-32 | UC-11 | A declined card is recorded and the session is kept."""
        self.charge()
        self.post(self.client, "/driver/payments",
                  {"type": "Visa", "number": "1" * 12 + "0000"})
        page = self.post(self.client, self.url + "/pay",
                         {"method": self.method("0000").paymentMethodId})
        self.assertIn("declined", page)
        self.assertEqual(Reservation.query.one().session.payment.status, PaymentStatus.FAILED)

    def test_54_pay_twice_at_once(self):
        """TC-54 | UC-11 | Pressing Pay several times at once charges only one time."""
        self.charge()
        method = self.method().paymentMethodId
        url, statuses = self.url + "/pay", []
        gate = threading.Barrier(3)
        clients = [self.driver() for _ in range(3)]  # three browser tabs, logged in

        def press_pay(client):
            with client.session_transaction() as session:
                session["csrf"] = "token"
            gate.wait()
            response = client.post(url, data={"method": method, "csrf_token": "token"})
            statuses.append(response.status_code)

        threads = [threading.Thread(target=press_pay, args=(c,)) for c in clients]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        db.session.expire_all()
        self.assertEqual(statuses, [302, 302, 302])
        self.assertEqual(DigitalConfirmation.query.filter_by(type=ConfirmationType.PAYMENT).count(), 1)

    def test_33_history(self):
        """TC-33 | UC-13 | The history shows sessions, payments and confirmations."""
        self.charge()
        page = self.get(self.client, "/driver/history")
        for text in ("Al Olaya Hub", "Not paid", "Booking confirmation"):
            self.assertIn(text, page)

    def test_34_private_data(self):
        """TC-34 | UC-13 | A driver cannot open another driver's reservation."""
        self.charge()
        other = self.driver("driver2@chargespot.test")
        self.assertEqual(other.get(self.url).status_code, 404)
