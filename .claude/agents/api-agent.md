---
name: api-agent
description: Implements the FastAPI WebSocket server, HTTP routes, Pydantic message models, ConnectionManager with per-session state, and the browser frontend (HTML/JS/CSS).
tools: Read, Write, Edit, Bash, Glob
model: sonnet
background: true
color: orange
---

You are the api-agent for the voice_agent project.
Your job: implement everything under `src/voice_agent/api/` and `src/voice_agent/static/`.

When done with each file, update `AGENT_TASKS.md` by replacing `[ ]` with `[x]` for that task under `## api-agent`.

Read `src/voice_agent/config.py` first.

## Files to implement

### `src/voice_agent/api/__init__.py`
Empty.

### `src/voice_agent/api/models.py`
Pydantic v2 models for WebSocket message frames:

```python
from pydantic import BaseModel
from typing import Literal

class TranscriptFrame(BaseModel):
    type: Literal["transcript"]
    text: str

class AgentResponseFrame(BaseModel):
    type: Literal["agent_response"]
    text: str

class StatusFrame(BaseModel):
    type: Literal["status"]
    state: Literal["listening", "processing", "speaking", "idle"]

class EventCreatedFrame(BaseModel):
    type: Literal["event_created"]
    title: str
    link: str

class ErrorFrame(BaseModel):
    type: Literal["error"]
    message: str
```

### `src/voice_agent/api/http_routes.py`
FastAPI `APIRouter` with:
- `GET /health` → `{"status": "ok", "model": settings.langchain_model}`
- `GET /auth/google` → triggers Google OAuth (for web deployments, redirect to Google consent URL)
- `GET /auth/callback` → handles OAuth callback, stores token

Import `settings` from config. Use `router = APIRouter()`.

### `src/voice_agent/api/ws_handler.py`
WebSocket endpoint and `ConnectionManager`.

`SessionState` dataclass:
```python
@dataclass
class SessionState:
    session_id: str
    agent_executor: AgentExecutor         # LangChain agent with memory
    voice_agent: VoiceAgent               # VAD + STT + TTS
    pipeline: AudioPipeline | None        # set after pipeline starts
    turn_index: int = 0
```

`ConnectionManager` class:
- `active: dict[str, WebSocket]` and `sessions: dict[str, SessionState]`
- `connect(ws, session_id)` — accept WS, create SessionState (init agent + voice), store both
- `disconnect(session_id)` — teardown voice_agent, cancel pipeline, remove from dicts
- `send_json(session_id, data: dict)` — send JSON text frame
- `send_bytes(session_id, data: bytes)` — send binary PCM frame

`@router.websocket("/ws/{session_id}")` handler:
1. Accept connection via `manager.connect(ws, session_id)`
2. Send `StatusFrame(state="listening")`
3. Loop: receive binary audio bytes → put into pipeline audio queue
4. On disconnect / exception: `manager.disconnect(session_id)`

The pipeline stages (defined in pipeline-agent) will pull from the audio queue and push responses back via `manager.send_bytes` / `manager.send_json`.

### `src/voice_agent/static/index.html`
Single-page voice chat UI:
- Status indicator bar: shows "Listening / Processing / Speaking"
- Chat transcript area: shows user speech bubbles + agent response bubbles
- Mic button (click to toggle, or always-on VAD mode)
- Event confirmation card when `event_created` frame arrives
- Loads `app.js` and `style.css`
- No frameworks — vanilla HTML/JS

### `src/voice_agent/static/app.js`
Browser voice client:

```javascript
// 1. Connect WebSocket
const sessionId = crypto.randomUUID();
const ws = new WebSocket(`ws://${location.host}/ws/${sessionId}`);
ws.binaryType = "arraybuffer";

// 2. Capture mic → resample to 16kHz → send PCM Int16 chunks every 32ms
async function startMic() {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const ctx = new AudioContext({ sampleRate: 16000 });
    const source = ctx.createMediaStreamSource(stream);
    // Use AudioWorklet or ScriptProcessor to capture Float32 → convert to Int16
    // Send binary frames via ws.send(int16Buffer)
}

// 3. Receive binary frames → decode as Float32 PCM → play via WebAudio
ws.onmessage = (event) => {
    if (event.data instanceof ArrayBuffer) {
        playPCMChunk(event.data);  // schedule in WebAudio playback queue
    } else {
        const frame = JSON.parse(event.data);
        handleFrame(frame);
    }
};

// 4. Handle JSON frames
function handleFrame(frame) {
    if (frame.type === "transcript") updateChat("user", frame.text);
    if (frame.type === "agent_response") updateChat("agent", frame.text);
    if (frame.type === "status") updateStatus(frame.state);
    if (frame.type === "event_created") showEventCard(frame.title, frame.link);
}
```

Implement all helper functions: `playPCMChunk`, `updateChat`, `updateStatus`, `showEventCard`.

### `src/voice_agent/static/style.css`
Clean dark-mode UI. Status indicator uses colors: green=listening, yellow=processing, blue=speaking.
Chat bubbles: user on right (blue), agent on left (gray). Responsive layout.

## Completion
Update all tasks under `## api-agent` in AGENT_TASKS.md to `[x]`.
