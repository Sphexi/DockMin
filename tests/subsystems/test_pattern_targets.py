"""Name-pattern targets: the shared resolver and the updater run over each pattern kind."""

import inspect
import json
from typing import Any

import pytest

from app.db.repositories.stack import StackKind, StackRepository
from app.scheduler.model import RunSkipped
from app.services.access import ResourceKey
from app.services.resource_controls import ControlSpec
from app.subsystems.container_updater import ContainerUpdater
from app.subsystems.pattern_targets import (
    NO_MATCH,
    StackNames,
    match_stacks,
    no_match,
    rotated,
)
from app.subsystems.selectors import StackPatternTarget
from app.subsystems.webhook_receiver import WebhookReceiver
from tests.access_support import ADMIN, ENV_A, PEER_ID, STANDARD, digest_of
from tests.automation_support import counts
from tests.docker_engine.container_engine import created_id
from tests.image_support import REFERENCE
from tests.provisioning_support import OLD, old_body
from tests.registry_support import grant_user
from tests.services.conftest import ImageRig
from tests.stack_support import seed_stack_row
from tests.support import present
from tests.swarm_stack_support import NAME as SWARM_STACK
from tests.swarm_updater_support import UPDATE as SWARM_UPDATE
from tests.swarm_updater_support import Built, Shop
from tests.updater_support import SHOP, SHOP_FILE, World, member

STANDARD_ID = STANDARD.user_id
OTHER = f"{0xB2:064x}"
THIRD = f"{0xB3:064x}"
NEW = created_id(1)
UNMATCHED = "zzz*"
REPORT = {"action": "report"}


def pattern(kind: str, *patterns: str) -> dict[str, Any]:
    return {"kind": kind, "patterns": list(patterns)}


class StackRows:
    """Lists stack names by kind, as the stack repository does."""

    def __init__(self, rows: dict[StackKind, list[str]]) -> None:
        self.rows = rows

    async def names(self, environment_id: int, *, kind: StackKind | None = None) -> list[str]:
        if kind is None:
            return [name for names in self.rows.values() for name in names]
        return list(self.rows.get(kind, []))


def list_filters(world: Any, path_suffix: str) -> list[dict[str, Any]]:
    """Return the decoded `filters` of every listing request on the path."""
    return [
        json.loads(request.query.get("filters", "{}"))
        for request in world.host.requests
        if request.method == "GET" and request.path.endswith(path_suffix)
    ]


def public_parameters(function: Any) -> list[tuple[str, Any]]:
    return [
        (name, parameter.kind)
        for name, parameter in inspect.signature(function).parameters.items()
        if name != "self"
    ]


def test_the_fake_stack_names_source_has_the_parameters_of_the_repository() -> None:
    async def unlike(environment_id: int) -> list[str]:
        return []

    assert public_parameters(StackRows.names) == public_parameters(StackRepository.names)
    assert public_parameters(StackRows.names) == public_parameters(StackNames.names)
    assert public_parameters(unlike) != public_parameters(StackRepository.names)


async def test_stack_patterns_match_the_managed_rows_of_the_kinds_asked_for_ignoring_case() -> None:
    rows = StackRows({"compose": ["Shop-web", "blog"], "swarm": ["shop-db", "other"]})
    selector = StackPatternTarget(patterns=("SHOP-*",))

    both = await match_stacks(rows, ENV_A, selector, {"compose", "swarm"})
    compose_only = await match_stacks(rows, ENV_A, selector, {"compose"})
    nothing = await match_stacks(rows, ENV_A, StackPatternTarget(patterns=(UNMATCHED,)), {"swarm"})

    assert both == ["shop-db", "Shop-web"]
    assert compose_only == ["Shop-web"]
    assert nothing == []


def test_rotation_starts_at_the_offset_modulo_the_count_and_wraps() -> None:
    assert rotated(["a", "b", "c"], 4) == ["b", "c", "a"]
    assert rotated([], 3) == []


def test_an_empty_match_is_a_skip_with_the_no_match_reason_and_a_matched_count_of_zero() -> None:
    skip = no_match()

    assert isinstance(skip, RunSkipped)
    assert (skip.reason, dict(skip.detail)) == (NO_MATCH, {"matched": 0})


def test_the_updater_offers_every_pattern_kind_and_the_webhook_receiver_none() -> None:
    kinds = ("container_pattern", "stack_pattern", "service_pattern")

    assert all(kind in ContainerUpdater.target_kinds for kind in kinds)
    assert not any(kind in WebhookReceiver.target_kinds for kind in kinds)


async def test_a_container_pattern_matches_decoded_names_and_sends_no_name_filter(
    world: World,
) -> None:
    world.container_like_web("web2", 0xB2)
    world.container_like_web("db1", 0xB3)
    _, job = await world.rule(pattern("container_pattern", "web*"), {"action": "report"})

    result = await world.run(job)

    detail = counts(result)
    assert (result.outcome, detail["matched"], detail["update_available"]) == ("success", 2, 2)
    assert all("name" not in filters for filters in list_filters(world, "/containers/json"))


async def test_a_container_pattern_that_matches_nothing_skips_the_run_with_no_match(
    world: World,
) -> None:
    _, job = await world.rule(pattern("container_pattern", UNMATCHED), {"action": "report"})

    result = await world.run(job)

    assert (result.outcome, result.reason) == ("skipped", NO_MATCH)
    assert counts(result) == {"matched": 0}
    assert world.rows() == [] and world.verbs() == []


async def test_a_standard_owner_counts_unwritable_matches_and_never_sees_the_unreadable(
    world: World, image_rig: ImageRig
) -> None:
    set_id = present(await image_rig.db.fetch_one("SELECT id FROM registry_credential"))["id"]
    await grant_user(image_rig.db, set_id, STANDARD_ID)
    world.container_like_web("mine", 0xB2)
    world.container_like_web("hidden", 0xB3)
    await world.subject.grant(OTHER, STANDARD_ID)
    await world.subject.grant(OLD, PEER_ID, is_public=True, access_level="read")
    await world.subject.grant(THIRD, PEER_ID)
    _, mixed = await world.rule(
        pattern("container_pattern", "web*", "mine*", "hidden*"),
        {"action": "report"},
        owner=STANDARD_ID,
        name="mixed",
    )
    _, only_hidden = await world.rule(
        pattern("container_pattern", "hidden*"),
        {"action": "report"},
        owner=STANDARD_ID,
        name="only-hidden",
    )

    visible = await world.run(mixed)
    nothing = await world.run(only_hidden)

    detail = counts(visible)
    assert visible.outcome == "success"
    assert (detail["matched"], detail["not_permitted"], detail["update_available"]) == (2, 1, 1)
    assert (nothing.outcome, nothing.reason) == ("skipped", NO_MATCH)
    assert counts(nothing) == {"matched": 0}


async def test_a_container_pattern_run_over_the_examined_cap_defers_the_overflow(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.subsystems.container_updater as updater

    world.container_like_web("web2", 0xB2)
    world.container_like_web("web3", 0xB3)
    monkeypatch.setattr(updater, "MAX_EXAMINED", 2)
    _, job = await world.rule(pattern("container_pattern", "web*"), {"action": "report"})

    result = await world.run(job)

    detail = counts(result)
    assert (detail["matched"], detail["deferred"], detail["update_available"]) == (3, 1, 2)


async def test_a_container_pattern_update_recreates_each_match_under_the_rule(
    world: World,
) -> None:
    rule_id, job = await world.rule(pattern("container_pattern", "web"))

    result = await world.run(job)

    assert (result.outcome, counts(result)["updated"]) == ("success", 1)
    [recreated] = world.rows("container_recreated")
    assert (recreated["actor_subsystem"], recreated["rule_id"]) == ("container-updater", rule_id)


async def test_a_stack_pattern_matches_managed_rows_only_and_ignores_case(shop: World) -> None:
    network_id = next(iter(shop.host.networks))
    shop.host.add_configured(
        THIRD,
        "foreign-web",
        old_body(
            network_id,
            config={"Image": REFERENCE, "Labels": {"com.docker.compose.project": "shelf"}},
        ),
        "running",
    )
    _, matching = await shop.rule(pattern("stack_pattern", "SH*"), REPORT, name="matching")
    _, foreign = await shop.rule(pattern("stack_pattern", "she*"), REPORT, name="foreign")

    result = await shop.run(matching)
    unmanaged = await shop.run(foreign)

    detail = counts(result)
    assert (result.outcome, detail["matched"], detail["targets"]) == ("success", 1, SHOP)
    assert (unmanaged.outcome, unmanaged.reason) == ("skipped", NO_MATCH)
    assert counts(unmanaged) == {"matched": 0}


async def own_the_stack_as_other(world: World) -> None:
    """Make the stack readable to all and owned by another user, so a standard user cannot write."""
    stack = ResourceKey(ENV_A, "stack", SHOP)
    await world.rig.access.controls.create(
        ADMIN,
        stack,
        ControlSpec(access_level="read", is_public=True, owner_user_id=PEER_ID),
        expected_digest=await digest_of(world.rig.access, stack),
    )
    for number in (1, 2):
        await world.subject.grant(member(world, number), PEER_ID)


async def test_a_stack_pattern_redeploys_each_match_under_the_rule(shop: World) -> None:
    rule_id, job = await shop.rule(pattern("stack_pattern", "shop"))

    result = await shop.run(job)

    assert (result.outcome, counts(result)["updated"]) == ("success", 1)
    [redeployed] = shop.rows("stack_redeployed")
    assert (redeployed["actor_subsystem"], redeployed["rule_id"]) == ("container-updater", rule_id)
    assert shop.verbs().count("pull") == 1


async def test_a_stack_pattern_counts_a_stack_the_owner_may_read_but_not_write(
    shop: World,
) -> None:
    await own_the_stack_as_other(shop)
    _, job = await shop.rule(pattern("stack_pattern", "shop"), REPORT, owner=STANDARD_ID)

    result = await shop.run(job)

    detail = counts(result)
    assert (result.outcome, detail["matched"], detail["not_permitted"]) == ("success", 1, 1)
    assert shop.subject.subsystem_events() == [] and shop.verbs() == []


async def test_a_stack_pattern_the_owner_cannot_see_matches_nothing(shop: World) -> None:
    _, job = await shop.rule(pattern("stack_pattern", "shop"), REPORT, owner=STANDARD_ID)

    result = await shop.run(job)

    assert (result.outcome, result.reason) == ("skipped", NO_MATCH)
    assert counts(result) == {"matched": 0}


async def test_a_stack_pattern_run_over_the_cap_defers_the_overflow_and_rotates_between_runs(
    shop: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.subsystems.container_updater as updater

    await seed_stack_row(shop.rig, ENV_A, "shop2", SHOP_FILE)
    monkeypatch.setattr(updater, "MAX_EXAMINED", 1)
    _, job = await shop.rule(pattern("stack_pattern", "shop*"), REPORT)

    first = await shop.run(job)
    second = await shop.run(job)

    assert counts(first)["deferred"] == counts(second)["deferred"] == 1
    assert {counts(first)["targets"], counts(second)["targets"]} == {"shop", "shop2"}


async def test_a_service_pattern_matches_service_names_and_sends_no_name_filter(
    swarm_web: Built,
) -> None:
    _, job = await swarm_web.subject.rule(
        pattern("service_pattern", "we*"), {"action": "report", "suppression_seconds": 0}
    )

    result = await swarm_web.subject.run(job)

    detail = counts(result)
    assert (result.outcome, detail["matched"], detail["update_available"]) == ("success", 1, 1)
    filters = list_filters(swarm_web, "/services")
    assert {} in filters
    assert not any("*" in term for each in filters for term in each.get("name", []))


async def test_a_service_pattern_updates_each_match_and_skips_when_none_match(
    swarm_web: Built,
) -> None:
    _, updating = await swarm_web.subject.rule(
        pattern("service_pattern", "web*"), SWARM_UPDATE, name="updating"
    )
    _, nothing = await swarm_web.subject.rule(
        pattern("service_pattern", UNMATCHED), SWARM_UPDATE, name="nothing"
    )

    updated = await swarm_web.subject.run(updating)
    skipped = await swarm_web.subject.run(nothing)

    assert (updated.outcome, counts(updated)["updated"]) == ("success", 1)
    assert [r["action"] for r in swarm_web.subject.subsystem_events()] == ["service_updated"]
    assert (skipped.outcome, skipped.reason) == ("skipped", NO_MATCH)
    assert counts(skipped) == {"matched": 0}


async def test_a_service_pattern_in_an_environment_that_is_not_swarm_matches_nothing(
    world: World,
) -> None:
    _, job = await world.rule(pattern("service_pattern", "web*"), {"action": "report"})

    result = await world.run(job)

    assert (result.outcome, result.reason) == ("skipped", NO_MATCH)


async def test_a_stack_pattern_reaches_a_swarm_stack_by_its_row(swarm_shop: Shop) -> None:
    _, job = await swarm_shop.subject.rule(
        pattern("stack_pattern", SWARM_STACK.lower() + "*"), {"action": "report"}
    )

    result = await swarm_shop.subject.run(job)

    detail = counts(result)
    assert (result.outcome, detail["matched"], detail["targets"]) == ("success", 1, SWARM_STACK)


class TestPreview:
    async def test_a_container_pattern_previews_the_running_matches_the_viewer_can_read(
        self, world: World
    ) -> None:
        world.container_like_web("web2", 0xB2)
        text = json.dumps(pattern("container_pattern", "web*"))

        listed = await world.subject.subsystem.preview_targets(ADMIN, ENV_A, text)
        hidden = await world.subject.subsystem.preview_targets(STANDARD, ENV_A, text)

        assert listed is not None and (listed.names, listed.others) == (("web", "web2"), 0)
        assert hidden is not None and hidden.names == ()

    async def test_a_stack_pattern_previews_managed_stacks_by_name(self, shop: World) -> None:
        text = json.dumps(pattern("stack_pattern", "SH*"))

        listed = await shop.subject.subsystem.preview_targets(ADMIN, ENV_A, text)
        hidden = await shop.subject.subsystem.preview_targets(STANDARD, ENV_A, text)

        assert listed is not None and listed.names == (SHOP,)
        assert hidden is not None and hidden.names == ()

    async def test_a_service_pattern_previews_the_services_the_viewer_can_read(
        self, swarm_web: Built
    ) -> None:
        text = json.dumps(pattern("service_pattern", "we*"))

        listed = await swarm_web.subject.subsystem.preview_targets(ADMIN, ENV_A, text)
        hidden = await swarm_web.subject.subsystem.preview_targets(STANDARD, ENV_A, text)

        assert listed is not None and listed.names == ("web",)
        assert hidden is not None and hidden.names == ()

    async def test_a_swarm_stack_pattern_previews_the_stack(self, swarm_shop: Shop) -> None:
        text = json.dumps(pattern("stack_pattern", SWARM_STACK.lower() + "*"))

        listed = await swarm_shop.subject.subsystem.preview_targets(ADMIN, ENV_A, text)

        assert listed is not None and listed.names == (SWARM_STACK,)

    async def test_a_service_pattern_previews_nothing_off_swarm(self, world: World) -> None:
        text = json.dumps(pattern("service_pattern", "web*"))

        listed = await world.subject.subsystem.preview_targets(ADMIN, ENV_A, text)

        assert listed is not None and listed.names == ()
