"""Host-change recording: noise limits, the recovery map under drops, replay and stored rows."""

import asyncio
import hashlib
import logging
import shutil
from collections.abc import Awaitable, Callable
from datetime import timedelta
from pathlib import Path

import pytest

from app.db.engine import Database
from app.db.repositories.activity_event import (
    ActivityEvent,
    ActivityEventRepository,
    ActivityFilter,
)
from app.docker_engine.errors import (
    EngineError,
    EnvironmentUnreachable,
    NotFound,
    ResponseTooLarge,
)
from app.docker_engine.models import ContainerInspect, EngineEvent, SwarmService
from app.services.activity import ActivityRecorder, UserActor
from app.subsystems.container_state_classifier import (
    EXITED_ACTION,
    HEALTH_RECOVERED_ACTION,
    UNHEALTHY_ACTION,
    HostChange,
)
from app.subsystems.container_state_recorder import (
    BUCKET_CAPACITY,
    CAP_LOG_SECONDS,
    MAX_WINDOWS,
    NAME,
    QUEUE_SIZE,
    SERVICE_READ_SECONDS,
    WINDOW_SECONDS,
    ContainerStateRecorder,
    RecorderClient,
)
from tests.access_support import ADMIN, ENV_A, ENV_B
from tests.auth_support import FakeClock

SERVICE_LABEL = "com.docker.swarm.service.id"
CRASH = "137"
BURST = 40
SETTLE_STEPS = 5
KNOWN_SERVICE = "realservice1"
FORGED_SERVICE = "forgedservice"
UNKNOWN_LABEL = {SERVICE_LABEL: FORGED_SERVICE}
KNOWN_LABEL = {SERVICE_LABEL: KNOWN_SERVICE}


def hexid(label: str) -> str:
    return hashlib.sha256(label.encode()).hexdigest()


class FakeClient:
    def __init__(self, service_ids: list[str], error: Exception | None = None) -> None:
        self.service_ids = service_ids
        self.error = error
        self.calls = 0
        self.inspected: ContainerInspect | Exception = NotFound(1, "gone")

    @property
    def containers(self) -> "FakeClient":
        return self

    async def inspect(self, container_id: str) -> ContainerInspect:
        if isinstance(self.inspected, Exception):
            raise self.inspected
        return self.inspected

    @property
    def swarm_services(self) -> "FakeClient":
        return self

    async def list(self) -> list[SwarmService]:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return [
            SwarmService.model_validate({"ID": each, "Version": {"Index": 1}})
            for each in self.service_ids
        ]


class Ticker:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now


def ev(
    action: str,
    cid: str,
    *,
    nano: int = 0,
    labels: dict[str, str] | None = None,
    **attributes: str,
) -> EngineEvent:
    return EngineEvent.model_validate(
        {
            "Type": "container",
            "Action": action,
            "Actor": {"ID": hexid(cid), "Attributes": {**attributes, **(labels or {})}},
            "timeNano": nano,
        }
    )


def crash(
    cid: str, *, nano: int = 0, labels: dict[str, str] | None = None, **attributes: str
) -> EngineEvent:
    return ev("die", cid, nano=nano, labels=labels, exitCode=CRASH, **attributes)


async def settle() -> None:
    for _ in range(SETTLE_STEPS):
        await asyncio.sleep(0)


class Sink:
    def __init__(self) -> None:
        self.written: list[tuple[int, HostChange]] = []

    async def __call__(self, environment_id: int, change: HostChange) -> None:
        self.written.append((environment_id, change))

    def actions(self) -> list[str]:
        return [change.action for _, change in self.written]


@pytest.fixture
def ticker() -> Ticker:
    return Ticker()


@pytest.fixture
def sink() -> Sink:
    return Sink()


@pytest.fixture
def recorder(ticker: Ticker, sink: Sink, monkeypatch: pytest.MonkeyPatch) -> ContainerStateRecorder:
    recorder = ContainerStateRecorder(Database(Path("unused.db")), monotonic=ticker)
    monkeypatch.setattr(recorder, "_write", sink)
    return recorder


@pytest.fixture
def client() -> FakeClient:
    return FakeClient([KNOWN_SERVICE])


@pytest.fixture
def served(
    ticker: Ticker, sink: Sink, client: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> ContainerStateRecorder:
    async def client_for(environment_id: int) -> RecorderClient:
        return client

    recorder = ContainerStateRecorder(
        Database(Path("unused.db")), monotonic=ticker, client_for=client_for
    )
    monkeypatch.setattr(recorder, "_write", sink)
    return recorder


async def feed(recorder: ContainerStateRecorder, events: list[EngineEvent], env: int = 1) -> None:
    for event in events:
        await recorder.handle(env, event)
    await settle()


def test_filters_and_wants_cover_the_events_the_classifier_needs(
    recorder: ContainerStateRecorder,
) -> None:
    filters = recorder.filters

    assert filters["type"] == {"container"}
    assert filters["event"] == {"kill", "oom", "die", "destroy", "health_status"}
    assert recorder.wants(ev("health_status: healthy", "c"))
    assert recorder.wants(ev("kill", "c"))
    assert not recorder.wants(ev("start", "c"))


async def test_requested_stop_writes_nothing_and_a_crash_writes_one_row(
    recorder: ContainerStateRecorder, sink: Sink
) -> None:
    await feed(recorder, [ev("kill", "a"), ev("die", "a", exitCode=CRASH), crash("b")])

    assert [change.container_id for _, change in sink.written] == [hexid("b")]
    assert sink.actions() == [EXITED_ACTION]


async def test_repeats_inside_the_window_are_counted_and_the_next_row_carries_the_count(
    recorder: ContainerStateRecorder, sink: Sink, ticker: Ticker
) -> None:
    await feed(recorder, [crash("a"), crash("a"), crash("a")])
    ticker.now += WINDOW_SECONDS
    await feed(recorder, [crash("a")])

    first, second = (change for _, change in sink.written)
    assert "suppressed" not in first.detail
    assert second.detail["suppressed"] == 2


async def test_containers_of_a_known_service_share_a_window_and_actions_are_separate(
    served: ContainerStateRecorder, sink: Sink
) -> None:
    await feed(served, [crash("seed", labels=KNOWN_LABEL)])
    await feed(
        served,
        [
            crash("t1", labels=KNOWN_LABEL),
            crash("t2", labels=KNOWN_LABEL),
            ev("health_status: unhealthy", "t1", labels=KNOWN_LABEL),
        ],
    )

    assert sink.actions() == [EXITED_ACTION, EXITED_ACTION, UNHEALTHY_ACTION]
    assert served._environments[1].windows[(KNOWN_SERVICE, EXITED_ACTION)].suppressed == 1


async def test_a_service_id_that_is_not_a_service_of_the_environment_keys_by_container(
    served: ContainerStateRecorder, sink: Sink, client: FakeClient
) -> None:
    await feed(served, [crash("decoy", labels=UNKNOWN_LABEL)])
    await feed(served, [crash("victim", labels=UNKNOWN_LABEL)])

    assert [change.container_id for _, change in sink.written] == [hexid("decoy"), hexid("victim")]
    assert not served._environments[1].windows[(hexid("victim"), EXITED_ACTION)].suppressed
    assert client.calls == 1


async def test_the_service_list_is_read_once_a_minute_and_a_failed_read_means_no_service_keys(
    served: ContainerStateRecorder, sink: Sink, client: FakeClient, ticker: Ticker
) -> None:
    await feed(served, [crash("a", labels=KNOWN_LABEL), crash("b", labels=KNOWN_LABEL)])
    assert client.calls == 1
    assert served._environments[1].service_ids == {KNOWN_SERVICE}

    ticker.now += SERVICE_READ_SECONDS
    client.error = EnvironmentUnreachable(1, "down")
    await feed(served, [crash("c", labels=KNOWN_LABEL)])

    assert client.calls == 2
    assert served._environments[1].service_ids == frozenset()


async def test_a_container_without_a_service_never_reads_the_service_list(
    served: ContainerStateRecorder, client: FakeClient
) -> None:
    await feed(served, [crash("plain")])

    assert client.calls == 0


def capped_counts(caplog: pytest.LogCaptureFixture) -> list[int]:
    return [
        r.__dict__["dropped"]
        for r in caplog.records
        if r.getMessage() == "host_change_recording_capped"
    ]


async def test_a_burst_above_the_bucket_logs_the_first_drop_then_the_rest_after_the_window(
    recorder: ContainerStateRecorder,
    sink: Sink,
    ticker: Ticker,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING)
    await feed(recorder, [crash(f"c{i}") for i in range(BURST)])

    assert len(sink.written) == int(BUCKET_CAPACITY)
    assert capped_counts(caplog) == [1]

    ticker.now += 2.0
    await feed(recorder, [crash("later1"), crash("later2"), crash("later3")])

    assert len(sink.written) == int(BUCKET_CAPACITY) + 1
    assert capped_counts(caplog) == [1]

    ticker.now += CAP_LOG_SECONDS
    await feed(recorder, [crash("after")])

    dropped_before_window = BURST - int(BUCKET_CAPACITY) - 1 + 2
    assert capped_counts(caplog) == [1, dropped_before_window]


async def test_pending_drops_are_logged_when_the_watcher_stops_and_when_the_recorder_closes(
    recorder: ContainerStateRecorder, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING)
    await feed(recorder, [crash(f"c{i}") for i in range(BURST)])
    pending = BURST - int(BUCKET_CAPACITY) - 1

    recorder.watcher_stopped(1)
    recorder.watcher_stopped(1)
    assert capped_counts(caplog) == [1, pending]

    await feed(recorder, [crash(f"d{i}") for i in range(3)])
    assert capped_counts(caplog) == [1, pending]

    await recorder.aclose()
    assert capped_counts(caplog) == [1, pending, 3]


async def test_buckets_and_windows_are_per_environment(
    recorder: ContainerStateRecorder, sink: Sink
) -> None:
    await feed(recorder, [crash("a")], env=1)
    await feed(recorder, [crash("a")], env=2)

    assert [env for env, _ in sink.written] == [1, 2]


async def test_an_unhealthy_row_dropped_by_the_bucket_still_lets_the_recovery_record(
    recorder: ContainerStateRecorder, sink: Sink, ticker: Ticker
) -> None:
    await feed(recorder, [crash(f"c{i}") for i in range(int(BUCKET_CAPACITY))])
    await feed(recorder, [ev("health_status: unhealthy", "sick")])
    assert UNHEALTHY_ACTION not in sink.actions()

    ticker.now += 2.0
    await feed(recorder, [ev("health_status: healthy", "sick")])

    assert sink.actions()[-1] == HEALTH_RECOVERED_ACTION


async def test_a_healthy_event_for_a_container_never_seen_unhealthy_writes_nothing(
    recorder: ContainerStateRecorder, sink: Sink
) -> None:
    await feed(recorder, [ev("health_status: healthy", "fresh")])

    assert sink.written == []


async def test_a_full_queue_drops_further_rows_without_waiting(
    recorder: ContainerStateRecorder,
    sink: Sink,
    ticker: Ticker,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gate = asyncio.Event()

    async def blocked(environment_id: int, change: HostChange) -> None:
        await gate.wait()
        await sink(environment_id, change)

    monkeypatch.setattr(recorder, "_write", blocked)
    ticker.now += 1_000.0
    for batch in range(3):
        for i in range(int(BUCKET_CAPACITY)):
            await recorder.handle(1, crash(f"b{batch}-{i}"))
        ticker.now += 60.0

    gate.set()
    await settle()

    assert len(sink.written) == QUEUE_SIZE


async def test_window_entries_are_bounded(recorder: ContainerStateRecorder, ticker: Ticker) -> None:
    for i in range(MAX_WINDOWS + 5):
        ticker.now += 2.0
        await recorder.handle(1, crash(f"c{i}"))
        await asyncio.sleep(0)
    await settle()

    assert len(recorder._environments[1].windows) == MAX_WINDOWS


async def test_a_failed_write_is_logged_and_the_next_row_is_still_written(
    recorder: ContainerStateRecorder,
    sink: Sink,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING)
    calls = 0

    async def flaky(environment_id: int, change: HostChange) -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("write failed")
        await sink(environment_id, change)

    monkeypatch.setattr(recorder, "_write", flaky)
    await feed(recorder, [crash("a"), crash("b")])

    failed = [r for r in caplog.records if r.getMessage() == "host_change_record_failed"]
    assert len(failed) == 1
    assert failed[0].__dict__["error"] == "RuntimeError"
    assert failed[0].__dict__["action"] == EXITED_ACTION
    assert [change.container_id for _, change in sink.written] == [hexid("b")]


async def test_a_failed_replay_read_is_logged_and_recording_continues(
    recorder: ContainerStateRecorder,
    sink: Sink,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    class Unreadable:
        def session(self) -> None:
            raise OSError("unreadable")

    caplog.set_level(logging.WARNING)
    monkeypatch.setattr(recorder, "_database", Unreadable())

    await recorder.watcher_started(1)
    await feed(recorder, [crash("a", nano=5)])

    failed = [r for r in caplog.records if r.getMessage() == "host_change_replay_read_failed"]
    assert [r.__dict__["error"] for r in failed] == ["OSError"]
    assert sink.actions() == [EXITED_ACTION]


async def test_removing_an_environment_forgets_it_and_close_waits_for_its_cancelled_writer(
    recorder: ContainerStateRecorder, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = asyncio.Event()

    async def blocked(environment_id: int, change: HostChange) -> None:
        await gate.wait()

    monkeypatch.setattr(recorder, "_write", blocked)
    await feed(recorder, [crash("a")])
    writer = recorder._environments[1].writer
    assert writer is not None and not writer.done()

    recorder.environment_removed(1)
    recorder.environment_removed(1)
    assert 1 not in recorder._environments

    await recorder.aclose()

    assert writer.cancelled()


async def test_close_cancels_writers_and_service_readers_and_later_events_are_ignored(
    served: ContainerStateRecorder, sink: Sink, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = asyncio.Event()

    async def blocked(environment_id: int, change: HostChange) -> None:
        await gate.wait()

    monkeypatch.setattr(served, "_write", blocked)
    await served.handle(1, crash("a", labels=KNOWN_LABEL))
    writer = served._environments[1].writer
    reader = served._environments[1].services_reader
    assert writer is not None and reader is not None

    await served.aclose()
    await served.handle(1, crash("b"))

    assert writer.done() and reader.done()
    assert served._environments == {}


@pytest.fixture
def database(access_template: Path, tmp_path: Path) -> Database:
    path = tmp_path / "dockmin.db"
    shutil.copyfile(access_template, path)
    return Database(path)


async def rows(database: Database, environment_id: int) -> list[ActivityEvent]:
    async with database.session() as db:
        page = await ActivityEventRepository(db).page(
            ActivityFilter(environment_id=environment_id), limit=100
        )
    return list(reversed(page.items))


async def test_rows_are_written_as_the_subsystem_and_a_replay_adds_none(
    database: Database,
    ticker: Ticker,
    clock: FakeClock,
    drain: Callable[[ContainerStateRecorder], Awaitable[None]],
) -> None:
    first = ContainerStateRecorder(database, clock, monotonic=ticker)
    await first.watcher_started(ENV_A)
    await first.handle(ENV_A, crash("c1", nano=111, name="web", image="nginx:1"))
    await first.handle(ENV_A, crash("c1", nano=112))
    await first.handle(ENV_A, ev("health_status: unhealthy", "c2", nano=222, name="db"))
    await first.handle(ENV_A, ev("health_status: healthy", "c2", nano=444, name="db"))
    await drain(first)
    stored = await rows(database, ENV_A)

    assert [(e.actor_subsystem, e.action, e.target_id, e.result) for e in stored] == [
        (NAME, EXITED_ACTION, hexid("c1"), "success"),
        (NAME, UNHEALTHY_ACTION, hexid("c2"), "success"),
        (NAME, HEALTH_RECOVERED_ACTION, hexid("c2"), "success"),
    ]
    assert stored[0].detail == {
        "name": "web",
        "reference": "nginx:1",
        "exit_code": int(CRASH),
        "engine_time_nano": 111,
    }
    assert stored[2].detail == {
        "name": "db",
        "engine_time_nano": 444,
        "recovered_by": "itself",
        "unhealthy_seconds": 0,
        "cause_event_id": stored[1].id,
    }
    assert stored[0].rule_id is None
    assert await rows(database, ENV_B) == []

    clock.advance(timedelta(seconds=30))
    second = ContainerStateRecorder(database, clock, monotonic=ticker)
    await second.watcher_started(ENV_A)
    await second.handle(ENV_A, crash("c1", nano=111))
    await second.handle(ENV_A, crash("c1", nano=112))
    await second.handle(ENV_A, ev("health_status: unhealthy", "c2", nano=222))
    await second.handle(ENV_A, ev("health_status: healthy", "c2", nano=444))
    await second.handle(ENV_A, crash("c3", nano=333))
    await drain(second)

    assert [e.target_id for e in await rows(database, ENV_A)] == [
        hexid("c1"),
        hexid("c2"),
        hexid("c2"),
        hexid("c3"),
    ]


@pytest.fixture
def drain() -> Callable[[ContainerStateRecorder], Awaitable[None]]:
    async def drain(recorder: ContainerStateRecorder) -> None:
        writers = [s.writer for s in recorder._environments.values() if s.writer is not None]
        await asyncio.gather(*writers)

    return drain


TURNED_NANO = 1_767_225_610_000_000_000
RECOVERED_NANO = TURNED_NANO + 24_000_000_000


def unhealthy_web(container_id: str) -> ContainerInspect:
    return ContainerInspect.model_validate(
        {
            "Id": container_id,
            "Name": "/web",
            "Created": "2026-01-01T00:00:00Z",
            "Image": "sha256:aaa",
            "State": {
                "Status": "running",
                "Running": True,
                "Health": {
                    "Status": "unhealthy",
                    "FailingStreak": 3,
                    "Log": [
                        {
                            "ExitCode": 7,
                            "Output": "refused",
                            "Start": "2026-01-01T00:00:08Z",
                            "End": "2026-01-01T00:00:09Z",
                        }
                    ],
                },
            },
            "Config": {"Healthcheck": {"Test": ["CMD", "probe"]}},
        }
    )


@pytest.fixture
def reading(
    database: Database, ticker: Ticker, clock: FakeClock, client: FakeClient
) -> ContainerStateRecorder:
    async def client_for(environment_id: int) -> RecorderClient:
        return client

    return ContainerStateRecorder(database, clock, monotonic=ticker, client_for=client_for)


async def test_an_unhealthy_row_carries_the_failed_check_read_from_the_container(
    database: Database,
    reading: ContainerStateRecorder,
    client: FakeClient,
    drain: Callable[[ContainerStateRecorder], Awaitable[None]],
) -> None:
    client.inspected = unhealthy_web(hexid("web"))

    await reading.handle(ENV_A, ev("health_status: unhealthy", "web", nano=TURNED_NANO))
    await drain(reading)

    [row] = await rows(database, ENV_A)
    assert row.detail == {
        "engine_time_nano": TURNED_NANO,
        "health_exit_code": 7,
        "health_output": "refused",
        "health_checked_at": "2026-01-01T00:00:09Z",
        "health_duration_ms": 1000,
        "health_command": "probe",
        "failing_streak": 3,
    }


@pytest.mark.parametrize(
    ("reply", "code"),
    [
        (NotFound(1, "gone"), "removed"),
        (EnvironmentUnreachable(1, "down"), "unreachable"),
        (ResponseTooLarge(1, "big"), "too_large"),
        (EngineError(1, "odd"), "read_failed"),
        (TimeoutError(), "timeout"),
        (RuntimeError("fault"), "read_failed"),
        (unhealthy_web(hexid("impostor")), "replaced"),
    ],
)
async def test_a_failed_read_still_writes_the_row_and_says_why(
    database: Database,
    reading: ContainerStateRecorder,
    client: FakeClient,
    drain: Callable[[ContainerStateRecorder], Awaitable[None]],
    reply: ContainerInspect | Exception,
    code: str,
) -> None:
    client.inspected = reply

    await reading.handle(ENV_A, ev("health_status: unhealthy", "web"))
    await drain(reading)

    [row] = await rows(database, ENV_A)
    assert row.detail == {"health_unavailable": code}


async def test_a_recovery_after_an_automations_restart_names_the_restart_and_the_rule(
    database: Database,
    reading: ContainerStateRecorder,
    clock: FakeClock,
    drain: Callable[[ContainerStateRecorder], Awaitable[None]],
) -> None:
    await reading.handle(ENV_A, ev("health_status: unhealthy", "web", nano=TURNED_NANO))
    await drain(reading)
    async with database.session() as db:
        restart = await ActivityRecorder(db, clock).record_event(
            UserActor(ADMIN.user_id),
            action="container_restarted",
            target_type="container",
            target_id=hexid("web"),
            environment_id=ENV_A,
            result="success",
            detail={"rule_name": "main-restarter"},
        )

    for event in (
        ev("kill", "web"),
        ev("die", "web", exitCode="143"),
        ev("health_status: healthy", "web", nano=RECOVERED_NANO),
    ):
        await reading.handle(ENV_A, event)
    await drain(reading)

    recovered = (await rows(database, ENV_A))[-1]
    assert recovered.detail == {
        "engine_time_nano": RECOVERED_NANO,
        "recovered_by": "restart",
        "unhealthy_seconds": 24,
        "cause_event_id": restart,
        "restarted_by": "main-restarter",
    }
