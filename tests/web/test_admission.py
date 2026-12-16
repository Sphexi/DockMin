"""Places kept for signed-in callers, and the read-only check that hands them out."""

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from starlette.requests import HTTPConnection
from starlette.types import Message, Receive, Scope, Send

from app.auth.credentials import credential_is_valid
from app.auth.principal import Principal
from app.auth.services import build_token_service
from app.auth.sessions import session_cookie_name
from app.config import load_settings
from app.main import create_app
from app.paths import HEALTH_PATH
from app.services.activity import ActivityRecorder
from app.web.admission import mark_signed_in
from app.web.limits import ADDRESS_MINIMUM, ConcurrencyLimitMiddleware
from tests.auth_support import ADMIN_SESSION_TOKEN, ADMIN_USERNAME, STANDARD_ID, STANDARD_USERNAME
from tests.conftest import concurrency_limiter, serving_app
from tests.serving.asgi import call, http_scope

OK = 200
UNAVAILABLE = 503
LIMIT = 8
OPEN_PLACES = 6
KEPT_PLACES = 2
ADDRESS_LIMITED = 32
SIGNED_IN = ((b"x-signed-in", b"yes"),)
FORM = ((b"content-type", b"application/x-www-form-urlencoded"),)
FORGED_COOKIE = "Z" * 43
API = "/api/v1/environments"


async def until(condition: Callable[[], bool]) -> None:
    async with asyncio.timeout(10):
        while not condition():  # noqa: ASYNC110
            await asyncio.sleep(0)


class Held:
    """An application that holds every request, and a check that reads the test's own header."""

    def __init__(self) -> None:
        self.scopes: list[Scope] = []
        self.release = asyncio.Event()
        self.checks = 0
        self.check_gate = asyncio.Event()
        self.check_gate.set()
        self.app = ConcurrencyLimitMiddleware(self.serve, limit=LIMIT, is_signed_in=self.check)
        self.tasks: list[asyncio.Task[Any]] = []

    async def serve(self, scope: Scope, receive: Receive, send: Send) -> None:
        self.scopes.append(scope)
        await self.release.wait()
        await send({"type": "http.response.start", "status": OK, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    async def check(self, scope: Scope) -> bool:
        self.checks += 1
        await self.check_gate.wait()
        return SIGNED_IN[0] in scope["headers"]

    async def hold(self, count: int, headers: tuple[tuple[bytes, bytes], ...] = ()) -> None:
        wanted = len(self.scopes) + count
        self.start(count, headers)
        await until(lambda: len(self.scopes) == wanted)

    def start(self, count: int, headers: tuple[tuple[bytes, bytes], ...] = ()) -> None:
        self.tasks += [
            asyncio.create_task(call(self.app, http_scope(extra_headers=headers)))
            for _ in range(count)
        ]

    async def finish(self) -> list[int]:
        self.release.set()
        return [answer.status for answer in await asyncio.gather(*self.tasks)]


async def test_the_kept_places_go_only_to_signed_in_callers_and_the_total_still_holds() -> None:
    held = Held()
    await held.hold(OPEN_PLACES)

    unproven = await call(held.app, http_scope())
    await held.hold(KEPT_PLACES, SIGNED_IN)
    beyond_the_total = await call(held.app, http_scope(extra_headers=SIGNED_IN))
    counted = (held.app.active, held.app.open)
    statuses = await held.finish()

    assert (unproven.status, beyond_the_total.status) == (UNAVAILABLE, UNAVAILABLE)
    assert counted == (LIMIT, OPEN_PLACES)
    assert statuses == [OK] * LIMIT
    assert (held.app.active, held.app.open) == (0, 0)


async def test_nothing_is_looked_up_while_open_places_are_left_or_once_the_total_is_reached() -> (
    None
):
    held = Held()
    await held.hold(OPEN_PLACES, SIGNED_IN)
    with_room = held.checks
    await held.hold(KEPT_PLACES, SIGNED_IN)
    with_the_open_places_taken = held.checks

    await call(held.app, http_scope(extra_headers=SIGNED_IN))
    await held.finish()

    assert (with_room, with_the_open_places_taken, held.checks) == (0, KEPT_PLACES, KEPT_PLACES)


async def test_a_request_resolved_later_leaves_its_open_place_to_another() -> None:
    held = Held()
    await held.hold(OPEN_PLACES)

    mark_signed_in(held.scopes[0])
    mark_signed_in(held.scopes[0])
    open_after = held.app.open
    await held.hold(1)
    statuses = await held.finish()

    assert open_after == OPEN_PLACES - 1
    assert statuses == [OK] * (OPEN_PLACES + 1)
    assert (held.app.active, held.app.open) == (0, 0)


async def test_checks_finishing_together_do_not_admit_more_than_the_total() -> None:
    held = Held()
    await held.hold(OPEN_PLACES)
    held.check_gate.clear()
    held.start(KEPT_PLACES + 1, SIGNED_IN)
    await until(lambda: held.checks == KEPT_PLACES + 1)

    held.check_gate.set()
    await until(lambda: held.app.active == LIMIT)
    statuses = await held.finish()

    assert statuses.count(UNAVAILABLE) == 1
    assert (held.app.active, held.app.open) == (0, 0)


async def test_requests_cancelled_while_checked_or_served_give_their_places_back() -> None:
    held = Held()
    await held.hold(OPEN_PLACES)
    held.check_gate.clear()
    held.start(1, SIGNED_IN)
    await until(lambda: held.checks == 1)

    for task in held.tasks:
        task.cancel()
    await asyncio.gather(*held.tasks, return_exceptions=True)

    assert (held.app.active, held.app.open) == (0, 0)


async def issue_token(app: FastAPI) -> str:
    async with app.state.runtime.database.session() as db:
        tokens = build_token_service(db, app.state.runtime.auth, ActivityRecorder(db))
        issued = await tokens.create(
            Principal(STANDARD_ID, STANDARD_USERNAME, "standard"),
            label="probe",
            expires_at=None,
            remote_address="198.51.100.7",
        )
    return issued.value


def cookie(app: FastAPI, value: str) -> tuple[tuple[bytes, bytes], ...]:
    return (
        (b"cookie", f"{session_cookie_name(app.state.runtime.settings)}={value}".encode("latin-1")),
    )


def bearer(value: str) -> tuple[tuple[bytes, bytes], ...]:
    return ((b"authorization", f"Bearer {value}".encode()),)


async def test_stalled_anonymous_forms_leave_signed_in_callers_served(
    env: dict[str, str], provisioned_template: Path
) -> None:
    settings = load_settings(env | {"DOCKMIN_MAX_CONCURRENT_REQUESTS": str(LIMIT)})
    app = create_app(settings)
    async with serving_app(app, settings, provisioned_template):
        token = await issue_token(app)
        await call(app, http_scope(path=HEALTH_PATH))
        limiter = concurrency_limiter(app)
        assert limiter is not None

        async def stalled() -> Message:
            await asyncio.Event().wait()
            return {}

        async def discard(message: Message) -> None:
            return None

        stalls = [
            asyncio.create_task(
                app(http_scope(method="POST", path="/login", extra_headers=FORM), stalled, discard)
            )
            for _ in range(LIMIT)
        ]
        await until(lambda: limiter.open == OPEN_PLACES)

        with_session = await call(
            app, http_scope(path="/users", extra_headers=cookie(app, ADMIN_SESSION_TOKEN))
        )
        with_token = await call(app, http_scope(path=API, extra_headers=bearer(token)))
        with_forged_session = await call(
            app, http_scope(path="/login", extra_headers=cookie(app, FORGED_COOKIE))
        )
        with_forged_token = await call(
            app, http_scope(path=API, extra_headers=bearer(token[:-1] + "!"))
        )
        without = await call(app, http_scope(path="/login"))
        for task in stalls:
            task.cancel()
        await asyncio.gather(*stalls, return_exceptions=True)
        left = (limiter.active, limiter.open)

    assert (with_session.status, with_token.status) == (OK, OK)
    assert ADMIN_USERNAME.encode() in with_session.body
    assert (with_forged_session.status, with_forged_token.status) == (UNAVAILABLE, UNAVAILABLE)
    assert without.status == UNAVAILABLE
    assert left == (0, 0)


async def test_the_check_accepts_live_credentials_without_recording_use_and_nothing_else(
    started_app: FastAPI,
) -> None:
    token = await issue_token(started_app)

    async def valid(headers: tuple[tuple[bytes, bytes], ...], path: str = API) -> bool:
        scope = http_scope(path=path, extra_headers=headers, app=started_app)
        return await credential_is_valid(HTTPConnection(scope))

    async def used_at() -> Any:
        async with started_app.state.runtime.database.session() as db:
            row = await db.fetch_one("SELECT last_used_at FROM api_token", ())
        return row[0]

    live = [
        await valid(cookie(started_app, ADMIN_SESSION_TOKEN)),
        await valid(bearer(token)),
    ]
    used_after_the_check = await used_at()
    refused = [
        await valid(()),
        await valid(cookie(started_app, FORGED_COOKIE)),
        await valid(cookie(started_app, "é" * 43)),
        await valid(bearer("not-a-token")),
        await valid(bearer(token), path="/users"),
        await valid((*bearer("not-a-token"), *cookie(started_app, ADMIN_SESSION_TOKEN))),
    ]
    async with started_app.state.runtime.database.session() as db:
        await db.execute("UPDATE api_token SET expires_at = '2000-01-01T00:00:00Z'", ())
    expired = await valid(bearer(token))
    async with started_app.state.runtime.database.session() as db:
        await db.execute("UPDATE api_token SET expires_at = NULL", ())
        await db.execute("UPDATE user SET is_enabled = 0 WHERE id = ?", (STANDARD_ID,))
    disabled = await valid(bearer(token))

    assert live == [True, True]
    assert used_after_the_check is None
    assert refused == [False] * 6
    assert (expired, disabled) == (False, False)


@pytest.mark.usefixtures("started_app")
async def test_a_closed_database_verifies_nobody(app: FastAPI) -> None:
    scope = http_scope(extra_headers=cookie(app, ADMIN_SESSION_TOKEN), app=app)
    await app.state.runtime.database.aclose()

    assert await credential_is_valid(HTTPConnection(scope)) is False


async def test_one_address_holds_no_more_than_its_share_of_the_open_places() -> None:
    held = Held()
    held.app = ConcurrencyLimitMiddleware(
        held.serve,
        limit=ADDRESS_LIMITED,
        is_signed_in=held.check,
        address_of=lambda scope: scope["client"][0],
    )
    await held.hold(ADDRESS_MINIMUM)

    same_address = await call(held.app, http_scope())
    mark_signed_in(held.scopes[0])
    await held.hold(1)
    await held.hold(1, SIGNED_IN)
    other = http_scope()
    other["client"] = ("198.51.100.7", 1)
    held.tasks.append(asyncio.create_task(call(held.app, other)))
    await until(lambda: len(held.scopes) == ADDRESS_MINIMUM + 3)
    statuses = await held.finish()

    assert same_address.status == UNAVAILABLE
    assert statuses == [OK] * (ADDRESS_MINIMUM + 3)
    assert (held.app.active, held.app.open) == (0, 0)
