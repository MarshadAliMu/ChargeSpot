# ChargeSpot

Electric Vehicle Charging Station Management System (CS 1350, Software Engineering 1).

## Run

```
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000 (Python 3.10 or newer).

The database (`instance/chargespot.db`) is created with demo data on the first run.
To start again from clean data, stop the app and delete that file.

## Demo accounts

| Account          | E-mail                   | Password     |
|------------------|--------------------------|--------------|
| Driver           | driver@chargespot.test   | Driver@12345 |
| Driver 2         | driver2@chargespot.test  | Driver@12345 |
| Super Admin      | admin@chargespot.test    | Admin@12345  |
| Station Operator | operator@chargespot.test | Admin@12345  |
| Analyst          | analyst@chargespot.test  | Admin@12345  |

Admins have a second verification step. The e-mail is simulated: the code is shown
on the verification page and printed in the terminal.

## Trying the driver side

1. Log in as the driver, open **Stations**, choose a station and press **Reserve**.
2. Keep the suggested start time (now), check availability and confirm.
3. Press **Check In and Start Charging** (open for 15 minutes from the start time).
4. Charging is simulated: 1 second = 1 minute. Press **Disconnect**, or wait until the battery is full.
5. Pay. A card number ending in `0000` is declined, to show a failed payment.
6. To show the 15-minute no-show rule, reserve again and use the **Demo tool** button.

Business rules such as the service charge and the grace period are in `config.py`.
External services (maps, payment gateway, notifications) are simulated in `adapters.py`.

The history driver (history@chargespot.test, same driver password) owns the sample
past sessions used by the dashboard and reports.

## Admin dashboard

| Page | Use case |
|------|----------|
| Stations and Chargers | UC-14, UC-15, UC-16 |
| Out of Service, Reservations (admin override) | UC-15 |
| IoT Simulator (sensor signals, "Go silent" shows Unknown) | UC-17 |
| Dashboard, Usage Monitoring, Reservation Trends | UC-18 |
| Reports, with PDF / CSV export | UC-19, UC-20 |
| Accounts and Roles, Audit Log | UC-21 |
| Backups (manual, daily, recovery test, restore) | UC-22 |

Backups are saved in `instance/backups`. They are not encrypted in this simulation.

## Progress

- [x] Stage 1: database, log in, access control, layout
- [x] Stage 2: driver side
- [x] Stage 3: admin side
- [ ] Stage 4: tests and documentation
