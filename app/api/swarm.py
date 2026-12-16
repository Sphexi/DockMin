"""JSON routes for Swarm services, nodes, configs and secrets, authenticated by bearer token."""

from collections.abc import Awaitable, Callable
from datetime import datetime
from http import HTTPStatus
from typing import Annotated, Any, Final

from fastapi import Depends, Path, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.api.containers import EnvironmentId, Token
from app.api.openapi_metadata import (
    BAD_CURSOR,
    CURSOR_TEXT,
    FORBIDDEN_NOT_ADMINISTRATOR,
    HOST_FAILURES,
    MAX_CURSOR,
    UNAUTHORIZED,
    ApiRouter,
    PageLimit,
    ReasonCode,
    Responses,
    Role,
    error_response,
    operation,
)
from app.api.refusals import BodyCappedRoute, Refusal, attempt, common_refusal
from app.auth.errors import ProductError, ResourceNotFound, ValidationFailed
from app.auth.principal import Principal
from app.services.containers import LabelView
from app.services.host_objects import DEFAULT_PAGE_SIZE
from app.services.object_inspector import SWARM_OBJECT_ID
from app.services.swarm import NodeRow, TaskView
from app.services.swarm_configs import (
    ConfigDetail,
    ObjectDetail,
    SecretDetail,
    SwarmObjectFilters,
    SwarmObjectRow,
)
from app.services.swarm_service_base import JOB_MODE_FILTERS
from app.services.swarm_service_queries import MAX_QUERY, MODE_FILTERS
from app.services.swarm_service_views import (
    NotReplicated,
    PortView,
    ServiceChangedSinceReview,
    ServiceDetail,
    ServiceFilters,
    ServiceGone,
    ServiceRefused,
    ServiceRow,
)
from app.wiring.providers.hosts import Swarm
from app.wiring.swarm import SwarmServices

MAX_COUNTER: Final = 2**63 - 1

router = ApiRouter(
    prefix="/api/v1/environments/{environment_id}/swarm",
    tags=["swarm"],
    route_class=BodyCappedRoute,
)


def _swarm_id(value: str) -> str:
    if SWARM_OBJECT_ID.fullmatch(value) is None:
        raise ResourceNotFound("not found")
    return value


def _service_id(service_id: Annotated[str, Path()]) -> str:
    return _swarm_id(service_id)


def _node_id(node_id: Annotated[str, Path()]) -> str:
    return _swarm_id(node_id)


def _object_id(object_id: Annotated[str, Path()]) -> str:
    return _swarm_id(object_id)


ServiceId = Annotated[str, Depends(_service_id)]
NodeId = Annotated[str, Depends(_node_id)]
ObjectId = Annotated[str, Depends(_object_id)]
Cursor = Annotated[str | None, Query(max_length=MAX_CURSOR, description=CURSOR_TEXT)]
NameQuery = Annotated[
    str | None,
    Query(max_length=MAX_QUERY, description="A case-insensitive substring of the name."),
]
StackQuery = Annotated[
    str | None,
    Query(max_length=MAX_QUERY, description="A stack name; matches case-insensitively."),
]


class ServicePortModel(BaseModel):
    """A port a service publishes."""

    target: int = Field(description="The port inside the container.")
    published: int | None = Field(description="The published port; null when none is set.")
    protocol: str = Field(description="The protocol, such as `tcp`.")
    mode: str = Field(description="`ingress` or `host`.")


class ServiceModel(BaseModel):
    """A service as listed."""

    id: str = Field(description="The 25-character service id.")
    name: str = Field(description="The service name.")
    mode: str = Field(
        description="`replicated`, `global`, `replicated-job`, `global-job` or `unknown` when the "
        "service names no mode."
    )
    replicas: int | None = Field(
        description="The replica count; null for a service that is not replicated."
    )
    running: int | None = Field(description="The number of running tasks; null when unreported.")
    desired: int | None = Field(description="The number of desired tasks; null when unreported.")
    image: str = Field(description="The image reference of the service.")
    stack: str | None = Field(
        description="The value of `com.docker.stack.namespace`, or null for a service outside a "
        "stack."
    )
    ports: list[ServicePortModel] = Field(description="The ports the service publishes.")
    updated_at: datetime | None = Field(description="The time of the last update, ISO 8601.")
    update_state: str | None = Field(
        description="The state of the last rolling update, such as `completed`, `updating` or "
        "`paused`; null when none has run."
    )
    can_write: bool = Field(description="Whether the user may change the service.")


class ServicePageModel(BaseModel):
    """One page of services; next_cursor is null on the last page."""

    items: list[ServiceModel] = Field(description="The services of the page, by name.")
    next_cursor: str | None = Field(
        description="The cursor of the next page; null on the last page."
    )


class NetworkUseModel(BaseModel):
    """A network a service joins."""

    target: str = Field(description="The network id.")
    name: str | None = Field(description="The network name; null when the user may not see it.")
    aliases: list[str] = Field(description="The service's aliases on the network.")


class ServiceMountModel(BaseModel):
    """A mount of a service."""

    type: str = Field(description="The mount type.")
    source: str | None = Field(
        description="The volume name for a volume mount; the host path of a bind mount for "
        "administrators only; otherwise null."
    )
    target: str = Field(description="The path inside the container.")
    read_only: bool = Field(description="Whether the mount is read-only.")


class ServiceFileModel(BaseModel):
    """A config or secret a service exposes in its containers."""

    id: str = Field(description="The id of the config or secret.")
    name: str = Field(description="The name of the config or secret.")
    target: str = Field(description="The file name inside the container.")


class UpdateStatusModel(BaseModel):
    """A rolling update's progress; the Docker status message is not returned."""

    state: str = Field(description="The update state, such as `completed` or `updating`.")
    started_at: datetime | None = Field(description="When the update started, ISO 8601.")
    completed_at: datetime | None = Field(description="When the update ended, ISO 8601.")


class ServiceDetailModel(ServiceModel):
    """A service with its configuration; environment variables are listed by name only."""

    version: int = Field(description="The service version; scale and force update name it.")
    created_at: datetime | None = Field(description="The creation time, ISO 8601.")
    completed: int | None = Field(
        description="The number of completed tasks of a job; null for any other service."
    )
    digest_pinned: bool = Field(description="Whether the image reference names a digest.")
    labels: dict[str, str] = Field(
        description="The service labels; values the caller may not see are redacted. Standard "
        "users receive secret-named values and embedded secrets redacted."
    )
    env_names: list[str] = Field(
        description="The names of the environment variables. Values are never returned."
    )
    constraints: list[str] = Field(description="The placement constraints.")
    preferences: list[str] = Field(description="The placement preferences, as `spread=<label>`.")
    max_replicas_per_node: int | None = Field(
        description="The limit of replicas on one node; null when unlimited."
    )
    networks: list[NetworkUseModel] = Field(description="The networks the service joins.")
    mounts: list[ServiceMountModel] = Field(description="The service's mounts.")
    configs: list[ServiceFileModel] = Field(description="The configs the service uses.")
    secrets: list[ServiceFileModel] = Field(description="The secrets the service uses.")
    update_status: UpdateStatusModel | None = Field(
        description="The last rolling update; null when none has run."
    )
    previous_image: str | None = Field(
        description="The image of the previous configuration; null when there is none."
    )
    force_counter: int = Field(description="The service's force-update counter.")
    can_scale: bool = Field(
        description="Whether the user may change the service and it is replicated."
    )
    can_roll_back: bool = Field(
        description="Whether the user may change the service and it has a previous configuration."
    )


class TaskModel(BaseModel):
    """A task of a service; the Docker status text is not returned."""

    id: str = Field(description="The 25-character task id.")
    slot: int | None = Field(description="The slot of a replicated service; null otherwise.")
    node_hostname: str | None = Field(
        description="The hostname of the node the task runs on; null while unassigned."
    )
    state: str = Field(description="The task state, such as `running`, `failed` or `pending`.")
    desired_state: str = Field(description="The state Swarm wants the task to reach.")
    exit_code: int | None = Field(
        description="The container's exit code; null until the task has ended."
    )
    created_at: datetime | None = Field(description="The creation time, ISO 8601.")
    container_id: str | None = Field(
        description="The full container id, only for a task that ran on the connected manager "
        "and whose container the user may read; otherwise null."
    )


class TaskPageModel(BaseModel):
    """One page of a service's tasks, newest first; next_cursor is null on the last page."""

    items: list[TaskModel] = Field(
        description="The tasks of the page, by version index descending, then id."
    )
    next_cursor: str | None = Field(
        description="The cursor of the next page; null on the last page."
    )
    truncated: bool = Field(
        description="True when the service has more tasks than the 500 the route reads; the "
        "oldest are not listed."
    )


class ServiceScaleRequest(BaseModel):
    """A replica count, bound to the service version and count the caller read."""

    model_config = ConfigDict(extra="forbid")

    replicas: StrictInt = Field(
        ge=-MAX_COUNTER,
        le=MAX_COUNTER,
        description="The new replica count; 0 to 1000 for administrators, 0 to 100 for others.",
    )
    expected_version: StrictInt = Field(
        ge=0, le=MAX_COUNTER, description="The service `version` when it was read."
    )
    expected_replicas: StrictInt = Field(
        ge=0, le=MAX_COUNTER, description="The service `replicas` when it was read."
    )


class ServiceForceUpdateRequest(BaseModel):
    """The service version the caller read."""

    model_config = ConfigDict(extra="forbid")

    expected_version: StrictInt = Field(
        ge=0, le=MAX_COUNTER, description="The service `version` when it was read."
    )


class ServiceScaledModel(BaseModel):
    """What a scale did."""

    name: str = Field(description="The service name.")
    replicas_before: int = Field(description="The replica count before.")
    replicas_after: int = Field(description="The replica count after.")
    unchanged: bool = Field(description="True when the service already had the requested count.")


class ServiceForceUpdatedModel(BaseModel):
    """What a force update did."""

    name: str = Field(description="The service name.")
    tasks_running: int = Field(description="The tasks that were running and are replaced.")


class NodeModel(BaseModel):
    """A node as listed."""

    id: str = Field(description="The 25-character node id.")
    hostname: str = Field(description="The node's hostname.")
    role: str = Field(description="`manager` or `worker`.")
    availability: str = Field(description="`active`, `pause` or `drain`.")
    state: str = Field(description="The node status, such as `ready` or `down`.")
    manager_reachability: str | None = Field(
        description="`reachable` or `unreachable` for a manager; null for a worker."
    )
    is_this_manager: bool = Field(
        description="True for the manager the environment connects through."
    )
    engine_version: str = Field(description="The Docker Engine version of the node.")


class NodePageModel(BaseModel):
    """One page of nodes; next_cursor is null on the last page."""

    items: list[NodeModel] = Field(
        description="The nodes of the page, by hostname (case-insensitive) then id."
    )
    next_cursor: str | None = Field(
        description="The cursor of the next page; null on the last page."
    )


class NodeDetailModel(NodeModel):
    """A node with its platform, resources and labels."""

    version: int = Field(description="The node version.")
    labels: dict[str, str] = Field(description="The node labels.")
    architecture: str = Field(description="The CPU architecture.")
    os: str = Field(description="The operating system.")
    cpus: float = Field(description="The number of CPUs.")
    memory_bytes: int = Field(description="The memory in bytes.")


class ObjectModel(BaseModel):
    """A config or secret as listed."""

    id: str = Field(description="The 25-character id.")
    name: str = Field(description="The name.")
    stack: str | None = Field(
        description="The value of `com.docker.stack.namespace`, or null outside a stack."
    )
    created_at: datetime | None = Field(description="The creation time, ISO 8601.")
    updated_at: datetime | None = Field(description="The time of the last update, ISO 8601.")


class ObjectPageModel(BaseModel):
    """One page of configs or secrets; next_cursor is null on the last page."""

    items: list[ObjectModel] = Field(description="The objects of the page, by name.")
    next_cursor: str | None = Field(
        description="The cursor of the next page; null on the last page."
    )


class ObjectServiceModel(BaseModel):
    """A service that uses a config or secret, listed only when the user may see it."""

    id: str = Field(description="The service id.")
    name: str = Field(description="The service name.")
    mode: str = Field(description="The service mode.")


class ObjectDetailFields(ObjectModel):
    """What the detail of a config and of a secret have in common."""

    version: int = Field(
        description="The object version; a label edit names it. It changes when the labels do."
    )
    labels: dict[str, str] = Field(
        description="The labels; values the caller may not see are redacted."
    )
    labels_truncated: bool = Field(description="True when labels were dropped to fit a budget.")
    services: list[ObjectServiceModel] = Field(
        description="The services that use the object and that the user may see."
    )
    services_more: int = Field(
        description="The visible services over the display bound that are not listed."
    )
    services_hidden: int = Field(description="The services that use it and the user may not see.")


class ConfigDetailModel(ObjectDetailFields):
    """A config. Its content is never returned."""

    templated: bool = Field(description="Whether the config is a Go template.")
    size: int = Field(description="The size of the content in bytes.")


class SecretDetailModel(ObjectDetailFields):
    """A secret. It carries no value, size or hash."""

    has_driver: bool = Field(description="Whether an external secret driver provides the value.")


def _labels(labels: tuple[LabelView, ...]) -> dict[str, str]:
    return {label.key: label.value for label in labels}


def _port(port: PortView) -> ServicePortModel:
    return ServicePortModel(
        target=port.target, published=port.published, protocol=port.protocol, mode=port.mode
    )


def _service(row: ServiceRow) -> ServiceModel:
    return ServiceModel(
        id=row.id,
        name=row.name,
        mode=row.mode_type,
        replicas=row.replicas,
        running=row.running,
        desired=row.desired,
        image=row.image,
        stack=row.stack,
        ports=[_port(port) for port in row.ports],
        updated_at=row.updated_at,
        update_state=row.update_state,
        can_write=row.can_write,
    )


def _service_detail(detail: ServiceDetail) -> ServiceDetailModel:
    status = detail.update_status
    return ServiceDetailModel(
        id=detail.id,
        name=detail.name,
        mode=detail.mode_type,
        replicas=detail.replicas,
        running=detail.running,
        desired=detail.desired,
        completed=detail.completed,
        image=detail.image,
        stack=detail.stack,
        ports=[_port(port) for port in detail.ports],
        updated_at=detail.updated_at,
        update_state=None if status is None else status.state,
        can_write=detail.can_write,
        version=detail.version,
        created_at=detail.created_at,
        digest_pinned=detail.digest_pinned,
        labels=_labels(detail.labels),
        env_names=[variable.key for variable in detail.env],
        constraints=list(detail.constraints),
        preferences=list(detail.preferences),
        max_replicas_per_node=detail.max_replicas_per_node,
        networks=[
            NetworkUseModel(target=use.target, name=use.name, aliases=list(use.aliases))
            for use in detail.networks
        ],
        mounts=[
            ServiceMountModel(
                type=mount.type,
                source=mount.source,
                target=mount.target,
                read_only=mount.read_only,
            )
            for mount in detail.mounts
        ],
        configs=[
            ServiceFileModel(id=file.object_id, name=file.name, target=file.target)
            for file in detail.configs
        ],
        secrets=[
            ServiceFileModel(id=file.object_id, name=file.name, target=file.target)
            for file in detail.secrets
        ],
        update_status=None
        if status is None
        else UpdateStatusModel(
            state=status.state, started_at=status.started_at, completed_at=status.completed_at
        ),
        previous_image=detail.previous_image,
        force_counter=detail.force_counter,
        can_scale=detail.can_scale,
        can_roll_back=detail.can_roll_back,
    )


def _task(task: TaskView) -> TaskModel:
    return TaskModel(
        id=task.id,
        slot=task.slot,
        node_hostname=task.node_hostname,
        state=task.state,
        desired_state=task.desired_state,
        exit_code=task.exit_code,
        created_at=task.created_at,
        container_id=task.container_id if task.container_link else None,
    )


def _node(row: NodeRow) -> NodeModel:
    return NodeModel(
        id=row.id,
        hostname=row.hostname,
        role=row.role,
        availability=row.availability,
        state=row.state,
        manager_reachability=row.reachability,
        is_this_manager=row.is_this_manager,
        engine_version=row.engine_version,
    )


def _object(row: SwarmObjectRow) -> ObjectModel:
    return ObjectModel(
        id=row.id,
        name=row.name,
        stack=row.stack,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _object_fields(detail: ObjectDetail) -> dict[str, Any]:
    fields = ObjectDetailFields(
        id=detail.id,
        name=detail.name,
        stack=detail.stack,
        created_at=detail.created_at,
        updated_at=detail.updated_at,
        version=detail.version,
        labels=_labels(detail.labels),
        labels_truncated=detail.labels_truncated,
        services=[
            ObjectServiceModel(id=user.id, name=user.name, mode=user.state)
            for user in detail.services
        ],
        services_more=detail.services_more,
        services_hidden=detail.services_hidden,
    )
    return fields.model_dump()


async def _refusal(
    error: ProductError, swarm: SwarmServices, principal: Principal
) -> Refusal | None:
    match error:
        case ServiceChangedSinceReview():
            return (
                HTTPStatus.CONFLICT,
                str(error),
                {"reason": ReasonCode.CHANGED_SINCE_REVIEW.value},
            )
        case NotReplicated():
            return HTTPStatus.CONFLICT, str(error), {"reason": ReasonCode.NOT_REPLICATED.value}
        case ServiceGone():
            return HTTPStatus.NOT_FOUND, HTTPStatus.NOT_FOUND.phrase, {}
        case ServiceRefused():
            return (
                HTTPStatus.BAD_GATEWAY,
                str(error),
                {"reason": ReasonCode.ENGINE_REJECTED.value},
            )
        case _:
            return common_refusal(
                error, lambda busy: swarm.service_actions.describe_busy(busy, principal)
            )


async def _write_refusal(
    error: ProductError, swarm: SwarmServices, principal: Principal
) -> Refusal | None:
    refusal = await _refusal(error, swarm, principal)
    if refusal is None and isinstance(error, ValidationFailed):
        fields = [{"loc": ["body", name], "msg": text} for name, text in error.fields.items()]
        return (
            HTTPStatus.BAD_REQUEST,
            HTTPStatus.BAD_REQUEST.phrase,
            {"reason": ReasonCode.INVALID.value, "fields": fields},
        )
    return refusal


async def _read[T](
    call: Callable[[], Awaitable[T]], swarm: SwarmServices, principal: Principal
) -> T | JSONResponse:
    async def refuse(error: ProductError) -> Refusal | None:
        return await _refusal(error, swarm, principal)

    return await attempt(call, refuse)


async def _write[T](
    call: Callable[[], Awaitable[T]], swarm: SwarmServices, principal: Principal
) -> T | JSONResponse:
    async def refuse(error: ProductError) -> Refusal | None:
        return await _write_refusal(error, swarm, principal)

    return await attempt(call, refuse)


_NOT_FOUND = error_response(
    "The environment is not visible to the user or is not a Swarm manager, the id is not a "
    "Swarm id, or the object is not visible to the user"
)
_UNREAD = error_response("The host is unavailable or its list is too large to read", *HOST_FAILURES)
_DETAIL_RESPONSES: Final[Responses] = {
    401: UNAUTHORIZED,
    404: _NOT_FOUND,
    422: error_response("A parameter outside its bounds"),
    503: _UNREAD,
}
_LIST_RESPONSES: Final[Responses] = {**_DETAIL_RESPONSES, 400: BAD_CURSOR}
_NODE_RESPONSES: Final[Responses] = {
    **_DETAIL_RESPONSES,
    403: FORBIDDEN_NOT_ADMINISTRATOR,
}
_NODE_LIST_RESPONSES: Final[Responses] = {**_NODE_RESPONSES, 400: BAD_CURSOR}
_SERVICE_LIST_RESPONSES: Final[Responses] = {
    **_DETAIL_RESPONSES,
    400: error_response("An invalid `cursor` or `mode`"),
}


def _write_responses(*conflict: ReasonCode, refused: str | None = None) -> Responses:
    declared: Responses = {
        401: UNAUTHORIZED,
        403: error_response(
            "The user may read the service but not change it, or a standard user writes in a "
            "local socket environment"
        ),
        404: _NOT_FOUND,
        409: error_response(
            "A conflict: the object is busy, the service changed since it was read, or the "
            "service is, or cannot yet be told from, the one dockmin runs as",
            *conflict,
            ReasonCode.CHANGED_SINCE_REVIEW,
            ReasonCode.OBJECT_BUSY,
            ReasonCode.SELF_IDENTITY_INCOMPLETE,
            ReasonCode.SELF_PROTECTED,
        ),
        422: error_response("A parameter or body outside its bounds or an unknown field"),
        502: error_response("Docker refused the change", ReasonCode.ENGINE_REJECTED),
        503: _UNREAD,
    }
    if refused is not None:
        declared[400] = error_response(refused, ReasonCode.INVALID)
    return declared


_SCALE_RESPONSES: Final = _write_responses(
    ReasonCode.NOT_REPLICATED, refused="A replica count outside the user's range"
)
_FORCE_RESPONSES: Final = _write_responses()


@router.get(
    "/services",
    response_model=ServicePageModel,
    **operation(
        Role.ANY_USER,
        "List Swarm services",
        "Return a page of the services of a Swarm environment the token's user may see, read "
        "live from the manager and ordered by name.",
    ),
    responses=_SERVICE_LIST_RESPONSES,
)
async def list_services(
    principal: Token,
    environment_id: EnvironmentId,
    swarm: Swarm,
    limit: PageLimit = DEFAULT_PAGE_SIZE,
    cursor: Cursor = None,
    q: NameQuery = None,
    mode: Annotated[
        str | None,
        Query(
            max_length=16,
            description="One of "
            f"{', '.join(f'`{value}`' for value in (*MODE_FILTERS, *JOB_MODE_FILTERS))}; `job` "
            "matches both job modes.",
        ),
    ] = None,
    stack: StackQuery = None,
) -> ServicePageModel | JSONResponse:
    async def read() -> ServicePageModel:
        page = await swarm.services.page(
            principal,
            environment_id,
            ServiceFilters(q, mode, stack),
            limit=limit,
            cursor=cursor,
        )
        return ServicePageModel(
            items=[_service(row) for row in page.page.items], next_cursor=page.page.next_cursor
        )

    return await _read(read, swarm, principal)


@router.get(
    "/services/{service_id}",
    response_model=ServiceDetailModel,
    **operation(
        Role.ANY_USER,
        "Get a Swarm service",
        "Return one service the user may see. Environment variables are listed by name, never "
        "by value, and the Docker status message of an update is not returned.",
    ),
    responses=_DETAIL_RESPONSES,
)
async def get_service(
    principal: Token, environment_id: EnvironmentId, service_id: ServiceId, swarm: Swarm
) -> ServiceDetailModel | JSONResponse:
    async def read() -> ServiceDetailModel:
        return _service_detail(await swarm.services.detail(principal, environment_id, service_id))

    return await _read(read, swarm, principal)


@router.get(
    "/services/{service_id}/tasks",
    response_model=TaskPageModel,
    **operation(
        Role.ANY_USER,
        "List the tasks of a Swarm service",
        "Return a page of the service's tasks, newest first by version index. The route reads "
        "at most 500 tasks. Docker's status messages and errors are not returned.",
    ),
    responses=_LIST_RESPONSES,
)
async def list_tasks(
    principal: Token,
    environment_id: EnvironmentId,
    service_id: ServiceId,
    swarm: Swarm,
    limit: PageLimit = DEFAULT_PAGE_SIZE,
    cursor: Cursor = None,
) -> TaskPageModel | JSONResponse:
    async def read() -> TaskPageModel:
        page = await swarm.services.tasks_page(
            principal, environment_id, service_id, limit=limit, cursor=cursor
        )
        return TaskPageModel(
            items=[_task(task) for task in page.items],
            next_cursor=page.next_cursor,
            truncated=page.truncated,
        )

    return await _read(read, swarm, principal)


@router.post(
    "/services/{service_id}/scale",
    response_model=ServiceScaledModel,
    **operation(
        Role.ANY_USER,
        "Scale a Swarm service",
        "Set the replica count of a replicated service. The request names the `version` and "
        "`replicas` read from the service; a service that has changed since is refused. A "
        "count the service already has changes nothing and answers `unchanged`.",
    ),
    responses=_SCALE_RESPONSES,
)
async def scale_service(
    principal: Token,
    environment_id: EnvironmentId,
    service_id: ServiceId,
    body: ServiceScaleRequest,
    swarm: Swarm,
) -> ServiceScaledModel | JSONResponse:
    async def run() -> ServiceScaledModel:
        outcome = await swarm.service_actions.scale(
            principal,
            environment_id,
            service_id,
            replicas=body.replicas,
            expected_version=body.expected_version,
            expected_replicas=body.expected_replicas,
        )
        return ServiceScaledModel(
            name=outcome.name,
            replicas_before=outcome.replicas_before,
            replicas_after=outcome.replicas_after,
            unchanged=outcome.replicas_before == outcome.replicas_after,
        )

    return await _write(run, swarm, principal)


@router.post(
    "/services/{service_id}/force-update",
    response_model=ServiceForceUpdatedModel,
    **operation(
        Role.ANY_USER,
        "Force a Swarm service update",
        "Replace every running task of the service without changing its configuration. The "
        "request names the `version` read from the service; a service that has changed since "
        "is refused. The answer comes when Docker has accepted the update, not when the tasks "
        "have converged.",
    ),
    responses=_FORCE_RESPONSES,
)
async def force_update_service(
    principal: Token,
    environment_id: EnvironmentId,
    service_id: ServiceId,
    body: ServiceForceUpdateRequest,
    swarm: Swarm,
) -> ServiceForceUpdatedModel | JSONResponse:
    async def run() -> ServiceForceUpdatedModel:
        outcome = await swarm.service_actions.force_update(
            principal, environment_id, service_id, expected_version=body.expected_version
        )
        return ServiceForceUpdatedModel(name=outcome.name, tasks_running=outcome.tasks_running)

    return await _write(run, swarm, principal)


@router.get(
    "/nodes",
    response_model=NodePageModel,
    **operation(
        Role.ADMINISTRATOR,
        "List Swarm nodes",
        "Return a page of the nodes of a Swarm environment, ordered by hostname "
        "(case-insensitive) then id. No other role may read nodes.",
    ),
    responses=_NODE_LIST_RESPONSES,
)
async def list_nodes(
    principal: Token,
    environment_id: EnvironmentId,
    swarm: Swarm,
    limit: PageLimit = DEFAULT_PAGE_SIZE,
    cursor: Cursor = None,
) -> NodePageModel | JSONResponse:
    async def read() -> NodePageModel:
        page = await swarm.queries.nodes_page(principal, environment_id, limit=limit, cursor=cursor)
        return NodePageModel(items=[_node(row) for row in page.rows], next_cursor=page.next_cursor)

    return await _read(read, swarm, principal)


@router.get(
    "/nodes/{node_id}",
    response_model=NodeDetailModel,
    **operation(
        Role.ADMINISTRATOR,
        "Get a Swarm node",
        "Return one node with its platform, resources and labels. The node's tasks, address and "
        "TLS material are not returned.",
    ),
    responses=_NODE_RESPONSES,
)
async def get_node(
    principal: Token, environment_id: EnvironmentId, node_id: NodeId, swarm: Swarm
) -> NodeDetailModel | JSONResponse:
    async def read() -> NodeDetailModel:
        detail = await swarm.queries.node(principal, environment_id, node_id)
        return NodeDetailModel(
            **_node(detail.row).model_dump(),
            version=detail.version,
            labels=_labels(detail.labels),
            architecture=detail.architecture,
            os=detail.os,
            cpus=float(detail.cpus),
            memory_bytes=detail.memory_bytes,
        )

    return await _read(read, swarm, principal)


@router.get(
    "/configs",
    response_model=ObjectPageModel,
    **operation(
        Role.ANY_USER,
        "List Swarm configs",
        "Return a page of the configs of a Swarm environment the token's user may see, ordered "
        "by name.",
    ),
    responses=_LIST_RESPONSES,
)
async def list_configs(
    principal: Token,
    environment_id: EnvironmentId,
    swarm: Swarm,
    limit: PageLimit = DEFAULT_PAGE_SIZE,
    cursor: Cursor = None,
    q: NameQuery = None,
    stack: StackQuery = None,
) -> ObjectPageModel | JSONResponse:
    async def read() -> ObjectPageModel:
        page = await swarm.configs.page(
            principal, environment_id, SwarmObjectFilters(q, stack), limit=limit, cursor=cursor
        )
        return ObjectPageModel(
            items=[_object(row) for row in page.page.items], next_cursor=page.page.next_cursor
        )

    return await _read(read, swarm, principal)


@router.get(
    "/configs/{object_id}",
    response_model=ConfigDetailModel,
    **operation(
        Role.ANY_USER,
        "Get a Swarm config",
        "Return one config the user may see. Its content is not returned; `size` and "
        "`templated` describe it.",
    ),
    responses=_DETAIL_RESPONSES,
)
async def get_config(
    principal: Token, environment_id: EnvironmentId, object_id: ObjectId, swarm: Swarm
) -> ConfigDetailModel | JSONResponse:
    async def read() -> ConfigDetailModel:
        detail: ConfigDetail = await swarm.configs.detail(principal, environment_id, object_id)
        return ConfigDetailModel(
            **_object_fields(detail), templated=detail.templated, size=detail.content.size
        )

    return await _read(read, swarm, principal)


@router.get(
    "/secrets",
    response_model=ObjectPageModel,
    **operation(
        Role.ANY_USER,
        "List Swarm secrets",
        "Return a page of the secrets of a Swarm environment the token's user may see, ordered "
        "by name. No secret value, size or hash is returned.",
    ),
    responses=_LIST_RESPONSES,
)
async def list_secrets(
    principal: Token,
    environment_id: EnvironmentId,
    swarm: Swarm,
    limit: PageLimit = DEFAULT_PAGE_SIZE,
    cursor: Cursor = None,
    q: NameQuery = None,
    stack: StackQuery = None,
) -> ObjectPageModel | JSONResponse:
    async def read() -> ObjectPageModel:
        page = await swarm.secrets.page(
            principal, environment_id, SwarmObjectFilters(q, stack), limit=limit, cursor=cursor
        )
        return ObjectPageModel(
            items=[_object(row) for row in page.page.items], next_cursor=page.page.next_cursor
        )

    return await _read(read, swarm, principal)


@router.get(
    "/secrets/{object_id}",
    response_model=SecretDetailModel,
    **operation(
        Role.ANY_USER,
        "Get a Swarm secret",
        "Return one secret the user may see. No value, size or hash is returned.",
    ),
    responses=_DETAIL_RESPONSES,
)
async def get_secret(
    principal: Token, environment_id: EnvironmentId, object_id: ObjectId, swarm: Swarm
) -> SecretDetailModel | JSONResponse:
    async def read() -> SecretDetailModel:
        detail: SecretDetail = await swarm.secrets.detail(principal, environment_id, object_id)
        return SecretDetailModel(**_object_fields(detail), has_driver=detail.has_driver)

    return await _read(read, swarm, principal)
