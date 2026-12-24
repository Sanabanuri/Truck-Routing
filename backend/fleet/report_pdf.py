"""The trip report as a PDF: the period's summary and its trips, for a manager or an insurer to file.

Built with ReportLab's core fonts, which cover Latin script only: characters
outside it (Urdu or Arabic names) show as "?". The CSV export keeps every character.
"""

from __future__ import annotations

from datetime import date, datetime
from io import BytesIO
from zoneinfo import ZoneInfo

from django.db.models import QuerySet
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from orgs.models import Organization

from .models import Trip
from .reports import LEVELS, _route

MAX_ROWS = 500  # a PDF is read, not processed: the CSV carries the rest
INK = colors.HexColor("#1d1d1f")
MUTED = colors.HexColor("#6e6e73")
LINE = colors.HexColor("#d2d2d7")
BAND = colors.HexColor("#f5f5f7")
LEVEL_COLORS = ["#4f9a6c", "#d9a92b", "#dc7428", "#c2382c", "#5b1a3a"]

BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=8.5, leading=11, textColor=INK)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=7.5, leading=9.5, textColor=MUTED)
TITLE = ParagraphStyle("title", parent=BODY, fontName="Helvetica-Bold", fontSize=18, leading=22)
H2 = ParagraphStyle("h2", parent=BODY, fontName="Helvetica-Bold", fontSize=10.5, leading=14, spaceBefore=6)
FIGURE = ParagraphStyle("figure", parent=BODY, fontName="Helvetica-Bold", fontSize=15, leading=18)
RIGHT = ParagraphStyle("right", parent=BODY, alignment=TA_RIGHT)


def _text(value) -> str:
    """Safe for a Paragraph: escaped markup, Latin-1 only (the core fonts' range)."""
    text = "" if value is None else str(value)
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return text.encode("latin-1", "replace").decode("latin-1")


def _p(value, style=BODY) -> Paragraph:
    return Paragraph(_text(value), style)


def _km(value: float) -> str:
    return f"{value:,.0f} km"


def _stat(figure: str, label: str) -> list:
    return [Paragraph(_text(figure), FIGURE), _p(label, SMALL)]


def render(org: Organization, trips: QuerySet[Trip], summary: dict, tz: ZoneInfo, start: date, end: date) -> bytes:
    buf = BytesIO()
    generated = datetime.now(tz)
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=f"Trip report {start} to {end}",
        author="Lanecast",
        subject=_text(org.name),
    )

    def footer(canvas, doc_) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(14 * mm, 8 * mm, _text(f"{org.name} · Lanecast trip report · {start} to {end}"))
        canvas.drawString(
            14 * mm, 4.5 * mm, "Advisory only: risk levels come from weather forecasts, which can be wrong."
        )
        canvas.drawRightString(landscape(A4)[0] - 14 * mm, 8 * mm, f"Page {doc_.page}")
        canvas.restoreState()

    by_status, by_max = summary["by_status"], summary["by_max_level"]
    story: list = [
        _p("Trip report", TITLE),
        _p(
            f"{org.name} · {start:%d %b %Y} to {end:%d %b %Y} · times in {tz} · made {generated:%d %b %Y %H:%M}",
            SMALL,
        ),
        Spacer(0, 6 * mm),
    ]

    stats = Table(
        [
            [
                _stat(str(summary["trips"]), "trips departing in the period"),
                _stat(str(by_status.get("completed", 0)), "completed"),
                _stat(_km(summary["distance_km"]), "planned distance (not cancelled)"),
                _stat(_km(summary["risky_km"]), "of it at High risk or worse"),
                _stat(str(summary["approvals"]["rejected"]), "trips not approved by safety"),
            ]
        ],
        colWidths="*",
    )
    stats.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.6, LINE),
                ("LINEBEFORE", (1, 0), (-1, -1), 0.6, LINE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story += [stats, Spacer(0, 5 * mm), _p("Highest risk on the planned route", H2)]

    keys = ("low", "moderate", "high", "severe", "no_travel")
    levels = Table(
        [[_p(name, SMALL) for name in (*LEVELS, "Not checked")], [_p(by_max[k]) for k in (*keys, "unchecked")]],
        colWidths="*",
    )
    levels.setStyle(
        TableStyle(
            [("LINEBELOW", (0, 0), (-1, 0), 0.6, LINE), ("LEFTPADDING", (0, 0), (-1, -1), 0)]
            + [("LINEABOVE", (i, 0), (i, 0), 2.5, colors.HexColor(c)) for i, c in enumerate(LEVEL_COLORS)]
        )
    )
    story += [levels, Spacer(0, 5 * mm)]

    rows = list(trips.select_related("vehicle", "driver").order_by("departure")[: MAX_ROWS + 1])
    shown = rows[:MAX_ROWS]
    story.append(_p(f"Trips ({len(shown)}{' shown' if len(rows) > MAX_ROWS else ''})", H2))
    header = ["Departure", "Reference", "From", "To", "Vehicle", "Driver", "Status", "Distance", "Highest risk"]
    data = [[_p(h, SMALL) for h in header]]
    style = [
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ]
    for i, t in enumerate(shown, start=1):
        route = _route(t)
        level = route.get("max_level")
        data.append(
            [
                _p(t.departure.astimezone(tz).strftime("%d %b %H:%M")),
                _p(t.reference),
                _p(t.origin_label),
                _p(t.destination_label),
                _p(t.vehicle.registration),
                _p(t.driver.name if t.driver else ""),
                _p(t.get_status_display()),
                _p(_km(route["distance_km"]) if route.get("distance_km") else "", RIGHT),
                _p(LEVELS[level] if level is not None else "Not checked"),
            ]
        )
        if i % 2 == 0:
            style.append(("BACKGROUND", (0, i), (-1, i), BAND))
        if level is not None and level >= 2:
            style.append(("TEXTCOLOR", (8, i), (8, i), colors.HexColor(LEVEL_COLORS[level])))
    widths = [x * mm for x in (24, 24, 46, 46, 26, 32, 22, 22, 24)]
    table = Table(data, colWidths=widths, repeatRows=1)
    table.setStyle(TableStyle(style))
    story.append(table)
    if len(rows) > MAX_ROWS:
        story += [Spacer(0, 3 * mm), _p(f"The first {MAX_ROWS} trips are shown. The CSV export has them all.", SMALL)]
    if not shown:
        story.append(_p("No trips departed in this period.", SMALL))

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
