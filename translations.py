"""English / Arabic interface, and how values (money, dates) are written in the pages.

Every text in the pages is written in English inside _( ), for example {{ _('Search') }}.
When the visitor chooses Arabic, _( ) finds the Arabic text in arabic.py.
The choice is kept in a cookie called "lang".
"""
import re

from flask import has_request_context, request

import config
from arabic import AR, MONTHS, PATTERNS

LANGUAGES = ("en", "ar")


def current_language():
    """The language saved in the visitor's cookie (English by default)."""
    if has_request_context() and request.cookies.get("lang") in LANGUAGES:
        return request.cookies.get("lang")
    return "en"


def translate(text, **values):
    """_( ): return the text in the visitor's language, with the {values} filled in."""
    if not isinstance(text, str):
        return text  # numbers and dates stay as they are
    if current_language() == "ar":
        text = AR.get(text) or translate_pattern(text) or text
    if values:
        text = text.format(**values)
    return text


def translate_pattern(text):
    """Messages with changing parts, such as 'Signal received. Charger 1A2B is now Available.'"""
    for pattern, arabic in PATTERNS:
        match = re.match(pattern, text)
        if match:
            parts = [AR.get(part) or MONTHS.get(part) or part for part in match.groups()]
            return arabic.format(*parts)
    return None


# ---------- How values are written in the pages ----------
def format_date(value, pattern):
    text = value.strftime(pattern)
    if current_language() == "ar":
        for english, arabic in MONTHS.items():
            text = text.replace(english, arabic)
        text = text.replace(",", "،")
    return text


def format_datetime(value):
    return format_date(value, "%d %b %Y, %H:%M")


def format_short(value):
    return format_date(value, "%d %b, %H:%M")


def format_day(value):
    return format_date(value, "%d %b")


def format_month(value):
    return format_date(value, "%b")


def format_time(value):
    return value.strftime("%H:%M")


def format_money(value):
    return f"{value:.2f} {translate(config.CURRENCY)}"


def format_energy(value):
    return f"{value:.2f} kWh"


def format_duration(value):
    return translate("{n} min", n=int(value.total_seconds() // 60))


def format_clock(seconds):
    """Seconds as a countdown clock: 1:05:09 or 05:09."""
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"
