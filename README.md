# ChargeSpot

Electric Vehicle Charging Station Management System.
Course project: CS 1350 Software Engineering 1, Imam Mohammad Ibn Saud Islamic University.

**Team:** Sultan Mohammed Aljallal (Team Leader), Marshad Ali Musallam,
Abdullah Abdulrahman Bintalb, Faisal Abdulaziz Alhassoun.

Drivers search for stations, reserve a charger, check in, charge and pay (mobile-friendly
pages). System admins manage stations, chargers, accounts, reports and backups (web dashboard).

The interface is available in **English and Arabic** (right-to-left), with a **light and dark
mode**. Use the buttons at the top of every page; the choices are remembered.

## How to run

You need Python 3.10 or newer (developed and tested with Python 3.15 on Windows).
Open a terminal **in this folder** and run:

```
pip install -r requirements.txt
python app.py
```

Then open http://127.0.0.1:5000. Press `Ctrl+C` to stop.

If `pip` is not recognized, use `python -m pip install -r requirements.txt`.

The database (`instance/chargespot_data.db`) is created with demo data on the first run,
including 45 days of sample history. **To reset the data** (for example before a
presentation), stop the app, delete that file and start again.

## Demo accounts

| Account          | E-mail                   | Password     |
|------------------|--------------------------|--------------|
| Driver           | driver@chargespot.test   | Driver@12345 |
| Driver 2         | driver2@chargespot.test  | Driver@12345 |
| History driver   | history@chargespot.test  | Driver@12345 |
| Super Admin      | admin@chargespot.test    | Admin@12345  |
| Station Operator | operator@chargespot.test | Admin@12345  |
| Analyst          | analyst@chargespot.test  | Admin@12345  |

Admins have a second verification step. The e-mail is simulated: the code is shown on
the verification page and printed in the terminal. Five failed logins lock an account
for 15 minutes.

## Quick tour

**Driver**
1. **Stations** → choose a station → **Reserve** a charger marked "Fits my car".
2. Keep the suggested start time (now) → **Check Availability** → **Confirm Reservation**.
3. **Check In and Start Charging** (open for 15 minutes from the start time).
4. Charging is simulated (1 second = 1 minute). Press **Disconnect**, or wait until full.
5. **Pay**. Cards ending in `0000` are declined, to show a failed payment.
6. To show the no-show rule, reserve again and press the **Demo tool** button.

**Admin**
1. Add a station, then add charger ports to it.
2. Open **IoT Simulator** and send sensor signals ("Go silent" shows *Unknown*).
3. Resolve chargers in **Out of Service**.
4. Generate a report and export it as PDF or CSV.
5. Suspend a driver (**Accounts and Roles**) and check the **Audit Log**.
6. **Back Up Now**, then **Test Recovery**.

## Use cases

| ID | Use case | Main code |
|----|----------|-----------|
| UC-01 | Log In (2-step for admins) | `auth.py` |
| UC-02 | Manage Driver Profile | `auth.py`, `driver.py` |
| UC-03 | Manage Vehicle Information | `driver.py` |
| UC-04 | Manage Payment Methods | `driver.py` |
| UC-05 | Search Charging Stations | `driver.py`, `models.py` |
| UC-06 | Reserve Charging Slot | `reservations.py`, `models.py` |
| UC-07 | Check Charger Availability | `models.py` |
| UC-08 | Manage Reservation | `reservations.py` |
| UC-09 | Auto-Cancel No-Show Reservation | `scheduler.py`, `models.py` |
| UC-10 | Check In and Start Charging | `reservations.py`, `models.py` |
| UC-11 | Pay for Charging Session | `reservations.py`, `adapters.py` |
| UC-12 | Send Digital Confirmation | `models.py` |
| UC-13 | View Charging History | `driver.py` |
| UC-14 | Manage Charging Stations | `admin.py` |
| UC-15 | Manage Chargers | `admin.py` |
| UC-16 | Validate Input Data | `admin.py` |
| UC-17 | Update Charger Status (simulated IoT) | `admin.py`, `models.py` |
| UC-18 | View Dashboard and Monitoring | `admin.py`, `analytics.py` |
| UC-19 | Generate Reports | `analytics.py` |
| UC-20 | Export Report (PDF / CSV) | `analytics.py` |
| UC-21 | Manage Accounts and Roles | `admin.py`, `models.py` |
| UC-22 | Back Up and Restore Data | `admin.py`, `models.py` |

## Tests

```
python -m unittest -v -b
```

54 automated tests (TC-01 to TC-54) cover the use cases, the Arabic interface and
paying twice at the same moment. Each test uses its own temporary
database, so your data is not changed.

## Project structure

| File | Content |
|------|---------|
| `app.py` | Entry point and application setup |
| `models.py` | Database classes of the class diagram and the business rules |
| `auth.py`, `driver.py`, `reservations.py`, `admin.py` | Flask blueprints (pages) |
| `analytics.py` | Reports, trends, CSV and PDF export |
| `scheduler.py` | Background jobs |
| `adapters.py` | Simulated external services |
| `config.py`, `settings.py` | Fixed business rules, and values the admin can change |
| `seed.py` | Demo data |
| `translations.py`, `arabic.py` | English / Arabic interface, and how money and dates are written |
| `icons.py` | Small SVG icons used in the pages |
| `templates/` | HTML pages (Jinja) |
| `static/style.css`, `static/app.js` | Design (light and dark colours, animations) and small page behaviours |
| `tests/` | Automated tests |

Architecture: layered client-server. Presentation (`templates`), security and routing
(blueprints, `auth.py`), application and domain (`models.py`, `analytics.py`),
background processing (`scheduler.py`), data (SQLite through SQLAlchemy).

## Simulations and limitations

- Payment gateway, maps, e-mail notifications and IoT sensors are simulated.
- The driver "mobile app" is a responsive web interface; there is no native app or REST API.
- Local run uses HTTP, not HTTPS. Use only made-up card numbers.
- Backups are stored locally in `instance/backups` and are not encrypted.
- This is a development server for the course demonstration, not for production.
- The fonts are loaded from Google Fonts; without internet the pages use the system font.
- Exported PDF and CSV reports are in English.
