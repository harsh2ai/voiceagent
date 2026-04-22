"""Deepgram Nova-2 STT — persistent connection, no_delay, sync warmup.

Optimizations applied:
- Persistent WebSocket (no handshake per utterance)
- no_delay=true: Deepgram returns transcript immediately after finalize
- Warmup is awaited synchronously in connect() so first utterance is already warm
- Keepalive every 30s (RFC-6455 control frame)
- Min audio filter: skip <300ms clips (VAD misfires)
"""

from __future__ import annotations

import asyncio
import logging

from deepgram import AsyncDeepgramClient
from deepgram.listen import ListenV1Results

from voice_agent.config import settings

logger = logging.getLogger(__name__)

_CONNECT_KWARGS = dict(
    model="nova-2",
    encoding="linear16",
    sample_rate=16_000,
    channels=1,
    smart_format="false",    # LiveKit disables — avoids format mutations on raw transcript
    interim_results="false",
    endpointing=25,          # LiveKit uses 25ms (vs our old 10ms) — more stable turn end
    # no_delay passed via request_options below (not a named SDK param)
)

_TRANSCRIPT_TIMEOUT = 8.0
_KEEPALIVE_INTERVAL = 7.0    # Deepgram idles out at ~10-12s; ping every 7s to stay under that

_MIN_AUDIO_MS = 300
_WARMUP_FRAME = bytes(320 * 2)  # 320 samples * 2 bytes silence @ 16kHz


class DeepgramSTT:
    """Persistent-connection STT. One instance per WebSocket session."""

    def __init__(self) -> None:
        self._client = AsyncDeepgramClient(api_key=settings.deepgram_api_key)
        self._conn_cm = None
        self._conn = None
        self._keepalive_task: asyncio.Task | None = None

    async def connect(self) -> None:
        logger.info("VoiceAgent/STT: opening persistent Deepgram connection")
        self._conn_cm = self._client.listen.v1.connect(
            **_CONNECT_KWARGS,
            request_options={"additional_query_parameters": {"no_delay": "true"}},
        )
        self._conn = await self._conn_cm.__aenter__()
        self._start_keepalive()

        # Warmup: send silence + finalize, AWAIT the empty result so first real
        # utterance doesn't pay the cold-start penalty.
        await self._conn.send_media(_WARMUP_FRAME)
        await self._conn.send_finalize()
        try:
            await asyncio.wait_for(self._read_finalize_result(), 5.0)
        except Exception:
            pass  # empty result expected — swallow timeout/parse errors
        logger.info("VoiceAgent/STT: connection open and warmed")

    def _start_keepalive(self) -> None:
        if self._keepalive_task and not self._keepalive_task.done():
            self._keepalive_task.cancel()
        self._keepalive_task = asyncio.create_task(self._keepalive_loop())

    async def _keepalive_loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(_KEEPALIVE_INTERVAL)
                if self._conn is not None:
                    await self._conn.send_keep_alive()
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            logger.debug("VoiceAgent/STT: keepalive error: %s", exc)

    async def transcribe(self, pcm_bytes: bytes) -> str | None:
        audio_ms = len(pcm_bytes) // 2 // 16
        if audio_ms < _MIN_AUDIO_MS:
            logger.debug("VoiceAgent/STT: skipping short audio (%dms)", audio_ms)
            return None

        if self._conn is None:
            await self.connect()

        try:
            await self._conn.send_media(pcm_bytes)
            await self._conn.send_finalize()
        except Exception as exc:
            logger.warning("VoiceAgent/STT: connection lost (%s), reconnecting", exc)
            await self._reconnect()
            try:
                await self._conn.send_media(pcm_bytes)
                await self._conn.send_finalize()
            except Exception as exc2:
                logger.exception("VoiceAgent/STT: reconnect failed: %s", exc2)
                return None

        try:
            return await asyncio.wait_for(self._read_finalize_result(), _TRANSCRIPT_TIMEOUT)
        except asyncio.TimeoutError:
            logger.warning("VoiceAgent/STT: transcript timeout")
            return None
        except Exception as exc:
            logger.exception("VoiceAgent/STT: read error, reconnecting: %s", exc)
            await self._reconnect()
            return None

    async def _read_finalize_result(self) -> str | None:
        async for msg in self._conn:
            if isinstance(msg, ListenV1Results):
                if msg.from_finalize:
                    return (msg.channel.alternatives[0].transcript or "").strip() or None
                if msg.is_final:
                    text = (msg.channel.alternatives[0].transcript or "").strip()
                    if text:
                        return text
        return None

    async def _reconnect(self) -> None:
        if self._keepalive_task:
            self._keepalive_task.cancel()
        try:
            if self._conn_cm and self._conn:
                await self._conn_cm.__aexit__(None, None, None)
        except Exception:
            pass
        self._conn = None
        self._conn_cm = None
        await self.connect()

    async def disconnect(self) -> None:
        if self._keepalive_task:
            self._keepalive_task.cancel()
        if self._conn_cm and self._conn:
            try:
                await self._conn_cm.__aexit__(None, None, None)
            except Exception:
                pass
        self._conn = None
        self._conn_cm = None
        logger.info("VoiceAgent/STT: Deepgram connection closed")
