"""How a Swarm stack plan reads the host: together but in order, once, and only its own configs."""

import asyncio
import json
import re
from collections.abc import Callable
from itertools import product
from pathlib import Path
from typing import Any

import pytest
import yaml

import app.docker_engine.swarm_resources as swarm_resources
import app.services.swarm_stack_actions as actions_module
from app.services.object_inspector import EnvironmentUnavailable
from app.services.stack_deploy import ChangedSinceReview, StackRejected
from app.services.swarm_configs import SwarmObjectListTooLarge
from app.services.swarm_stack_plan import HOST_READS, REGISTRY_LOOKUPS
from app.services.swarm_stacks import MAX_SPELLING_LISTS
from tests.access_support import ADMIN, ENV_A
from tests.docker_engine.fake_engine import json_reply, split_version
from tests.stack_support import Rig
from tests.swarm_stack_support import (
    NAME,
    NAMESPACE_LABEL,
    PLAIN_IMAGE,
    StackDaemon,
    compose_commands,
    create_stack,
    deploy_stack,
    namespaced_service,
    plan_lines,
    redeploy_stack,
    reviewed_plan,
    seed_swarm_stack,
    shop_file,
    simple_file,
    swarm_services,
)

DEADLINE_SECONDS = 10
SERVICE = re.compile(r"/services/[^/]+")
EXTERNAL = re.compile(r"/(networks|configs|secrets)/[^/]+")
LOOKUP = re.compile(r"/distribution/.+/json")
SERVICES = [f"s{number:02d}" for number in range(HOST_READS + 2)]
REGISTRY_IMAGES = [f"registry.example.com/app{n}:1" for n in range(REGISTRY_LOOKUPS + 2)]
SMALL_LIST_BYTES = 8 * 1024
OVERSIZED = b"x" * SMALL_LIST_BYTES
SPELLINGS = ["".join(letters) for letters in product("sS", "hH", "oO", "pP")]


class HeldReads:
    """Holds the daemon's answers to the matching reads until `batch` of them have arrived.

    The held ones are then answered last to first. A path in `failing` answers 500 at once, and
    with `forever` the others are never answered.
    """

    def __init__(
        self, daemon: StackDaemon, matching: re.Pattern[str], batch: int, *, forever: bool = False
    ) -> None:
        self.batch = batch
        self.forever = forever
        self.failing: set[str] = set()
        self.in_flight = 0
        self.most = 0
        self.full = asyncio.Event()
        self._turns: list[asyncio.Event] = []
        self._matching = matching
        self._reply: Callable[[Any, bytes], Any] = daemon._reply

    async def reply(self, scope: Any, body: bytes) -> Any:
        _, path = split_version(scope["path"])
        if scope["method"] != "GET" or self._matching.fullmatch(path) is None:
            return await self._reply(scope, body)
        self.in_flight += 1
        self.most = max(self.most, self.in_flight)
        try:
            if path in self.failing:
                return json_reply({"message": "engine detail"}, 500)
            await self._wait()
            return await self._reply(scope, body)
        finally:
            self.in_flight -= 1

    async def _wait(self) -> None:
        if len(self._turns) >= self.batch:
            return
        ordinal = len(self._turns)
        turn = asyncio.Event()
        self._turns.append(turn)
        if len(self._turns) == self.batch:
            self.full.set()
            if not self.forever:
                turn.set()
        await turn.wait()
        if ordinal:
            self._turns[ordinal - 1].set()


def hold(
    monkeypatch: pytest.MonkeyPatch,
    daemon: StackDaemon,
    matching: re.Pattern[str],
    batch: int,
    *,
    forever: bool = False,
) -> HeldReads:
    held = HeldReads(daemon, matching, batch, forever=forever)
    monkeypatch.setattr(daemon, "_reply", held.reply)
    return held


def compose_directory(rig: Rig) -> Path:
    return rig.data_dir.parent / "compose"


def config_runs(rig: Rig) -> int:
    return compose_commands(compose_directory(rig)).count("config")


def services_file(images: dict[str, str]) -> str:
    return yaml.safe_dump({"services": {name: {"image": image} for name, image in images.items()}})


async def plan_of(rig: Rig, stack: Any, **options: Any) -> Any:
    planner = rig.fresh().swarm_planner
    return await planner.deploy_plan(ADMIN, ENV_A, stack, remove_orphans=False, **options)


async def many_services(rig: Rig, daemon: StackDaemon) -> Any:
    stack = await seed_swarm_stack(rig, services_file(dict.fromkeys(SERVICES, PLAIN_IMAGE)))
    for name in SERVICES:
        daemon.add_service(namespaced_service(f"{NAME}_{name}", NAME))
    return stack


async def test_service_documents_read_together_give_the_same_plan_in_any_reply_order(
    swarm_stack_rig: Rig, stack_daemon: StackDaemon, monkeypatch: pytest.MonkeyPatch
) -> None:
    stack = await many_services(swarm_stack_rig, stack_daemon)
    plain = await plan_of(swarm_stack_rig, stack)
    held = hold(monkeypatch, stack_daemon, SERVICE, HOST_READS)

    async with asyncio.timeout(DEADLINE_SECONDS):
        reversed_plan = await plan_of(swarm_stack_rig, stack)

    assert held.most == HOST_READS
    assert plan_lines(reversed_plan) == plan_lines(plain) and reversed_plan.digest == plain.digest
    assert [(s.item.name, s.version) for s in reversed_plan.services] == [
        (s.item.name, s.version) for s in plain.services
    ]


async def test_external_objects_that_are_missing_are_named_in_file_order_in_any_reply_order(
    swarm_stack_rig: Rig, stack_daemon: StackDaemon, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = ["zeta", "alpha", "mid"]
    data = yaml.safe_load(simple_file(networks=names, configs=names))
    data["networks"] = {name: {"external": True} for name in names}
    data["configs"] = {name: {"external": True} for name in names}
    stack = await seed_swarm_stack(swarm_stack_rig, yaml.safe_dump(data, sort_keys=False))
    with pytest.raises(StackRejected) as plain:
        await plan_of(swarm_stack_rig, stack)
    held = hold(monkeypatch, stack_daemon, EXTERNAL, len(names))

    async with asyncio.timeout(DEADLINE_SECONDS):
        with pytest.raises(StackRejected) as reversed_replies:
            await plan_of(swarm_stack_rig, stack)

    assert held.most == len(names) and len(plain.value.fields) == 2 * len(names)
    assert list(reversed_replies.value.fields.items()) == list(plain.value.fields.items())


async def test_one_failing_read_cancels_the_reads_after_it_and_a_cancelled_plan_ends_them_all(
    swarm_stack_rig: Rig, stack_daemon: StackDaemon, monkeypatch: pytest.MonkeyPatch
) -> None:
    stack = await many_services(swarm_stack_rig, stack_daemon)
    held = hold(monkeypatch, stack_daemon, SERVICE, HOST_READS, forever=True)

    running = asyncio.ensure_future(plan_of(swarm_stack_rig, stack))
    async with asyncio.timeout(DEADLINE_SECONDS):
        await held.full.wait()
        running.cancel()
        with pytest.raises(asyncio.CancelledError):
            await running
    left_by_the_cancelled = held.in_flight
    failing = hold(monkeypatch, stack_daemon, SERVICE, HOST_READS, forever=True)
    failing.failing = {f"/services/{stack_daemon.service_id(f'{NAME}_{SERVICES[0]}')}"}
    async with asyncio.timeout(DEADLINE_SECONDS):
        with pytest.raises(EnvironmentUnavailable):
            await plan_of(swarm_stack_rig, stack)

    assert left_by_the_cancelled == 0
    assert failing.most > 1 and failing.in_flight == 0


async def test_digest_lookups_at_one_registry_run_four_at_a_time_and_keep_the_file_order(
    swarm_stack_rig: Rig, stack_daemon: StackDaemon, monkeypatch: pytest.MonkeyPatch
) -> None:
    images = {f"s{ordinal}": image for ordinal, image in enumerate(REGISTRY_IMAGES)}
    stack = await seed_swarm_stack(swarm_stack_rig, services_file(images))
    plain = await plan_of(swarm_stack_rig, stack)
    held = hold(monkeypatch, stack_daemon, LOOKUP, REGISTRY_LOOKUPS)

    async with asyncio.timeout(DEADLINE_SECONDS):
        plan = await plan_of(swarm_stack_rig, stack)

    assert held.most == REGISTRY_LOOKUPS
    assert list(plan.pinned) == REGISTRY_IMAGES and plan.unpinned == ()
    assert plan.digest == plain.digest


async def test_a_deploy_job_and_a_redeploy_job_each_resolve_the_file_once(
    swarm_stack_rig: Rig, stack_daemon: StackDaemon
) -> None:
    rig = swarm_stack_rig
    await create_stack(rig)
    before_deploy = config_runs(rig)
    await deploy_stack(rig)
    after_deploy = config_runs(rig)

    view = await redeploy_stack(rig)

    assert view.state == "succeeded", view.outcome
    assert after_deploy - before_deploy == 1
    assert config_runs(rig) - after_deploy == 2


async def test_a_second_plan_from_the_same_resolved_file_repeats_no_finding(
    swarm_stack_rig: Rig, stack_daemon: StackDaemon
) -> None:
    data = yaml.safe_load(simple_file(networks=["outer"], cap_add=["NET_ADMIN"]))
    data["networks"] = {"outer": {"external": True, "name": "host"}}
    stack = await seed_swarm_stack(swarm_stack_rig, yaml.safe_dump(data))
    planner = swarm_stack_rig.fresh().swarm_planner

    first = await planner.deploy_plan(
        ADMIN, ENV_A, stack, remove_orphans=False, resolve_images=False
    )
    second = await planner.deploy_plan(
        ADMIN, ENV_A, stack, remove_orphans=False, resolved=first.resolved
    )
    fresh = await plan_of(swarm_stack_rig, stack)

    assert second.resolved.findings == fresh.resolved.findings
    assert second.restricted == fresh.restricted and len(fresh.restricted) == 2
    assert second.digest == fresh.digest


async def test_a_member_that_appears_while_the_job_takes_its_locks_refuses_the_redeploy(
    swarm_stack_rig: Rig, stack_daemon: StackDaemon, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = swarm_stack_rig
    await create_stack(rig)
    await deploy_stack(rig)
    row, plan = await reviewed_plan(rig)
    forget = actions_module.SwarmStackActions._forget

    def add_then_forget(self: Any, *arguments: Any) -> None:
        stack_daemon.add_service(namespaced_service(f"{NAME}_late", NAME))
        forget(self, *arguments)

    monkeypatch.setattr(actions_module.SwarmStackActions, "_forget", add_then_forget)
    sent = len(stack_daemon.mutating())

    with pytest.raises(ChangedSinceReview):
        await rig.fresh().swarm_actions.redeploy(
            ADMIN,
            ENV_A,
            NAME,
            expected_file_digest=row.compose_file_digest,
            expected_inputs_digest=row.inputs_digest or "",
            expected_plan=plan.digest,
        )

    assert len(stack_daemon.mutating()) == sent


async def test_a_create_asks_no_registry_and_the_first_deployment_still_pins(
    swarm_stack_rig: Rig, stack_daemon: StackDaemon
) -> None:
    await create_stack(swarm_stack_rig)
    asked_by_create = [p for p in stack_daemon.paths() if "/distribution/" in p]

    await deploy_stack(swarm_stack_rig)

    image = stack_daemon.service(f"{NAME}_web")["TaskTemplate"]["ContainerSpec"]["Image"]
    assert asked_by_create == []
    assert image == f"{PLAIN_IMAGE}@{stack_daemon.digest}"


async def test_another_stacks_oversized_configs_do_not_block_a_redeploy_but_do_block_a_remove(
    swarm_stack_rig: Rig, stack_daemon: StackDaemon, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = swarm_stack_rig
    await create_stack(rig)
    await deploy_stack(rig)
    stack_daemon.add_config("other_big", OVERSIZED, {NAMESPACE_LABEL: "other"})
    monkeypatch.setattr(swarm_resources, "CONFIG_LIST_BYTES", SMALL_LIST_BYTES)
    stack_daemon.requests.clear()

    view = await redeploy_stack(rig)
    detail = await swarm_services(rig).stacks.managed_detail(ADMIN, ENV_A, NAME)

    filters = {
        label
        for request in stack_daemon.calls("GET", "/configs")
        for label in json.loads(request.query["filters"])["label"]
    }
    assert view.state == "succeeded", view.outcome
    assert detail is not None and detail.members_available and len(detail.configs.items) == 1
    assert filters == {f"{NAMESPACE_LABEL}={NAME}", f"{NAMESPACE_LABEL}={NAME.lower()}"}
    with pytest.raises(SwarmObjectListTooLarge):
        await swarm_services(rig).stacks.remove_confirmation(ADMIN, ENV_A, NAME)


async def test_configs_are_found_under_every_spelling_the_stack_uses_and_a_remove_finds_any(
    swarm_stack_rig: Rig, stack_daemon: StackDaemon
) -> None:
    stack = await seed_swarm_stack(swarm_stack_rig, shop_file(api=False))
    stack_daemon.add_service(namespaced_service("SHOP_old", "SHOP"))
    stack_daemon.add_config("one", labels={NAMESPACE_LABEL: "SHOP"})
    stack_daemon.add_config("two", labels={NAMESPACE_LABEL: NAME})
    stack_daemon.add_config("alone", labels={NAMESPACE_LABEL: "sHoP"})
    planner = swarm_stack_rig.fresh().swarm_planner

    plan = await plan_of(swarm_stack_rig, stack)
    removal = await planner.remove_plan(ADMIN, ENV_A, stack)
    review = await swarm_services(swarm_stack_rig).stacks.remove_confirmation(ADMIN, ENV_A, NAME)

    assert plan.members == 3
    assert {name for kind, name in plan.files if kind == "config"} == {"one", "two"}
    assert {line.name for line in removal.members} == {"SHOP_old", "one", "two", "alone"}
    assert review.expected_members == removal.digest


@pytest.mark.parametrize(
    ("spellings", "lists"),
    [(MAX_SPELLING_LISTS, MAX_SPELLING_LISTS), (MAX_SPELLING_LISTS + 1, 1)],
)
async def test_a_plan_reads_one_config_list_for_each_spelling_up_to_a_limit_and_then_one_in_all(
    swarm_stack_rig: Rig, stack_daemon: StackDaemon, spellings: int, lists: int
) -> None:
    stack = await seed_swarm_stack(swarm_stack_rig, shop_file(api=False))
    others = [spelling for spelling in SPELLINGS if spelling not in (NAME, NAME.lower())]
    planted = [NAME, *others[: spellings - 2]]
    for number, spelling in enumerate(planted):
        stack_daemon.add_secret(f"planted{number}", labels={NAMESPACE_LABEL: spelling})
        stack_daemon.add_config(f"cfg{number}", labels={NAMESPACE_LABEL: spelling})
    stack_daemon.add_config("foreign", labels={NAMESPACE_LABEL: "other"})
    stack_daemon.requests.clear()

    plan = await plan_of(swarm_stack_rig, stack)

    assert len(stack_daemon.calls("GET", "/configs")) == lists
    held = {name for kind, name in plan.files if kind == "config"}
    assert held == {f"cfg{number}" for number in range(len(planted))}
