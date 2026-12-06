# ChargeSpot

Electric Vehicle Charging Station Management System.
Course project: CS 1350 Software Engineering 1, Imam Mohammad Ibn Saud Islamic University.

**Team:** Sultan Mohammed Aljallal (Team Leader), Marshad Ali Musallam,
Abdullah Abdulrahman Bintalb, Faisal Abdulaziz Alhassoun.

Drivers search for stations, reserve a charger, check in, charge and pay (mobile-friendly
pages). System admins manage stations, chargers, accounts, reports and backups (web dashboard).

The interface is available in **English and Arabic** (right-to-left), with a **light and dark
mode** and **reading options** (bigger text, high contrast). Use the buttons at the top of
every page; the choices are remembered.

## Extra features

| Feature | What it does | Builds on |
|---------|--------------|-----------|
| Report a broken charger | A driver reports a problem on the station page; it appears in the admin's **Out of Service** page | UC-17 |
| Stations map | Real map (OpenStreetMap) with green / red pins and **Use my real location** (phone GPS) | UC-05 |
| QR check-in | The admin prints a QR code for each charger; the driver scans it to open the reservation and start charging | UC-10, UC-15 |
| My impact | The History page shows energy charged, money paid, driving range added and CO2 avoided | UC-13 |
| Busy hours | A heatmap of reservations by weekday and hour on the trends page | UC-18 |
| Install as an app | The site can be installed on a phone or computer (PWA) and shows an offline page without internet | All |
| Best times to charge | The booking page suggests free hours when the station is usually least busy (last 8 weeks) | UC-06, UC-07 |
| Charge calculator | The driver moves "battery now" and "charge up to"; the page shows the energy, time and cost, and picks the booking duration | UC-06 |
| Phone reminders | Notifications 15 minutes before a reservation, when check-in opens, 5 minutes before it closes, and when charging ends | UC-08, UC-12 |
| Live screen | A full-screen admin view of every charger (for a big screen or projector) that updates every 5 seconds | UC-18 |
| Reading options | Bigger text and high contrast, on every page | All |

These features use the existing classes of the class diagram; no table was added.

## How to run

You need Python 3.10 or newer (developed and tested with Python 3.15 on Windows).
Open a terminal **in this folder** and run:

```
pip install -r requirements.txt
python app.py
```

Then open http://127.0.0.1:5000. Press `Ctrl+C` to stop.

If `pip` is not recognized, use `python -m pip install -r requirements.txt`.

### Open it from a phone (optional)

The phone and the computer must be on the same (home) Wi-Fi. In PowerShell:

```
$env:HOST = "0.0.0.0"
python app.py
```

Run `ipconfig`, find the computer's **IPv4 Address** (for example 192.168.1.20) and open
`http://192.168.1.20:5000` on the phone. If Windows asks, allow Python on **private networks**
only. Over this address the phone cannot install the app or share its real location
(browsers allow that only on localhost or HTTPS); everything else works, including QR codes
printed from a page opened with the same address.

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
7. **Stations**: the map, and the location button next to "My location" (real GPS).
8. On a station page, open **Report a problem with this charger** and send a report.
9. Log in as the history driver and open **History** to see **My impact**.
10. On the booking page: the **Best times to charge** buttons, and the **Charge calculator**
    (move the two sliders, then press **Use … min**).
11. On a reservation page press **Turn on reminders** and allow notifications (Chrome or Edge,
    on localhost or HTTPS). Reserve a time 10 minutes from now to get the first reminder.

**Admin**
1. Add a station, then add charger ports to it.
2. Open **IoT Simulator** and send sensor signals ("Go silent" shows *Unknown*).
3. Resolve chargers in **Out of Service** (driver reports appear in "Open issues").
4. Generate a report and export it as PDF or CSV.
5. Suspend a driver (**Accounts and Roles**) and check the **Audit Log**.
6. **Back Up Now**, then **Test Recovery**.
7. **Reservation Trends**: the **Busy hours** heatmap.
8. Open a station and press **QR codes**. Scanning a code (or clicking its link as a driver)
   opens the driver's reservation for that charger.
9. **Dashboard** → **Live screen**, then **Full screen**. Charge as a driver in another browser
   and watch the charger change.

**Install as an app:** in Chrome or Edge on http://127.0.0.1:5000, press **Install app** at the
top of the page (or the install icon in the address bar).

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

65 automated tests (TC-01 to TC-65) cover the use cases, the Arabic interface, paying twice
at the same moment and the extra features. Each test uses its own temporary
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
| `static/manifest.json`, `static/sw.js`, `static/icon-*.png` | Installing the site as an app |
| `tests/` | Automated tests (`test_extras.py`: the extra features) |

Architecture: layered client-server. Presentation (`templates`), security and routing
(blueprints, `auth.py`), application and domain (`models.py`, `analytics.py`),
background processing (`scheduler.py`), data (SQLite through SQLAlchemy).

## Simulations and limitations

- Payment gateway, e-mail notifications and IoT sensors are simulated. Distances use the
  selected place or the phone's real location.
- The map (Leaflet, OpenStreetMap) and the QR codes (qrcode-generator) are loaded from the
  internet; without internet the pages show a message and everything else still works.
- The driver "mobile app" is a responsive web interface that can be installed (PWA);
  there is no native app or REST API.
- Phone reminders are shown while ChargeSpot is open (in a tab or as the installed app);
  there is no push server, so a closed browser gets no reminder.
- Local run uses HTTP, not HTTPS. Use only made-up card numbers.
- Backups are stored locally in `instance/backups` and are not encrypted.
- This is a development server for the course demonstration, not for production.
- The fonts are loaded from Google Fonts; without internet the pages use the system font.
- Exported PDF and CSV reports are in English.
