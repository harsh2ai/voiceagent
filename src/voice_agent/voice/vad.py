"""Silero VAD with a production-grade state machine.

Design matches LiveKit Agents' Silero plugin:
  - Dual threshold (Schmitt trigger): higher to start recording (0.5),
    lower to stay recording (0.35). Prevents oscillation at speech edges.
  - Minimum speech confirmation (~96ms) before entering RECORDING.
    Kills click/keyboard/echo false positives.
  - Prefix padding: keep a circular buffer of pre-onset audio and prepend
    it to the utterance so STT never misses the first syllable.
  - Silence duration to end utterance: ~550ms (matches LiveKit).
"""

from __future__ import annotations

import logging
from collections import deque
from enum import Enum, auto

import numpy as np

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16_000
CHUNK_SAMPLES = 512          # 32ms per chunk @ 16kHz

# Schmitt trigger thresholds (LiveKit values)
ACTIVATION_THRESHOLD = 0.5   # prob must exceed this to start recording
DEACTIVATION_THRESHOLD = 0.35 # prob must drop below this to count as silence

# Must see this many consecutive above-threshold chunks before committing to RECORDING.
# ~96ms — filters out transient clicks, echo bursts, keyboard sounds.
MIN_SPEECH_CHUNKS = 3

# Chunks of silence required to end an utterance.  17 × 32ms ≈ 544ms (≈ LiveKit 550ms).
SILENCE_CHUNKS_LIMIT = 17

# Circular pre-speech buffer.  10 × 32ms = 320ms.  Prepended to utterance so
# STT always gets the consonant onset that VAD clipped.
PREFIX_CHUNKS = 10


class VADState(Enum):
    IDLE = auto()
    CONFIRMING = auto()   # seen some speech, waiting for MIN_SPEECH_CHUNKS
    RECORDING = auto()


class SileroVAD:
    def __init__(self) -> None:
        self._model = None
        self._state = VADState.IDLE
        self._buffer: list[bytes] = []          # current utterance
        self._pre_buffer: deque[bytes] = deque(maxlen=PREFIX_CHUNKS)
        self._speech_count = 0                  # consecutive above-threshold in CONFIRMING
        self._silence_count = 0                 # consecutive below-deactivation in RECORDING

    def load(self) -> None:
        import torch
        logger.info("VoiceAgent/VAD: loading Silero VAD model")
        model, _ = torch.hub.load(
            repo_or_dir="snakers4/silero-vad",
            model="silero_vad",
            force_reload=False,
            trust_repo=True,
        )
        self._model = model
        logger.info("VoiceAgent/VAD: model ready")

    def process_chunk(self, pcm_bytes: bytes) -> bytes | None:
        """Feed one 32ms PCM chunk; return accumulated audio bytes when utterance ends."""
        audio = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0

        import torch
        tensor = torch.from_numpy(audio)
        speech_prob: float = self._model(tensor, SAMPLE_RATE).item()

        if self._state == VADState.IDLE:
            self._pre_buffer.append(pcm_bytes)
            if speech_prob >= ACTIVATION_THRESHOLD:
                self._state = VADState.CONFIRMING
                self._speech_count = 1
            return None

        if self._state == VADState.CONFIRMING:
            self._pre_buffer.append(pcm_bytes)
            if speech_prob >= ACTIVATION_THRESHOLD:
                self._speech_count += 1
                if self._speech_count >= MIN_SPEECH_CHUNKS:
                    # Confirmed real speech — include prefix so STT gets onset
                    self._buffer = list(self._pre_buffer)
                    self._silence_count = 0
                    self._state = VADState.RECORDING
            else:
                # Below threshold — was probably a transient noise, go back to IDLE
                self._state = VADState.IDLE
                self._speech_count = 0
            return None

        # RECORDING
        self._buffer.append(pcm_bytes)
        if speech_prob >= DEACTIVATION_THRESHOLD:
            # Still voiced or trailing off — reset silence counter
            self._silence_count = 0
        else:
            self._silence_count += 1
            if self._silence_count >= SILENCE_CHUNKS_LIMIT:
                result = b"".join(self._buffer)
                self._buffer = []
                self._silence_count = 0
                self._speech_count = 0
                self._state = VADState.IDLE
                return result

        return None

    def reset(self) -> None:
        self._state = VADState.IDLE
        self._buffer = []
        self._silence_count = 0
        self._speech_count = 0
        # Keep pre_buffer — it's just recent ambient audio, harmless to keep
