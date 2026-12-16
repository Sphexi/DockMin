"""Matches a Swarm node to the environment that is registered for the same Engine."""

import asyncio
from dataclasses import dataclass
from typing import Protocol

from app.auth.errors import ProductError
from app.auth.principal import Principal
from app.db.repositories.environment import Environment
from app.docker_engine.errors import EngineError
from app.docker_engine.models import SwarmInfo, SwarmNode, SystemInfo
from app.logging import get_logger
from app.services.environment_pass import EnvironmentPass
from app.services.swarm_service_views import ServiceInvalid

logger = get_logger(__name__)

MAX_NODE_CANDIDATES = 16
NODE_PROBE_TIMEOUT_SECONDS = 4.0
_PAGE = 100
_ACTIVE = "active"
_NODE_FIELD = "node"
_UNREADABLE = (ProductError, EngineError, OSError, ValueError, TimeoutError)
AMBIGUOUS_REASON = "node_environment_ambiguous"
AMBIGUOUS_MESSAGE = "More than one environment is registered for this node."


class NodeEnvironmentAmbiguous(ServiceInvalid):
    """Two environments both verify as the node."""

    def __init__(self) -> None:
        super().__init__({_NODE_FIELD: AMBIGUOUS_MESSAGE}, reason=AMBIGUOUS_REASON)


@dataclass(frozen=True, slots=True)
class NodeEnvironmentChoice:
    node_id: str
    environment_id: EnvironmentPass
    environment_name: str


class _SystemReads(Protocol):
    async def info(self) -> SystemInfo: ...


class _NodeReads(Protocol):
    async def inspect(self, node_id: str) -> SwarmNode: ...


class _HostClient(Protocol):
    @property
    def system(self) -> _SystemReads: ...

    @property
    def swarm_nodes(self) -> _NodeReads: ...


class _Hosts(Protocol):
    async def environment(self, environment_id: int) -> Environment: ...

    async def client(self, environment_id: EnvironmentPass) -> _HostClient: ...


class _EnvironmentGate(Protocol):
    async def environment_pass(
        self, principal: Principal, environment_id: int
    ) -> EnvironmentPass | None: ...


class _EnvironmentIds(Protocol):
    async def list_ids_page(self, *, limit: int, after_id: int = 0) -> list[int]: ...


def verifies(info: SwarmInfo, node_id: str, manager_node_id: str) -> bool:
    """Report whether a host's Swarm block is the node `node_id`, joined under that manager."""
    return (
        bool(node_id)
        and bool(manager_node_id)
        and info.local_node_state == _ACTIVE
        and info.node_id == node_id
        and manager_node_id in info.remote_manager_ids
    )


async def resolve_node_environment(
    actor: Principal,
    authoriser: _EnvironmentGate,
    hosts: _Hosts,
    environments: _EnvironmentIds,
    manager_environment_id: EnvironmentPass,
    node_id: str,
) -> EnvironmentPass | None:
    """Return the one environment verified as the node, or None when none is.

    Raises NodeEnvironmentAmbiguous when two environments verify.
    """
    found = await _verified(
        actor, authoriser, hosts, environments, manager_environment_id, node_id=node_id
    )
    if len(found) > 1:
        raise NodeEnvironmentAmbiguous()
    return found[0].environment_id if found else None


async def node_environment_choices(
    actor: Principal,
    authoriser: _EnvironmentGate,
    hosts: _Hosts,
    environments: _EnvironmentIds,
    manager_environment_id: EnvironmentPass,
) -> tuple[NodeEnvironmentChoice, ...]:
    """Return every reachable environment verified as a node of the manager's cluster."""
    return tuple(
        await _verified(
            actor, authoriser, hosts, environments, manager_environment_id, node_id=None
        )
    )


async def _verified(
    actor: Principal,
    authoriser: _EnvironmentGate,
    hosts: _Hosts,
    environments: _EnvironmentIds,
    manager_environment_id: EnvironmentPass,
    *,
    node_id: str | None,
) -> list[NodeEnvironmentChoice]:
    manager_node_id = await _manager_node_id(hosts, manager_environment_id)
    if manager_node_id is None or node_id == manager_node_id:
        return []
    candidates = await _candidates(actor, authoriser, hosts, environments, manager_environment_id)
    if candidates is None:
        return []
    results = await asyncio.gather(
        *(
            _probe(hosts, manager_environment_id, manager_node_id, checked, row, node_id)
            for checked, row in candidates
        )
    )
    return [choice for choice in results if choice is not None]


async def _manager_node_id(hosts: _Hosts, manager_environment_id: EnvironmentPass) -> str | None:
    try:
        async with asyncio.timeout(NODE_PROBE_TIMEOUT_SECONDS):
            info = (await (await hosts.client(manager_environment_id)).system.info()).swarm
    except _UNREADABLE as error:
        logger.debug(
            "node_environment_manager_unread",
            extra={"environment_id": manager_environment_id, "error": type(error).__name__},
        )
        return None
    return info.node_id if info.local_node_state == _ACTIVE and info.node_id else None


async def _candidates(
    actor: Principal,
    authoriser: _EnvironmentGate,
    hosts: _Hosts,
    environments: _EnvironmentIds,
    manager_environment_id: EnvironmentPass,
) -> list[tuple[EnvironmentPass, Environment]] | None:
    """Return the active-Swarm environments the caller may see, or None past the bound."""
    rows: list[tuple[EnvironmentPass, Environment]] = []
    after = 0
    while ids := await environments.list_ids_page(limit=_PAGE, after_id=after):
        after = ids[-1]
        for environment_id in ids:
            if environment_id == manager_environment_id:
                continue
            row = await _stored(hosts, environment_id)
            if row is None or row.swarm_state != _ACTIVE:
                continue
            checked = await authoriser.environment_pass(actor, environment_id)
            if checked is None:
                continue
            if len(rows) == MAX_NODE_CANDIDATES:
                logger.info(
                    "node_environment_candidates_exceeded",
                    extra={"environment_id": manager_environment_id},
                )
                return None
            rows.append((checked, row))
    return rows


async def _stored(hosts: _Hosts, environment_id: int) -> Environment | None:
    try:
        return await hosts.environment(environment_id)
    except ProductError:
        return None


async def _probe(
    hosts: _Hosts,
    manager_environment_id: EnvironmentPass,
    manager_node_id: str,
    environment_id: EnvironmentPass,
    row: Environment,
    wanted: str | None,
) -> NodeEnvironmentChoice | None:
    try:
        async with asyncio.timeout(NODE_PROBE_TIMEOUT_SECONDS):
            info = (await (await hosts.client(environment_id)).system.info()).swarm
            if wanted is not None and info.node_id != wanted:
                return None
            if not verifies(info, info.node_id, manager_node_id):
                return None
            manager = await hosts.client(manager_environment_id)
            node = await manager.swarm_nodes.inspect(info.node_id)
    except _UNREADABLE as error:
        logger.debug(
            "node_environment_unverified",
            extra={"environment_id": row.id, "error": type(error).__name__},
        )
        return None
    if node.id != info.node_id:
        return None
    return NodeEnvironmentChoice(
        node_id=info.node_id, environment_id=environment_id, environment_name=row.name
    )
