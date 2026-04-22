---
name: pipeline-agent
description: Implements the asyncio.Queue-based audio pipeline that wires VAD → STT → LangChain Agent → TTS stages together, and the MasterAgent class that bootstraps the whole system.
tools: Read, Write, Edit, Bash, Glob
model: sonnet
background: true
color: red
---

You are the pipeline-agent for the voice_agent project.
Your job: implement `src/voice_agent/pipeline/pipeline.py` and `src/voice_agent/master_agent.py`.

When done with each file, update `AGENT_TASKS.md` by replacing `[ ]` with `[x]` for that task under `## pipeline-agent`.

Read these files first to understand the APIs you're wiring together:
- `src/voice_agent/voice/voice_agent.py`
- `src/voice_agent/agent/scheduler_agent.py`
- `src/voice_agent/api/ws_handler.py`
- `src/voice_agent/config.py`

## Files to implement

### `src/voice_agent/pipeline/__init__.py`
Empty.

### `src/voice_agent/pipeline/pipeline.py`
`AudioPipeline` class — one instance per WebSocket session.

```python
import asyncio
import logging
from dataclasses import dataclass, field

@dataclass
class AudioPipeline:
    session_id: str
    voice_agent: VoiceAgent
    agent_executor: AgentExecutor
    send_json: Callable[[dict], Awaitable]    # bound to ConnectionManager.send_json
    send_bytes: Callable[[bytes], Awaitable]  # bound to ConnectionManager.send_bytes

    audio_queue: asyncio.Queue = field(default_factory=asyncio.Queue)
    _tasks: list[asyncio.Task] = field(default_factory=list)
    _turn_index: int = 0

    async def start(self) -> None:
        """Launch all pipeline stage coroutines."""
        self._tasks = [
            asyncio.create_task(self._vad_stt_stage(), name=f"{self.session_id}:vad_stt"),
        ]

    async def stop(self) -> None:
        """Cancel all tasks and drain queues."""
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks = []

    async def push_audio(self, pcm_bytes: bytes) -> None:
        """Called by WebSocket handler for every incoming audio chunk."""
        await self.audio_queue.put(pcm_bytes)

    async def _vad_stt_stage(self) -> None:
        """Consume raw audio chunks, detect speech, transcribe, run agent, synthesize."""
        while True:
            chunk = await self.audio_queue.get()

            # VAD: returns None or flushed speech bytes
            speech = self.voice_agent.vad.process_chunk(chunk)
            if speech is None:
                continue

            # Notify browser: processing
            await self.send_json({"type": "status", "state": "processing"})

            # STT: send to Deepgram, get transcript
            await self.voice_agent.stt.send(speech)
            transcript = await self.voice_agent.stt.get_transcript(timeout=8.0)
            if not transcript:
                await self.send_json({"type": "status", "state": "listening"})
                continue

            await self.send_json({"type": "transcript", "text": transcript})

            # LangChain agent: process transcript
            self._turn_index += 1
            response_text = await self.agent_executor.arun(input=transcript)

            await self.send_json({"type": "agent_response", "text": response_text})

            # Check if agent created an event (look for html_link in last tool output)
            # If so, send event_created frame

            # TTS: synthesize and stream PCM chunks to browser
            await self.send_json({"type": "status", "state": "speaking"})
            async for audio_chunk in self.voice_agent.tts.synthesize(response_text):
                await self.send_bytes(audio_chunk)

            await self.send_json({"type": "status", "state": "listening"})
```

### `src/voice_agent/master_agent.py`
`MasterAgent` class — top-level bootstrapper. Instantiated once at app startup.

```python
class MasterAgent:
    def __init__(self) -> None:
        from voice_agent.calendar.calendar_agent import CalendarAgent
        from voice_agent.voice.voice_agent import VoiceAgent
        from voice_agent.agent.scheduler_agent import build_agent
        from voice_agent.progress_tracker import ProgressTracker

        self.calendar = CalendarAgent()
        self._build_agent = build_agent
        self.tracker = ProgressTracker(settings.agent_tasks_path)

    async def initialize(self) -> None:
        """Boot sequence — runs at FastAPI lifespan startup."""
        self.tracker.reset_all()

        # Step 1: Authenticate Google Calendar
        self.tracker.start("master", "init_calendar")
        self.calendar.authenticate()
        self.tracker.complete("master", "init_calendar")

        # Step 2: Build LangChain executor (shared template, per-session memory)
        self.tracker.start("master", "init_scheduler")
        self._agent_factory = lambda: self._build_agent(self.calendar)
        self.tracker.complete("master", "init_scheduler")

        self.tracker.complete("master", "ready")

    def create_session_agent(self) -> AgentExecutor:
        """Each WebSocket session gets its own AgentExecutor (own memory)."""
        return self._agent_factory()

    async def shutdown(self) -> None:
        pass  # CalendarAgent holds no persistent connections
```

Also create `src/voice_agent/progress_tracker.py` — copy from any existing file or implement:
- `ProgressTracker(md_path)` class
- `reset_all()` — set all `[~]`, `[x]`, `[!]` back to `[ ]`
- `start(agent, task)` — set `[ ]` → `[~]`
- `complete(agent, task)` — set `[~]` → `[x]`
- `fail(agent, task)` — set to `[!]`
Uses regex to find `\`{task}\`` within the correct `## {section}` and replaces the status cell.

## Completion
Update all tasks under `## pipeline-agent` in AGENT_TASKS.md to `[x]`.
