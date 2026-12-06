"""Reporting and Analytics Service: usage, revenue, utilization, trends and export."""
import csv
import io
from datetime import datetime, time, timedelta

import config
from models import (Charger, ChargingSession, ChargingStation, PaymentStatus, ReportType,
                    Reservation, ReservationStatus, SessionStatus)


# ---------- Basic figures ----------
def day_range(start, end):
    """Turn two dates (both included) into two datetimes: first moment and end moment."""
    first = datetime.combine(start, time.min)
    last = datetime.combine(end + timedelta(days=1), time.min)
    return first, last


def completed_sessions(start, end):
    first, last = day_range(start, end)
    return ChargingSession.query.filter(ChargingSession.status == SessionStatus.COMPLETED,
                                        ChargingSession.endTime >= first,
                                        ChargingSession.endTime < last).all()


def charging_minutes(session):
    """Simulated charging time = energy / charger power."""
    power = config.POWER_KW[session.reservation.charger.powerType.value]
    return session.energyDeliveredKWh / power * 60


def paid(session):
    return session.payment is not None and session.payment.status == PaymentStatus.PAID


def total_revenue(sessions):
    total = 0
    for session in sessions:
        if paid(session):
            total += session.payment.totalAmount
    return total


def charger_stats(start, end):
    """One row (a dictionary) of figures for every charger in the period."""
    first, last = day_range(start, end)
    period_minutes = (last - first).total_seconds() / 60

    # 1. An empty row for each charger
    rows = {}
    for charger in Charger.query.all():
        rows[charger.chargerId] = {"charger": charger, "sessions": 0, "energy": 0,
                                   "minutes": 0, "booked": 0, "base": 0, "service": 0,
                                   "revenue": 0}

    # 2. Add the completed sessions and their payments
    for session in completed_sessions(start, end):
        row = rows[session.reservation.chargerId]
        row["sessions"] += 1
        row["energy"] += session.energyDeliveredKWh
        row["minutes"] += charging_minutes(session)
        if paid(session):
            row["base"] += session.payment.baseAmount
            row["service"] += session.payment.serviceCharge
            row["revenue"] += session.payment.totalAmount

    # 3. Add the booked time of the reservations that were used
    used = Reservation.query.filter(
        Reservation.status.in_([ReservationStatus.CHECKED_IN, ReservationStatus.COMPLETED]),
        Reservation.startTime >= first, Reservation.startTime < last)
    for reservation in used:
        minutes = reservation.estimatedDuration.total_seconds() / 60
        rows[reservation.chargerId]["booked"] += minutes

    # 4. Calculate the percentages
    for row in rows.values():
        row["utilization"] = min(100, row["minutes"] / period_minutes * 100)
        row["occupancy"] = min(100, row["booked"] / period_minutes * 100)
        row["average"] = row["minutes"] / row["sessions"] if row["sessions"] else 0
    return sorted(rows.values(), key=sort_key)


def sort_key(row):
    return row["charger"].station.name, row["charger"].chargerId


def station_stats(rows):
    """Add the charger rows of each station together (usage is averaged per charger)."""
    result = []
    for station in ChargingStation.query.order_by(ChargingStation.name):
        own = [row for row in rows if row["charger"].stationId == station.stationId]
        if not own:
            continue
        item = {"station": station, "chargers": len(own)}
        for key in ("sessions", "energy", "base", "service", "revenue"):
            item[key] = sum(row[key] for row in own)
        for key in ("utilization", "occupancy"):
            item[key] = sum(row[key] for row in own) / len(own)
        result.append(item)
    return result


def label(charger):
    return f"{charger.shortId} {charger.connectorType.label} {charger.powerType.label}"


# ---------- The three reports (UC-19) ----------
# Each function returns: column names, table rows, rows to highlight, a note
def usage_report(rows):
    headers = ["Station", "Charger", "Total sessions", "Energy (kWh)",
               "Average duration (min)"]
    table = []
    for row in rows:
        table.append([row["charger"].station.name, label(row["charger"]), row["sessions"],
                      f"{row['energy']:.2f}", f"{row['average']:.0f}"])
    sessions = sum(row["sessions"] for row in rows)
    energy = sum(row["energy"] for row in rows)
    note = f"Total: {sessions} sessions, {energy:.2f} kWh"
    return headers, table, [], note


def revenue_report(rows, order):
    headers = ["Station", "Sessions", f"Base fee ({config.CURRENCY})",
               f"Service charge ({config.CURRENCY})", f"Revenue ({config.CURRENCY})"]
    stations = station_stats(rows)

    def by_revenue(item):
        return item["revenue"]

    stations.sort(key=by_revenue, reverse=(order != "asc"))
    table = []
    for item in stations:
        table.append([item["station"].name, item["sessions"], f"{item['base']:.2f}",
                      f"{item['service']:.2f}", f"{item['revenue']:.2f}"])
    total = sum(item["revenue"] for item in stations)
    note = f"Total revenue: {total:.2f} {config.CURRENCY}"
    return headers, table, [], note


def analysis_report(rows, connector):
    """A11: compare utilization with revenue, and mark chargers that need review."""
    if connector:
        rows = [row for row in rows if row["charger"].connectorType == connector]
    count = len(rows) or 1  # avoid dividing by zero
    average_use = sum(row["utilization"] for row in rows) / count
    average_revenue = sum(row["revenue"] for row in rows) / count

    headers = ["Station", "Charger", "Utilization (%)",
               f"Revenue ({config.CURRENCY})", "Review"]
    table, highlight = [], []
    for index, row in enumerate(rows):
        review = row["utilization"] > average_use and row["revenue"] < average_revenue
        if review:
            highlight.append(index)
        table.append([row["charger"].station.name, label(row["charger"]),
                      f"{row['utilization']:.1f}", f"{row['revenue']:.2f}",
                      "Needs review" if review else ""])
    note = ("Needs review = utilization above average but revenue below average "
            f"({average_use:.1f}%, {average_revenue:.2f} {config.CURRENCY}).")
    return headers, table, highlight, note


def build_report(report, connector=None, order="desc"):
    rows = charger_stats(report.periodStart, report.periodEnd)
    if report.type == ReportType.USAGE:
        headers, table, highlight, note = usage_report(rows)
    elif report.type == ReportType.REVENUE:
        headers, table, highlight, note = revenue_report(rows, order)
    else:
        headers, table, highlight, note = analysis_report(rows, connector)
    return {"title": f"{report.type.label} report: {report.periodStart} to {report.periodEnd}",
            "headers": headers, "rows": table, "highlight": highlight, "note": note,
            "empty": len(completed_sessions(report.periodStart, report.periodEnd)) == 0}


# ---------- Reservation trends (A7) ----------
TREND_SERIES = [  # (key, name, statuses)
    ("kept", "Not canceled", (ReservationStatus.CONFIRMED, ReservationStatus.CHECKED_IN,
                              ReservationStatus.COMPLETED)),
    ("driver", "Canceled by driver", (ReservationStatus.CANCELED_BY_DRIVER,)),
    ("noshow", "No-show", (ReservationStatus.CANCELED_NO_SHOW,)),
    ("admin", "Admin override", (ReservationStatus.CANCELED_BY_ADMIN,)),
]


def trends(days):
    """Number of reservations per day (by start date), split by outcome."""
    today = datetime.now().date()

    # 1. One entry per day with all counters at zero
    per_day = {}
    for days_ago in range(days - 1, -1, -1):
        day = today - timedelta(days=days_ago)
        per_day[day] = {"date": day, "kept": 0, "driver": 0, "noshow": 0, "admin": 0}

    # 2. Count every reservation in its day and group
    for reservation in Reservation.query.all():
        day = reservation.startTime.date()
        if day not in per_day:
            continue
        for key, _, statuses in TREND_SERIES:
            if reservation.status in statuses:
                per_day[day][key] += 1
    return list(per_day.values())


def trend_table(data):
    """The trend numbers as a table: column names and rows."""
    headers = ["Date"] + [name for _, name, _ in TREND_SERIES]
    rows = []
    for day in data:
        rows.append([day["date"]] + [day[key] for key, _, _ in TREND_SERIES])
    return headers, rows


# ---------- Busy hours (heatmap on the trends page) ----------
WEEK = [(6, "Sunday"), (0, "Monday"), (1, "Tuesday"), (2, "Wednesday"), (3, "Thursday"),
        (4, "Friday"), (5, "Saturday")]  # (Python weekday number, name); the week starts on Sunday


def busy_hours(days):
    """How many reservations start in each hour of each weekday: grid[weekday][hour]."""
    since = datetime.now() - timedelta(days=days)
    grid = [[0] * 24 for _ in range(7)]
    for reservation in Reservation.query.filter(Reservation.startTime >= since):
        grid[reservation.startTime.weekday()][reservation.startTime.hour] += 1
    return grid


# ---------- Best time to charge (booking page) ----------
def quiet_times(charger, day, minutes, vehicle, exclude=None):
    """Up to 3 free start times on that day, at the hours this station is usually least busy.

    "Usually" = reservations that started on the same weekday in the last 8 weeks.
    """
    since = datetime.now() - timedelta(weeks=8)
    busy = [0] * 24
    nearby = Reservation.query.join(Charger).filter(Charger.stationId == charger.stationId,
                                                    Reservation.startTime >= since)
    for reservation in nearby:
        if reservation.startTime.weekday() == day.weekday():
            busy[reservation.startTime.hour] += 1

    choices = []
    duration = timedelta(minutes=minutes)
    for hour in range(6, 24):  # from 6 in the morning to midnight
        start = datetime.combine(day, time(hour))
        if start <= datetime.now():
            continue
        if charger.unavailableReason(start, start + duration, vehicle, exclude) is None:
            choices.append((busy[hour], hour, start))
    choices.sort()                                  # least busy first, then the earliest
    best = sorted(choices[:3], key=lambda item: item[1])  # show them in time order
    return [{"start": start, "busy": count} for count, hour, start in best]


# ---------- Driver statistics (history page) ----------
def driver_impact(sessions):
    """Totals of one driver's finished sessions, and the energy of the last 6 months."""
    energy = sum(session.energyDeliveredKWh for session in sessions)
    spent = sum(session.payment.totalAmount for session in sessions if paid(session))
    km = energy / config.KWH_PER_KM

    # The station the driver used most
    names = [session.reservation.charger.station.name for session in sessions]
    favourite = max(set(names), key=names.count) if names else None

    # Energy per month, oldest month first
    months = []
    year, month = datetime.now().year, datetime.now().month
    for _ in range(6):
        months.insert(0, {"date": datetime(year, month, 1), "energy": 0})
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    for session in sessions:
        for item in months:
            if (session.checkInTime.year, session.checkInTime.month) == (
                    item["date"].year, item["date"].month):
                item["energy"] += session.energyDeliveredKWh
    top = max(item["energy"] for item in months) or 1

    return {"count": len(sessions), "energy": energy, "spent": spent, "km": km,
            "co2": km * config.CO2_SAVED_KG_PER_KM, "favourite": favourite,
            "months": months, "top": top}


# ---------- Export (UC-20) ----------
def safe_cell(value):
    """Stop spreadsheet programs from running a text cell as a formula."""
    text = str(value)
    if text.startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def to_csv(headers, rows):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(headers)
    for row in rows:
        writer.writerow([safe_cell(value) for value in row])
    return output.getvalue().encode("utf-8-sig")  # this encoding helps Excel read the file


def text_lines(table):
    """The report as lines of text with aligned columns."""
    all_rows = [table["headers"]] + table["rows"]
    widths = []
    for column in range(len(table["headers"])):
        widths.append(max(len(str(row[column])) for row in all_rows))
    lines = []
    for row in all_rows:
        cells = [str(value).ljust(width) for value, width in zip(row, widths)]
        lines.append("  ".join(cells))
    return lines


def pdf_text(value):
    """Escape the characters that have a special meaning inside a PDF."""
    value = value.encode("latin-1", "replace").decode("latin-1")
    return value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def to_pdf(table):
    """A small PDF writer (landscape A4), so no extra library is needed.

    A PDF file is a list of numbered objects, followed by an index (xref) that says
    where each object starts.
    """
    lines = text_lines(table)
    header = [lines[0], "-" * len(lines[0])]
    if table["empty"]:
        body = ["Zero activity: no sessions were completed in this period."]
    else:
        body = lines[1:] + ["", table["note"]]
    font_size = min(9.0, 780 / (0.6 * max(len(line) for line in header + body)))
    pages = [body[i:i + 40] for i in range(0, len(body), 40)]  # 40 rows per page

    # Object 1 = document, 2 = list of pages, 3 = font, then 2 objects for each page
    objects = {1: "<< /Type /Catalog /Pages 2 0 R >>",
               3: "<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>"}
    page_references = []
    for number, page in enumerate(pages):
        page_id, content_id = 4 + number * 2, 5 + number * 2
        page_references.append(f"{page_id} 0 R")

        # Drawing commands: title in size 14, then one text line after another
        title = pdf_text("ChargeSpot - " + table["title"])
        content = f"BT /F1 14 Tf 30 555 Td ({title}) Tj "
        content += f"/F1 {font_size:.2f} Tf 0 -30 Td 12 TL "
        for line in header + page:
            content += f"({pdf_text(line)}) Tj T* "
        content += "ET"

        objects[page_id] = ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 842 595] "
                            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>")
        objects[content_id] = f"<< /Length {len(content)} >>\nstream\n{content}\nendstream"
    objects[2] = f"<< /Type /Pages /Kids [{' '.join(page_references)}] /Count {len(pages)} >>"

    # Join everything and remember where each object starts
    pdf = b"%PDF-1.4\n"
    offsets = []
    for number in sorted(objects):
        offsets.append(len(pdf))
        pdf += f"{number} 0 obj\n{objects[number]}\nendobj\n".encode("latin-1")
    xref_start = len(pdf)
    pdf += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        pdf += f"{offset:010d} 00000 n \n".encode()
    pdf += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_start}\n%%EOF").encode()
    return pdf
