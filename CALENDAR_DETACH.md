# Calendar Detach / Reattach Guide

Calendar functionality is controlled by a single flag: `CALENDAR_ENABLED` in `.env`.
No calendar code was removed — it is all intact and dormant when disabled.

---

## Current State: DETACHED (companion mode)

`CALENDAR_ENABLED=false` in `.env`

**What changes when detached:**
- `MasterAgent.initialize()` skips Google OAuth entirely — no credentials needed
- `scheduler_agent.build_agent()` passes `tools=[]` to the AgentExecutor — no calendar tools exposed to the LLM
- System prompt loads from `prompts/companion_system.yaml` — warm companion persona
- Google Calendar code (`src/voice_agent/calendar/`) is untouched and fully intact

---

## How to Reattach Calendar

### Step 1 — Set the flag
In `.env`:
```
CALENDAR_ENABLED=true
```

### Step 2 — Add Google credentials
Place your OAuth2 credentials file at:
```
credentials/credentials.json
```
Download it from Google Cloud Console → APIs & Services → Credentials → OAuth 2.0 Client ID (Desktop app).

### Step 3 — First-time auth
Run the server and visit `http://localhost:8000/auth/google` to complete the OAuth consent flow.
Token is saved to `credentials/token.json` and reused on subsequent starts.

### Step 4 — Restart the server
```bash
uv run uvicorn voice_agent.main:app --reload --port 8000
```

On startup you will see:
```
MasterAgent: Google Calendar authenticated
SchedulerAgent: calendar tools ENABLED
```

The LLM will now have access to all 4 calendar tools:
- `get_available_slots`
- `create_calendar_event`
- `find_event_by_name`
- `list_todays_events`

And the system prompt will switch back to `prompts/scheduling_system.yaml`.

---

## Files involved (nothing was deleted)

| File | Role | Detached behaviour |
|---|---|---|
| `src/voice_agent/config.py` | `calendar_enabled: bool` setting | reads `CALENDAR_ENABLED` from `.env` |
| `src/voice_agent/master_agent.py` | lifespan init | skips `calendar.authenticate()` |
| `src/voice_agent/agent/scheduler_agent.py` | agent builder | uses `tools=[]` + companion prompt |
| `prompts/companion_system.yaml` | companion persona prompt | active when detached |
| `prompts/scheduling_system.yaml` | scheduling persona prompt | active when attached |
| `src/voice_agent/agent/tools.py` | calendar tool definitions | untouched |
| `src/voice_agent/calendar/` | full calendar module | untouched |
