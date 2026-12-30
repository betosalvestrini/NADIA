"""Optional Bearer-token authentication guard for non-loopback gateway binds."""

from __future__ import annotations

import hmac
import ipaddress
import os
import secrets
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse

from nadia.state_io import atomic_write_json, read_json_file, resolve_state_dir

_AUTH_COOKIE_NAME = "nadia_auth"
_EXEMPT_EXACT_PATHS = {"/", "/ui", "/health"}


def is_loopback_host(host: str) -> bool:
    """Return True when `host` strictly binds to a local loopback address."""
    clean = str(host or "").strip().strip("[]").lower()
    if clean in {"", "localhost", "127.0.0.1", "::1"}:
        return True
    try:
        return ipaddress.ip_address(clean).is_loopback
    except ValueError:
        return False


def load_or_create_gateway_token(state_dir: Path | None = None) -> str:
    """Return `NADIA_API_KEY` env override, else a persisted 0600 random gateway token."""
    env_tok = os.environ.get("NADIA_API_KEY", "").strip()
    if env_tok:
        return env_tok
    auth_file = resolve_state_dir(state_dir) / "gateway_auth.json"
    existing = read_json_file(auth_file, {})
    if isinstance(existing, dict):
        tok = str(existing.get("token") or "").strip()
        if len(tok) >= 16:
            return tok
    token = secrets.token_urlsafe(32)
    atomic_write_json(auth_file, {"token": token}, chmod_0600=True)
    return token


def _extract_request_token(request: Request) -> str:
    auth_hdr = request.headers.get("authorization") or ""
    if auth_hdr.lower().startswith("bearer "):
        return auth_hdr[7:].strip()
    x_tok = (request.headers.get("x-nadia-token") or "").strip()
    if x_tok:
        return x_tok
    return (request.cookies.get(_AUTH_COOKIE_NAME) or "").strip()


def install_gateway_auth_middleware(app: FastAPI, token: str) -> None:
    """Protect `/v1/*` and `/nadia/*` API routes with constant-time Bearer token checks."""
    expected = token.strip()
    if not expected:
        return

    @app.middleware("http")
    async def _nadia_auth_guard(request: Request, call_next: Any) -> Any:
        path = request.url.path
        if path == "/ui":
            q_tok = (request.query_params.get("token") or "").strip()
            if q_tok and hmac.compare_digest(q_tok, expected):
                resp = RedirectResponse(url="/ui", status_code=302)
                resp.set_cookie(
                    _AUTH_COOKIE_NAME,
                    expected,
                    httponly=True,
                    samesite="strict",
                    path="/",
                )
                return resp
        if path in _EXEMPT_EXACT_PATHS or path.startswith("/ui/static/"):
            return await call_next(request)
        if request.method == "OPTIONS":
            return await call_next(request)

        provided = _extract_request_token(request)
        if not provided or not hmac.compare_digest(provided, expected):
            return JSONResponse(
                status_code=401,
                content={
                    "detail": (
                        "Unauthorized: provide Authorization: Bearer <token> or X-NADIA-Token."
                    )
                },
            )
        return await call_next(request)
