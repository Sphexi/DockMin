"""What ends an updating rule's holds and drops its queued run: the change itself, nothing else."""

from collections.abc import Iterable
from typing import Any

import pytest
from fastapi import FastAPI

from app.db.repositories.automation_rule import AutomationRule
from app.db.repositories.updater_hold import Hold, HoldTarget, UpdaterHoldRepository
from app.scheduler.loop import Scheduler
from tests.access_support import ADMIN
from tests.docker_engine.container_engine import ContainerEngine
from tests.job_support import job_of_rule, job_services_on_hosts
from tests.services.test_automation_prune_rules import LABELS, arguments, edit_to
from tests.web.environment_support import World

CONTAINER = "a" * 64
SERVICE = "svc1"
STACK = "shop"
UPDATE = {"action": "update", "verify_seconds": 30, "require_healthy": True}
OTHER_LABELS = LABELS.replace("web", "db")
REFUSAL = ("container", "recreate_refusal")
ROLLBACKS = {("container", "rollback"), ("service", "rollback"), ("stack", "rollback")}


async def hold_everything(app: FastAPI, rule: AutomationRule) -> None:
    async with app.state.runtime.database.session() as db:
        holds = UpdaterHoldRepository(db, app.state.runtime.auth.clock)
        environment_id = rule.environment_id or 0
        container = HoldTarget(rule.id, environment_id, "container", CONTAINER)
        await holds.put(container, Hold("rollback", digest="sha256:d"))
        await holds.put(container, Hold("recreate_refusal", reason="not_recreatable"))
        for target in (
            HoldTarget(rule.id, environment_id, "service", SERVICE),
            HoldTarget(rule.id, environment_id, "stack", STACK),
        ):
            await holds.put(target, Hold("rollback", digest="sha256:d"))


async def held(app: FastAPI, rule: AutomationRule) -> set[tuple[str, str]]:
    async with app.state.runtime.database.session() as db:
        rows = await db.fetch_limited(
            "SELECT target_type, kind FROM updater_hold WHERE rule_id = ?", (rule.id,), limit=10
        )
    return {(row["target_type"], row["kind"]) for row in rows}


@pytest.mark.parametrize(
    ("changes", "kept"),
    [
        pytest.param({"name": "Renamed"}, ROLLBACKS, id="name"),
        pytest.param({"schedule_expression": "7200"}, ROLLBACKS, id="schedule"),
        pytest.param({"target_selector": OTHER_LABELS}, ROLLBACKS, id="target"),
        pytest.param({"parameters": UPDATE | {"prune_replaced": True}}, ROLLBACKS, id="pruning"),
        pytest.param(
            {"parameters": UPDATE | {"verify_seconds": 90}}, {("stack", "rollback")}, id="watch"
        ),
        pytest.param(
            {"parameters": UPDATE | {"require_healthy": False}},
            {("service", "rollback"), ("stack", "rollback")},
            id="health",
        ),
    ],
)
async def test_an_edit_ends_only_the_rollback_holds_whose_verification_it_changes(
    started_app: FastAPI,
    world: World,
    shared_host: ContainerEngine,
    changes: dict[str, Any],
    kept: set[tuple[str, str]],
) -> None:
    async with job_services_on_hosts(started_app) as services:
        rule = await services.rules.create(ADMIN, **arguments(world, parameters=UPDATE))
        await hold_everything(started_app, rule)

        await services.rules.update(ADMIN, rule.id, **edit_to(rule, **changes))

    assert await held(started_app, rule) == kept | {REFUSAL}


async def test_pausing_and_switching_a_rule_keeps_its_holds_and_names_only_its_own_job(
    started_app: FastAPI,
    world: World,
    shared_host: ContainerEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    woken: list[list[int]] = []
    monkeypatch.setattr(Scheduler, "wake", lambda self, job_ids: woken.append(list[int](job_ids)))
    async with job_services_on_hosts(started_app) as services:
        rule = await services.rules.create(ADMIN, **arguments(world, parameters=UPDATE))
        await hold_everything(started_app, rule)
        woken.clear()

        await services.rules.enable(ADMIN, rule.id)
        await services.rules.pause(ADMIN, rule.id, duration="1h")
        await services.rules.resume(ADMIN, rule.id)
        await services.rules.resume(ADMIN, rule.id)
        await services.rules.update(ADMIN, rule.id, **edit_to(rule, name="Renamed"))
        await services.rules.disable(ADMIN, rule.id)

    job_id = (await job_of_rule(started_app, rule.id))["id"]
    assert woken == [[job_id], [job_id], [job_id], [], [], [job_id]]
    assert await held(started_app, rule) == ROLLBACKS | {REFUSAL}


async def test_switching_a_subsystem_names_only_its_own_jobs(
    started_app: FastAPI,
    world: World,
    shared_host: ContainerEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    woken: set[int] = set()

    def wake(self: Scheduler, job_ids: Iterable[int]) -> None:
        woken.update(job_ids)

    async with job_services_on_hosts(started_app) as services:
        rule = await services.rules.create(ADMIN, **arguments(world, parameters=UPDATE))
        monkeypatch.setattr(Scheduler, "wake", wake)

        await services.jobs.set_subsystem_enabled(ADMIN, rule.subsystem, enabled=False)

    assert woken == {(await job_of_rule(started_app, rule.id))["id"]}
