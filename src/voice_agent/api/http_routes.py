"""HTTP routes — health check and Google OAuth flow."""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse

from voice_agent.config import settings

logger = logging.getLogger(__name__)

router = APIRouter()

SCOPES = ["https://www.googleapis.com/auth/calendar"]


@router.get("/health")
async def health() -> dict:
    """Liveness probe used by the browser and orchestrator."""
    return {"status": "ok", "model": settings.langchain_model}


@router.get("/auth/google", response_model=None)
async def auth_google(request: Request) -> RedirectResponse | JSONResponse:
    """Kick off Google OAuth consent. Redirects the browser to Google."""
    try:
        from google_auth_oauthlib.flow import Flow
    except ImportError as exc:  # pragma: no cover
        return JSONResponse(
            {"error": f"google-auth-oauthlib not installed: {exc}"}, status_code=500
        )

    credentials_path = Path(settings.google_credentials_path)
    if not credentials_path.exists():
        return JSONResponse(
            {
                "error": (
                    f"Google OAuth credentials not found at {credentials_path}. "
                    "Download from Google Cloud Console and place in credentials/."
                )
            },
            status_code=500,
        )

    redirect_uri = str(request.url_for("auth_callback"))
    flow = Flow.from_client_secrets_file(
        str(credentials_path),
        scopes=SCOPES,
        redirect_uri=redirect_uri,
    )
    auth_url, _state = flow.authorization_url(
        access_type="offline", include_granted_scopes="true", prompt="consent"
    )
    return RedirectResponse(auth_url)


@router.get("/auth/callback", name="auth_callback")
async def auth_callback(request: Request) -> JSONResponse:
    """OAuth redirect target. Exchanges the code for a refresh token."""
    try:
        from google_auth_oauthlib.flow import Flow
    except ImportError as exc:  # pragma: no cover
        return JSONResponse(
            {"error": f"google-auth-oauthlib not installed: {exc}"}, status_code=500
        )

    code = request.query_params.get("code")
    if not code:
        return JSONResponse({"error": "missing 'code' query parameter"}, status_code=400)

    credentials_path = Path(settings.google_credentials_path)
    redirect_uri = str(request.url_for("auth_callback"))
    flow = Flow.from_client_secrets_file(
        str(credentials_path), scopes=SCOPES, redirect_uri=redirect_uri
    )
    try:
        flow.fetch_token(code=code)
    except Exception as exc:  # pragma: no cover - network dependent
        logger.error("OAuth token exchange failed: %s", exc)
        return JSONResponse({"error": str(exc)}, status_code=500)

    token_path = Path(settings.google_token_path)
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(flow.credentials.to_json())
    logger.info("OAuth token stored at %s", token_path)
    return JSONResponse({"status": "authenticated"})
