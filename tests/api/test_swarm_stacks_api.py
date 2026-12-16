"""The managed Swarm stack JSON routes: reads, the plan, the bound redeploy and its refusals."""

import re
from collections.abc import Callable
from functools import partial
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.responses import JSONResponse
from httpx import AsyncClient

from app.api.swarm_stacks import _attempt
from app.auth.errors import ProductError, SelfProtected
from app.db.repositories.pagination import MAX_PAGE_SIZE
from app.services.object_inspector import EnvironmentUnavailable
from app.services.stack_deploy import (
    ChangedSinceReview,
    ComposeNotReady,
    PreexistingObjects,
    StackBusy,
    StackOperationFailed,
    StackRejected,
)
from app.services.stack_jobs import TooManyStackJobs
from tests.access_support import ADMIN
from tests.api.test_declared_error_bodies import (
    ENVIRONMENTS,
    HOST_KINDS,
    _body,
    _busy,
    _busy_view,
    _raising,
    declared_reasons,
)
from tests.api.test_swarm_api import admin_api, error_of, user_api  # noqa: F401
from tests.auth_support import STANDARD_USERNAME, Browsers, csrf_form
from tests.docker_engine.swarm_engine import SwarmEngine
from tests.stack_support import SECRET_SENTINEL, job_id_of, settle_stack_job, variable_fields
from tests.swarm_stack_support import namespaced_service
from tests.web.access_panel_support import digest_in
from tests.web.conftest import swarm_host, swarm_stacks_world  # noqa: F401
from tests.web.environment_support import World, bearer, seed_stack_rows
from tests.web.image_support import make_set

OK, BAD_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND = 200, 400, 401, 403, 404
CONFLICT, UNPROCESSABLE, TOO_MANY = 409, 422, 429
SEE_OTHER = 303
NAME = "Shop"
CONFIG_VARIABLE = "CFGVAR"
SECRET_VARIABLE = "SECVAR"
ZERO_DIGEST = "0" * 64
MALFORMED_NAME = "not a name"
UNMANAGED = "Cli"
COMPOSE_TWIN = "twin"
REGISTRY_IMAGE = "registry.example.com/app:1"
SHOP_FILE = """\
services:
  web:
    image: busybox:latest
    deploy:
      replicas: 2
    networks: [front]
    configs: [cfg]
    secrets: [sec]
  api:
    image: busybox:latest
networks:
  front: {}
configs:
  cfg:
    environment: CFGVAR
secrets:
  sec:
    environment: SECVAR
"""
JOB_STACK = "Jobs"
JOB_FILE = """\
services:
  web:
    image: busybox:latest
  migrate:
    image: busybox:latest
    deploy:
      mode: replicated-job
      replicas: 2
"""
CHANGED_JOB_FILE = JOB_FILE.replace(
    "migrate:\n    image: busybox:latest", "migrate:\n    image: busybox:1.36"
)
LIST_KEYS = {
    "name",
    "origin",
    "status",
    "last_operation",
    "last_outcome",
    "last_operation_at",
    "last_deployed_at",
    "changed_since_deploy",
}
DETAIL_KEYS = LIST_KEYS | {
    "compose_file",
    "compose_file_digest",
    "deployed_file_digest",
    "resolved_digest",
    "variables",
    "files",
    "services",
    "services_not_in_file",
    "networks",
    "configs",
    "secrets",
    "members_more",
    "hidden_members",
    "members_available",
    "can_write",
}
SERVICE_KEYS = {
    "id",
    "name",
    "mode",
    "running",
    "desired",
    "completed",
    "image",
    "deployed",
}
PLAN_KEYS = {
    "expected_file_digest",
    "expected_inputs_digest",
    "expected_plan",
    "remove_orphans",
    "lines",
    "jobs_rerun",
    "image_moves",
    "unpinned",
    "adopted_first_redeploy",
    "changed_since_deploy",
    "warnings",
}
OUTCOME_KEYS = {
    "name",
    "operation",
    "status",
    "created",
    "updated",
    "removed",
    "kept",
    "unchanged_count",
    "unpinned",
    "failed_object",
    "interrupted",
    "warnings",
}


def base(world: World, environment_id: int | None = None) -> str:
    return f"/api/v1/environments/{environment_id or world.remote_id}/swarm/stacks"


def shop_fields() -> dict[str, str]:
    return variable_fields(
        (CONFIG_VARIABLE, "config v1", False), (SECRET_VARIABLE, SECRET_SENTINEL, True)
    )


async def create_shop(client: AsyncClient, world: World, file: str = SHOP_FILE) -> None:
    response = await client.post(
        f"/environments/{world.remote_id}/swarm/stacks/-/new",
        data=csrf_form(client, name=NAME, **shop_fields()),
        files={"compose_upload": ("c.yaml", file.encode())},
    )
    await settle_stack_job(world.app, job_id_of(response))


UNREVIEWED_BODY = {
    "expected_file_digest": ZERO_DIGEST,
    "expected_inputs_digest": None,
    "expected_plan": ZERO_DIGEST,
    "remove_orphans": False,
}


def redeploy_body(plan: dict[str, Any], **changes: Any) -> dict[str, Any]:
    return {
        "expected_file_digest": plan["expected_file_digest"],
        "expected_inputs_digest": plan["expected_inputs_digest"],
        "expected_plan": plan["expected_plan"],
        "remove_orphans": plan["remove_orphans"],
    } | changes


async def plan_of(client: AsyncClient, url: str, name: str = NAME) -> dict[str, Any]:
    response = await client.post(f"{url}/{name}/plan", json={})
    assert response.status_code == OK, response.text
    plan: dict[str, Any] = response.json()
    return plan


async def test_an_administrator_reads_plans_and_redeploys_a_stack_bound_to_its_plan(
    admin_client: AsyncClient,
    admin_api: AsyncClient,  # noqa: F811
    swarm_stacks_world: World,  # noqa: F811
    swarm_host: SwarmEngine,  # noqa: F811
) -> None:
    world = swarm_stacks_world
    url = base(world)
    await create_shop(admin_client, world)

    listed = await admin_api.get(url)
    detail = await admin_api.get(f"{url}/{NAME}")
    swarm_host.requests.clear()
    planned = await plan_of(admin_api, url)
    planned_writes = swarm_host.mutating()
    ran = await admin_api.post(f"{url}/{NAME}/redeploy", json=redeploy_body(planned))
    again = await plan_of(admin_api, url)

    body = detail.json()
    assert listed.status_code == OK and listed.json()["next_cursor"] is None
    assert [set(item) for item in listed.json()["items"]] == [LIST_KEYS]
    assert set(body) == DETAIL_KEYS and body["can_write"] is True
    assert [service["name"] for service in body["services"]] == ["Shop_api", "Shop_web"]
    assert all(set(service) == SERVICE_KEYS for service in body["services"])
    assert {variable["name"]: variable["value"] for variable in body["variables"]} == {
        CONFIG_VARIABLE: "config v1",
        SECRET_VARIABLE: None,
    }
    assert SECRET_SENTINEL not in detail.text + listed.text
    assert set(planned) == PLAN_KEYS and planned["jobs_rerun"] == []
    assert planned_writes == []
    assert {"action": "unchanged", "kind": "service", "name": "Shop_web"} in planned["lines"]
    assert ran.status_code == OK and set(ran.json()) == OUTCOME_KEYS
    assert ran.json()["name"] == NAME and ran.json()["failed_object"] is None
    assert ran.json()["interrupted"] is False and ran.json()["operation"] == "redeploy"
    assert again["expected_plan"] == planned["expected_plan"]
    assert SECRET_SENTINEL not in ran.text


async def test_a_stack_with_a_job_reports_its_completed_count_and_a_plan_lists_a_changed_job(
    admin_client: AsyncClient,
    admin_api: AsyncClient,  # noqa: F811
    swarm_stacks_world: World,  # noqa: F811
) -> None:
    world = swarm_stacks_world
    root = f"/environments/{world.remote_id}/swarm/stacks/{JOB_STACK}"
    created = await admin_client.post(
        f"/environments/{world.remote_id}/swarm/stacks/-/new",
        data=csrf_form(admin_client, name=JOB_STACK),
        files={"compose_upload": ("c.yaml", JOB_FILE.encode())},
    )
    await settle_stack_job(world.app, job_id_of(created))
    editor = await admin_client.get(f"{root}/edit")
    bound = {
        name: editor.text.split(f'name="{name}" value="')[1].split('"')[0]
        for name in ("expected_file_digest", "expected_inputs_digest")
    }
    detail = (await admin_api.get(f"{base(world)}/{JOB_STACK}")).json()
    unchanged = await plan_of(admin_api, base(world), JOB_STACK)
    await admin_client.post(
        f"{root}/edit",
        data=csrf_form(admin_client, compose_file=CHANGED_JOB_FILE, next="save", **bound),
    )
    changed = await plan_of(admin_api, base(world), JOB_STACK)

    services_url = f"/api/v1/environments/{world.remote_id}/swarm/services"
    listed = (await admin_api.get(services_url)).json()["items"]
    [listed_job] = [item for item in listed if item["name"] == "Jobs_migrate"]
    service_detail = (await admin_api.get(f"{services_url}/{listed_job['id']}")).json()
    filtered = {
        mode: [
            item["name"]
            for item in (await admin_api.get(services_url, params={"mode": mode})).json()["items"]
        ]
        for mode in ("job", "replicated-job", "global-job", "replicated")
    }
    refused = await admin_api.get(services_url, params={"mode": "batch"})

    [job] = [service for service in detail["services"] if service["name"] == "Jobs_migrate"]
    assert job["mode"] == "replicated-job" and job["completed"] == 0 and job["desired"] == 2
    assert listed_job["mode"] == service_detail["mode"] == job["mode"]
    assert "Jobs_migrate" in filtered["job"] and "Jobs_migrate" in filtered["replicated-job"]
    assert "Jobs_migrate" not in filtered["global-job"] + filtered["replicated"]
    assert refused.status_code == BAD_REQUEST
    assert unchanged["jobs_rerun"] == []
    assert changed["jobs_rerun"] == ["Jobs_migrate"]


async def test_a_redeploy_naming_a_value_other_than_the_plans_is_refused_and_sends_nothing(
    admin_client: AsyncClient,
    admin_api: AsyncClient,  # noqa: F811
    swarm_stacks_world: World,  # noqa: F811
    swarm_host: SwarmEngine,  # noqa: F811
) -> None:
    world = swarm_stacks_world
    url = base(world)
    await create_shop(admin_client, world)
    planned = await plan_of(admin_api, url)
    swarm_host.requests.clear()
    target = f"{url}/{NAME}/redeploy"

    stale = [
        await admin_api.post(target, json=redeploy_body(planned, **{key: ZERO_DIGEST}))
        for key in ("expected_file_digest", "expected_inputs_digest", "expected_plan")
    ]

    assert [response.status_code for response in stale] == [CONFLICT] * 3
    assert {error_of(response)["reason"] for response in stale} == {"changed_since_review"}
    assert swarm_host.mutating() == []


async def test_a_redeploy_while_the_users_operation_slots_are_taken_answers_429_and_sends_nothing(
    admin_client: AsyncClient,
    admin_api: AsyncClient,  # noqa: F811
    swarm_stacks_world: World,  # noqa: F811
    swarm_host: SwarmEngine,  # noqa: F811
) -> None:
    world = swarm_stacks_world
    url = base(world)
    await create_shop(admin_client, world)
    planned = await plan_of(admin_api, url)
    jobs = world.app.state.runtime.engine.stack_jobs
    swarm_host.requests.clear()

    with jobs.reserve(ADMIN), jobs.reserve(ADMIN):
        refused = await admin_api.post(f"{url}/{NAME}/redeploy", json=redeploy_body(planned))

    assert refused.status_code == TOO_MANY
    assert error_of(refused)["reason"] == "too_many_operations"
    assert swarm_host.mutating() == []


async def test_a_network_that_differs_from_the_file_refuses_the_plan_naming_the_network(
    admin_client: AsyncClient,
    admin_api: AsyncClient,  # noqa: F811
    swarm_stacks_world: World,  # noqa: F811
    swarm_host: SwarmEngine,  # noqa: F811
) -> None:
    world = swarm_stacks_world
    await create_shop(admin_client, world)
    front = next(net for net in swarm_host.networks.values() if net["Name"] == "Shop_front")
    front["Internal"] = True

    refused = await admin_api.post(f"{base(world)}/{NAME}/plan", json={})

    assert refused.status_code == CONFLICT
    assert error_of(refused)["reason"] == "network_differs"
    assert error_of(refused)["fields"][0]["loc"] == ["compose", "networks.front"]


async def test_an_image_with_two_credential_sets_is_a_409_naming_both_until_one_is_chosen(
    admin_client: AsyncClient,
    admin_api: AsyncClient,  # noqa: F811
    swarm_stacks_world: World,  # noqa: F811
) -> None:
    world = swarm_stacks_world
    url = base(world)
    await make_set(admin_client, world, "alpha", default=True)
    await make_set(admin_client, world, "beta")
    first = await admin_client.post(
        f"/environments/{world.remote_id}/swarm/stacks/-/new",
        data=csrf_form(admin_client, name="Reg"),
        files={
            "compose_upload": (
                "c.yaml",
                f"services:\n  web:\n    image: {REGISTRY_IMAGE}\n".encode(),
            )
        },
    )
    assert first.status_code == CONFLICT
    choice = re.search(r'name="credential-0-choice" value="(\d+)"', first.text)
    assert choice is not None
    created = await admin_client.post(
        f"/environments/{world.remote_id}/swarm/stacks/-/new",
        data=csrf_form(
            admin_client,
            name="Reg",
            **{"credential-0-reference": REGISTRY_IMAGE, "credential-0-choice": choice.group(1)},
        ),
        files={
            "compose_upload": (
                "c.yaml",
                f"services:\n  web:\n    image: {REGISTRY_IMAGE}\n".encode(),
            )
        },
    )
    await settle_stack_job(world.app, job_id_of(created))
    async with world.app.state.runtime.database.session() as db:
        await db.execute("DELETE FROM image_credential_binding")

    asked = await admin_api.post(f"{url}/Reg/plan", json={})
    chosen_set = error_of(asked)["references"][0]["candidates"][0]["id"]
    chosen = await admin_api.post(
        f"{url}/Reg/plan",
        json={"credential_choices": {REGISTRY_IMAGE: {"credential_set_id": chosen_set}}},
    )

    assert asked.status_code == CONFLICT
    assert error_of(asked)["reason"] == "credential_choice_required"
    [reference] = error_of(asked)["references"]
    assert reference["reference"] == REGISTRY_IMAGE
    assert {candidate["name"] for candidate in reference["candidates"]} == {"alpha", "beta"}
    assert chosen.status_code == OK


async def test_a_token_reaches_the_stack_routes_only_as_a_user_who_may_change_the_stack(
    browsers: Browsers,
    admin_client: AsyncClient,
    admin_api: AsyncClient,  # noqa: F811
    user_api: AsyncClient,  # noqa: F811
    swarm_stacks_world: World,  # noqa: F811
    swarm_host: SwarmEngine,  # noqa: F811
) -> None:
    world = swarm_stacks_world
    url = base(world)
    await create_shop(admin_client, world)
    anonymous = browsers.open()
    forged = browsers.open()
    forged.headers.update(bearer("dkm_notatoken"))
    reads = [url, f"{url}/{NAME}"]
    writes = [
        (f"{url}/{NAME}/plan", {}),
        (f"{url}/{NAME}/redeploy", redeploy_body(await plan_of(admin_api, url))),
    ]
    swarm_host.requests.clear()

    anonymous_reads = [(await anonymous.get(path)).status_code for path in reads]
    forged_statuses = [(await forged.get(path)).status_code for path in reads] + [
        (await forged.post(path, json=body)).status_code for path, body in writes
    ]
    session_reads = [(await admin_client.get(path)).status_code for path in reads]
    hidden = [(await user_api.get(f"{url}/{NAME}")).status_code]
    empty = (await user_api.get(url)).json()["items"]
    panel = await admin_client.get(
        f"/environments/{world.remote_id}/swarm/stacks/{NAME}?tab=access"
    )
    await admin_client.post(
        f"/environments/{world.remote_id}/swarm/stacks/{NAME}/access",
        data=csrf_form(
            admin_client,
            visibility="restricted",
            access_level="read",
            add_users=STANDARD_USERNAME,
            expected_digest=digest_in(panel.text),
        ),
    )
    reader_read = await user_api.get(f"{url}/{NAME}")
    reader_writes = [(await user_api.post(path, json=body)).status_code for path, body in writes]

    assert anonymous_reads == [UNAUTHENTICATED] * len(reads)
    assert forged_statuses == [UNAUTHENTICATED] * (len(reads) + len(writes))
    assert session_reads == [UNAUTHENTICATED] * len(reads)
    assert hidden == [NOT_FOUND] and empty == []
    assert reader_read.status_code == OK and reader_read.json()["can_write"] is False
    assert reader_writes == [FORBIDDEN] * len(writes)
    assert swarm_host.mutating() == []


async def test_every_stack_route_answers_404_alike_for_a_name_that_is_not_a_managed_swarm_stack(
    admin_api: AsyncClient,  # noqa: F811
    world: World,
    swarm_host: SwarmEngine,  # noqa: F811
) -> None:
    async with world.app.state.runtime.database.session() as db:
        await seed_stack_rows(db, world.remote_id, (COMPOSE_TWIN, "compose"))
    swarm_host.add_service(namespaced_service(f"{UNMANAGED}_app", UNMANAGED))
    swarm_host.requests.clear()
    names = (UNMANAGED, COMPOSE_TWIN, "ghost", MALFORMED_NAME)

    answers = [
        response
        for name in names
        for response in (
            await admin_api.get(f"{base(world)}/{name}"),
            await admin_api.post(f"{base(world)}/{name}/plan", json={}),
            await admin_api.post(f"{base(world)}/{name}/redeploy", json=UNREVIEWED_BODY),
        )
    ]
    local = await admin_api.get(base(world, world.local_id))
    local_plan = await admin_api.post(f"{base(world, world.local_id)}/{NAME}/plan", json={})

    assert [response.status_code for response in answers] == [NOT_FOUND] * len(answers)
    assert {response.text for response in answers} == {answers[0].text}
    assert local.status_code == NOT_FOUND and local_plan.status_code == NOT_FOUND
    assert swarm_host.mutating() == []


async def test_the_list_pages_by_name_filters_and_leaves_out_compose_stacks_and_namespaces(
    admin_api: AsyncClient,  # noqa: F811
    world: World,
    swarm_host: SwarmEngine,  # noqa: F811
) -> None:
    async with world.app.state.runtime.database.session() as db:
        await seed_stack_rows(
            db,
            world.remote_id,
            ("alpha", "swarm"),
            ("bravo", "swarm"),
            ("charlie", "swarm"),
            (COMPOSE_TWIN, "compose"),
        )
    swarm_host.add_service(namespaced_service(f"{UNMANAGED}_app", UNMANAGED))
    url = base(world)

    first = (await admin_api.get(url, params={"limit": 2})).json()
    second = (await admin_api.get(url, params={"limit": 2, "cursor": first["next_cursor"]})).json()
    filtered = (await admin_api.get(url, params={"q": "RAV"})).json()
    forged = await admin_api.get(url, params={"cursor": "not-a-cursor"})
    over = await admin_api.get(url, params={"limit": MAX_PAGE_SIZE + 1})
    zero = await admin_api.get(url, params={"limit": 0})

    assert [item["name"] for item in first["items"]] == ["alpha", "bravo"]
    assert [item["name"] for item in second["items"]] == ["charlie"]
    assert second["next_cursor"] is None
    assert [item["name"] for item in filtered["items"]] == ["bravo"]
    assert forged.status_code == BAD_REQUEST
    assert error_of(forged)["fields"][0]["loc"] == ["query", "cursor"]
    assert over.status_code == UNPROCESSABLE and zero.status_code == UNPROCESSABLE


async def test_a_body_with_an_unknown_field_or_a_malformed_digest_is_refused_before_any_work(
    admin_api: AsyncClient,  # noqa: F811
    world: World,
    swarm_host: SwarmEngine,  # noqa: F811
) -> None:
    async with world.app.state.runtime.database.session() as db:
        await seed_stack_rows(db, world.remote_id, ("alpha", "swarm"))
    swarm_host.requests.clear()
    url = f"{base(world)}/alpha"

    statuses = [
        (await admin_api.post(f"{url}/plan", json={"pull": True})).status_code,
        (
            await admin_api.post(f"{url}/redeploy", json=UNREVIEWED_BODY | {"pull": True})
        ).status_code,
        (
            await admin_api.post(
                f"{url}/redeploy", json=UNREVIEWED_BODY | {"expected_plan": "short"}
            )
        ).status_code,
        (await admin_api.post(f"{url}/redeploy", json={})).status_code,
    ]

    assert statuses == [UNPROCESSABLE] * len(statuses)
    assert swarm_host.requests == []


STACK_ROUTES = {
    "plan": ("post", f"{ENVIRONMENTS}/swarm/stacks/{{name}}/plan"),
    "redeploy": ("post", f"{ENVIRONMENTS}/swarm/stacks/{{name}}/redeploy"),
}


def _rejected(reason: str) -> StackRejected:
    return StackRejected({"stack": "refused"}, reason)


def _failed(reason: str) -> StackOperationFailed:
    return StackOperationFailed(reason, "failed")


def _unavailable() -> ComposeNotReady:
    return ComposeNotReady(message="Compose is not usable.")


def _unsupported() -> ComposeNotReady:
    return ComposeNotReady(installed="v2.1.0", required="v2.32.0", message="Compose is too old.")


async def _no_offers(*_arguments: object) -> tuple[()]:
    return ()


SERVICES: Any = SimpleNamespace(
    swarm_actions=SimpleNamespace(describe_busy=_busy_view),
    queries=SimpleNamespace(credential_offers=_no_offers),
)


BOTH = ("plan", "redeploy")
REDEPLOY_ONLY = ("redeploy",)
SWARM_REFUSALS: list[tuple[str, Callable[[], ProductError], tuple[str, ...]]] = [
    *[
        (f"rejected {reason}", partial(_rejected, reason), BOTH)
        for reason in (
            "invalid",
            "invalid_compose",
            "port_range_too_large",
            "refused_construct",
            "secret_in_config",
            "restricted",
            "network_differs",
            "port_in_use",
            "secrets_unreadable",
            "credential_choice_required",
            "credential_unavailable",
        )
    ],
    ("preexisting objects", lambda: PreexistingObjects(["network web"]), BOTH),
    ("changed since review", ChangedSinceReview, REDEPLOY_ONLY),
    ("stack busy", StackBusy, BOTH),
    ("compose unavailable", _unavailable, BOTH),
    ("compose too old", _unsupported, BOTH),
    ("object busy", _busy, REDEPLOY_ONLY),
    ("self protected", lambda: SelfProtected.stack("Shop"), REDEPLOY_ONLY),
    ("too many jobs", lambda: TooManyStackJobs("user"), REDEPLOY_ONLY),
    *[
        (f"failed {reason}", partial(_failed, reason), REDEPLOY_ONLY)
        for reason in (
            "changed_since_review",
            "preexisting_objects",
            "outcome_unknown",
            "unreachable",
            "not_swarm_manager",
            "restricted",
            "engine_rejected",
            "credentials",
            "engine",
            "unsupported",
        )
    ],
    *[(f"environment {kind}", partial(EnvironmentUnavailable, kind), BOTH) for kind in HOST_KINDS],
]
SWARM_CASES = [
    pytest.param(build, STACK_ROUTES[route], id=f"{name} on {route}")
    for name, build, routes in SWARM_REFUSALS
    for route in routes
]


@pytest.mark.parametrize(("build", "route"), SWARM_CASES)
async def test_a_swarm_stack_refusal_carries_a_reason_the_route_declares_for_its_status(
    build: Callable[[], ProductError], route: tuple[str, str]
) -> None:
    response = await _attempt(_raising(build()), None, SERVICES, 1)  # type: ignore[arg-type]
    assert isinstance(response, JSONResponse)

    reason = _body(response).get("reason")

    assert reason in declared_reasons(route, response.status_code)


@pytest.mark.parametrize("route", ["plan", "redeploy"])
@pytest.mark.parametrize("value", [True, "true", 1])
async def test_plan_and_redeploy_refuse_orphan_removal_and_a_non_boolean_value(
    admin_client: AsyncClient,
    admin_api: AsyncClient,  # noqa: F811
    swarm_stacks_world: World,  # noqa: F811
    swarm_host: SwarmEngine,  # noqa: F811
    route: str,
    value: object,
) -> None:
    url = base(swarm_stacks_world)
    await create_shop(admin_client, swarm_stacks_world)
    planned = await plan_of(admin_api, url)
    body = (
        {"remove_orphans": value}
        if route == "plan"
        else redeploy_body(planned, remove_orphans=value)
    )
    swarm_host.requests.clear()

    response = await admin_api.post(f"{url}/{NAME}/{route}", json=body)

    error = response.json()["error"]
    if value is True:
        assert response.status_code == BAD_REQUEST and error["reason"] == "invalid"
        assert error["fields"][0]["loc"] == ["body", "remove_orphans"]
    else:
        assert response.status_code == UNPROCESSABLE
    assert swarm_host.mutating() == []
