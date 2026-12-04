"""Reporting and Analytics Service: usage, revenue, utilization, trends and export."""
import csv
import io
from collections import Counter
from datetime import datetime, time, timedelta
from decimal import Decimal

import config
from models import (Charger, ChargingSession, ChargingStation, PaymentStatus, ReportType,
                    Reservation, ReservationStatus, SessionStatus)


def day_range(start, end):
    """Turn two dates (both included) into datetimes [from, to)."""
    return datetime.combine(start, time.min), datetime.combine(end + timedelta(days=1), time.min)


def completed_sessions(start, end):
    first, last = day_range(start, end)
    return ChargingSession.query.filter(ChargingSession.status == SessionStatus.COMPLETED,
                                        ChargingSession.endTime >= first,
                                        ChargingSession.endTime < last).all()


def charging_minutes(session):
    """Simulated charging time = energy / charger power."""
    power = config.POWER_KW[session.reservation.charger.powerType.value]
    return float(session.energyDeliveredKWh) / power * 60


def paid(session):
    return session.payment is not None and session.payment.status == PaymentStatus.PAID


def charger_stats(start, end):
    """One row of figures for every charger in the period."""
    first, last = day_range(start, end)
    period_minutes = (last - first).total_seconds() / 60
    rows = {c.chargerId: {"charger": c, "sessions": 0, "energy": Decimal(0), "minutes": 0.0,
                          "booked": 0.0, "base": Decimal(0), "service": Decimal(0),
                          "revenue": Decimal(0)}
            for c in Charger.query.all()}
    for session in completed_sessions(start, end):
        row = rows[session.reservation.chargerId]
        row["sessions"] += 1
        row["energy"] += session.energyDeliveredKWh
        row["minutes"] += charging_minutes(session)
        if paid(session):
            row["base"] += session.payment.baseAmount
            row["service"] += session.payment.serviceCharge
            row["revenue"] += session.payment.totalAmount
    used = Reservation.query.filter(
        Reservation.status.in_([ReservationStatus.CHECKED_IN, ReservationStatus.COMPLETED]),
        Reservation.startTime >= first, Reservation.startTime < last)
    for reservation in used:
        rows[reservation.chargerId]["booked"] += reservation.estimatedDuration.total_seconds() / 60
    for row in rows.values():
        row["utilization"] = min(100.0, row["minutes"] / period_minutes * 100)
        row["occupancy"] = min(100.0, row["booked"] / period_minutes * 100)
        row["average"] = row["minutes"] / row["sessions"] if row["sessions"] else 0
    return sorted(rows.values(),
                  key=lambda r: (r["charger"].station.name, r["charger"].chargerId))


def station_stats(rows):
    """Add the charger rows of each station together (usage is averaged per charger)."""
    result = []
    for station in ChargingStation.query.order_by(ChargingStation.name):
        own = [r for r in rows if r["charger"].stationId == station.stationId]
        if own:
            item = {key: sum(r[key] for r in own)
                    for key in ("sessions", "energy", "base", "service", "revenue")}
            item.update(station=station, chargers=len(own),
                        utilization=sum(r["utilization"] for r in own) / len(own),
                        occupancy=sum(r["occupancy"] for r in own) / len(own))
            result.append(item)
    return result


def label(charger):
    return f"{charger.shortId} {charger.connectorType.label} {charger.powerType.label}"


def build_report(report, connector=None, order="desc"):
    rows = charger_stats(report.periodStart, report.periodEnd)
    highlight, note = set(), ""
    if report.type == ReportType.USAGE:
        headers = ["Station", "Charger", "Total sessions", "Energy (kWh)",
                   "Average duration (min)"]
        table = [[r["charger"].station.name, label(r["charger"]), r["sessions"],
                  f"{r['energy']:.2f}", f"{r['average']:.0f}"] for r in rows]
        note = (f"Total: {sum(r['sessions'] for r in rows)} sessions, "
                f"{sum((r['energy'] for r in rows), Decimal(0)):.2f} kWh")
    elif report.type == ReportType.REVENUE:
        stations = sorted(station_stats(rows), key=lambda s: s["revenue"],
                          reverse=order != "asc")
        headers = ["Station", "Sessions", f"Base fee ({config.CURRENCY})",
                   f"Service charge ({config.CURRENCY})", f"Revenue ({config.CURRENCY})"]
        table = [[s["station"].name, s["sessions"], f"{s['base']:.2f}", f"{s['service']:.2f}",
                  f"{s['revenue']:.2f}"] for s in stations]
        note = (f"Total revenue: {sum((s['revenue'] for s in stations), Decimal(0)):.2f} "
                f"{config.CURRENCY}")
    else:
        if connector:
            rows = [r for r in rows if r["charger"].connectorType == connector]
        count = len(rows) or 1
        average_use = sum(r["utilization"] for r in rows) / count
        average_revenue = sum((r["revenue"] for r in rows), Decimal(0)) / count
        headers = ["Station", "Charger", "Utilization (%)",
                   f"Revenue ({config.CURRENCY})", "Review"]
        table = []
        for index, r in enumerate(rows):
            review = r["utilization"] > average_use and r["revenue"] < average_revenue
            if review:
                highlight.add(index)
            table.append([r["charger"].station.name, label(r["charger"]),
                          f"{r['utilization']:.1f}", f"{r['revenue']:.2f}",
                          "Needs review" if review else ""])
        note = ("Needs review = utilization above average but revenue below average "
                f"({average_use:.1f}%, {average_revenue:.2f} {config.CURRENCY}).")
    return {"title": f"{report.type.label} report: {report.periodStart} to {report.periodEnd}",
            "headers": headers, "rows": table, "highlight": highlight, "note": note,
            "empty": not completed_sessions(report.periodStart, report.periodEnd)}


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
    dates = [today - timedelta(days=i) for i in range(days - 1, -1, -1)]
    first, last = day_range(dates[0], today)
    counts = Counter((r.startTime.date(), r.status) for r in Reservation.query.filter(
        Reservation.startTime >= first, Reservation.startTime < last))
    return [{"date": d, **{key: sum(counts[d, s] for s in statuses)
                           for key, _, statuses in TREND_SERIES}} for d in dates]


# ---------- Export (UC-20) ----------
def safe_cell(value):
    """Stop spreadsheet programs from running a text cell as a formula."""
    text = str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@")) else text


def to_csv(headers, rows):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(headers)
    writer.writerows([safe_cell(v) for v in row] for row in rows)
    return output.getvalue().encode("utf-8-sig")  # the BOM helps Excel read UTF-8


def to_pdf(table):
    """A small PDF writer (landscape A4, fixed-width font), so no extra library is needed."""
    cells = [table["headers"]] + [[str(v) for v in row] for row in table["rows"]]
    widths = [max(len(str(row[i])) for row in cells) for i in range(len(table["headers"]))]
    lines = ["  ".join(str(v).ljust(w) for v, w in zip(row, widths)) for row in cells]
    lines.insert(1, "-" * len(lines[0]))
    body = lines[2:] or ["No data."]
    if table["empty"]:
        body = ["Zero activity: no sessions were completed in this period."]
    else:
        body += ["", table["note"]]
    size = min(9.0, 780 / (0.6 * max(map(len, lines + body))))
    pages = [body[i:i + 40] for i in range(0, len(body), 40)]

    def text(value):
        value = value.encode("latin-1", "replace").decode("latin-1")
        return value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    objects = {1: "<< /Type /Catalog /Pages 2 0 R >>",
               3: "<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>"}
    kids = []
    for number, page in enumerate(pages):
        page_id, content_id = 4 + number * 2, 5 + number * 2
        kids.append(f"{page_id} 0 R")
        content = (f"BT /F1 14 Tf 30 555 Td (ChargeSpot - {text(table['title'])}) Tj "
                   f"/F1 {size:.2f} Tf 0 -30 Td 12 TL "
                   + " ".join(f"({text(line)}) Tj T*" for line in lines[:2] + page) + " ET")
        objects[page_id] = ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 842 595] "
                            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>")
        objects[content_id] = f"<< /Length {len(content)} >>\nstream\n{content}\nendstream"
    objects[2] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"

    pdf, offsets = bytearray(b"%PDF-1.4\n"), []
    for number in sorted(objects):
        offsets.append(len(pdf))
        pdf += f"{number} 0 obj\n{objects[number]}\nendobj\n".encode("latin-1")
    start = len(pdf)
    pdf += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    pdf += "".join(f"{offset:010d} 00000 n \n" for offset in offsets).encode()
    pdf += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{start}\n%%EOF").encode()
    return bytes(pdf)
