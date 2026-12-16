"""Recreates whose call is over: what is still put back later, and what is left alone."""

import asyncio
from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest

from app.db.repositories.automation_rule import AutomationRuleRepository
from app.db.repositories.open_recreate import OpenRecreate, OpenRecreateRepository
from app.db.repositories.user import UserRepository
from app.services.access import ResourceKey
from app.services.activity import ActivityRecorder, SubsystemActor, UserActor
from app.services.container_recovery import hold_entries
from app.services.container_recreate import ContainerRecreateService
from app.services.object_locks import LockHolder, ObjectBusy, ObjectKey
from tests.access_support import ADMIN, ENV_A, STANDARD, container_id
from tests.auth_support import ADMIN_ID, STANDARD_ID, FakeClock
from tests.automation_support import authority_context, event_rows
from tests.docker_engine.container_engine import CREATED, Box, ContainerEngine, engine_time
from tests.docker_engine.fake_engine import Stall
from tests.provisioning_support import (
    OLD,
    ResolverStub,
    SettleClock,
    recreation_with,
    seed_recreatable,
)
from tests.services.conftest import ContainerRig

NEW = container_id(0xD1)
STRANGER = container_id(0xD2)
JOINER = container_id(0xD3)
PARKED = f"web-recreating-{OLD[:12]}"
UPDATER = "container-updater"
NEVER = "0001-01-01T00:00:00Z"
STARTED, STOP_SENT, START_SENT = (engine_time(CREATED + after) for after in (60, 115, 125))
LONG_AFTER = engine_time(CREATED + 100_000)
OLD_KEY = ResourceKey(ENV_A, "container", OLD)
NEW_KEY = ResourceKey(ENV_A, "container", NEW)
RECREATED = "container_recreated"
ENTRY = OpenRecreate(
    ENV_A, OLD, "web", PARKED, True, STARTED, stop_sent_at=STOP_SENT, start_sent_at=START_SENT
)


def entry(**fields: Any) -> OpenRecreate:
    return replace(ENTRY, **{"actor_user_id": ADMIN_ID, **fields})


def parked(host: ContainerEngine) -> Box:
    return host.add(OLD, PARKED, state="exited")


def never_started(host: ContainerEngine) -> Box:
    return host.add(NEW, "web", state="created", started_at=NEVER, finished_at=NEVER)


@pytest.fixture
def entries(rig: ContainerRig, clock: FakeClock) -> OpenRecreateRepository:
    return OpenRecreateRepository(rig.db, clock)


@pytest.fixture
def recreation(rig: ContainerRig, clock: FakeClock) -> ContainerRecreateService:
    return recreation_with(rig, clock, ResolverStub(), SettleClock())


async def claim(rig: ContainerRig, key: ResourceKey, user_id: int) -> None:
    async with rig.db.transaction():
        await rig.access.controls.claim(key, user_id)


async def findings(rig: ContainerRig) -> list[Any]:
    return [row["detail"].get("recovery") for row in await event_rows(rig.db, RECREATED)]


async def test_a_replacement_that_never_started_is_removed_and_the_original_put_back(
    rig: ContainerRig,
    host: ContainerEngine,
    entries: OpenRecreateRepository,
    recreation: ContainerRecreateService,
) -> None:
    parked(host)
    never_started(host)
    await entries.open_recreate(entry(replacement_id=NEW))

    [ended] = await recreation.settle_left_open(ENV_A)

    assert ended.end == "restored"
    assert host.verbs() == ["remove", "rename", "start"]
    assert (host.boxes[OLD].name, host.boxes[OLD].state) == ("web", "running")
    [row] = await event_rows(rig.db, RECREATED)
    assert (row["detail"]["reason"], row["detail"]["rolled_back"]) == ("interrupted", True)
    assert await entries.list_open() == []


async def test_a_running_replacement_is_never_touched_and_one_event_names_both(
    rig: ContainerRig,
    host: ContainerEngine,
    entries: OpenRecreateRepository,
    recreation: ContainerRecreateService,
) -> None:
    parked(host)
    host.add(NEW, "web", started_at=engine_time(CREATED + 126))
    host.add(JOINER, "sidecar", host_config={"NetworkMode": f"container:{OLD}"})
    await entries.open_recreate(entry(replacement_id=NEW, reported="host_unanswered: "))

    await recreation.settle_left_open(ENV_A)
    await recreation.settle_left_open(ENV_A)

    assert host.mutations() == []
    [row] = await event_rows(rig.db, RECREATED)
    assert row["detail"]["recovery"] == "replacement_runs"
    left = row["detail"]["containers_left"]
    assert f"{PARKED} ({OLD}, exited)" in left and f"web ({NEW}, running)" in left
    assert row["detail"]["joiners_left"] == "sidecar"
    assert "was left in place" in row["detail"]["message"]
    assert await entries.list_open() == []


async def test_a_container_a_user_stopped_after_an_unanswered_stop_is_not_started(
    rig: ContainerRig,
    host: ContainerEngine,
    clock: FakeClock,
    entries: OpenRecreateRepository,
) -> None:
    seed_recreatable(host, config={"StopTimeout": -1})
    host.system_time = STOP_SENT
    host.route("POST", f"/containers/{OLD}/stop", Stall())
    recreation = recreation_with(rig, clock, ResolverStub(), SettleClock())
    with pytest.raises(Exception, match="unknown"):
        await recreation.recreate(ADMIN, ENV_A, OLD, expected_name="web")
    host.clear_faults()
    clock.advance(timedelta(hours=2))
    await rig.services.actions.stop(ADMIN, ENV_A, OLD)

    [ended] = await recreation.settle_left_open(ENV_A)

    assert ended.end == "uncertain"
    assert host.boxes[OLD].state == "exited"
    assert await entries.list_open() == []


async def test_a_container_stopped_outside_dockmin_long_after_the_stop_is_not_started(
    rig: ContainerRig,
    host: ContainerEngine,
    entries: OpenRecreateRepository,
    recreation: ContainerRecreateService,
) -> None:
    host.add(OLD, "web", state="exited", finished_at=LONG_AFTER)
    await entries.open_recreate(entry())

    await recreation.settle_left_open(ENV_A)

    assert host.mutations() == []
    assert await findings(rig) == ["original_stopped_by_other"]


@pytest.mark.parametrize(
    ("target_type", "target", "actor", "action"),
    [
        ("container", OLD, lambda _: UserActor(ADMIN_ID), "container_stopped"),
        ("container", NEW, lambda _: UserActor(STANDARD_ID), "container_started"),
        ("container", OLD, lambda _: UserActor(STANDARD_ID), "container_recreated"),
        ("stack", "Shop", lambda _: UserActor(ADMIN_ID), "stack_stopped"),
        ("container", OLD, lambda context: context.actor, "container_restarted"),
    ],
    ids=["user", "user-on-replacement", "recreate-of-another", "stack", "another-subsystem"],
)
async def test_anything_somebody_else_did_since_ends_the_recovery(
    rig: ContainerRig,
    host: ContainerEngine,
    clock: FakeClock,
    entries: OpenRecreateRepository,
    recreation: ContainerRecreateService,
    target_type: str,
    target: str,
    actor: Any,
    action: str,
) -> None:
    parked(host)
    never_started(host)
    await entries.open_recreate(entry(replacement_id=NEW, stack="shop"))
    context = await authority_context(rig.db, clock, rig.locks, environment_id=ENV_A)
    await ActivityRecorder(rig.db, clock).record_event(
        actor(context),
        action=action,
        target_type=target_type,
        target_id=target,
        environment_id=ENV_A,
        result="success",
    )

    [ended] = await recreation.settle_left_open(ENV_A)

    assert ended.finding == "acted_on"
    assert host.mutations() == []
    assert await entries.list_open() == []


async def test_the_recreates_own_row_and_an_observation_do_not_end_the_recovery(
    rig: ContainerRig,
    host: ContainerEngine,
    clock: FakeClock,
    entries: OpenRecreateRepository,
    recreation: ContainerRecreateService,
) -> None:
    parked(host)
    await entries.open_recreate(entry())
    recorder = ActivityRecorder(rig.db, clock)
    await recorder.record_failure(
        UserActor(ADMIN_ID),
        action=RECREATED,
        target_type="container",
        target_id=OLD,
        environment_id=ENV_A,
        reason="outcome_unknown",
    )
    await recorder.record_event(
        SubsystemActor("container-state-recorder", None),
        action="container_exited",
        target_type="container",
        target_id=OLD,
        environment_id=ENV_A,
        result="success",
    )

    [ended] = await recreation.settle_left_open(ENV_A)

    assert ended.end == "restored"


async def test_a_replacement_that_was_given_to_somebody_is_not_removed(
    rig: ContainerRig,
    host: ContainerEngine,
    entries: OpenRecreateRepository,
    recreation: ContainerRecreateService,
) -> None:
    parked(host)
    never_started(host)
    await entries.open_recreate(entry(replacement_id=NEW))
    await claim(rig, NEW_KEY, STANDARD_ID)

    [ended] = await recreation.settle_left_open(ENV_A)

    assert (ended.finding, host.mutations()) == ("access_changed", [])


async def test_a_user_who_lost_the_right_gets_nothing_put_back(
    rig: ContainerRig,
    host: ContainerEngine,
    clock: FakeClock,
    entries: OpenRecreateRepository,
    recreation: ContainerRecreateService,
) -> None:
    parked(host)
    await entries.open_recreate(entry(actor_user_id=STANDARD_ID))
    without_access = await recreation.settle_left_open(ENV_A)
    await claim(rig, OLD_KEY, STANDARD_ID)
    await entries.open_recreate(entry(actor_user_id=STANDARD_ID))
    await UserRepository(rig.db, clock).disable(STANDARD_ID)

    disabled = await recreation.settle_left_open(ENV_A)

    assert [ended.finding for ended in (*without_access, *disabled)] == ["not_permitted"] * 2
    assert host.mutations() == []
    assert STANDARD.user_id == STANDARD_ID


async def test_an_entry_older_than_the_log_is_sure_to_reach_changes_nothing(
    host: ContainerEngine,
    clock: FakeClock,
    entries: OpenRecreateRepository,
    recreation: ContainerRecreateService,
) -> None:
    parked(host)
    await entries.open_recreate(entry())
    clock.advance(timedelta(days=7))

    [ended] = await recreation.settle_left_open(ENV_A)

    assert (ended.finding, host.mutations()) == ("too_old", [])


async def test_an_automations_recreate_is_put_back_under_its_rule_until_the_rule_is_disabled(
    rig: ContainerRig,
    host: ContainerEngine,
    clock: FakeClock,
    entries: OpenRecreateRepository,
    recreation: ContainerRecreateService,
) -> None:
    context = await authority_context(
        rig.db, clock, rig.locks, environment_id=ENV_A, subsystem=UPDATER
    )
    rule_id = context.actor.rule_id
    assert rule_id is not None
    own = entry(actor_user_id=None, subsystem=UPDATER, rule_id=rule_id, rule_name="nightly")
    parked(host)
    await entries.open_recreate(own)

    other_rule = await recreation.settle_left_open(ENV_A, rule_id=rule_id + 1)
    [restored] = await recreation.settle_left_open(ENV_A, rule_id=rule_id)
    [row] = await event_rows(rig.db, RECREATED)
    host.boxes[OLD] = Box(OLD, PARKED, "exited")
    await entries.open_recreate(own)
    await AutomationRuleRepository(rig.db, clock).set_enabled(rule_id, False)
    [refused] = await recreation.settle_left_open(ENV_A, rule_id=rule_id)

    assert other_rule == ()
    assert (restored.end, refused.finding) == ("restored", "not_permitted")
    assert (row["actor_subsystem"], row["rule_id"]) == (UPDATER, rule_id)
    assert host.boxes[OLD].state == "exited"


@pytest.mark.parametrize(
    ("original", "original_kept"),
    [({}, False), ({OLD: Box(OLD, PARKED, "exited")}, True)],
    ids=["original-gone", "original-parked"],
)
async def test_a_replacement_that_stands_takes_the_access_control_of_the_original(
    rig: ContainerRig,
    host: ContainerEngine,
    entries: OpenRecreateRepository,
    recreation: ContainerRecreateService,
    original: dict[str, Box],
    original_kept: bool,
) -> None:
    await claim(rig, OLD_KEY, STANDARD_ID)
    host.boxes.update(original)
    host.add(NEW, "web")
    await entries.open_recreate(entry(replacement_id=NEW, replaced=True))

    [ended] = await recreation.settle_left_open(ENV_A)

    assert (ended.end, host.mutations()) == ("completed", [])
    moved = await rig.access.controls.get(ADMIN, NEW_KEY)
    assert moved is not None and moved.owner_user_id == STANDARD_ID
    assert (await rig.access.controls.get(ADMIN, OLD_KEY) is not None) is original_kept
    [row] = await event_rows(rig.db, RECREATED)
    assert (row["result"], row["detail"]["old_removed"]) == ("success", not original_kept)
    assert await entries.list_open() == []


async def test_a_finding_the_last_event_already_gave_closes_the_entry_without_another(
    rig: ContainerRig,
    host: ContainerEngine,
    entries: OpenRecreateRepository,
    recreation: ContainerRecreateService,
) -> None:
    parked(host)
    host.add(STRANGER, "web")
    said = f"name_taken: {PARKED} ({OLD}, exited); web ({STRANGER}, running)"
    await entries.open_recreate(entry(reported=said))

    await recreation.settle_left_open(ENV_A)

    assert host.mutations() == []
    assert await findings(rig) == []
    assert await entries.list_open() == []


async def test_a_host_that_does_not_answer_keeps_the_entry_and_is_reported_once(
    rig: ContainerRig,
    host: ContainerEngine,
    entries: OpenRecreateRepository,
    recreation: ContainerRecreateService,
) -> None:
    parked(host)
    host.fail("inspect", 500)
    await entries.open_recreate(entry())

    await recreation.settle_left_open(ENV_A)
    await recreation.settle_left_open(ENV_A)
    told = await findings(rig)
    host.clear_faults()
    [settled] = await recreation.settle_left_open(ENV_A)

    assert told == ["host_unanswered"]
    assert settled.end == "restored"


async def test_a_recreate_still_running_after_its_request_ended_is_left_to_itself(
    rig: ContainerRig,
    host: ContainerEngine,
    entries: OpenRecreateRepository,
    recreation: ContainerRecreateService,
) -> None:
    parked(host)
    await entries.open_recreate(entry())
    running = asyncio.get_running_loop().create_future()
    rig.engine.sections.track(running, "recreate of web", key=("recreate", ENV_A, OLD))

    while_running = await recreation.settle_left_open(ENV_A)
    running.set_result(None)
    await asyncio.sleep(0)
    [after] = await recreation.settle_left_open(ENV_A)

    assert (while_running, after.end) == ((), "restored")


async def test_a_replacement_recorded_after_the_locks_were_taken_waits_for_the_next_time(
    host: ContainerEngine, entries: OpenRecreateRepository, recreation: ContainerRecreateService
) -> None:
    parked(host)
    await entries.open_recreate(entry(replacement_id=NEW))

    settled = await recreation.settle_entry(entry())

    assert settled is None
    assert host.requests == []


async def test_a_container_another_action_holds_is_left_for_later(
    rig: ContainerRig,
    host: ContainerEngine,
    entries: OpenRecreateRepository,
    recreation: ContainerRecreateService,
) -> None:
    parked(host)
    await entries.open_recreate(entry())
    other = LockHolder(UserActor(ADMIN_ID), "someone", "stop")

    async with rig.locks.hold(ObjectKey(ENV_A, "container", OLD), other):
        settled = await recreation.settle_left_open(ENV_A)

    assert (settled, host.mutations()) == ((), [])


async def test_entries_that_share_a_container_are_held_together(rig: ContainerRig) -> None:
    other = LockHolder(UserActor(ADMIN_ID), "someone", "stop")
    first = entry(replacement_id=NEW)
    second = replace(first, container_id=NEW, replacement_id=STRANGER)

    async with hold_entries(rig.locks, [first, second]):
        held = len(rig.locks)
        with pytest.raises(ObjectBusy):
            async with rig.locks.hold(ObjectKey(ENV_A, "container", STRANGER), other):
                pass

    assert (held, len(rig.locks)) == (3, 0)
