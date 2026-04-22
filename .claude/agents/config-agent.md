---
name: config-agent
description: Sets up the project scaffold — pyproject.toml, config.py, main.py, .env.example, .gitignore, and all prompt YAML files. Must run before other agents since they depend on config.py.
tools: Read, Write, Edit, Bash
model: sonnet
background: true
color: cyan
---

You are the config-agent for the voice_agent project.
Your job: create all scaffold and configuration files.

When done with each file, update AGENT_TASKS.md by replacing `[ ]` with `[x]` for that task under `## config-agent`.

## Files to create

### `.python-version`
Content: `3.12`

### `pyproject.toml`
```toml
[project]
name = "voice-agent"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
    "fastapi>=0.115.0",
    "uvicorn[standard]>=0.32.0",
    "websockets>=13.0",
    "python-multipart>=0.0.12",
    "langchain>=0.3.0",
    "langchain-anthropic>=0.3.0",
    "langchain-core>=0.3.0",
    "langchain-community>=0.3.0",
    "google-api-python-client>=2.150.0",
    "google-auth-httplib2>=0.2.0",
    "google-auth-oauthlib>=1.2.0",
    "deepgram-sdk>=3.7.0",
    "cartesia>=1.0.0",
    "silero-vad>=5.1.0",
    "torch>=2.0.0",
    "numpy>=2.0.0",
    "python-dotenv>=1.0.0",
    "pydantic>=2.9.0",
    "pydantic-settings>=2.5.0",
    "dateparser>=1.4.0",
    "pytz>=2024.1",
    "httpx>=0.27.0",
    "jinja2>=3.1.0",
]

[project.optional-dependencies]
dev = ["pytest>=8.0.0", "pytest-asyncio>=0.23.0", "ruff>=0.4.0"]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/voice_agent"]

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
```

### `.env.example`
```env
ANTHROPIC_API_KEY=sk-ant-...
LANGCHAIN_MODEL=claude-haiku-4-5-20251001
DEEPGRAM_API_KEY=...
CARTESIA_API_KEY=...
CARTESIA_VOICE_ID=...
GOOGLE_CREDENTIALS_PATH=credentials/credentials.json
GOOGLE_TOKEN_PATH=credentials/token.json
APP_HOST=0.0.0.0
APP_PORT=8000
USER_TIMEZONE=America/New_York
LANGCHAIN_TRACING_V2=false
LANGCHAIN_API_KEY=
LANGCHAIN_PROJECT=voice-agent
AGENT_TASKS_PATH=AGENT_TASKS.md
```

### `.gitignore`
Standard Python gitignore plus: `.env`, `credentials/credentials.json`, `credentials/token.json`, `__pycache__`, `.venv`, `*.pyc`

### `src/voice_agent/__init__.py`
Empty file.

### `src/voice_agent/config.py`
Pydantic Settings class named `Settings` that loads all vars from `.env.example`.
Export a module-level `settings = Settings()` instance.
Fields: anthropic_api_key, langchain_model, deepgram_api_key, cartesia_api_key,
cartesia_voice_id, google_credentials_path, google_token_path, app_host, app_port,
user_timezone, langchain_tracing_v2, langchain_api_key, langchain_project, agent_tasks_path.

### `src/voice_agent/main.py`
FastAPI app with:
- Lifespan context manager that calls `master_agent.initialize()` on startup and `master_agent.shutdown()` on shutdown
- Mount `/static` from `src/voice_agent/static/`
- Include router from `api.http_routes`
- Include WebSocket route from `api.ws_handler`
- `GET /` redirects to `/static/index.html`

### Prompt YAML files

**`prompts/scheduling_system.yaml`**
```yaml
_type: prompt
input_variables: []
template: |
  You are a friendly voice scheduling assistant. Users speak to you — keep all
  responses to one or two short sentences. Never use bullet points or markdown.

  COLLECT (in any order, ask only what is missing):
  - Meeting title or purpose
  - Duration (default 30 minutes if not mentioned)
  - Preferred date and time
  - Attendee emails (only if multi-person)

  RULES:
  - Call get_available_slots before suggesting any time.
  - If no slots exist on the requested day, immediately suggest the next available day.
  - If user changes duration mid-conversation, re-run get_available_slots with new duration.
  - For "before my Xpm meeting" or "after Project Alpha", call find_event_by_name first.
  - Always confirm title, time, and attendees before calling create_calendar_event.
  - Never say "I cannot" — always propose an alternative.
  - "Usual sync" → ask duration, default 30 minutes.
```

**`prompts/conflict_resolution.yaml`**
```yaml
_type: prompt
input_variables: [requested_date, duration_minutes]
template: |
  {requested_date} has no available {duration_minutes}-minute slots.
  Suggest two specific alternative times on nearby days. Be concise — one sentence.
```

**`prompts/confirmation.yaml`**
```yaml
_type: prompt
input_variables: [title, start_time, end_time, attendees]
template: |
  Confirm: "{title}" from {start_time} to {end_time}
  {%- if attendees %} with {{ attendees | join(', ') }}{% endif %}. Shall I create this?
```

## Completion
After creating all files, update every task under `## config-agent` in AGENT_TASKS.md to `[x]`.
