"""Lists the objects a rule's target matches that one viewer may read, for the rule previews."""

from collections.abc import Collection
from typing import Literal

from app.auth.errors import PermissionDenied, ResourceNotFound
from app.auth.principal import Principal
from app.db.engine import Session
from app.db.repositories.stack import StackKind, StackRepository
from app.docker_engine.client import EngineClient
from app.docker_engine.errors import EngineError
from app.docker_engine.models import ContainerSummary
from app.services.access import ResourceKey
from app.services.authorisation import Authoriser
from app.services.containers import display_name
from app.services.host_objects import read_services
from app.services.object_inspector import unavailable_from
from app.subsystems.base import SubsystemDeps, TargetPreview
from app.subsystems.pattern_targets import match_containers, match_services, match_stacks
from app.subsystems.selectors import (
    ContainerPatternTarget,
    ContainerTarget,
    EnvironmentTarget,
    LabelsTarget,
    Selector,
    ServiceLabelsTarget,
    ServicePatternTarget,
    ServiceTarget,
    StackPatternTarget,
    StackTarget,
    carries,
    find_containers,
    find_service,
    matches,
    term_text,
)
from app.subsystems.updater_targets import may_read, readable_ids
from app.wiring.access import build_host_clients

MAX_PREVIEW_NAMES = 20


async def preview_matches(
    db: Session,
    deps: SubsystemDeps,
    authoriser: Authoriser,
    principal: Principal,
    environment_id: int,
    selector: Selector,
    *,
    stack_kinds: Collection[StackKind],
    running_only: bool = False,
) -> TargetPreview:
    """Name what the selector matches now that the viewer can read; an unreachable host raises.

    Containers are named for the container kinds, stacks and services for theirs. With
    `running_only`, only running containers are listed.
    """
    try:
        environment_id = await authoriser.require_environment(principal, environment_id)
    except (PermissionDenied, ResourceNotFound):
        return TargetPreview((), 0)
    hosts = build_host_clients(db, deps.auth, deps.engine)
    stacks = StackRepository(db, deps.engine.vault, deps.auth.clock)
    client = await hosts.client(environment_id)
    names: list[str] = []
    try:
        match selector:
            case StackTarget(names=wanted):
                for name in wanted:
                    row = await stacks.get_folded(environment_id, name)
                    if row is not None and row.kind in stack_kinds:
                        names.append(row.name)
                names = await _readable(authoriser, principal, environment_id, "stack", names)
            case StackPatternTarget():
                found = await match_stacks(stacks, environment_id, selector, stack_kinds)
                names = await _readable(authoriser, principal, environment_id, "stack", found)
            case ServiceTarget(names=wanted):
                if (await hosts.environment(environment_id)).type == "swarm":
                    for name in wanted:
                        service = await find_service(
                            client, name, environment_id, deps.engine.refresher.poke
                        )
                        if service is not None and await may_read(
                            authoriser,
                            principal,
                            ResourceKey(environment_id, "service", service.id),
                        ):
                            names.append(service.spec.name)
            case ServicePatternTarget() | ServiceLabelsTarget():
                if (await hosts.environment(environment_id)).type == "swarm":
                    if isinstance(selector, ServicePatternTarget):
                        services = await match_services(
                            client, selector, environment_id, deps.engine.refresher.poke
                        )
                    else:
                        services = [
                            service
                            for service in await read_services(
                                client, environment_id, deps.engine.refresher.poke
                            )
                            if not service.spec.labels_truncated
                            and carries(selector.labels, service.spec.labels)
                        ]
                    for service in services:
                        if await may_read(
                            authoriser,
                            principal,
                            ResourceKey(environment_id, "service", service.id),
                        ):
                            names.append(service.spec.name)
            case _:
                rows = await _containers(client, selector)
                if running_only:
                    rows = [row for row in rows if row.state == "running"]
                readable = await readable_ids(principal, environment_id, rows, authoriser)
                names = [display_name(row.names, row.id) for row in rows if row.id in readable]
    except EngineError as error:
        raise unavailable_from(error) from None
    return TargetPreview(tuple(names[:MAX_PREVIEW_NAMES]), max(0, len(names) - MAX_PREVIEW_NAMES))


async def _containers(
    client: EngineClient,
    selector: ContainerTarget | ContainerPatternTarget | LabelsTarget | EnvironmentTarget,
) -> list[ContainerSummary]:
    match selector:
        case ContainerTarget(names=wanted):
            rows = [row for _, row in await find_containers(client, wanted) if row is not None]
        case ContainerPatternTarget():
            rows = await match_containers(client, selector)
        case LabelsTarget(labels=terms):
            listed = await client.containers.list(
                all=True, filters={"label": [term_text(term) for term in terms]}
            )
            rows = [
                row
                for row in listed
                if row.labels_truncated
                or matches(selector, name=display_name(row.names, row.id), labels=row.labels)
            ]
        case EnvironmentTarget():
            rows = await client.containers.list(all=True)
    return sorted(rows, key=lambda row: display_name(row.names, row.id))


async def _readable(
    authoriser: Authoriser,
    principal: Principal,
    environment_id: int,
    object_type: Literal["stack"],
    names: list[str],
) -> list[str]:
    return [
        name
        for name in names
        if await may_read(authoriser, principal, ResourceKey(environment_id, object_type, name))
    ]
