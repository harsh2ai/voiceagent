"""Pipecat-based voice bot.

Replaces the hand-rolled voice/ and pipeline/ modules with Pipecat's
production services:

  SileroVAD → DeepgramSTT → GroqLLM → CartesiaTTS

Public surface: run_pipecat_bot(websocket, session_id) — awaitable, runs
for the lifetime of one WebSocket session.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from fastapi import WebSocket
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    Frame,
    InputAudioRawFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    OutputAudioRawFrame,
    TextFrame,
    TranscriptionFrame,
    UserStartedSpeakingFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import PipelineRunner
from pipecat.pipeline.task import PipelineParams, PipelineTask
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.turns.user_stop.speech_timeout_user_turn_stop_strategy import (
    SpeechTimeoutUserTurnStopStrategy,
)
from pipecat.turns.user_turn_strategies import UserTurnStrategies
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.serializers.base_serializer import FrameSerializer
from pipecat.services.cartesia.tts import CartesiaTTSService
from pipecat.services.deepgram.stt import DeepgramSTTService
from pipecat.services.groq.llm import GroqLLMService
from pipecat.transports.websocket.fastapi import (
    FastAPIWebsocketParams,
    FastAPIWebsocketTransport,
)

from voice_agent.config import settings

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Serializer: keeps the existing browser protocol intact
# ---------------------------------------------------------------------------

class RawPCMSerializer(FrameSerializer):
    """Bridges our existing browser ↔ server audio protocol to Pipecat frames.

    Browser → server : Int16 LE PCM bytes     → InputAudioRawFrame  @ 16 kHz
    Server → browser : OutputAudioRawFrame.audio (Float32 LE @ 44100 Hz)
    """

    async def serialize(self, frame: Frame) -> bytes | str | None:
        if isinstance(frame, OutputAudioRawFrame):
            return frame.audio
        return None

    async def deserialize(self, data: bytes | str) -> Frame | None:
        if isinstance(data, bytes):
            return InputAudioRawFrame(
                audio=data,
                num_channels=1,
                sample_rate=16_000,
            )
        return None


# ---------------------------------------------------------------------------
# Transcript emitter — placed BEFORE user_aggregator
# ---------------------------------------------------------------------------

class TranscriptEmitter(FrameProcessor):
    """Sends user transcript JSON before user_aggregator consumes the frame.

    user_aggregator converts TranscriptionFrame into LLM context and does NOT
    pass it downstream, so UIBridge (after TTS) never sees it. This processor
    captures it early, sends it to the browser, then passes the frame through.
    """

    def __init__(self, send: callable) -> None:
        super().__init__()
        self._send = send

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, TranscriptionFrame) and frame.text:
            await self._send({"type": "transcript", "text": frame.text})
            await self._send({"type": "status", "state": "processing"})
        await self.push_frame(frame, direction)


# ---------------------------------------------------------------------------
# UI bridge — placed AFTER TTS
# ---------------------------------------------------------------------------

class UIBridge(FrameProcessor):
    """Intercepts LLM text + speaking lifecycle frames and sends JSON to the
    browser. Lives between TTS and transport.output.

    An asyncio.Lock is shared with the on_client_connected handler to
    serialise JSON sends from the same WebSocket.
    """

    def __init__(self, websocket: WebSocket, lock: asyncio.Lock) -> None:
        super().__init__()
        self._ws = websocket
        self._lock = lock
        self._llm_parts: list[str] = []
        self._bot_speaking: bool = False

    async def _send(self, data: dict) -> None:
        async with self._lock:
            try:
                await self._ws.send_json(data)
            except Exception:
                pass

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)

        # TranscriptEmitter handles TranscriptionFrame before user_aggregator.
        # UIBridge only handles LLM output + speaking events.

        if isinstance(frame, TextFrame) and frame.text:
            # Accumulate LLM tokens as they stream. We send the full response
            # text on BotStartedSpeakingFrame (all tokens have passed through
            # by then, and this fires exactly once per turn).
            self._llm_parts.append(frame.text)

        elif isinstance(frame, LLMFullResponseStartFrame):
            # New LLM turn — discard any stale text from an interrupted turn.
            self._llm_parts = []

        elif isinstance(frame, BotStartedSpeakingFrame):
            self._bot_speaking = True
            if self._llm_parts:
                text = " ".join(p.strip() for p in self._llm_parts if p.strip())
                await self._send({"type": "agent_response", "text": text})
                self._llm_parts = []
            await self._send({"type": "status", "state": "speaking"})

        elif isinstance(frame, BotStoppedSpeakingFrame):
            self._bot_speaking = False
            await self._send({"type": "status", "state": "listening"})

        elif isinstance(frame, UserStartedSpeakingFrame):
            if self._bot_speaking:
                # Barge-in: user interrupted the agent — flush client playback
                await self._send({"type": "interrupt"})
                self._bot_speaking = False
                self._llm_parts = []  # discard any pending text from cancelled turn
            await self._send({"type": "status", "state": "listening"})

        await self.push_frame(frame, direction)


# ---------------------------------------------------------------------------
# System prompt
# ---------------------------------------------------------------------------

def _load_system_prompt() -> str:
    for candidate in [
        "prompts/companion_system.yaml",
        "prompts/scheduling_system.yaml",
    ]:
        p = Path(candidate)
        if not p.exists():
            # also try relative to this file's project root
            root = Path(__file__).resolve().parents[3]
            p = root / candidate
        if p.exists():
            try:
                from voice_agent.agent.prompt_loader import load_yaml_prompt
                return load_yaml_prompt(str(p))
            except Exception:
                pass
    return (
        "You are a helpful voice assistant. Keep responses brief and "
        "conversational. Do not use markdown, bullet points, or emojis — "
        "your output will be spoken aloud."
    )


# ---------------------------------------------------------------------------
# Bot entry point
# ---------------------------------------------------------------------------

async def run_pipecat_bot(websocket: WebSocket, session_id: str) -> None:
    """Build and run a Pipecat pipeline for one WebSocket session."""
    logger.info("Pipecat bot starting: %s", session_id)

    lock = asyncio.Lock()

    # ── STT ──────────────────────────────────────────────────────────────
    stt = DeepgramSTTService(
        api_key=settings.deepgram_api_key,
        settings=DeepgramSTTService.Settings(
            model="nova-2",
            smart_format=False,
            interim_results=False,
            endpointing=25,
        ),
    )

    # ── TTS ──────────────────────────────────────────────────────────────
    # pcm_s16le @ 44100 Hz — full quality; transport is told to match so
    # Pipecat does not downsample to 16000 Hz (which distorts voice timbre).
    tts = CartesiaTTSService(
        api_key=settings.cartesia_api_key,
        encoding="pcm_s16le",
        sample_rate=44_100,
        settings=CartesiaTTSService.Settings(
            voice=settings.cartesia_voice_id,
            model="sonic-3",
        ),
    )

    # ── LLM ──────────────────────────────────────────────────────────────
    llm = GroqLLMService(
        api_key=settings.groq_api_key,
        settings=GroqLLMService.Settings(model=settings.langchain_model),
    )

    # ── Context + aggregators ─────────────────────────────────────────────
    system_prompt = _load_system_prompt()
    context = LLMContext(
        messages=[{"role": "system", "content": system_prompt}]
    )
    user_aggregator, assistant_aggregator = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(
            vad_analyzer=SileroVADAnalyzer(),
            # Replace the Smart Turn ONNX model (adds 300-800ms of analysis latency)
            # with a simple VAD-silence timeout. 0.3s feels natural for voice chat.
            user_turn_strategies=UserTurnStrategies(
                stop=[SpeechTimeoutUserTurnStopStrategy(user_speech_timeout=0.3)]
            ),
        ),
    )

    # ── Transport ─────────────────────────────────────────────────────────
    transport = FastAPIWebsocketTransport(
        websocket=websocket,
        params=FastAPIWebsocketParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            audio_out_sample_rate=44_100,  # must match Cartesia sample_rate; prevents Pipecat downsampling
            serializer=RawPCMSerializer(),
        ),
    )

    # ── Pipeline ──────────────────────────────────────────────────────────
    async def send_json(data: dict) -> None:
        async with lock:
            try:
                await websocket.send_json(data)
            except Exception:
                pass

    transcript_emitter = TranscriptEmitter(send_json)
    ui_bridge = UIBridge(websocket, lock)

    pipeline = Pipeline(
        [
            transport.input(),
            stt,
            transcript_emitter, # captures TranscriptionFrame BEFORE user_aggregator consumes it
            user_aggregator,
            llm,
            ui_bridge,          # BEFORE tts: sees LLM TextFrames downstream;
                                # sees Bot*SpeakingFrames upstream from transport.output()
            tts,
            transport.output(), # sends binary audio to browser
            assistant_aggregator,
        ]
    )

    task = PipelineTask(
        pipeline,
        params=PipelineParams(
            allow_interruptions=True,
            enable_metrics=False,
        ),
    )

    @transport.event_handler("on_client_connected")
    async def on_connected(transport, client):
        logger.info("Client connected: %s", session_id)
        async with lock:
            try:
                await websocket.send_json({"type": "status", "state": "listening"})
            except Exception:
                pass

    @transport.event_handler("on_client_disconnected")
    async def on_disconnected(transport, client):
        logger.info("Client disconnected: %s", session_id)
        await task.cancel()

    runner = PipelineRunner(handle_sigint=False)
    await runner.run(task)
