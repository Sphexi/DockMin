"""Swarm on a manager environment: the overview, nodes, and tasks."""

import asyncio
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import takewhile
from typing import Final, Literal

from app.auth.errors import (
    Category,
    ProductError,
    ResourceNotFound,
    ValidationFailed,
)
from app.auth.principal import Principal
from app.db.repositories.pagination import (
    InvalidCursorError,
    NamedCursorPosition,
    decode_any_cursor,
    encode_named_cursor,
)
from app.docker_engine.client import EngineClient
from app.docker_engine.errors import (
    EngineError,
    EnvironmentUnreachable,
    NotFound,
    RequestOutcomeUnknown,
    ResponseTooLarge,
)
from app.docker_engine.models import SwarmNode, SwarmService, SwarmTask
from app.logging import DEFAULT_SCRUBBER, get_logger
from app.services.access import ResourceKey, ResourceRef, is_canonical_id
from app.services.activity import (
    current_audit,
)
from app.services.authorisation import Authoriser
from app.services.containers import LabelView, parse_engine_time
from app.services.environment_pass import EnvironmentPass
from app.services.guards import require_administrator
from app.services.host_objects import (
    label_views,
    permitted_container_ids,
    read_containers,
)
from app.services.list_order import INVALID_CURSOR
from app.services.log_lines import sanitise
from app.services.object_inspector import (
    SWARM_OBJECT_ID,
    EngineObjectInspector,
    EnvironmentUnavailable,
    ObjectTooLarge,
)
from app.services.swarm_configs import read_configs, read_secrets
from app.services.swarm_gate import (
    SWARM_UNAVAILABLE_STATUS,
    require_swarm,
    swarm_unavailable_from,
)

logger = get_logger(__name__)

__all__ = [
    "AvailabilityImpact",
    "LabelChange",
    "LabelsImpact",
    "NodeChangeRefused",
    "NodeChanged",
    "NodeChangedSinceReview",
    "NodeDetail",
    "NodeGone",
    "NodeLabelsChanged",
    "NodeList",
    "NodeRefused",
    "NodeRemoved",
    "NodeRoleChanged",
    "NodeRow",
    "NodeTask",
    "RemoveImpact",
    "RoleImpact",
    "SwarmListTooLarge",
    "SwarmOverview",
    "SwarmQueryService",
    "TaskDetail",
    "TaskGroup",
    "TaskTable",
    "TaskView",
    "audited_swarm_read",
    "build_task_table",
    "engine_failure",
    "hostname_text",
    "label_safe_hostname",
    "link_candidates",
    "linkable_tasks",
    "node_hostnames",
    "swarm_read",
    "task_message",
    "task_view",
]

MAX_NAME: Final = 255
MAX_TASK_ROWS: Final = 500
MAX_NODE_TASKS: Final = 500
MAX_MESSAGE_CHARS: Final = 512
MAX_SERVICES_NAMED: Final = 50
MAX_LABEL_SERVICES_NAMED: Final = 20
SETTLE_SECONDS: Final = 120.0
SETTLING_BOUND: Final = timedelta(minutes=5)
AVAILABILITIES: Final = ("active", "pause", "drain")
CHANGED_SINCE_REVIEW: Final = "This node changed since you reviewed it; nothing was changed."
NODE_REFUSALS: Final[Mapping[str, tuple[str, str]]] = {
    "last_manager": ("node", "This is the only manager; the swarm cannot lose it."),
    "connected_manager": (
        "node",
        "This environment connects through this manager. Demoting it would make the environment "
        "a worker; connect through another manager first.",
    ),
    "quorum_lost": (
        "node",
        "Fewer managers would be reachable than the new quorum needs, so the swarm would stop "
        "accepting changes.",
    ),
    "node_not_ready": ("node", "Only a node whose status is ready can be promoted."),
    "node_is_manager": ("node", "This node is a manager. Demote it first."),
    "node_not_down": ("node", "Only a node whose status is down can be removed."),
    "labels_truncated": (
        "labels",
        "This node's labels are too large to show in full, so they cannot be edited here.",
    ),
}
TERMINAL_STATES: Final = frozenset(
    {"complete", "shutdown", "failed", "rejected", "remove", "orphaned"}
)
ENDED_UNASKED: Final = frozenset({"complete", "failed", "rejected"})
UPDATE_RUNNING: Final = frozenset({"updating", "rollback_started"})

_CONTAINER_ID = re.compile(r"[0-9a-f]{64}")
_HOSTNAME_UNSAFE = re.compile(r"[^A-Za-z0-9_.-]")
_NO_SLOT = 2**62
_LONG_AGO = datetime.min.replace(tzinfo=UTC)

type Motion = Literal["advancing", "unproven", "stuck"]


class SwarmListTooLarge(ObjectTooLarge):
    """A Swarm list is larger than the read limit; nothing partial is used."""

    def __init__(self) -> None:
        super().__init__("This host reports more Swarm data than can be listed here.")


class NodeGone(ProductError):
    """The node vanished between authorisation and the Engine call."""

    category = Category.GONE

    def __init__(self) -> None:
        super().__init__("The node no longer exists.")


class NodeRefused(ProductError):
    """Docker rejected a node change; the Engine's text is not part of the message.

    engine_detail is that text, scrubbed and cut, for a page shown to an administrator.
    """

    category = Category.REFUSED

    def __init__(self, engine_detail: str | None = None) -> None:
        super().__init__("Docker refused the change to this node.")
        self.engine_detail = engine_detail


class NodeChangedSinceReview(ValidationFailed):
    """The node is no longer the one the caller reviewed; nothing was changed."""

    category = Category.CONFLICT

    def __init__(self) -> None:
        super().__init__({"node": CHANGED_SINCE_REVIEW})


class NodeChangeRefused(ValidationFailed):
    """A node change the product refuses before any Engine call; `reason` is the activity reason."""

    def __init__(self, reason: str) -> None:
        field, message = NODE_REFUSALS[reason]
        super().__init__({field: message})
        self.reason = reason


@dataclass(frozen=True, slots=True)
class TaskView:
    """One task as shown; the messages are the Engine's own text after cleaning and cutting."""

    id: str
    short_id: str
    service_id: str
    slot: int | None
    node_id: str | None
    node_hostname: str | None
    desired_state: str
    state: str
    message: str
    error: str
    container_id: str | None
    exit_code: int | None
    container_link: bool
    created_at: datetime | None
    updated_at: datetime | None
    version: int
    settling: bool


@dataclass(frozen=True, slots=True)
class TaskGroup:
    """Tasks of one slot (replicated services) or one node (global ones), newest first."""

    label: str
    tasks: tuple[TaskView, ...]


@dataclass(frozen=True, slots=True)
class TaskTable:
    """The tasks of a service.

    `polling` is true while a task is getting closer to its desired state, or may be and the table
    has been watched for less than the bound. `stalled` is true when tasks have not reached their
    desired state and the table does not poll. `watched_since` is in epoch seconds.

    `environment_id` and `service_id` name the service the table belongs to, so a panel that
    shows it needs nothing else.
    """

    groups: tuple[TaskGroup, ...]
    shown: int
    total: int
    truncated: bool
    polling: bool
    stalled: bool
    watched_since: int
    environment_id: int = 0
    service_id: str = ""


@dataclass(frozen=True, slots=True)
class TaskDetail:
    """One task with the service it belongs to."""

    environment_id: int
    environment_name: str
    service_id: str
    service_name: str
    task: TaskView
    can_view_node: bool


@dataclass(frozen=True, slots=True)
class SwarmOverview:
    """The cluster at a glance; the cluster, node and manager fields are for administrators.

    `configs` and `secrets` count the objects the caller may see, None when the host's list could
    not be read.
    """

    environment_id: int
    environment_name: str
    is_local: bool
    administrator: bool
    cluster_id: str | None
    created_at: datetime | None
    manager_node_id: str | None
    nodes: int | None
    managers: int | None
    nodes_ready: int | None
    nodes_active: int | None
    nodes_paused: int | None
    nodes_drained: int | None
    services: int
    tasks_running: int
    tasks_desired: int
    can_create: bool
    configs: int | None = None
    secrets: int | None = None


@dataclass(frozen=True, slots=True)
class NodeRow:
    """One node in the list."""

    id: str
    short_id: str
    hostname: str
    role: str
    availability: str
    state: str
    reachability: str | None
    leader: bool
    engine_version: str
    address: str
    is_this_manager: bool


@dataclass(frozen=True, slots=True)
class NodeList:
    """Every node of the cluster."""

    environment_id: int
    environment_name: str
    rows: tuple[NodeRow, ...]
    manager_node_id: str | None


@dataclass(frozen=True, slots=True)
class NodePage:
    """One page of nodes; next_cursor is None on the last page."""

    rows: tuple[NodeRow, ...]
    next_cursor: str | None


@dataclass(frozen=True, slots=True)
class TaskPage:
    """One page of a service's tasks, newest first; truncated when the read was capped."""

    items: tuple[TaskView, ...]
    next_cursor: str | None
    truncated: bool


@dataclass(frozen=True, slots=True)
class NodeTask:
    """A task placed on a node, named by its service."""

    id: str
    short_id: str
    service_id: str
    service_name: str
    slot: int | None
    state: str
    desired_state: str


@dataclass(frozen=True, slots=True)
class NodeDetail:
    """One node with its platform, resources, labels and the tasks placed on it."""

    environment_id: int
    environment_name: str
    row: NodeRow
    version: int
    architecture: str
    os: str
    cpus: str
    memory_bytes: int
    labels: tuple[LabelView, ...]
    engine_labels: tuple[LabelView, ...]
    tasks: tuple[NodeTask, ...]
    tasks_more: int
    can_change: bool


@dataclass(frozen=True, slots=True)
class ServiceTasks:
    """Running tasks of one service on a node."""

    service_id: str
    service_name: str
    tasks: int


@dataclass(frozen=True, slots=True)
class AvailabilityImpact:
    """What a change of availability does, for the confirmation page."""

    environment_id: int
    environment_name: str
    node_id: str
    short_id: str
    hostname: str
    role: str
    current: str
    requested: str
    version: int
    services: tuple[ServiceTasks, ...]
    services_more: int
    tasks_running: int
    other_active_nodes: int
    stays_pending: bool


@dataclass(frozen=True, slots=True)
class RoleImpact:
    """What a promotion or demotion does to the managers, for the confirmation page."""

    environment_id: int
    environment_name: str
    node_id: str
    short_id: str
    hostname: str
    current: str
    requested: str
    version: int
    managers_before: int
    managers_after: int
    reachable_before: int
    reachable_after: int
    quorum_after: int
    fault_tolerance_before: int
    fault_tolerance_after: int
    lines: tuple[str, ...]
    refusal: str | None
    refusal_text: str | None


@dataclass(frozen=True, slots=True)
class LabelChange:
    """One node label key that is added, changed or removed."""

    key: str
    before: str | None
    after: str | None


@dataclass(frozen=True, slots=True)
class LabelsImpact:
    """What a label edit changes and which services read the changed keys."""

    environment_id: int
    environment_name: str
    node_id: str
    short_id: str
    hostname: str
    version: int
    digest: str
    changes: tuple[LabelChange, ...]
    services: tuple[str, ...]
    services_more: int
    lines: tuple[str, ...]
    refusal: str | None
    refusal_text: str | None


@dataclass(frozen=True, slots=True)
class RemoveImpact:
    """What removing a node does, for the confirmation page."""

    environment_id: int
    environment_name: str
    node_id: str
    short_id: str
    hostname: str
    role: str
    state: str
    availability: str
    version: int
    tasks: int
    lines: tuple[str, ...]
    refusal: str | None
    refusal_text: str | None


@dataclass(frozen=True, slots=True)
class NodeChanged:
    """The outcome of an availability change."""

    environment_id: int
    node_id: str
    hostname: str
    availability_before: str
    availability_after: str
    tasks_running: int
    unchanged: bool


@dataclass(frozen=True, slots=True)
class NodeRoleChanged:
    """The outcome of a role change."""

    environment_id: int
    node_id: str
    hostname: str
    role_before: str
    role_after: str
    managers_before: int
    managers_after: int
    unchanged: bool


@dataclass(frozen=True, slots=True)
class NodeLabelsChanged:
    """The outcome of a label edit."""

    environment_id: int
    node_id: str
    hostname: str
    added: int
    changed: int
    removed: int
    unchanged: bool


@dataclass(frozen=True, slots=True)
class NodeRemoved:
    """The outcome of removing a node."""

    environment_id: int
    node_id: str
    hostname: str


def cursor_position(
    cursor: str | None, sort_type: type[int] | type[str]
) -> NamedCursorPosition | None:
    """Decode a Swarm list cursor whose sort value has the given type; ValidationFailed if bad."""
    if cursor is None:
        return None
    try:
        position = decode_any_cursor(cursor)
    except InvalidCursorError:
        raise ValidationFailed({"cursor": INVALID_CURSOR}) from None
    if not isinstance(position, NamedCursorPosition) or not isinstance(
        position.sort_value, sort_type
    ):
        raise ValidationFailed({"cursor": INVALID_CURSOR})
    return position


def page_tasks(table: TaskTable, limit: int, cursor: str | None) -> TaskPage:
    """Return one page of the table's tasks, newest version first, after the cursor."""
    after = cursor_position(cursor, int)
    ordered = sorted(
        (task for group in table.groups for task in group.tasks),
        key=lambda task: (-task.version, task.id),
    )
    if after is not None:
        held = (-int(after.sort_value), after.name)
        ordered = [task for task in ordered if (-task.version, task.id) > held]
    page = ordered[:limit]
    last = page[-1] if page else None
    more = len(ordered) > limit and last is not None
    return TaskPage(
        items=tuple(page),
        next_cursor=encode_named_cursor(NamedCursorPosition(last.version, 0, last.id))
        if more and last is not None
        else None,
        truncated=table.truncated,
    )


def task_message(text: str) -> str:
    """Clean an Engine task message for display: control characters, secrets, and length."""
    cleaned = DEFAULT_SCRUBBER.scrub_text(sanitise(text))
    if len(cleaned) <= MAX_MESSAGE_CHARS:
        return cleaned
    return f"{cleaned[:MAX_MESSAGE_CHARS]}…"


def hostname_text(hostname: str) -> str:
    return sanitise(hostname)[:MAX_NAME]


def label_safe_hostname(hostname: str) -> str:
    """Return a hostname reduced to characters that survive a space-separated log line."""
    return _HOSTNAME_UNSAFE.sub("_", hostname)[:MAX_NAME] or "-"


async def swarm_read[T](call: Awaitable[T], environment_id: int, poke: Callable[[int], None]) -> T:
    """Await a Swarm read, mapping what can go wrong to product errors.

    ResourceNotFound when the Engine has no such object, SwarmListTooLarge past a size limit,
    and EnvironmentUnavailable (SwarmUnavailable for a 503) for every other Engine failure.
    """
    try:
        return await call
    except NotFound:
        raise ResourceNotFound("not found") from None
    except ResponseTooLarge:
        raise SwarmListTooLarge() from None
    except EngineError as error:
        raise swarm_unavailable_from(error, environment_id, poke) from None


async def audited_swarm_read[T](
    call: Awaitable[T], environment_id: int, poke: Callable[[int], None]
) -> T:
    """Await a Swarm read inside an audit scope, naming the reason on the scope if it fails."""
    try:
        return await swarm_read(call, environment_id, poke)
    except EnvironmentUnavailable as error:
        current_audit().reason = error.kind
        raise
    except ObjectTooLarge:
        current_audit().reason = "too_large"
        raise


def engine_failure(
    error: EngineError, environment_id: int, poke: Callable[[int], None]
) -> tuple[str, ProductError] | None:
    """Classify the Engine failures every Swarm write shares; None leaves the rest to the caller.

    The first value is the failure reason for the activity row.
    """
    if isinstance(error, RequestOutcomeUnknown):
        return "outcome_unknown", EnvironmentUnavailable("outcome_unknown")
    if isinstance(error, EnvironmentUnreachable):
        return "unreachable", EnvironmentUnavailable("unreachable")
    if error.status_code == SWARM_UNAVAILABLE_STATUS:
        return "not_swarm_manager", swarm_unavailable_from(error, environment_id, poke)
    return None


def node_hostnames(nodes: Sequence[SwarmNode]) -> dict[str, str]:
    """Map node ids to their hostnames, cleaned for display."""
    return {node.id: hostname_text(node.description.hostname) or node.id[:12] for node in nodes}


def _state_of(task: SwarmTask) -> str:
    return task.status.state


def _exit_code(task: SwarmTask) -> int | None:
    status = task.status.container_status
    if status is None or task.status.state not in TERMINAL_STATES:
        return None
    return status.exit_code


def _container_of(task: SwarmTask) -> str | None:
    status = task.status.container_status
    if status is None or _CONTAINER_ID.fullmatch(status.container_id) is None:
        return None
    return status.container_id


def link_candidates(tasks: Sequence[SwarmTask], manager_node_id: str | None) -> dict[str, str]:
    """Map container ids to task ids for the tasks that ran on the connected manager."""
    if manager_node_id is None:
        return {}
    found: dict[str, str] = {}
    for task in tasks:
        container = _container_of(task)
        if container is not None and task.node_id == manager_node_id:
            found[container] = task.id
    return found


async def linkable_tasks(
    authoriser: Authoriser,
    actor: Principal,
    environment_id: int,
    client: EngineClient,
    candidates: Mapping[str, str],
) -> frozenset[str]:
    """Return the ids of the tasks whose container exists and the caller may read."""
    if not candidates:
        return frozenset()
    try:
        containers = await read_containers(client)
    except ProductError:
        return frozenset()
    known = [c for c in containers if c.id in candidates]
    permitted = await permitted_container_ids(authoriser, actor, environment_id, known)
    return frozenset(candidates[cid] for cid in permitted)


def task_view(
    task: SwarmTask,
    hostnames: Mapping[str, str],
    linkable: frozenset[str],
) -> TaskView:
    """Build the view of one task."""
    state = _state_of(task)
    return TaskView(
        id=task.id,
        short_id=task.id[:12],
        service_id=task.service_id,
        slot=task.slot,
        node_id=task.node_id or None,
        node_hostname=hostnames.get(task.node_id) if task.node_id else None,
        desired_state=task.desired_state,
        state=state,
        message=task_message(task.status.message),
        error=task_message(task.status.err),
        container_id=_container_of(task),
        exit_code=_exit_code(task),
        container_link=task.id in linkable,
        created_at=parse_engine_time(task.created_at),
        updated_at=parse_engine_time(task.updated_at),
        version=task.version.index,
        settling=state not in TERMINAL_STATES and state != task.desired_state,
    )


def _created(task: SwarmTask) -> datetime:
    return parse_engine_time(task.created_at) or _LONG_AGO


def _ended_soon(task: SwarmTask, service_changed: datetime) -> bool:
    """Report a task of the current service version that ended by itself within the bound."""
    created = _created(task)
    ended = parse_engine_time(task.updated_at)
    return (
        _state_of(task) in ENDED_UNASKED
        and ended is not None
        and created >= service_changed
        and ended - created < SETTLING_BOUND
    )


def _place(task: SwarmTask) -> tuple[int | None, str]:
    return (None, task.node_id) if task.slot is None else (task.slot, "")


def _by_place(tasks: Sequence[SwarmTask]) -> dict[tuple[int | None, str], list[SwarmTask]]:
    """Group tasks by the slot or node they fill, last created first."""
    places: dict[tuple[int | None, str], list[SwarmTask]] = {}
    for task in sorted(tasks, key=lambda t: (_created(t), t.version.index), reverse=True):
        places.setdefault(_place(task), []).append(task)
    return places


def _motion(
    task: SwarmTask,
    tasks: Sequence[SwarmTask],
    history: Sequence[SwarmTask],
    service: SwarmService,
    mode: str | None,
    now: datetime,
) -> Motion:
    """Judge an unsettled task from its times and from the tasks before it in its slot or node.

    Only the age of the last change uses this host's clock; the rest compares times the manager
    wrote, so it holds when the two clocks differ.
    """
    updated = parse_engine_time(task.updated_at)
    if updated is not None and now - updated >= SETTLING_BOUND:
        return "stuck"
    newest, *earlier = history
    created = _created(task)
    service_changed = parse_engine_time(service.updated_at) or _LONG_AGO
    ended = list(takewhile(lambda t: _ended_soon(t, service_changed), earlier))
    if newest.id == task.id and ended and created - _created(ended[-1]) >= SETTLING_BOUND:
        return "stuck"
    if updated is None or created == _LONG_AGO or updated - now >= SETTLING_BOUND:
        return "unproven"
    update = service.update_status
    if (
        newest.id != task.id
        or created - service_changed < SETTLING_BOUND
        or (update is not None and update.state in UPDATE_RUNNING)
    ):
        return "advancing"
    if earlier:
        return "unproven" if _state_of(earlier[0]) in ENDED_UNASKED else "advancing"
    return "advancing" if mode == "job" and _completed_lately(tasks, created) else "unproven"


def _completed_lately(tasks: Sequence[SwarmTask], moment: datetime) -> bool:
    return any(
        _state_of(task) == "complete"
        and moment - (parse_engine_time(task.updated_at) or _LONG_AGO) < SETTLING_BOUND
        for task in tasks
    )


def build_task_table(
    tasks: Sequence[SwarmTask],
    *,
    service: SwarmService,
    now: datetime,
    watched_since: datetime,
    mode: str | None,
    hostnames: Mapping[str, str],
    linkable: frozenset[str],
    environment_id: int = 0,
) -> TaskTable:
    """Group tasks by slot (replicated) or node (global), newest first, at most 500 shown."""
    kept = sorted(tasks, key=lambda task: task.version.index, reverse=True)[:MAX_TASK_ROWS]
    groups: dict[tuple[int, str], tuple[str, list[TaskView]]] = {}
    unsettled: list[SwarmTask] = []
    for task in kept:
        view = task_view(task, hostnames, linkable)
        if view.settling:
            unsettled.append(task)
        if mode == "global":
            name = view.node_hostname or "Unassigned"
            key, label = (0, name.casefold()), name
        elif task.slot is not None:
            key, label = (task.slot, ""), f"Slot {task.slot}"
        else:
            key, label = (_NO_SLOT, ""), "No slot"
        groups.setdefault(key, (label, []))[1].append(view)
    built = tuple(
        TaskGroup(label, tuple(views))
        for _, (label, views) in sorted(groups.items(), key=lambda item: item[0])
    )
    places = _by_place(tasks) if unsettled else {}
    motions = {_motion(task, tasks, places[_place(task)], service, mode, now) for task in unsettled}
    watching = timedelta(0) <= now - watched_since < SETTLING_BOUND
    polling = "advancing" in motions or (watching and "unproven" in motions)
    return TaskTable(
        groups=built,
        shown=len(kept),
        total=len(tasks),
        truncated=len(tasks) > len(kept),
        polling=polling,
        stalled=bool(unsettled) and not polling,
        watched_since=int(watched_since.timestamp()),
        environment_id=environment_id,
        service_id=service.id,
    )


def _service_ref(environment_id: int, service: SwarmService) -> ResourceRef:
    return ResourceRef(environment_id, "service", service.id, service.spec.labels)


def _node_row(node: SwarmNode, manager_node_id: str | None) -> NodeRow:
    manager = node.manager_status
    return NodeRow(
        id=node.id,
        short_id=node.id[:12],
        hostname=hostname_text(node.description.hostname) or node.id[:12],
        role=node.spec.role,
        availability=node.spec.availability,
        state=node.status.state,
        reachability=None if manager is None else manager.reachability,
        leader=manager is not None and manager.leader,
        engine_version=node.description.engine_version[:64],
        address=(manager.addr if manager is not None and manager.addr else node.status.addr)[:255],
        is_this_manager=node.id == manager_node_id,
    )


class SwarmQueryService:
    """Reads the overview, nodes and tasks of a Swarm manager through the authoriser."""

    def __init__(
        self,
        *,
        authoriser: Authoriser,
        inspector: EngineObjectInspector,
        poke: Callable[[int], None],
    ) -> None:
        self._authoriser = authoriser
        self._inspector = inspector
        self._hosts = inspector.hosts
        self._poke = poke

    async def overview(self, actor: Principal, environment_id: int) -> SwarmOverview:
        """Describe the cluster; a standard user sees only their visible services' counts.

        ResourceNotFound unless the environment is a Swarm manager the caller can see;
        SwarmUnavailable and EnvironmentUnavailable when the host cannot be read.
        """
        environment_id = await self._gate(actor, environment_id)
        environment = await self._hosts.environment(environment_id)
        client = await self._hosts.client(environment_id)
        services = await swarm_read(client.swarm_services.list(), environment_id, self._poke)
        if not actor.is_administrator:
            refs = [_service_ref(environment_id, s) for s in services]
            allowed = {r.resource_id for r in await self._authoriser.filter_visible(actor, refs)}
            services = [s for s in services if s.id in allowed]
        running = sum(s.service_status.running_tasks for s in services if s.service_status)
        desired = sum(s.service_status.desired_tasks for s in services if s.service_status)
        configs, secrets = await asyncio.gather(
            self._visible_count(actor, environment_id, "config", client),
            self._visible_count(actor, environment_id, "secret", client),
        )
        if not actor.is_administrator:
            return SwarmOverview(
                environment_id=environment_id,
                environment_name=environment.name,
                is_local=environment.connection_kind == "unix_socket",
                administrator=False,
                cluster_id=None,
                created_at=None,
                manager_node_id=None,
                nodes=None,
                managers=None,
                nodes_ready=None,
                nodes_active=None,
                nodes_paused=None,
                nodes_drained=None,
                services=len(services),
                tasks_running=running,
                tasks_desired=desired,
                can_create=await self._authoriser.may_create(actor, environment_id),
                configs=configs,
                secrets=secrets,
            )
        cluster = await swarm_read(client.swarm.inspect(), environment_id, self._poke)
        info = await swarm_read(client.system.info(), environment_id, self._poke)
        nodes = await swarm_read(client.swarm_nodes.list(), environment_id, self._poke)
        return SwarmOverview(
            environment_id=environment_id,
            environment_name=environment.name,
            is_local=environment.connection_kind == "unix_socket",
            administrator=True,
            cluster_id=cluster.id,
            created_at=parse_engine_time(cluster.created_at),
            manager_node_id=info.swarm.node_id or None,
            nodes=len(nodes),
            managers=sum(1 for n in nodes if n.spec.role == "manager"),
            nodes_ready=sum(1 for n in nodes if n.status.state == "ready"),
            nodes_active=sum(1 for n in nodes if n.spec.availability == "active"),
            nodes_paused=sum(1 for n in nodes if n.spec.availability == "pause"),
            nodes_drained=sum(1 for n in nodes if n.spec.availability == "drain"),
            services=len(services),
            tasks_running=running,
            tasks_desired=desired,
            can_create=True,
            configs=configs,
            secrets=secrets,
        )

    async def nodes(self, actor: Principal, environment_id: int) -> NodeList:
        """List the nodes; administrators only (PermissionDenied for anyone else)."""
        environment_id = await self._gate(actor, environment_id)
        environment = await self._hosts.environment(environment_id)
        require_administrator(actor)
        client = await self._hosts.client(environment_id)
        nodes = await swarm_read(client.swarm_nodes.list(), environment_id, self._poke)
        info = await swarm_read(client.system.info(), environment_id, self._poke)
        manager = info.swarm.node_id or None
        rows = sorted(
            (_node_row(n, manager) for n in nodes),
            key=lambda row: (row.hostname.casefold(), row.id),
        )
        return NodeList(environment_id, environment.name, tuple(rows), manager)

    async def nodes_page(
        self,
        actor: Principal,
        environment_id: int,
        *,
        limit: int,
        cursor: str | None = None,
    ) -> NodePage:
        """Return one page of nodes by hostname then id; administrators only.

        ValidationFailed for a bad cursor, PermissionDenied for anyone else.
        """
        after = cursor_position(cursor, str)
        listing = await self.nodes(actor, environment_id)
        remaining = list(listing.rows)
        if after is not None:
            held = (str(after.sort_value), after.name)
            remaining = [row for row in remaining if (row.hostname.casefold(), row.id) > held]
        page = remaining[:limit]
        last = page[-1] if page else None
        more = len(remaining) > limit
        return NodePage(
            rows=tuple(page),
            next_cursor=encode_named_cursor(
                NamedCursorPosition(last.hostname.casefold(), 0, last.id)
            )
            if more and last is not None
            else None,
        )

    async def node(self, actor: Principal, environment_id: int, node_id: str) -> NodeDetail:
        """Return one node and its tasks; administrators only.

        ResourceNotFound for a malformed or unknown id, whichever role asks, before any
        administrator check would reveal it.
        """
        environment_id = await self._gate(actor, environment_id)
        environment = await self._hosts.environment(environment_id)
        self._canonical_node(node_id)
        require_administrator(actor)
        client = await self._hosts.client(environment_id)
        node = await swarm_read(
            self._inspector.node(environment_id, node_id), environment_id, self._poke
        )
        info = await swarm_read(client.system.info(), environment_id, self._poke)
        tasks = await swarm_read(
            client.swarm_tasks.list(filters={"node": [node_id]}), environment_id, self._poke
        )
        services = await swarm_read(client.swarm_services.list(), environment_id, self._poke)
        names = {s.id: s.spec.name for s in services}
        ordered = sorted(tasks, key=lambda t: t.version.index, reverse=True)
        shown = ordered[:MAX_NODE_TASKS]
        return NodeDetail(
            environment_id=environment_id,
            environment_name=environment.name,
            row=_node_row(node, info.swarm.node_id or None),
            version=node.version.index,
            architecture=node.description.platform.architecture,
            os=node.description.platform.os,
            cpus=format(node.description.nano_cpus / 1_000_000_000, "g"),
            memory_bytes=node.description.memory_bytes,
            labels=label_views(node.spec.labels, True),
            engine_labels=label_views(node.description.engine_labels, True),
            tasks=tuple(
                NodeTask(
                    t.id,
                    t.id[:12],
                    t.service_id,
                    names.get(t.service_id, t.service_id[:12])[:MAX_NAME],
                    t.slot,
                    t.status.state,
                    t.desired_state,
                )
                for t in shown
            ),
            tasks_more=len(ordered) - len(shown),
            can_change=True,
        )

    async def availability_impact(
        self, actor: Principal, environment_id: int, node_id: str, availability: str
    ) -> AvailabilityImpact:
        """Name the running tasks a change of availability moves; administrators only."""
        environment_id = await self._gate(actor, environment_id)
        environment = await self._hosts.environment(environment_id)
        self._canonical_node(node_id)
        require_administrator(actor)
        if availability not in AVAILABILITIES:
            raise ValidationFailed({"availability": "Choose active, pause or drain."})
        client = await self._hosts.client(environment_id)
        node = await swarm_read(
            self._inspector.node(environment_id, node_id), environment_id, self._poke
        )
        tasks = await swarm_read(
            client.swarm_tasks.list(filters={"node": [node_id]}), environment_id, self._poke
        )
        services = await swarm_read(client.swarm_services.list(), environment_id, self._poke)
        nodes = await swarm_read(client.swarm_nodes.list(), environment_id, self._poke)
        names = {s.id: s.spec.name for s in services}
        counts: dict[str, int] = {}
        for task in tasks:
            if task.status.state == "running" and task.desired_state == "running":
                counts[task.service_id] = counts.get(task.service_id, 0) + 1
        ordered = sorted(
            counts.items(), key=lambda item: (names.get(item[0], "").casefold(), item[0])
        )
        others = sum(
            1
            for n in nodes
            if n.id != node_id and n.spec.availability == "active" and n.status.state == "ready"
        )
        return AvailabilityImpact(
            environment_id=environment_id,
            environment_name=environment.name,
            node_id=node.id,
            short_id=node.id[:12],
            hostname=hostname_text(node.description.hostname) or node.id[:12],
            role=node.spec.role,
            current=node.spec.availability,
            requested=availability,
            version=node.version.index,
            services=tuple(
                ServiceTasks(sid, names.get(sid, sid[:12])[:MAX_NAME], count)
                for sid, count in ordered[:MAX_SERVICES_NAMED]
            ),
            services_more=max(len(ordered) - MAX_SERVICES_NAMED, 0),
            tasks_running=sum(counts.values()),
            other_active_nodes=others,
            stays_pending=availability != "active" and others == 0 and bool(counts),
        )

    async def role_impact(
        self, actor: Principal, environment_id: int, node_id: str, role: str
    ) -> RoleImpact:
        """Describe a promotion or demotion and the refusal it would earn; administrators only."""
        # swarm_nodes imports this module, so its helpers are imported where they are used.
        from app.services.swarm_nodes import ROLES, plan_role, role_lines

        environment_id = await self._gate(actor, environment_id)

        environment = await self._hosts.environment(environment_id)
        self._canonical_node(node_id)
        require_administrator(actor)
        if role not in ROLES:
            raise ValidationFailed({"role": "Choose manager or worker."})
        client = await self._hosts.client(environment_id)
        node = await swarm_read(
            self._inspector.node(environment_id, node_id), environment_id, self._poke
        )
        nodes = await swarm_read(client.swarm_nodes.list(), environment_id, self._poke)
        info = await swarm_read(client.system.info(), environment_id, self._poke)
        plan = plan_role(nodes, node_id, role, info.swarm.node_id or None)
        if plan is None:
            raise ResourceNotFound("not found")
        refusal = plan.refusal
        lines = role_lines(plan)
        return RoleImpact(
            environment_id=environment_id,
            environment_name=environment.name,
            node_id=node.id,
            short_id=node.id[:12],
            hostname=hostname_text(node.description.hostname) or node.id[:12],
            current=plan.role_before,
            requested=role,
            version=node.version.index,
            managers_before=plan.managers_before,
            managers_after=plan.managers_after,
            reachable_before=plan.reachable_before,
            reachable_after=plan.reachable_after,
            quorum_after=plan.quorum_after,
            fault_tolerance_before=plan.fault_tolerance_before,
            fault_tolerance_after=plan.fault_tolerance_after,
            lines=lines,
            refusal=refusal,
            refusal_text=None if refusal is None else NODE_REFUSALS[refusal][1],
        )

    async def labels_impact(
        self, actor: Principal, environment_id: int, node_id: str, form: Mapping[str, str]
    ) -> LabelsImpact:
        """Describe a label edit: each changed key and the services whose placement reads it."""
        from app.services.swarm_nodes import (
            diff_labels,
            labels_digest,
            labels_unfit,
            parse_labels,
            placement_readers,
        )

        environment_id = await self._gate(actor, environment_id)

        environment = await self._hosts.environment(environment_id)
        self._canonical_node(node_id)
        require_administrator(actor)
        labels = parse_labels(form)
        client = await self._hosts.client(environment_id)
        node = await swarm_read(
            self._inspector.node(environment_id, node_id), environment_id, self._poke
        )
        stored = node.spec.labels
        changes = diff_labels(stored, labels)
        readers: tuple[str, ...] = ()
        if changes:
            services = await swarm_read(client.swarm_services.list(), environment_id, self._poke)
            readers = placement_readers(services, [c.key for c in changes])
        named = readers[:MAX_LABEL_SERVICES_NAMED]
        lines = [
            f"{c.key}: {'unset' if c.before is None else c.before} → "
            f"{'removed' if c.after is None else c.after}"
            for c in changes
        ]
        if readers:
            more = len(readers) - len(named)
            names = ", ".join(named) + (f" and {more} more" if more else "")
            lines.append(
                f"Services whose placement reads these labels: {names}. Swarm reschedules their "
                "tasks if this node starts or stops matching."
            )
        refusal = "labels_truncated" if labels_unfit(stored) else None
        return LabelsImpact(
            environment_id=environment_id,
            environment_name=environment.name,
            node_id=node.id,
            short_id=node.id[:12],
            hostname=hostname_text(node.description.hostname) or node.id[:12],
            version=node.version.index,
            digest=labels_digest(stored),
            changes=changes,
            services=named,
            services_more=len(readers) - len(named),
            lines=tuple(lines),
            refusal=refusal,
            refusal_text=None if refusal is None else NODE_REFUSALS[refusal][1],
        )

    async def remove_node_impact(
        self, actor: Principal, environment_id: int, node_id: str
    ) -> RemoveImpact:
        """Describe removing a node and the precondition it fails, if any; administrators only."""
        environment_id = await self._gate(actor, environment_id)
        environment = await self._hosts.environment(environment_id)
        self._canonical_node(node_id)
        require_administrator(actor)
        client = await self._hosts.client(environment_id)
        node = await swarm_read(
            self._inspector.node(environment_id, node_id), environment_id, self._poke
        )
        tasks = await swarm_read(
            client.swarm_tasks.list(filters={"node": [node_id]}), environment_id, self._poke
        )
        hostname = hostname_text(node.description.hostname) or node.id[:12]
        refusal = None
        if node.spec.role == "manager":
            refusal = "node_is_manager"
        elif node.status.state != "down":
            refusal = "node_not_down"
        return RemoveImpact(
            environment_id=environment_id,
            environment_name=environment.name,
            node_id=node.id,
            short_id=node.id[:12],
            hostname=hostname,
            role=node.spec.role,
            state=node.status.state,
            availability=node.spec.availability,
            version=node.version.index,
            tasks=len(tasks),
            lines=(
                f"Removes {hostname} ({node.id[:12]}) from the swarm. "
                f"Its status is {node.status.state}. It can rejoin only with a join token from "
                f"the Docker command line. Tasks Docker still lists on it: {len(tasks)}.",
            ),
            refusal=refusal,
            refusal_text=None if refusal is None else NODE_REFUSALS[refusal][1],
        )

    async def task(self, actor: Principal, environment_id: int, task_id: str) -> TaskDetail:
        """Return one task; visible exactly when its service is (read access)."""
        environment_id = await self._gate(actor, environment_id)
        environment = await self._hosts.environment(environment_id)
        task = await swarm_read(
            self._inspector.task(environment_id, task_id), environment_id, self._poke
        )
        if not is_canonical_id("service", task.service_id):
            raise ResourceNotFound("not found")
        environment_id = await self._authoriser.require_access(
            actor, ResourceKey(environment_id, "service", task.service_id), "read"
        )
        service = await swarm_read(
            self._inspector.service(environment_id, task.service_id), environment_id, self._poke
        )
        client = await self._hosts.client(environment_id)
        nodes = await swarm_read(client.swarm_nodes.list(), environment_id, self._poke)
        info = await swarm_read(client.system.info(), environment_id, self._poke)
        hostnames = node_hostnames([n for n in nodes if n.id == task.node_id])
        linkable = await linkable_tasks(
            self._authoriser,
            actor,
            environment_id,
            client,
            link_candidates([task], info.swarm.node_id or None),
        )
        return TaskDetail(
            environment_id=environment_id,
            environment_name=environment.name,
            service_id=service.id,
            service_name=service.spec.name[:MAX_NAME],
            task=task_view(task, hostnames, linkable),
            can_view_node=actor.is_administrator,
        )

    async def _gate(self, actor: Principal, environment_id: int) -> EnvironmentPass:
        return await require_swarm(self._authoriser, self._hosts, actor, environment_id)

    async def _visible_count(
        self,
        actor: Principal,
        environment_id: int,
        kind: Literal["config", "secret"],
        client: EngineClient,
    ) -> int | None:
        try:
            if kind == "config":
                configs = await read_configs(client, environment_id, self._poke)
                refs = [ResourceRef(environment_id, kind, c.id, c.labels) for c in configs]
            else:
                secrets = await read_secrets(client, environment_id, self._poke)
                refs = [ResourceRef(environment_id, kind, s.id, s.labels) for s in secrets]
        except (EnvironmentUnavailable, ObjectTooLarge):
            return None
        if actor.is_administrator:
            return len(refs)
        return len(await self._authoriser.filter_visible(actor, refs))

    @staticmethod
    def _canonical_node(node_id: str) -> None:
        if SWARM_OBJECT_ID.fullmatch(node_id) is None:
            raise ResourceNotFound("not found")
