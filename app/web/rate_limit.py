"""Per-address rate limit on requests of callers that are not signed in."""

import math
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from http import HTTPStatus
from typing import Final, Literal

from fastapi import HTTPException, WebSocketException
from starlette.requests import HTTPConnection
from starlette.types import ASGIApp, Receive, Scope, Send

from app.auth.credentials import carries_credential
from app.client_address import bucket_key
from app.config import Settings
from app.logging import LOG_INTERVAL_SECONDS, get_logger
from app.paths import FAVICON_PATH, PROBE_PATHS
from app.runtime import runtime_of
from app.web.admission import is_anonymous, mark_anonymous
from app.web.limits import ErrorResponder, plain_error, refuse_request

ANONYMOUS_BURST: Final = 60
ANONYMOUS_REFILL_PER_SECOND: Final = 1.0
MAX_TRACKED_ADDRESSES: Final = 10_000
STATIC_PREFIX: Final = "/static/"
CLOSE_POLICY_VIOLATION: Final = 1008

logger = get_logger(__name__)


@dataclass(slots=True)
class _Bucket:
    tokens: float
    updated: float


class AddressRateLimiter:
    """Token buckets per client address, bounded in number with the least recently used dropped."""

    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._buckets: OrderedDict[str, _Bucket] = OrderedDict()
        self._logged_at: float | None = None

    def take(self, address: str) -> float | None:
        """Take a token; return None when admitted, else the seconds until one is available."""
        now = self._clock()
        key = bucket_key(address)
        bucket = self._buckets.get(key)
        if bucket is None:
            bucket = _Bucket(float(ANONYMOUS_BURST), now)
            self._buckets[key] = bucket
            if len(self._buckets) > MAX_TRACKED_ADDRESSES:
                self._buckets.popitem(last=False)
        else:
            self._buckets.move_to_end(key)
            elapsed = max(0.0, now - bucket.updated)
            bucket.tokens = min(
                float(ANONYMOUS_BURST), bucket.tokens + elapsed * ANONYMOUS_REFILL_PER_SECOND
            )
            bucket.updated = now
        if bucket.tokens >= 1.0:
            bucket.tokens -= 1.0
            return None
        return (1.0 - bucket.tokens) / ANONYMOUS_REFILL_PER_SECOND

    def log_due(self) -> bool:
        """Report whether a refusal may be logged now; at most one is logged a minute."""
        now = self._clock()
        if self._logged_at is not None and now - self._logged_at < LOG_INTERVAL_SECONDS:
            return False
        self._logged_at = now
        return True


def unenforced_listener(settings: Settings) -> Literal["http", "https", "both"] | None:
    """Name the listener that serves the application without per-address limits, if any."""
    if settings.client_addresses_enforced:
        return None
    if not settings.tls_enabled:
        return "http"
    return "both" if settings.effective_http_mode == "serve" else "https"


def counted_address(scope: Scope) -> str | None:
    """Return the key of the peer address, or None when it may stand for many clients."""
    connection = HTTPConnection(scope)
    if not runtime_of(connection).settings.client_addresses_enforced:
        return None
    return bucket_key(connection.client.host) if connection.client else "unknown"


def _refusal(connection: HTTPConnection) -> int | None:
    """Spend a token; return the seconds to wait when the request is to be refused."""
    state = runtime_of(connection)
    limiter = state.rate_limiter
    wait = limiter.take(connection.client.host if connection.client else "unknown")
    if wait is None:
        return None
    enforced = state.settings.client_addresses_enforced
    if limiter.log_due():
        logger.warning("rate_limit_exceeded", extra={"enforced": enforced})
    return math.ceil(wait) if enforced else None


def _is_free(scope: Scope) -> bool:
    path: str = scope["path"]
    return scope["type"] == "http" and (
        path in PROBE_PATHS or path == FAVICON_PATH or path.startswith(STATIC_PREFIX)
    )


class AnonymousRequestMiddleware:
    """Spend a token for a request that carries no credential, before its body is read.

    A request that carries one is left to limit_anonymous, which knows whether it resolved.
    """

    def __init__(self, app: ASGIApp, *, respond: ErrorResponder = plain_error) -> None:
        self.app = app
        self._respond = respond

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Pass the request on, or refuse it when its address has no token left."""
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        connection = HTTPConnection(scope)
        if not carries_credential(connection):
            mark_anonymous(scope)
            wait = None if _is_free(scope) else _refusal(connection)
            if wait is not None:
                await self._refuse(scope, receive, send, wait)
                return
        await self.app(scope, receive, send)

    async def _refuse(self, scope: Scope, receive: Receive, send: Send, wait: int) -> None:
        if scope["type"] == "websocket":
            await receive()
            await send({"type": "websocket.close", "code": CLOSE_POLICY_VIOLATION})
            return
        headers = {"Retry-After": str(wait)}
        await refuse_request(
            self._respond, scope, receive, send, HTTPStatus.TOO_MANY_REQUESTS, headers
        )


async def limit_anonymous(connection: HTTPConnection) -> None:
    """Spend a token for a request whose credential resolved to no principal."""
    if (
        is_anonymous(connection.scope)
        or getattr(connection.state, "principal", None) is not None
        or _is_free(connection.scope)
    ):
        return
    wait = _refusal(connection)
    if wait is None:
        return
    if connection.scope["type"] == "websocket":
        raise WebSocketException(code=CLOSE_POLICY_VIOLATION)
    raise HTTPException(
        status_code=HTTPStatus.TOO_MANY_REQUESTS, headers={"Retry-After": str(wait)}
    )
