"""What a host holds for Compose projects, and the rows a stack and its containers show as."""

from collections.abc import Mapping, Sequence
from typing import Final

from app.db.repositories.stack import StackStatus, StackSummary, StoredStack
from app.docker_engine.client import EngineClient
from app.docker_engine.models import ContainerSummary, Network, Volume
from app.services.access import COMPOSE_PROJECT_LABEL, SWARM_NAMESPACE_LABEL, canonical_stack_key
from app.services.containers import display_name, short_id
from app.services.network_joiners import StaleNetwork
from app.services.object_locks import ObjectKey
from app.services.stack_common import (
    changed_since_deploy,
    declared_service_images,
    read_labelled_containers,
    read_labelled_names,
    read_labelled_networks,
    read_labelled_volumes,
)
from app.services.stack_views import ContainerEntry, StackRow

SERVICE_LABEL: Final = "com.docker.compose.service"
MAX_SHOWN_CONTAINERS: Final = 200
MAX_NAME_CHARS: Final = 128


async def read_project_containers(client: EngineClient) -> list[ContainerSummary]:
    """Read every container that carries a Compose project label, in any state."""
    return await read_labelled_containers(client, COMPOSE_PROJECT_LABEL)


async def labelled_networks(client: EngineClient) -> list[Network]:
    """Read every network that carries a Compose project label."""
    return await read_labelled_networks(client, COMPOSE_PROJECT_LABEL)


async def labelled_volumes(client: EngineClient) -> list[Volume]:
    """Read every volume that carries a Compose project label."""
    return await read_labelled_volumes(client, COMPOSE_PROJECT_LABEL)


async def host_projects(client: EngineClient, *, namespaces: bool = True) -> frozenset[str]:
    """Return the case-folded stack names any container, network or volume carries.

    Compose project labels count on all three. With `namespaces`, the Swarm namespace label
    counts on containers and volumes too, because either label names a stack that owns the object.
    """
    return await read_labelled_names(
        client,
        [COMPOSE_PROJECT_LABEL, SWARM_NAMESPACE_LABEL] if namespaces else [COMPOSE_PROJECT_LABEL],
        network_labels=[COMPOSE_PROJECT_LABEL],
    )


def _live_status(
    recorded: StackStatus, members: Sequence[ContainerSummary] | None
) -> StackStatus | None:
    if members is None:
        return None
    if not members:
        return "inactive" if recorded in ("active", "partial") else None
    running = sum(1 for container in members if container.state == "running")
    if running == len(members):
        return "active"
    return "partial" if running else "inactive"


def row_of(
    item: StackSummary | StoredStack, members: Sequence[ContainerSummary] | None = None
) -> StackRow:
    """Describe a stack; `members` are its containers on the host, when they were read."""
    return StackRow(
        environment_id=item.environment_id,
        name=item.name,
        origin=item.origin,
        status=item.status,
        last_operation=item.last_operation,
        last_outcome=item.last_outcome,
        last_operation_at=item.last_operation_at,
        last_deployed_at=item.last_deployed_at,
        changed_since_deploy=changed_since_deploy(
            item.compose_file_digest,
            item.deployed_file_digest,
            item.inputs_digest,
            item.deployed_inputs_digest,
        ),
        live_status=_live_status(item.status, members),
    )


def entry_of(
    container: ContainerSummary,
    stale: Mapping[str, StaleNetwork] | None = None,
    health: Mapping[str, str] | None = None,
) -> ContainerEntry:
    """Describe a container, with its network and health findings when they were read."""
    found = None if stale is None else stale.get(container.id)
    return ContainerEntry(
        id=container.id,
        short_id=short_id(container.id),
        name=display_name(container.names, container.id)[:MAX_NAME_CHARS],
        state=container.state,
        status=container.status[:MAX_NAME_CHARS],
        image=container.image[:MAX_NAME_CHARS],
        service=(container.labels.get(SERVICE_LABEL) or None),
        stale_network=None if found is None else found.reason,
        health=None if health is None else health.get(container.id),
    )


def declared_services(text: str) -> dict[str, str | None]:
    """Return each service the file declares with its image, cut for display."""
    return {
        key[:MAX_NAME_CHARS]: image[:MAX_NAME_CHARS] if image is not None else None
        for key, image in declared_service_images(text).items()
    }


def stack_key(environment_id: int, name: str) -> ObjectKey:
    """Return the key a stack is locked by."""
    return ObjectKey(environment_id, "stack", canonical_stack_key(name))
