"""Database models. Class, table and field names follow the Class Diagram (Figure 9)."""
import enum
import uuid
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.types import Integer, TypeDecorator
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()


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


class PaymentMethod(db.Model):
    __tablename__ = "PaymentMethod"

    paymentMethodId = uuid_pk()
    driverId = fk("Driver.userId")
    gatewayToken = db.Column(db.String(64), nullable=False)  # never the full card number
    type = db.Column(db.String(30), nullable=False)
    lastFour = db.Column(db.String(4), nullable=False)
    status = db.Column(db.Enum(PaymentMethodStatus), nullable=False, default=PaymentMethodStatus.ACTIVE)

    driver = db.relationship("Driver", back_populates="paymentMethods")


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
