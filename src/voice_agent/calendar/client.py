"""Low-level Google Calendar API operations. Called by CalendarAgent."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytz
from googleapiclient.discovery import Resource

from voice_agent.config import settings


def _tz() -> pytz.BaseTzInfo:
    return pytz.timezone(settings.user_timezone)


def _day_bounds(date_str: str, tz: pytz.BaseTzInfo) -> tuple[str, str]:
    """Return RFC3339 start/end of a calendar day."""
    d = datetime.strptime(date_str, "%Y-%m-%d")
    start = tz.localize(d.replace(hour=0, minute=0, second=0))
    end = tz.localize(d.replace(hour=23, minute=59, second=59))
    return start.isoformat(), end.isoformat()


def get_available_slots(
    service: Resource,
    date: str,
    duration_minutes: int,
    timezone: str | None = None,
    time_range_start: str = "09:00",
    time_range_end: str = "18:00",
    attendee_emails: list[str] | None = None,
) -> list[dict]:
    """Return free time slots on `date` that fit `duration_minutes`.

    Uses the freebusy API across all attendee calendars.
    Returns [] when no slots are available (triggers conflict resolution).
    """
    tz = pytz.timezone(timezone or settings.user_timezone)
    d = datetime.strptime(date, "%Y-%m-%d")

    range_start_h, range_start_m = map(int, time_range_start.split(":"))
    range_end_h, range_end_m = map(int, time_range_end.split(":"))

    window_start = tz.localize(d.replace(hour=range_start_h, minute=range_start_m, second=0))
    window_end = tz.localize(d.replace(hour=range_end_h, minute=range_end_m, second=0))

    calendars = [{"id": "primary"}]
    if attendee_emails:
        calendars += [{"id": email} for email in attendee_emails]

    body = {
        "timeMin": window_start.isoformat(),
        "timeMax": window_end.isoformat(),
        "timeZone": timezone or settings.user_timezone,
        "items": calendars,
    }
    result = service.freebusy().query(body=body).execute()

    # Collect all busy intervals across all calendars
    busy: list[tuple[datetime, datetime]] = []
    for cal_data in result.get("calendars", {}).values():
        for b in cal_data.get("busy", []):
            busy.append((
                datetime.fromisoformat(b["start"]),
                datetime.fromisoformat(b["end"]),
            ))

    busy.sort(key=lambda x: x[0])

    # Walk through window, find gaps >= duration
    slots: list[dict] = []
    cursor = window_start
    delta = timedelta(minutes=duration_minutes)

    for busy_start, busy_end in busy:
        if cursor + delta <= busy_start:
            slots.append(_slot_dict(cursor, cursor + delta, tz))
        cursor = max(cursor, busy_end)

    if cursor + delta <= window_end:
        slots.append(_slot_dict(cursor, cursor + delta, tz))

    return slots


def _slot_dict(start: datetime, end: datetime, tz: pytz.BaseTzInfo) -> dict:
    fmt = "%I:%M %p"
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "label": f"{start.strftime(fmt)} – {end.strftime(fmt)}",
    }


def create_calendar_event(
    service: Resource,
    title: str,
    start_iso: str,
    end_iso: str,
    timezone: str | None = None,
    attendees: list[str] | None = None,
    description: str | None = None,
) -> dict:
    """Insert a new event and return {event_id, html_link, summary}."""
    tz = timezone or settings.user_timezone
    body: dict = {
        "summary": title,
        "start": {"dateTime": start_iso, "timeZone": tz},
        "end": {"dateTime": end_iso, "timeZone": tz},
    }
    if description:
        body["description"] = description
    if attendees:
        body["attendees"] = [{"email": e} for e in attendees]

    event = service.events().insert(calendarId="primary", body=body).execute()
    return {
        "event_id": event["id"],
        "html_link": event.get("htmlLink", ""),
        "summary": event.get("summary", title),
    }


def find_event_by_name(
    service: Resource,
    query: str,
    date_range_start: str | None = None,
    date_range_end: str | None = None,
) -> dict | None:
    """Full-text search for an event. Returns first match or None."""
    tz = _tz()
    now = datetime.now(tz)
    params: dict = {
        "calendarId": "primary",
        "q": query,
        "singleEvents": True,
        "orderBy": "startTime",
        "timeMin": date_range_start or now.isoformat(),
        "timeMax": date_range_end or (now + timedelta(days=30)).isoformat(),
        "maxResults": 5,
    }
    events = service.events().list(**params).execute().get("items", [])
    if not events:
        return None
    e = events[0]
    start = e["start"].get("dateTime", e["start"].get("date"))
    end = e["end"].get("dateTime", e["end"].get("date"))
    return {"title": e.get("summary", ""), "start": start, "end": end}


def list_events(
    service: Resource,
    date_start: str,
    date_end: str,
    max_results: int = 20,
) -> list[dict]:
    """List events in a date range, ordered by start time."""
    events = (
        service.events()
        .list(
            calendarId="primary",
            timeMin=date_start,
            timeMax=date_end,
            singleEvents=True,
            orderBy="startTime",
            maxResults=max_results,
        )
        .execute()
        .get("items", [])
    )
    result = []
    for e in events:
        start = e["start"].get("dateTime", e["start"].get("date"))
        end = e["end"].get("dateTime", e["end"].get("date"))
        result.append({"title": e.get("summary", ""), "start": start, "end": end})
    return result
