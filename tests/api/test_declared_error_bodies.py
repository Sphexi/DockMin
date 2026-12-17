"""Error bodies the JSON routes build agree with the committed OpenAPI document."""

import json
import re
from collections.abc import Awaitable, Callable
from functools import partial
from types import SimpleNamespace
from typing import Any, Never

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from httpx import ASGITransport, AsyncClient

from app.api.containers import ContainerRoute, RecreateRequest, recreate_container
from app.api.rules import CHANGED_FIELD
from app.api.rules import _attempt as rule_attempt
from app.api.stacks import _attempt as stack_attempt
from app.auth.errors import ProductError, SelfProtected, ValidationFailed
from app.main import answer_product_error
from app.scheduler.loop import SchedulerBusy
from app.services.activity import UserActor
from app.services.container_actions import BusyView
from app.services.container_provisioning import NameChanged
from app.services.image_bindings import RebindRefused
from app.services.jobs import JobNotRunnable, RefusalReason
from app.services.object_inspector import EnvironmentUnavailable, UnavailableKind
from app.services.object_locks import LockHolder, ObjectBusy
from app.services.pull_credentials import CredentialChoiceRequired, CredentialSetMismatch
from app.services.registry_resolution import CredentialSetUnavailable
from app.services.stack_deploy import (
    ChangedSinceReview,
    ComposeNotReady,
    NotDeployed,
    PreexistingObjects,
    StackBusy,
    StackNameInUse,
    StackOperationFailed,
    StackRejected,
)
from app.services.stack_jobs import TooManyStackJobs
from scripts.public_schemas import SCHEMAS_DIRECTORY

DOCUMENT: dict[str, Any] = json.loads((SCHEMAS_DIRECTORY / "openapi.json").read_text("utf-8"))
ERROR_DETAIL: dict[str, Any] = DOCUMENT["components"]["schemas"]["ErrorDetail"]
REASONS_LIST = re.compile(r"Reasons: (.+)\.$")
REASON_NAME = re.compile(r"`([a-z_]+)`")

ENVIRONMENTS = "/api/v1/environments/{environment_id}"
STACKS = f"{ENVIRONMENTS}/stacks"
STACK = f"{STACKS}/{{name}}"
CONTAINER = f"{ENVIRONMENTS}/containers/{{container_id}}"
RULE_RUN = "/api/v1/rules/{rule_id}/run"
CREATE = ("post", STACKS)
REDEPLOY = ("post", f"{STACK}/redeploy")
START = ("post", f"{STACK}/start")
STOP = ("post", f"{STACK}/stop")
RESTART = ("post", f"{STACK}/restart")
PUT_FILE = ("put", f"{STACK}/files/{{file}}")
DELETE_FILE = ("delete", f"{STACK}/files/{{file}}")
CONTAINER_STOP = ("post", f"{CONTAINER}/stop")
CONTAINER_RESTART = ("post", f"{CONTAINER}/restart")
CONTAINER_RECREATE = ("post", f"{CONTAINER}/recreate")
RULE_RUN_ROUTE = ("post", RULE_RUN)

ENVIRONMENT_ID = 1
CONTAINER_ID = "c" * 64
EXPECTED_NAME = "web"
COMPOSE_TEXT = "Compose is not usable."
INSTALLED_VERSION, REQUIRED_VERSION = "v2.1.0", "v2.32.0"
HOST_KINDS: tuple[UnavailableKind, ...] = (
    "credentials",
    "engine",
    "not_swarm_manager",
    "outcome_unknown",
    "unreachable",
    "unsupported",
)
JOB_REFUSALS: tuple[RefusalReason, ...] = (
    "running",
    "auto_disabled",
    "rule_disabled",
    "subsystem_disabled",
    "unavailable",
    "dry_run_unsupported",
)

type Route = tuple[str, str]


def declared_reasons(route: Route, status: int) -> set[str]:
    method, path = route
    description: str = DOCUMENT["paths"][path][method]["responses"][str(status)]["description"]
    listed = REASONS_LIST.search(description)
    return set(REASON_NAME.findall(listed.group(1))) if listed else set()


def _raising(error: ProductError) -> Callable[[], Awaitable[Never]]:
    async def call() -> Never:
        raise error

    return call


def _busy_view(_error: ObjectBusy, _principal: object) -> BusyView:
    return BusyView("start", 1, "you", True)


async def _no_offers(*_arguments: object) -> tuple[()]:
    return ()


STACK_SERVICES: Any = SimpleNamespace(
    actions=SimpleNamespace(describe_busy=_busy_view),
    offers=SimpleNamespace(credential_offers=_no_offers),
)


def _rejected(reason: str) -> StackRejected:
    return StackRejected({"stack": "refused"}, reason)


def _failed(reason: str, exit_code: int | None = None) -> StackOperationFailed:
    return StackOperationFailed(reason, "failed", exit_code=exit_code)


def _unavailable() -> ComposeNotReady:
    return ComposeNotReady(message=COMPOSE_TEXT)


def _unsupported() -> ComposeNotReady:
    return ComposeNotReady(
        installed=INSTALLED_VERSION, required=REQUIRED_VERSION, message=COMPOSE_TEXT
    )


def _busy() -> ObjectBusy:
    return ObjectBusy(LockHolder(UserActor(1), "stack", "deploy"))


WRITES = (CREATE, REDEPLOY)
CHECKED = (CREATE, REDEPLOY, PUT_FILE)
STACK_REFUSALS: list[tuple[str, Callable[[], ProductError], tuple[Route, ...]]] = [
    *[
        (f"rejected {reason}", partial(_rejected, reason), CHECKED)
        for reason in (
            "build_not_available",
            "image_missing",
            "invalid",
            "invalid_compose",
            "port_range_too_large",
            "refused_construct",
            "too_large",
            "restricted",
        )
    ],
    *[
        (f"rejected {reason}", partial(_rejected, reason), WRITES)
        for reason in (
            "container_name_in_use",
            "port_in_use",
            "file_missing",
            "secrets_unreadable",
            "credential_choice_required",
            "credential_unavailable",
        )
    ],
    ("rejected file_in_use", lambda: _rejected("file_in_use"), (DELETE_FILE,)),
    ("rejected not_running", lambda: _rejected("not_running"), (RESTART,)),
    ("object busy", _busy, (CREATE, REDEPLOY, START, STOP, RESTART, PUT_FILE, DELETE_FILE)),
    ("name in use", StackNameInUse, (CREATE,)),
    ("preexisting objects", lambda: PreexistingObjects(["network web"]), WRITES),
    ("changed since review", ChangedSinceReview, (REDEPLOY, RESTART, PUT_FILE, DELETE_FILE)),
    ("not deployed", NotDeployed, (START, STOP, RESTART)),
    ("stack busy", StackBusy, (CREATE, REDEPLOY, START, STOP, RESTART)),
    ("compose unavailable", _unavailable, (CREATE, REDEPLOY, START, STOP, RESTART)),
    ("compose too old", _unsupported, (CREATE, REDEPLOY, START, STOP, RESTART)),
    ("compose failed", lambda: _failed("compose_failed"), WRITES),
    ("host unresolved", lambda: _failed("host_unresolved"), WRITES),
    ("address refused", lambda: _failed("address_refused"), WRITES),
    ("pull failed on create", lambda: _failed("pull_failed"), (CREATE,)),
    ("pull failed on redeploy", lambda: _failed("pull_failed"), (REDEPLOY,)),
    ("outcome unknown", lambda: _failed("outcome_unknown"), WRITES),
    ("service name invalid", lambda: _failed("service_name_invalid"), (RESTART,)),
    ("self protected", SelfProtected.container, (REDEPLOY, STOP, RESTART)),
    ("too many stack jobs", lambda: TooManyStackJobs("user"), (CREATE, REDEPLOY)),
    *[
        (f"environment {kind}", partial(EnvironmentUnavailable, kind), (CREATE, START))
        for kind in HOST_KINDS
    ],
]
STACK_CASES = [
    pytest.param(build, route, id=f"{name} on {route[0]} {route[1].removeprefix(STACKS)}")
    for name, build, routes in STACK_REFUSALS
    for route in routes
]


def _body(response: JSONResponse) -> dict[str, Any]:
    body: dict[str, Any] = json.loads(bytes(response.body))["error"]
    return body


async def _stack_response(error: ProductError) -> JSONResponse:
    response = await stack_attempt(_raising(error), None, STACK_SERVICES, ENVIRONMENT_ID)  # type: ignore[arg-type]
    assert isinstance(response, JSONResponse)
    return response


@pytest.mark.parametrize(("build", "route"), STACK_CASES)
async def test_a_stack_refusal_carries_a_reason_the_route_declares_for_its_status(
    build: Callable[[], ProductError], route: Route
) -> None:
    response = await _stack_response(build())

    reason = _body(response).get("reason")

    assert reason in declared_reasons(route, response.status_code)


async def _recreate_response(error: ProductError) -> JSONResponse:
    async def recreate(*_arguments: object, **_options: object) -> Never:
        raise error

    services: Any = SimpleNamespace(joiners=SimpleNamespace(recreate=recreate))
    response = await recreate_container(
        None,  # type: ignore[arg-type]
        ENVIRONMENT_ID,
        CONTAINER_ID,
        RecreateRequest(expected_name=EXPECTED_NAME),
        services,
    )
    assert isinstance(response, JSONResponse)
    return response


RECREATE_REFUSALS: list[tuple[str, Callable[[], ProductError]]] = [
    ("rebind refused", RebindRefused),
    ("credential choice required", lambda: CredentialChoiceRequired(())),
    ("credential set unavailable", lambda: CredentialSetUnavailable("missing")),
    ("credential set mismatch", CredentialSetMismatch),
    ("name changed", NameChanged),
]


@pytest.mark.parametrize(
    "build",
    [pytest.param(build, id=name) for name, build in RECREATE_REFUSALS],
)
async def test_a_recreate_refusal_carries_a_reason_the_route_declares_for_its_status(
    build: Callable[[], ProductError],
) -> None:
    response = await _recreate_response(build())

    reason = _body(response).get("reason")

    assert reason in declared_reasons(CONTAINER_RECREATE, response.status_code)


@pytest.mark.parametrize("route", [CONTAINER_STOP, CONTAINER_RESTART], ids=["stop", "restart"])
async def test_a_container_action_refusing_the_own_container_carries_a_declared_reason(
    route: Route,
) -> None:
    async def act() -> None:
        raise SelfProtected.container()

    application = FastAPI()
    application.add_exception_handler(ProductError, answer_product_error)
    application.router.routes.append(
        ContainerRoute("/api/act", act, methods=["POST"], response_model=None)
    )

    async with AsyncClient(transport=ASGITransport(app=application), base_url="http://t") as client:
        response = await client.post("/api/act")

    assert response.json()["error"]["reason"] in declared_reasons(route, response.status_code)


RULE_REFUSALS: list[tuple[str, Callable[[], ProductError]]] = [
    *[(f"job {reason}", partial(JobNotRunnable, reason)) for reason in JOB_REFUSALS],
    ("scheduler busy", lambda: SchedulerBusy("busy")),
    ("changed since review", lambda: ValidationFailed({CHANGED_FIELD: "changed"})),
    *[(f"environment {kind}", partial(EnvironmentUnavailable, kind)) for kind in HOST_KINDS],
]


@pytest.mark.parametrize(
    "build",
    [pytest.param(build, id=name) for name, build in RULE_REFUSALS],
)
async def test_a_rule_run_refusal_carries_a_reason_the_route_declares_for_its_status(
    build: Callable[[], ProductError],
) -> None:
    response = await rule_attempt(_raising(build()))

    assert isinstance(response, JSONResponse)
    assert _body(response).get("reason") in declared_reasons(RULE_RUN_ROUTE, response.status_code)


def _allows_null(definition: dict[str, Any]) -> bool:
    return {"type": "null"} in definition.get("anyOf", []) or definition.get("type") == "null"


NULLABLE_PROPERTIES = {
    name for name, definition in ERROR_DETAIL["properties"].items() if _allows_null(definition)
}
NULL_BODIES = [
    pytest.param(lambda: _failed("compose_failed"), {"exit_code"}, id="compose failure"),
    pytest.param(_unavailable, {"installed", "required"}, id="compose unavailable"),
    pytest.param(_unsupported, set(), id="compose too old"),
    pytest.param(lambda: _failed("compose_failed", exit_code=1), set(), id="exit code present"),
]


@pytest.mark.parametrize(("build", "expected_nulls"), NULL_BODIES)
async def test_every_key_a_stack_error_body_sends_as_null_allows_null_in_the_error_schema(
    build: Callable[[], ProductError], expected_nulls: set[str]
) -> None:
    response = await _stack_response(build())

    nulls = {key for key, value in _body(response).items() if value is None}

    assert nulls == expected_nulls
    assert nulls <= NULLABLE_PROPERTIES
