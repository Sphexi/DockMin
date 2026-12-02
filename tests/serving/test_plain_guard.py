"""PlainSignInGuard: guarded paths on a non-HTTPS scope go to the redirect, all else to the app."""

import logging
from typing import Any

import pytest
from starlette.types import Message, Receive, Scope, Send

from app.serving.plain_guard import PlainSignInGuard
from app.serving.redirect import HttpsRedirectApp
from tests.serving.asgi import call, http_scope

GUARDED = ("/login", "/login/continue", "/setup", "/account", "/account/password")
HTTPS_PORT = 8443


class RecordingApp:
    def __init__(self) -> None:
        self.scopes: list[Scope] = []

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        self.scopes.append(scope)
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})


@pytest.fixture
def app() -> RecordingApp:
    return RecordingApp()


@pytest.fixture
def guard(app: RecordingApp) -> PlainSignInGuard:
    redirect = HttpsRedirectApp(public_port=HTTPS_PORT, trusted_origins=())
    return PlainSignInGuard(app, redirect, GUARDED)


@pytest.mark.parametrize("path", [*GUARDED, *(f"{p}/" for p in GUARDED)])
@pytest.mark.parametrize("method", ["GET", "HEAD"])
async def test_a_read_of_a_guarded_path_over_http_is_redirected_with_the_query_kept(
    guard: PlainSignInGuard, app: RecordingApp, path: str, method: str
) -> None:
    answer = await call(guard, http_scope(method=method, path=path, query=b"next=%2Fa"))

    assert answer.status == 308
    assert answer.headers["location"] == (
        f"https://dockmin.example.test:{HTTPS_PORT}{path}?next=%2Fa"
    )
    assert app.scopes == []


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "PATCH"])
async def test_a_write_to_a_guarded_path_over_http_is_refused_and_the_body_is_not_read(
    guard: PlainSignInGuard, app: RecordingApp, method: str
) -> None:
    received = 0

    async def receive() -> Message:
        nonlocal received
        received += 1
        return {"type": "http.request", "body": b"password=x", "more_body": False}

    sent: list[Message] = []

    async def send(message: Message) -> None:
        sent.append(message)

    await guard(http_scope(method=method, path="/login"), receive, send)

    assert (sent[0]["status"], sent[1]["body"]) == (400, b"Use HTTPS\n")
    assert (b"connection", b"close") in sent[0]["headers"]
    assert (received, app.scopes) == (0, [])


async def test_a_guarded_path_with_a_bad_host_is_refused_as_an_invalid_request(
    guard: PlainSignInGuard,
) -> None:
    answer = await call(guard, http_scope(path="/setup", host="bad host"))

    assert (answer.status, answer.body) == (400, b"Invalid request\n")


async def test_a_guarded_websocket_over_http_is_closed_with_a_policy_violation(
    guard: PlainSignInGuard, app: RecordingApp
) -> None:
    sent: list[Message] = []

    async def receive() -> Message:
        return {"type": "websocket.connect"}

    async def send(message: Message) -> None:
        sent.append(message)

    await guard(http_scope(path="/login") | {"type": "websocket", "scheme": "ws"}, receive, send)

    assert sent == [{"type": "websocket.close", "code": 1008}]
    assert app.scopes == []


@pytest.mark.parametrize(("kind", "scheme"), [("http", "https"), ("websocket", "wss")])
async def test_a_guarded_path_that_arrived_over_https_reaches_the_application(
    guard: PlainSignInGuard, app: RecordingApp, kind: str, scheme: str
) -> None:
    scope: dict[str, Any] = http_scope(method="POST", path="/login", scheme=scheme, type=kind)

    await call(guard, scope)

    assert app.scopes == [scope]


@pytest.mark.parametrize(
    "path",
    ["/", "/health", "/containers", "/static/app.css", "/login/other", "/accounts", "//login"],
)
async def test_any_other_path_over_http_reaches_the_application(
    guard: PlainSignInGuard, app: RecordingApp, path: str
) -> None:
    answer = await call(guard, http_scope(method="POST", path=path))

    assert answer.status == 204
    assert len(app.scopes) == 1


async def test_a_lifespan_scope_passes_through_untouched(
    guard: PlainSignInGuard, app: RecordingApp
) -> None:
    async def receive() -> Message:
        return {"type": "lifespan.startup"}

    async def send(message: Message) -> None:
        return None

    await guard({"type": "lifespan"}, receive, send)

    assert app.scopes == [{"type": "lifespan"}]


async def test_a_refusal_logs_the_path_and_method_without_the_query(
    guard: PlainSignInGuard, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        await call(guard, http_scope(method="POST", path="/account/password", query=b"t=secret"))

    [record] = [r for r in caplog.records if r.message == "plain_listener_sign_in_refused"]
    assert (record.path, record.method) == ("/account/password", "POST")  # type: ignore[attr-defined]
    assert "secret" not in caplog.text


async def test_a_refusal_is_not_logged_when_the_access_log_records_it(
    app: RecordingApp, caplog: pytest.LogCaptureFixture
) -> None:
    redirect = HttpsRedirectApp(public_port=HTTPS_PORT, trusted_origins=())
    quiet = PlainSignInGuard(app, redirect, GUARDED, log_refusals=False)

    with caplog.at_level(logging.WARNING):
        answer = await call(quiet, http_scope(method="POST", path="/login"))

    assert answer.status == 400
    assert "plain_listener_sign_in_refused" not in caplog.text
