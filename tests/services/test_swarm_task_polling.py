"""When the tasks of a Swarm service still count as changing, so that its table refreshes itself."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from app.docker_engine.models import SwarmService, SwarmTask
from app.services.swarm import TaskTable, build_task_table
from tests.docker_engine.swarm_engine import MANAGER

NOW = datetime(2026, 3, 1, 12, 0, tzinfo=UTC)
BOUND = timedelta(minutes=5)
SECOND = timedelta(seconds=1)
MINUTE = timedelta(minutes=1)
DAY = timedelta(days=1)
RESTART_EVERY = 6 * SECOND
FAR_OFF = timedelta(hours=1)
POLLS, STALLED, SETTLED = (True, False), (False, True), (False, False)


def task(
    number: int,
    state: str,
    *,
    created: timedelta,
    updated: timedelta | None = None,
    desired: str = "running",
    slot: int | None = 1,
    **fields: Any,
) -> SwarmTask:
    """A task created and last updated this long before NOW."""
    return SwarmTask.model_validate(
        {
            "ID": f"t{number:024d}",
            "Version": {"Index": number},
            "NodeID": MANAGER,
            "Slot": slot,
            "DesiredState": desired,
            "Status": {"State": state},
            "CreatedAt": (NOW - created).isoformat(),
            "UpdatedAt": (NOW - (created if updated is None else updated)).isoformat(),
            **fields,
        }
    )


def ended(number: int, state: str, *, created: timedelta, lived: timedelta = SECOND) -> SwarmTask:
    return task(number, state, created=created, updated=created - lived, desired="shutdown")


def restarts(count: int, *, state: str = "failed", slot: int | None = 1) -> list[SwarmTask]:
    """A task that just started after this many that ended a second after their creation."""
    earlier = [
        task(
            number,
            state,
            created=RESTART_EVERY * (count + 1 - number),
            updated=RESTART_EVERY * (count + 1 - number) - SECOND,
            desired="shutdown",
            slot=slot,
        )
        for number in range(1, count + 1)
    ]
    return [*earlier, task(count + 1, "starting", created=SECOND, slot=slot)]


def table_of(
    *tasks: SwarmTask,
    changed: timedelta = DAY,
    mode: str = "replicated",
    update: str | None = None,
    now: datetime = NOW,
    watched: timedelta = timedelta(0),
) -> TaskTable:
    service = SwarmService.model_validate(
        {
            "ID": "s" * 25,
            "Version": {"Index": 1},
            "UpdatedAt": (NOW - changed).isoformat(),
            "UpdateStatus": None if update is None else {"State": update},
        }
    )
    return build_task_table(
        tasks,
        service=service,
        now=now,
        watched_since=now - watched,
        mode=mode,
        hostnames={},
        linkable=frozenset(),
    )


def outcome(table: TaskTable) -> tuple[bool, bool]:
    return table.polling, table.stalled


@pytest.mark.parametrize(
    ("updated", "expected"),
    [(BOUND - SECOND, POLLS), (BOUND, STALLED)],
    ids=["inside the bound", "at the bound"],
)
def test_a_pending_task_refreshes_the_table_until_it_has_not_changed_for_the_bound(
    updated: timedelta, expected: tuple[bool, bool]
) -> None:
    table = table_of(task(1, "pending", created=updated), changed=updated)

    assert outcome(table) == expected


def test_a_stuck_task_beside_one_that_is_changing_does_not_end_the_refresh() -> None:
    stuck = task(1, "pending", created=DAY)
    changing = task(2, "preparing", created=SECOND, slot=2)

    assert outcome(table_of(stuck, changing, changed=SECOND)) == POLLS


def test_settled_tasks_are_neither_refreshed_nor_called_unchanging() -> None:
    table = table_of(ended(1, "failed", created=DAY), task(2, "running", created=DAY))

    assert outcome(table) == SETTLED


WATCHES = pytest.mark.parametrize(
    ("watched", "expected"),
    [(BOUND - SECOND, POLLS), (BOUND, STALLED), (-SECOND, STALLED)],
    ids=["inside the bound", "at the bound", "from the future"],
)


@WATCHES
@pytest.mark.parametrize("updated", ["", "0001-01-01T00:00:00Z", "yesterday"])
def test_a_task_without_a_readable_time_refreshes_the_table_while_it_is_watched(
    updated: str, watched: timedelta, expected: tuple[bool, bool]
) -> None:
    table = table_of(task(1, "pending", created=SECOND, UpdatedAt=updated), watched=watched)

    assert outcome(table) == expected


@pytest.mark.parametrize(
    ("manager_ahead_by", "watched", "expected"),
    [
        (FAR_OFF, BOUND - SECOND, POLLS),
        (FAR_OFF, BOUND, STALLED),
        (BOUND, BOUND, STALLED),
        (MINUTE, BOUND, POLLS),
        (-MINUTE, BOUND, POLLS),
        (-BOUND, timedelta(0), STALLED),
        (-FAR_OFF, timedelta(0), STALLED),
    ],
)
def test_a_manager_clock_off_by_the_bound_never_refreshes_the_table_past_the_watch(
    manager_ahead_by: timedelta, watched: timedelta, expected: tuple[bool, bool]
) -> None:
    just_changed = task(1, "preparing", created=timedelta(0))

    table = table_of(
        just_changed, changed=timedelta(0), now=NOW - manager_ahead_by, watched=watched
    )

    assert outcome(table) == expected


@WATCHES
@pytest.mark.parametrize("state", ["failed", "rejected", "complete"])
@pytest.mark.parametrize(
    ("slot", "mode"), [(1, "replicated"), (None, "global")], ids=["slot", "node"]
)
def test_restarts_whose_kept_history_is_shorter_than_the_bound_refresh_while_watched(
    state: str,
    slot: int | None,
    mode: str,
    watched: timedelta,
    expected: tuple[bool, bool],
) -> None:
    table = table_of(*restarts(4, state=state, slot=slot), mode=mode, watched=watched)

    assert outcome(table) == expected


def test_restarts_refresh_the_table_for_the_bound_after_the_service_changed() -> None:
    assert outcome(table_of(*restarts(4), changed=BOUND, watched=BOUND)) == POLLS


@pytest.mark.parametrize("manager_ahead_by", [timedelta(0), FAR_OFF])
def test_restarts_that_the_history_shows_for_the_bound_end_the_refresh_at_once(
    manager_ahead_by: timedelta,
) -> None:
    tasks = [
        ended(1, "failed", created=BOUND + MINUTE),
        ended(2, "failed", created=MINUTE),
        task(3, "starting", created=SECOND),
    ]

    assert outcome(table_of(*tasks, now=NOW - manager_ahead_by)) == STALLED


@WATCHES
def test_a_restart_after_a_long_run_refreshes_the_table_while_watched(
    watched: timedelta, expected: tuple[bool, bool]
) -> None:
    crashed = ended(1, "failed", created=DAY, lived=DAY - MINUTE)

    table = table_of(
        crashed, task(2, "preparing", created=SECOND), changed=2 * DAY, watched=watched
    )

    assert outcome(table) == expected


@pytest.mark.parametrize(
    "replaced",
    [
        pytest.param(ended(1, "shutdown", created=DAY, lived=DAY - MINUTE), id="stopped"),
        pytest.param(ended(1, "failed", created=DAY), id="failed before the change"),
    ],
)
def test_a_slow_rollout_refreshes_the_table_however_long_it_is_watched(
    replaced: SwarmTask,
) -> None:
    table = table_of(
        replaced,
        task(2, "preparing", created=SECOND),
        changed=FAR_OFF,
        update="updating",
        watched=FAR_OFF,
    )

    assert outcome(table) == POLLS


@pytest.mark.parametrize(
    ("mode", "update", "watched", "expected"),
    [
        ("replicated", None, timedelta(0), POLLS),
        ("global", None, timedelta(0), POLLS),
        ("replicated", None, BOUND, STALLED),
        ("replicated", "completed", BOUND, STALLED),
        ("replicated", "updating", BOUND, POLLS),
        ("replicated", "rollback_started", BOUND, POLLS),
        ("job", None, BOUND, STALLED),
    ],
)
def test_a_late_task_with_no_earlier_one_kept_refreshes_while_watched_or_in_an_update(
    mode: str, update: str | None, watched: timedelta, expected: tuple[bool, bool]
) -> None:
    table = table_of(task(1, "starting", created=SECOND), mode=mode, update=update, watched=watched)

    assert outcome(table) == expected


@pytest.mark.parametrize(
    ("completed", "expected"), [(MINUTE, POLLS), (FAR_OFF, STALLED)], ids=["lately", "long ago"]
)
def test_a_job_refreshes_past_the_watch_only_while_its_tasks_complete(
    completed: timedelta, expected: tuple[bool, bool]
) -> None:
    done = task(1, "complete", created=DAY, updated=completed, desired="complete")
    started = task(2, "starting", created=SECOND, desired="complete", slot=2)

    assert outcome(table_of(done, started, mode="job", watched=BOUND)) == expected
