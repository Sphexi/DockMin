"""A busy database never unschedules a job, and the hourly upkeep gives an idle job a next fire."""

import sqlite3
from typing import Any

import pytest

import app.db.engine as engine
from app.db.repositories.job_run import JobRunRepository
from app.db.repositories.scheduled_job import ScheduledJobRepository
from app.scheduler import loop
from app.scheduler.loop import Scheduler
from app.scheduler.schedules import ScheduleInvalid
from tests.scheduler.support import RESTARTER, SEEDED_AT, WEBHOOK, Rig, ScriptedHandler, at, stamp

UNSCHEDULED = "scheduled_job_unscheduled"
FIRE = 60
FAILURES_BEFORE_GIVING_UP = 3
FAR_AWAY = 999_999
BUSY = "database is locked"


class Breaks:
    """Stands in for a method and raises for as long as it holds an error."""

    def __init__(self, original: Any, error: Exception) -> None:
        self.error: Exception | None = error
        self.calls = 0
        self._original = original

    def __get__(self, instance: Any, owner: Any) -> Any:
        async def call(*args: Any, **kwargs: Any) -> Any:
            self.calls += 1
            if self.error is not None:
                raise self.error
            return await self._original(instance, *args, **kwargs)

        return call


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(engine, "_BUSY_BACKOFF_SECONDS", 0)


async def give_up(rig: Rig, scheduler: Scheduler) -> None:
    for _ in range(FAILURES_BEFORE_GIVING_UP):
        await scheduler.tick()


@pytest.mark.parametrize(
    ("owner", "method"),
    [(JobRunRepository, "start"), (ScheduledJobRepository, "rule_owner")],
    ids=["commit", "read"],
)
async def test_a_busy_database_leaves_a_due_job_scheduled_however_often_it_is_met(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, logged: Any, owner: type, method: str
) -> None:
    job = await rig.rule_job("r", next_run=at(FIRE))
    busy = Breaks(getattr(owner, method), sqlite3.OperationalError(BUSY))
    monkeypatch.setattr(owner, method, busy)
    scheduler = rig.scheduler(ScriptedHandler())
    rig.clock.set(at(FIRE))

    for _ in range(FAILURES_BEFORE_GIVING_UP + 1):
        await scheduler.tick()
    still_due = (await rig.job_row(job)).next_run_at
    busy.error = None
    started = await scheduler.tick()
    await scheduler.idle()

    assert (still_due, started) == (stamp(at(FIRE)), 1)
    assert rig.events(UNSCHEDULED) == []
    assert busy.calls > engine.BUSY_RETRY_ATTEMPTS
    assert {record["job_id"] for record in logged("scheduler_job_busy")} == {job}


async def test_a_job_given_up_on_is_rearmed_hourly_and_reported_once_until_it_is_served(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    broken = Breaks(Scheduler._owner_of, RuntimeError("unreadable"))
    monkeypatch.setattr(Scheduler, "_owner_of", broken)
    job = await rig.rule_job("r", next_run=at(FIRE))
    scheduler = rig.scheduler(ScriptedHandler())
    rig.clock.set(at(FIRE))

    await give_up(rig, scheduler)
    first = await scheduler.housekeeping.run()
    rearmed_for = (await rig.job_row(job)).next_run_at
    rig.clock.jump(FIRE)
    await give_up(rig, scheduler)
    given_up_again = (await rig.job_row(job)).next_run_at
    reported_while_broken = len(rig.events(UNSCHEDULED))
    await scheduler.housekeeping.run()
    broken.error = None
    rig.clock.jump(FIRE)
    started = await scheduler.tick()
    await scheduler.idle()
    broken.error = RuntimeError("unreadable")
    rig.clock.jump(FIRE)
    await give_up(rig, scheduler)

    assert (first.jobs_rearmed, rearmed_for) == (1, stamp(at(2 * FIRE)))
    assert (given_up_again, reported_while_broken, started) == (None, 1, 1)
    assert len(rig.events(UNSCHEDULED)) == 2


@pytest.mark.parametrize(
    "gate",
    [
        "UPDATE scheduled_job SET is_enabled = 0",
        f"UPDATE scheduled_job SET paused_until = '{stamp(at(FAR_AWAY))}'",
        f"UPDATE automation_rule SET paused_until = '{stamp(at(FAR_AWAY))}'",
        "UPDATE automation_rule SET is_enabled = 0",
        "INSERT INTO setting (key, value_type, value, updated_at) VALUES "
        f"('subsystem.{RESTARTER}.enabled', 'boolean', 'false', '{SEEDED_AT}')",
        "UPDATE scheduled_job SET schedule_expression = 'not-a-number'",
    ],
    ids=["disabled", "paused", "rule-paused", "rule-disabled", "subsystem-off", "unreadable"],
)
async def test_the_upkeep_leaves_a_job_unscheduled_that_must_not_run(rig: Rig, gate: str) -> None:
    job = await rig.rule_job("r")
    rig.sql(gate)
    scheduler = rig.scheduler(ScriptedHandler())

    result = await scheduler.housekeeping.run()

    assert result.jobs_rearmed == 0
    assert (await rig.job_row(job)).next_run_at is None


async def test_the_upkeep_leaves_an_on_call_job_and_one_without_a_handler_alone(rig: Rig) -> None:
    on_call = await rig.webhook_job("hook")
    unhandled = await rig.refresher_job()
    scheduler = rig.scheduler(ScriptedHandler(WEBHOOK))

    result = await scheduler.housekeeping.run()

    assert result.jobs_rearmed == 0
    assert (await rig.job_row(on_call)).next_run_at is None
    assert (await rig.job_row(unhandled)).next_run_at is None


async def test_a_schedule_with_no_further_fire_is_not_rearmed(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    def exhausted(*args: Any, **kwargs: Any) -> Any:
        raise ScheduleInvalid({"schedule": "This schedule has no further fire times."})

    monkeypatch.setattr("app.scheduler.gates.next_run_at", exhausted)
    monkeypatch.setattr(loop, "next_run_at", exhausted)
    job = await rig.rule_job("r", next_run=at(FIRE))
    scheduler = rig.scheduler(ScriptedHandler())
    rig.clock.set(at(FIRE))
    await scheduler.tick()
    await scheduler.idle()

    result = await scheduler.housekeeping.run()

    assert (result.jobs_rearmed, len(rig.events(UNSCHEDULED))) == (0, 1)
    assert (await rig.job_row(job)).next_run_at is None
