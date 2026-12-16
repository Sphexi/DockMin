"""Refusal of malformed Host headers in front of the application."""

from typing import Any

import pytest
from fastapi import FastAPI
from starlette.responses import PlainTextResponse
from starlette.types import Message, Receive, Scope, Send

from app.paths import HEALTH_PATH, READY_PATH
from app.web.host_check import HostHeaderMiddleware
from tests.serving.asgi import call, http_scope

OK = 200
BAD_REQUEST = 400
POLICY_VIOLATION = 1008


async def served(scope: Scope, receive: Receive, send: Send) -> None:
    await PlainTextResponse("served")(scope, receive, send)


@pytest.mark.parametrize(
    ("scope", "status"),
    [
        pytest.param({"host": "dockmin.example.test:8443"}, OK, id="name"),
        pytest.param({"host": "my_stack_dockmin_1:8000"}, OK, id="container-name"),
        pytest.param({"host": "x/api"}, BAD_REQUEST, id="malformed"),
        pytest.param({"host": "x/api", "path": HEALTH_PATH}, BAD_REQUEST, id="malformed-on-probe"),
        pytest.param({"host": None}, BAD_REQUEST, id="missing"),
        pytest.param({"host": ""}, BAD_REQUEST, id="empty"),
        pytest.param({"host": None, "path": HEALTH_PATH}, OK, id="missing-on-liveness"),
        pytest.param({"host": "", "path": READY_PATH}, OK, id="empty-on-readiness"),
        pytest.param(
            {"host": "a", "extra_headers": ((b"host", b"a"),)}, BAD_REQUEST, id="sent-twice"
        ),
        pytest.param(
            {"host": "", "extra_headers": ((b"host", b""),), "path": HEALTH_PATH},
            BAD_REQUEST,
            id="sent-twice-on-probe",
        ),
    ],
)
async def test_only_one_well_formed_host_is_served(scope: dict[str, Any], status: int) -> None:
    answer = await call(HostHeaderMiddleware(served), http_scope(**scope))

    assert answer.status == status


async def test_a_websocket_handshake_with_a_malformed_host_is_closed_before_it_is_accepted() -> (
    None
):
    sent: list[Message] = []

    async def receive() -> Message:
        return {"type": "websocket.connect"}

    async def send(message: Message) -> None:
        sent.append(message)

    scope = {"type": "websocket", "path": "/ws", "headers": [(b"host", b"x/api")]}
    await HostHeaderMiddleware(served)(scope, receive, send)

    assert sent == [{"type": "websocket.close", "code": POLICY_VIOLATION}]


async def test_the_application_refuses_a_path_in_the_host_with_the_error_of_its_surface(
    started_app: FastAPI,
) -> None:
    page = await call(started_app, http_scope(path="/account/tokens", host="x/api"))
    api = await call(started_app, http_scope(path="/api/v1/whoami", host="x/api/health?"))

    assert (page.status, api.status) == (BAD_REQUEST, BAD_REQUEST)
    assert page.headers["content-type"].startswith("text/html")
    assert api.headers["content-type"] == "application/json"
    assert page.headers["x-content-type-options"] == "nosniff"
