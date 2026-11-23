"""JSON routes for environments, authenticated by bearer token only."""

from typing import Annotated, Any

from fastapi import Depends, HTTPException, Path, Query
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field

from app.api.openapi_metadata import (
    BAD_CURSOR,
    CURSOR_TEXT,
    LIMIT_TEXT,
    MAX_CURSOR,
    UNAUTHORIZED,
    ApiRouter,
    Role,
    error_response,
    operation,
)
from app.auth.dependencies import require_token_user
from app.auth.errors import ValidationFailed
from app.auth.principal import Principal
from app.db.repositories.pagination import MAX_PAGE_SIZE, InvalidCursorError
from app.services.assembly import Environments
from app.services.environments import (
    DEFAULT_PAGE_SIZE,
    DashboardFilters,
    EnvironmentSummary,
)

router = ApiRouter(prefix="/api/v1/environments", tags=["environments"])

MAX_QUERY_TEXT = 64
MAX_ID = 2**63 - 1
MAX_TAG_PARAMS = 10
UNGROUPED = "none"

Token = Annotated[Principal, Depends(require_token_user)]
ObjectId = Annotated[int, Path(ge=1, le=MAX_ID)]


class TagModel(BaseModel):
    """A tag on an environment."""

    id: int = Field(description="The tag id.")
    name: str = Field(description="The tag name.")


class GroupModel(BaseModel):
    """The group an environment is in."""

    id: int = Field(description="The group id.")
    name: str = Field(description="The group name.")


class ConnectionModel(BaseModel):
    """Where an environment is; present for administrators only."""

    kind: str = Field(description="`unix_socket` or `tcp_tls`.")
    endpoint: str = Field(description="The socket path or the host and port.")
    is_local: bool = Field(description="Whether the environment is the local socket.")


class CountsModel(BaseModel):
    """Object counts of a host, which include objects outside a caller's own grants."""

    container_count: int | None = Field(description="Containers in any state; null when unknown.")
    container_running_count: int | None = Field(description="Running containers.")
    container_stopped_count: int | None = Field(description="Stopped containers.")
    container_paused_count: int | None = Field(description="Paused containers.")
    container_unhealthy_count: int | None = Field(
        description="Unhealthy containers; null when the read failed or took over 4 seconds."
    )
    image_count: int | None = Field(description="Images.")
    volume_count: int | None = Field(description="Volumes.")
    network_count: int | None = Field(description="Networks.")
    stack_count: int | None = Field(
        description="Distinct Compose project names and, on a Swarm manager, Swarm stack "
        "namespaces."
    )
    service_count: int | None = Field(description="Swarm services; set for Swarm managers only.")
    swarm_node_count: int | None = Field(description="Swarm nodes; set for Swarm managers only.")


class SnapshotModel(BaseModel):
    """The cached counts and how fresh they are; present for administrators only."""

    captured_at: str | None = Field(description="The time of the latest check.")
    stale: bool = Field(
        description="True when the latest check is more than three times the refresh interval old."
    )
    error: str | None = Field(description="The failure message of the last refresh, if it failed.")
    counts: CountsModel | None = Field(
        description="The object counts; null when the last refresh failed."
    )


class EnvironmentModel(BaseModel):
    """An environment. No TLS material or metadata is ever part of this model."""

    id: int = Field(description="The environment id.")
    name: str = Field(description="The environment name.")
    type: str | None = Field(description="`standalone` or `swarm`; null while unknown.")
    status: str = Field(
        description="`unknown`, `reachable`, `unreachable` or `version_unsupported`."
    )
    failed_stage: str | None = Field(
        description="`dns`, `tcp`, `socket`, `tls_handshake`, `certificate` or `engine`; null for "
        "a standard user."
    )
    status_message: str | None = Field(description="The status message; null for a standard user.")
    last_checked_at: str | None = Field(
        description="UTC, `YYYY-MM-DDTHH:MM:SSZ`; the latest test or refresh, whatever the result."
    )
    last_contacted_at: str | None = Field(
        description="UTC, `YYYY-MM-DDTHH:MM:SSZ`; the latest success, kept when later checks fail."
    )
    engine_version: str | None = Field(description="The Docker Engine version last observed.")
    api_version: str | None = Field(description="The Engine API version last observed.")
    swarm_state: str | None = Field(
        description="`inactive`, `pending`, `active`, `error` or `locked`."
    )
    swarm_control_available: bool | None = Field(
        description="Whether the node is a manager that can control the cluster."
    )
    group: GroupModel | None = Field(description="The group the environment is in.")
    tags: list[TagModel] = Field(description="The tags of the environment.")
    connection: ConnectionModel | None = Field(
        description="Where the environment is; null for a standard user."
    )
    snapshot: SnapshotModel | None = Field(
        description="The cached counts; null for a standard user."
    )


class EnvironmentDetailModel(EnvironmentModel):
    """An environment with the fields only its own resource carries."""

    compose_cli_version: str | None = Field(
        description="The Docker Compose version recorded on the dockmin server; null while none "
        "has been read."
    )
    created_at: str | None = Field(description="UTC timestamp; null for a standard user.")


class EnvironmentPageModel(BaseModel):
    """One page of environments; next_cursor is null on the last page."""

    items: list[EnvironmentModel] = Field(description="The environments of the page, by name.")
    next_cursor: str | None = Field(
        description="The cursor of the next page; null on the last page."
    )


def _fields_of(summary: EnvironmentSummary) -> dict[str, Any]:
    connection = summary.connection
    snapshot = summary.snapshot
    return {
        "id": summary.id,
        "name": summary.name,
        "type": summary.type,
        "status": summary.status,
        "failed_stage": summary.failed_stage,
        "status_message": summary.status_message,
        "last_checked_at": summary.last_checked_at,
        "last_contacted_at": summary.last_contacted_at,
        "engine_version": summary.engine_version,
        "api_version": summary.api_version,
        "swarm_state": summary.swarm_state,
        "swarm_control_available": summary.swarm_control_available,
        "group": (
            None
            if summary.group is None
            else GroupModel(id=summary.group.id, name=summary.group.name)
        ),
        "tags": [TagModel(id=tag.id, name=tag.name) for tag in summary.tags],
        "connection": (
            None
            if connection is None
            else ConnectionModel(
                kind=connection.kind, endpoint=connection.endpoint, is_local=connection.is_local
            )
        ),
        "snapshot": (
            None
            if snapshot is None
            else SnapshotModel(
                captured_at=snapshot.captured_at,
                stale=snapshot.stale,
                error=snapshot.error,
                counts=None
                if snapshot.counts is None
                else CountsModel(
                    container_count=snapshot.counts.container_count,
                    container_running_count=snapshot.counts.container_running_count,
                    container_stopped_count=snapshot.counts.container_stopped_count,
                    container_paused_count=snapshot.counts.container_paused_count,
                    container_unhealthy_count=snapshot.counts.container_unhealthy_count,
                    image_count=snapshot.counts.image_count,
                    volume_count=snapshot.counts.volume_count,
                    network_count=snapshot.counts.network_count,
                    stack_count=snapshot.counts.stack_count,
                    service_count=snapshot.counts.service_count,
                    swarm_node_count=snapshot.counts.swarm_node_count,
                ),
            )
        ),
    }


def _unprocessable(error: ValidationFailed) -> RequestValidationError:
    return RequestValidationError(
        [
            {"loc": ("query", name), "msg": message, "type": "value_error"}
            for name, message in error.fields.items()
        ]
    )


@router.get(
    "",
    response_model=EnvironmentPageModel,
    **operation(
        Role.ANY_USER,
        "List environments",
        "Return a page of the environments the token's user may see, ordered by name then id. "
        "A standard user receives no `failed_stage`, `status_message`, `connection`, `snapshot` "
        "or `created_at`.",
    ),
    responses={
        400: BAD_CURSOR,
        401: UNAUTHORIZED,
        422: error_response("A parameter outside its bounds or an unknown filter value"),
    },
)
async def list_environments(
    principal: Token,
    services: Environments,
    limit: Annotated[
        int, Query(ge=1, le=MAX_PAGE_SIZE, description=LIMIT_TEXT)
    ] = DEFAULT_PAGE_SIZE,
    cursor: Annotated[str | None, Query(max_length=MAX_CURSOR, description=CURSOR_TEXT)] = None,
    q: Annotated[
        str | None, Query(max_length=MAX_QUERY_TEXT, description="A name substring.")
    ] = None,
    group: Annotated[
        str | None, Query(max_length=20, description="A group id, or `none` for no group.")
    ] = None,
    status: Annotated[
        str | None,
        Query(
            max_length=32,
            description="`unknown`, `reachable`, `unreachable` or `version_unsupported`.",
        ),
    ] = None,
    tag: Annotated[
        list[Annotated[int, Field(ge=1, le=MAX_ID)]] | None,
        Query(
            max_length=MAX_TAG_PARAMS,
            description=f"A tag id; repeat up to {MAX_TAG_PARAMS} times. An environment must "
            "have every tag.",
        ),
    ] = None,
) -> EnvironmentPageModel:
    group_id: int | None = None
    if group is not None and group != UNGROUPED:
        if not (group.isascii() and group.isdigit() and 1 <= int(group[:20]) <= MAX_ID):
            raise RequestValidationError(
                [
                    {
                        "loc": ("query", "group"),
                        "msg": "Use a group id or 'none'.",
                        "type": "value_error",
                    }
                ]
            )
        group_id = int(group)
    filters = DashboardFilters(
        q=q,
        group_id=group_id,
        ungrouped=group == UNGROUPED,
        status=status,
        tag_ids=tuple(tag or ()),
    )
    try:
        page = await services.environments.dashboard(principal, filters, limit=limit, cursor=cursor)
    except ValidationFailed as error:
        raise _unprocessable(error) from None
    except InvalidCursorError:
        raise HTTPException(status_code=400, detail="invalid cursor") from None
    return EnvironmentPageModel(
        items=[EnvironmentModel(**_fields_of(item)) for item in page.items],
        next_cursor=page.next_cursor,
    )


@router.get(
    "/{environment_id}",
    response_model=EnvironmentDetailModel,
    **operation(
        Role.ANY_USER,
        "Get an environment",
        "Return one environment. An environment the user may not see is not found.",
    ),
    responses={
        401: UNAUTHORIZED,
        404: error_response("The environment does not exist or the token's user may not see it"),
        422: error_response(f"An environment id outside 1 to {MAX_ID}"),
    },
)
async def get_environment(
    environment_id: ObjectId, principal: Token, services: Environments
) -> EnvironmentDetailModel:
    detail = await services.environments.get(principal, environment_id)
    return EnvironmentDetailModel(
        **_fields_of(detail.summary),
        compose_cli_version=detail.compose_cli_version,
        created_at=detail.created_at,
    )
