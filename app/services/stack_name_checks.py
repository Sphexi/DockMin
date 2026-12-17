"""Whether a stack name is free on a host, or names a Compose project to adopt."""

from collections.abc import Callable, Collection

from app.auth.errors import ProductError
from app.db.repositories.stack import StackRepository
from app.docker_engine.client import EngineClient
from app.services.access import canonical_stack_key
from app.services.object_inspector import EngineObjectInspector
from app.services.stack_common import swarm_namespaces_apply
from app.services.stack_deploy import StackNameInUse, StackRejected
from app.services.stack_projects import host_projects
from app.services.swarm_stacks import namespace_keys


class StackNameChecks:
    """Compares a name with the stacks, host objects and Swarm namespaces of an environment.

    A caller checks access to the environment first.
    """

    def __init__(
        self,
        *,
        inspector: EngineObjectInspector,
        stacks: StackRepository,
        poke: Callable[[int], None] | None = None,
    ) -> None:
        self._hosts = inspector.hosts
        self._stacks = stacks
        self._poke = poke

    async def require_free(self, environment_id: int, name: str, client: EngineClient) -> None:
        """Raise StackNameInUse when any stack, host object or Swarm namespace has the name.

        Names compare case-folded. Containers and volumes under either the Compose project label
        or the Swarm namespace label count, so a name that only a surviving volume carries is not
        free. EnvironmentUnavailable when the host cannot be read in full, since the name is then
        not known to be free.
        """
        key = canonical_stack_key(name)
        if await self._stacks.get_folded(environment_id, name) is not None:
            raise StackNameInUse
        if key in await host_projects(client):
            raise StackNameInUse
        if await self._namespace_taken(environment_id, key, client):
            raise StackNameInUse

    async def namespace_taken(self, environment_id: int, name: str, client: EngineClient) -> bool:
        """Report whether a Swarm namespace may carry the name; True when the host cannot say.

        False without reading the host unless the daemon reports Swarm.
        """
        try:
            return await self._namespace_taken(
                environment_id, canonical_stack_key(name), client, compose_projects=False
            )
        except ProductError:
            return True

    async def _namespace_taken(
        self, environment_id: int, key: str, client: EngineClient, *, compose_projects: bool = True
    ) -> bool:
        environment = await self._hosts.environment(environment_id)
        if not swarm_namespaces_apply(environment):
            return False
        return key in await namespace_keys(
            client, environment_id, self._poke, compose_projects=compose_projects
        )

    async def require_adoptable(
        self,
        environment_id: int,
        name: str,
        client: EngineClient,
        *,
        projects: Collection[str] | None = None,
        namespaces: Collection[str] | None = None,
    ) -> None:
        """Raise unless a Compose project of this name is on the host and nothing else covers it.

        A stack row, or a Swarm namespace of the same folded name, covers it. `projects` and
        `namespaces` are the folded names on the host when the caller has already read them.
        """
        if await self._stacks.get_folded(environment_id, name) is not None:
            raise StackNameInUse
        key = canonical_stack_key(name)
        if projects is None:
            projects = await host_projects(client, namespaces=False)
        if key not in projects:
            raise StackRejected(
                {"name": "No Compose project has this name on this environment."}, "invalid"
            )
        taken = (
            await self._namespace_taken(environment_id, key, client, compose_projects=False)
            if namespaces is None
            else key in namespaces
        )
        if taken:
            raise StackNameInUse
