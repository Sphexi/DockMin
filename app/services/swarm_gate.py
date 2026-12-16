"""The Swarm gate: a visible environment that is a manager."""

from app.auth.errors import ResourceNotFound
from app.auth.principal import Principal
from app.services.authorisation import Authoriser
from app.services.environment_pass import EnvironmentPass
from app.services.object_inspector import (
    SWARM_UNAVAILABLE_STATUS,
    HostClients,
    SwarmUnavailable,
    swarm_unavailable_from,
)

__all__ = [
    "SWARM_UNAVAILABLE_STATUS",
    "SwarmUnavailable",
    "require_swarm",
    "require_swarm_type",
    "swarm_unavailable_from",
]


async def require_swarm(
    authoriser: Authoriser, hosts: HostClients, actor: Principal, environment_id: int
) -> EnvironmentPass:
    """Return a pass when the caller may see the environment and it is a Swarm manager.

    ResourceNotFound for a missing, hidden, standalone, worker or never-contacted environment,
    before any Engine call and for every role.
    """
    checked = await authoriser.require_environment(actor, environment_id)
    await require_swarm_type(hosts, environment_id)
    return checked


async def require_swarm_type(hosts: HostClients, environment_id: int) -> None:
    """Raise ResourceNotFound unless the environment is a Swarm manager.

    It asks nothing about the caller: an automation run's owner is checked on the object by
    `authorise`.
    """
    if (await hosts.environment(environment_id)).type != "swarm":
        raise ResourceNotFound("not found")
