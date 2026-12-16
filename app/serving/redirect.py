"""ASGI application for the plain listener in redirect mode."""

import re
from collections.abc import Sequence
from typing import Final
from urllib.parse import urlsplit

from starlette.types import ASGIApp, Receive, Scope, Send

from app.host_header import host_values, parse_host
from app.web.security_headers import SecurityHeadersMiddleware

REDIRECT_METHODS: Final = frozenset({"GET", "HEAD"})
DEFAULT_HTTPS_PORT: Final = 443
WEBSOCKET_POLICY_VIOLATION: Final = 1008
REDIRECT_LISTENER: Final = "redirect"

_TARGET = re.compile(rb"[\x21-\x7e\x80-\xff]*")


class HttpsRedirectApp:
    """Answer GET and HEAD with a 308 to HTTPS and refuse everything else."""

    def __init__(self, *, public_port: int, trusted_origins: Sequence[str]) -> None:
        self._public_port = public_port
        self._allowed_hosts = frozenset(
            host
            for origin in trusted_origins
            if (parts := urlsplit(origin)).scheme == "https" and (host := parts.hostname)
        )
        self._app: ASGIApp = SecurityHeadersMiddleware(self._handle)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Serve one connection through the security headers."""
        await self._app(scope, receive, send)

    async def _handle(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            await receive()
            await send({"type": "websocket.close", "code": WEBSOCKET_POLICY_VIOLATION})
        elif scope["type"] == "http":
            await self._respond(scope, send)

    async def _respond(self, scope: Scope, send: Send) -> None:
        if scope["method"] not in REDIRECT_METHODS:
            await _refuse(send, b"Use HTTPS\n")
            return
        location = self._location(scope)
        if location is None:
            await _refuse(send, b"Invalid request\n")
            return
        await send(
            {
                "type": "http.response.start",
                "status": 308,
                "headers": [
                    (b"location", location),
                    (b"cache-control", b"no-store"),
                    (b"content-length", b"0"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": b""})

    def _location(self, scope: Scope) -> bytes | None:
        host = self._host(scope)
        target: bytes = scope.get("raw_path") or scope["path"].encode("utf-8")
        query: bytes = scope.get("query_string", b"")
        if (
            host is None
            or not target.startswith(b"/")
            or not _TARGET.fullmatch(target)
            or not _TARGET.fullmatch(query)
        ):
            return None
        authority = (
            host if self._public_port == DEFAULT_HTTPS_PORT else f"{host}:{self._public_port}"
        )
        location = b"https://" + authority.encode("ascii") + target
        return location + b"?" + query if query else location

    def _host(self, scope: Scope) -> str | None:
        values = host_values(scope["headers"])
        host = parse_host(values[0]) if len(values) == 1 else None
        if host is None:
            return None
        bare = host.removeprefix("[").removesuffix("]").rstrip(".").lower()
        if self._allowed_hosts and bare not in self._allowed_hosts:
            return None
        return host.lower()


async def _refuse(send: Send, body: bytes) -> None:
    await send(
        {
            "type": "http.response.start",
            "status": 400,
            "headers": [
                (b"content-type", b"text/plain; charset=utf-8"),
                (b"content-length", str(len(body)).encode("ascii")),
                (b"cache-control", b"no-store"),
                (b"connection", b"close"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})
