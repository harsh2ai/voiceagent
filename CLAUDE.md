# Voice Agent — Claude Code Instructions

## Project
Smart Scheduler Voice Agent — NxD AI take-home assignment.
See `voice_agent_plan.md` for full architecture. See `AGENT_TASKS.md` for build progress.

## How to Build the Project

Invoke the `master-orchestrator` sub-agent. It will:
1. Read the plan and verify the directory scaffold
2. Spawn all 5 sub-agents **in parallel** (background):
   - `config-agent` — scaffold, pyproject.toml, config.py, prompts
   - `calendar-agent` — Google Calendar module
   - `voice-agent` — VAD + STT + TTS module
   - `langchain-agent` — LangChain AgentExecutor
   - `api-agent` — FastAPI WebSocket server + frontend
   - `pipeline-agent` — asyncio pipeline + MasterAgent class
3. Track progress in `AGENT_TASKS.md` with checkboxes
4. Run integration checks when all agents finish

## Sub-agent Definitions
All sub-agents are defined in `.claude/agents/`. They run with `background: true` so they execute in parallel.

## Stack
- Python 3.12, uv
- LangChain + langchain-anthropic (ChatAnthropic)
- Deepgram Nova-2 (STT), Cartesia Sonic (TTS), Silero VAD
- Google Calendar API (OAuth2)
- FastAPI + WebSockets

## Running
```bash
uv sync
cp .env.example .env  # fill in API keys
uv run uvicorn voice_agent.main:app --reload --port 8000
open http://localhost:8000
```
