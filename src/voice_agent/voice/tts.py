"""Cartesia Sonic async streaming TTS."""

from __future__ import annotations

import logging
from typing import AsyncGenerator

from voice_agent.config import settings

logger = logging.getLogger(__name__)


_OUTPUT_FORMAT = {
    "container": "raw",
    "encoding": "pcm_f32le",
    "sample_rate": 44100,
}

_MODEL_ID = "sonic-3"          # 90ms TTFB vs ~200ms on sonic-english
_GENERATION_CONFIG = {
    "speed": 1.1,              # slightly faster speech, still natural
}


class CartesiaTTS:
    """Wraps Cartesia Sonic streaming TTS. One instance per session."""

    def __init__(self) -> None:
        self._api_key = settings.cartesia_api_key
        self._voice_id = settings.cartesia_voice_id
        self._client = None
        self._ws = None

    async def prewarm(self) -> None:
        """Create the async client and open the WebSocket so first utterance is fast."""
        try:
            from cartesia import AsyncCartesia
        except ImportError as exc:  # pragma: no cover - guards dev environment
            logger.error("cartesia package not importable: %s", exc)
            return

        logger.info("VoiceAgent/TTS: prewarming Cartesia")
        self._client = AsyncCartesia(api_key=self._api_key)
        try:
            self._ws = await self._client.tts.websocket()
            await self._ws.connect()
        except Exception as exc:  # pragma: no cover - network dependent
            logger.warning("VoiceAgent/TTS: could not prewarm websocket: %s", exc)
            self._ws = None
        logger.info("VoiceAgent/TTS: ready")

    async def synthesize(self, text: str) -> AsyncGenerator[bytes, None]:
        """Stream PCM audio chunks for `text` as they arrive."""
        if self._ws is None:
            # Lazy-open on first call if prewarm was skipped or failed.
            if self._client is None:
                try:
                    from cartesia import AsyncCartesia

                    self._client = AsyncCartesia(api_key=self._api_key)
                except ImportError:
                    return
            try:
                self._ws = await self._client.tts.websocket()
                await self._ws.connect()
            except Exception as exc:  # pragma: no cover
                logger.error("VoiceAgent/TTS: websocket open failed: %s", exc)
                return

        try:
            async for chunk in await self._ws.send(
                model_id=_MODEL_ID,
                transcript=text,
                voice={"id": self._voice_id, "mode": "id"},
                output_format=_OUTPUT_FORMAT,
                generation_config=_GENERATION_CONFIG,
                stream=True,
            ):
                if isinstance(chunk, (bytes, bytearray)):
                    if chunk:
                        yield bytes(chunk)
                elif isinstance(chunk, dict):
                    audio = chunk.get("audio")
                    if audio:
                        yield audio
                else:
                    audio = getattr(chunk, "audio", None)
                    if audio:
                        yield audio
        except Exception as exc:  # pragma: no cover
            logger.error("VoiceAgent/TTS: synthesis error: %s", exc)

    async def close(self) -> None:
        if self._ws is not None:
            try:
                await self._ws.close()
            except Exception:  # pragma: no cover
                pass
            self._ws = None
        if self._client is not None:
            try:
                await self._client.close()
            except Exception:  # pragma: no cover
                pass
            self._client = None
