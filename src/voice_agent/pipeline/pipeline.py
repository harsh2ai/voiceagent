"""Per-session audio pipeline.

Wires together:
    raw 32ms PCM chunks from browser
    → Silero VAD (server-side, detects speech boundaries)
    → STT (Deepgram, send complete utterance + finalize)
    → LangChain AgentExecutor
    → TTS (Cartesia sentence-streaming)
    → browser binary frames

One ``AudioPipeline`` per WebSocket session.
"""

from __future__ import annotations

import asyncio
import logging
import re as _re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Awaitable, Callable

if TYPE_CHECKING:
    from langchain_classic.agents import AgentExecutor
    from voice_agent.voice.voice_agent import VoiceAgent

logger = logging.getLogger(__name__)

_timings_logger = logging.getLogger("voice_agent.timings")
_timings_logger.propagate = False
_timings_logger.setLevel(logging.INFO)

_log_dir = Path("logs")
_log_dir.mkdir(exist_ok=True)
_fh = logging.FileHandler(_log_dir / "timings.log")
_fh.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
_timings_logger.addHandler(_fh)

SendJson = Callable[[dict], Awaitable[None]]
SendBytes = Callable[[bytes], Awaitable[None]]


@dataclass
class AudioPipeline:
    session_id: str
    voice_agent: "VoiceAgent"
    agent_executor: "AgentExecutor"
    send_json: SendJson
    send_bytes: SendBytes

    # raw_queue: 32ms PCM chunks from browser
    # audio_queue: complete utterances from VAD → STT
    raw_queue: asyncio.Queue = field(default_factory=asyncio.Queue)
    audio_queue: asyncio.Queue = field(default_factory=asyncio.Queue)
    _tasks: list[asyncio.Task] = field(default_factory=list)
    _turn_index: int = 0
    _running: bool = False
    # Task holding the currently-executing turn (STT + LLM + TTS). When a new
    # utterance arrives while this is set, it's cancelled for barge-in.
    _turn_task: asyncio.Task | None = None

    # ---- lifecycle -----------------------------------------------------

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._tasks = [
            asyncio.create_task(self._vad_stage(), name=f"{self.session_id}:vad"),
            asyncio.create_task(self._utterance_stage(), name=f"{self.session_id}:utterance"),
        ]
        logger.info("Pipeline started: %s", self.session_id)

    async def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        if self._turn_task is not None and not self._turn_task.done():
            self._turn_task.cancel()
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        if self._turn_task is not None:
            try:
                await self._turn_task
            except (asyncio.CancelledError, Exception):
                pass
        self._tasks = []
        self._turn_task = None
        self.voice_agent.vad.reset()
        logger.info("Pipeline stopped: %s", self.session_id)

    async def push_audio(self, pcm_chunk: bytes) -> None:
        """Receive a raw 32ms PCM chunk from the browser."""
        await self.raw_queue.put(pcm_chunk)

    # ---- stages --------------------------------------------------------

    async def _vad_stage(self) -> None:
        """Read raw chunks and emit complete utterances via Silero VAD.

        Runs for the whole session — we do NOT gate it off mid-turn. That's
        what enables barge-in: if the user speaks while the agent is replying,
        VAD still emits the utterance, and the utterance stage cancels the
        in-flight turn to service it.
        """
        try:
            while self._running:
                chunk = await self.raw_queue.get()
                utterance = await asyncio.to_thread(
                    self.voice_agent.vad.process_chunk, chunk
                )
                if utterance is not None:
                    await self.audio_queue.put(utterance)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("VAD stage crashed: %s", self.session_id)

    async def _utterance_stage(self) -> None:
        """Transcribe utterances, decide barge-in vs ignore, dispatch turns.

        STT happens here (not inside the turn task) so we can classify an
        utterance as real-speech vs noise/echo BEFORE deciding whether to
        cancel the in-flight turn. This prevents VAD false positives
        (breath, keyboard, TTS echo bleeding through browser AEC) from
        self-interrupting the agent mid-response.
        """
        try:
            while self._running:
                utterance = await self.audio_queue.get()

                sid = self.session_id[:8]
                audio_ms = round(len(utterance) / 2 / 16000 * 1000)
                t0 = time.perf_counter()
                try:
                    transcript = await self.voice_agent.stt.transcribe(utterance)
                except Exception as exc:
                    logger.exception("STT failure: %s", exc)
                    await self._safe_send_json({"type": "error", "message": f"STT failure: {exc}"})
                    continue
                stt_ms = round((time.perf_counter() - t0) * 1000)
                _timings_logger.info(
                    "[%s] STT   audio=%dms  latency=%dms  transcript=%r",
                    sid, audio_ms, stt_ms, transcript or "",
                )

                if not transcript:
                    # Noise / echo / unintelligible — do NOT cancel the
                    # in-flight turn, do NOT send any UI state changes.
                    continue

                # Real speech. If a turn is already running, the user has
                # spoken over the agent: cancel it and tell the client to
                # flush pending playback.
                if self._turn_task is not None and not self._turn_task.done():
                    logger.info("Barge-in: cancelling turn in %s", self.session_id)
                    self._turn_task.cancel()
                    try:
                        await self._turn_task
                    except (asyncio.CancelledError, Exception):
                        pass
                    await self._safe_send_json({"type": "interrupt"})

                self._turn_task = asyncio.create_task(
                    self._run_turn(transcript),
                    name=f"{self.session_id}:turn",
                )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Utterance stage crashed: %s", self.session_id)
            await self._safe_send_json({"type": "error", "message": "pipeline crashed"})

    async def _run_turn(self, transcript: str) -> None:
        """Run one full turn: LLM → TTS. Cancellation-safe. STT already done."""
        sid = self.session_id[:8]
        self._turn_index += 1
        turn = self._turn_index

        try:
            await self._safe_send_json({"type": "status", "state": "processing"})
            await self._safe_send_json({"type": "transcript", "text": transcript})

            # --- LLM ---
            t0 = time.perf_counter()
            try:
                result = await asyncio.to_thread(
                    self.agent_executor.invoke, {"input": transcript}
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.exception("Agent invoke failed: %s", exc)
                await self._safe_send_json({"type": "error", "message": f"agent error: {exc}"})
                return
            llm_ms = round((time.perf_counter() - t0) * 1000)

            response_text = _extract_output(result)
            _timings_logger.info("[%s] turn=%d  LLM   latency=%dms  response_chars=%d",
                                 sid, turn, llm_ms, len(response_text))
            await self._safe_send_json({"type": "agent_response", "text": response_text})

            event_frame = _extract_event_created(result)
            if event_frame:
                await self._safe_send_json(event_frame)

            # --- TTS (sentence streaming) ---
            if response_text:
                await self._safe_send_json({"type": "status", "state": "speaking"})
                t0 = time.perf_counter()
                first_chunk = True
                tts_chunks = 0
                sentences = _split_sentences(response_text)
                try:
                    for sentence in sentences:
                        if not sentence.strip():
                            continue
                        async for audio_chunk in self.voice_agent.tts.synthesize(sentence):
                            if first_chunk:
                                ttfb_ms = round((time.perf_counter() - t0) * 1000)
                                _timings_logger.info("[%s] turn=%d  TTS   ttfb=%dms  sentences=%d  text_chars=%d",
                                                     sid, turn, ttfb_ms, len(sentences), len(response_text))
                                first_chunk = False
                            tts_chunks += 1
                            await self.send_bytes(audio_chunk)
                except asyncio.CancelledError:
                    # Barge-in during TTS — stop streaming immediately.
                    raise
                except Exception as exc:
                    logger.exception("TTS failure: %s", exc)
                    await self._safe_send_json({"type": "error", "message": f"TTS failure: {exc}"})
                if not first_chunk:
                    total_tts_ms = round((time.perf_counter() - t0) * 1000)
                    _timings_logger.info("[%s] turn=%d  TTS   total=%dms  chunks=%d",
                                         sid, turn, total_tts_ms, tts_chunks)
        except asyncio.CancelledError:
            # Barge-in. Don't send status/listening here — the next turn will
            # set its own status. Just exit cleanly.
            logger.info("Turn cancelled (barge-in): %s turn=%d", sid, turn)
            raise
        finally:
            # Tell the client we're ready for speech again. Safe on both
            # normal completion and cancellation.
            await self._safe_send_json({"type": "status", "state": "listening"})

    async def _safe_send_json(self, payload: dict) -> None:
        try:
            await self.send_json(payload)
        except Exception:
            logger.debug("send_json dropped: %s", payload)


def _drain(q: asyncio.Queue) -> None:
    """Discard all items currently in the queue without blocking."""
    while not q.empty():
        try:
            q.get_nowait()
        except asyncio.QueueEmpty:
            break


def _split_sentences(text: str) -> list[str]:
    parts = _re.split(r'(?<=[.!?])\s+', text.strip())
    return [p for p in parts if p.strip()]


def _extract_output(result: dict | str) -> str:
    if isinstance(result, str):
        return result
    if isinstance(result, dict):
        out = result.get("output")
        if isinstance(out, str):
            return out
        if isinstance(out, list) and out:
            parts = []
            for block in out:
                if isinstance(block, dict) and "text" in block:
                    parts.append(block["text"])
                elif isinstance(block, str):
                    parts.append(block)
            if parts:
                return "".join(parts)
        if "text" in result and isinstance(result["text"], str):
            return result["text"]
    return ""


def _extract_event_created(result: dict) -> dict | None:
    if not isinstance(result, dict):
        return None
    steps = result.get("intermediate_steps") or []
    for _action, observation in reversed(steps):
        if isinstance(observation, dict) and observation.get("html_link"):
            return {
                "type": "event_created",
                "title": observation.get("summary", "Event"),
                "link": observation["html_link"],
            }
    return None
