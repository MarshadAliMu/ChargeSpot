"""Values the admin can change from the dashboard (saved in instance/settings.json)."""
import json
import os

from flask import current_app

DEFAULTS = {
    "sensor_timeout_minutes": 1440,  # A4: no signal for this long -> Unknown
    "refresh_seconds": 15,           # A5: dashboard auto refresh
    "usage_min_percent": 2.0,        # A6: highlight under-used chargers
    "usage_max_percent": 2.7,        # A6: highlight over-used chargers (fits the demo data)
}


def _path():
    return (current_app.config.get("SETTINGS_FILE")
            or os.path.join(current_app.instance_path, "settings.json"))


def load():
    try:
        with open(_path()) as file:
            return {**DEFAULTS, **json.load(file)}
    except (OSError, ValueError):
        return dict(DEFAULTS)


def save(**values):
    data = {**load(), **values}
    with open(_path(), "w") as file:
        json.dump(data, file)
