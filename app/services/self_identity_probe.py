"""Reads environments and containers for the self-identity resolver."""

import asyncio
import time
from collections.abc import AsyncGenerator, Callable, Mapping
from contextlib import AbstractAsyncContextManager, aclosing, suppress
from dataclasses import dataclass, replace
from typing import Final

from app.db.engine import Session
from app.db.repositories.environment import DashboardQuery, EnvironmentDashboardRepository
from app.docker_engine.client import EngineClient
from app.docker_engine.errors import NotFound, ResponseTooLarge
from app.docker_engine.models import ContainerInspect, SwarmTask
from app.self_identity import ContainerFacts, EnvironmentRef
from app.services.access import COMPOSE_PROJECT_LABEL, SWARM_SERVICE_LABEL
from app.services.containers import display_name, short_id
from app.services.environment_pass import system_pass
from app.services.object_inspector import HostClients

ENVIRONMENT_PAGE_SIZE: Final = 200
SWARM_NODE_LABEL: Final = "com.docker.swarm.node.id"
SWARM_TASK_LABEL: Final = "com.docker.swarm.task.id"
TASK_LIST_SECONDS: Final = 20.0
UNREPORTED_SECONDS: Final = 120.0
STARTED_TASK_STATES: Final = frozenset(
    {"assigned", "accepted", "preparing", "ready", "starting", "running"}
)


class TasksUnsettled(Exception):
    """A task that may run the container has not reported its container id yet."""


@dataclass(frozen=True, slots=True)
class _Unreported:
    """The tasks without a container id at the first complete search, less those settled since.

    `look` is the last look that completed a search, and `since` when the unbroken run of such
    looks began.
    """

    ref: EnvironmentRef
    since: float
    look: int
    tasks: frozenset[str]


class EngineSelfProbe:
    """Answers the resolver's questions; no database session is open while an Engine call runs."""

    def __init__(
        self,
        *,
        session: Callable[[], AbstractAsyncContextManager[Session]],
        hosts: Callable[[Session], HostClients],
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        self._session = session
        self._hosts = hosts
        self._now = now
        self._look = 0
        self._unreported: dict[int, _Unreported] = {}

    async def environments(self) -> list[EnvironmentRef]:
        """Begin a look: return every environment's id, connection, and whether it is a manager."""
        self._look += 1
        refs: list[EnvironmentRef] = []
        cursor: str | None = None
        async with self._session() as db:
            repository = EnvironmentDashboardRepository(db)
            while True:
                page = await repository.page(
                    DashboardQuery(), limit=ENVIRONMENT_PAGE_SIZE, cursor=cursor
                )
                refs.extend(
                    EnvironmentRef(
                        row.id,
                        row.connection_kind,
                        row.type == "swarm",
                        (row.socket_path if row.connection_kind == "unix_socket" else row.url)
                        or "",
                    )
                    for row in page.items
                )
                cursor = page.next_cursor
                if cursor is None:
                    return refs

    async def inspect(self, ref: EnvironmentRef, container_id: str) -> ContainerFacts | None:
        """Return the container as the host reports it, or None when it holds no such id."""
        client = await self._client(ref)
        try:
            found = await client.containers.inspect(container_id)
        except NotFound:
            return None
        if found.id != container_id:
            return None
        labels = found.config.labels
        return ContainerFacts(
            container_id=found.id,
            name=display_name([found.name], found.id),
            hostname=found.config.hostname,
            volumes=frozenset(m.name for m in found.mounts if m.type == "volume" and m.name),
            mount_sources=frozenset(
                m.source for m in found.mounts if m.source.startswith("/") and m.destination
            ),
            compose_project=labels.get(COMPOSE_PROJECT_LABEL) or None,
            swarm_service_id=labels.get(SWARM_SERVICE_LABEL) or None,
            swarm_node_id=labels.get(SWARM_NODE_LABEL) or None,
            stop_timeout=found.config.stop_timeout,
            swarm_task_id=_own_task(found),
        )

    async def find_task(
        self, ref: EnvironmentRef, container_id: str, task_id: str | None
    ) -> ContainerFacts | None:
        """Return the container as the manager's task for it describes it, or None without one.

        `task_id` is read first and believed only when that task reports this container. Otherwise
        the running tasks are searched for exactly this container id; TasksUnsettled while a task
        that may be the container's has not reported an id. Raises when the manager does not
        answer for its tasks.
        """
        client = await self._client(ref)
        if task_id:
            with suppress(NotFound, ResponseTooLarge):
                named = await client.swarm_tasks.inspect(task_id)
                if named.id == task_id and _container_of(named) == container_id:
                    return _facts_of(named, container_id)
        unreported: set[str] = set()
        async with aclosing(_running_tasks(client)) as lists:
            async for tasks in lists:
                for task in tasks:
                    reported = _container_of(task)
                    if reported == container_id:
                        return _facts_of(task, container_id)
                    if not reported and task.status.state in STARTED_TASK_STATES:
                        unreported.add(task.id)
        if self._may_still_report(ref, frozenset(unreported)):
            raise TasksUnsettled(f"environment {ref.environment_id}: a task has no container id")
        return None

    def unreported(self) -> bool:
        """Report whether the last look settled a manager despite a task without a container id."""
        return any(
            held.look == self._look and held.tasks and self._expired(held)
            for held in self._unreported.values()
        )

    def _expired(self, held: _Unreported) -> bool:
        return self._now() - held.since >= UNREPORTED_SECONDS

    async def _client(self, ref: EnvironmentRef) -> EngineClient:
        async with self._session() as db:
            return await self._hosts(db).client(system_pass(ref.environment_id))

    def _may_still_report(self, ref: EnvironmentRef, unreported: frozenset[str]) -> bool:
        """Report whether one of these tasks can still turn out to run the container.

        The container runs already, so its task is in the first complete search: a task that
        appears later is another's. One without an id for UNREPORTED_SECONDS is taken to be, and
        a look that could not complete the search starts that time again.
        """
        held = self._unreported.get(ref.environment_id)
        if held is None or not held.ref.same_host(ref):
            held = _Unreported(ref, self._now(), self._look, unreported)
        else:
            since = held.since if self._look <= held.look + 1 else self._now()
            held = replace(held, since=since, look=self._look, tasks=held.tasks & unreported)
        self._unreported[ref.environment_id] = held
        return bool(held.tasks) and not self._expired(held)


def _own_task(found: ContainerInspect) -> str | None:
    """Return the container's Swarm task id, empty for none, or None when the labels do not say."""
    labels = found.config.labels
    task_id = labels.get(SWARM_TASK_LABEL)
    if task_id:
        return task_id
    unsaid = found.labels_truncated or SWARM_SERVICE_LABEL in labels or SWARM_NODE_LABEL in labels
    return None if unsaid else ""


def _container_of(task: SwarmTask) -> str:
    status = task.status.container_status
    return "" if status is None else status.container_id


def _facts_of(task: SwarmTask, container_id: str) -> ContainerFacts:
    return ContainerFacts(
        container_id=container_id,
        name=short_id(container_id),
        hostname=None,
        swarm_service_id=task.service_id or None,
        swarm_node_id=task.node_id or None,
    )


async def _running_tasks(client: EngineClient) -> AsyncGenerator[list[SwarmTask], None]:
    """Yield the running tasks whole, or node by node when one reply cannot carry them.

    A node whose own list cannot be read is asked for service by service.
    """
    whole = await _task_list(client, {})
    if whole is not None:
        yield whole
        return
    services: list[str] | None = None
    for node in await client.swarm_nodes.list():
        held = await _task_list(client, {"node": [node.id]})
        if held is not None:
            yield held
            continue
        if services is None:
            services = [service.id for service in await client.swarm_services.list()]
        for service_id in services:
            part = await _task_list(client, {"node": [node.id], "service": [service_id]})
            if part is None:
                raise TasksUnsettled("the tasks of one service on one node cannot be read")
            yield part


async def _task_list(
    client: EngineClient, narrowed: Mapping[str, list[str]]
) -> list[SwarmTask] | None:
    """Return the running tasks the filter selects, or None when the reply is too large or slow."""
    try:
        async with asyncio.timeout(TASK_LIST_SECONDS):
            return await client.swarm_tasks.list(filters={"desired-state": ["running"], **narrowed})
    except (ResponseTooLarge, TimeoutError):
        return None
    except NotFound:
        if not narrowed:
            raise
        return []
