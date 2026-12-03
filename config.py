"""Business rules in one place, so they can be changed without touching the logic."""
from decimal import Decimal

CURRENCY = "SAR"
SERVICE_CHARGE = Decimal("2.00")           # added to every charging session

GRACE_MINUTES = 15                         # D7: check in within 15 minutes or lose the booking
DURATIONS = [15, 30, 45, 60, 90, 120, 180, 240]  # allowed durations (minutes)
MAX_DAYS_AHEAD = 30
PAST_TOLERANCE_MINUTES = 5                 # time the driver may spend on the summary page

# Charging simulation
POWER_KW = {"AC": 11, "DC": 50}
SIM_MINUTES_PER_SECOND = 1                 # 1 real second = 1 minute of charging
START_BATTERY_LEVEL = Decimal("0.20")      # the car arrives with 20% battery
