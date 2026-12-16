"""The per-environment events hub: stream sharing, reconcile order, isolation and restarts."""

import asyncio
from collections import Counter
from collections.abc import AsyncGenerator, Callable, Collection, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from app.docker_engine.models import EngineEvent
from app.docker_engine.resources import Filters
from app.docker_engine.streams import BackoffPolicy
from app.subsystems.engine_events import (
    EngineEventWatchers,
    EventConsumer,
    EventsClient,
    database_wanted_ids,
    union_filters,
)
from tests.access_support import ENV_A, ENV_B
from tests.automation_support import Subject

Logged = Callable[[str], list[dict[str, Any]]]

ENV_C = 3
ENV_D = 4
CAP = 3
RECONNECT_MAXIMUM = 60.0
REPLAY = 60
FAILURE_LOG_INTERVAL = 60
RESTART_DELAYS = [60.0, 120.0, 240.0, 480.0, 900.0]
LONG_RUN = timedelta(seconds=601)
RESTART_ATTEMPTS_AFTER_RESET = 5
START = datetime(2030, 1, 1, tzinfo=UTC)
HEALTH_FILTERS = {"type": frozenset({"container"}), "event": frozenset({"health_status"})}


def event(type_: str = "container", action: str = "die") -> EngineEvent:
    return EngineEvent.model_validate(
        {"Type": type_, "Action": action, "Actor": {"ID": "x", "Attributes": {}}}
    )


class FakeClock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now

    def advance(self, by: timedelta) -> None:
        self.now += by


class Attempt:
    """One connection: items to deliver (an exception is raised, a timedelta moves the clock)."""

    def __init__(self, *items: EngineEvent | Exception | timedelta, hold: bool = True) -> None:
        self.items = items
        self.hold = hold


class Fabric:
    """A fake Engine client factory that counts streams and plays scripted attempts."""

    def __init__(self, clock: FakeClock) -> None:
        self.clock = clock
        self.scripts: dict[int, list[Attempt]] = {}
        self.open: Counter[int] = Counter()
        self.peak: Counter[int] = Counter()
        self.opened: Counter[int] = Counter()
        self.calls: list[tuple[int, Filters | None, BackoffPolicy | None, int | None]] = []
        self.unavailable: set[int] = set()
        self.sleeps: list[float] = []

    async def client_for(self, environment_id: int) -> EventsClient:
        if environment_id in self.unavailable:
            raise ConnectionError("down")
        return _Client(self, environment_id)

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.clock.advance(timedelta(seconds=seconds))
        await asyncio.sleep(0)


class _Events:
    def __init__(self, fabric: Fabric, environment_id: int) -> None:
        self._fabric = fabric
        self._id = environment_id

    async def events(
        self, *, filters: Filters | None, backoff: BackoffPolicy | None, replay_seconds: int | None
    ) -> AsyncGenerator[EngineEvent, None]:
        fabric, env = self._fabric, self._id
        script = fabric.scripts.get(env, [])
        attempt = script.pop(0) if script else Attempt()
        fabric.calls.append((env, filters, backoff, replay_seconds))
        fabric.opened[env] += 1
        fabric.open[env] += 1
        fabric.peak[env] = max(fabric.peak[env], fabric.open[env])
        try:
            for item in attempt.items:
                if isinstance(item, Exception):
                    raise item
                if isinstance(item, timedelta):
                    fabric.clock.advance(item)
                    continue
                yield item
            if attempt.hold:
                await asyncio.Event().wait()
        finally:
            fabric.open[env] -= 1


class _Client:
    def __init__(self, fabric: Fabric, environment_id: int) -> None:
        self.system = _Events(fabric, environment_id)


class Consumer:
    """Records what it is handed, in order, into a trail shared across consumers."""

    def __init__(
        self,
        trail: list[tuple[str, str, int]],
        name: str,
        pairs: set[tuple[str, str]],
        filters: Mapping[str, frozenset[str]],
        *,
        failing: bool = False,
    ) -> None:
        self.trail = trail
        self.name = name
        self.pairs = pairs
        self.filters = filters
        self.failing = failing

    def wants(self, event: EngineEvent) -> bool:
        return (event.type, event.action) in self.pairs

    async def handle(self, environment_id: int, event: EngineEvent) -> None:
        self.trail.append((self.name, f"{event.type}:{event.action}", environment_id))
        if self.failing:
            raise ValueError("lost detail")

    async def watcher_started(self, environment_id: int) -> None:
        self.trail.append((self.name, "started", environment_id))
        if self.failing:
            raise ValueError("lost detail")

    def watcher_stopped(self, environment_id: int) -> None:
        self.trail.append((self.name, "stopped", environment_id))


class Remembering(Consumer):
    """A consumer that keeps per-environment state and is told when an environment is deleted."""

    def environment_removed(self, environment_id: int) -> None:
        self.trail.append((self.name, "removed", environment_id))
        if self.failing:
            raise ValueError("lost detail")


async def until(predicate: Callable[[], object]) -> None:
    async with asyncio.timeout(5):
        while not predicate():  # noqa: ASYNC110
            await asyncio.sleep(0)


async def reconcile_until(watchers: EngineEventWatchers, predicate: Callable[[], object]) -> None:
    async with asyncio.timeout(5):
        while not predicate():
            await watchers.reconcile()
            await asyncio.sleep(0)


class Hub:
    def __init__(self) -> None:
        self.clock = FakeClock()
        self.fabric = Fabric(self.clock)
        self.ids: list[int] = []
        self.limits: list[int] = []
        self.existing: set[int] | None = None
        self.built: list[EngineEventWatchers] = []

    async def wanted_ids(self, limit: int) -> list[int]:
        self.limits.append(limit)
        return self.ids[:limit]

    async def existing_ids(self, ids: Collection[int]) -> set[int]:
        return set(ids) if self.existing is None else set(ids) & self.existing

    def build(self, *consumers: EventConsumer, **options: Any) -> EngineEventWatchers:
        built = EngineEventWatchers(
            clock=self.clock,
            consumers=consumers,
            client_for=self.fabric.client_for,
            wanted_ids=self.wanted_ids,
            existing_ids=self.existing_ids,
            sleep=self.fabric.sleep,
            **options,
        )
        self.built.append(built)
        return built


@pytest.fixture
async def hub() -> Any:
    built = Hub()
    yield built
    for watchers in built.built:
        await watchers.aclose()


def test_union_filters_merges_each_key_across_consumers_sorted() -> None:
    first = Consumer([], "a", set(), HEALTH_FILTERS)
    second = Consumer(
        [], "b", set(), {"type": frozenset({"volume", "container"}), "event": frozenset({"create"})}
    )

    assert union_filters([first, second]) == {
        "event": ["create", "health_status"],
        "type": ["container", "volume"],
    }


async def test_one_stream_serves_every_consumer_and_each_hears_its_events_after_start(
    hub: Hub,
) -> None:
    trail: list[tuple[str, str, int]] = []
    health = Consumer(trail, "health", {("container", "health_status: unhealthy")}, HEALTH_FILTERS)
    snapshot = Consumer(
        trail,
        "snapshot",
        {("container", "die"), ("volume", "create")},
        {"type": frozenset({"container", "volume"}), "event": frozenset({"die", "create"})},
    )
    hub.ids = [ENV_A]
    unhealthy, died, created, ignored = (
        event("container", "health_status: unhealthy"),
        event("container", "die"),
        event("volume", "create"),
        event("image", "pull"),
    )
    hub.fabric.scripts[ENV_A] = [Attempt(unhealthy, died, created, ignored)]
    watchers = hub.build(health, snapshot, replay_seconds=REPLAY)

    await watchers.reconcile()
    await watchers.reconcile()
    await until(lambda: ("snapshot", "volume:create", ENV_A) in trail)

    assert hub.fabric.opened == {ENV_A: 1}
    [(_, filters, backoff, replay)] = hub.fabric.calls
    assert filters == {
        "event": ["create", "die", "health_status"],
        "type": ["container", "volume"],
    }
    assert backoff is not None and backoff.maximum == RECONNECT_MAXIMUM
    assert replay == REPLAY
    assert trail[:2] == [("health", "started", ENV_A), ("snapshot", "started", ENV_A)]
    assert trail[2:] == [
        ("health", "container:health_status: unhealthy", ENV_A),
        ("snapshot", "container:die", ENV_A),
        ("snapshot", "volume:create", ENV_A),
    ]


async def test_reconcile_watches_the_first_ids_up_to_the_cap_and_logs_the_overflow_once(
    hub: Hub, logged: Logged
) -> None:
    trail: list[tuple[str, str, int]] = []
    consumer = Consumer(trail, "c", set(), HEALTH_FILTERS)
    hub.ids = [ENV_D, ENV_A, ENV_B, ENV_C]
    watchers = hub.build(consumer, max_watched=CAP)

    await watchers.reconcile()
    await watchers.reconcile()
    await until(lambda: sum(entry[1] == "started" for entry in trail) == CAP)

    assert hub.limits == [CAP + 1, CAP + 1]
    assert sorted(hub.fabric.opened) == sorted([ENV_D, ENV_A, ENV_B])
    assert len(logged("engine_events_capacity")) == 1

    hub.ids = [ENV_D, ENV_A]
    await watchers.reconcile()
    await until(lambda: ("c", "stopped", ENV_B) in trail)
    assert hub.fabric.open[ENV_B] == 0
    assert len(logged("engine_events_capacity")) == 1

    hub.ids = [ENV_D, ENV_A, ENV_B, ENV_C]
    await watchers.reconcile()
    assert len(logged("engine_events_capacity")) == 2


async def test_a_consumer_that_raises_never_ends_the_stream_or_starves_the_others(
    hub: Hub, logged: Logged
) -> None:
    trail: list[tuple[str, str, int]] = []
    broken = Consumer(trail, "broken", {("container", "die")}, HEALTH_FILTERS, failing=True)
    sound = Consumer(trail, "sound", {("container", "die")}, HEALTH_FILTERS)
    hub.ids = [ENV_A]
    hub.fabric.scripts[ENV_A] = [Attempt(event(), event())]
    watchers = hub.build(broken, sound)

    await watchers.reconcile()
    await until(lambda: [t for t in trail if t[0] == "sound" and t[1] == "container:die"][1:])

    assert hub.fabric.opened == {ENV_A: 1}
    assert not logged("engine_events_failed")
    failures = logged("engine_event_consumer_failed")
    assert len(failures) == 1
    assert {(f["consumer"], f["error"]) for f in failures} == {("Consumer", "ValueError")}
    assert "ValueError: lost detail" in failures[0]["exception"]


async def test_a_consumer_failing_repeatedly_is_logged_once_a_minute_with_the_suppressed_count(
    hub: Hub, logged: Logged
) -> None:
    trail: list[tuple[str, str, int]] = []
    broken = Consumer(trail, "broken", {("container", "die")}, HEALTH_FILTERS, failing=True)
    hub.ids = [ENV_A]
    hub.fabric.scripts[ENV_A] = [
        Attempt(event(), event(), event(), timedelta(seconds=FAILURE_LOG_INTERVAL), event())
    ]
    watchers = hub.build(broken)

    await watchers.reconcile()
    await until(lambda: trail.count(("broken", "container:die", ENV_A)) == 4)

    assert [f["suppressed"] for f in logged("engine_event_consumer_failed")] == [0, 3]


async def test_a_failing_watcher_restarts_after_60_then_doubling_to_15_minutes(
    hub: Hub, logged: Logged
) -> None:
    trail: list[tuple[str, str, int]] = []
    hub.ids = [ENV_A]
    hub.fabric.scripts[ENV_A] = [Attempt(RuntimeError("x"), hold=False) for _ in range(5)]
    watchers = hub.build(Consumer(trail, "c", set(), HEALTH_FILTERS))

    await watchers.reconcile()
    await until(lambda: hub.fabric.opened[ENV_A] == len(RESTART_DELAYS) + 1)

    assert hub.fabric.sleeps == RESTART_DELAYS
    assert [r["error"] for r in logged("engine_events_failed")] == ["RuntimeError"] * 5
    assert trail.count(("c", "stopped", ENV_A)) == len(RESTART_DELAYS)


async def test_the_restart_count_resets_after_a_watcher_ran_ten_minutes(hub: Hub) -> None:
    hub.ids = [ENV_A]
    fail = RuntimeError("x")
    hub.fabric.scripts[ENV_A] = [
        Attempt(fail, hold=False),
        Attempt(fail, hold=False),
        Attempt(LONG_RUN, fail, hold=False),
        Attempt(fail, hold=False),
    ]
    watchers = hub.build(Consumer([], "c", set(), HEALTH_FILTERS))

    await watchers.reconcile()
    await until(lambda: hub.fabric.opened[ENV_A] == RESTART_ATTEMPTS_AFTER_RESET)

    assert hub.fabric.sleeps == [60.0, 120.0, 60.0, 120.0]


async def test_an_unavailable_client_is_retried_on_the_restart_delay(
    hub: Hub, logged: Logged
) -> None:
    hub.ids = [ENV_A]
    hub.fabric.unavailable = {ENV_A}
    watchers = hub.build(Consumer([], "c", set(), HEALTH_FILTERS))

    await watchers.reconcile()
    await until(lambda: len(hub.fabric.sleeps) == len(RESTART_DELAYS))

    assert hub.fabric.sleeps == RESTART_DELAYS
    assert hub.fabric.opened == {}
    assert len(logged("engine_events_failed")) >= len(RESTART_DELAYS)


async def test_a_stream_that_ends_because_the_client_closed_restarts_at_the_next_reconcile(
    hub: Hub,
) -> None:
    trail: list[tuple[str, str, int]] = []
    hub.ids = [ENV_A]
    hub.fabric.scripts[ENV_A] = [Attempt(event(), hold=False)]
    watchers = hub.build(Consumer(trail, "c", {("container", "die")}, HEALTH_FILTERS))

    await watchers.reconcile()
    await until(lambda: ("c", "stopped", ENV_A) in trail)
    assert hub.fabric.sleeps == []
    assert hub.fabric.opened == {ENV_A: 1}

    await reconcile_until(watchers, lambda: hub.fabric.opened[ENV_A] == 2)

    assert hub.fabric.peak[ENV_A] == 1


async def test_a_deleted_environment_is_announced_once_but_one_merely_unwanted_is_not(
    hub: Hub,
) -> None:
    trail: list[tuple[str, str, int]] = []
    hub.ids = [ENV_A, ENV_B]
    watchers = hub.build(
        Remembering(trail, "r", set(), HEALTH_FILTERS),
        Consumer(trail, "plain", set(), HEALTH_FILTERS),
    )
    await watchers.reconcile()

    hub.ids = [ENV_A]
    await watchers.reconcile()
    unwanted = [entry for entry in trail if entry[1] == "removed"]
    hub.existing = {ENV_A}
    await watchers.reconcile()
    await watchers.reconcile()

    assert unwanted == []
    assert [entry for entry in trail if entry[1] == "removed"] == [("r", "removed", ENV_B)]


async def test_a_consumer_that_fails_on_removal_does_not_starve_the_others_or_the_reconcile(
    hub: Hub, logged: Logged
) -> None:
    trail: list[tuple[str, str, int]] = []
    hub.ids = [ENV_A]
    watchers = hub.build(
        Remembering(trail, "bad", set(), HEALTH_FILTERS, failing=True),
        Remembering(trail, "good", set(), HEALTH_FILTERS),
    )
    await watchers.reconcile()

    hub.ids = []
    hub.existing = set()
    await watchers.reconcile()

    assert [e for e in trail if e[1] == "removed"] == [
        ("bad", "removed", ENV_A),
        ("good", "removed", ENV_A),
    ]
    assert logged("engine_event_consumer_failed")


async def test_aclose_ends_every_stream_and_tells_the_consumers(hub: Hub) -> None:
    trail: list[tuple[str, str, int]] = []
    hub.ids = [ENV_A, ENV_B]
    watchers = hub.build(Consumer(trail, "c", set(), HEALTH_FILTERS))
    await watchers.reconcile()
    await until(lambda: sum(hub.fabric.open.values()) == 2)

    await watchers.aclose()

    assert sum(hub.fabric.open.values()) == 0
    assert sorted(t for t in trail if t[1] == "stopped") == [
        ("c", "stopped", ENV_A),
        ("c", "stopped", ENV_B),
    ]
    await watchers.reconcile()
    assert hub.fabric.opened == {ENV_A: 1, ENV_B: 1}


async def test_the_database_plan_puts_health_ruled_environments_first_and_mode_health_only_them(
    health: Subject,
) -> None:
    await health.rule({"kind": "environment"}, environment_id=ENV_B)

    everything = await database_wanted_ids(health.database, health.clock, "all")(10)
    only_health = await database_wanted_ids(health.database, health.clock, "health")(10)
    capped = await database_wanted_ids(health.database, health.clock, "all")(1)

    assert everything[0] == ENV_B
    assert {ENV_A, ENV_B} <= set(everything)
    assert len(set(everything)) == len(everything)
    assert only_health == [ENV_B]
    assert capped == [ENV_B]
