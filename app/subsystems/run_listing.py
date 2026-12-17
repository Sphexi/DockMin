"""What one run lists of a host's stacks once, and the guard of a stack it then acts on."""

import dataclasses
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Final

from app.docker_engine.models import ContainerSummary, SwarmService
from app.services.access import COMPOSE_PROJECT_LABEL, canonical_stack_key
from app.services.acting import AutomationAuthority
from app.services.activity import current_audit
from app.services.environment_pass import EnvironmentPass
from app.services.object_inspector import HostClients, ObjectTooLarge
from app.services.object_locks import ObjectKey
from app.services.stack_projects import SERVICE_LABEL, read_project_containers
from app.services.swarm_stacks import NamespaceMembers, read_namespaces
from app.subsystems.acting_run import check_suppressed, rechecking
from app.subsystems.base import RunContext

MAX_AGE: Final = timedelta(seconds=30)
_PREDEFINED: Final = frozenset({"bridge", "host", "none"})
_JOINS: Final = "container:"


@dataclass(frozen=True, slots=True)
class ProjectContainer:
    """The fields a run reads of a container that carries a Compose project label.

    `reached_by` holds the ids and names another container may join it by, and `uses` the
    networks it is on and the container whose network it joins.
    """

    id: str
    state: str
    service: str | None
    reached_by: frozenset[str] = field(repr=False)
    uses: frozenset[str] = field(repr=False)


def _project_container(row: ContainerSummary) -> ProjectContainer:
    uses = {
        each.network_id
        for each in row.endpoints
        if each.network_id and each.name not in _PREDEFINED
    }
    if row.network_mode.startswith(_JOINS):
        uses.add(row.network_mode.removeprefix(_JOINS))
    return ProjectContainer(
        row.id,
        row.state,
        row.labels.get(SERVICE_LABEL),
        frozenset({row.id, *(name.removeprefix("/") for name in row.names)}),
        frozenset(uses),
    )


@dataclass(frozen=True, slots=True)
class _Group[T]:
    """One stack's members, what they use and what others may reach them by."""

    members: tuple[T, ...]
    uses: frozenset[str]
    reached_by: frozenset[str] = frozenset()

    def depends_on(self, other: "_Group[T]") -> bool:
        return not self.uses.isdisjoint(other.uses | other.reached_by)


class _Listing[T]:
    """One listing of a host, grouped by case-folded stack name and kept for the named stacks.

    It is read when first asked for, again once it is older than `MAX_AGE`, and again for a stack
    that the run changed or that depends on one it changed.
    """

    def __init__(
        self,
        clock: Callable[[], datetime],
        keys: Collection[str],
        read: Callable[[], Awaitable[Mapping[str, _Group[T]]]],
    ) -> None:
        self._clock = clock
        self._keys = frozenset(keys)
        self._read = read
        self._read_at: datetime | None = None
        self._groups: dict[str, _Group[T]] = {}
        self._changed: set[str] = set()
        self._error: ObjectTooLarge | None = None

    async def members(self, key: str) -> tuple[T, ...]:
        """Return the stack's members; a listing too large to read raises for every stack."""
        now = self._clock()
        if self._read_at is None or now - self._read_at >= MAX_AGE or key in self._changed:
            self._groups, self._error = {}, None
            try:
                found = await self._read()
                self._groups = {name: found[name] for name in self._keys & found.keys()}
            except ObjectTooLarge as error:
                self._error = error
            self._read_at = now
            self._changed.clear()
        if self._error is not None:
            raise self._error.with_traceback(None)
        group = self._groups.get(key)
        return () if group is None else group.members

    def changed(self, key: str) -> None:
        """Note that the run acted on the stack: it and all that depend on it are read again."""
        pending = [key]
        while pending:
            current = pending.pop()
            if current in self._changed:
                continue
            self._changed |= {current}
            source = self._groups.get(current)
            if source is not None:
                pending.extend(
                    name for name, group in self._groups.items() if group.depends_on(source)
                )


class RunListing:
    """The Compose projects and Swarm namespaces of one host, as a run over `names` needs them.

    It decides which stacks a run looks at. The operation that changes a stack reads the stack's
    members again under its lock and judges those.
    """

    def __init__(
        self,
        context: RunContext,
        hosts: HostClients,
        environment_id: EnvironmentPass,
        names: Sequence[str],
        poke: Callable[[int], None] | None = None,
    ) -> None:
        self._hosts = hosts
        self._environment_id = environment_id
        self._poke = poke
        keys = [canonical_stack_key(name) for name in names]
        self.projects = _Listing(context.clock, keys, self._read_projects)
        self.namespaces = _Listing(context.clock, keys, self._read_namespaces)

    async def _read_projects(self) -> dict[str, _Group[ProjectContainer]]:
        rows = await read_project_containers(await self._hosts.client(self._environment_id))
        grouped: dict[str, list[ProjectContainer]] = {}
        for row in rows:
            project = row.labels.get(COMPOSE_PROJECT_LABEL)
            if project:
                grouped.setdefault(canonical_stack_key(project), []).append(_project_container(row))
        return {
            key: _Group(
                tuple(members),
                frozenset().union(*(member.uses for member in members)),
                frozenset().union(*(member.reached_by for member in members)),
            )
            for key, members in grouped.items()
        }

    async def _read_namespaces(self) -> dict[str, _Group[SwarmService]]:
        client = await self._hosts.client(self._environment_id)
        found = await read_namespaces(client, self._environment_id, self._poke, configs=False)
        return {
            key: _Group(members.services, _networks_of(members)) for key, members in found.items()
        }


def _networks_of(members: NamespaceMembers) -> frozenset[str]:
    used = {network.id for network in members.networks}
    for service in members.services:
        attached = service.spec.task_template.get("Networks")
        for each in attached if isinstance(attached, list) else ():
            target = each.get("Target") if isinstance(each, dict) else None
            if isinstance(target, str):
                used.add(target)
    return frozenset(used)


def guarding(
    context: RunContext, authority: AutomationAuthority, members: Sequence[ObjectKey]
) -> AutomationAuthority:
    """Return the authority for a Compose stack whose planned members came from a listing.

    Suppression of each planned member is checked again once the stack is locked. A container the
    operation then finds that was not planned is checked too, when the owner's right to it is.
    """
    guarded = rechecking(context, authority, members)
    planned = frozenset(members)

    async def authorise(key: ObjectKey) -> EnvironmentPass:
        checked = await authority.authorise(key)
        if key.object_type == "container" and key not in planned:
            acted_at = await context.suppressed(key)
            if acted_at is not None:
                current_audit().refuse()
                await check_suppressed(context, key, single=True)
        return checked

    return dataclasses.replace(guarded, authorise=authorise)
