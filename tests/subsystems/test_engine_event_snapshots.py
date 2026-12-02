"""The snapshot consumer: relevance, debounce, maximum wait, minimum gap and timer lifetime."""

import asyncio

import pytest

from app.docker_engine.models import EngineEvent
from app.subsystems.engine_event_snapshots import SnapshotEventConsumer

ENV_A = 1
ENV_B = 2
GUARD = 5.0
TICK = 0.5


def event(type_: str, action: str) -> EngineEvent:
    return EngineEvent.model_validate({"Type": type_, "Action": action, "Actor": {"ID": "x"}})


class World:
    """A fake monotonic clock; a sleeper wakes only when `advance` passes its deadline."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.pokes: list[tuple[int, float, float]] = []
        self.sleepers: list[tuple[float, asyncio.Future[None]]] = []
        self.sleeps = 0
        self.consumer = SnapshotEventConsumer(self, monotonic=self.clock, sleep=self.sleep)

    def clock(self) -> float:
        return self.now

    def poke_after(self, environment_id: int, observed: float) -> None:
        self.pokes.append((environment_id, observed, self.now))

    async def sleep(self, seconds: float) -> None:
        self.sleeps += 1
        waiter: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self.sleepers.append((self.now + seconds, waiter))
        await waiter

    async def advance(self, by: float) -> None:
        for _ in range(round(by / TICK)):
            self.now += TICK
            for entry in [e for e in self.sleepers if e[0] <= self.now]:
                self.sleepers.remove(entry)
                entry[1].set_result(None)
            await self.settle()

    async def feed(
        self, environment_id: int, type_: str, action: str, *, after: float = 0.0
    ) -> None:
        await self.advance(after)
        await self.consumer.handle(environment_id, event(type_, action))

    async def settle(self) -> None:
        for _ in range(10):
            await asyncio.sleep(0)


@pytest.fixture
def world() -> World:
    return World()


@pytest.mark.parametrize(
    ("type_", "action", "expected"),
    [
        ("container", "start", True),
        ("container", "die", True),
        ("container", "health_status: healthy", True),
        ("container", "health_status: unhealthy", True),
        ("container", "kill", False),
        ("container", "oom", False),
        ("container", "exec_start: sh", False),
        ("image", "pull", True),
        ("image", "tag", True),
        ("image", "create", False),
        ("network", "create", True),
        ("network", "connect", False),
        ("volume", "destroy", True),
        ("volume", "mount", False),
        ("service", "remove", True),
        ("service", "destroy", False),
        ("node", "create", True),
        ("node", "update", False),
        ("daemon", "reload", False),
    ],
)
def test_wants_matches_only_snapshot_relevant_pairs(
    world: World, type_: str, action: str, expected: bool
) -> None:
    assert world.consumer.wants(event(type_, action)) is expected


def test_filters_cover_every_relevant_pair_and_the_health_prefix(world: World) -> None:
    filters = world.consumer.filters

    assert filters["type"] == {"container", "image", "network", "volume", "service", "node"}
    assert {"health_status", "remove", "untag", "import", "unpause"} <= filters["event"]


async def test_burst_of_ten_events_gives_one_poke_two_seconds_after_the_last(world: World) -> None:
    async with asyncio.timeout(GUARD):
        for _ in range(10):
            await world.feed(ENV_A, "container", "start", after=0.1)
        last = world.now
        await world.advance(5.0)

    assert world.pokes == [(ENV_A, last, last + 2.0)]


async def test_irrelevant_event_starts_no_timer(world: World) -> None:
    async with asyncio.timeout(GUARD):
        await world.feed(ENV_A, "container", "kill")
        await world.advance(5.0)

    assert world.pokes == []
    assert world.sleeps == 0


async def test_continuous_events_poke_at_the_maximum_wait_then_respect_the_minimum_gap(
    world: World,
) -> None:
    async with asyncio.timeout(GUARD):
        start = world.now
        await world.feed(ENV_A, "container", "start")
        for _ in range(40):
            await world.feed(ENV_A, "container", "start", after=1.5)

    assert world.pokes[0][2] == start + 15.0
    gaps = [b[2] - a[2] for a, b in zip(world.pokes, world.pokes[1:], strict=False)]
    assert len(world.pokes) >= 3
    assert all(gap >= 15.0 for gap in gaps)


async def test_second_burst_inside_the_minimum_gap_waits_for_the_gap(world: World) -> None:
    async with asyncio.timeout(GUARD):
        await world.feed(ENV_A, "volume", "create")
        await world.advance(3.0)
        first = world.pokes[0][2]
        await world.feed(ENV_A, "volume", "destroy")
        second_observed = world.now
        await world.advance(20.0)

    assert [p[2] for p in world.pokes] == [first, first + 15.0]
    assert world.pokes[1][1] == second_observed


async def test_second_burst_after_the_gap_pokes_two_seconds_after_its_last_event(
    world: World,
) -> None:
    async with asyncio.timeout(GUARD):
        await world.feed(ENV_A, "volume", "create")
        await world.advance(3.0)
        await world.feed(ENV_A, "volume", "destroy", after=30.0)
        await world.advance(3.0)

    assert world.pokes[1][2] == world.pokes[1][1] + 2.0


async def test_environments_debounce_independently(world: World) -> None:
    async with asyncio.timeout(GUARD):
        await world.feed(ENV_A, "image", "pull")
        await world.feed(ENV_B, "network", "create")
        await world.advance(3.0)

    assert sorted(p[0] for p in world.pokes) == [ENV_A, ENV_B]


async def test_watcher_stopped_cancels_the_timer_and_forgets_the_burst(world: World) -> None:
    async with asyncio.timeout(GUARD):
        await world.consumer.watcher_started(ENV_A)
        await world.feed(ENV_A, "container", "die")
        world.consumer.watcher_stopped(ENV_A)
        await world.advance(20.0)

    assert world.pokes == []


async def test_aclose_cancels_pending_timers_and_ignores_later_events(world: World) -> None:
    async with asyncio.timeout(GUARD):
        await world.feed(ENV_A, "container", "die")
        await world.feed(ENV_B, "container", "die")
        await world.consumer.aclose()
        await world.feed(ENV_A, "container", "die")
        await world.advance(20.0)

    assert world.pokes == []


async def test_failing_poke_is_logged_and_the_next_burst_still_pokes(world: World) -> None:
    calls: list[int] = []

    def flaky(environment_id: int, observed: float) -> None:
        calls.append(environment_id)
        if len(calls) == 1:
            raise RuntimeError("refresher gone")

    world.poke_after = flaky  # type: ignore[method-assign]
    async with asyncio.timeout(GUARD):
        await world.feed(ENV_A, "container", "die")
        await world.advance(3.0)
        await world.feed(ENV_A, "container", "die", after=30.0)
        await world.advance(3.0)

    assert calls == [ENV_A, ENV_A]
