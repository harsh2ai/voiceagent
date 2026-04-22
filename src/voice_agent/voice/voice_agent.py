"""VoiceAgent orchestrator — owns VAD + STT + TTS."""

from __future__ import annotations

import asyncio
import logging
from typing import AsyncGenerator

from voice_agent.voice.stt import DeepgramSTT
from voice_agent.voice.tts import CartesiaTTS
from voice_agent.voice.vad import SileroVAD

logger = logging.getLogger(__name__)


class VoiceAgent:
    """One-per-session VAD + STT + TTS orchestrator."""

    def __init__(self) -> None:
        self.stt = DeepgramSTT()
        self.tts = CartesiaTTS()
        self.vad = SileroVAD()

    async def initialize(self) -> None:
        logger.info("VoiceAgent: initializing")
        # Load Silero model in a thread (torch.hub download ~1MB on first run).
        await asyncio.to_thread(self.vad.load)
        await asyncio.gather(
            self.stt.connect(),
            self.tts.prewarm(),
        )
        logger.info("VoiceAgent: ready")

    async def synthesize(self, text: str) -> AsyncGenerator[bytes, None]:
        async for chunk in self.tts.synthesize(text):
            yield chunk

    async def teardown(self) -> None:
        logger.info("VoiceAgent: tearing down")
        await asyncio.gather(
            self.stt.disconnect(),
            self.tts.close(),
            return_exceptions=True,
        )
