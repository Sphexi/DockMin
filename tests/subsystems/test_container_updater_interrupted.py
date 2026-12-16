"""container-updater when its run is cancelled while an update is being verified."""

import asyncio
from typing import Any

import pytest

from app.db.repositories.open_recreate import OpenRecreate, OpenRecreateRepository
from app.services import container_recreate, recreate_settlement
from app.services.container_joiners import JoinerFollower, JoinerReport
from app.services.container_recreate import ContainerRecreateService
from tests.access_support import ENV_A, STANDARD
from tests.automation_support import counts
from tests.docker_engine.container_engine import CREATED, created_id, engine_time
from tests.docker_engine.fake_engine import Stall
from tests.provisioning_support import OLD
from tests.updater_support import UPDATER, World, container

NEW = created_id(1)
ROLLED_BACK = "container_update_rolled_back"
RECREATED = "container_recreated"
SHORT_WAIT = 0.05
STOP_SENT = engine_time(CREATED + 115)
HELD_RUN_SECONDS = 10
NORMAL_KEYS = {
    "name",
    "reference",
    "image_before",
    "image_after",
    "digest_after",
    "failed_container_id",
    "stage",
    "verify_failure",
    "exit_code",
    "restart_count",
}
RULE_KEYS = {"rule_id", "rule_name"}
WATCHED = {"action": "update", "verify_seconds": 60}
HEALTHCHECK = {
    "Test": ["CMD", "true"],
    "Interval": 5_000_000_000,
    "Timeout": 1_000_000_000,
    "StartPeriod": 0,
}


class CrashesNewContainer:
    """Fails the replacement on its first inspection, after an optional action on the run."""

    def __init__(self, world: World) -> None:
        self.world = world
        self.run: asyncio.Future[Any] | None = None
        self.entered = asyncio.Event()
        self.release = asyncio.Event()
        self.hold_first = False
        world.host.on("inspect", self)

    async def __call__(self) -> None:
        box = self.world.host.boxes.get(NEW)
        if box is None or box.state != "running":
            return
        if self.hold_first:
            self.entered.set()
            await self.release.wait()
        box.state = "exited"
        box.exit_code = 1
        if self.run is not None and not self.hold_first:
            self.run.cancel()


class WatchScript:
    """Stands in for the verification wait: marks the replacement, then stalls until interrupted."""

    def __init__(self, world: World, monkeypatch: pytest.MonkeyPatch, health: str) -> None:
        self.world = world
        self.health = health
        self.waits = 0
        self.stalling = True
        self.stalled = asyncio.Event()
        world.host.boxes[OLD].config["Healthcheck"] = HEALTHCHECK
        monkeypatch.setattr(ContainerRecreateService, "_pause", self._pause)

    async def _pause(self, seconds: float, interrupt: asyncio.Event) -> None:
        self.waits += 1
        for box in self.world.host.boxes.values():
            if box.id != OLD:
                box.health = self.health
        if self.stalling and self.waits > 1:
            self.stalled.set()
            await interrupt.wait()


def start_run(world: World, job: int) -> asyncio.Future[Any]:
    return asyncio.ensure_future(world.run(job))


async def settle_background_work() -> None:
    for _ in range(2):
        await asyncio.gather(
            *(asyncio.all_tasks() - {asyncio.current_task()}), return_exceptions=True
        )


async def test_a_run_cancelled_while_verification_fails_rolls_back_and_writes_one_rollback_row(
    world: World,
) -> None:
    world.new_image(3)
    crash = CrashesNewContainer(world)
    rule_id, job = await world.rule(container("web"))
    crash.run = start_run(world, job)

    with pytest.raises(asyncio.CancelledError):
        await crash.run

    [failure] = world.rows(RECREATED)
    [rolled] = world.rows(ROLLED_BACK)
    assert (world.host.boxes[OLD].name, world.host.boxes[OLD].state) == ("web", "running")
    assert NEW not in world.host.boxes
    assert (failure["result"], failure["detail"]["interrupted"]) == ("failure", True)
    assert rolled["detail"].keys() - RULE_KEYS == NORMAL_KEYS | {"interrupted"}
    assert rolled["detail"]["interrupted"] is True
    assert "settled_late" not in rolled["detail"]
    assert (rolled["actor_subsystem"], rolled["rule_id"], rolled["target_id"]) == (
        UPDATER,
        rule_id,
        OLD,
    )


async def test_the_next_run_against_the_same_digest_is_held_and_recreates_nothing(
    world: World,
) -> None:
    world.new_image(3)
    crash = CrashesNewContainer(world)
    _, job = await world.rule(container("web"))
    crash.run = start_run(world, job)
    with pytest.raises(asyncio.CancelledError):
        await crash.run
    mutations_before = len(world.host.mutations())
    world.advance(HELD_RUN_SECONDS)

    result = await world.run(job)

    assert counts(result)["held"] == 1
    assert len(world.host.mutations()) == mutations_before
    assert len(world.rows(RECREATED)) == 1


async def test_a_sequence_settling_after_the_wait_writes_a_late_failure_row_and_one_rollback_row(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(container_recreate, "settle_seconds", lambda *_: SHORT_WAIT)
    world.new_image(3)
    crash = CrashesNewContainer(world)
    crash.hold_first = True
    _, job = await world.rule(container("web"))
    run = start_run(world, job)
    await crash.entered.wait()

    run.cancel()
    with pytest.raises(asyncio.CancelledError):
        await run
    assert world.rows(ROLLED_BACK) == []
    crash.release.set()
    await settle_background_work()

    first, late = world.rows(RECREATED)
    [rolled] = world.rows(ROLLED_BACK)
    assert first["detail"]["reason"] == "outcome_unknown"
    assert (late["result"], late["detail"]["settled_late"]) == ("failure", True)
    assert rolled["detail"].keys() - RULE_KEYS == NORMAL_KEYS | {"interrupted", "settled_late"}
    assert world.host.boxes[OLD].state == "running"


async def test_a_run_cancelled_outside_verification_writes_no_rollback_row(world: World) -> None:
    world.new_image(3)
    stop = world.host.hold("stop")
    _, job = await world.rule(container("web"))
    run = start_run(world, job)
    await stop.entered.wait()

    run.cancel()
    stop.release.set()
    with pytest.raises(asyncio.CancelledError):
        await run

    [recreated] = world.rows(RECREATED)
    assert (recreated["result"], recreated["detail"]["interrupted"]) == ("success", True)
    assert world.rows(ROLLED_BACK) == []


async def test_a_failed_update_whose_rollback_also_fails_is_counted_and_names_what_was_left(
    world: World,
) -> None:
    world.new_image(3)
    world.host.fail("start", 500, target=NEW)
    world.host.fail("rename", 500, skip=1)
    rule_id, job = await world.rule(container("web"))

    result = await world.run(job)

    [failure] = world.rows(RECREATED)
    [rollback] = world.rows(ROLLED_BACK)
    detail = rollback["detail"]
    parked = world.host.boxes[OLD].name
    assert result.outcome == "failure"
    assert failure["detail"]["rollback_failed"] is True
    assert (rollback["result"], rollback["target_id"], rollback["rule_id"]) == (
        "failure",
        OLD,
        rule_id,
    )
    assert (detail["name"], detail["kept_as"]) == ("web", parked)
    assert parked != "web"
    assert (detail["reason"], detail["stage"], detail["rollback_step"]) == (
        "rollback_failed",
        "start",
        "rename_original",
    )
    assert counts(result)["rollback_failed"] == 1
    assert "rolled_back" not in counts(result)


async def test_a_cancelled_update_whose_rollback_fails_writes_the_failed_rollback_row(
    world: World,
) -> None:
    world.new_image(3)
    world.host.fail("rename", 500, skip=1)
    crash = CrashesNewContainer(world)
    _, job = await world.rule(container("web"))
    crash.run = start_run(world, job)

    with pytest.raises(asyncio.CancelledError):
        await crash.run

    [rollback] = world.rows(ROLLED_BACK)
    assert (rollback["result"], rollback["detail"]["interrupted"]) == ("failure", True)
    assert rollback["detail"]["kept_as"] == world.host.boxes[OLD].name


async def test_an_update_undone_because_the_host_did_not_answer_is_rolled_back_and_not_held(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(recreate_settlement, "POLL_SECONDS", 0.0)
    world.new_image(3)
    world.host.route("POST", "/containers/create", Stall())
    _, job = await world.rule(container("web"))

    result = await world.run(job)
    [failure] = world.rows(RECREATED)
    first_rolled_back = world.rows(ROLLED_BACK)
    world.host.clear_faults()
    again = await world.run(job)

    assert failure["detail"]["reason"] == "outcome_unknown"
    [rolled] = first_rolled_back
    assert (rolled["result"], rolled["detail"]["reason"]) == ("success", "outcome_unknown")
    assert counts(result)["rolled_back"] == 1
    assert (again.outcome, counts(again)["updated"]) == ("success", 1)


async def test_a_cancel_while_the_replacement_reports_unhealthy_rolls_back_and_holds_the_digest(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.new_image(3)
    watch = WatchScript(world, monkeypatch, "unhealthy")
    _, job = await world.rule(container("web"), WATCHED)
    run = start_run(world, job)
    await watch.stalled.wait()

    run.cancel()
    with pytest.raises(asyncio.CancelledError):
        await run

    [failure] = world.rows(RECREATED)
    [rolled] = world.rows(ROLLED_BACK)
    assert (world.host.boxes[OLD].name, world.host.boxes[OLD].state) == ("web", "running")
    assert NEW not in world.host.boxes
    assert (failure["result"], failure["detail"]["interrupted"]) == ("failure", True)
    assert (rolled["detail"]["interrupted"], rolled["detail"]["verify_failure"]) == (
        True,
        "unhealthy",
    )
    world.advance(HELD_RUN_SECONDS)
    result = await world.run(job)
    assert counts(result)["held"] == 1
    assert len(world.rows(RECREATED)) == 1


async def test_a_cancel_before_verification_saw_a_failure_rolls_back_and_the_next_run_retries(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.new_image(3)
    watch = WatchScript(world, monkeypatch, "starting")
    _, job = await world.rule(container("web"), WATCHED)
    run = start_run(world, job)
    await watch.stalled.wait()

    run.cancel()
    with pytest.raises(asyncio.CancelledError):
        await run

    [failure] = world.rows(RECREATED)
    [rolled] = world.rows(ROLLED_BACK)
    assert (world.host.boxes[OLD].name, world.host.boxes[OLD].state) == ("web", "running")
    assert NEW not in world.host.boxes
    assert (failure["result"], failure["detail"]["interrupted"]) == ("failure", True)
    assert rolled["detail"]["verify_failure"] == "interrupted"
    watch.stalling = False
    watch.health = "healthy"
    world.advance(HELD_RUN_SECONDS)
    result = await world.run(job)
    assert "held" not in counts(result)
    assert [row["result"] for row in world.rows(RECREATED)] == ["failure", "success"]


async def leave_parked(world: World, rule_id: int) -> None:
    """Leave `web` as a run of the rule would when cut off after it renamed the original."""
    box = world.host.boxes[OLD]
    started_at = box.inspect()["State"]["StartedAt"]
    parked = f"web-recreating-{OLD[:12]}"
    box.name, box.state = parked, "exited"
    await OpenRecreateRepository(world.db, world.rig.runtime.clock).open_recreate(
        OpenRecreate(
            ENV_A,
            OLD,
            "web",
            parked,
            True,
            started_at,
            stop_sent_at=STOP_SENT,
            subsystem=UPDATER,
            rule_id=rule_id,
            rule_name="Heal web",
        )
    )


@pytest.fixture
def quick_readings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(recreate_settlement, "POLL_SECONDS", 0.0)


async def test_a_run_restores_what_its_rule_left_parked_and_then_updates_it(
    world: World, quick_readings: None
) -> None:
    rule_id, job = await world.rule(container("web"))
    await leave_parked(world, rule_id)
    world.new_image(3)

    result = await world.run(job)

    [recovered, updated] = world.rows(RECREATED)
    assert (recovered["detail"]["reason"], recovered["detail"]["rolled_back"]) == (
        "interrupted",
        True,
    )
    assert updated["result"] == "success"
    assert (result.outcome, counts(result)["updated"]) == ("success", 1)


async def test_a_dry_run_leaves_what_its_rule_left_parked(
    world: World, quick_readings: None
) -> None:
    rule_id, job = await world.rule(container("web"))
    await leave_parked(world, rule_id)

    dry = await world.run(job, dry=True)

    assert dry.reason == "target_missing"
    assert world.verbs() == [] and world.rows() == []


async def test_an_update_the_host_never_answered_is_tried_again_once_the_original_is_back(
    world: World, quick_readings: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.new_image(3)
    world.host.system_time = STOP_SENT
    world.host.route("POST", "/containers/create", Stall())
    _, job = await world.rule(container("web"))
    with monkeypatch.context() as no_time:
        no_time.setattr(recreate_settlement, "SETTLE_READ_SECONDS", 0.0)
        unanswered = await world.run(job)
    world.host.clear_faults()
    world.advance(HELD_RUN_SECONDS)

    result = await world.run(job)

    assert counts(unanswered)["rollback_failed"] == 1
    assert "held" not in counts(result)
    assert counts(result)["updated"] == 1


async def test_an_update_that_failed_its_checks_stays_held_although_its_rollback_got_no_answer(
    world: World, quick_readings: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.new_image(3)
    world.host.system_time = STOP_SENT
    CrashesNewContainer(world)
    world.host.route("DELETE", f"/containers/{NEW}", Stall())
    _, job = await world.rule(container("web"))
    with monkeypatch.context() as no_time:
        no_time.setattr(recreate_settlement, "SETTLE_READ_SECONDS", 0.0)
        failed = await world.run(job)
    world.host.clear_faults()
    world.host.boxes.pop(NEW, None)
    world.advance(HELD_RUN_SECONDS)

    result = await world.run(job)

    assert counts(failed)["rollback_failed"] == 1
    assert (world.host.boxes[OLD].name, world.host.boxes[OLD].state) == ("web", "running")
    assert counts(result)["held"] == 1


async def test_a_leftover_whose_owner_lost_access_is_not_settled_by_the_run(
    world: World, quick_readings: None
) -> None:
    rule_id, job = await world.rule(container("web"), owner=STANDARD.user_id)
    await leave_parked(world, rule_id)

    result = await world.run(job)

    assert result.reason == "target_missing"
    assert world.verbs() == []
    [row] = world.rows(RECREATED)
    assert row["detail"]["recovery"] == "not_permitted"


async def test_a_leftover_that_cannot_be_settled_does_not_stop_the_run(
    world: World, quick_readings: None, monkeypatch: pytest.MonkeyPatch, logged: Any
) -> None:
    async def broken(self: Any, entry: Any) -> Any:
        raise RuntimeError("unreadable")

    monkeypatch.setattr(ContainerRecreateService, "settle_entry", broken)
    world.container_like_web("other", 0xB7)
    world.new_image(3)
    rule_id, job = await world.rule(container("other"))
    await leave_parked(world, rule_id)

    result = await world.run(job)

    assert counts(result)["updated"] == 1
    assert [each["container_id"] for each in logged("open_recreate_not_settled")] == [OLD]


async def test_the_run_counts_the_joiners_that_were_put_back_and_those_that_could_not_be(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def follow(self: Any, outcome: Any) -> JoinerReport:
        return JoinerReport(
            failed=[("one", "verification_failed"), ("two", "verification_failed")],
            rolled_back=1,
            rollback_failed=1,
        )

    monkeypatch.setattr(JoinerFollower, "follow", follow)
    world.new_image(3)
    _, job = await world.rule(container("web"))

    detail = counts(await world.run(job))

    assert (detail["rolled_back"], detail["rollback_failed"]) == (1, 1)
