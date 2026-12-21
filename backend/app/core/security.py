"""Password hashing, session tokens and CSRF protection.

Authentication uses an opaque random session token in an HttpOnly cookie (never readable
by JavaScript, never stored in localStorage). Only its SHA-256 hash is stored server-side,
so a leaked database does not leak usable sessions. Logout deletes the server session.

CSRF: double-submit cookie. A random `cc_csrf` cookie (readable by JS) must be echoed in
the `X-CSRF-Token` header on every state-changing request. Combined with SameSite=Lax this
blocks cross-site form posts and fetches.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import JSONResponse

from app.core.config import get_settings

SESSION_COOKIE = "cc_session"
CSRF_COOKIE = "cc_csrf"
CSRF_HEADER = "x-csrf-token"
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def set_session_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.session_hours * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(SESSION_COOKIE, path="/", secure=settings.cookie_secure, httponly=True, samesite="lax")


class CSRFMiddleware(BaseHTTPMiddleware):
    """Issue a CSRF cookie and verify the header on unsafe /api requests."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        cookie = request.cookies.get(CSRF_COOKIE)
        # Workers authenticate with a bearer token, never with cookies, so CSRF cannot apply.
        is_worker = request.url.path.startswith("/api/worker/")
        if request.method in UNSAFE_METHODS and request.url.path.startswith("/api/") and not is_worker:
            header = request.headers.get(CSRF_HEADER)
            if not cookie or not header or not hmac.compare_digest(cookie, header):
                return JSONResponse(
                    {"error": {"code": "csrf_failed", "message": "Token CSRF lipsă sau invalid. Reîncarcă pagina.", "details": None}},
                    status_code=403,
                )
        response = await call_next(request)
        if not cookie and not is_worker:
            settings = get_settings()
            response.set_cookie(
                CSRF_COOKIE,
                secrets.token_urlsafe(24),
                httponly=False,
                secure=settings.cookie_secure,
                samesite="lax",
                path="/",
            )
        return response


class BodySizeLimitMiddleware(BaseHTTPMiddleware):
    """Reject oversized bodies early based on Content-Length (uploads have their own limit)."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        settings = get_settings()
        length = request.headers.get("content-length")
        if length and length.isdigit():
            path = request.url.path
            if path == "/api/audio/analyze":
                limit = settings.max_upload_mb * 1024 * 1024 + 64 * 1024
            elif path.startswith("/api/worker/") and path.endswith("/complete"):
                limit = settings.max_worker_result_mb * 1024 * 1024
            else:
                limit = settings.max_json_body_kb * 1024
            if int(length) > limit:
                return JSONResponse(
                    {"error": {"code": "payload_too_large", "message": "Cererea este prea mare.", "details": None}},
                    status_code=413,
                )
        return await call_next(request)
