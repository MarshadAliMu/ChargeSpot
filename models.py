"""Database models. Class, table and field names follow the Class Diagram (Figure 9)."""
import enum
import uuid
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import update
from sqlalchemy.types import Integer, TypeDecorator
from werkzeug.security import check_password_hash, generate_password_hash

import config
from adapters import MapsAdapter, NotificationAdapter, PaymentGatewayAdapter

db = SQLAlchemy()


class DomainError(Exception):
    """A business rule was broken. The message is shown to the user."""


def cents(value):
    return Decimal(value).quantize(Decimal("0.01"), ROUND_HALF_UP)


# ---------- Column helpers ----------
class Money(TypeDecorator):
    """Exact decimal with 2 places (SQLite has no decimal type, so we store value x 100)."""
    impl = Integer
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return int((Decimal(str(value)) * 100).quantize(Decimal("1"), ROUND_HALF_UP))

    def process_result_value(self, value, dialect):
        return None if value is None else Decimal(value) / 100


def uuid_pk():
    return db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))


def fk(target, **kwargs):
    kwargs.setdefault("nullable", False)
    return db.Column(db.String(36), db.ForeignKey(target), **kwargs)


# ---------- Enumerations ----------
class Label(enum.Enum):
    @property
    def label(self):
        return self.value


class AccountStatus(Label):
    ACTIVE = "Active"
    SUSPENDED = "Suspended"


class ConnectorType(Label):
    TYPE2 = "Type 2"
    CCS2 = "CCS2"
    CHADEMO = "CHAdeMO"
    GBT = "GB/T"


class PowerType(Label):
    AC = "AC"
    DC = "DC"


class PaymentMethodStatus(Label):
    ACTIVE = "Active"
    REMOVED = "Removed"


class ReservationStatus(Label):
    CONFIRMED = "Confirmed"
    CHECKED_IN = "Checked In"
    COMPLETED = "Completed"
    CANCELED_BY_DRIVER = "Canceled by Driver"
    CANCELED_NO_SHOW = "Canceled (No-Show)"
    CANCELED_BY_ADMIN = "Canceled by Admin"


class SessionStatus(Label):
    CHARGING = "Charging"
    COMPLETED = "Completed"


class PaymentStatus(Label):
    PENDING = "Pending"
    PAID = "Paid"
    FAILED = "Failed"


class ConfirmationType(Label):
    BOOKING = "Booking"
    PAYMENT = "Payment"
    CANCELLATION = "Cancellation"


class StationStatus(Label):
    ACTIVE = "Active"
    INACTIVE = "Inactive"


class ChargerStatus(Label):
    AVAILABLE = "Available"
    RESERVED = "Reserved"
    OCCUPIED = "Occupied"
    OUT_OF_SERVICE = "Out of Service"
    UNKNOWN = "Unknown"


class IssueStatus(Label):
    OPEN = "Open"
    RESOLVED = "Resolved"


class ReportType(Label):
    USAGE = "Usage"
    REVENUE = "Revenue"
    ANALYSIS = "Utilization and Revenue"


class ReportFormat(Label):
    PDF = "PDF"
    CSV = "CSV"


class BackupType(Label):
    SCHEDULED = "Scheduled"
    MANUAL = "Manual"


class BackupStatus(Label):
    SUCCESS = "Success"
    FAILED = "Failed"


# ---------- Users ----------
class User(db.Model):
    """Abstract user: Driver and SystemAdmin inherit from it."""
    __tablename__ = "User"

    userId = uuid_pk()
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), nullable=False, unique=True)
    phone = db.Column(db.String(20), nullable=False)
    accountStatus = db.Column(db.Enum(AccountStatus), nullable=False, default=AccountStatus.ACTIVE)
    passwordHash = db.Column(db.String(255), nullable=False)
    userType = db.Column(db.String(20), nullable=False)  # technical column for inheritance

    __mapper_args__ = {"polymorphic_on": userType, "polymorphic_abstract": True}

    def setPassword(self, password):
        self.passwordHash = generate_password_hash(password)

    def login(self, password):
        return check_password_hash(self.passwordHash, password)

    def updateProfile(self, name, email, phone):
        self.name, self.email, self.phone = name, email, phone


class Driver(User):
    __tablename__ = "Driver"

    userId = db.Column(db.String(36), db.ForeignKey("User.userId"), primary_key=True)

    vehicle = db.relationship("Vehicle", back_populates="driver", uselist=False)
    paymentMethods = db.relationship("PaymentMethod", back_populates="driver")
    reservations = db.relationship("Reservation", back_populates="driver")

    __mapper_args__ = {"polymorphic_identity": "Driver"}

    @property
    def activeMethods(self):
        return [m for m in self.paymentMethods if m.status == PaymentMethodStatus.ACTIVE]

    def searchStations(self, latitude, longitude, connectorType=None, maxPrice=None,
                       maxDistance=None, availableOnly=False):
        """UC-05: list of (station, distance, matching chargers), nearest first."""
        results = []
        for station in ChargingStation.query.filter_by(status=StationStatus.ACTIVE):
            chargers = [c for c in station.chargers
                        if c.status != ChargerStatus.OUT_OF_SERVICE
                        and (connectorType is None or c.connectorType == connectorType)
                        and (maxPrice is None or c.pricePerKWh <= maxPrice)
                        and (not availableOnly or c.status == ChargerStatus.AVAILABLE)]
            distance = MapsAdapter.distance_km(latitude, longitude,
                                               station.latitude, station.longitude)
            if chargers and (maxDistance is None or distance <= maxDistance):
                results.append((station, distance, chargers))
        return sorted(results, key=lambda item: item[1])

    def reserveCharger(self, chargerId, startTime, minutes):
        reservation = Reservation(driverId=self.userId, chargerId=chargerId, startTime=startTime,
                                  estimatedDuration=timedelta(minutes=minutes),
                                  gracePeriodMinutes=config.GRACE_MINUTES)
        reservation.confirm()
        return reservation

    def checkIn(self, reservation):
        return ChargingSession.start(reservation)


class Role(db.Model):
    __tablename__ = "Role"

    roleId = uuid_pk()
    name = db.Column(db.String(50), nullable=False, unique=True)
    permissions = db.Column(db.JSON, nullable=False, default=list)

    admins = db.relationship("SystemAdmin", back_populates="role")


class SystemAdmin(User):
    __tablename__ = "SystemAdmin"

    userId = db.Column(db.String(36), db.ForeignKey("User.userId"), primary_key=True)
    roleId = fk("Role.roleId")

    role = db.relationship("Role", back_populates="admins")
    reports = db.relationship("Report", back_populates="admin")

    __mapper_args__ = {"polymorphic_identity": "SystemAdmin"}

    def hasPermission(self, permission):
        return permission in self.role.permissions


# ---------- Driver data ----------
class Vehicle(db.Model):
    __tablename__ = "Vehicle"

    vehicleId = uuid_pk()
    driverId = fk("Driver.userId", unique=True)  # Driver owns 1 vehicle
    plateNumber = db.Column(db.String(20), nullable=False, unique=True)
    batteryCapacityKWh = db.Column(Money, nullable=False)
    connectorType = db.Column(db.Enum(ConnectorType), nullable=False)

    driver = db.relationship("Driver", back_populates="vehicle")

    def updateDetails(self, plateNumber, batteryCapacityKWh, connectorType):
        self.plateNumber = plateNumber
        self.batteryCapacityKWh = batteryCapacityKWh
        self.connectorType = connectorType


class PaymentMethod(db.Model):
    __tablename__ = "PaymentMethod"

    paymentMethodId = uuid_pk()
    driverId = fk("Driver.userId")
    gatewayToken = db.Column(db.String(64), nullable=False)  # never the full card number
    type = db.Column(db.String(30), nullable=False)
    lastFour = db.Column(db.String(4), nullable=False)
    status = db.Column(db.Enum(PaymentMethodStatus), nullable=False, default=PaymentMethodStatus.ACTIVE)

    driver = db.relationship("Driver", back_populates="paymentMethods")

    def manage(self, type=None, cardNumber=None, remove=False):
        """Add, edit or delete a saved payment method (only the gateway token is kept)."""
        if remove:
            self.status = PaymentMethodStatus.REMOVED
            return
        if type:
            self.type = type
        if cardNumber:
            self.gatewayToken, self.lastFour = PaymentGatewayAdapter.tokenize(cardNumber)


# ---------- Infrastructure ----------
class ChargingStation(db.Model):
    __tablename__ = "ChargingStation"
    __table_args__ = (db.UniqueConstraint("latitude", "longitude"),)

    stationId = uuid_pk()
    name = db.Column(db.String(100), nullable=False)
    streetAddress = db.Column(db.String(200), nullable=False)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    status = db.Column(db.Enum(StationStatus), nullable=False, default=StationStatus.INACTIVE)

    chargers = db.relationship("Charger", back_populates="station")


class Charger(db.Model):
    __tablename__ = "Charger"
    __table_args__ = (db.CheckConstraint('"pricePerKWh" > 0'),)

    chargerId = uuid_pk()
    stationId = fk("ChargingStation.stationId", index=True)
    connectorType = db.Column(db.Enum(ConnectorType), nullable=False)
    powerType = db.Column(db.Enum(PowerType), nullable=False)
    pricePerKWh = db.Column(Money, nullable=False)
    status = db.Column(db.Enum(ChargerStatus), nullable=False,
                       default=ChargerStatus.OUT_OF_SERVICE, index=True)
    lastSensorUpdate = db.Column(db.DateTime)

    station = db.relationship("ChargingStation", back_populates="chargers")
    reservations = db.relationship("Reservation", back_populates="charger")
    sensorReadings = db.relationship("SensorReading", back_populates="charger")
    issues = db.relationship("ChargerIssue", back_populates="charger")

    @property
    def shortId(self):
        return self.chargerId[:8].upper()

    def conflicts(self, start, end, excludeId=None):
        """UC-07: reservations that overlap the window [start, end)."""
        active = Reservation.query.filter(
            Reservation.chargerId == self.chargerId,
            Reservation.status.in_([ReservationStatus.CONFIRMED, ReservationStatus.CHECKED_IN]))
        return [r for r in active
                if r.reservationId != excludeId and r.startTime < end and start < r.endTime]

    def activeSession(self):
        return (ChargingSession.query.join(Reservation)
                .filter(Reservation.chargerId == self.chargerId,
                        ChargingSession.status == SessionStatus.CHARGING).first())

    def unavailableReason(self, start, end, vehicle, excludeId=None):
        """Why this charger cannot be booked for the window, or None if it can."""
        if self.station.status != StationStatus.ACTIVE:
            return "This station is not active."
        if self.status in (ChargerStatus.OUT_OF_SERVICE, ChargerStatus.UNKNOWN):
            return f"This charger is currently {self.status.label}."
        if vehicle and self.connectorType != vehicle.connectorType:
            return (f"This charger has a {self.connectorType.label} connector, but your vehicle "
                    f"needs {vehicle.connectorType.label}.")
        if self.status == ChargerStatus.OCCUPIED and start < datetime.now() + timedelta(minutes=15):
            return "This charger is not available at the selected time (it is occupied now)."
        if self.conflicts(start, end, excludeId):
            return "This charger is not available at the selected time."
        return None

    def nextFreeTimes(self, start, duration, excludeId=None, count=3):
        """Suggest later start times on this charger (Table 6, extension 4a)."""
        later = self.conflicts(start, start + timedelta(days=2), excludeId)
        candidates = sorted({r.endTime for r in later} | {start + timedelta(minutes=15)})
        free = []
        for time in candidates:
            if time.second or time.microsecond:
                time = time.replace(second=0, microsecond=0) + timedelta(minutes=1)
            if not self.conflicts(time, time + duration, excludeId) and time not in free:
                free.append(time)
        return free[:count]

    def estimateCost(self, minutes, vehicle):
        energy = min(Decimal(config.POWER_KW[self.powerType.value] * minutes) / 60,
                     vehicle.batteryCapacityKWh)
        return cents(energy * self.pricePerKWh) + config.SERVICE_CHARGE

    def refreshStatus(self):
        """Keep Available / Reserved / Occupied in step with reservations and sessions."""
        if self.status in (ChargerStatus.OUT_OF_SERVICE, ChargerStatus.UNKNOWN):
            return
        if self.activeSession():
            self.status = ChargerStatus.OCCUPIED
        elif self.status in (ChargerStatus.AVAILABLE, ChargerStatus.RESERVED):
            now = datetime.now()
            reserved = any(r.status == ReservationStatus.CONFIRMED
                           for r in self.conflicts(now, now + timedelta(seconds=1)))
            self.status = ChargerStatus.RESERVED if reserved else ChargerStatus.AVAILABLE


class SensorReading(db.Model):
    __tablename__ = "SensorReading"

    readingId = uuid_pk()
    chargerId = fk("Charger.chargerId")
    reportedStatus = db.Column(db.Enum(ChargerStatus), nullable=False)
    receivedAt = db.Column(db.DateTime, nullable=False, default=datetime.now)

    charger = db.relationship("Charger", back_populates="sensorReadings")


class ChargerIssue(db.Model):
    __tablename__ = "ChargerIssue"

    issueId = uuid_pk()
    chargerId = fk("Charger.chargerId")
    reason = db.Column(db.String(200), nullable=False)
    status = db.Column(db.Enum(IssueStatus), nullable=False, default=IssueStatus.OPEN)
    detectedAt = db.Column(db.DateTime, nullable=False, default=datetime.now)
    resolvedAt = db.Column(db.DateTime)

    charger = db.relationship("Charger", back_populates="issues")


# ---------- Reservation, charging and payment ----------
class Reservation(db.Model):
    __tablename__ = "Reservation"
    __table_args__ = (db.Index("ix_reservation_window", "chargerId", "status", "startTime"),)

    reservationId = uuid_pk()
    driverId = fk("Driver.userId")
    chargerId = fk("Charger.chargerId")
    startTime = db.Column(db.DateTime, nullable=False)
    estimatedDuration = db.Column(db.Interval, nullable=False)
    status = db.Column(db.Enum(ReservationStatus), nullable=False, default=ReservationStatus.CONFIRMED)
    gracePeriodMinutes = db.Column(db.Integer, nullable=False, default=15)
    createdAt = db.Column(db.DateTime, nullable=False, default=datetime.now)

    driver = db.relationship("Driver", back_populates="reservations")
    charger = db.relationship("Charger", back_populates="reservations")
    session = db.relationship("ChargingSession", back_populates="reservation", uselist=False)
    confirmations = db.relationship("DigitalConfirmation", back_populates="reservation")

    @property
    def endTime(self):
        return self.startTime + self.estimatedDuration

    @property
    def checkInDeadline(self):
        return self.startTime + timedelta(minutes=self.gracePeriodMinutes)

    @property
    def canChange(self):
        """D6: only before the reserved window begins."""
        return self.status == ReservationStatus.CONFIRMED and datetime.now() < self.startTime

    @property
    def canCheckIn(self):
        """D8: from the start time until the end of the grace period."""
        return (self.status == ReservationStatus.CONFIRMED
                and self.startTime <= datetime.now() <= self.checkInDeadline)

    @staticmethod
    def check(driver, charger, start, minutes, excludeId=None):
        """Raise DomainError if the driver may not book this charger at this time."""
        now = datetime.now()
        if minutes not in config.DURATIONS:
            raise DomainError("Choose a valid duration from the list.")
        if start < now - timedelta(minutes=config.PAST_TOLERANCE_MINUTES):
            raise DomainError("The start time is in the past. Please enter a future time.")
        if start > now + timedelta(days=config.MAX_DAYS_AHEAD):
            raise DomainError(f"You can book at most {config.MAX_DAYS_AHEAD} days ahead.")
        if driver.vehicle is None:
            raise DomainError("Save your vehicle information before reserving.")
        if not driver.activeMethods:
            raise DomainError("Add a payment method before reserving.")
        end = start + timedelta(minutes=minutes)
        reason = charger.unavailableReason(start, end, driver.vehicle, excludeId)
        if reason:
            raise DomainError(reason)
        for other in driver.reservations:
            if (other.reservationId != excludeId and other.startTime < end and start < other.endTime
                    and other.status in (ReservationStatus.CONFIRMED, ReservationStatus.CHECKED_IN)):
                raise DomainError("You already have another reservation at this time.")

    def confirm(self):
        """Save a new reservation. The check and the save happen in one locked transaction."""
        self._saveIfFree(self.chargerId, self.startTime, self.estimatedDuration)

    def modify(self, startTime, minutes, chargerId=None):
        self._saveIfFree(chargerId or self.chargerId, startTime, timedelta(minutes=minutes),
                         existingId=self.reservationId)

    def _saveIfFree(self, chargerId, start, duration, existingId=None):
        driverId = self.driverId
        db.session.rollback()  # start a fresh transaction
        try:
            # Writing first locks the database, so two drivers cannot pass the check together.
            lock_charger(chargerId)
            if existingId and not self.canChange:
                raise DomainError("This reservation can no longer be changed.")
            charger = db.session.get(Charger, chargerId)
            Reservation.check(db.session.get(Driver, driverId), charger, start,
                              int(duration.total_seconds() // 60), existingId)
            old_charger = self.charger if existingId else None
            self.charger, self.startTime, self.estimatedDuration = charger, start, duration
            self.driverId = driverId
            db.session.add(self)
            db.session.flush()
            for item in {charger, old_charger or charger}:
                item.refreshStatus()
            confirmation = DigitalConfirmation.generate(self, ConfirmationType.BOOKING)
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise
        confirmation.send()

    def _close(self, newStatus, channel):
        """Move a Confirmed reservation to a canceled status (only once)."""
        changed = db.session.execute(
            update(Reservation)
            .where(Reservation.reservationId == self.reservationId,
                   Reservation.status == ReservationStatus.CONFIRMED)
            .values(status=newStatus)).rowcount
        if not changed:
            return False
        self.charger.refreshStatus()
        confirmation = DigitalConfirmation.generate(self, ConfirmationType.CANCELLATION, channel=channel)
        db.session.commit()
        confirmation.send()
        return True

    def cancel(self):
        if not self.canChange or not self._close(ReservationStatus.CANCELED_BY_DRIVER, "In-App"):
            raise DomainError("A reservation can only be canceled before its start time.")

    def releaseNoShow(self):
        """UC-09: cancel automatically when the grace period has passed."""
        if self.status != ReservationStatus.CONFIRMED or datetime.now() <= self.checkInDeadline:
            return False
        return self._close(ReservationStatus.CANCELED_NO_SHOW, "E-mail")


class ChargingSession(db.Model):
    __tablename__ = "ChargingSession"

    sessionId = uuid_pk()
    reservationId = fk("Reservation.reservationId", unique=True)  # at most 1 session
    checkInTime = db.Column(db.DateTime, nullable=False, default=datetime.now)
    endTime = db.Column(db.DateTime)
    energyDeliveredKWh = db.Column(Money, nullable=False, default=0)
    totalCost = db.Column(Money, nullable=False, default=0)
    status = db.Column(db.Enum(SessionStatus), nullable=False, default=SessionStatus.CHARGING)

    reservation = db.relationship("Reservation", back_populates="session")
    payment = db.relationship("Payment", back_populates="session", uselist=False)

    @classmethod
    def start(cls, reservation):
        """UC-10: check in and start charging."""
        db.session.rollback()
        try:
            lock_charger(reservation.chargerId)
            if not reservation.canCheckIn:
                raise DomainError(
                    f"Check-in is open from {reservation.startTime:%H:%M} to "
                    f"{reservation.checkInDeadline:%H:%M} on {reservation.startTime:%d %b}.")
            charger = reservation.charger
            if charger.status in (ChargerStatus.OUT_OF_SERVICE, ChargerStatus.UNKNOWN):
                raise DomainError(f"This charger is currently {charger.status.label}.")
            if charger.status == ChargerStatus.OCCUPIED:
                raise DomainError("The charger is still occupied. Please wait a moment and try again.")
            reservation.status = ReservationStatus.CHECKED_IN
            session = cls(reservation=reservation, checkInTime=datetime.now())
            db.session.add(session)
            charger.status = ChargerStatus.OCCUPIED
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise
        return session

    def progress(self):
        """Simulated meter: (energy delivered so far, energy needed to fill the battery)."""
        battery = self.reservation.driver.vehicle.batteryCapacityKWh
        needed = cents(battery * (1 - config.START_BATTERY_LEVEL))
        seconds = Decimal(str((datetime.now() - self.checkInTime).total_seconds()))
        power = config.POWER_KW[self.reservation.charger.powerType.value]
        energy = cents(seconds * config.SIM_MINUTES_PER_SECOND * power / 60)
        return min(energy, needed), needed

    def complete(self):
        """End the session (battery full, disconnected or booked time over)."""
        energy, _ = self.progress()
        changed = db.session.execute(
            update(ChargingSession)
            .where(ChargingSession.sessionId == self.sessionId,
                   ChargingSession.status == SessionStatus.CHARGING)
            .values(status=SessionStatus.COMPLETED)).rowcount
        if not changed:
            return
        self.endTime = datetime.now()
        self.energyDeliveredKWh = energy
        self.calculateCost()
        self.reservation.status = ReservationStatus.COMPLETED
        charger = self.reservation.charger
        if charger.status == ChargerStatus.OCCUPIED:
            charger.status = ChargerStatus.AVAILABLE
        db.session.flush()
        charger.refreshStatus()
        db.session.commit()

    def autoComplete(self):
        energy, needed = self.progress()
        if energy >= needed or datetime.now() >= self.reservation.endTime:
            self.complete()

    def calculateCost(self):
        """Total = kWh x price per kWh (base fee) + service charge."""
        base = cents(self.energyDeliveredKWh * self.reservation.charger.pricePerKWh)
        self.totalCost = base + config.SERVICE_CHARGE
        return base, config.SERVICE_CHARGE


class Payment(db.Model):
    __tablename__ = "Payment"

    paymentId = uuid_pk()
    sessionId = fk("ChargingSession.sessionId", unique=True)  # at most 1 payment
    paymentMethodId = fk("PaymentMethod.paymentMethodId")
    baseAmount = db.Column(Money, nullable=False)
    serviceCharge = db.Column(Money, nullable=False)
    totalAmount = db.Column(Money, nullable=False)
    status = db.Column(db.Enum(PaymentStatus), nullable=False, default=PaymentStatus.PENDING)
    transactionReference = db.Column(db.String(64))

    session = db.relationship("ChargingSession", back_populates="payment")
    paymentMethod = db.relationship("PaymentMethod")

    def process(self):
        """UC-11: charge the saved method through the gateway. Returns True on success."""
        if self.status == PaymentStatus.PAID:
            raise DomainError("This session is already paid.")
        ok, reference = PaymentGatewayAdapter.charge(self.paymentMethod.gatewayToken,
                                                     self.totalAmount)
        self.transactionReference = reference
        if not ok:
            self.markFailed()
            return False
        self.status = PaymentStatus.PAID
        db.session.flush()
        confirmation = DigitalConfirmation.generate(self.session.reservation,
                                                    ConfirmationType.PAYMENT, payment=self)
        db.session.commit()
        confirmation.send()
        return True

    def markFailed(self):
        self.status = PaymentStatus.FAILED
        db.session.commit()


class DigitalConfirmation(db.Model):
    __tablename__ = "DigitalConfirmation"

    confirmationId = uuid_pk()
    reservationId = fk("Reservation.reservationId")
    paymentId = fk("Payment.paymentId", nullable=True, unique=True)
    type = db.Column(db.Enum(ConfirmationType), nullable=False)
    generatedAt = db.Column(db.DateTime, nullable=False, default=datetime.now)
    deliveryChannel = db.Column(db.String(30), nullable=False, default="In-App")

    reservation = db.relationship("Reservation", back_populates="confirmations")
    payment = db.relationship("Payment")

    @classmethod
    def generate(cls, reservation, type, payment=None, channel="In-App"):
        confirmation = cls(reservation=reservation, type=type, payment=payment,
                           deliveryChannel=channel)
        db.session.add(confirmation)
        return confirmation

    def send(self):
        NotificationAdapter.send(self.reservation.driver.email, self.deliveryChannel,
                                 f"{self.type.label} confirmation")


# ---------- Administration ----------
class Report(db.Model):
    __tablename__ = "Report"

    reportId = uuid_pk()
    adminId = fk("SystemAdmin.userId")
    type = db.Column(db.Enum(ReportType), nullable=False)
    periodStart = db.Column(db.Date, nullable=False)
    periodEnd = db.Column(db.Date, nullable=False)
    format = db.Column(db.Enum(ReportFormat))

    admin = db.relationship("SystemAdmin", back_populates="reports")


class AuditLog(db.Model):
    __tablename__ = "AuditLog"

    auditId = uuid_pk()
    actorId = fk("User.userId", index=True)
    action = db.Column(db.String(200), nullable=False)
    entityType = db.Column(db.String(50), nullable=False)
    entityId = db.Column(db.String(36))
    timestamp = db.Column(db.DateTime, nullable=False, default=datetime.now)

    actor = db.relationship("User")


class BackupRecord(db.Model):
    __tablename__ = "BackupRecord"

    backupId = uuid_pk()
    type = db.Column(db.Enum(BackupType), nullable=False)
    createdAt = db.Column(db.DateTime, nullable=False, default=datetime.now)
    status = db.Column(db.Enum(BackupStatus), nullable=False)
    storageLocation = db.Column(db.String(255), nullable=False)


def lock_charger(chargerId):
    """A no-change UPDATE: SQLite then holds the write lock until commit or rollback."""
    db.session.execute(update(Charger).where(Charger.chargerId == chargerId)
                       .values(status=Charger.status))
