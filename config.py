"""Business rules in one place, so they can be changed without touching the logic."""

CURRENCY = "SAR"
SERVICE_CHARGE = 2.00                      # added to every charging session

GRACE_MINUTES = 15                         # D7: check in within 15 minutes or lose the booking
DURATIONS = [15, 30, 45, 60, 90, 120, 180, 240]  # allowed durations (minutes)
MAX_DAYS_AHEAD = 30
PAST_TOLERANCE_MINUTES = 5                 # time the driver may spend on the summary page

# Charging simulation
POWER_KW = {"AC": 11, "DC": 50}
SIM_MINUTES_PER_SECOND = 1                 # 1 real second = 1 minute of charging
START_BATTERY_LEVEL = 0.20                 # the car arrives with 20% battery

# "My impact" on the History page (rough averages, only to give the driver an idea)
KWH_PER_KM = 0.18                          # an electric car uses about 0.18 kWh per km
CO2_SAVED_KG_PER_KM = 0.07                 # petrol car about 0.17 kg CO2 per km, the grid about 0.10
