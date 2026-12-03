"""Demo data. It is added automatically the first time the app runs (empty database)."""
from datetime import datetime
from decimal import Decimal

from models import (db, User, Driver, SystemAdmin, Role, Vehicle, PaymentMethod,
                    ChargingStation, Charger, ConnectorType as C, PowerType as P,
                    StationStatus, ChargerStatus as S)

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


def seed_if_empty():
    if User.query.first():
        return

    roles = {name: Role(name=name, permissions=perms) for name, perms in ROLES.items()}
    db.session.add_all(roles.values())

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
        driver.vehicle = Vehicle(plateNumber=plate, batteryCapacityKWh=Decimal(battery),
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
                connectorType=connector, powerType=power, pricePerKWh=Decimal(price),
                status=status, lastSensorUpdate=datetime.now()))
        db.session.add(station)

    db.session.commit()
