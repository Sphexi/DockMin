"""Access to one Compose stack: who may reach it, at what level, and who is operating on it."""

from typing import Literal

from app.auth.errors import PermissionDenied, ResourceNotFound
from app.auth.principal import Principal
from app.db.repositories.stack import StackRepository, StoredStack
from app.services.access import ResourceKey
from app.services.authorisation import Authoriser
from app.services.container_actions import BusyView
from app.services.environment_pass import EnvironmentPass
from app.services.host_objects import busy_view
from app.services.object_inspector import EngineObjectInspector
from app.services.object_locks import ObjectBusy, ObjectLockRegistry
from app.services.stack_document import STACK_NAME
from app.services.stack_projects import stack_key

type Level = Literal["read", "write"]


class StackGate:
    """Returns a stack only to a caller who holds the level asked for over it."""

    def __init__(
        self,
        *,
        authoriser: Authoriser,
        inspector: EngineObjectInspector,
        stacks: StackRepository,
        locks: ObjectLockRegistry,
    ) -> None:
        self._authoriser = authoriser
        self._hosts = inspector.hosts
        self._stacks = stacks
        self._locks = locks

    def describe_busy(self, busy: ObjectBusy, viewer: Principal) -> BusyView:
        """Describe the lock holder to a viewer: names only for administrators."""
        return busy_view(busy, viewer, self._locks.now())

    async def require_environment(self, actor: Principal, environment_id: int) -> EnvironmentPass:
        """Raise ResourceNotFound unless the caller may see the environment, and it exists."""
        environment_id = await self._authoriser.require_environment(actor, environment_id)
        await self._hosts.environment(environment_id)
        return environment_id

    async def busy(self, actor: Principal, environment_id: int, name: str) -> BusyView | None:
        """Describe who is operating on the stack now, or None; the caller needs read."""
        busy = await self.busy_error(actor, environment_id, name)
        return None if busy is None else self.describe_busy(busy, actor)

    async def busy_error(
        self, actor: Principal, environment_id: int, name: str
    ) -> ObjectBusy | None:
        """Return the refusal an action on the stack would meet now, or None; needs read."""
        await self.require_stack(actor, environment_id, name, "read")
        holder = self._locks.holder_of(stack_key(environment_id, name))
        return None if holder is None else ObjectBusy(holder)

    async def require_stack(
        self, actor: Principal, environment_id: int, name: str, level: Level = "read"
    ) -> StoredStack:
        """Return the stack the caller holds the level over.

        ResourceNotFound for a missing or hidden stack or a malformed name, alike; PermissionDenied
        for a caller who may see it but not at the level, which on a local socket is every write.
        """
        return (await self.reach_stack(actor, environment_id, name, level))[1]

    async def reach_stack(
        self, actor: Principal, environment_id: int, name: str, level: Level = "read"
    ) -> tuple[EnvironmentPass, StoredStack]:
        """Return a pass for the stack's environment with what `require_stack` returns."""
        environment_id = await self._authoriser.require_environment(actor, environment_id)
        await self._hosts.environment(environment_id)
        if STACK_NAME.fullmatch(name) is None:
            raise ResourceNotFound("not found")
        row = await self._stacks.get(environment_id, name)
        if row is None or row.kind != "compose":
            raise ResourceNotFound("not found")
        if not actor.is_administrator:
            await self._authoriser.require_access(
                actor, ResourceKey(environment_id, "stack", name), level
            )
        return environment_id, row

    async def origin_name(self, actor: Principal, environment_id: int, name: str) -> str:
        """Return the name of a Compose stack the caller may read; ResourceNotFound otherwise."""
        return (await self.require_stack(actor, environment_id, name, "read")).name

    async def may_write(self, actor: Principal, environment_id: int, name: str) -> bool:
        """Report whether the caller holds write over the stack."""
        if actor.is_administrator:
            return True
        try:
            await self._authoriser.require_access(
                actor, ResourceKey(environment_id, "stack", name), "write"
            )
        except (ResourceNotFound, PermissionDenied):
            return False
        return True
