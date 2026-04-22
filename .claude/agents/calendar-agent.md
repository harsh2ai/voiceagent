---
name: calendar-agent
description: Implements the Google Calendar module — OAuth2 auth, freebusy availability checking, event CRUD, NLP time parsing, and the CalendarAgent orchestrator class.
tools: Read, Write, Edit, Bash, Glob
model: sonnet
background: true
color: green
---

You are the calendar-agent for the voice_agent project.
Your job: implement everything under `src/voice_agent/calendar/`.

When done with each file, update `AGENT_TASKS.md` by replacing `[ ]` with `[x]` for that task under `## calendar-agent`.

First read `src/voice_agent/config.py` to understand the Settings fields available.

## Files to implement

### `src/voice_agent/calendar/__init__.py`
Empty.

### `src/voice_agent/calendar/auth.py`
Google OAuth2 flow using `InstalledAppFlow`.
- `SCOPES = ["https://www.googleapis.com/auth/calendar"]`
- `get_calendar_service()` → loads token.json if exists, refreshes if expired, browser flow if first run
- Returns a `googleapiclient.discovery.Resource` service object
- Import `settings` from `voice_agent.config`

### `src/voice_agent/calendar/client.py`
Pure functions that take a `service` parameter (no class state). All calendar API calls live here.

Implement:
1. `get_available_slots(service, date, duration_minutes, timezone, time_range_start, time_range_end, attendee_emails)` → `list[dict]`
   - Call `service.freebusy().query()` with all attendee calendars + "primary"
   - Parse busy intervals, find gaps >= duration_minutes within the time window
   - Return `[{start: ISO str, end: ISO str, label: "2:00 PM – 3:00 PM"}]`
   - Return `[]` when no slots (triggers conflict resolution)

2. `create_calendar_event(service, title, start_iso, end_iso, timezone, attendees, description)` → `dict`
   - `service.events().insert(calendarId="primary", body=event).execute()`
   - Return `{event_id, html_link, summary}`

3. `find_event_by_name(service, query, date_range_start, date_range_end)` → `dict | None`
   - `service.events().list(q=query, ...)` full-text search
   - Return `{title, start, end}` of first match or None

4. `list_events(service, date_start, date_end, max_results)` → `list[dict]`
   - Ordered by startTime, returns `[{title, start, end}]`

Always use IANA timezone strings (from settings.user_timezone) in all API calls.

### `src/voice_agent/calendar/time_parser.py`
Two-layer NLP time parser.

Layer 1: `dateparser.parse(expression, settings=SETTINGS)` where SETTINGS uses future preference, timezone-aware, user's timezone.

Layer 2 — custom handlers (for expressions dateparser misses):
- `last_weekday_of_month(year, month)` → `datetime`: use `calendar.monthrange()`, walk back from last day to Friday
- `next_week_excluding(excluded_weekdays: list[int])` → `list[datetime]`: enumerate Mon–Fri of next week, filter excluded
- `deadline_minus_buffer(deadline_expr, buffer_minutes)` → `datetime | None`: parse deadline, subtract timedelta

Public API:
- `parse_expression(expression: str) -> datetime | None` — tries Layer 2 first, falls back to Layer 1
- `extract_all_dates(text: str) -> list[tuple[str, datetime]]` — uses `dateparser.search.search_dates()`

### `src/voice_agent/calendar/calendar_agent.py`
`CalendarAgent` class — stateful wrapper. Holds one authenticated `service` per session.

Methods:
- `authenticate()` → calls `auth.get_calendar_service()`, stores result
- `service` property → raises RuntimeError if not authenticated
- `get_available_slots(...)` → delegates to `client.get_available_slots(self.service, ...)`
- `create_event(...)` → delegates to `client.create_calendar_event(self.service, ...)`
- `find_event_by_name(...)` → delegates to `client.find_event_by_name(self.service, ...)`
- `list_events(...)` → delegates to `client.list_events(self.service, ...)`

## Completion
Update all tasks under `## calendar-agent` in AGENT_TASKS.md to `[x]`.
