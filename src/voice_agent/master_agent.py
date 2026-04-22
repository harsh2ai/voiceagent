"""MasterAgent — top-level bootstrapper.

Instantiated once at FastAPI startup. Owns the shared CalendarAgent and a
factory for per-session AgentExecutors so each WebSocket session has its own
conversation memory.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Callable

from voice_agent.agent.scheduler_agent import build_agent
from voice_agent.calendar.calendar_agent import CalendarAgent
from voice_agent.config import settings

if TYPE_CHECKING:
    from langchain_classic.agents import AgentExecutor

logger = logging.getLogger(__name__)


class MasterAgent:
    """Top-level orchestrator bound to the FastAPI app lifespan."""

    def __init__(self) -> None:
        self.calendar = CalendarAgent()
        self._agent_factory: Callable[[], "AgentExecutor"] | None = None
        self._ready = False

    # ---- lifecycle -----------------------------------------------------

    async def initialize(self) -> None:
        """Boot sequence. Called from FastAPI lifespan startup."""
        logger.info("MasterAgent: initializing")

        if settings.calendar_enabled:
            try:
                self.calendar.authenticate()
                logger.info("MasterAgent: Google Calendar authenticated")
            except Exception as exc:  # pragma: no cover - depends on local creds
                logger.warning(
                    "MasterAgent: Calendar auth skipped (%s). "
                    "Sessions will still start but calendar tools will error.",
                    exc,
                )
        else:
            logger.info("MasterAgent: Calendar disabled (CALENDAR_ENABLED=false)")

        self._agent_factory = lambda: build_agent(self.calendar)
        self._ready = True
        logger.info("MasterAgent: ready")

    async def shutdown(self) -> None:
        logger.info("MasterAgent: shutting down")
        self._ready = False

    # ---- per-session ---------------------------------------------------

    def create_session_agent(self) -> "AgentExecutor":
        """Build a fresh AgentExecutor with its own conversation memory."""
        if not self._ready or self._agent_factory is None:
            # Allow lazy init if somebody accesses this before lifespan ran.
            logger.warning("MasterAgent not initialized — building lazily")
            self._agent_factory = lambda: build_agent(self.calendar)
            self._ready = True
        return self._agent_factory()
