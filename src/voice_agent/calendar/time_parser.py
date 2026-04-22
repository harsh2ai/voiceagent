"""Two-layer NLP time expression parser.

Layer 1: dateparser handles standard/relative expressions.
Layer 2: Custom handlers for edge cases dateparser cannot resolve alone.
"""

from __future__ import annotations

import calendar
from datetime import datetime, timedelta

import dateparser
import pytz

from voice_agent.config import settings

_PARSE_SETTINGS = {
    "PREFER_DATES_FROM": "future",
    "RETURN_AS_TIMEZONE_AWARE": True,
    "TIMEZONE": settings.user_timezone,
    "DATE_ORDER": "MDY",
    "STRICT_PARSING": False,
}


def parse_expression(expression: str) -> datetime | None:
    """Parse a natural language time expression into a timezone-aware datetime."""
    # Layer 2 intercepts before dateparser for known complex patterns
    result = _custom_handler(expression)
    if result:
        return result
    return dateparser.parse(expression, settings=_PARSE_SETTINGS)


def extract_all_dates(text: str) -> list[tuple[str, datetime]]:
    """Extract all date references from a sentence.

    Example:
        "Meet Tuesday at 2pm or Wednesday before 5pm"
        → [("Tuesday at 2pm", <dt>), ("Wednesday before 5pm", <dt>)]
    """
    found = dateparser.search.search_dates(text, settings=_PARSE_SETTINGS) or []
    return [(phrase, dt) for phrase, dt in found]


def last_weekday_of_month(year: int | None = None, month: int | None = None) -> datetime:
    """Return the last Friday (or nearest weekday) of the given month."""
    tz = pytz.timezone(settings.user_timezone)
    now = datetime.now(tz)
    y = year or now.year
    m = month or now.month
    last_day = calendar.monthrange(y, m)[1]
    d = datetime(y, m, last_day, tzinfo=tz)
    # Walk back to Friday (weekday 4)
    while d.weekday() > 4:
        d -= timedelta(days=1)
    return d


def next_week_excluding(excluded_weekdays: list[int]) -> list[datetime]:
    """Return all weekday datetimes of next week, excluding given weekday indices.

    weekday(): Mon=0 … Sun=6
    """
    tz = pytz.timezone(settings.user_timezone)
    today = datetime.now(tz)
    days_until_monday = (7 - today.weekday()) % 7 or 7
    monday = today + timedelta(days=days_until_monday)
    return [
        monday + timedelta(days=i)
        for i in range(5)  # Mon–Fri
        if (monday + timedelta(days=i)).weekday() not in excluded_weekdays
    ]


def deadline_minus_buffer(deadline_expr: str, buffer_minutes: int) -> datetime | None:
    """Parse a deadline expression and subtract a buffer.

    Example: deadline_minus_buffer("Friday 6pm", 60) → Friday 5pm
    """
    deadline = dateparser.parse(deadline_expr, settings=_PARSE_SETTINGS)
    if not deadline:
        return None
    return deadline - timedelta(minutes=buffer_minutes)


# ------------------------------------------------------------------
# Internal custom handler
# ------------------------------------------------------------------

def _custom_handler(expression: str) -> datetime | None:
    lower = expression.lower()

    if "last weekday of" in lower:
        # "last weekday of this month" / "last weekday of next month"
        tz = pytz.timezone(settings.user_timezone)
        now = datetime.now(tz)
        if "next month" in lower:
            m = now.month % 12 + 1
            y = now.year if now.month < 12 else now.year + 1
        else:
            m, y = now.month, now.year
        return last_weekday_of_month(y, m)

    return None
