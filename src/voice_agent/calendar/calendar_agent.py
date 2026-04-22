"""CalendarAgent — subagent responsible for all Google Calendar interactions.

Owned by MasterAgent. SchedulerAgent's @tools call methods on this class.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from voice_agent.calendar import auth, client

if TYPE_CHECKING:
    from googleapiclient.discovery import Resource

logger = logging.getLogger(__name__)


class CalendarAgent:
    """Wraps Google Calendar API. Holds one authenticated service per session."""

    def __init__(self) -> None:
        self._service: "Resource | None" = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def authenticate(self) -> None:
        """Obtain or refresh Google OAuth2 credentials and build service."""
        logger.info("CalendarAgent: authenticating with Google")
        self._service = auth.get_calendar_service()
        logger.info("CalendarAgent: service ready")

    @property
    def service(self) -> "Resource":
        if self._service is None:
            raise RuntimeError("CalendarAgent not authenticated — call authenticate() first")
        return self._service

    # ------------------------------------------------------------------
    # Calendar operations (called by LangChain @tools in tools.py)
    # ------------------------------------------------------------------

    def get_available_slots(
        self,
        date: str,
        duration_minutes: int,
        timezone: str | None = None,
        time_range_start: str = "09:00",
        time_range_end: str = "18:00",
        attendee_emails: list[str] | None = None,
    ) -> list[dict]:
        """Return free time slots on `date` that fit `duration_minutes`.

        Returns empty list when fully booked — the SchedulerAgent interprets
        this as a conflict and suggests alternatives.
        """
        return client.get_available_slots(
            self.service,
            date=date,
            duration_minutes=duration_minutes,
            timezone=timezone,
            time_range_start=time_range_start,
            time_range_end=time_range_end,
            attendee_emails=attendee_emails,
        )

    def create_event(
        self,
        title: str,
        start_iso: str,
        end_iso: str,
        timezone: str | None = None,
        attendees: list[str] | None = None,
        description: str | None = None,
    ) -> dict:
        """Create a calendar event. Only called after user confirms."""
        return client.create_calendar_event(
            self.service,
            title=title,
            start_iso=start_iso,
            end_iso=end_iso,
            timezone=timezone,
            attendees=attendees,
            description=description,
        )

    def find_event_by_name(
        self,
        query: str,
        date_range_start: str | None = None,
        date_range_end: str | None = None,
    ) -> dict | None:
        """Search calendar for an event by keyword. Used for contextual queries."""
        return client.find_event_by_name(
            self.service,
            query=query,
            date_range_start=date_range_start,
            date_range_end=date_range_end,
        )

    def list_events(
        self,
        date_start: str,
        date_end: str,
        max_results: int = 20,
    ) -> list[dict]:
        """List events in a date range."""
        return client.list_events(
            self.service,
            date_start=date_start,
            date_end=date_end,
            max_results=max_results,
        )
