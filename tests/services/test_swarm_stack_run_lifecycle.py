"""How a Swarm stack run is recorded when it fails, is cancelled or cannot be stored."""

import asyncio
from typing import Any

import pytest
import yaml

from app.docker_engine.swarm_resources import ServicesApi
from app.services.object_locks import ObjectKey
from app.services.stack_deploy import StackOperationFailed
from app.services.swarm_stack_outcomes import SwarmStackOutcome
from tests.access_support import ADMIN, ENV_A
from tests.image_support import REFERENCE, REFERENCE_KEY, binding_rows, register
from tests.object_support import drain_background
from tests.stack_run_support import (
    SettleWindow,
    attach_git_source,
    cancelled,
    deployed_commit,
    logged_errors,
    refuse_bindings,
    refuse_stack_state,
    refuse_stack_state_of_the_request,
    stack_state,
    stall_first_recording,
    watch_lock_while_recording,
)
from tests.stack_support import Rig
from tests.swarm_stack_support import NAME, StackDaemon, seed_swarm_stack

STACK_KEY = ObjectKey(ENV_A, "stack", NAME.lower())
STACK_FILE = yaml.safe_dump(
    {"services": {"api": {"image": REFERENCE}, "web": {"image": REFERENCE}}}
)
NETWORK = "network/Shop_default"
API, WEB = "Shop_api", "Shop_web"
PLAN_TIMEOUT = 45.0
SETTLE_MARGIN = 30.0
# The sequence is given two seconds beyond its timeout.
ENDS_AT_ONCE = -1.8
TIMED_OUT = "The operation did not finish in time. What it did on the host is not known."
NOT_RECORDED = "The operation ran, but dockmin could not record the result."


async def seeded(rig: Rig) -> int:
    """Store the two-service stack and return its id."""
    return (await seed_swarm_stack(rig, STACK_FILE)).id


def result_of(error: StackOperationFailed) -> SwarmStackOutcome:
    assert isinstance(error.result, SwarmStackOutcome)
    return error.result


async def test_a_deploy_stopped_by_an_unexpected_error_still_records_what_it_created(
    swarm_stack_rig: Rig, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    rig = swarm_stack_rig
    await register(rig, "only")
    await seeded(rig)
    await refuse_stack_state(rig)
    await refuse_bindings(rig)
    create = ServicesApi.create

    async def broken_for_web(self: ServicesApi, spec: Any, **kwargs: Any) -> Any:
        if spec["Name"] == WEB:
            raise RuntimeError
        return await create(self, spec, **kwargs)

    monkeypatch.setattr(ServicesApi, "create", broken_for_web)

    with pytest.raises(RuntimeError):
        await rig.fresh().swarm_actions.deploy(ADMIN, ENV_A, NAME)

    row = (await rig.rows("stack_deployed"))[-1]
    assert (row["result"], row["detail"]["reason"]) == ("failure", "RuntimeError")
    assert row["detail"]["created"] == f"{NETWORK},service/{API}"
    assert f"Service {WEB} Creating" in row["detail"]["progress"]
    assert logged_errors(caplog) == [
        "swarm_stack_state_write_failed",
        "swarm_stack_binding_failed",
    ]


async def test_a_cancelled_request_waits_the_plan_time_then_settles_late_with_what_was_sent(
    swarm_stack_rig: Rig, stack_daemon: StackDaemon, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = swarm_stack_rig
    set_id = await register(rig, "only")
    await seeded(rig)
    rig.compose.timeout_seconds = PLAN_TIMEOUT
    stack_daemon.refuse_create.add(WEB)
    stack_daemon.gate = asyncio.Event()
    window = SettleWindow(monkeypatch)
    deploy = asyncio.ensure_future(rig.fresh().swarm_actions.deploy(ADMIN, ENV_A, NAME))
    await asyncio.wait_for(stack_daemon.arrived.wait(), 10)

    await cancelled(deploy)
    [unknown] = await rig.rows("stack_deployed")
    unknown_state = await stack_state(rig)
    held = rig.engine.locks.holder_of(STACK_KEY)
    stack_daemon.gate.set()
    await drain_background()

    [_, late] = await rig.rows("stack_deployed")
    [binding] = await binding_rows(rig.db)
    assert window.seconds == [PLAN_TIMEOUT + SETTLE_MARGIN]
    assert (unknown["detail"]["reason"], unknown["detail"]["message"]) == (
        "outcome_unknown",
        TIMED_OUT,
    )
    assert unknown["detail"]["created"] == NETWORK
    assert unknown_state == ("error", "deploy", "outcome_unknown")
    assert held is not None
    assert (late["result"], late["detail"]["settled_late"]) == ("failure", True)
    assert (late["detail"]["reason"], late["detail"]["failed_object"]) == (
        "engine_rejected",
        f"service/{WEB}",
    )
    assert late["detail"]["created"] == f"{NETWORK},service/{API}"
    assert await stack_state(rig) == ("error", "deploy", "failure")
    assert (binding["image_reference"], binding["registry_credential_id"]) == (
        REFERENCE_KEY,
        set_id,
    )
    assert binding["observed_digest"] == stack_daemon.digest
    assert len(rig.engine.locks) == 0


async def test_a_deploy_past_its_deadline_says_so_and_returns_what_it_had_created(
    swarm_stack_rig: Rig, stack_daemon: StackDaemon
) -> None:
    rig = swarm_stack_rig
    await seeded(rig)
    rig.compose.timeout_seconds = ENDS_AT_ONCE
    stack_daemon.gate = asyncio.Event()

    with pytest.raises(StackOperationFailed) as failed:
        await rig.fresh().swarm_actions.deploy(ADMIN, ENV_A, NAME)
    stack_daemon.gate.set()

    [row] = await rig.rows("stack_deployed")
    assert (failed.value.reason, str(failed.value)) == ("outcome_unknown", TIMED_OUT)
    assert result_of(failed.value).created == ("network:Shop_default",)
    assert row["detail"]["message"] == TIMED_OUT
    assert row["detail"]["created"] == NETWORK
    assert await stack_state(rig) == ("error", "deploy", "outcome_unknown")


async def test_a_deploy_its_own_session_cannot_store_is_stored_once_by_another_under_the_lock(
    swarm_stack_rig: Rig, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    rig = swarm_stack_rig
    await register(rig, "only")
    stack_id = await seeded(rig)
    await attach_git_source(rig, stack_id)
    await refuse_stack_state_of_the_request(rig)
    held = watch_lock_while_recording(monkeypatch, rig, STACK_KEY)

    outcome = await rig.fresh().swarm_actions.deploy(ADMIN, ENV_A, NAME)

    [row] = await rig.rows("stack_deployed")
    assert (outcome.status, row["result"]) == ("active", "success")
    assert row["detail"]["binding"] == "created"
    assert await stack_state(rig) == ("active", "deploy", "success")
    assert await deployed_commit(rig, stack_id) is None
    assert held == [True, True]
    assert logged_errors(caplog) == ["swarm_stack_finalise_retrying"]
    assert len(rig.engine.locks) == 0


async def test_a_deploy_that_cannot_be_stored_fails_as_unknown_with_what_it_created(
    swarm_stack_rig: Rig, caplog: pytest.LogCaptureFixture
) -> None:
    rig = swarm_stack_rig
    await seeded(rig)
    await refuse_stack_state(rig)

    with pytest.raises(StackOperationFailed) as failed:
        await rig.fresh().swarm_actions.deploy(ADMIN, ENV_A, NAME)

    row = (await rig.rows("stack_deployed"))[-1]
    result = result_of(failed.value)
    assert (failed.value.reason, str(failed.value)) == ("outcome_unknown", NOT_RECORDED)
    assert (result.message, result.status) == (NOT_RECORDED, "error")
    assert result.created == ("network:Shop_default", f"service:{API}", f"service:{WEB}")
    assert (row["result"], row["detail"]["reason"]) == ("failure", "outcome_unknown")
    assert logged_errors(caplog) == [
        "swarm_stack_finalise_retrying",
        "swarm_stack_finalise_failed",
    ]
    assert await stack_state(rig) == ("unknown", None, None)


async def test_a_deploy_cancelled_while_its_result_is_stored_leaves_one_success_row(
    swarm_stack_rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = swarm_stack_rig
    await seeded(rig)
    entered = stall_first_recording(monkeypatch)
    deploy = asyncio.ensure_future(rig.fresh().swarm_actions.deploy(ADMIN, ENV_A, NAME))
    await asyncio.wait_for(entered.wait(), 10)

    await cancelled(deploy)

    [row] = await rig.rows("stack_deployed")
    assert (row["result"], row["detail"]["interrupted"]) == ("success", True)
    assert await stack_state(rig) == ("active", "deploy", "success")
    assert len(rig.engine.locks) == 0
