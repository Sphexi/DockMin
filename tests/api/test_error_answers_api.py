"""The status and body each JSON surface answers a product error with."""

from collections.abc import Mapping
from contextlib import nullcontext
from http import HTTPStatus
from typing import Any, Final, NamedTuple

import pytest
from fastapi import FastAPI

from app.auth.dependencies import require_token_user, require_user
from app.auth.errors import (
    PermissionDenied,
    ResourceNotFound,
    SelfIdentityIncomplete,
    SelfProtected,
)
from app.auth.passwords import HashingBusy
from app.scheduler.loop import SchedulerBusy
from app.services.container_actions import ContainerGone, ContainerStateConflict, EngineRefused
from app.services.container_provisioning import (
    NameChanged,
    NotRecreatable,
    PullFailed,
    RecreateFailed,
)
from app.services.critical_sections import ShuttingDown
from app.services.image_bindings import RebindRefused
from app.services.object_inspector import ContainerTooLarge
from app.services.registry_resolution import CredentialSetUnavailable
from app.services.stack_deploy import (
    ChangedSinceReview,
    ComposeNotReady,
    NotDeployed,
    PreexistingObjects,
    StackBusy,
    StackOperationFailed,
    StackRejected,
)
from app.services.stack_jobs import TooManyStackJobs
from app.services.swarm_service_views import (
    NotReplicated,
    ServiceChangedSinceReview,
    ServiceGone,
    ServiceRefused,
)
from tests.auth_support import ADMIN_SESSION_TOKEN, Browsers, csrf_headers
from tests.error_answer_support import (
    LOCKED,
    PARAMETERS,
    TOO_LARGE,
    UNDECIDED,
    UNREACHABLE,
    WRONG,
    FailingService,
    serve,
)

pytestmark = [
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.usefixtures("module_app_guard"),
]

HOST = "/api/v1/environments/1"
CONTAINER = f"{HOST}/containers/{PARAMETERS['container_id']}"
SERVICE = f"{HOST}/swarm/services/{PARAMETERS['service_id']}"
PROTECTED = SelfProtected("This is the container dockmin runs in.")
UNKNOWN_SELF = SelfIdentityIncomplete("dockmin cannot tell yet.")
HOLDER_BODY = {"action": "remove", "age_seconds": 5, "holder": "another user", "held_by_you": False}
DIGEST = "0" * 64

type Expected = tuple[Exception, int, str | None, Mapping[str, Any]]


class Surface(NamedTuple):
    """One request, and the bodies of the errors its service can raise."""

    name: str
    path: str
    body: Mapping[str, Any] | None
    cases: tuple[Expected, ...]


def says(error: Exception, status: int, message: str | None = None, **extra: Any) -> Expected:
    """Pin a body; the message is the error's own unless another is given."""
    return error, status, message, extra


def phrase(error: Exception, status: int, **extra: Any) -> Expected:
    """Pin a body whose message is the phrase of the status."""
    return error, status, HTTPStatus(status).phrase, extra


def field_at(*location: str) -> list[dict[str, Any]]:
    return [{"loc": [*location, "field"], "msg": "The value is wrong."}]


def failed(reason: str) -> StackOperationFailed:
    return StackOperationFailed(reason, "The operation failed.")


def failed_body(reason: str) -> dict[str, Any]:
    return {"reason": reason, "exit_code": None, "events": 0, "progress": ""}


GLOBAL: Final = (
    phrase(PermissionDenied("internal reason"), 403),
    phrase(ResourceNotFound("internal reason"), 404),
    phrase(HashingBusy(), 503),
)
SHARED: Final = (
    says(LOCKED, 409, reason="object_busy", holder=HOLDER_BODY),
    says(PROTECTED, 409, reason="self_protected"),
    says(UNKNOWN_SELF, 409, reason="self_identity_incomplete"),
    says(UNREACHABLE, 503, reason="unreachable"),
    says(UNDECIDED, 503, reason="outcome_unknown"),
    says(TOO_LARGE, 503),
    *GLOBAL,
)
STACK: Final = (
    says(
        ComposeNotReady(message="Not installed."),
        503,
        reason="compose_unavailable",
        installed=None,
        required=None,
    ),
    says(StackBusy(), 503, reason="compose_busy"),
    says(
        PreexistingObjects(["Network x"]), 409, reason="preexisting_objects", objects=["Network x"]
    ),
    says(ChangedSinceReview(), 409, reason="changed_since_review"),
    says(NotDeployed(), 409, reason="not_deployed"),
    says(TooManyStackJobs("user"), 429, reason="too_many_operations"),
    phrase(
        StackRejected({"field": "The value is wrong."}, "restricted"),
        403,
        reason="restricted",
        fields=field_at("compose"),
    ),
    phrase(
        StackRejected({"field": "The value is wrong."}, "invalid"),
        400,
        reason="invalid",
        fields=field_at("compose"),
    ),
    phrase(
        StackRejected({"field": "The value is wrong."}, "port_in_use"),
        409,
        reason="port_in_use",
        fields=field_at("compose"),
    ),
)
CONTAINER_ROWS: Final = (
    says(UNREACHABLE, 503),
    says(ContainerTooLarge(), 503),
    says(ContainerStateConflict("It is paused."), 409),
    says(ContainerGone(), 404),
    says(EngineRefused(), 502),
    says(LOCKED, 409, holder=HOLDER_BODY),
    says(PROTECTED, 409, reason="self_protected"),
    says(UNKNOWN_SELF, 409, reason="self_identity_incomplete"),
    phrase(WRONG, 400, fields=field_at("query")),
    *GLOBAL,
)

SURFACES = (
    Surface(
        "container start",
        f"{CONTAINER}/start",
        None,
        CONTAINER_ROWS,
    ),
    Surface(
        "container recreate",
        f"{CONTAINER}/recreate",
        {"expected_name": "web"},
        (
            *CONTAINER_ROWS,
            says(RebindRefused(), 403, reason="restricted"),
            says(CredentialSetUnavailable("missing"), 409, reason="credential_unavailable"),
            says(NameChanged(), 409, reason="name_changed"),
            says(NotRecreatable(["auto_remove"]), 409, blockers=["auto_remove"]),
            says(RecreateFailed("It failed."), 502),
            says(RecreateFailed("No answer.", outcome_unknown=True), 503),
            says(PullFailed(), 502),
            says(ShuttingDown(), 503),
            says(TOO_LARGE, 503),
        ),
    ),
    Surface(
        "service scale",
        f"{SERVICE}/scale",
        {"replicas": 1, "expected_version": 1, "expected_replicas": 1},
        (
            says(ServiceChangedSinceReview(), 409, reason="changed_since_review"),
            says(NotReplicated(), 409, reason="not_replicated"),
            phrase(ServiceGone(), 404),
            says(ServiceRefused(), 502, reason="engine_rejected"),
            phrase(WRONG, 400, reason="invalid", fields=field_at("body")),
            *SHARED,
        ),
    ),
    Surface(
        "stack start",
        f"{HOST}/stacks/shop/start",
        None,
        (
            says(failed("outcome_unknown"), 503, **failed_body("outcome_unknown")),
            says(failed("unreachable"), 502, **failed_body("unreachable")),
            says(failed("changed_since_review"), 502, **failed_body("changed_since_review")),
            says(failed("compose_failed"), 502, **failed_body("compose_failed")),
            *STACK,
            *SHARED,
        ),
    ),
    Surface(
        "Swarm stack redeploy",
        f"{HOST}/swarm/stacks/shop/redeploy",
        {
            "expected_file_digest": DIGEST,
            "expected_inputs_digest": None,
            "expected_plan": DIGEST,
        },
        (
            says(failed("outcome_unknown"), 503, reason="outcome_unknown"),
            says(failed("unreachable"), 503, reason="unreachable"),
            says(failed("changed_since_review"), 409, reason="changed_since_review"),
            says(failed("restricted"), 403, reason="restricted"),
            says(failed("compose_failed"), 502, reason="compose_failed"),
            *STACK,
            *SHARED,
        ),
    ),
    Surface(
        "rule resume",
        "/api/v1/rules/7/resume",
        None,
        (
            phrase(WRONG, 422, fields=field_at("body")),
            says(SchedulerBusy("A run is open."), 409, reason="busy"),
            says(UNREACHABLE, 503, reason="unreachable"),
            says(TOO_LARGE, 503),
            says(PROTECTED, 409, reason="self_protected"),
            *GLOBAL,
        ),
    ),
)


def expected_bodies(cases: tuple[Expected, ...]) -> dict[str, dict[str, Any]]:
    """Return the body expected for each case, by its position and class."""
    return {
        f"{number} {type(error).__name__}": {
            "error": {"status": status, "message": message or str(error), **extra}
        }
        for number, (error, status, message, extra) in enumerate(cases)
    }


@pytest.mark.parametrize("surface", SURFACES, ids=[surface.name for surface in SURFACES])
async def test_each_error_a_json_surface_can_raise_has_its_own_body(
    module_started_app: FastAPI, module_browsers: Browsers, surface: Surface
) -> None:
    client = module_browsers.open(session_token=ADMIN_SESSION_TOKEN)
    module_started_app.dependency_overrides[require_token_user] = require_user
    expected = expected_bodies(surface.cases)

    bodies, statuses = {}, {}
    for name, case in zip(expected, surface.cases, strict=True):
        service = FailingService(case[0], {"reserve": lambda *_: nullcontext()})
        serve(module_started_app, service)
        response = await client.post(surface.path, json=surface.body, headers=csrf_headers(client))
        bodies[name] = response.json()
        statuses[name] = response.status_code

    assert bodies == expected
    assert statuses == {name: body["error"]["status"] for name, body in expected.items()}
