"""LangChain tools that wrap CalendarAgent methods.

Each tool is built via ``build_tools(calendar_agent)`` so the CalendarAgent
instance is captured in a closure (avoiding global state).
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

import pytz
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from voice_agent.config import settings

if TYPE_CHECKING:
    from voice_agent.calendar.calendar_agent import CalendarAgent

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Argument schemas (Pydantic v2) — LangChain infers these for the LLM tool spec
# ---------------------------------------------------------------------------


class GetAvailableSlotsArgs(BaseModel):
    date: str = Field(..., description="Target date in YYYY-MM-DD format.")
    duration_minutes: int = Field(30, description="Desired meeting duration in minutes.")
    timezone: str | None = Field(
        None, description="IANA timezone (defaults to user's configured timezone)."
    )
    time_range_start: str = Field("09:00", description="Earliest HH:MM to consider.")
    time_range_end: str = Field("18:00", description="Latest HH:MM to consider.")
    attendee_emails: list[str] | None = Field(
        None, description="Additional calendars to intersect free/busy with."
    )


class CreateCalendarEventArgs(BaseModel):
    title: str = Field(..., description="Meeting title / summary.")
    start_iso: str = Field(..., description="Start datetime, RFC3339 with timezone offset.")
    end_iso: str = Field(..., description="End datetime, RFC3339 with timezone offset.")
    timezone: str | None = Field(None, description="IANA timezone for the event.")
    attendees: list[str] | None = Field(None, description="Attendee email addresses.")
    description: str | None = Field(None, description="Optional long-form description.")


class FindEventByNameArgs(BaseModel):
    query: str = Field(..., description="Keyword or title substring to search for.")
    date_range_start: str | None = Field(
        None, description="RFC3339 lower bound (defaults to now)."
    )
    date_range_end: str | None = Field(
        None, description="RFC3339 upper bound (defaults to +30 days)."
    )


class ListTodaysEventsArgs(BaseModel):
    date: str | None = Field(
        None, description="Date in YYYY-MM-DD format (defaults to today)."
    )


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------


def build_tools(calendar_agent: "CalendarAgent") -> list[StructuredTool]:
    """Return a list of LangChain tools bound to the given CalendarAgent."""

    def _get_available_slots(
        date: str,
        duration_minutes: int = 30,
        timezone: str | None = None,
        time_range_start: str = "09:00",
        time_range_end: str = "18:00",
        attendee_emails: list[str] | None = None,
    ) -> list[dict]:
        """Find available time slots on a date for the given duration.

        Returns list of {start, end, label} dicts. Returns empty list if no
        slots available — the agent should then propose alternative days.
        """
        return calendar_agent.get_available_slots(
            date=date,
            duration_minutes=duration_minutes,
            timezone=timezone,
            time_range_start=time_range_start,
            time_range_end=time_range_end,
            attendee_emails=attendee_emails,
        )

    def _create_calendar_event(
        title: str,
        start_iso: str,
        end_iso: str,
        timezone: str | None = None,
        attendees: list[str] | None = None,
        description: str | None = None,
    ) -> dict:
        """Create a Google Calendar event.

        Only call AFTER explicit user confirmation of title, time, and attendees.
        Returns {event_id, html_link, summary}.
        """
        return calendar_agent.create_event(
            title=title,
            start_iso=start_iso,
            end_iso=end_iso,
            timezone=timezone,
            attendees=attendees,
            description=description,
        )

    def _find_event_by_name(
        query: str,
        date_range_start: str | None = None,
        date_range_end: str | None = None,
    ) -> dict | None:
        """Search calendar for an event by name/keyword.

        Returns {title, start, end} of the first match or None. Use when the
        user references a meeting by name, e.g. "before my 3pm" or
        "after Project Alpha".
        """
        return calendar_agent.find_event_by_name(
            query=query,
            date_range_start=date_range_start,
            date_range_end=date_range_end,
        )

    def _list_todays_events(date: str | None = None) -> list[dict]:
        """List events on a date (defaults to today).

        Use for "after my last meeting" or "hour to decompress after last meeting".
        """
        tz = pytz.timezone(settings.user_timezone)
        if date:
            d = datetime.strptime(date, "%Y-%m-%d")
        else:
            d = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
        start = tz.localize(d.replace(hour=0, minute=0, second=0, microsecond=0)) if d.tzinfo is None else d
        end = start + timedelta(days=1)
        return calendar_agent.list_events(
            date_start=start.isoformat(),
            date_end=end.isoformat(),
            max_results=20,
        )

    return [
        StructuredTool.from_function(
            func=_get_available_slots,
            name="get_available_slots",
            description=(
                "Find available time slots on a date for the given duration. "
                "Returns list of {start, end, label} dicts. Returns empty list "
                "if no slots available — use conflict resolution."
            ),
            args_schema=GetAvailableSlotsArgs,
        ),
        StructuredTool.from_function(
            func=_create_calendar_event,
            name="create_calendar_event",
            description=(
                "Create a Google Calendar event. Only call after explicit user "
                "confirmation. Returns {event_id, html_link, summary}."
            ),
            args_schema=CreateCalendarEventArgs,
        ),
        StructuredTool.from_function(
            func=_find_event_by_name,
            name="find_event_by_name",
            description=(
                "Search calendar for an event by name or keyword. Returns "
                "{title, start, end} or None. Use when user says 'before my X "
                "meeting' or 'after Project Alpha'."
            ),
            args_schema=FindEventByNameArgs,
        ),
        StructuredTool.from_function(
            func=_list_todays_events,
            name="list_todays_events",
            description=(
                "List all events on a date (defaults to today). Use for 'after "
                "my last meeting' or 'hour to decompress after last meeting'."
            ),
            args_schema=ListTodaysEventsArgs,
        ),
    ]
