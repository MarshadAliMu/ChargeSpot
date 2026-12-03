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

## Progress

- [x] Stage 1: database, log in, access control, layout
- [ ] Stage 2: driver side
- [ ] Stage 3: admin side
- [ ] Stage 4: tests and documentation
