"""stack-restarter: scheduled restarts of containers, Compose stacks, Swarm services and stacks."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest

from app.auth.errors import ValidationFailed
from app.config import Settings
from app.db.repositories.resource_control import canonical_stack_key
from app.self_identity import SelfIdentity
from app.services.access import ResourceKey
from app.services.activity import ActivityRecorder, UserActor
from app.services.object_locks import LockHolder, ObjectKey
from app.services.resource_controls import ControlSpec
from app.subsystems.selectors import NOT_OFFERED, NOT_SWARM
from app.subsystems.stack_restarter import StackRestarter
from tests.access_support import ADMIN, ENV_A, PEER_ID, STANDARD, digest_of
from tests.automation_support import STACK_RESTARTER, Subject, counts, detail_of
from tests.docker_engine.fake_engine import Refuse, json_reply
from tests.docker_engine.swarm_engine import plain_spec
from tests.environment_passes import passed
from tests.self_support import INCOMPLETE_IDENTITIES, Held, home_identity
from tests.stack_support import Rig, project_box, read_records, seed_stack_row
from tests.swarm_stack_support import StackDaemon, namespaced_service, seed_swarm_stack

SHOP = "shop"
ALPHA = "alpha"
ALPHA_DB_BOX, ALPHA_WEB_BOX = 3, 4
WEB_ID = f"{0xB0001:064x}"
DB_ID = f"{0xB0002:064x}"
CACHE_ID = f"{0xB0003:064x}"
DB_BOX, WEB_BOX = 1, 2
LATE_BOX = 5
SETTLE_SECONDS = 5
EXPECTED_ORDER = [["stop", "db", "web"], ["start", "db", "web"]]
STACK_RESTARTED = "stack_restarted"
RESTARTED = "container_restarted"


def container(*names: str) -> dict[str, Any]:
    return {"kind": "container", "names": list(names)}


def stack(*names: str) -> dict[str, Any]:
    return {"kind": "stack", "names": list(names or (SHOP,))}


def shop_file(record: Path, *, start_fails: bool = False) -> str:
    failure = "  start: fail\n" if start_fails else ""
    return (
        "services:\n"
        "  db:\n    image: nginx:1\n"
        "  web:\n    image: nginx:1\n    depends_on: [db]\n"
        f"x-fake:\n  record: {record}\n{failure}"
    )


def verbs(record: Path) -> list[list[str]]:
    """Return the Compose command and service arguments of each stop and start the stub saw."""
    found = []
    for call in read_records(record):
        argv = call["argv"]
        start = argv.index("--env-file") + 2
        if argv[start] == "--profile":
            start += 2
        if argv[start] in {"stop", "start", "restart"}:
            found.append(argv[start:])
    return found


async def seed_shop(
    restarter: Subject, record: Path, *, state: str = "running", **options: Any
) -> None:
    rig = restarter.rig
    await seed_stack_row(rig, ENV_A, SHOP, shop_file(record), **options)
    project_box(rig.host, DB_BOX, SHOP, "db", state=state)
    project_box(rig.host, WEB_BOX, SHOP, "web", state=state)


@pytest.fixture
def record(tmp_path: Path) -> Path:
    return tmp_path / "compose-record.jsonl"


def member_key(restarter: Subject, number: int) -> ObjectKey:
    box = next(b for b in restarter.host.boxes.values() if b.name.endswith(f"-{number}"))
    return ObjectKey(ENV_A, "container", box.id)


async def test_a_container_target_is_restarted_by_the_subsystem_under_its_rule(
    restarter: Subject,
) -> None:
    restarter.host.add(WEB_ID, "web")
    rule_id, job = await restarter.rule(container("web"), name="Nightly web")

    result = await restarter.run(job)

    assert (result.outcome, result.attempted) == ("success", 1)
    assert counts(result) == {
        "restarted": 1,
        "target_kind": "container",
        "targets": "web",
        "target_outcomes": "web: done",
    }
    assert restarter.host.verbs() == ["restart"]
    [row] = restarter.events(RESTARTED)
    assert (row["actor_type"], row["actor_subsystem"], row["rule_id"]) == (
        "subsystem",
        STACK_RESTARTER,
        rule_id,
    )
    assert row["job_run_id"] is not None
    assert detail_of(row)["trigger"] == "schedule"
    assert detail_of(row)["rule_name"] == "Nightly web"


async def test_a_stack_is_restarted_by_stopping_then_starting_its_running_services(
    restarter: Subject, record: Path
) -> None:
    await seed_shop(restarter, record)
    rule_id, job = await restarter.rule(stack(), name="Nightly shop")

    result = await restarter.run(job)

    assert (result.outcome, result.attempted) == ("success", 1)
    assert counts(result) == {
        "restarted": 1,
        "target_kind": "stack",
        "services": 2,
        "targets": SHOP,
        "target_outcomes": f"{SHOP}: done",
    }
    assert verbs(record) == EXPECTED_ORDER
    assert {box.state for box in restarter.host.boxes.values()} == {"running"}
    [row] = restarter.events(STACK_RESTARTED)
    assert (row["actor_subsystem"], row["rule_id"], row["target_id"], row["result"]) == (
        STACK_RESTARTER,
        rule_id,
        SHOP,
        "success",
    )
    detail = detail_of(row)
    assert detail["method"] == "stop_start"
    assert detail["services"] == "db,web"
    assert (detail["stop_exit_code"], detail["exit_code"]) == (0, 0)
    assert detail["rule_name"] == "Nightly shop"
    assert "phase" not in detail
    assert {event["actor_subsystem"] for event in restarter.events()} == {STACK_RESTARTER}


async def test_only_the_services_that_run_are_named_to_compose(
    restarter: Subject, record: Path
) -> None:
    await seed_shop(restarter, record)
    next(b for b in restarter.host.boxes.values() if b.name.endswith(f"-{DB_BOX}")).state = "exited"
    _, job = await restarter.rule(stack())

    await restarter.run(job)

    assert verbs(record) == [["stop", "web"], ["start", "web"]]
    assert all("restart" not in call for call in verbs(record))


@pytest.mark.parametrize("selector", [container("web"), stack()])
async def test_a_target_that_is_not_running_is_left_alone(
    restarter: Subject, record: Path, selector: dict[str, Any]
) -> None:
    restarter.host.add(WEB_ID, "web", state="exited")
    await seed_shop(restarter, record, state="exited")
    _, job = await restarter.rule(selector)

    result = await restarter.run(job)

    assert (result.outcome, result.attempted) == ("success", 0)
    assert counts(result)["not_running"] == 1
    assert restarter.host.mutations() == []
    assert read_records(record) == []
    assert restarter.subsystem_events() == []


@pytest.mark.parametrize(
    ("selector", "stopped"),
    [
        (container("web"), ObjectKey(ENV_A, "container", WEB_ID)),
        (stack(), ObjectKey(ENV_A, "stack", canonical_stack_key(SHOP))),
    ],
)
async def test_a_target_a_user_just_stopped_is_skipped_as_suppressed_not_reported_as_not_running(
    restarter: Subject, record: Path, selector: dict[str, Any], stopped: ObjectKey
) -> None:
    restarter.host.add(WEB_ID, "web", state="exited")
    await seed_shop(restarter, record, state="exited")
    restarter.suppressions.note(stopped)
    _, job = await restarter.rule(selector)

    result = await restarter.run(job)

    assert (result.outcome, result.reason) == ("skipped", "suppressed")
    assert restarter.host.mutations() == []


async def test_a_failed_start_is_recorded_with_its_phase_and_the_next_run_starts_what_was_left(
    restarter: Subject, record: Path
) -> None:
    await seed_shop(restarter, record)
    _, job = await restarter.rule(stack())
    restarter.scheduling.sql(
        "UPDATE stack SET compose_file = ?", (shop_file(record, start_fails=True),)
    )

    failed = await restarter.run(job)
    restarter.scheduling.sql("UPDATE stack SET compose_file = ?", (shop_file(record),))
    restarter.advance(SETTLE_SECONDS)
    resumed = await restarter.run(job)

    assert failed.outcome == "failure"
    [first, second] = restarter.events(STACK_RESTARTED)
    assert first["result"] == "failure"
    assert {key: detail_of(first)[key] for key in ("phase", "method", "stop_exit_code")} == {
        "phase": "start",
        "method": "stop_start",
        "stop_exit_code": 0,
    }
    assert (detail_of(first)["exit_code"], detail_of(first)["unstarted"]) == (1, "db,web")
    assert resumed.outcome == "success"
    assert second["result"] == "success"
    assert detail_of(second)["services"] == "db,web"
    assert {box.state for box in restarter.host.boxes.values()} == {"running"}


async def test_a_users_action_on_the_stack_ends_the_obligation_to_start_what_was_left(
    restarter: Subject, record: Path
) -> None:
    await seed_shop(restarter, record)
    _, job = await restarter.rule(stack())
    restarter.scheduling.sql(
        "UPDATE stack SET compose_file = ?", (shop_file(record, start_fails=True),)
    )
    await restarter.run(job)
    restarter.advance(SETTLE_SECONDS)
    async with restarter.database.session() as db:
        await ActivityRecorder(db, restarter.clock).record_event(
            UserActor.of(ADMIN),
            action="stack_stopped",
            target_type="stack",
            target_id=SHOP,
            environment_id=ENV_A,
            result="success",
        )
    restarter.advance(6 * 60)

    result = await restarter.run(job)

    assert counts(result)["not_running"] == 1
    assert len(restarter.events(STACK_RESTARTED)) == 1


async def test_a_restart_the_host_refuses_is_a_failure_with_a_row_for_the_container(
    restarter: Subject,
) -> None:
    restarter.host.add(WEB_ID, "web")
    restarter.host.fail("restart", 500)
    _, job = await restarter.rule(container("web"))

    result = await restarter.run(job)

    assert (result.outcome, result.attempted) == ("failure", 1)
    [row] = restarter.events(RESTARTED)
    assert row["result"] == "failure"


@pytest.mark.parametrize("dry", [True, False])
async def test_a_stack_target_without_compose_fails_the_run(
    restarter: Subject, record: Path, dry: bool
) -> None:
    await seed_shop(restarter, record)
    _, job = await restarter.rule(stack())
    restarter.rig.engine.compose = None

    result = await restarter.run(job, dry=dry)

    assert (result.outcome, result.reason) == ("failure", "compose_unavailable")
    assert restarter.subsystem_events() == []


@pytest.mark.parametrize(
    ("selector", "kind"),
    [(container("ghost"), None), (stack("ghost"), None), (stack(SHOP), "swarm")],
)
async def test_a_target_that_is_gone_or_is_a_swarm_stack_in_a_standalone_environment_is_missing(
    restarter: Subject, record: Path, selector: dict[str, Any], kind: str | None
) -> None:
    if kind is not None:
        await seed_shop(restarter, record)
        restarter.scheduling.sql("UPDATE stack SET kind = ?", (kind,))
    _, job = await restarter.rule(selector)

    result = await restarter.run(job)

    assert (result.outcome, result.reason) == ("failure", "target_missing")
    assert restarter.host.mutations() == []


async def test_a_swarm_task_container_is_never_restarted(restarter: Subject) -> None:
    restarter.host.add(WEB_ID, "web", labels={"com.docker.swarm.service.id": "svc"})
    _, job = await restarter.rule(container("web"))

    result = await restarter.run(job)

    assert (result.outcome, result.attempted) == ("success", 0)
    assert counts(result)["swarm_managed"] == 1
    assert restarter.host.mutations() == []


@pytest.mark.parametrize("target", ["container", "stack"])
async def test_a_dry_run_reports_the_restart_and_changes_nothing(
    restarter: Subject, record: Path, target: str
) -> None:
    restarter.host.add(WEB_ID, "web")
    await seed_shop(restarter, record)
    selector = container("web") if target == "container" else stack()
    _, job = await restarter.rule(selector, enabled=False)
    expected = "web" if target == "container" else f"stack {SHOP}"

    result = await restarter.run(job, dry=True)

    assert result.outcome == "success"
    assert counts(result)["would_restart"] == expected
    assert counts(result)["would_restart_count"] == 1
    assert restarter.host.mutations() == []
    assert read_records(record) == []
    assert restarter.events() == []


async def test_a_dry_run_forecasts_a_target_a_user_holds(restarter: Subject) -> None:
    restarter.host.add(WEB_ID, "web")
    _, job = await restarter.rule(container("web"))
    holder = LockHolder(UserActor.of(ADMIN), "admin-user", "stop")

    async with restarter.rig.engine.locks.hold(ObjectKey(ENV_A, "container", WEB_ID), holder):
        result = await restarter.run(job, dry=True)

    assert (result.outcome, result.reason) == ("skipped", "object_busy")


async def test_a_recent_user_action_on_the_container_or_a_member_of_the_stack_skips_the_run(
    restarter: Subject, record: Path
) -> None:
    restarter.host.add(WEB_ID, "web")
    await seed_shop(restarter, record)
    _, container_job = await restarter.rule(container("web"), name="container")
    _, stack_job = await restarter.rule(stack(), name="stack")
    restarter.suppressions.note(ObjectKey(ENV_A, "container", WEB_ID))
    restarter.suppressions.note(member_key(restarter, WEB_BOX))

    first = await restarter.run(container_job)
    second = await restarter.run(stack_job)

    assert [(r.outcome, r.reason) for r in (first, second)] == [("skipped", "suppressed")] * 2
    assert restarter.host.mutations() == []
    assert restarter.events() == []


async def test_a_member_a_user_acts_on_while_the_run_waits_for_the_stack_lock_ends_the_run(
    restarter: Subject, record: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seed_shop(restarter, record)
    _, job = await restarter.rule(stack())
    locks = restarter.rig.engine.locks
    real_hold = locks.hold
    member = member_key(restarter, WEB_BOX)

    @asynccontextmanager
    async def user_acts_during_the_wait(
        key: ObjectKey, holder: LockHolder, *, wait: float = 0.0
    ) -> AsyncIterator[None]:
        async with real_hold(key, holder, wait=wait):
            if key.object_type == "stack":
                restarter.suppressions.note(member)
            yield

    monkeypatch.setattr(locks, "hold", user_acts_during_the_wait)

    result = await restarter.run(job)

    assert (result.outcome, result.reason) == ("skipped", "suppressed")
    assert read_records(record) == []
    assert restarter.events() == []


async def test_a_stack_a_user_holds_past_the_wait_skips_the_run_without_a_row(
    restarter: Subject, record: Path
) -> None:
    await seed_shop(restarter, record)
    _, job = await restarter.rule(stack())
    restarter.subsystem.lock_wait = 0.05  # type: ignore[misc]
    holder = LockHolder(UserActor.of(ADMIN), "admin-user", "redeploy")

    async with restarter.rig.engine.locks.hold(ObjectKey(ENV_A, "stack", SHOP), holder):
        result = await restarter.run(job)

    assert (result.outcome, result.reason) == ("skipped", "object_busy")
    assert counts(result)["holder_action"] == "redeploy"
    assert restarter.events() == []


async def test_a_container_the_owner_cannot_see_is_reported_as_missing_and_left_alone(
    restarter: Subject,
) -> None:
    restarter.host.add(WEB_ID, "web")
    _, job = await restarter.rule(container("web"), owner=STANDARD.user_id)

    result = await restarter.run(job)

    assert (result.outcome, result.reason) == ("failure", "target_missing")
    assert restarter.host.mutations() == []
    assert restarter.subsystem_events() == []


async def test_a_container_the_owner_can_only_read_fails_as_permission_denied(
    restarter: Subject,
) -> None:
    restarter.host.add(WEB_ID, "web")
    await restarter.grant(WEB_ID, PEER_ID, access_level="read", user_ids=(STANDARD.user_id,))
    _, job = await restarter.rule(container("web"), owner=STANDARD.user_id)

    result = await restarter.run(job)

    assert (result.outcome, result.reason) == ("failure", "permission_denied")
    assert restarter.host.mutations() == []


async def test_a_disabled_owner_cannot_have_anything_restarted(restarter: Subject) -> None:
    restarter.host.add(WEB_ID, "web")
    _, job = await restarter.rule(container("web"))
    await restarter.rig.db.execute("UPDATE user SET is_enabled = 0 WHERE id = ?", (ADMIN.user_id,))

    result = await restarter.run(job)

    assert (result.outcome, result.reason) == ("failure", "owner_access_lost")
    assert restarter.host.mutations() == []


async def test_a_standard_owner_is_refused_a_stack_with_a_member_they_may_not_change(
    restarter: Subject, record: Path
) -> None:
    await seed_shop(restarter, record, owner_user_id=STANDARD.user_id)
    await restarter.grant(member_key(restarter, WEB_BOX).object_id, PEER_ID)
    _, job = await restarter.rule(stack(), owner=STANDARD.user_id)

    result = await restarter.run(job)

    assert (result.outcome, result.reason) == ("failure", "permission_denied")
    assert read_records(record) == []
    assert restarter.subsystem_events() == []
    stack_key = ObjectKey(ENV_A, "stack", canonical_stack_key(SHOP))
    assert await restarter.suppressions.lookup_lifecycle(stack_key, restarter.rig.db) is None


async def test_an_unreachable_host_skips_the_run(restarter: Subject) -> None:
    restarter.host.add(WEB_ID, "web")
    restarter.host.route("GET", "/containers/json", Refuse())
    _, job = await restarter.rule(container("web"))

    result = await restarter.run(job)

    assert (result.outcome, result.reason) == ("skipped", "environment_unreachable")


@pytest.mark.parametrize("selector", [container("web"), stack()])
async def test_a_host_that_answers_with_an_error_fails_the_run_under_one_reason(
    restarter: Subject, record: Path, selector: dict[str, Any]
) -> None:
    await seed_shop(restarter, record)
    restarter.host.add(WEB_ID, "web")
    restarter.host.listing_status = 500
    _, job = await restarter.rule(selector)

    result = await restarter.run(job)

    assert (result.outcome, result.reason) == ("failure", "engine_error")
    assert restarter.host.mutations() == []


async def test_a_service_target_in_a_standalone_environment_fails_as_target_missing(
    restarter: Subject,
) -> None:
    _, job = await restarter.rule({"kind": "service", "names": ["web"]})

    result = await restarter.run(job)

    assert (result.outcome, result.reason) == ("failure", "target_missing")
    assert restarter.events() == [] and restarter.host.mutations() == []


async def test_several_containers_are_restarted_in_list_order_and_a_missing_name_is_reported(
    restarter: Subject,
) -> None:
    restarter.host.add(WEB_ID, "web")
    restarter.host.add(DB_ID, "db")
    _, job = await restarter.rule(container("web", "ghost", "db"))

    result = await restarter.run(job)

    assert (result.outcome, result.attempted) == ("success", 2)
    assert counts(result) == {
        "restarted": 2,
        "target_kind": "container",
        "targets": "db, web",
        "target_outcomes": "db: done, web: done",
        "not_found": 1,
        "not_found_names": "ghost",
    }
    assert restarter.restarted() == [DB_ID, WEB_ID]
    assert [row["target_id"] for row in restarter.events(RESTARTED)] == [DB_ID, WEB_ID]


async def test_a_container_that_fails_to_restart_does_not_stop_the_others(
    restarter: Subject,
) -> None:
    restarter.host.add(WEB_ID, "web")
    restarter.host.add(DB_ID, "db")
    restarter.host.fail("restart", 500, target=DB_ID)
    _, job = await restarter.rule(container("db", "web"))

    result = await restarter.run(job)

    assert (result.outcome, result.attempted) == ("partial", 2)
    detail = counts(result)
    assert (detail["restarted"], detail["failed"]) == (1, 1)
    assert detail["target_outcomes"].startswith("db: failed (")
    assert detail["target_outcomes"].endswith(", web: done")
    assert [row["result"] for row in restarter.events(RESTARTED)] == ["failure", "success"]


async def test_a_suppressed_container_among_several_is_counted_and_the_others_are_restarted(
    restarter: Subject,
) -> None:
    restarter.host.add(WEB_ID, "web")
    restarter.host.add(DB_ID, "db")
    restarter.suppressions.note(ObjectKey(ENV_A, "container", DB_ID))
    _, job = await restarter.rule(container("db", "web"))

    result = await restarter.run(job)

    assert (result.outcome, result.attempted) == ("success", 1)
    detail = counts(result)
    assert (detail["restarted"], detail["suppressed"]) == (1, 1)
    assert detail["target_outcomes"] == "db: suppressed, web: done"
    assert restarter.restarted() == [WEB_ID]


async def test_a_dry_run_over_several_containers_lists_the_ones_found_and_changes_nothing(
    restarter: Subject,
) -> None:
    restarter.host.add(WEB_ID, "web")
    restarter.host.add(DB_ID, "db")
    _, job = await restarter.rule(container("db", "ghost", "web"))

    result = await restarter.run(job, dry=True)

    assert result.outcome == "success"
    detail = counts(result)
    assert (detail["would_restart_count"], detail["would_restart"]) == (2, "db, web")
    assert (detail["not_found"], detail["not_found_names"]) == (1, "ghost")
    assert restarter.host.mutations() == []
    assert restarter.events() == []


async def test_a_standard_owners_targets_are_each_settled_by_what_the_owner_may_do(
    restarter: Subject,
) -> None:
    restarter.host.add(WEB_ID, "web")
    restarter.host.add(DB_ID, "db")
    restarter.host.add(CACHE_ID, "cache")
    await restarter.grant(WEB_ID, STANDARD.user_id)
    await restarter.grant(DB_ID, PEER_ID, access_level="read", user_ids=(STANDARD.user_id,))
    await restarter.grant(CACHE_ID, PEER_ID)
    _, job = await restarter.rule(container("cache", "db", "ghost", "web"), owner=STANDARD.user_id)

    result = await restarter.run(job)

    assert (result.outcome, result.attempted) == ("partial", 1)
    detail = counts(result)
    assert detail["target_outcomes"] == "db: failed (permission_denied), web: done"
    assert (detail["not_found"], detail["not_found_names"]) == (2, "cache, ghost")
    assert restarter.restarted() == [WEB_ID]


async def test_several_stacks_are_restarted_one_at_a_time_in_list_order(
    restarter: Subject, record: Path
) -> None:
    await seed_shop(restarter, record)
    await seed_stack_row(restarter.rig, ENV_A, ALPHA, shop_file(record))
    project_box(restarter.rig.host, ALPHA_DB_BOX, ALPHA, "db")
    project_box(restarter.rig.host, ALPHA_WEB_BOX, ALPHA, "web")
    _, job = await restarter.rule(stack(SHOP, "ghost", ALPHA))

    result = await restarter.run(job)

    assert (result.outcome, result.attempted) == ("success", 2)
    assert counts(result) == {
        "restarted": 2,
        "target_kind": "stack",
        "services": 4,
        "targets": f"{ALPHA}, {SHOP}",
        "target_outcomes": f"{ALPHA}: done, {SHOP}: done",
        "not_found": 1,
        "not_found_names": "ghost",
    }
    assert [row["target_id"] for row in restarter.events(STACK_RESTARTED)] == [ALPHA, SHOP]
    assert verbs(record) == EXPECTED_ORDER * 2


async def test_every_name_missing_fails_the_run_as_target_missing(restarter: Subject) -> None:
    _, job = await restarter.rule(container("ghost", "phantom"))

    result = await restarter.run(job)

    assert (result.outcome, result.reason) == ("failure", "target_missing")
    assert restarter.host.mutations() == []


async def test_a_container_target_that_leaves_a_joiner_behind_fails_it_with_its_own_row(
    restarter: Subject,
) -> None:
    restarter.host.add(WEB_ID, "web")
    restarter.host.add(DB_ID, "db", host_config={"NetworkMode": "container:web"})
    restarter.host.add(CACHE_ID, "cache", host_config={"NetworkMode": "container:web"})
    restarter.subsystem.lock_wait = 0.05  # type: ignore[misc]
    _, job = await restarter.rule(container("web"))
    holder = LockHolder(UserActor.of(ADMIN), "admin-user", "stop")

    async with restarter.rig.engine.locks.hold(ObjectKey(ENV_A, "container", DB_ID), holder):
        result = await restarter.run(job)

    detail = counts(result)
    assert (result.outcome, result.reason) == ("partial", "object_busy")
    assert (detail["restarted"], detail["failed"], detail["joiners_restarted"]) == (1, 1, 1)
    rows = {row["target_id"]: row for row in restarter.events(RESTARTED)}
    assert set(rows) == {WEB_ID, DB_ID, CACHE_ID}
    assert (rows[DB_ID]["result"], detail_of(rows[DB_ID])["reason"]) == ("failure", "object_busy")
    assert rows[CACHE_ID]["result"] == "success"


SWARM_STACK = "shop"
SERVICE_FORCE_UPDATED = "service_force_updated"
JOB_MODE = {"Mode": {"ReplicatedJob": {"MaxConcurrent": 1, "TotalCompletions": 1}}}
NO_REPLICAS = {"Mode": {"Replicated": {"Replicas": 0}}}
OVER_LABEL_BUDGET = {"Labels": {"big": "x" * 70_000}}
MAX_STACK_SERVICES = 200


def service(*names: str) -> dict[str, Any]:
    return {"kind": "service", "names": list(names)}


@pytest.fixture
def swarm_restarter(swarm_stack_rig: Rig, settings: Settings) -> Subject:
    return Subject(swarm_stack_rig, settings, StackRestarter)


def daemon_of(subject: Subject) -> StackDaemon:
    host: StackDaemon = subject.host
    return host


def add_member(subject: Subject, name: str, **fields: Any) -> str:
    return daemon_of(subject).add_service(namespaced_service(name, SWARM_STACK, **fields))


def update_calls(subject: Subject) -> list[str]:
    return [call for call in daemon_of(subject).mutating() if call.endswith("/update")]


async def seed_swarm_shop(subject: Subject, **options: Any) -> dict[str, str]:
    await seed_swarm_stack(subject.rig, name=SWARM_STACK, **options)
    return {
        "web": add_member(subject, "shop_web", **{"Mode": {"Replicated": {"Replicas": 2}}}),
        "api": add_member(subject, "shop_api"),
        "batch": add_member(subject, "shop_batch", **JOB_MODE),
        "idle": add_member(subject, "shop_idle", **NO_REPLICAS),
    }


async def test_a_service_target_is_force_updated_under_its_rule_with_one_row(
    swarm_restarter: Subject,
) -> None:
    sid = swarm_restarter.host.add_service(plain_spec("web", replicas=2))
    rule_id, job = await swarm_restarter.rule(service("web"), name="Nightly web")

    result = await swarm_restarter.run(job)

    assert (result.outcome, result.attempted) == ("success", 1)
    assert counts(result) == {
        "restarted": 1,
        "target_kind": "service",
        "services": 1,
        "targets": "web",
        "target_outcomes": "web: done",
    }
    assert update_calls(swarm_restarter) == [f"POST /services/{sid}/update"]
    [row] = swarm_restarter.events(SERVICE_FORCE_UPDATED)
    assert (row["actor_type"], row["actor_subsystem"], row["rule_id"]) == (
        "subsystem",
        STACK_RESTARTER,
        rule_id,
    )
    assert row["job_run_id"] is not None
    assert detail_of(row)["trigger"] == "schedule"
    assert {event["action"] for event in swarm_restarter.subsystem_events()} == {
        SERVICE_FORCE_UPDATED
    }


@pytest.mark.parametrize(
    ("reason", "fields", "state"),
    [
        ("job_mode", JOB_MODE, None),
        ("not_running", NO_REPLICAS, None),
        ("update_in_progress", {}, "updating"),
        ("update_paused", {}, "paused"),
        ("unaddressable", OVER_LABEL_BUDGET, None),
    ],
)
async def test_a_service_that_cannot_be_force_updated_is_skipped_with_its_reason_and_no_row(
    swarm_restarter: Subject, reason: str, fields: dict[str, Any], state: str | None
) -> None:
    sid = swarm_restarter.host.add_service(plain_spec("web", **fields))
    if state is not None:
        swarm_restarter.host.services[sid]["UpdateStatus"] = {"State": state}
    _, job = await swarm_restarter.rule(service("web"))

    result = await swarm_restarter.run(job)

    assert (result.outcome, result.attempted) == ("success", 0)
    assert counts(result)[reason] == 1
    assert update_calls(swarm_restarter) == []
    assert swarm_restarter.subsystem_events() == []


async def test_a_service_dockmin_runs_as_is_skipped_as_self_protected(
    swarm_stack_rig: Rig, settings: Settings
) -> None:
    held = Held()
    subject = Subject(
        swarm_stack_rig, settings, lambda deps: StackRestarter(deps, self_identity=held)
    )
    sid = subject.host.add_service(plain_spec("web"))
    held.identity = home_identity(swarm_service=sid)
    _, job = await subject.rule(service("web"))

    result = await subject.run(job)

    assert (result.outcome, result.attempted) == ("success", 0)
    assert counts(result)["self_protected"] == 1
    assert update_calls(subject) == [] and subject.subsystem_events() == []


async def test_a_standard_owner_fails_on_a_readable_service_and_never_sees_an_uncontrolled_one(
    swarm_restarter: Subject,
) -> None:
    readable = swarm_restarter.host.add_service(plain_spec("web"))
    swarm_restarter.host.add_service(plain_spec("api"))
    key = ResourceKey(ENV_A, "service", readable)
    await swarm_restarter.rig.access.controls.create(
        ADMIN,
        key,
        ControlSpec(access_level="read", owner_user_id=PEER_ID, user_ids=(STANDARD.user_id,)),
        expected_digest=await digest_of(swarm_restarter.rig.access, key),
    )
    _, job = await swarm_restarter.rule(service("api", "web"), owner=STANDARD.user_id)

    result = await swarm_restarter.run(job)

    assert (result.outcome, result.attempted) == ("failure", 0)
    detail = counts(result)
    assert detail["target_outcomes"] == "web: failed (permission_denied)"
    assert (detail["not_found"], detail["not_found_names"]) == (1, "api")
    assert update_calls(swarm_restarter) == []


async def test_a_swarm_stack_is_force_updated_member_by_member_with_one_row_for_the_stack(
    swarm_restarter: Subject,
) -> None:
    ids = await seed_swarm_shop(swarm_restarter)
    rule_id, job = await swarm_restarter.rule(stack(SWARM_STACK), name="Nightly shop")

    result = await swarm_restarter.run(job)

    assert (result.outcome, result.attempted) == ("success", 1)
    assert counts(result) == {
        "restarted": 1,
        "target_kind": "stack",
        "services": 2,
        "jobs_left": 1,
        "scaled_to_zero_left": 1,
        "targets": SWARM_STACK,
        "target_outcomes": f"{SWARM_STACK}: done",
    }
    assert update_calls(swarm_restarter) == [
        f"POST /services/{ids['api']}/update",
        f"POST /services/{ids['web']}/update",
    ]
    [row] = swarm_restarter.events(STACK_RESTARTED)
    assert (row["actor_subsystem"], row["rule_id"], row["target_id"], row["result"]) == (
        STACK_RESTARTER,
        rule_id,
        SWARM_STACK,
        "success",
    )
    detail = detail_of(row)
    assert (detail["kind"], detail["force_updated_count"]) == ("swarm", 2)
    assert detail["force_updated"] == "service/shop_api,service/shop_web"
    assert swarm_restarter.events(SERVICE_FORCE_UPDATED) == []


async def test_a_swarm_stack_that_fails_midway_counts_only_the_services_sent_before_it(
    swarm_restarter: Subject, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = await seed_swarm_shop(swarm_restarter)
    daemon = daemon_of(swarm_restarter)
    update = daemon._service_update

    def refusing(service: Any, query: Any, body: Any, headers: Any) -> Any:
        if service["ID"] == ids["web"]:
            return json_reply({"message": "engine detail"}, 400)
        return update(service, query, body, headers)

    monkeypatch.setattr(daemon, "_service_update", refusing)
    _, job = await swarm_restarter.rule(stack(SWARM_STACK))

    result = await swarm_restarter.run(job)

    assert counts(result)["services"] == 1
    assert update_calls(swarm_restarter) == [
        f"POST /services/{ids['api']}/update",
        f"POST /services/{ids['web']}/update",
    ]


async def test_a_dry_run_on_a_swarm_stack_reports_the_planned_services(
    swarm_restarter: Subject,
) -> None:
    await seed_swarm_shop(swarm_restarter)
    _, job = await swarm_restarter.rule(stack(SWARM_STACK))

    result = await swarm_restarter.run(job, dry=True)

    assert counts(result)["services"] == 2


@pytest.mark.parametrize("selector", [service("web"), stack(SWARM_STACK)])
async def test_a_dry_run_on_swarm_names_the_target_and_writes_nothing(
    swarm_restarter: Subject, selector: dict[str, Any]
) -> None:
    await seed_swarm_shop(swarm_restarter)
    swarm_restarter.host.add_service(plain_spec("web"))
    _, job = await swarm_restarter.rule(selector)

    result = await swarm_restarter.run(job, dry=True)

    assert result.outcome == "success"
    assert counts(result)["would_restart_count"] == 1
    assert update_calls(swarm_restarter) == [] and swarm_restarter.subsystem_events() == []


async def test_a_swarm_stack_with_nothing_running_to_update_is_left_alone(
    swarm_restarter: Subject,
) -> None:
    await seed_swarm_stack(swarm_restarter.rig, name=SWARM_STACK)
    add_member(swarm_restarter, "shop_batch", **JOB_MODE)
    add_member(swarm_restarter, "shop_idle", **NO_REPLICAS)
    _, job = await swarm_restarter.rule(stack(SWARM_STACK))

    result = await swarm_restarter.run(job)

    assert (result.outcome, result.attempted) == ("success", 0)
    assert counts(result)["not_running"] == 1
    assert update_calls(swarm_restarter) == [] and swarm_restarter.subsystem_events() == []


async def test_a_swarm_stack_over_the_member_limit_is_deferred_untouched(
    swarm_restarter: Subject,
) -> None:
    await seed_swarm_stack(swarm_restarter.rig, name=SWARM_STACK)
    for number in range(MAX_STACK_SERVICES + 1):
        add_member(swarm_restarter, f"shop_s{number:03d}")
    _, job = await swarm_restarter.rule(stack(SWARM_STACK))

    result = await swarm_restarter.run(job)

    assert (result.outcome, result.attempted) == ("success", 0)
    assert counts(result)["deferred"] == 1
    assert update_calls(swarm_restarter) == []


async def test_a_swarm_stack_holding_dockmins_service_is_skipped_as_self_protected(
    swarm_stack_rig: Rig, settings: Settings
) -> None:
    held = Held()
    subject = Subject(
        swarm_stack_rig, settings, lambda deps: StackRestarter(deps, self_identity=held)
    )
    ids = await seed_swarm_shop(subject)
    held.identity = home_identity(swarm_service=ids["idle"])
    _, job = await subject.rule(stack(SWARM_STACK))

    result = await subject.run(job)

    assert (result.outcome, result.attempted) == ("success", 0)
    assert counts(result)["self_protected"] == 1
    assert update_calls(subject) == [] and subject.subsystem_events() == []


@pytest.mark.parametrize(
    "identity", INCOMPLETE_IDENTITIES.values(), ids=INCOMPLETE_IDENTITIES.keys()
)
@pytest.mark.parametrize("selector", [service("shop_web"), stack(SWARM_STACK)])
async def test_no_swarm_target_is_restarted_while_dockmins_own_service_is_unknown(
    swarm_stack_rig: Rig, settings: Settings, selector: dict[str, Any], identity: SelfIdentity
) -> None:
    subject = Subject(
        swarm_stack_rig, settings, lambda deps: StackRestarter(deps, self_identity=Held(identity))
    )
    await seed_swarm_shop(subject)
    _, job = await subject.rule(selector)

    result = await subject.run(job)

    assert (result.outcome, result.attempted) == ("success", 0)
    assert counts(result)["self_identity_incomplete"] == 1
    assert update_calls(subject) == [] and subject.subsystem_events() == []


async def test_a_swarm_stack_member_a_user_just_acted_on_suppresses_the_run(
    swarm_restarter: Subject,
) -> None:
    ids = await seed_swarm_shop(swarm_restarter)
    swarm_restarter.suppressions.note(ObjectKey(ENV_A, "service", ids["web"]))
    _, job = await swarm_restarter.rule(stack(SWARM_STACK))

    result = await swarm_restarter.run(job)

    assert (result.outcome, result.reason) == ("skipped", "suppressed")
    assert update_calls(swarm_restarter) == []


async def test_a_swarm_stack_a_standard_owner_cannot_see_is_missing_and_left_alone(
    swarm_restarter: Subject,
) -> None:
    await seed_swarm_shop(swarm_restarter)
    _, job = await swarm_restarter.rule(stack(SWARM_STACK), owner=STANDARD.user_id)

    result = await swarm_restarter.run(job)

    assert (result.outcome, result.reason) == ("failure", "target_missing")
    assert update_calls(swarm_restarter) == [] and swarm_restarter.subsystem_events() == []


async def test_a_swarm_stack_a_standard_owner_may_write_is_force_updated_through_its_control(
    swarm_restarter: Subject,
) -> None:
    await seed_swarm_shop(swarm_restarter, owner=STANDARD.user_id)
    _, job = await swarm_restarter.rule(stack(SWARM_STACK), owner=STANDARD.user_id)

    result = await swarm_restarter.run(job)

    assert (result.outcome, result.attempted) == ("success", 1)
    assert len(update_calls(swarm_restarter)) == 2


async def test_a_swarm_stack_saves_as_a_target_and_a_service_label_selector_is_still_refused(
    swarm_restarter: Subject,
) -> None:
    await seed_swarm_stack(swarm_restarter.rig, name=SWARM_STACK)
    authoriser = swarm_restarter.rig.access.authoriser
    subsystem = swarm_restarter.subsystem
    labels = {"kind": "service_labels", "labels": [["tier", "web"]]}

    await subsystem.authorise_target(
        ADMIN, passed(ENV_A), subsystem.parse_selector(json.dumps(stack(SWARM_STACK))), authoriser
    )
    with pytest.raises(ValidationFailed) as refused:
        subsystem.parse_selector(json.dumps(labels))

    assert refused.value.fields["target_selector"] == NOT_OFFERED


def pattern(kind: str, *patterns: str) -> dict[str, Any]:
    return {"kind": kind, "patterns": list(patterns)}


async def test_a_container_pattern_restarts_every_match_and_a_stack_pattern_every_managed_stack(
    restarter: Subject, record: Path
) -> None:
    restarter.host.add(WEB_ID, "api-web")
    restarter.host.add(DB_ID, "api-db")
    restarter.host.add(CACHE_ID, "cache")
    await seed_shop(restarter, record)
    _, containers = await restarter.rule(pattern("container_pattern", "api-*"), name="by-name")
    _, stacks = await restarter.rule(pattern("stack_pattern", "SH*"), name="by-stack")

    by_name = await restarter.run(containers)
    by_stack = await restarter.run(stacks)

    assert (by_name.outcome, by_name.attempted) == ("success", 2)
    assert sorted(restarter.restarted()) == sorted([DB_ID, WEB_ID])
    detail = counts(by_name)
    assert (detail["restarted"], detail["target_kind"], detail["matched"]) == (
        2,
        "container_pattern",
        2,
    )
    assert sorted(str(detail["targets"]).split(", ")) == ["api-db", "api-web"]
    assert counts(by_stack)["matched"] == 1
    assert verbs(record) == EXPECTED_ORDER


async def test_a_pattern_that_matches_nothing_the_owner_can_see_skips_the_run_with_no_match(
    restarter: Subject, record: Path
) -> None:
    restarter.host.add(WEB_ID, "web")
    await seed_shop(restarter, record, owner_user_id=PEER_ID)
    _, none = await restarter.rule(pattern("container_pattern", "zzz*"))
    _, hidden = await restarter.rule(
        pattern("container_pattern", "we*"), owner=STANDARD.user_id, name="hidden"
    )
    _, stacks = await restarter.rule(pattern("stack_pattern", "zzz*"), name="no-stack")
    _, unseen = await restarter.rule(
        pattern("stack_pattern", "sh*"), owner=STANDARD.user_id, name="unseen"
    )

    results = [await restarter.run(job) for job in (none, hidden, stacks, unseen)]

    assert [(each.outcome, each.reason) for each in results] == [("skipped", "no_match")] * 4
    assert all(counts(each) == {"matched": 0} for each in results)
    assert restarter.host.mutations() == []


async def test_a_container_pattern_counts_unwritable_matches_and_defers_past_the_examined_cap(
    restarter: Subject, monkeypatch: pytest.MonkeyPatch
) -> None:
    restarter.host.add(WEB_ID, "m-mine")
    restarter.host.add(DB_ID, "m-read-only")
    restarter.host.add(CACHE_ID, "m-hidden")
    await restarter.grant(WEB_ID, STANDARD.user_id)
    await restarter.grant(DB_ID, PEER_ID, is_public=True, access_level="read")
    await restarter.grant(CACHE_ID, PEER_ID)
    _, job = await restarter.rule(pattern("container_pattern", "m-*"), owner=STANDARD.user_id)

    result = await restarter.run(job)

    assert restarter.restarted() == [WEB_ID]
    assert (counts(result)["matched"], counts(result)["not_permitted"]) == (2, 1)

    import app.subsystems.stack_restarter as module

    monkeypatch.setattr(module, "MAX_EXAMINED", 1)
    restarter.advance(SETTLE_SECONDS * 60)
    capped = await restarter.run(job)

    assert (counts(capped)["matched"], counts(capped)["deferred"]) == (2, 1)


async def test_a_service_pattern_and_a_swarm_stack_pattern_act_through_the_named_paths(
    swarm_restarter: Subject,
) -> None:
    ids = await seed_swarm_shop(swarm_restarter)
    _, services = await swarm_restarter.rule(pattern("service_pattern", "shop_a*"), name="svc")
    _, stacks = await swarm_restarter.rule(pattern("stack_pattern", "SHOP*"), name="stk")
    _, none = await swarm_restarter.rule(pattern("service_pattern", "zzz*"), name="none")

    by_service = await swarm_restarter.run(services)
    by_stack = await swarm_restarter.run(stacks, dry=True)
    nothing = await swarm_restarter.run(none)

    assert counts(by_service)["matched"] == 1
    assert update_calls(swarm_restarter) == [f"POST /services/{ids['api']}/update"]
    assert (counts(by_stack)["matched"], counts(by_stack)["services"]) == (1, 2)
    assert (nothing.outcome, nothing.reason) == ("skipped", "no_match")


async def test_the_preview_names_what_each_kind_matches_and_a_service_pattern_is_refused_off_swarm(
    restarter: Subject, record: Path
) -> None:
    restarter.host.add(WEB_ID, "api-web")
    await seed_shop(restarter, record)
    handler = restarter.subsystem

    async def names(selector: dict[str, Any], viewer: Any = ADMIN) -> tuple[str, ...]:
        preview = await handler.preview_targets(viewer, ENV_A, json.dumps(selector))
        assert preview is not None
        return preview.names

    assert await names(pattern("container_pattern", "api-*")) == ("api-web",)
    assert await names(pattern("container_pattern", "api-*"), STANDARD) == ()
    assert await names(pattern("stack_pattern", "SH*")) == (SHOP,)
    assert await names(container("api-web")) == ("api-web",)
    assert await names(stack()) == (SHOP,)
    with pytest.raises(ValidationFailed) as refused:
        await handler.authorise_target(
            ADMIN,
            passed(ENV_A),
            handler.parse_selector(json.dumps(pattern("service_pattern", "web*"))),
            restarter.rig.access.authoriser,
        )
    assert refused.value.fields["target_selector"] == NOT_SWARM


def host_lists(subject: Subject, path: str = "/containers/json") -> int:
    return len(subject.host.calls("GET", path))


async def test_a_run_over_three_compose_stacks_lists_the_host_once(
    restarter: Subject, record: Path
) -> None:
    for number, name in enumerate(("app-one", "app-two", "app-three"), start=1):
        await seed_stack_row(restarter.rig, ENV_A, name, shop_file(record))
        project_box(restarter.rig.host, number, name, "web")
    _, job = await restarter.rule({"kind": "stack_pattern", "patterns": ["app-*"]})
    before = host_lists(restarter)

    result = await restarter.run(job, dry=True)

    assert counts(result)["would_restart_count"] == 3
    assert host_lists(restarter) - before == 1


async def test_a_run_over_three_swarm_stacks_reads_the_services_once_and_no_config(
    swarm_restarter: Subject,
) -> None:
    for name in ("app-one", "app-two", "app-three"):
        await seed_swarm_stack(swarm_restarter.rig, name=name)
        daemon_of(swarm_restarter).add_service(namespaced_service(f"{name}_web", name))
    _, job = await swarm_restarter.rule({"kind": "stack_pattern", "patterns": ["app-*"]})
    before = [host_lists(swarm_restarter, path) for path in ("/services", "/configs")]

    result = await swarm_restarter.run(job, dry=True)

    after = [host_lists(swarm_restarter, path) for path in ("/services", "/configs")]
    assert counts(result)["would_restart_count"] == 3
    assert [new - old for new, old in zip(after, before, strict=True)] == [1, 0]


def joining_late(restarter: Subject, monkeypatch: pytest.MonkeyPatch, *, acted_on: bool) -> None:
    """Add a container to the stack once the run has planned it, before the stack is locked."""
    locks = restarter.rig.engine.locks
    real_hold = locks.hold

    @asynccontextmanager
    async def hold(key: ObjectKey, holder: LockHolder, *, wait: float = 0.0) -> AsyncIterator[None]:
        late = project_box(restarter.rig.host, LATE_BOX, SHOP, "web")
        if acted_on:
            restarter.suppressions.note(ObjectKey(ENV_A, "container", late.id))
        async with real_hold(key, holder, wait=wait):
            yield

    monkeypatch.setattr(locks, "hold", hold)


async def test_a_container_added_after_the_listing_is_restarted_with_its_stack(
    restarter: Subject, record: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seed_shop(restarter, record)
    _, job = await restarter.rule(stack())
    joining_late(restarter, monkeypatch, acted_on=False)

    result = await restarter.run(job)

    [row] = restarter.events(STACK_RESTARTED)
    assert (result.outcome, row["result"]) == ("success", "success")


async def test_a_container_added_after_the_listing_that_a_user_acted_on_suppresses_the_run(
    restarter: Subject, record: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seed_shop(restarter, record)
    _, job = await restarter.rule(stack())
    joining_late(restarter, monkeypatch, acted_on=True)

    result = await restarter.run(job)

    assert (result.outcome, result.reason) == ("skipped", "suppressed")
    assert read_records(record) == [] and restarter.events() == []


async def test_a_stack_sharing_a_network_with_a_restarted_one_is_judged_on_new_rows(
    restarter: Subject, record: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for number, name in enumerate((ALPHA, SHOP), start=1):
        await seed_stack_row(restarter.rig, ENV_A, name, shop_file(record))
        project_box(restarter.rig.host, number, name, "web")
    boxes = list(restarter.host.boxes.values())
    for each in boxes:
        each.endpoints = {"shared": {"NetworkID": "n1"}}
    shop_box = next(each for each in boxes if each.name.startswith(SHOP))
    locks = restarter.rig.engine.locks
    real_hold = locks.hold

    @asynccontextmanager
    async def stop_shop_after(
        key: ObjectKey, holder: LockHolder, *, wait: float = 0.0
    ) -> AsyncIterator[None]:
        async with real_hold(key, holder, wait=wait):
            yield
        shop_box.state = "exited"

    monkeypatch.setattr(locks, "hold", stop_shop_after)
    _, job = await restarter.rule(stack(ALPHA, SHOP))

    result = await restarter.run(job)

    assert counts(result)["target_outcomes"] == f"{ALPHA}: done, {SHOP}: skipped (not_running)"
