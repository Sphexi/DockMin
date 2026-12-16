"""SwarmStackRestart: the order, scope, refusals and row of a Swarm stack's automated restart."""

from typing import Any

import pytest

from app.auth.errors import (
    PermissionDenied,
    ResourceNotFound,
    SelfIdentityIncomplete,
    SelfProtected,
)
from app.services.activity import ActivityRecorder, UserActor
from app.services.object_inspector import EngineObjectInspector
from app.services.object_locks import LockHolder, ObjectBusy, ObjectKey
from app.services.stack_deploy import ChangedSinceReview
from app.services.swarm_service_views import ServiceRefused
from app.services.swarm_stack_restart import PlannedMember, SwarmStackRestart
from app.wiring.access import build_access_services, build_host_clients
from app.wiring.swarm import build_swarm_services
from tests.access_support import ADMIN, ENV_A
from tests.automation_support import authority_context, event_rows
from tests.docker_engine.fake_engine import json_reply
from tests.self_support import INCOMPLETE_IDENTITIES, Held, home_identity
from tests.stack_support import Rig
from tests.swarm_stack_support import StackDaemon, namespaced_service, seed_swarm_stack

STACK = "shop"
SUBSYSTEM = "stack-restarter"
NOTE: dict[str, Any] = {"trigger": "schedule"}
JOB_MODE = {"Mode": {"ReplicatedJob": {"MaxConcurrent": 1, "TotalCompletions": 1}}}
NO_REPLICAS = {"Mode": {"Replicated": {"Replicas": 0}}}
SHORT_WAIT = 0.05
API, DB, WEB = "shop_api", "shop_db", "shop_web"


def daemon_of(rig: Rig) -> StackDaemon:
    return rig.host  # type: ignore[return-value]


def add(daemon: StackDaemon, name: str, **fields: Any) -> str:
    return daemon.add_service(namespaced_service(name, STACK, **fields))


def planned(daemon: StackDaemon, *ids: str) -> list[PlannedMember]:
    return [
        PlannedMember(
            sid, daemon.services[sid]["Spec"]["Name"], daemon.services[sid]["Version"]["Index"]
        )
        for sid in ids
    ]


def restart_of(rig: Rig, held: Held | None = None) -> SwarmStackRestart:
    recorder = ActivityRecorder(rig.db, rig.clock)
    inspector = EngineObjectInspector(build_host_clients(rig.db, rig.runtime, rig.engine))
    access = build_access_services(rig.db, rig.runtime, inspector, recorder)
    return build_swarm_services(
        rig.db,
        rig.database,
        rig.runtime,
        rig.engine,
        rig.registry.registries,
        access,
        inspector,
        recorder,
        self_identity=held,
    ).stack_restart


async def run(rig: Rig, members: list[PlannedMember], **options: Any) -> Any:
    held = options.pop("held", None)
    context = await authority_context(
        rig.db, rig.clock, rig.engine.locks, environment_id=ENV_A, subsystem=SUBSYSTEM, **options
    )
    return await restart_of(rig, held).restart(
        context.authority(), ENV_A, STACK, members=members, note=NOTE
    )


async def seeded(rig: Rig) -> StackDaemon:
    await seed_swarm_stack(rig, name=STACK)
    return daemon_of(rig)


def sends(daemon: StackDaemon) -> list[str]:
    return [entry for entry in daemon.mutating() if entry.endswith("/update")]


async def test_each_running_member_is_force_updated_in_name_order_and_one_row_names_them(
    swarm_stack_rig: Rig,
) -> None:
    rig = swarm_stack_rig
    daemon = await seeded(rig)
    web, api = add(daemon, WEB), add(daemon, API)
    add(daemon, "shop_batch", **JOB_MODE)
    add(daemon, "shop_idle", **NO_REPLICAS)
    before = {sid: daemon.services[sid]["Version"]["Index"] for sid in (web, api)}

    outcome = await run(rig, planned(daemon, web, api))

    assert outcome.force_updated == (f"service/{API}", f"service/{WEB}")
    assert sends(daemon) == [f"POST /services/{api}/update", f"POST /services/{web}/update"]
    assert {daemon.services[sid]["Spec"]["TaskTemplate"]["ForceUpdate"] for sid in (web, api)} == {
        1
    }
    assert all(daemon.services[sid]["Version"]["Index"] > before[sid] for sid in (web, api))
    [row] = await event_rows(rig.db, "stack_restarted")
    assert (row["result"], row["actor_subsystem"], row["target_id"]) == (
        "success",
        SUBSYSTEM,
        STACK,
    )
    detail = row["detail"]
    assert detail["kind"] == "swarm" and detail["trigger"] == "schedule"
    assert (detail["services"], detail["force_updated_count"]) == (2, 2)
    assert detail["force_updated"] == f"service/{API},service/{WEB}"
    assert (detail["jobs_left"], detail["scaled_to_zero_left"]) == (1, 1)
    assert rig.engine.locks.holder_of(ObjectKey(ENV_A, "stack", STACK)) is None
    assert rig.engine.locks.holder_of(ObjectKey(ENV_A, "service", web)) is None


async def test_a_stack_is_restarted_only_by_an_automation_run(swarm_stack_rig: Rig) -> None:
    rig = swarm_stack_rig
    daemon = await seeded(rig)
    web = add(daemon, WEB)

    with pytest.raises(TypeError):
        await restart_of(rig).restart(ADMIN, ENV_A, STACK, members=planned(daemon, web), note=NOTE)

    assert sends(daemon) == [] and await event_rows(rig.db, "stack_restarted") == []


@pytest.mark.parametrize("drift", ["version_moved", "service_added", "service_scaled_to_zero"])
async def test_a_member_set_or_version_that_differs_from_the_plan_refuses_before_any_send(
    swarm_stack_rig: Rig, drift: str
) -> None:
    rig = swarm_stack_rig
    daemon = await seeded(rig)
    web, api = add(daemon, WEB), add(daemon, API)
    members = planned(daemon, web, api)
    match drift:
        case "version_moved":
            daemon.services[web]["Version"]["Index"] += 1
        case "service_added":
            add(daemon, DB)
        case "service_scaled_to_zero":
            daemon.services[api]["Spec"]["Mode"] = NO_REPLICAS["Mode"]

    with pytest.raises(ChangedSinceReview):
        await run(rig, members)

    assert sends(daemon) == []
    [row] = await event_rows(rig.db, "stack_restarted")
    assert (row["result"], row["detail"]["reason"]) == ("failure", "changed_since_review")


async def test_a_refused_send_stops_the_sequence_and_the_row_names_the_failed_service(
    swarm_stack_rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = swarm_stack_rig
    daemon = await seeded(rig)
    web, api, db = add(daemon, WEB), add(daemon, API), add(daemon, DB)
    update = daemon._service_update

    def refusing(service: Any, query: Any, body: Any, headers: Any) -> Any:
        if service["ID"] == db:
            return json_reply({"message": "engine detail"}, 400)
        return update(service, query, body, headers)

    monkeypatch.setattr(daemon, "_service_update", refusing)

    with pytest.raises(ServiceRefused):
        await run(rig, planned(daemon, web, api, db))

    assert [s.rsplit("/", 2)[1] for s in sends(daemon)] == [api, db]
    [row] = await event_rows(rig.db, "stack_restarted")
    detail = row["detail"]
    assert (row["result"], detail["reason"]) == ("failure", "engine_rejected")
    assert detail["failed_object"] == f"service/{DB}"
    assert (detail["force_updated"], detail["services"]) == (f"service/{API}", 1)


async def test_a_stack_holding_the_service_dockmin_runs_in_is_refused_without_a_send(
    swarm_stack_rig: Rig,
) -> None:
    rig = swarm_stack_rig
    daemon = await seeded(rig)
    web, api = add(daemon, WEB), add(daemon, API, **{"Mode": NO_REPLICAS["Mode"]})
    held = Held(home_identity(swarm_service=api))

    with pytest.raises(SelfProtected):
        await run(rig, planned(daemon, web), held=held)

    assert sends(daemon) == []
    [row] = await event_rows(rig.db, "stack_restarted")
    assert row["detail"]["reason"] == "self_protected"


async def test_a_stack_is_not_restarted_while_the_service_dockmin_runs_as_is_unknown(
    swarm_stack_rig: Rig,
) -> None:
    rig = swarm_stack_rig
    daemon = await seeded(rig)
    web = add(daemon, WEB)
    held = Held(INCOMPLETE_IDENTITIES["environment-unreadable"])

    with pytest.raises(SelfIdentityIncomplete):
        await run(rig, planned(daemon, web), held=held)

    assert sends(daemon) == []
    [row] = await event_rows(rig.db, "stack_restarted")
    assert row["detail"]["reason"] == "self_identity_incomplete"


async def test_a_run_that_may_not_write_the_stack_sends_nothing(swarm_stack_rig: Rig) -> None:
    rig = swarm_stack_rig
    daemon = await seeded(rig)
    web = add(daemon, WEB)
    stack_key = ObjectKey(ENV_A, "stack", STACK)

    with pytest.raises(PermissionDenied):
        await run(rig, planned(daemon, web), allow=lambda key: key != stack_key)

    assert sends(daemon) == []


async def test_a_member_a_user_holds_past_the_wait_refuses_the_run_without_a_row(
    swarm_stack_rig: Rig,
) -> None:
    rig = swarm_stack_rig
    daemon = await seeded(rig)
    web = add(daemon, WEB)
    holder = LockHolder(UserActor.of(ADMIN), "admin-user", "redeploy")

    async with rig.engine.locks.hold(ObjectKey(ENV_A, "service", web), holder):
        with pytest.raises(ObjectBusy):
            await run(rig, planned(daemon, web), lock_wait=SHORT_WAIT)

    assert sends(daemon) == [] and await event_rows(rig.db, "stack_restarted") == []


async def test_a_name_that_is_no_stored_swarm_stack_is_not_found(swarm_stack_rig: Rig) -> None:
    rig = swarm_stack_rig
    daemon = daemon_of(rig)
    web = add(daemon, WEB)

    with pytest.raises(ResourceNotFound):
        await run(rig, planned(daemon, web))

    assert sends(daemon) == []
