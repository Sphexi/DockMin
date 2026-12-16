"""Refusal of requests whose Host header is not a host with an optional port."""

from http import HTTPStatus
from typing import Final

from starlette.types import ASGIApp, Receive, Scope, Send

from app.host_header import host_values, parse_host
from app.paths import PROBE_PATHS
from app.web.limits import ErrorResponder, plain_error, refuse_request

CLOSE_POLICY_VIOLATION: Final = 1008


class HostHeaderMiddleware:
    """Answer 400 to a malformed, repeated or missing Host; a probe path may be called without."""

    def __init__(self, app: ASGIApp, *, respond: ErrorResponder = plain_error) -> None:
        self.app = app
        self._respond = respond

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Pass the request on, or refuse it."""
        if scope["type"] not in ("http", "websocket") or _acceptable(scope):
            await self.app(scope, receive, send)
        elif scope["type"] == "websocket":
            await receive()
            await send({"type": "websocket.close", "code": CLOSE_POLICY_VIOLATION})
        else:
            await refuse_request(self._respond, scope, receive, send, HTTPStatus.BAD_REQUEST)


def _acceptable(scope: Scope) -> bool:
    values = host_values(scope["headers"])
    if values in ([], [b""]):
        return scope["path"] in PROBE_PATHS
    return len(values) == 1 and parse_host(values[0], container_names=True) is not None
