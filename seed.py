"""Demo data. It is added automatically the first time the app runs (empty database)."""
import random
from datetime import datetime, timedelta

from config import POWER_KW
from models import (db, User, Driver, SystemAdmin, Role, Vehicle, PaymentMethod,
                    ChargingStation, Charger, ChargingSession, Payment, PaymentStatus,
                    Reservation, ReservationStatus as R, SessionStatus, ConnectorType as C,
                    PowerType as P, StationStatus, ChargerStatus as S)

# Demo accounts only (also listed in README.md)
ADMIN_PASSWORD = "Admin@12345"
DRIVER_PASSWORD = "Driver@12345"

ROLES = {
    "Super Admin": ["view_dashboard", "manage_stations", "manage_chargers", "manage_accounts",
                    "manage_roles", "view_reports", "manage_backups"],
    "Station Operator": ["view_dashboard", "manage_stations", "manage_chargers"],
    "Analyst": ["view_dashboard", "view_reports"],
}

# name, address, latitude, longitude, [(connector, power, price, status)]
STATIONS = [
    ("Al Olaya Hub", "Olaya Street, Riyadh", 24.6949, 46.6853,
     [(C.CCS2, P.DC, "1.60", S.AVAILABLE), (C.TYPE2, P.AC, "0.90", S.AVAILABLE),
      (C.CHADEMO, P.DC, "1.50", S.OCCUPIED)]),
    ("IMSIU Campus Station", "Imam Mohammad Ibn Saud University, Riyadh", 24.8153, 46.7010,
     [(C.TYPE2, P.AC, "0.75", S.AVAILABLE), (C.CCS2, P.DC, "1.40", S.AVAILABLE)]),
    ("Granada Mall Chargers", "Eastern Ring Road, Riyadh", 24.7806, 46.7289,
     [(C.CCS2, P.DC, "1.80", S.AVAILABLE), (C.GBT, P.DC, "1.70", S.OUT_OF_SERVICE)]),
    ("Diriyah Gate Station", "King Khalid Road, Diriyah", 24.7340, 46.5750,
     [(C.TYPE2, P.AC, "1.00", S.AVAILABLE), (C.CCS2, P.DC, "2.00", S.AVAILABLE)]),
    ("Airport Road Station", "Airport Road, Riyadh", 24.9250, 46.7220, []),
]


def seed_if_empty(history=True):
    if User.query.first():
        return

    roles = {}
    for role_name, permissions in ROLES.items():
        roles[role_name] = Role(name=role_name, permissions=permissions)
        db.session.add(roles[role_name])

    for name, email, role in [("Sara Admin", "admin@chargespot.test", "Super Admin"),
                              ("Omar Operator", "operator@chargespot.test", "Station Operator"),
                              ("Aisha Analyst", "analyst@chargespot.test", "Analyst")]:
        admin = SystemAdmin(name=name, email=email, phone="0500000000", role=roles[role])
        admin.setPassword(ADMIN_PASSWORD)
        db.session.add(admin)

    for name, email, plate, battery, connector, last_four in [
            ("Khalid Driver", "driver@chargespot.test", "ABC 1234", "75", C.CCS2, "4242"),
            ("Noura Driver", "driver2@chargespot.test", "XYZ 5678", "60", C.TYPE2, "1111")]:
        driver = Driver(name=name, email=email, phone="0550000000")
        driver.setPassword(DRIVER_PASSWORD)
        driver.vehicle = Vehicle(plateNumber=plate, batteryCapacityKWh=float(battery),
                                 connectorType=connector)
        driver.paymentMethods.append(PaymentMethod(
            gatewayToken=f"tok_demo_{last_four}", type="Credit Card", lastFour=last_four))
        db.session.add(driver)

    for name, address, lat, lng, chargers in STATIONS:
        station = ChargingStation(
            name=name, streetAddress=address, latitude=lat, longitude=lng,
            status=StationStatus.ACTIVE if chargers else StationStatus.INACTIVE)
        for connector, power, price, status in chargers:
            station.chargers.append(Charger(
                connectorType=connector, powerType=power, pricePerKWh=float(price),
                status=status, lastSensorUpdate=datetime.now()))
        db.session.add(station)

    db.session.commit()
    if history:
        seed_history()


def sort_key(charger):
    return charger.station.name, charger.connectorType.name


def seed_history(days=45):
    """Sample past activity, so that the dashboard, trends and reports have data."""
    random_ = random.Random(1350)
    driver = Driver(name="Faisal History", email="history@chargespot.test", phone="0550000000")
    driver.setPassword(DRIVER_PASSWORD)
    driver.vehicle = Vehicle(plateNumber="HIS 1000", batteryCapacityKWh=70,
                             connectorType=C.CCS2)
    method = PaymentMethod(gatewayToken="tok_demo_9999", type="Mada", lastFour="9999")
    driver.paymentMethods.append(method)
    db.session.add(driver)
    chargers = Charger.query.filter(Charger.status != S.OUT_OF_SERVICE).all()
    chargers.sort(key=sort_key)  # same order every time
    now = datetime.now()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)

    for back in range(days, -1, -1):
        for number in range(random_.randint(5, 12)):
            charger = random_.choice(chargers)
            minutes = random_.choice([30, 45, 60, 90, 120])
            if back:
                start = midnight - timedelta(days=back) + timedelta(hours=7 + number)
            else:  # today: sessions that already ended
                start = max(midnight, now - timedelta(hours=number + 3))
            outcome = random_.choices(
                [R.COMPLETED, R.CANCELED_BY_DRIVER, R.CANCELED_NO_SHOW, R.CANCELED_BY_ADMIN],
                weights=[80, 10, 7, 3])[0]
            if back == 0:
                if number > 3 or start + timedelta(minutes=minutes) >= now:
                    continue
                outcome = R.COMPLETED
            reservation = Reservation(driver=driver, charger=charger, startTime=start,
                                      estimatedDuration=timedelta(minutes=minutes),
                                      status=outcome, createdAt=start - timedelta(hours=5))
            db.session.add(reservation)
            if outcome != R.COMPLETED:
                continue
            power = POWER_KW[charger.powerType.value]
            used_part = random_.randint(40, 95) / 100  # cars do not charge all the time
            energy = round(power * minutes / 60 * used_part, 2)
            energy = min(energy, 56)
            session = ChargingSession(
                reservation=reservation, checkInTime=start,
                endTime=start + timedelta(minutes=minutes), energyDeliveredKWh=energy,
                status=SessionStatus.COMPLETED)
            base, service = session.calculateCost()
            db.session.add(Payment(
                session=session, paymentMethod=method, baseAmount=base, serviceCharge=service,
                totalAmount=session.totalCost, status=PaymentStatus.PAID,
                transactionReference=f"TXN-DEMO-{back:02d}{number:02d}"))
    db.session.commit()
