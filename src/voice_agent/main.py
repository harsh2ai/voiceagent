"""FastAPI application entry point.

Exposes:
  * GET /              → redirect to /static/index.html
  * GET /health        → liveness check
  * GET /auth/google   → Google OAuth start
  * GET /auth/callback → Google OAuth callback
  * WS  /ws/{session}  → per-session voice pipeline
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from voice_agent.api import http_routes, ws_handler
from voice_agent.master_agent import MasterAgent

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


# The ws_handler reads this module-level name on each connect, so it MUST be
# created before the app starts accepting requests.
master_agent = MasterAgent()

STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logger.info("Voice Agent starting up")
    try:
        await master_agent.initialize()
    except Exception:  # pragma: no cover
        logger.exception("MasterAgent initialize failed — continuing with degraded state")
    try:
        yield
    finally:
        logger.info("Voice Agent shutting down")
        await master_agent.shutdown()


app = FastAPI(title="Smart Scheduler Voice Agent", lifespan=lifespan)

app.include_router(http_routes.router)
app.include_router(ws_handler.router)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def index() -> RedirectResponse:
    return RedirectResponse(url="/static/index.html")
