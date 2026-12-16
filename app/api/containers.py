"""JSON routes for containers, authenticated by bearer token only."""

from collections.abc import Callable, Coroutine, Mapping
from dataclasses import asdict
from datetime import datetime
from http import HTTPStatus
from typing import Annotated, Any, Final, Literal

from fastapi import Depends, Path, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.api.openapi_metadata import (
    CURSOR_TEXT,
    LIMIT_TEXT,
    MAX_CURSOR,
    UNAUTHORIZED,
    ApiRouter,
    ReasonCode,
    Responses,
    Role,
    error_response,
    operation,
)
from app.auth.dependencies import require_token_user
from app.auth.errors import (
    NotFound,
    ProductError,
    ResourceNotFound,
    SelfProtected,
    ValidationFailed,
)
from app.auth.principal import Principal
from app.db.repositories.pagination import MAX_PAGE_SIZE
from app.services.access import is_canonical_id
from app.services.container_actions import (
    ActionOutcome,
    BusyView,
    ContainerGone,
    ContainerStateConflict,
    EngineRefused,
)
from app.services.container_joiners import JoinerReport
from app.services.container_provisioning import (
    NameChanged,
    NotRecreatable,
    PullFailed,
    RecreateFailed,
    SubmissionRejected,
)
from app.services.container_review import RecreateOutcome
from app.services.containers import (
    CONTAINER_LIST_BYTES,
    DEFAULT_PAGE_SIZE,
    HEALTH_FILTERS,
    LABEL_BUDGET_CHARS,
    MAX_IMAGE_FILTER,
    MAX_LABEL_FILTER_LENGTH,
    MAX_LABEL_FILTERS,
    MAX_NAME_FILTER,
    MAX_NAMES_SHOWN,
    MAX_PORTS_SHOWN,
    MAX_STACK_FILTER,
    ContainerDetail,
    ContainerFilters,
    ContainerListTooLarge,
    ContainerRow,
    PortView,
)
from app.services.image_bindings import RebindRefused
from app.services.object_inspector import ContainerTooLarge, EnvironmentUnavailable, ObjectTooLarge
from app.services.object_locks import ObjectBusy
from app.services.pull_credentials import (
    CredentialChoice,
    CredentialChoiceRequired,
    CredentialSetMismatch,
)
from app.services.registry_resolution import CredentialSetUnavailable
from app.wiring.providers.hosts import Containers

MAX_ID = 2**63 - 1
MAX_STATE_FILTER = 16
MAX_EXPECTED_NAME = 256

type Handler = Callable[[Request], Coroutine[Any, Any, Response]]
type Verb = Literal["start", "stop", "restart"]


def _problem(status: int, message: str, **extra: object) -> JSONResponse:
    body = {"error": {"status": status, "message": message, **extra}}
    return JSONResponse(body, status_code=status)


def _rejection(error: ValidationFailed) -> JSONResponse:
    fields = [{"loc": ["query", name], "msg": text} for name, text in error.fields.items()]
    return _problem(HTTPStatus.BAD_REQUEST, HTTPStatus.BAD_REQUEST.phrase, fields=fields)


_STATUS_OF: Mapping[type[ProductError], HTTPStatus] = {
    EnvironmentUnavailable: HTTPStatus.SERVICE_UNAVAILABLE,
    ContainerListTooLarge: HTTPStatus.SERVICE_UNAVAILABLE,
    ContainerTooLarge: HTTPStatus.SERVICE_UNAVAILABLE,
    ContainerStateConflict: HTTPStatus.CONFLICT,
    ContainerGone: HTTPStatus.NOT_FOUND,
    EngineRefused: HTTPStatus.BAD_GATEWAY,
}


class ContainerRoute(APIRoute):
    """Answers the product errors the container services raise, which have no global handler."""

    def get_route_handler(self) -> Handler:
        handle = super().get_route_handler()

        async def guarded(request: Request) -> Response:
            try:
                return await handle(request)
            except ValidationFailed as error:
                return _rejection(error)
            except SelfProtected as error:
                return _problem(HTTPStatus.CONFLICT, str(error), reason=error.reason)
            except ProductError as error:
                status = next(
                    (status for kind, status in _STATUS_OF.items() if isinstance(error, kind)),
                    None,
                )
                if status is None:
                    raise
                return _problem(status, str(error))

        return guarded


router = ApiRouter(
    prefix="/api/v1/environments/{environment_id}/containers",
    tags=["containers"],
    route_class=ContainerRoute,
)

Token = Annotated[Principal, Depends(require_token_user)]
EnvironmentId = Annotated[int, Path(ge=1, le=MAX_ID)]


def _canonical_container_id(container_id: Annotated[str, Path()]) -> str:
    if not is_canonical_id("container", container_id):
        raise ResourceNotFound("not found")
    return container_id


ContainerId = Annotated[str, Depends(_canonical_container_id)]


class PortModel(BaseModel):
    """A published or exposed port; ip is null when bound to every interface."""

    private_port: int = Field(description="The port inside the container.")
    public_port: int | None = Field(description="The published port; null when unpublished.")
    protocol: str = Field(description="The protocol, such as `tcp`.")
    ip: str | None = Field(
        description="The bound address; null when unpublished or bound to every interface."
    )


class ContainerFields(BaseModel):
    """What the list and the detail of a container have in common."""

    id: str = Field(description="The full 64-character container id.")
    name: str = Field(description="The container name.")
    names: list[str] = Field(
        description=f"The first {MAX_NAMES_SHOWN} names of the container; the detail route gives "
        "only `name`."
    )
    image: str = Field(description="The image reference.")
    state: str = Field(
        description="`created`, `running`, `paused`, `restarting`, `removing`, `exited` or `dead`."
    )
    health: str | None = Field(
        description="`unhealthy`, `starting`, or null, including for a healthy container."
    )
    ports: list[PortModel] = Field(description=f"The container's ports; {MAX_PORTS_SHOWN} at most.")
    stack: str | None = Field(
        description="The value of `com.docker.compose.project`, or of "
        "`com.docker.stack.namespace` when the first is absent."
    )
    labels: dict[str, str] = Field(
        description="The labels; values the caller may not see are `[REDACTED]`. Standard users "
        "receive secret-named values and embedded secrets redacted."
    )
    labels_truncated: bool = Field(
        description="True when labels were dropped to fit the budget of "
        f"{LABEL_BUDGET_CHARS:,} characters."
    )


class ContainerModel(ContainerFields):
    """A container of the list. Label values the caller may not see are redacted."""

    created_at: datetime = Field(description="The creation time, ISO 8601.")


class ContainerPageModel(BaseModel):
    """One page of containers; total counts every match, next_cursor is null on the last page."""

    items: list[ContainerModel] = Field(
        description="The containers of the page, by name (case-insensitive) then id."
    )
    next_cursor: str | None = Field(
        description="The cursor of the next page; null on the last page."
    )
    total: int = Field(description="The number of containers that match every filter.")


class MountModel(BaseModel):
    """A mount; source is the host path of a bind mount and is set for administrators only."""

    type: str = Field(description="The mount type.")
    destination: str = Field(description="The path inside the container.")
    volume_name: str | None = Field(description="The volume name, for a volume mount.")
    read_write: bool = Field(description="Whether the mount is writable.")
    source: str | None = Field(
        description="The host path of a bind mount, set for administrators only; otherwise null."
    )


class NetworkModel(BaseModel):
    """A container's attachment to one network."""

    name: str = Field(description="The network name.")
    ip_address: str = Field(description="The container's address on the network.")
    gateway: str = Field(description="The network's gateway.")
    mac_address: str = Field(description="The container's MAC address on the network.")
    aliases: list[str] = Field(description="The container's aliases on the network.")


class ContainerDetailModel(ContainerFields):
    """A container with its mounts and networks; truncated is true when a list was cut."""

    created_at: datetime | None = Field(
        description="The creation time, ISO 8601; null when unreadable."
    )
    restart_count: int = Field(description="The number of restarts.")
    mounts: list[MountModel] = Field(description="The container's mounts.")
    networks: list[NetworkModel] = Field(description="The container's network attachments.")
    truncated: bool = Field(description="True when a list was cut at its display bound.")


class JoinerModel(BaseModel):
    """What became of a container that shares the network of a restarted one.

    status is `done` when it restarted; any other status says it did not, and reason names why.
    """

    id: str = Field(description="The full container id.")
    name: str | None = Field(description="The container name.")
    status: str = Field(
        description="`done` when restarted; otherwise `forbidden`, `protected`, `busy`, "
        "`conflict`, `unreachable`, `not_found` or `failed`."
    )
    reason: str | None = Field(
        default=None,
        description="Why it was not restarted, such as `permission_denied`, `self_protected`, "
        "`owner_not_running`, `owner_not_restarted`, `wait_expired` or `object_busy`; null when "
        "restarted.",
    )
    message: str = Field(description="The product-written message.")


class ActionModel(BaseModel):
    """What an action did; unchanged means the container was already in the requested state.

    state and health are read after the action and are null when that read failed. A restart
    lists in joiners the containers sharing its network, down the chain of those that share
    theirs; joiners_omitted counts those the chain limit left out, and joiners_unlisted is true
    when the host's containers could not be listed so none were restarted.
    """

    action: str = Field(description="`start`, `stop` or `restart`.")
    result: Literal["done", "unchanged"] = Field(
        description="`done`, or `unchanged` when the container was already in the requested state."
    )
    id: str = Field(description="The full container id.")
    name: str = Field(description="The container name.")
    state: str | None = Field(description="Read after the action; null when that read failed.")
    health: str | None = Field(description="Read after the action; null when that read failed.")
    joiners: list[JoinerModel] = Field(
        default_factory=list,
        description="One item for each container that shares the network, down the chain of "
        "those that share theirs; empty for other actions and when none share it. A joiner that "
        "was not restarted does not change the status of the response.",
    )
    joiners_omitted: int = Field(
        default=0, description="Joiners the chain limit left out; they were not restarted."
    )
    joiners_unlisted: bool = Field(
        default=False,
        description="True when the containers on the host could not be listed, so none were "
        "restarted.",
    )


def _port(port: PortView) -> PortModel:
    return PortModel(
        private_port=port.private_port,
        public_port=port.public_port,
        protocol=port.protocol,
        ip=port.ip,
    )


def _listed_health(health: str | None) -> str | None:
    return None if health == "healthy" else health


def _summary_fields(row: ContainerRow) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "names": list(row.names),
        "image": row.image,
        "state": row.state,
        "health": _listed_health(row.health),
        "created_at": row.created_at,
        "ports": [_port(port) for port in row.ports],
        "stack": row.stack,
        "labels": dict(row.labels),
        "labels_truncated": row.labels_truncated,
    }


def _detail_model(detail: ContainerDetail) -> ContainerDetailModel:
    health = detail.health_status if detail.health_status in HEALTH_FILTERS else None
    return ContainerDetailModel.model_validate(
        {
            "id": detail.id,
            "name": detail.name,
            "names": [detail.name],
            "image": detail.image,
            "state": detail.state,
            "health": health,
            "created_at": detail.created_at,
            "ports": [_port(port) for port in detail.ports],
            "stack": detail.stack,
            "labels": {label.key: label.value for label in detail.labels},
            "labels_truncated": detail.labels_truncated,
            "restart_count": detail.restart_count,
            "mounts": [
                MountModel(
                    type=mount.type,
                    destination=mount.destination,
                    volume_name=mount.volume_name,
                    read_write=mount.read_write,
                    source=mount.source,
                )
                for mount in detail.mounts
            ],
            "networks": [
                NetworkModel(
                    name=network.name,
                    ip_address=network.ip_address,
                    gateway=network.gateway,
                    mac_address=network.mac_address,
                    aliases=list(network.aliases),
                )
                for network in detail.networks
            ],
            "truncated": detail.truncated,
        }
    )


def _busy(view: BusyView) -> JSONResponse:
    return _problem(
        HTTPStatus.CONFLICT, "The object is busy with another action.", holder=asdict(view)
    )


_ENVIRONMENT_NOT_VISIBLE = "The environment or container is not visible to the user"
_HOST_UNAVAILABLE = (
    "The host is unavailable, the container list is over "
    f"{CONTAINER_LIST_BYTES // (1024 * 1024)} MiB, or the container is too large"
)
_READ_RESPONSES: Final[Responses] = {
    401: UNAUTHORIZED,
    404: error_response(
        _ENVIRONMENT_NOT_VISIBLE
        + ", an id is not a full container id, or the container no longer exists"
    ),
    422: error_response(
        "A parameter outside its bounds, or an environment id outside the integer range"
    ),
    503: error_response(_HOST_UNAVAILABLE),
}
_FORBIDDEN = error_response(
    "The user may read the container but not change it, including every container of a local "
    "socket environment"
)
_ENGINE_REFUSED = error_response("The Engine rejected or failed the action")


def _action_responses(*conflict: ReasonCode) -> Responses:
    return {
        401: UNAUTHORIZED,
        403: _FORBIDDEN,
        404: error_response(
            "The environment, container or id is not visible to the user, the id is not a full "
            "container id, or the container no longer exists"
        ),
        409: error_response(
            "The Engine refused the action for the container's state, or another action holds "
            "the container (the body carries `holder`)",
            *conflict,
        ),
        422: error_response("An environment id outside the integer range"),
        502: _ENGINE_REFUSED,
        503: error_response(
            "The host is unavailable, the outcome is unknown, or the container is too large"
        ),
    }


@router.get(
    "",
    response_model=ContainerPageModel,
    **operation(
        Role.ANY_USER,
        "List containers",
        "Return a page of the containers the token's user may see, read live from the host and "
        "ordered by name (case-insensitive) then id. Every filter must match. The JSON API has "
        "no `sort`.",
    ),
    responses={
        **_READ_RESPONSES,
        400: error_response("An invalid `state`, `health` or `cursor`, or a `label` without a key"),
    },
)
async def list_containers(
    principal: Token,
    environment_id: EnvironmentId,
    services: Containers,
    limit: Annotated[
        int, Query(ge=1, le=MAX_PAGE_SIZE, description=LIMIT_TEXT)
    ] = DEFAULT_PAGE_SIZE,
    cursor: Annotated[str | None, Query(max_length=MAX_CURSOR, description=CURSOR_TEXT)] = None,
    state: Annotated[
        str | None,
        Query(
            max_length=MAX_STATE_FILTER,
            description="`created`, `running`, `paused`, `restarting`, `removing`, `exited`, "
            "`dead`, or `stopped`, which matches `created`, `exited` and `dead`.",
        ),
    ] = None,
    health: Annotated[
        str | None,
        Query(max_length=MAX_STATE_FILTER, description="`unhealthy` or `starting`."),
    ] = None,
    q: Annotated[
        str | None,
        Query(
            max_length=MAX_NAME_FILTER,
            description="A case-insensitive substring of any of the container's names; a "
            "leading `/` is ignored.",
        ),
    ] = None,
    image: Annotated[
        str | None,
        Query(
            max_length=MAX_IMAGE_FILTER,
            description="A case-insensitive substring of the image reference.",
        ),
    ] = None,
    label: Annotated[
        list[Annotated[str, Field(max_length=MAX_LABEL_FILTER_LENGTH)]] | None,
        Query(
            max_length=MAX_LABEL_FILTERS,
            description="`key` matches containers with the label; `key=value` matches the exact "
            f"value. Repeat up to {MAX_LABEL_FILTERS} times, each at most "
            f"{MAX_LABEL_FILTER_LENGTH} characters; every label must match.",
        ),
    ] = None,
    stack: Annotated[
        str | None,
        Query(
            max_length=MAX_STACK_FILTER,
            description="A case-insensitive exact match on the stack name.",
        ),
    ] = None,
) -> ContainerPageModel:
    filters = ContainerFilters(
        state=state, health=health, q=q, image=image, labels=tuple(label or ()), stack=stack
    )
    result = await services.queries.page(
        principal, environment_id, filters, limit=limit, cursor=cursor
    )
    return ContainerPageModel(
        items=[ContainerModel(**_summary_fields(row)) for row in result.page.items],
        next_cursor=result.page.next_cursor,
        total=result.total,
    )


@router.get(
    "/{container_id}",
    response_model=ContainerDetailModel,
    **operation(
        Role.ANY_USER,
        "Get a container",
        "Return one container by its full id. A container the user may not see is not found. "
        "Command, entrypoint, environment variables and isolation facts are never returned.",
    ),
    responses=_READ_RESPONSES,
)
async def get_container(
    principal: Token,
    environment_id: EnvironmentId,
    container_id: ContainerId,
    services: Containers,
) -> ContainerDetailModel:
    return _detail_model(await services.queries.detail(principal, environment_id, container_id))


async def _state_after(
    outcome: ActionOutcome, principal: Principal, services: Containers
) -> ActionModel:
    state: str | None = None
    health: str | None = None
    try:
        row = await services.queries.row(principal, outcome.environment_id, outcome.container_id)
    except (NotFound, EnvironmentUnavailable, ContainerTooLarge):
        pass
    else:
        state, health = row.state, _listed_health(row.health)
    return ActionModel(
        action=outcome.action,
        result=outcome.result,
        id=outcome.container_id,
        name=outcome.name,
        state=state,
        health=health,
        joiners=[
            JoinerModel(
                id=item.container_id,
                name=item.name,
                status=item.status,
                reason=item.reason,
                message=item.message,
            )
            for item in outcome.joiners
        ],
        joiners_omitted=outcome.joiners_omitted,
        joiners_unlisted=outcome.joiners_unlisted,
    )


async def _act(
    verb: Verb,
    environment_id: int,
    container_id: str,
    principal: Principal,
    services: Containers,
) -> ActionModel | JSONResponse:
    actions = services.actions
    try:
        match verb:
            case "start":
                outcome = await actions.start(principal, environment_id, container_id)
            case "stop":
                outcome = await actions.stop(principal, environment_id, container_id)
            case "restart":
                outcome = await actions.restart(principal, environment_id, container_id)
    except ObjectBusy as busy:
        return _busy(actions.describe_busy(busy, principal))
    return await _state_after(outcome, principal, services)


@router.post(
    "/{container_id}/start",
    response_model=ActionModel,
    **operation(
        Role.ANY_USER,
        "Start a container",
        "Start the container; the result is `unchanged` if it was already running. The Engine "
        "decides whether the state allows it. Takes no body and no parameters.",
    ),
    responses=_action_responses(),
)
async def start_container(
    principal: Token,
    environment_id: EnvironmentId,
    container_id: ContainerId,
    services: Containers,
) -> ActionModel | JSONResponse:
    return await _act("start", environment_id, container_id, principal, services)


@router.post(
    "/{container_id}/stop",
    response_model=ActionModel,
    **operation(
        Role.ANY_USER,
        "Stop a container",
        "Stop the container; the result is `unchanged` if it was already stopped. The container "
        "dockmin runs in is refused. Takes no body and no parameters.",
    ),
    responses=_action_responses(ReasonCode.SELF_PROTECTED),
)
async def stop_container(
    principal: Token,
    environment_id: EnvironmentId,
    container_id: ContainerId,
    services: Containers,
) -> ActionModel | JSONResponse:
    return await _act("stop", environment_id, container_id, principal, services)


@router.post(
    "/{container_id}/restart",
    response_model=ActionModel,
    **operation(
        Role.ANY_USER,
        "Restart a container",
        "Restart the container and every running container that shares its network, down the "
        "chain, without confirmation. The container dockmin runs in is refused. Takes no body "
        "and no parameters.",
    ),
    responses=_action_responses(ReasonCode.SELF_PROTECTED),
)
async def restart_container(
    principal: Token,
    environment_id: EnvironmentId,
    container_id: ContainerId,
    services: Containers,
) -> ActionModel | JSONResponse:
    return await _act("restart", environment_id, container_id, principal, services)


class CredentialChoiceModel(BaseModel):
    """The credential set to pull with: a set id, or `anonymous` for a pull with no credentials."""

    model_config = ConfigDict(extra="forbid")

    credential_set_id: int | None = Field(
        default=None, ge=1, le=MAX_ID, description="The credential set to pull with."
    )
    anonymous: bool = Field(default=False, description="Pull with no credentials.")

    @model_validator(mode="after")
    def _exactly_one(self) -> "CredentialChoiceModel":
        if (self.credential_set_id is None) == (not self.anonymous):
            raise ValueError("give either credential_set_id or anonymous: true")
        return self

    def choice(self) -> CredentialChoice:
        """Return the choice this body states."""
        return CredentialChoice(self.credential_set_id)


class RecreateRequest(BaseModel):
    """The name the caller reviewed, whether to pull first, and the credential set to pull with."""

    model_config = ConfigDict(extra="forbid")

    expected_name: str = Field(
        min_length=1,
        max_length=MAX_EXPECTED_NAME,
        description="The container's current name; a different name refuses the recreate.",
    )
    pull: bool = Field(
        default=False,
        description="Pull the image first. Refused with the blocker `image_id_reference` when "
        "the container was created from a bare image id.",
    )
    credential_choice: CredentialChoiceModel | None = Field(
        default=None,
        description="Used only with `pull`. Without it the image's binding decides.",
    )


class RecreatedJoinerModel(BaseModel):
    """What became of a container that shares the network of a recreated one."""

    name: str = Field(description="The joiner's name.")
    outcome: Literal["recreated", "restarted", "failed"] = Field(
        description="What became of the joiner; `reason` is set for `failed`."
    )
    reason: str | None = Field(default=None, description="Why the joiner failed.")


class RecreateModel(BaseModel):
    """What a recreate did; changed names categories of configuration, never values.

    joiners lists the containers that shared its network and what became of each;
    joiners_omitted counts those the chain limit left out.
    """

    old_id: str = Field(description="The full id of the original container.")
    new_id: str = Field(description="The full id of the new container.")
    name: str = Field(description="The container name.")
    pulled: bool = Field(description="Whether the image was pulled.")
    image_changed: bool = Field(
        description="Whether the new container's image id differs from the original's; false "
        "when the new container could not be read."
    )
    changed: list[str] = Field(
        description="Category names of configuration that differs: `image`, `command`, "
        "`entrypoint`, `env`, `labels`, `ports`, `mounts`, `networks`, `restart_policy`, "
        "`resources`, `healthcheck`, `user`, `working_dir`, `log_config`, `other`; or `none` or "
        "`unknown`. Never values."
    )
    started: bool = Field(description="Whether the new container was started.")
    old_removed: bool = Field(description="Whether the original was removed.")
    remove_outcome_unknown: bool = Field(
        description="True when the removal of the original timed out."
    )
    kept_as: str | None = Field(
        description="The name the original carries when it was not removed."
    )
    control_moved: bool = Field(
        description="Whether the access control step completed, including when the original had "
        "no control; false when it failed and the new container is visible to administrators "
        "only."
    )
    old_control_kept: bool = Field(
        description="True when the original was kept and still has its control, which was copied."
    )
    joiners: list[RecreatedJoinerModel] = Field(
        default_factory=list,
        description="One item for each container that shared the network, down the chain.",
    )
    joiners_omitted: int = Field(
        default=0, description="Joiners the chain limit left out; they were not changed."
    )


def _recreate_model(outcome: RecreateOutcome, followed: JoinerReport) -> RecreateModel:
    return RecreateModel(
        old_id=outcome.old_id,
        new_id=outcome.new_id,
        name=outcome.name,
        pulled=outcome.pulled,
        image_changed=outcome.image_changed,
        changed=list(outcome.changed),
        started=outcome.started,
        old_removed=outcome.old_removed,
        remove_outcome_unknown=outcome.remove_outcome_unknown,
        kept_as=outcome.kept_as,
        control_moved=outcome.control_moved,
        old_control_kept=outcome.old_control_kept,
        joiners=[
            *(RecreatedJoinerModel(name=name, outcome="recreated") for name in followed.recreated),
            *(RecreatedJoinerModel(name=name, outcome="restarted") for name in followed.restarted),
            *(
                RecreatedJoinerModel(name=name, outcome="failed", reason=reason)
                for name, reason in followed.failed
            ),
        ],
        joiners_omitted=followed.omitted,
    )


_RECREATE_RESPONSES: Final[Responses] = {
    400: error_response(
        "A configuration that uses a restricted option, or a volume or network the user cannot "
        "use; the body lists the refused Engine paths"
    ),
    401: UNAUTHORIZED,
    403: error_response(
        "The user may read the container but not change it, or a standard user's "
        "`credential_choice` would change the image's binding",
        ReasonCode.RESTRICTED,
    ),
    404: error_response(
        "The environment, container or id is not visible to the user, the id is not a full "
        "container id, or the container no longer exists"
    ),
    409: error_response(
        "`expected_name` differs, a blocker applies (the body carries `blockers`), the container "
        "is busy (the body carries `holder`) or cannot be recreated in its current state, or a "
        "credential set is needed or unusable",
        ReasonCode.CREDENTIAL_CHOICE_REQUIRED,
        ReasonCode.CREDENTIAL_UNAVAILABLE,
        ReasonCode.NAME_CHANGED,
        ReasonCode.SELF_PROTECTED,
    ),
    422: error_response(
        "A body that is missing `expected_name`, has one outside 1 to "
        f"{MAX_EXPECTED_NAME} characters, has an "
        "unknown field, or has an invalid `credential_choice`"
    ),
    502: error_response(
        "The image pull failed, Docker refused, or the recreate failed and the original was "
        "restored or could not be"
    ),
    503: error_response(
        "The host is unavailable, the outcome is unknown, or the container is too large"
    ),
}


@router.post(
    "/{container_id}/recreate",
    response_model=RecreateModel,
    **operation(
        Role.ANY_USER,
        "Recreate a container",
        "Replace the container with one built from its own configuration, waiting for the pull "
        "and the recreate and starting no job. The body names the container as the caller "
        "reviewed it. Recreate access is write access to the container, and the options "
        "restricted to administrators are refused for the token's user. With `pull`, the "
        "reference's binding picks the credential set; with none and several fitting sets the "
        "answer is 409 `credential_choice_required` listing them in `candidates`, and "
        "`credential_choice` answers it. Changing an existing binding is for administrators. "
        "Joiners are followed without confirmation.",
    ),
    responses=_RECREATE_RESPONSES,
)
async def recreate_container(
    principal: Token,
    environment_id: EnvironmentId,
    container_id: ContainerId,
    body: RecreateRequest,
    services: Containers,
) -> RecreateModel | JSONResponse:
    choice = None if body.credential_choice is None else body.credential_choice.choice()
    try:
        outcome, followed = await services.joiners.recreate(
            principal,
            environment_id,
            container_id,
            expected_name=body.expected_name,
            confirmed=None,
            pull=body.pull,
            credential_choice=choice,
        )
    except ObjectBusy as busy:
        return _busy(services.actions.describe_busy(busy, principal))
    except RebindRefused as denied:
        return _problem(HTTPStatus.FORBIDDEN, str(denied), reason="restricted")
    except CredentialChoiceRequired as required:
        candidates = [{"id": c.id, "name": c.name} for c in required.candidates]
        return _problem(
            HTTPStatus.CONFLICT,
            str(required),
            reason="credential_choice_required",
            candidates=candidates,
        )
    except (CredentialSetUnavailable, CredentialSetMismatch) as unavailable:
        return _problem(HTTPStatus.CONFLICT, str(unavailable), reason="credential_unavailable")
    except SubmissionRejected as refused:
        fields = [
            {"loc": ["configuration", path], "msg": msg} for path, msg in refused.fields.items()
        ]
        return _problem(HTTPStatus.BAD_REQUEST, HTTPStatus.BAD_REQUEST.phrase, fields=fields)
    except NameChanged as error:
        return _problem(HTTPStatus.CONFLICT, str(error), reason="name_changed")
    except NotRecreatable as error:
        return _problem(HTTPStatus.CONFLICT, str(error), blockers=list(error.blockers))
    except RecreateFailed as error:
        status = HTTPStatus.SERVICE_UNAVAILABLE if error.outcome_unknown else HTTPStatus.BAD_GATEWAY
        return _problem(status, str(error))
    except PullFailed as error:
        return _problem(HTTPStatus.BAD_GATEWAY, str(error))
    except ObjectTooLarge as error:
        return _problem(HTTPStatus.SERVICE_UNAVAILABLE, str(error))
    return _recreate_model(outcome, followed)
