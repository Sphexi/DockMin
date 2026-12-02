"""Error bodies, the body cap and the refusals the JSON routes share."""

from collections.abc import Awaitable, Callable, Coroutine, Mapping
from dataclasses import asdict
from http import HTTPStatus
from typing import Any, Final

from fastapi import HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from starlette.types import Message, Receive

from app.auth.errors import ProductError, SelfProtected, ValidationFailed
from app.services.container_actions import BusyView
from app.services.object_inspector import EnvironmentUnavailable, ObjectTooLarge
from app.services.object_locks import ObjectBusy

MAX_BODY_BYTES: Final = 256 * 1024
SAFE_METHODS: Final = frozenset({"GET", "HEAD", "OPTIONS"})

type Handler = Callable[[Request], Coroutine[Any, Any, Response]]
type Refusal = tuple[int, str, dict[str, object]]
type DescribeBusy = Callable[[ObjectBusy], BusyView]


def problem(status: int, message: str, **extra: object) -> JSONResponse:
    """Return the error body of a status, with the keys that apply."""
    body = {"error": {"status": status, "message": message, **extra}}
    return JSONResponse(body, status_code=status)


def rejection(error: ValidationFailed) -> JSONResponse:
    """Answer 400 for a refused query parameter."""
    fields = [{"loc": ["query", name], "msg": text} for name, text in error.fields.items()]
    return problem(HTTPStatus.BAD_REQUEST, HTTPStatus.BAD_REQUEST.phrase, fields=fields)


def _capped(receive: Receive) -> Receive:
    received = 0

    async def limited() -> Message:
        nonlocal received
        message = await receive()
        if message["type"] == "http.request":
            received += len(message.get("body", b""))
            if received > MAX_BODY_BYTES:
                raise HTTPException(status_code=HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        return message

    return limited


class BodyCappedRoute(APIRoute):
    """Refuses a body over the cap while it is read, and answers query errors the services raise."""

    def get_route_handler(self) -> Handler:
        handle = super().get_route_handler()

        async def guarded(request: Request) -> Response:
            if request.method not in SAFE_METHODS:
                declared = request.headers.get("content-length", "")
                if declared.isascii() and declared.isdigit() and int(declared) > MAX_BODY_BYTES:
                    raise HTTPException(status_code=HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
                request = Request(request.scope, _capped(request.receive))
            try:
                return await handle(request)
            except ValidationFailed as error:
                return rejection(error)

        return guarded


def common_refusal(error: ProductError, describe_busy: DescribeBusy) -> Refusal | None:
    """Map the refusals every host-backed route can raise; None for any other error."""
    match error:
        case ObjectBusy():
            holder = asdict(describe_busy(error))
            return HTTPStatus.CONFLICT, str(error), {"reason": "object_busy", "holder": holder}
        case SelfProtected():
            return HTTPStatus.CONFLICT, str(error), {"reason": error.reason}
        case EnvironmentUnavailable():
            return HTTPStatus.SERVICE_UNAVAILABLE, str(error), {"reason": error.kind}
        case ObjectTooLarge():
            return HTTPStatus.SERVICE_UNAVAILABLE, str(error), {}
        case _:
            return None


async def attempt[T](
    call: Callable[[], Awaitable[T]],
    refuse: Callable[[ProductError], Awaitable[Refusal | None]],
    extra: Callable[[], Mapping[str, object]] | None = None,
) -> T | JSONResponse:
    """Run a service call and answer the refusals `refuse` maps; any other error propagates.

    `extra` is read after a refusal and its keys are added to the body of the answer.
    """
    try:
        return await call()
    except ProductError as error:
        refusal = await refuse(error)
        if refusal is None:
            raise
        status, message, fields = refusal
        return problem(status, message, **{**fields, **(extra() if extra else {})})
