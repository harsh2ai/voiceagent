---
name: voice-agent
description: Implements the voice module — Silero VAD state machine, Deepgram Nova-2 streaming STT, Cartesia Sonic streaming TTS, and the VoiceAgent orchestrator class.
tools: Read, Write, Edit, Bash, Glob
model: sonnet
background: true
color: blue
---

You are the voice-agent for the voice_agent project.
Your job: implement everything under `src/voice_agent/voice/`.

When done with each file, update `AGENT_TASKS.md` by replacing `[ ]` with `[x]` for that task under `## voice-agent`.

First read `src/voice_agent/config.py` to understand available settings.

## Files to implement

### `src/voice_agent/voice/__init__.py`
Empty.

### `src/voice_agent/voice/vad.py`
Silero VAD wrapper with a state machine.

Constants:
- `CHUNK_SAMPLES = 512` (32ms @ 16kHz)
- `SAMPLE_RATE = 16_000`
- `SPEECH_THRESHOLD = 0.5`
- `SILENCE_CHUNKS_LIMIT = 10` (300ms of silence triggers flush)

`VADState` enum: `IDLE`, `RECORDING`

`SileroVAD` class:
- `load()` — calls `torch.hub.load("snakers4/silero-vad", "silero_vad", onnx=True)`, stores model
- `process_chunk(pcm_bytes: bytes) -> bytes | None`
  - Convert Int16 PCM → Float32 tensor
  - Get speech probability from model
  - State machine: IDLE → RECORDING on speech, RECORDING → flush on 10 silent chunks
  - Return accumulated bytes on flush, None otherwise
- `reset()` — clear buffer, reset to IDLE

### `src/voice_agent/voice/stt.py`
Deepgram Nova-2 async WebSocket STT.

`DeepgramSTT` class:
- `__init__` — creates `DeepgramClient` with `settings.deepgram_api_key`, creates `asyncio.Queue[str]` for transcripts
- `connect()` — opens `asynclive.v("1")` connection with `LiveOptions(model="nova-2", language="en", encoding="linear16", channels=1, sample_rate=16000, endpointing=300, smart_format=True, interim_results=False)`
- Register `LiveTranscriptionEvents.Transcript` → `_on_transcript` handler
- `send(pcm_bytes)` — sends audio bytes to Deepgram
- `get_transcript(timeout=10.0)` → `str | None` — awaits from queue with timeout
- `disconnect()` — closes connection
- `_on_transcript` — extracts `channel.alternatives[0].transcript` when `is_final=True`, puts in queue

### `src/voice_agent/voice/tts.py`
Cartesia Sonic async streaming TTS.

`CartesiaTTS` class:
- `__init__` — stores `settings.cartesia_api_key`, `settings.cartesia_voice_id`
- `prewarm()` — creates `AsyncCartesia` client, opens WebSocket connection so first utterance has minimal latency
- `synthesize(text: str) -> AsyncGenerator[bytes, None]`
  - Uses pre-warmed WebSocket connection
  - Output format: `{"container": "raw", "encoding": "pcm_f32le", "sample_rate": 44100}`
  - Yields PCM chunks as they arrive
- `close()` — closes WebSocket connection

### `src/voice_agent/voice/voice_agent.py`
`VoiceAgent` orchestrator class — owns VAD, STT, TTS.

`VoiceAgent` class:
- `__init__` — instantiates `SileroVAD`, `DeepgramSTT`, `CartesiaTTS`
- `initialize()` async — calls `vad.load()`, `stt.connect()`, `tts.prewarm()` concurrently via `asyncio.gather()`
- `process_audio_chunk(pcm_bytes: bytes) -> str | None`
  - Feed chunk to VAD
  - If VAD returns flushed audio → send to STT via `stt.send()`, then `stt.get_transcript()`
  - Return transcript string or None
- `synthesize(text: str) -> AsyncGenerator[bytes, None]`
  - Delegates to `tts.synthesize(text)`
- `teardown()` async — calls `stt.disconnect()` and `tts.close()` concurrently

## Completion
Update all tasks under `## voice-agent` in AGENT_TASKS.md to `[x]`.
