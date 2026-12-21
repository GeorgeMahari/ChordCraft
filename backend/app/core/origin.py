"""Only the ChordCraft proxy may talk to this server.

In the public setup the API runs on the owner's PC and is reachable at a Tailscale Funnel
address (*.ts.net). That address is public (it appears in certificate transparency logs) and
will be scanned. Visitors are meant to come through the Cloudflare Pages function, which adds a
secret header; requests without it are answered with a bare 404 before any routing, session
lookup or upload handling.

- No exception for "local" requests: Funnel delivers public traffic from 127.0.0.1 too, so the
  local analysis worker sends the secret like everyone else.
- The secret header is removed from the request before the application sees it, so no route,
  log line or error message can ever echo it back.
- The visitor's real IP (X-ChordCraft-Client-IP, set by the proxy) is trusted only together
  with a valid secret; it is what the rate limits count. Without the secret any client could
  claim any IP.

Pure ASGI (no BaseHTTPMiddleware): request bodies, such as 80 MB uploads, are streamed through
untouched.
"""

from __future__ import annotations

import hmac
import ipaddress
from typing import Any

from starlette.types import ASGIApp, Receive, Scope, Send

ORIGIN_HEADER = b"x-chordcraft-origin"
CLIENT_IP_HEADER = b"x-chordcraft-client-ip"


def _valid_ip(raw: bytes | None) -> str | None:
    if not raw:
        return None
    try:
        return str(ipaddress.ip_address(raw.decode("ascii").strip()))
    except (UnicodeDecodeError, ValueError):
        return None


class OriginGuardMiddleware:
    def __init__(self, app: ASGIApp, secret: str | None) -> None:
        self.app = app
        self.secret = secret.encode() if secret else None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        headers: list[tuple[bytes, bytes]] = scope["headers"]
        given = next((v for k, v in headers if k == ORIGIN_HEADER), None)
        client = scope.get("client")
        client_ip = client[0] if client else None
        if self.secret is not None:
            if given is None or not hmac.compare_digest(given, self.secret):
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 1008})
                else:
                    await _not_found(send)
                return
            client_ip = _valid_ip(next((v for k, v in headers if k == CLIENT_IP_HEADER), None)) or client_ip
        # Neither the secret nor an unverified client IP reaches the application.
        scope = {**scope, "headers": [(k, v) for k, v in headers if k not in (ORIGIN_HEADER, CLIENT_IP_HEADER)]}
        state: dict[str, Any] = scope.setdefault("state", {})
        state["client_ip"] = client_ip
        await self.app(scope, receive, send)


async def _not_found(send: Send) -> None:
    await send({"type": "http.response.start", "status": 404, "headers": [(b"content-type", b"text/plain"), (b"content-length", b"9")]})
    await send({"type": "http.response.body", "body": b"Not Found"})
