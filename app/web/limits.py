"""Request limits applied in front of routing: body size, requests in flight, and send idle time."""

import asyncio
import sys
import time
from collections.abc import Awaitable, Callable, Mapping
from http import HTTPStatus
from typing import Final, Protocol

from fastapi import HTTPException, Request
from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.db.repositories.stack_build_context import MAX_CONTEXT_UPLOAD_BYTES
from app.logging import LOG_INTERVAL_SECONDS, get_logger
from app.paths import HEALTH_PATH
from app.services.stack_import_archive import MAX_UPLOAD_BYTES as MAX_STACK_UPLOAD_BYTES
from app.services.volume_import_archive import MAX_UPLOAD_BYTES as MAX_VOLUME_UPLOAD_BYTES
from app.web.admission import SLOT_KEY, Admissions, Slot, is_anonymous
from app.web.csrf import (
    STREAMED_UPLOAD_ROUTES,
    is_container_import_upload,
    is_context_upload,
    is_stack_import_upload,
    is_volume_import_upload,
)

MAX_BODY_BYTES: Final = 256 * 1024
CONTEXT_UPLOAD_BODY_BYTES: Final = MAX_CONTEXT_UPLOAD_BYTES + 64 * 1024
BODY_MESSAGE_SECONDS: Final = 15.0
BODY_TOTAL_SECONDS: Final = 30.0
ANONYMOUS_MESSAGE_SECONDS: Final = 5.0
ANONYMOUS_TOTAL_SECONDS: Final = 10.0
CONTEXT_UPLOAD_TOTAL_SECONDS: Final = 300.0
VOLUME_IMPORT_BODY_BYTES: Final = MAX_VOLUME_UPLOAD_BYTES + 64 * 1024
VOLUME_IMPORT_TOTAL_SECONDS: Final = 3600.0
STACK_IMPORT_BODY_BYTES: Final = MAX_STACK_UPLOAD_BYTES + 64 * 1024
STACK_IMPORT_TOTAL_SECONDS: Final = 3600.0
CONTAINER_IMPORT_BODY_BYTES: Final = MAX_STACK_UPLOAD_BYTES + 64 * 1024
CONTAINER_IMPORT_TOTAL_SECONDS: Final = 3600.0
SEND_IDLE_SECONDS: Final = 60.0
# One request in this many is kept for callers that are signed in.
RESERVE_DIVISOR: Final = 4
CREDENTIAL_CHECKS_AT_ONCE: Final = 8
CREDENTIAL_CHECK_SECONDS: Final = 2.0
# One address may hold one in this many of the places open to everyone, and at least the minimum.
ADDRESS_DIVISOR: Final = 8
ADDRESS_MINIMUM: Final = 8
CLOSE_TRY_AGAIN_LATER: Final = 1013
CLOSE_CONNECTION: Final = {"Connection": "close"}

logger = get_logger(__name__)


class ErrorResponder(Protocol):
    """Builds the error response for a path: an HTML page, a fragment or a JSON error."""

    def __call__(
        self, request: Request, status_code: int, headers: Mapping[str, str] | None = None
    ) -> Response: ...


def plain_error(
    request: Request, status_code: int, headers: Mapping[str, str] | None = None
) -> Response:
    """Answer with the status phrase as plain text."""
    return PlainTextResponse(HTTPStatus(status_code).phrase, status_code, headers)


async def refuse_request(
    respond: ErrorResponder,
    scope: Scope,
    receive: Receive,
    send: Send,
    status_code: int,
    headers: Mapping[str, str] | None = None,
) -> None:
    """Send the error response, as plain text when it cannot be rendered."""
    try:
        response = respond(Request(scope, receive), status_code, headers)
    except Exception as error:
        logger.error(
            "limit_response_render_failed", extra={"error": type(error).__name__}, exc_info=error
        )
        response = plain_error(Request(scope, receive), status_code, headers)
    await response(scope, receive, send)


class BodySizeLimitMiddleware:
    """Refuse a request whose body passes the cap or arrives too slowly.

    A declared length over the cap is answered 413 without reading anything. Otherwise the count
    is taken from the receive channel, which covers chunked bodies that declare no length, and
    the read stops at the first message that passes the cap. A body that stalls between messages
    or takes too long overall is answered 408 and the connection is closed. Once a response has
    started the same conditions end the request as a disconnect. It must sit below every reader of
    the body, so the framework's form parsing is bounded too.

    A request marked as carrying no credential has the anonymous deadlines on every route.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        max_bytes: int = MAX_BODY_BYTES,
        message_seconds: float = BODY_MESSAGE_SECONDS,
        total_seconds: float = BODY_TOTAL_SECONDS,
        respond: ErrorResponder = plain_error,
        upload_max_bytes: int = CONTEXT_UPLOAD_BODY_BYTES,
        upload_total_seconds: float = CONTEXT_UPLOAD_TOTAL_SECONDS,
        volume_import_max_bytes: int = VOLUME_IMPORT_BODY_BYTES,
        volume_import_total_seconds: float = VOLUME_IMPORT_TOTAL_SECONDS,
        stack_import_max_bytes: int = STACK_IMPORT_BODY_BYTES,
        stack_import_total_seconds: float = STACK_IMPORT_TOTAL_SECONDS,
        container_import_max_bytes: int = CONTAINER_IMPORT_BODY_BYTES,
        container_import_total_seconds: float = CONTAINER_IMPORT_TOTAL_SECONDS,
        anonymous_message_seconds: float = ANONYMOUS_MESSAGE_SECONDS,
        anonymous_total_seconds: float = ANONYMOUS_TOTAL_SECONDS,
    ) -> None:
        self.app = app
        self._max_bytes = max_bytes
        self._message_seconds = message_seconds
        self._total_seconds = total_seconds
        self._respond = respond
        self._upload_max_bytes = upload_max_bytes
        self._upload_total_seconds = upload_total_seconds
        self._volume_import_max_bytes = volume_import_max_bytes
        self._volume_import_total_seconds = volume_import_total_seconds
        self._stack_import_max_bytes = stack_import_max_bytes
        self._stack_import_total_seconds = stack_import_total_seconds
        self._container_import_max_bytes = container_import_max_bytes
        self._container_import_total_seconds = container_import_total_seconds
        self._anonymous_message_seconds = anonymous_message_seconds
        self._anonymous_total_seconds = anonymous_total_seconds

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Pass the request on with a bounded receive channel, or refuse it."""
        anonymous = is_anonymous(scope)
        streamed = (
            scope["type"] == "http" and (scope["method"], scope["path"]) in STREAMED_UPLOAD_ROUTES
        )
        if scope["type"] != "http" or (streamed and not anonymous):
            await self.app(scope, receive, send)
            return
        max_bytes, total_seconds = self._max_bytes, self._total_seconds
        message_seconds = self._message_seconds
        if streamed:
            max_bytes = sys.maxsize
        elif is_context_upload(scope["method"], scope["path"]):
            max_bytes, total_seconds = self._upload_max_bytes, self._upload_total_seconds
        elif is_volume_import_upload(scope["method"], scope["path"]):
            max_bytes = self._volume_import_max_bytes
            total_seconds = self._volume_import_total_seconds
        elif is_stack_import_upload(scope["method"], scope["path"]):
            max_bytes = self._stack_import_max_bytes
            total_seconds = self._stack_import_total_seconds
        elif is_container_import_upload(scope["method"], scope["path"]):
            max_bytes = self._container_import_max_bytes
            total_seconds = self._container_import_total_seconds
        if anonymous:
            message_seconds = min(message_seconds, self._anonymous_message_seconds)
            total_seconds = min(total_seconds, self._anonymous_total_seconds)
        declared = Headers(scope=scope).get("content-length", "")
        if declared.isdigit() and int(declared) > max_bytes:
            await refuse_request(
                self._respond, scope, receive, send, HTTPStatus.REQUEST_ENTITY_TOO_LARGE
            )
            return
        received = 0
        complete = False
        responding = False
        deadline: float | None = None

        def refuse(status_code: HTTPStatus) -> Message:
            if responding:
                return {"type": "http.disconnect"}
            headers = CLOSE_CONNECTION if status_code == HTTPStatus.REQUEST_TIMEOUT else None
            raise HTTPException(status_code=status_code, headers=headers)

        async def limited() -> Message:
            nonlocal received, complete, deadline
            if complete:
                return await receive()
            now = asyncio.get_running_loop().time()
            if deadline is None:
                deadline = now + total_seconds
            try:
                async with asyncio.timeout(min(message_seconds, max(0.0, deadline - now))):
                    message = await receive()
            except TimeoutError:
                return refuse(HTTPStatus.REQUEST_TIMEOUT)
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                complete = not message.get("more_body", False)
                if received > max_bytes:
                    return refuse(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            else:
                complete = True
            return message

        async def tracked(message: Message) -> None:
            nonlocal responding
            if message["type"] == "http.response.start":
                responding = True
            await send(message)

        await self.app(scope, limited, tracked)


class ConcurrencyLimitMiddleware:
    """Refuse HTTP requests and WebSocket handshakes beyond a fixed number in flight.

    A request counts until its response, or its socket, is finished, so streams hold a place for
    as long as they are open. The liveness endpoint is neither counted nor refused.

    A quarter of the places is kept for signed-in callers. A request starts among the others, and
    leaves them once its principal is resolved. When the others are taken, `is_signed_in` decides
    whether a request may have one of the kept places. `address_of` names the address whose share
    of the others is bounded, or None where addresses are not one client's.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        limit: int,
        is_signed_in: Callable[[Scope], Awaitable[bool]] | None = None,
        address_of: Callable[[Scope], str | None] = lambda scope: None,
        respond: ErrorResponder = plain_error,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.app = app
        self._limit = limit
        self._open_limit = limit - limit // RESERVE_DIVISOR
        self._address_limit = max(ADDRESS_MINIMUM, self._open_limit // ADDRESS_DIVISOR)
        self._is_signed_in = is_signed_in
        self._address_of = address_of
        self._checks = asyncio.Semaphore(CREDENTIAL_CHECKS_AT_ONCE)
        self._respond = respond
        self._clock = clock
        self._admissions = Admissions()
        self._logged_at: float | None = None

    @property
    def active(self) -> int:
        """Return how many counted requests are in flight."""
        return self._admissions.active

    @property
    def open(self) -> int:
        """Return how many of them have not been shown to come from a signed-in caller."""
        return self._admissions.open

    async def _admit(self, scope: Scope) -> Slot | None:
        if self.active >= self._limit:
            return None
        address = self._address_of(scope)
        held = 0 if address is None else self._admissions.open_by_address[address]
        if self.open < self._open_limit and held < self._address_limit:
            return self._admissions.admit(signed_in=False, address=address)
        if self._is_signed_in is None:
            return None
        try:
            async with asyncio.timeout(CREDENTIAL_CHECK_SECONDS), self._checks:
                signed_in = await self._is_signed_in(scope)
        except TimeoutError:
            return None
        if not signed_in or self.active >= self._limit:
            return None
        return self._admissions.admit(signed_in=True)

    def _note_refusal(self) -> None:
        now = self._clock()
        if self._logged_at is not None and now - self._logged_at < LOG_INTERVAL_SECONDS:
            return
        self._logged_at = now
        logger.warning("concurrency_limit_reached", extra={"limit": self._limit})

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Count the request, or refuse it when the limit is reached."""
        kind = scope["type"]
        if kind not in ("http", "websocket") or scope["path"] == HEALTH_PATH:
            await self.app(scope, receive, send)
            return
        slot = await self._admit(scope)
        if slot is None:
            self._note_refusal()
            if kind == "websocket":
                await receive()
                await send({"type": "websocket.close", "code": CLOSE_TRY_AGAIN_LATER})
                return
            await refuse_request(
                self._respond,
                scope,
                receive,
                send,
                HTTPStatus.SERVICE_UNAVAILABLE,
                {"Retry-After": "1"},
            )
            return
        scope.setdefault("state", {})[SLOT_KEY] = slot
        try:
            await self.app(scope, receive, send)
        finally:
            slot.release()


class SendIdleTimeoutMiddleware:
    """Stop serving a response whose client has not accepted a body chunk within the bound.

    The inner application is cancelled so the response's cleanup runs, and the middleware returns
    without completing the response, which makes the server close the connection.
    """

    def __init__(self, app: ASGIApp, *, seconds: float = SEND_IDLE_SECONDS) -> None:
        self.app = app
        self._seconds = seconds

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Run the application with a guarded send channel."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        stalled = asyncio.Event()
        sent = 0

        async def guarded(message: Message) -> None:
            nonlocal sent
            if message["type"] != "http.response.body":
                await send(message)
                return
            try:
                async with asyncio.timeout(self._seconds):
                    await send(message)
            except TimeoutError:
                stalled.set()
                await asyncio.Event().wait()
            sent += len(message.get("body", b""))

        inner: asyncio.Task[None] = asyncio.ensure_future(self.app(scope, receive, guarded))
        watcher = asyncio.create_task(stalled.wait())
        try:
            await asyncio.wait({inner, watcher}, return_when=asyncio.FIRST_COMPLETED)
            if not stalled.is_set():
                inner.result()
                return
        finally:
            watcher.cancel()
            inner.cancel()
            for outcome in await asyncio.gather(inner, watcher, return_exceptions=True):
                if isinstance(outcome, Exception):
                    logger.warning(
                        "response_cleanup_failed",
                        extra={"error": type(outcome).__name__},
                        exc_info=outcome,
                    )
        route = scope.get("route")
        logger.warning(
            "response_send_stalled",
            extra={"path": getattr(route, "path", "unmatched"), "bytes_sent": sent},
        )
