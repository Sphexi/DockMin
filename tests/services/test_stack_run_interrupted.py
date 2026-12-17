"""What the row of a Compose stack run holds when its request was cancelled before it ended."""

import asyncio
from typing import Any

import pytest

from tests.access_support import ADMIN, ENV_A
from tests.stack_build_support import BUILD_FILE, seed_build_stack
from tests.stack_run_support import stack_state
from tests.stack_support import Rig, SimRun, project_box, seed_stack_row

SHOP = "shop"


def stack_file(start: str) -> str:
    return f"services:\n  web:\n    image: nginx:1\nx-fake:\n  start: {start}\n"


async def restart_cancelled_while_stopping(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> dict[str, Any]:
    """Cancel a restart during its stop, let the run end and return its only activity row."""
    project_box(rig.host, 1, SHOP, state="running")
    stopping, release = asyncio.Event(), asyncio.Event()
    stop = SimRun.compose_stop

    async def held(self: SimRun, **kwargs: Any) -> Any:
        stopping.set()
        await release.wait()
        return await stop(self, **kwargs)

    monkeypatch.setattr(SimRun, "compose_stop", held)
    restart = asyncio.ensure_future(rig.fresh().actions.restart(ADMIN, ENV_A, SHOP))
    await asyncio.wait_for(stopping.wait(), 10)
    restart.cancel()
    # The request is waiting for its run before the stop is let through.
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await restart
    [row] = await rig.rows("stack_restarted")
    return row


async def test_a_restart_cancelled_during_its_stop_whose_start_fails_names_the_start(
    stack_rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seed_stack_row(stack_rig, ENV_A, SHOP, stack_file("fail"))

    row = await restart_cancelled_while_stopping(stack_rig, monkeypatch)

    detail = row["detail"]
    assert (row["result"], detail["interrupted"]) == ("failure", True)
    assert (detail["phase"], detail["unstarted"], detail["stop_exit_code"]) == ("start", "web", 0)
    assert await stack_state(stack_rig) == ("error", "start", "failure")


async def test_a_restart_cancelled_during_its_stop_that_succeeds_names_no_unstarted_service(
    stack_rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seed_stack_row(stack_rig, ENV_A, SHOP, stack_file("ok"))

    row = await restart_cancelled_while_stopping(stack_rig, monkeypatch)

    assert (row["result"], row["detail"]["interrupted"]) == ("success", True)
    assert {"phase", "unstarted"}.isdisjoint(row["detail"])
    assert await stack_state(stack_rig) == ("active", "start", "success")


async def test_a_deploy_cancelled_before_its_build_that_compose_then_fails_names_what_it_built(
    stack_rig: Rig,
) -> None:
    rig = stack_rig
    await seed_build_stack(rig, text=f"{BUILD_FILE}x-fake:\n  up: fail\n")
    gate = rig.host.hold("pull")
    deploy = asyncio.ensure_future(rig.fresh().actions.deploy(ADMIN, ENV_A, SHOP))
    await asyncio.wait_for(gate.entered.wait(), 10)

    deploy.cancel()
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    gate.release.set()
    with pytest.raises(asyncio.CancelledError):
        await deploy

    [row] = await rig.rows("stack_deployed")
    assert (row["detail"]["interrupted"], row["detail"]["reason"]) == (True, "compose_failed")
    assert row["detail"]["built"].endswith(":built")
