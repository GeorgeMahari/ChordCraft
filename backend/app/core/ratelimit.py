"""Minimal in-memory sliding-window rate limiter (adequate for a single-process local app).

For a multi-process deployment, replace with a shared store (e.g. Redis).
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import Request

from app.core.errors import AppError


class RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()
        self.enabled = True

    def check(self, key: str, limit: int, window_seconds: float) -> None:
        if not self.enabled:
            return
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > window_seconds:
                hits.popleft()
            if len(hits) >= limit:
                retry = int(window_seconds - (now - hits[0])) + 1
                raise AppError(429, "rate_limited", f"Prea multe cereri. Încearcă din nou în {retry} secunde.")
            hits.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()


def client_ip(request: Request) -> str:
    """The visitor's IP: the one the trusted proxy reported (core/origin.py), else the socket's."""
    trusted = getattr(request.state, "client_ip", None)
    if trusted:
        return str(trusted)
    return request.client.host if request.client else "unknown"


def rate_limit(scope: str, limit: int, window_seconds: float):  # type: ignore[no-untyped-def]
    """FastAPI dependency factory limiting requests per client IP for a scope."""

    def dependency(request: Request) -> None:
        limiter.check(f"{scope}:{client_ip(request)}", limit, window_seconds)

    return dependency
