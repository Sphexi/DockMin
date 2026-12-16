"""What each state of an interrupted recreate allows, and the readings that lead to it."""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from types import SimpleNamespace
from typing import Any

import pytest

from app.db.repositories.open_recreate import OpenRecreate
from app.docker_engine.errors import (
    Conflict,
    EngineError,
    EnvironmentUnreachable,
    NotFound,
    RequestOutcomeUnknown,
)
from app.services.recreate_settlement import (
    POLL_SECONDS,
    SETTLE_READ_SECONDS,
    HostReading,
    RecreateSettler,
    SeenContainer,
    judge,
    judge_late,
)
from tests.provisioning_support import SettleClock

ENVIRONMENT = 1
OLD, NEW, OTHER = "a" * 64, "b" * 64, "c" * 64
NAME, PARKED = "web", f"web-recreating-{'a' * 12}"
STARTED, STARTED_AGAIN = "2026-01-01T00:00:00Z", "2026-01-01T00:05:00Z"
ENTRY = OpenRecreate(ENVIRONMENT, OLD, NAME, PARKED, True, STARTED, actor_user_id=1)
RECORDED = replace(ENTRY, replacement_id=NEW)
REPLACED = replace(RECORDED, replaced=True)
IDLE = replace(ENTRY, was_live=False)


def seen(
    container_id: str, name: str, state: str = "exited", started: str = STARTED
) -> SeenContainer:
    return SeenContainer(container_id, name, state, started)


def reading(
    original: SeenContainer | None,
    replacement: SeenContainer | None = None,
    stranger: SeenContainer | None = None,
) -> HostReading:
    present = [c for c in (original, replacement, stranger) if c is not None]
    by_name = {c.name: c for c in present}
    return HostReading(original, replacement, by_name.get(NAME), by_name.get(PARKED))


@pytest.mark.parametrize(
    ("entry", "found", "expected"),
    [
        (ENTRY, reading(seen(OLD, NAME, "running")), ("restored", None)),
        (ENTRY, reading(seen(OLD, NAME, "paused")), ("restored", None)),
        (ENTRY, reading(seen(OLD, NAME)), (None, "start_original")),
        (IDLE, reading(seen(OLD, NAME)), ("restored", None)),
        (
            ENTRY,
            reading(seen(OLD, NAME, started=STARTED_AGAIN)),
            ("uncertain", "original_stopped_again"),
        ),
        (
            RECORDED,
            reading(seen(OLD, NAME), seen(NEW, "renamed")),
            ("uncertain", "replacement_changed"),
        ),
        (ENTRY, reading(seen(OLD, PARKED)), (None, "rename_original")),
        (RECORDED, reading(seen(OLD, PARKED)), (None, "rename_original")),
        (RECORDED, reading(seen(OLD, PARKED), seen(NEW, NAME, "running")), (None, "remove_new")),
        (
            ENTRY,
            reading(seen(OLD, PARKED), None, seen(OTHER, NAME)),
            ("uncertain", "name_taken"),
        ),
        (
            RECORDED,
            reading(seen(OLD, PARKED), seen(NEW, "renamed")),
            ("uncertain", "replacement_changed"),
        ),
        (ENTRY, reading(seen(OLD, "elsewhere")), ("uncertain", "original_renamed")),
        (REPLACED, reading(seen(OLD, PARKED), seen(NEW, NAME, "running")), ("completed", None)),
        (RECORDED, reading(None, seen(NEW, NAME, "running")), ("completed", None)),
        (
            RECORDED,
            reading(None, seen(NEW, NAME), seen(OTHER, PARKED)),
            ("uncertain", "original_gone"),
        ),
        (ENTRY, reading(None), ("uncertain", "original_gone")),
        (ENTRY, reading(None, None, seen(OTHER, NAME)), ("uncertain", "original_gone")),
        (REPLACED, reading(seen(OLD, PARKED)), ("uncertain", "replacement_changed")),
        (ENTRY, reading(seen(OLD, NAME, "removing")), ("uncertain", "original_unusable")),
    ],
)
def test_each_state_allows_one_action_or_one_end(
    entry: OpenRecreate, found: HostReading, expected: tuple[str | None, str | None]
) -> None:
    verdict = judge(entry, found)

    detail = verdict.finding if verdict.end == "uncertain" else verdict.step
    assert (verdict.end, detail) == expected


@dataclass
class Host:
    """A daemon holding containers by id, whose next answers a test can replace."""

    boxes: dict[str, SeenContainer]
    sent: list[tuple[str, str]] = field(default_factory=list)
    faults: dict[str, list[EngineError]] = field(default_factory=dict)
    effects_before_fault: bool = False

    @property
    def client(self) -> Any:
        return SimpleNamespace(containers=self)

    async def inspect(self, reference: str) -> Any:
        self._fail("inspect")
        for box in sorted(self.boxes.values(), key=lambda each: each.name != reference):
            if reference == box.name or box.container_id.startswith(reference):
                state = SimpleNamespace(
                    status=box.state, started_at=box.started_at, finished_at=box.finished_at
                )
                return SimpleNamespace(id=box.container_id, name=f"/{box.name}", state=state)
        raise NotFound(ENVIRONMENT, "no such container")

    async def rename(self, container_id: str, name: str) -> None:
        self._request("rename", container_id, lambda box: replace(box, name=name))

    async def start(self, container_id: str) -> None:
        self._request(
            "start",
            container_id,
            lambda box: replace(box, state="running", started_at=STARTED_AGAIN),
        )

    async def remove(self, container_id: str, *, force: bool, volumes: bool) -> None:
        assert not volumes
        self.sent.append(("remove", container_id))
        self._fail("remove")
        if self.boxes[container_id].live and not force:
            raise Conflict(ENVIRONMENT, "the container is running")
        del self.boxes[container_id]

    def _request(
        self, verb: str, container_id: str, change: Callable[[SeenContainer], SeenContainer]
    ) -> None:
        self.sent.append((verb, container_id))
        if not self.effects_before_fault:
            self._fail(verb)
        self.boxes[container_id] = change(self.boxes[container_id])
        self._fail(verb)

    def _fail(self, verb: str) -> None:
        waiting = self.faults.get(verb)
        if waiting:
            raise waiting.pop(0)


def host_with(*boxes: SeenContainer, **options: Any) -> Host:
    return Host({box.container_id: box for box in boxes}, **options)


def unanswered() -> EngineError:
    return RequestOutcomeUnknown(ENVIRONMENT, "timed out")


def settler(host: Host, entry: OpenRecreate, clock: SettleClock, **options: Any) -> RecreateSettler:
    return RecreateSettler(
        host.client, entry, sleep=clock.sleep, monotonic=clock.monotonic, **options
    )


async def test_a_parked_original_with_a_recorded_replacement_is_put_back_step_by_step() -> None:
    host = host_with(seen(OLD, PARKED), seen(NEW, NAME, "running"))

    ended = await settler(host, RECORDED, SettleClock()).settle()

    assert ended.end == "restored"
    assert host.sent == [("remove", NEW), ("rename", OLD), ("start", OLD)]
    assert host.boxes == {OLD: seen(OLD, NAME, "running", STARTED_AGAIN)}


async def test_a_step_that_took_effect_without_an_answer_is_not_sent_again() -> None:
    host = host_with(
        seen(OLD, PARKED),
        faults={"rename": [unanswered()], "start": [unanswered()]},
        effects_before_fault=True,
    )

    ended = await settler(host, ENTRY, SettleClock()).settle()

    assert ended.end == "restored"
    assert host.sent == [("rename", OLD), ("start", OLD)]


async def test_a_step_never_answered_is_sent_twice_then_reported_with_its_name() -> None:
    host = host_with(seen(OLD, NAME), faults={"start": [unanswered() for _ in range(9)]})

    ended = await settler(host, ENTRY, SettleClock()).settle()

    assert (ended.end, ended.step) == ("uncertain", "start_original")
    assert host.sent == [("start", OLD)] * 2


async def test_a_rename_that_arrives_after_the_restart_is_seen_and_undone() -> None:
    host = host_with(seen(OLD, NAME))

    def arrive(nap: int) -> None:
        if nap == 2:
            host.boxes[OLD] = replace(host.boxes[OLD], name=PARKED)

    ended = await settler(host, ENTRY, SettleClock(arrive)).settle()

    assert ended.end == "restored"
    assert host.sent == [("start", OLD), ("rename", OLD)]
    assert (host.boxes[OLD].name, host.boxes[OLD].state) == (NAME, "running")


async def test_a_create_still_holding_the_name_conflicts_until_it_shows_under_an_unknown_id() -> (
    None
):
    host = host_with(
        seen(OLD, PARKED), faults={"rename": [Conflict(ENVIRONMENT, "name in use")] * 9}
    )

    def appear(nap: int) -> None:
        if nap == 4:
            host.boxes[OTHER] = seen(OTHER, NAME, "created")

    ended = await settler(host, ENTRY, SettleClock(appear)).settle()

    assert (ended.end, ended.finding) == ("uncertain", "name_taken")
    assert {verb for verb, _ in host.sent} == {"rename"}
    assert ended.left == f"{PARKED} ({OLD}, exited); {NAME} ({OTHER}, created)"


async def test_a_name_that_stays_reserved_ends_at_the_time_limit() -> None:
    host = host_with(
        seen(OLD, PARKED), faults={"rename": [Conflict(ENVIRONMENT, "name in use")] * 99}
    )
    clock = SettleClock()

    ended = await settler(host, ENTRY, clock).settle()

    assert (ended.end, ended.finding, ended.step) == ("uncertain", "name_taken", "rename_original")
    assert clock.now == SETTLE_READ_SECONDS


async def test_a_host_that_does_not_answer_is_read_for_sixty_seconds_and_left_alone() -> None:
    host = host_with(
        seen(OLD, PARKED), faults={"inspect": [EnvironmentUnreachable(ENVIRONMENT, "down")] * 99}
    )
    clock = SettleClock()

    ended = await settler(host, ENTRY, clock).settle()

    assert (ended.end, ended.finding, ended.reading) == ("uncertain", "host_unanswered", None)
    assert clock.now == SETTLE_READ_SECONDS
    assert host.sent == []


async def test_a_host_that_answers_again_within_the_limit_is_settled() -> None:
    host = host_with(
        seen(OLD, PARKED), faults={"inspect": [EnvironmentUnreachable(ENVIRONMENT, "down")] * 10}
    )

    ended = await settler(host, ENTRY, SettleClock()).settle()

    assert ended.end == "restored"


async def test_a_closing_process_gives_up_on_a_host_that_does_not_answer_at_once() -> None:
    host = host_with(faults={"inspect": [EnvironmentUnreachable(ENVIRONMENT, "down")]})
    clock = SettleClock()

    ended = await settler(host, ENTRY, clock, give_up=lambda: True).settle()

    assert (ended.end, clock.now) == ("uncertain", 0.0)


async def test_a_stop_that_arrives_late_is_waited_for_and_the_original_is_started() -> None:
    host = host_with(seen(OLD, NAME, "running"))

    def stop(nap: int) -> None:
        if nap == 5:
            host.boxes[OLD] = seen(OLD, NAME, "exited")

    ended = await settler(host, ENTRY, SettleClock(stop), stop_age=0.0).settle()

    assert ended.end == "restored"
    assert host.sent == [("start", OLD)]


@pytest.mark.parametrize(
    ("stop_timeout", "end", "finding"),
    [
        (None, "restored", "restored"),
        (300, "uncertain", "stop_pending"),
        (-1, "uncertain", "stop_pending"),
    ],
)
async def test_a_running_original_counts_as_untouched_only_once_its_stop_timeout_has_passed(
    stop_timeout: int | None, end: str, finding: str
) -> None:
    host = host_with(seen(OLD, NAME, "running"))
    entry = replace(ENTRY, stop_timeout=stop_timeout)

    ended = await settler(host, entry, SettleClock(), stop_age=0.0).settle()

    assert (ended.end, ended.finding) == (end, finding)
    assert host.sent == []


async def test_a_refused_start_is_reported_at_once_with_the_step() -> None:
    host = host_with(
        seen(OLD, NAME),
        faults={"start": [EngineError(ENVIRONMENT, "port in use", status_code=500)]},
    )
    clock = SettleClock()

    ended = await settler(host, ENTRY, clock).settle()

    assert (ended.finding, ended.step, clock.now) == (
        "step_refused",
        "start_original",
        POLL_SECONDS,
    )


async def test_a_container_whose_id_begins_with_the_name_does_not_hold_the_name() -> None:
    host = host_with(seen("b" * 64, "other"), seen(OLD, "b-parked"))
    entry = replace(ENTRY, name="bbb", parked_name="b-parked", was_live=False)

    ended = await settler(host, entry, SettleClock()).settle()

    assert ended.end == "restored"
    assert host.boxes[OLD].name == "bbb"


STOPPED = "2026-01-01T00:01:05Z"
LATE_ENTRY = replace(
    ENTRY,
    stop_timeout=10,
    stop_sent_at="2026-01-01T00:01:00Z",
    start_sent_at="2026-01-01T00:01:10Z",
)
LATE_RECORDED = replace(LATE_ENTRY, replacement_id=NEW)
NEVER = "0001-01-01T00:00:00Z"
OLD_PARKED = SeenContainer(OLD, PARKED, "exited", STARTED, STOPPED)
OLD_NAMED = replace(OLD_PARKED, name=NAME)
NEW_CREATED = SeenContainer(NEW, NAME, "created", NEVER, NEVER)
NEW_CRASHED = SeenContainer(NEW, NAME, "exited", "2026-01-01T00:01:11Z", "2026-01-01T00:01:12Z")
NEW_RUNNING = SeenContainer(NEW, NAME, "running", "2026-01-01T00:01:11Z", NEVER)


@pytest.mark.parametrize(
    ("entry", "found", "expected"),
    [
        (LATE_RECORDED, reading(OLD_PARKED, NEW_RUNNING), "replacement_runs"),
        (LATE_RECORDED, reading(OLD_PARKED, replace(NEW_RUNNING, name="b")), "replacement_runs"),
        (LATE_RECORDED, reading(OLD_PARKED, NEW_CREATED), "remove_new"),
        (LATE_RECORDED, reading(OLD_PARKED, NEW_CRASHED), "remove_new"),
        (
            LATE_RECORDED,
            reading(OLD_PARKED, replace(NEW_CRASHED, finished_at="2026-01-20T00:00:00Z")),
            "replacement_used",
        ),
        (
            LATE_RECORDED,
            reading(
                OLD_PARKED,
                replace(
                    NEW_CRASHED,
                    started_at="2026-01-20T00:00:00Z",
                    finished_at="2026-01-20T00:00:01Z",
                ),
            ),
            "replacement_used",
        ),
        (
            replace(LATE_RECORDED, start_sent_at=None),
            reading(OLD_PARKED, NEW_CRASHED),
            "replacement_used",
        ),
        (LATE_ENTRY, reading(OLD_PARKED), "rename_original"),
        (LATE_ENTRY, reading(OLD_NAMED), "start_original"),
        (LATE_ENTRY, reading(replace(OLD_PARKED, state="running")), "original_runs"),
        (LATE_ENTRY, reading(replace(OLD_NAMED, state="running")), "restored"),
        (
            LATE_ENTRY,
            reading(replace(OLD_NAMED, finished_at="2026-01-20T00:00:00Z")),
            "original_stopped_by_other",
        ),
        (
            LATE_ENTRY,
            reading(replace(OLD_NAMED, finished_at="2026-01-01T00:00:59Z")),
            "original_stopped_by_other",
        ),
        (
            replace(LATE_ENTRY, stop_timeout=-1),
            reading(OLD_NAMED),
            "original_stopped_by_other",
        ),
        (
            replace(LATE_ENTRY, stop_sent_at=None),
            reading(OLD_PARKED),
            "original_stopped_by_other",
        ),
        (
            replace(LATE_RECORDED, stop_sent_at=None),
            reading(OLD_PARKED, NEW_CREATED),
            "original_stopped_by_other",
        ),
        (
            LATE_ENTRY,
            reading(replace(OLD_PARKED, started_at=STARTED_AGAIN)),
            "original_stopped_again",
        ),
        (
            replace(LATE_ENTRY, was_live=False, stop_sent_at=None),
            reading(OLD_PARKED),
            "rename_original",
        ),
        (LATE_ENTRY, reading(OLD_PARKED, None, seen(OTHER, NAME)), "name_taken"),
        (replace(LATE_RECORDED, replaced=True), reading(OLD_PARKED, NEW_RUNNING), "completed"),
        (LATE_RECORDED, reading(None, NEW_RUNNING), "completed"),
    ],
)
def test_a_late_settlement_changes_only_what_the_recreate_itself_left(
    entry: OpenRecreate, found: HostReading, expected: str
) -> None:
    verdict = judge_late(entry, found)

    ended = verdict.finding if verdict.end == "uncertain" else verdict.end
    assert (verdict.step or ended) == expected


async def allowed() -> None:
    return None


async def test_a_late_settlement_is_refused_by_docker_when_the_replacement_started_meanwhile() -> (
    None
):
    host = host_with(OLD_PARKED, NEW_CREATED)
    checks: list[str] = []

    async def somebody_starts_it() -> None:
        checks.append("checked")
        host.boxes[NEW] = NEW_RUNNING

    ended = await settler(host, LATE_RECORDED, SettleClock(), forbids=somebody_starts_it).settle()

    assert checks == ["checked"]
    assert ended.finding == "replacement_runs"
    assert host.boxes == {OLD: OLD_PARKED, NEW: NEW_RUNNING}


async def test_a_late_settlement_asks_again_before_each_request() -> None:
    host = host_with(OLD_PARKED)
    answers: list[Any] = [None, "acted_on"]

    async def forbids() -> Any:
        return answers.pop(0)

    ended = await settler(host, LATE_ENTRY, SettleClock(), forbids=forbids).settle()

    assert (ended.finding, ended.acted) == ("acted_on", True)
    assert host.sent == [("rename", OLD)]


async def test_a_late_settlement_finishes_a_rollback_step_by_step() -> None:
    host = host_with(OLD_PARKED, NEW_CRASHED)

    ended = await settler(host, LATE_RECORDED, SettleClock(), forbids=allowed).settle()

    assert ended.end == "restored"
    assert host.sent == [("remove", NEW), ("rename", OLD), ("start", OLD)]


async def test_a_stop_sent_long_ago_is_not_waited_for() -> None:
    host = host_with(seen(OLD, NAME, "running"))
    clock = SettleClock()

    ended = await settler(host, LATE_ENTRY, clock, forbids=allowed, stop_age=3600.0).settle()

    assert (ended.end, clock.now) == ("restored", POLL_SECONDS)
