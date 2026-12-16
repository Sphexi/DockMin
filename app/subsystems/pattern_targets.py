"""Resolves name-pattern targets against what an environment holds, and settles an empty match."""

from collections.abc import Callable, Collection, Sequence
from typing import Final, Protocol

from app.auth.errors import ResourceNotFound
from app.db.repositories.stack import StackKind
from app.docker_engine.client import EngineClient
from app.docker_engine.errors import EngineError
from app.docker_engine.models import ContainerSummary, SwarmService
from app.scheduler.model import RunSkipped
from app.services.access import canonical_stack_key, is_canonical_id
from app.services.containers import display_name
from app.services.environment_pass import EnvironmentPass
from app.services.object_inspector import HostClients, swarm_unavailable_from, unavailable_from
from app.services.object_locks import ObjectKey
from app.subsystems.base import RunContext, Standing
from app.subsystems.selectors import (
    ContainerPatternTarget,
    ServicePatternTarget,
    StackPatternTarget,
    pattern_matches,
)

NO_MATCH: Final = "no_match"
NO_MATCH_MESSAGE: Final = "The target matches nothing the automation can see."


class StackNames(Protocol):
    """Lists the names of an environment's managed stacks; the stack repository satisfies it."""

    async def names(self, environment_id: int, *, kind: StackKind | None = None) -> list[str]:
        """Return the names of the environment's stacks, of one kind if given."""
        ...


def no_match() -> RunSkipped:
    """Return the skip that ends a run whose patterns matched nothing the owner can see."""
    return RunSkipped(NO_MATCH, NO_MATCH_MESSAGE, {"matched": 0})


async def match_containers(
    client: EngineClient, selector: ContainerPatternTarget
) -> list[ContainerSummary]:
    """Return the containers, in any state, whose names match, sorted by name.

    The listing is whole: no pattern is sent to the Engine, and each decoded name is matched here.
    """
    try:
        listed = await client.containers.list(all=True)
    except EngineError as error:
        raise unavailable_from(error) from None
    rows = [
        row
        for row in listed
        if any(pattern_matches(selector, name.removeprefix("/")) for name in row.names)
    ]
    return sorted(rows, key=lambda row: display_name(row.names, row.id))


async def match_services(
    client: EngineClient,
    selector: ServicePatternTarget,
    environment_id: int,
    poke: Callable[[int], None] | None = None,
) -> list[SwarmService]:
    """Return the Swarm services whose names match, sorted by name.

    A row without a canonical id is never returned. A node that is not a usable manager raises
    SwarmUnavailable.
    """
    try:
        listed = await client.swarm_services.list()
    except EngineError as error:
        raise swarm_unavailable_from(error, environment_id, poke) from None
    rows = [
        row
        for row in listed
        if is_canonical_id("service", row.id) and pattern_matches(selector, row.spec.name)
    ]
    return sorted(rows, key=lambda row: row.spec.name)


async def match_stacks(
    stacks: StackNames,
    environment_id: int,
    selector: StackPatternTarget,
    kinds: Collection[StackKind],
) -> list[str]:
    """Return the names of the managed stacks of these kinds that match, sorted ignoring case.

    Only the environment's stack rows are read; projects and namespaces on the host that no row
    manages are never matched.
    """
    found: list[str] = []
    for kind in sorted(kinds):
        found.extend(name for name in await stacks.names(environment_id, kind=kind))
    return sorted(
        (name for name in found if pattern_matches(selector, name)),
        key=lambda name: (canonical_stack_key(name), name),
    )


async def visible_stack_names(
    context: RunContext,
    stacks: StackNames,
    environment_id: int,
    selector: StackPatternTarget,
    kinds: Collection[StackKind],
) -> list[str]:
    """Return the matching managed stacks, by name, that the rule's owner can see."""
    names = await match_stacks(stacks, environment_id, selector, kinds)
    keyed = [
        (name, ObjectKey(environment_id, "stack", canonical_stack_key(name))) for name in names
    ]
    return [name for name, _ in await readable_standings(context, keyed)]


async def visible_service_names(
    context: RunContext,
    hosts: HostClients,
    environment_id: EnvironmentPass,
    selector: ServicePatternTarget,
    poke: Callable[[int], None] | None = None,
) -> list[str]:
    """Return the matching Swarm services, by name, that the rule's owner can see.

    An environment that is not a Swarm manager matches nothing.
    """
    try:
        if (await hosts.environment(environment_id)).type != "swarm":
            return []
    except ResourceNotFound:
        return []
    services = await match_services(
        await hosts.client(environment_id), selector, environment_id, poke
    )
    keyed = [(row.spec.name, ObjectKey(environment_id, "service", row.id)) for row in services]
    return [name for name, _ in await readable_standings(context, keyed)]


async def readable_standings[T](
    context: RunContext, keyed: Sequence[tuple[T, ObjectKey]]
) -> list[tuple[T, Standing]]:
    """Return each object the rule's owner can see with the owner's standing over it.

    An object the owner cannot see is left out, so it is not counted anywhere.
    """
    seen: list[tuple[T, Standing]] = []
    for item, key in keyed:
        standing = await context.standing(key)
        if standing != "hidden":
            seen.append((item, standing))
    return seen


def rotated[T](items: Sequence[T], offset: int) -> list[T]:
    """Return the items starting at `offset` modulo their count, wrapping round."""
    if not items:
        return []
    start = offset % len(items)
    return [*items[start:], *items[:start]]
