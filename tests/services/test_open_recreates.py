"""Open recreates at a start: locked before anything else runs, then settled."""

import asyncio
from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta

import pytest

from app.db.repositories.environment import EnvironmentRepository, StatusRecord
from app.db.repositories.open_recreate import OpenRecreate, OpenRecreateRepository
from app.services import recreate_settlement
from app.services.object_locks import ObjectKey
from app.services.open_recreates import (
    RETRY_SECONDS,
    RecreateHost,
    retry_open_recreates,
    settle_open_recreates,
)
from app.wiring.containers import recreate_host
from tests.access_support import ENV_A, container_id
from tests.auth_support import ADMIN_ID, FakeClock
from tests.docker_engine.container_engine import CREATED, ContainerEngine, engine_time
from tests.provisioning_support import OLD
from tests.runtime_support import partial_runtime
from tests.services.conftest import ContainerRig

PARKED = f"web-recreating-{OLD[:12]}"
LONG = 3600.0
AFTER_THE_STOP = timedelta(minutes=5)
ENDED = object()
STAMP = "2026-01-01T00:00:00Z"
UNREACHABLE = StatusRecord("unreachable", "tcp", "no answer", STAMP)
REACHABLE = StatusRecord("reachable", None, None, STAMP)
NEW = container_id(0xD1)
ENTRY = OpenRecreate(
    ENV_A,
    OLD,
    "web",
    PARKED,
    True,
    engine_time(CREATED + 60),
    stop_sent_at=engine_time(CREATED + 115),
    actor_user_id=ADMIN_ID,
)


async def until(done: Callable[[], bool]) -> None:
    async with asyncio.timeout(10):
        while not done():  # noqa: ASYNC110
            await asyncio.sleep(0.01)


@pytest.fixture
def settling(rig: ContainerRig, monkeypatch: pytest.MonkeyPatch) -> RecreateHost:
    monkeypatch.setattr(recreate_settlement, "POLL_SECONDS", 0.0)
    runtime = partial_runtime(
        engine=rig.engine.as_runtime(), database=rig.database, auth=rig.runtime, settings=None
    )
    return recreate_host(runtime)


async def test_an_open_recreate_is_locked_before_the_start_goes_on_and_settled_behind_it(
    settling: RecreateHost, rig: ContainerRig, host: ContainerEngine, clock: FakeClock
) -> None:
    host.add(OLD, PARKED, state="exited")
    reading = host.hold("inspect")
    await OpenRecreateRepository(rig.db, clock).open_recreate(ENTRY)
    clock.advance(AFTER_THE_STOP)

    await settle_open_recreates(settling)
    holder = rig.locks.holder_of(ObjectKey(ENV_A, "container", OLD))
    reading.release.set()
    await until(lambda: len(rig.locks) == 0)
    rig.engine.sections.refuse_new()
    left = await rig.engine.sections.drain(LONG)

    assert holder is not None and holder.action == "recreate"
    assert left == ()
    assert (host.boxes[OLD].name, host.boxes[OLD].state) == ("web", "running")
    assert await OpenRecreateRepository(rig.db, clock).list_open() == []
    assert len(rig.locks) == 0


async def test_a_start_with_nothing_open_asks_no_host_anything(
    settling: RecreateHost, rig: ContainerRig, host: ContainerEngine
) -> None:
    await settle_open_recreates(settling)
    rig.engine.sections.refuse_new()

    assert await rig.engine.sections.drain(LONG) == ()
    assert host.requests == []


async def test_two_open_recreates_that_share_a_container_are_both_settled(
    settling: RecreateHost, rig: ContainerRig, host: ContainerEngine, clock: FakeClock
) -> None:
    second_parked = f"web-recreating-{NEW[:12]}"
    host.add(OLD, PARKED, state="exited")
    host.add(NEW, second_parked, state="exited")
    entries = OpenRecreateRepository(rig.db, clock)
    await entries.open_recreate(replace(ENTRY, replacement_id=NEW))
    await entries.open_recreate(replace(ENTRY, container_id=NEW, parked_name=second_parked))
    clock.advance(AFTER_THE_STOP)

    await settle_open_recreates(settling)
    await until(lambda: len(rig.locks) == 0)

    assert await entries.list_open() == []
    assert (host.boxes[NEW].name, host.boxes[NEW].state) == ("web", "running")
    assert (host.boxes[OLD].name, host.boxes[OLD].state) == (PARKED, "exited")
    rig.engine.sections.refuse_new()
    await rig.engine.sections.drain(LONG)


async def test_a_host_that_answers_again_is_settled_without_another_start(
    settling: RecreateHost, rig: ContainerRig, host: ContainerEngine, clock: FakeClock
) -> None:
    host.add(OLD, PARKED, state="exited")
    entries = OpenRecreateRepository(rig.db, clock)
    await entries.open_recreate(replace(ENTRY, reported="host_unanswered: "))
    environments = EnvironmentRepository(rig.db, clock)
    await environments.record_status(ENV_A, UNREACHABLE)
    clock.advance(AFTER_THE_STOP)

    await retry_open_recreates(settling)
    while_unreachable = await entries.list_open()
    await environments.record_status(ENV_A, REACHABLE)
    await retry_open_recreates(settling)

    assert len(while_unreachable) == 1
    assert await entries.list_open() == []
    assert host.boxes[OLD].state == "running"


async def test_the_watch_looks_again_after_each_pause_and_ends_with_the_process(
    settling: RecreateHost, rig: ContainerRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    passes: list[float] = []
    pauses = iter((None, None))

    async def sleep(seconds: float) -> None:
        passes.append(seconds)
        if next(pauses, ENDED) is ENDED:
            await asyncio.Event().wait()

    await settle_open_recreates(settling, sleep=sleep)
    await until(lambda: len(passes) == 3)
    rig.engine.sections.refuse_new()

    assert await rig.engine.sections.drain(LONG) == ()
    assert passes == [RETRY_SECONDS] * 3
