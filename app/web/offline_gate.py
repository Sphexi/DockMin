"""Middleware that applies the offline gate, and the answer a refused request gets."""

from typing import Final

from fastapi import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

from app.auth.bearer import is_api_path
from app.logging import get_logger
from app.runtime import attached_runtime
from app.services.restore_gate import OFFLINE_MESSAGE, RestoreGate, admits
from app.web.navigation import no_store
from app.web.templating import is_htmx_request, render_page, render_partial

logger = get_logger(__name__)

_RETRY_AFTER: Final = {"engaged": "30", "swapping": "5", "failed": "30"}
_CLOSE_TRY_AGAIN_LATER: Final = 1013


def _message(gate: RestoreGate) -> str:
    return gate.banner_message or OFFLINE_MESSAGE


def _refusal(request: Request, gate: RestoreGate) -> Response:
    message = _message(gate)
    headers = {"Retry-After": _RETRY_AFTER.get(gate.phase, "30")}
    paths = list(gate.failed_paths)
    if is_api_path(request):
        error = {"status": 503, "message": message}
        return no_store(JSONResponse({"error": error}, status_code=503, headers=headers))
    try:
        if is_htmx_request(request):
            return no_store(
                render_partial(
                    request,
                    "offline_notice",
                    message=message,
                    detail="\n".join(paths) or None,
                    status_code=503,
                    headers=headers,
                )
            )
        context = {"message": message, "phase": gate.phase, "purpose": gate.purpose, "paths": paths}
        return no_store(
            render_page(request, "restore/offline.html", context, status_code=503, headers=headers)
        )
    except Exception as error:
        logger.error(
            "offline_page_render_failed", extra={"error": type(error).__name__}, exc_info=error
        )
        return no_store(PlainTextResponse(message, status_code=503, headers=headers))


class RestoreGateMiddleware:
    """Pure ASGI middleware that applies the gate to HTTP and WebSocket scopes before routing."""

    def __init__(self, app: ASGIApp, *, gate: RestoreGate | None = None) -> None:
        self.app = app
        self._gate = gate

    def _gate_of(self, scope: Scope) -> RestoreGate | None:
        if self._gate is not None:
            return self._gate
        runtime = attached_runtime(scope.get("app"))
        return None if runtime is None else runtime.restore_gate

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Pass the request on, or answer it with the offline refusal."""
        kind = scope["type"]
        gate = self._gate_of(scope)
        if gate is None or kind not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        websocket = kind == "websocket"
        method = "GET" if websocket else scope["method"]
        path = scope["path"]
        if not admits(gate.phase, method, path, websocket=websocket, purpose=gate.purpose):
            if websocket:
                await receive()
                await send({"type": "websocket.close", "code": _CLOSE_TRY_AGAIN_LATER})
                return
            response = _refusal(Request(scope, receive), gate)
            await response(scope, receive, send)
            return
        if websocket:
            await self.app(scope, receive, send)
            return
        gate.enter()
        try:
            await self.app(scope, receive, send)
        finally:
            gate.leave()
