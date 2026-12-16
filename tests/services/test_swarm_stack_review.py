"""What a Swarm stack review says of each service, and what it binds the redeploy to."""

from typing import Any

import pytest

from app.services import swarm_stack_plan
from app.services.pull_credentials import CredentialChoice
from tests.access_support import ADMIN, ENV_A
from tests.image_support import REFERENCE, register
from tests.stack_support import Rig
from tests.swarm_stack_support import (
    NAME,
    DefaultingDaemon,
    create_stack,
    deploy_stack,
    plan_lines,
    redeploy_stack,
    reviewed_plan,
    shop_file,
    simple_file,
)

WEB, API = f"{NAME}_web", f"{NAME}_api"
CHANGED = "This stack changed since you reviewed it; nothing was changed."


async def deployed(rig: Rig, text: str | None = None) -> None:
    await create_stack(rig, text)
    assert (await deploy_stack(rig)).state == "succeeded"


def by_hand(daemon: DefaultingDaemon, name: str) -> dict[str, Any]:
    """Change a service's environment as another client of the manager would."""
    container: dict[str, Any] = daemon.service(name)["TaskTemplate"]["ContainerSpec"]
    container["Env"] = ["BY_HAND=1"]
    return container


async def test_a_service_changed_between_the_review_and_the_submit_is_refused_and_kept(
    defaulting_stack_rig: Rig, defaulting_daemon: DefaultingDaemon
) -> None:
    rig = defaulting_stack_rig
    await deployed(rig)
    await rig.fresh().swarm_actions.update(
        ADMIN, ENV_A, NAME, compose_text=shop_file(web_replicas=3)
    )
    _, reviewed = await reviewed_plan(rig)
    container = by_hand(defaulting_daemon, WEB)
    sent = defaulting_daemon.mutating()

    view = await redeploy_stack(rig, expected_plan=reviewed.digest)

    assert (view.state, view.outcome.reason) == ("failed", "changed_since_review")
    assert f"update service {WEB}" in plan_lines(reviewed) and view.outcome.message == CHANGED
    assert container["Env"] == ["BY_HAND=1"] and defaulting_daemon.mutating() == sent


async def test_a_service_changed_after_the_job_planned_is_not_overwritten(
    defaulting_stack_rig: Rig,
    defaulting_daemon: DefaultingDaemon,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rig = defaulting_stack_rig
    await deployed(rig)
    await rig.fresh().swarm_actions.update(
        ADMIN, ENV_A, NAME, compose_text=shop_file(web_replicas=3)
    )
    sequence = type(rig.fresh().swarm_actions)._sequence

    async def changed_first(*arguments: Any) -> None:
        by_hand(defaulting_daemon, WEB)
        await sequence(*arguments)

    monkeypatch.setattr(type(rig.fresh().swarm_actions), "_sequence", changed_first)

    view = await redeploy_stack(rig)

    assert (view.state, view.outcome.reason) == ("failed", "changed_since_review")
    held = defaulting_daemon.service(WEB)["TaskTemplate"]["ContainerSpec"]
    assert held["Env"] == ["BY_HAND=1"]


async def test_a_version_that_moves_by_itself_does_not_make_a_review_stale(
    defaulting_stack_rig: Rig, defaulting_daemon: DefaultingDaemon
) -> None:
    await deployed(defaulting_stack_rig)
    _, reviewed = await reviewed_plan(defaulting_stack_rig)
    for service in defaulting_daemon.services.values():
        service["Version"]["Index"] += 5

    _, later = await reviewed_plan(defaulting_stack_rig)

    assert later.digest == reviewed.digest


async def test_the_shown_digest_cannot_be_worked_out_from_a_service_specification(
    defaulting_stack_rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    await deployed(defaulting_stack_rig)
    _, first = await reviewed_plan(defaulting_stack_rig)

    monkeypatch.setattr(swarm_stack_plan, "_HELD_KEY", b"another key")
    _, second = await reviewed_plan(defaulting_stack_rig)

    assert first.digest != second.digest


async def test_the_review_marks_as_unchanged_exactly_the_services_the_job_does_not_send(
    defaulting_stack_rig: Rig, defaulting_daemon: DefaultingDaemon
) -> None:
    rig = defaulting_stack_rig
    await deployed(rig)
    defaulting_daemon.service(API)["TaskTemplate"]["ForceUpdate"] = 4
    await rig.fresh().swarm_actions.update(
        ADMIN, ENV_A, NAME, compose_text=shop_file(web_replicas=3)
    )

    _, reviewed = await reviewed_plan(rig)
    view = await redeploy_stack(rig)

    services = [line for line in plan_lines(reviewed) if " service " in line]
    assert services == [f"unchanged service {API}", f"update service {WEB}"]
    assert view.outcome.result.updated == (f"service:{WEB}",)
    assert view.outcome.result.unchanged == (f"service:{API}",)


async def test_a_service_whose_image_moves_to_another_credential_set_is_marked_and_sent(
    defaulting_stack_rig: Rig,
) -> None:
    rig = defaulting_stack_rig
    await register(rig, "main")
    await deployed(rig, simple_file(image=REFERENCE))
    other = await register(rig, "other")
    choices = {REFERENCE: CredentialChoice(other)}
    row, kept = await reviewed_plan(rig)

    rebound = await rig.fresh().swarm_planner.deploy_plan(
        ADMIN, ENV_A, row, remove_orphans=False, choices=choices
    )
    view = await redeploy_stack(rig, expected_plan=rebound.digest, choices=choices)

    assert f"unchanged service {WEB}" in plan_lines(kept)
    assert f"update service {WEB}" in plan_lines(rebound)
    assert view.state == "succeeded", view.outcome
    assert view.outcome.result.updated == (f"service:{WEB}",)
