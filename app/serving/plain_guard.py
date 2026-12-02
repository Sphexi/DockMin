"""ASGI wrapper that refuses password-bearing paths on a plain-HTTP listener."""

from collections.abc import Collection
from typing import Final

from starlette.types import ASGIApp, Receive, Scope, Send

from app.logging import get_logger

SECURE_SCHEMES: Final = frozenset({"https", "wss"})
GUARDED_SCOPES: Final = frozenset({"http", "websocket"})

logger = get_logger(__name__)


class PlainSignInGuard:
    """Hand guarded paths that did not arrive over HTTPS to the redirect application."""

    def __init__(
        self, app: ASGIApp, redirect: ASGIApp, paths: Collection[str], *, log_refusals: bool = True
    ) -> None:
        self._log_refusals = log_refusals
        self._app = app
        self._redirect = redirect
        self._paths = frozenset(paths)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Refuse or pass one connection; the request body is never read here."""
        if scope["type"] in GUARDED_SCOPES and self._refused(scope):
            if self._log_refusals:
                logger.warning(
                    "plain_listener_sign_in_refused",
                    extra={"path": scope["path"], "method": scope.get("method", "WEBSOCKET")},
                )
            await self._redirect(scope, receive, send)
            return
        await self._app(scope, receive, send)

    def _refused(self, scope: Scope) -> bool:
        path: str = scope.get("path", "")
        guarded = path in self._paths or path.removesuffix("/") in self._paths
        return guarded and scope.get("scheme") not in SECURE_SCHEMES
