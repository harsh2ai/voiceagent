"""WebSocket endpoint — delegates to the Pipecat bot."""

from __future__ import annotations

import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from voice_agent.bot import run_pipecat_bot

logger = logging.getLogger(__name__)

router = APIRouter()


@router.websocket("/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str) -> None:
    await websocket.accept()
    try:
        await run_pipecat_bot(websocket, session_id)
    except WebSocketDisconnect:
        logger.info("WS disconnected: %s", session_id)
    except Exception:
        logger.exception("WS error: %s", session_id)
