"""How a Compose stack run is recorded when it fails, is cancelled or cannot be stored."""

import asyncio
from typing import Any

import pytest

from app.compose_cli.buildx import BUILD_TIMEOUT_SECONDS
from app.compose_cli.errors import ComposeTimedOut
from app.db.repositories.stack import StackRepository
from app.logging import REDACTED
from app.services.object_locks import ObjectKey
from app.services.stack_deploy import StackOperationFailed
from tests.access_support import ADMIN, ENV_A
from tests.image_support import REFERENCE, binding_rows, digest, register
from tests.object_support import drain_background
from tests.stack_build_support import BUILD_FILE, seed_build_stack
from tests.stack_run_support import (
    STORED_COMMIT,
    SettleWindow,
    attach_git_source,
    cancelled,
    deployed_commit,
    logged_errors,
    refuse_bindings,
    refuse_stack_state,
    refuse_stack_state_of_the_request,
    stack_state,
    watch_lock_while_recording,
)
from tests.stack_support import Rig, SimRun, project_box, seed_stack_row
from tests.support import present

SHOP = "shop"
STACK_KEY = ObjectKey(ENV_A, "stack", SHOP)
PULLED_DIGEST = digest(7)
OPERATION_TIMEOUT = 25.0
SETTLE_MARGIN = 30.0
RUN_DETAIL = {"pulled", "services_running", "sub_resources"}
COMPOSE_EXITED = "Docker Compose exited with status 3."
COMPOSE_TIMED_OUT = "Docker Compose did not finish in time. What it did on the host is not known."
SETTLE_TIMED_OUT = "The operation did not finish in time. What it did is not known."
SECRET_FILE_LINE = "SENTINEL-secret-file-line"
SECRET_FILE_USE = "    secrets: [key]\nsecrets:\n  key:\n    file: ./key.txt\n"
NOT_RECORDED = "The operation ran, but dockmin could not record the result."


def stack_file(image: str = "nginx:1", script: str = "up: ok") -> str:
    return f"services:\n  web:\n    image: {image}\nx-fake:\n  {script}\n"


async def test_a_failed_deploy_records_what_it_built_but_not_what_it_pulled_or_left_running(
    stack_rig: Rig, caplog: pytest.LogCaptureFixture
) -> None:
    rig = stack_rig
    await register(rig, "only")
    await seed_build_stack(rig, text=f"{BUILD_FILE}x-fake:\n  up: fail\n")
    await refuse_stack_state(rig)
    await refuse_bindings(rig)

    with pytest.raises(StackOperationFailed) as failed:
        await rig.fresh().actions.deploy(ADMIN, ENV_A, SHOP)

    row = (await rig.rows("stack_deployed"))[-1]
    assert (failed.value.reason, failed.value.result) == ("compose_failed", None)
    assert (row["result"], row["detail"]["reason"]) == ("failure", "compose_failed")
    assert row["detail"]["built"].endswith(":built")
    assert RUN_DETAIL.isdisjoint(row["detail"])
    assert logged_errors(caplog) == ["stack_state_write_failed", "stack_binding_failed"]


async def test_a_cancelled_deploy_that_compose_then_fails_binds_its_pull_and_writes_one_row(
    stack_rig: Rig,
) -> None:
    rig = stack_rig
    set_id = await register(rig, "only")
    seeded = await seed_stack_row(rig, ENV_A, SHOP, stack_file(REFERENCE, "up: fail"))
    await attach_git_source(rig, seeded.stack_id)
    rig.host.pull_digest = PULLED_DIGEST
    gate = rig.host.hold("pull")
    deploy = asyncio.ensure_future(rig.fresh().actions.deploy(ADMIN, ENV_A, SHOP))
    await asyncio.wait_for(gate.entered.wait(), 10)

    deploy.cancel()
    gate.release.set()
    with pytest.raises(asyncio.CancelledError):
        await deploy

    [row] = await rig.rows("stack_deployed")
    [binding] = await binding_rows(rig.db)
    detail = row["detail"]
    assert (row["result"], detail["interrupted"]) == ("failure", True)
    assert (detail["reason"], detail["message"]) == ("compose_failed", COMPOSE_EXITED)
    assert RUN_DETAIL.isdisjoint(detail)
    assert await stack_state(rig) == ("error", "deploy", "failure")
    assert (binding["registry_credential_id"], binding["observed_digest"]) == (
        set_id,
        PULLED_DIGEST,
    )
    assert await deployed_commit(rig, seeded.stack_id) is None
    assert len(rig.engine.locks) == 0


async def test_a_cancelled_request_waits_the_operation_and_build_time_then_settles_late(
    stack_rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = stack_rig
    seeded = await seed_build_stack(rig)
    await attach_git_source(rig, seeded.stack_id)
    rig.sim.operation_timeout = OPERATION_TIMEOUT
    gate = rig.host.hold("pull")
    window = SettleWindow(monkeypatch)
    deploy = asyncio.ensure_future(rig.fresh().actions.deploy(ADMIN, ENV_A, SHOP))
    await asyncio.wait_for(gate.entered.wait(), 10)

    await cancelled(deploy)
    [unknown] = await rig.rows("stack_deployed")
    unknown_state = await stack_state(rig)
    held = rig.engine.locks.holder_of(STACK_KEY)
    gate.release.set()
    await drain_background()

    [_, late] = await rig.rows("stack_deployed")
    assert window.seconds == [OPERATION_TIMEOUT + BUILD_TIMEOUT_SECONDS + SETTLE_MARGIN]
    assert (unknown["detail"]["reason"], unknown["detail"]["message"]) == (
        "outcome_unknown",
        SETTLE_TIMED_OUT,
    )
    assert RUN_DETAIL.isdisjoint(unknown["detail"])
    assert unknown_state == ("error", "deploy", "outcome_unknown")
    assert held is not None
    assert (late["result"], late["detail"]["settled_late"]) == ("success", True)
    assert late["detail"]["built"].endswith(":built")
    assert late["detail"]["pulled"] == 1
    assert await stack_state(rig) == ("active", "deploy", "success")
    assert await deployed_commit(rig, seeded.stack_id) == STORED_COMMIT
    assert len(rig.engine.locks) == 0


async def test_a_restart_that_fails_to_stop_is_stored_as_a_failed_stop(stack_rig: Rig) -> None:
    rig = stack_rig
    await seed_stack_row(rig, ENV_A, SHOP, stack_file(script="stop: fail"))
    project_box(rig.host, 1, SHOP, state="running")

    with pytest.raises(StackOperationFailed):
        await rig.fresh().actions.restart(ADMIN, ENV_A, SHOP)

    [row] = await rig.rows("stack_restarted")
    assert (row["detail"]["phase"], row["detail"]["unstarted"]) == ("stop", "web")
    assert "stop_exit_code" not in row["detail"]
    assert await stack_state(rig) == ("error", "stop", "failure")


async def test_a_restart_cancelled_while_its_start_fails_is_stored_as_a_failed_start(
    stack_rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = stack_rig
    await seed_stack_row(rig, ENV_A, SHOP, stack_file(script="start: fail"))
    project_box(rig.host, 1, SHOP, state="running")
    starting, release = asyncio.Event(), asyncio.Event()
    start = SimRun.compose_start

    async def held(self: SimRun, **kwargs: Any) -> Any:
        starting.set()
        await release.wait()
        return await start(self, **kwargs)

    monkeypatch.setattr(SimRun, "compose_start", held)
    restart = asyncio.ensure_future(rig.fresh().actions.restart(ADMIN, ENV_A, SHOP))
    await asyncio.wait_for(starting.wait(), 10)

    restart.cancel()
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await restart

    [row] = await rig.rows("stack_restarted")
    detail = row["detail"]
    assert (detail["interrupted"], detail["reason"]) == (True, "compose_failed")
    assert (detail["phase"], detail["unstarted"], detail["stop_exit_code"]) == ("start", "web", 0)
    assert RUN_DETAIL.isdisjoint(detail)
    assert await stack_state(rig) == ("error", "start", "failure")


async def test_a_deploy_compose_does_not_finish_in_time_says_so_and_returns_no_result(
    stack_rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = stack_rig
    await seed_stack_row(rig, ENV_A, SHOP, stack_file())

    async def timed_out(self: SimRun, **kwargs: Any) -> Any:
        kwargs["on_start"]()
        raise ComposeTimedOut(("up",), None, "")

    monkeypatch.setattr(SimRun, "compose_up", timed_out)

    with pytest.raises(StackOperationFailed) as failed:
        await rig.fresh().actions.deploy(ADMIN, ENV_A, SHOP)

    [row] = await rig.rows("stack_deployed")
    assert (str(failed.value), failed.value.result) == (COMPOSE_TIMED_OUT, None)
    assert (row["detail"]["reason"], row["detail"]["message"]) == (
        "outcome_unknown",
        COMPOSE_TIMED_OUT,
    )
    assert RUN_DETAIL.isdisjoint(row["detail"])
    assert await stack_state(rig) == ("error", "deploy", "outcome_unknown")


async def test_a_deploy_its_own_session_cannot_store_is_stored_once_by_another_under_the_lock(
    stack_rig: Rig, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    rig = stack_rig
    seeded = await seed_stack_row(rig, ENV_A, SHOP, stack_file())
    await attach_git_source(rig, seeded.stack_id)
    await refuse_stack_state_of_the_request(rig)
    held = watch_lock_while_recording(monkeypatch, rig, STACK_KEY)

    outcome = await rig.fresh().actions.deploy(ADMIN, ENV_A, SHOP)

    [row] = await rig.rows("stack_deployed")
    assert (outcome.status, row["result"]) == ("active", "success")
    assert await stack_state(rig) == ("active", "deploy", "success")
    assert await deployed_commit(rig, seeded.stack_id) == STORED_COMMIT
    assert held == [True, True]
    assert logged_errors(caplog) == ["stack_finalise_retrying"]
    assert len(rig.engine.locks) == 0


async def test_a_deploy_that_cannot_be_stored_fails_as_unknown_without_a_result(
    stack_rig: Rig, caplog: pytest.LogCaptureFixture
) -> None:
    rig = stack_rig
    await seed_stack_row(rig, ENV_A, SHOP, stack_file())
    await refuse_stack_state(rig)

    with pytest.raises(StackOperationFailed) as failed:
        await rig.fresh().actions.deploy(ADMIN, ENV_A, SHOP)

    row = (await rig.rows("stack_deployed"))[-1]
    assert (failed.value.reason, str(failed.value)) == ("outcome_unknown", NOT_RECORDED)
    assert failed.value.result is None
    assert (row["result"], row["detail"]["reason"]) == ("failure", "outcome_unknown")
    assert logged_errors(caplog) == ["stack_finalise_retrying", "stack_finalise_failed"]
    assert await stack_state(rig) == ("unknown", None, None)


async def test_a_failed_build_log_hides_the_content_of_the_stacks_secret_files(
    stack_rig: Rig,
) -> None:
    rig = stack_rig
    buildx = present(rig.buildx)
    seeded = await seed_build_stack(rig, text=f"{BUILD_FILE}{SECRET_FILE_USE}")
    files = StackRepository(rig.db, rig.registry.vault, rig.clock).files
    await files.put_file(seeded.stack_id, "key.txt", content=SECRET_FILE_LINE, secret=True)
    (buildx.directory / "stderr.txt").write_text(f"step {SECRET_FILE_LINE}\n", encoding="utf-8")
    (buildx.directory / "exit").write_text("1", encoding="utf-8")

    with pytest.raises(StackOperationFailed) as failed:
        await rig.fresh().actions.deploy(ADMIN, ENV_A, SHOP)

    assert failed.value.reason == "build_failed"
    assert f"step {REDACTED}" in failed.value.stderr
    assert SECRET_FILE_LINE not in failed.value.stderr
