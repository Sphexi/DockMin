"""Success row for a rule run that acted; none for no action, dry run, failure or system task."""

import pytest

from tests.notification_support import add_channel
from tests.scheduler.support import (
    REFRESHER,
    RESTARTER,
    Rig,
    ScriptedHandler,
    at,
    detail_of,
    fails,
    succeeds,
)

SUCCEEDED_ACTION = "automation_run_succeeded"
SUCCEEDED_KEY = "automation_run_succeeded"
RULE_NAME = "nightly"
ATTEMPTED = 3
OWNER = "owner"


async def test_a_successful_run_that_acted_records_the_row_and_queues_it_for_a_subscriber(
    rig: Rig,
) -> None:
    environment = rig.environment()
    rule = await rig.rule(RULE_NAME, owner=rig.user(OWNER), environment_id=environment)
    job = await rig.job(rule_id=rule, next_run=at(60), environment_id=environment)
    channel = await add_channel(rig.database, rig.clock, "ops", [SUCCEEDED_KEY])
    handler = ScriptedHandler()
    handler.behaviour = succeeds(ATTEMPTED)
    scheduler = rig.scheduler(handler)
    run = await rig.start_run(job)

    scheduler.start_claimed(run)
    await scheduler.idle()

    [event] = rig.events(SUCCEEDED_ACTION)
    assert (
        event["actor_type"],
        event["actor_subsystem"],
        event["actor_user_id"],
        event["rule_id"],
        event["job_run_id"],
    ) == ("subsystem", RESTARTER, None, rule, run.id)
    assert (
        event["target_type"],
        event["target_id"],
        event["environment_id"],
        event["result"],
    ) == ("scheduled_job", str(job), environment, "success")
    assert detail_of(event) == {
        "rule_id": rule,
        "rule_name": RULE_NAME,
        "trigger": run.trigger,
        "attempted": ATTEMPTED,
    }
    queued = rig.sql("SELECT channel_id, event_type, event_id FROM notification_outbox")
    assert [(row["channel_id"], row["event_type"], row["event_id"]) for row in queued] == [
        (channel, SUCCEEDED_KEY, event["id"])
    ]


@pytest.mark.parametrize(
    ("trigger", "attempted"),
    [
        pytest.param("schedule", 0, id="nothing-attempted"),
        pytest.param("dry_run", ATTEMPTED, id="dry-run"),
    ],
)
async def test_a_success_that_did_not_act_for_a_rule_records_no_success_row(
    rig: Rig, trigger: str, attempted: int
) -> None:
    handler = ScriptedHandler(RESTARTER)
    handler.behaviour = succeeds(attempted)
    job = await rig.rule_job(RULE_NAME, next_run=at(60))
    scheduler = rig.scheduler(handler)
    run = await rig.start_run(job, trigger)

    scheduler.start_claimed(run, dry_run=trigger == "dry_run")
    await scheduler.idle()

    assert handler.calls
    assert rig.events(SUCCEEDED_ACTION) == []


async def test_a_failed_run_for_a_rule_records_no_success_row(rig: Rig) -> None:
    handler = ScriptedHandler(RESTARTER)
    handler.behaviour = fails()
    job = await rig.rule_job(RULE_NAME, next_run=at(60))
    scheduler = rig.scheduler(handler)
    run = await rig.start_run(job)

    scheduler.start_claimed(run)
    await scheduler.idle()

    assert handler.calls
    assert rig.events(SUCCEEDED_ACTION) == []


async def test_a_success_of_a_system_task_records_no_success_row(rig: Rig) -> None:
    handler = ScriptedHandler(REFRESHER)
    handler.behaviour = succeeds(ATTEMPTED)
    job = await rig.refresher_job(next_run=at(60))
    scheduler = rig.scheduler(handler)
    run = await rig.start_run(job)

    scheduler.start_claimed(run)
    await scheduler.idle()

    assert handler.calls
    assert rig.events(SUCCEEDED_ACTION) == []
