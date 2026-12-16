"""JSON routes for managed Swarm stacks, authenticated by bearer token."""

from collections.abc import Awaitable, Callable
from dataclasses import asdict
from http import HTTPStatus
from typing import Annotated, Final

from fastapi import Depends, Path, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from app.api.containers import EnvironmentId, Token
from app.api.openapi_metadata import (
    BAD_CURSOR,
    CURSOR_TEXT,
    HOST_FAILURES,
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
from app.api.refusals import BodyCappedRoute, Refusal, attempt, common_refusal, problem
from app.api.stacks import (
    DIGEST_PATTERN,
    Choices,
    StackFileModel,
    StackVariableModel,
    file_model,
    variable_model,
)
from app.auth.errors import ProductError, ResourceNotFound
from app.auth.principal import Principal
from app.db.repositories.pagination import MAX_PAGE_SIZE
from app.services.containers import ContainerListTooLarge
from app.services.host_objects import DEFAULT_PAGE_SIZE, NetworkListTooLarge, VolumeListTooLarge
from app.services.pull_credentials import CredentialChoice
from app.services.stack_deploy import (
    ComposeNotReady,
    PreexistingObjects,
    StackBusy,
    StackError,
    StackOperationFailed,
    StackRejected,
)
from app.services.stack_jobs import TooManyStackJobs
from app.services.stack_views import MAX_CHOICES
from app.services.swarm_stack_outcomes import SwarmStackOutcome
from app.services.swarm_stack_plan import ImageMove, PlanLine
from app.services.swarm_stacks import (
    MAX_QUERY,
    NAMESPACE_ROUTE,
    ManagedService,
    ManagedStack,
    ManagedStackDetail,
    StackMembers,
    SwarmRedeployConfirmation,
)
from app.wiring.providers.hosts import Stacks, Swarm
from app.wiring.stacks import StackServices

CHOICE_REASONS: Final = frozenset({"credential_choice_required", "credential_unavailable"})
CONFLICT_REASONS: Final = frozenset({"port_in_use", "container_name_in_use", "network_differs"})
CONFLICT_FAILURES: Final = frozenset({"changed_since_review", "preexisting_objects"})
UNAVAILABLE_FAILURES: Final = frozenset({"outcome_unknown", "unreachable", "not_swarm_manager"})

router = ApiRouter(
    prefix="/api/v1/environments/{environment_id}/swarm/stacks",
    tags=["swarm"],
    route_class=BodyCappedRoute,
)


def _stack_name(name: Annotated[str, Path()]) -> str:
    if NAMESPACE_ROUTE.fullmatch(name) is None:
        raise ResourceNotFound("not found")
    return name


StackName = Annotated[str, Depends(_stack_name)]


class SwarmStackModel(BaseModel):
    """A managed Swarm stack as listed."""

    name: str = Field(description="The stack name.")
    origin: str = Field(description="`created` or `adopted`.")
    status: str = Field(
        description="The status recorded when the last operation ended: `active`, `partial`, "
        "`inactive`, `error` or `unknown`. It is not updated by changes made to the services "
        "elsewhere."
    )
    last_operation: str | None = Field(
        description="`deploy`, `redeploy`, `adopt`, `remove` or another operation recorded on "
        "the stack; null when none has run."
    )
    last_outcome: str | None = Field(
        description="`success`, `failure`, `interrupted` or `outcome_unknown`."
    )
    last_operation_at: str | None = Field(description="UTC time of the last operation.")
    last_deployed_at: str | None = Field(description="UTC time of the last deploy.")
    changed_since_deploy: bool = Field(
        description="True when the stored file or the inputs differ from the last deploy, or the "
        "stack has never been deployed."
    )


class SwarmStackPageModel(BaseModel):
    """One page of managed Swarm stacks; next_cursor is null on the last page."""

    items: list[SwarmStackModel] = Field(description="The managed Swarm stacks of the page.")
    next_cursor: str | None = Field(
        description="The cursor of the next page; null on the last page."
    )


class SwarmStackServiceModel(BaseModel):
    """A service of a Swarm stack, deployed or only declared."""

    id: str | None = Field(
        description="The 25-character service id; null for a service the file declares and the "
        "host does not have yet."
    )
    name: str = Field(description="The service name, prefixed with the stack name.")
    mode: str | None = Field(
        description="`replicated`, `global`, `replicated-job` or `global-job`; null while the "
        "service is not deployed."
    )
    running: int | None = Field(description="The number of running tasks; null when unreported.")
    desired: int | None = Field(description="The number of desired tasks; null when unreported.")
    completed: int | None = Field(
        description="The number of completed tasks of a job service; null for any other mode."
    )
    image: str | None = Field(
        description="The image reference of the service; null while it is not deployed."
    )
    deployed: bool = Field(description="False for a service the file declares and the host lacks.")


class SwarmStackDetailModel(SwarmStackModel):
    """A managed Swarm stack with its file, variables, files and members.

    `services` lists what the file declares. `networks`, `configs` and `secrets` list the names
    the user may see; `hidden_members` counts the members of the stack the user may not see.
    """

    compose_file: str = Field(description="The stored Compose file.")
    compose_file_digest: str = Field(
        description="SHA-256 of the stored file, lower-case hexadecimal."
    )
    deployed_file_digest: str | None = Field(
        description="SHA-256 of the deployed file; null while none is recorded."
    )
    resolved_digest: str | None = Field(
        description="SHA-256 of the resolved model; null while none is recorded."
    )
    variables: list[StackVariableModel] = Field(
        description="The variables by name; `value` is null for a secret."
    )
    files: list[StackFileModel] = Field(description="The companion files, by name.")
    services: list[SwarmStackServiceModel] = Field(
        description="The services the file declares, by name."
    )
    services_not_in_file: list[SwarmStackServiceModel] = Field(
        description="Services of the stack's namespace that the file no longer declares."
    )
    networks: list[str] = Field(description="The names of the stack's networks the user may see.")
    configs: list[str] = Field(description="The names of the stack's configs the user may see.")
    secrets: list[str] = Field(description="The names of the stack's secrets the user may see.")
    members_more: int = Field(
        description="The visible networks, configs and secrets over the display bound that are "
        "not listed."
    )
    hidden_members: int = Field(
        description="The members of the stack's namespace the user may not see."
    )
    members_available: bool = Field(
        description="False when the host could not be read; the services then list only what "
        "the file declares."
    )
    can_write: bool = Field(description="Whether the user may change the stack.")


class SwarmStackPlanRequest(BaseModel):
    """What to plan: the credential sets to resolve images with."""

    model_config = ConfigDict(extra="forbid")

    remove_orphans: StrictBool = Field(
        default=False,
        description="Always `false`: `true` is refused, because no JSON route removes a service.",
    )
    credential_choices: Annotated[
        Choices,
        Field(
            max_length=MAX_CHOICES,
            description="Maps an image reference to a credential choice: exactly one of "
            f"`credential_set_id` and `anonymous`. At most {MAX_CHOICES}.",
        ),
    ] = Field(default_factory=dict)


class SwarmStackRedeployRequest(BaseModel):
    """The three values the plan returned, and the choices it was made with."""

    model_config = ConfigDict(extra="forbid")

    expected_file_digest: str = Field(
        pattern=DIGEST_PATTERN,
        description="The plan's `expected_file_digest`: 64 lower-case hexadecimal digits.",
    )
    expected_inputs_digest: str | None = Field(
        pattern=DIGEST_PATTERN,
        description="The plan's `expected_inputs_digest`; null when the plan returned null.",
    )
    expected_plan: str = Field(
        pattern=DIGEST_PATTERN,
        description="The plan's `expected_plan`: 64 lower-case hexadecimal digits.",
    )
    remove_orphans: StrictBool = Field(
        default=False,
        description="Always `false`: `true` is refused, because no JSON route removes a service.",
    )
    credential_choices: Annotated[
        Choices,
        Field(
            max_length=MAX_CHOICES,
            description="The choices the plan was made with.",
        ),
    ] = Field(default_factory=dict)


class SwarmStackPlanLineModel(BaseModel):
    """One object the redeploy creates, updates, removes or leaves."""

    action: str = Field(
        description="`create`, `update`, `unchanged`, `remove` or `keep`. "
        "An `unchanged` service already holds what the file says and is not sent."
    )
    kind: str = Field(description="`network`, `config`, `secret` or `service`.")
    name: str = Field(description="The object name.")


class SwarmImageMoveModel(BaseModel):
    """A service whose image string changes."""

    service: str = Field(description="The service name.")
    image_before: str | None = Field(
        description="The image the service runs now; null for a service the redeploy creates."
    )
    image_after: str = Field(description="The image the redeploy sends.")


class SwarmStackPlanModel(BaseModel):
    """What a redeploy would do, with the values that bind a redeploy to it."""

    expected_file_digest: str = Field(description="SHA-256 of the stored file.")
    expected_inputs_digest: str | None = Field(
        description="SHA-256 over the variables and files; null while none is recorded."
    )
    expected_plan: str = Field(
        description="SHA-256 over the plan's lines and what each service holds now. A change to a "
        "service, or a restart of the server, refuses a redeploy bound to it."
    )
    remove_orphans: bool = Field(description="Whether the plan removes orphaned services.")
    lines: list[SwarmStackPlanLineModel] = Field(
        description="Every object the redeploy acts on, in the order it acts: networks, configs, "
        "secrets, services, removals, then what is left alone."
    )
    jobs_rerun: list[str] = Field(
        description="The job services the redeploy sends, which run again, in plan order."
    )
    image_moves: list[SwarmImageMoveModel] = Field(
        description="The services whose image string changes."
    )
    unpinned: list[str] = Field(
        description="The image references whose digest could not be looked up; the redeploy "
        "sends them as written."
    )
    adopted_first_redeploy: bool = Field(
        description="True for an adopted stack that has not been redeployed yet."
    )
    changed_since_deploy: bool = Field(
        description="True when the stored file or the inputs differ from the last deploy."
    )
    warnings: list[str] = Field(description="The warnings of the published port check.")


class SwarmStackOutcomeModel(BaseModel):
    """What a redeploy did; names are `kind:name`."""

    name: str = Field(description="The stack name.")
    operation: str = Field(description="`redeploy`.")
    status: str | None = Field(description="The recorded status.")
    created: list[str] = Field(description="The objects the redeploy created.")
    updated: list[str] = Field(description="The objects the redeploy updated.")
    removed: list[str] = Field(description="The objects the redeploy removed.")
    kept: list[str] = Field(description="The objects the redeploy left in place.")
    unchanged_count: int = Field(description="The number of services that needed no change.")
    unpinned: list[str] = Field(description="The image references sent without a digest.")
    failed_object: str | None = Field(description="The object the sequence stopped at, if any.")
    interrupted: bool = Field(description="Whether the operation was interrupted.")
    warnings: list[str] = Field(description="The warnings of the published port check.")


def _stack(item: ManagedStack) -> SwarmStackModel:
    return SwarmStackModel(
        name=item.name,
        origin=item.origin,
        status=item.status,
        last_operation=item.last_operation,
        last_outcome=item.last_outcome,
        last_operation_at=item.last_operation_at,
        last_deployed_at=item.last_deployed_at,
        changed_since_deploy=item.changed_since_deploy,
    )


def _orphans_refused() -> JSONResponse:
    return problem(
        HTTPStatus.BAD_REQUEST,
        HTTPStatus.BAD_REQUEST.phrase,
        reason=ReasonCode.INVALID.value,
        fields=[{"loc": ["body", "remove_orphans"], "msg": "No JSON route removes a service."}],
    )


def _service(service: ManagedService) -> SwarmStackServiceModel:
    return SwarmStackServiceModel(
        id=service.id or None,
        name=service.name,
        mode=service.mode or None,
        running=service.running,
        desired=service.desired,
        completed=service.completed,
        image=service.image or None,
        deployed=service.deployed,
    )


def _names(members: StackMembers) -> list[str]:
    return [member.name for member in members.items]


def _detail(detail: ManagedStackDetail) -> SwarmStackDetailModel:
    return SwarmStackDetailModel(
        **_stack(detail.stack).model_dump(),
        compose_file=detail.compose_file,
        compose_file_digest=detail.compose_file_digest,
        deployed_file_digest=detail.deployed_file_digest,
        resolved_digest=detail.resolved_digest,
        variables=[variable_model(variable) for variable in detail.variables],
        files=[file_model(view) for view in detail.files],
        services=[_service(service) for service in detail.services],
        services_not_in_file=[_service(service) for service in detail.not_in_file],
        networks=_names(detail.networks),
        configs=_names(detail.configs),
        secrets=_names(detail.secrets),
        members_more=detail.networks.more + detail.configs.more + detail.secrets.more,
        hidden_members=detail.hidden_members,
        members_available=detail.members_available,
        can_write=detail.can_write,
    )


def _line(line: PlanLine) -> SwarmStackPlanLineModel:
    return SwarmStackPlanLineModel(action=line.action, kind=line.kind, name=line.name)


def _move(move: ImageMove) -> SwarmImageMoveModel:
    return SwarmImageMoveModel(
        service=move.service, image_before=move.current, image_after=move.target
    )


def _plan(plan: SwarmRedeployConfirmation) -> SwarmStackPlanModel:
    lines = (
        *plan.networks_create,
        *plan.configs_create,
        *plan.secrets_create,
        *plan.services_create,
        *plan.services_update,
        *plan.services_unchanged,
        *plan.services_remove,
        *plan.configs_remove,
        *plan.secrets_remove,
        *plan.networks_remove,
        *plan.services_kept,
        *plan.objects_kept,
    )
    return SwarmStackPlanModel(
        expected_file_digest=plan.expected_file_digest,
        expected_inputs_digest=plan.expected_inputs_digest or None,
        expected_plan=plan.expected_plan,
        remove_orphans=plan.remove_orphans,
        lines=[_line(line) for line in lines],
        jobs_rerun=list(plan.jobs_rerun),
        image_moves=[_move(move) for move in plan.image_moves],
        unpinned=list(plan.unpinned),
        adopted_first_redeploy=plan.adopted_first_redeploy,
        changed_since_deploy=plan.changed_since_deploy,
        warnings=list(plan.warnings),
    )


def _outcome(outcome: SwarmStackOutcome) -> SwarmStackOutcomeModel:
    return SwarmStackOutcomeModel(
        name=outcome.name,
        operation=outcome.operation,
        status=outcome.status,
        created=list(outcome.created),
        updated=list(outcome.updated),
        removed=list(outcome.removed),
        kept=list(outcome.kept),
        unchanged_count=len(outcome.unchanged),
        unpinned=list(outcome.unpinned),
        failed_object=outcome.failed_object,
        interrupted=outcome.interrupted,
        warnings=list(outcome.warnings),
    )


def _choices(given: Choices) -> dict[str, CredentialChoice]:
    return {reference: choice.choice() for reference, choice in given.items()}


def _location(key: str) -> list[str | int]:
    return [] if key == "stack" else ["compose", key]


async def _references(
    error: StackRejected, principal: Principal, stacks: StackServices, environment_id: int
) -> list[dict[str, object]]:
    found: list[dict[str, object]] = []
    for reference, message in error.fields.items():
        try:
            offers = await stacks.queries.credential_offers(principal, environment_id, [reference])
        except ProductError:
            offers = ()
        candidates = [
            {"id": candidate.id, "name": candidate.name}
            for offer in offers
            for candidate in offer.candidates
        ]
        found.append({"reference": reference, "message": message, "candidates": candidates})
    return found


async def _rejected(
    error: StackRejected, principal: Principal, stacks: StackServices, environment_id: int
) -> Refusal:
    if error.reason in CHOICE_REASONS:
        references = await _references(error, principal, stacks, environment_id)
        return HTTPStatus.CONFLICT, str(error), {"reason": error.reason, "references": references}
    if error.reason == "secrets_unreadable":
        return HTTPStatus.CONFLICT, str(error), {"reason": error.reason}
    extra: dict[str, object] = {
        "reason": error.reason,
        "fields": [{"loc": _location(key), "msg": text} for key, text in error.fields.items()],
    }
    if error.findings:
        extra["findings"] = [asdict(finding) for finding in error.findings]
    if error.stderr:
        extra["stderr"] = error.stderr
    if error.warnings:
        extra["warnings"] = list(error.warnings)
    if error.reason == "restricted":
        status = HTTPStatus.FORBIDDEN
    elif error.reason in CONFLICT_REASONS:
        status = HTTPStatus.CONFLICT
    else:
        status = HTTPStatus.BAD_REQUEST
    return status, status.phrase, extra


def _failed(error: StackOperationFailed) -> Refusal:
    reason = error.reason
    if reason in CONFLICT_FAILURES:
        status = HTTPStatus.CONFLICT
    elif reason in UNAVAILABLE_FAILURES:
        status = HTTPStatus.SERVICE_UNAVAILABLE
    elif reason == "restricted":
        status = HTTPStatus.FORBIDDEN
    else:
        status = HTTPStatus.BAD_GATEWAY
    extra: dict[str, object] = {"reason": reason}
    if isinstance(error.result, SwarmStackOutcome) and error.result.failed_object:
        extra["failed_object"] = error.result.failed_object
    if error.progress:
        extra["progress"] = error.progress
    return status, str(error), extra


async def _refusal(
    error: ProductError, principal: Principal, stacks: StackServices, environment_id: int
) -> Refusal | None:
    match error:
        case StackRejected():
            return await _rejected(error, principal, stacks, environment_id)
        case StackOperationFailed():
            return _failed(error)
        case ComposeNotReady():
            extra: dict[str, object] = {
                "reason": error.reason,
                "installed": error.installed,
                "required": error.required,
            }
            return HTTPStatus.SERVICE_UNAVAILABLE, str(error), extra
        case StackBusy():
            return HTTPStatus.SERVICE_UNAVAILABLE, str(error), {"reason": error.reason}
        case PreexistingObjects():
            extra = {"reason": error.reason, "objects": list(error.objects)}
            return HTTPStatus.CONFLICT, str(error), extra
        case StackError():
            return HTTPStatus.CONFLICT, str(error), {"reason": error.reason}
        case TooManyStackJobs():
            return HTTPStatus.TOO_MANY_REQUESTS, str(error), {"reason": "too_many_operations"}
        case ContainerListTooLarge() | NetworkListTooLarge() | VolumeListTooLarge():
            return HTTPStatus.SERVICE_UNAVAILABLE, str(error), {}
        case _:
            return common_refusal(
                error, lambda busy: stacks.swarm_actions.describe_busy(busy, principal)
            )


async def _attempt[T](
    call: Callable[[], Awaitable[T]],
    principal: Principal,
    stacks: StackServices,
    environment_id: int,
) -> T | JSONResponse:
    async def refuse(error: ProductError) -> Refusal | None:
        return await _refusal(error, principal, stacks, environment_id)

    return await attempt(call, refuse)


_PLAN_REFUSALS: Final = (
    ReasonCode.INVALID,
    ReasonCode.INVALID_COMPOSE,
    ReasonCode.PORT_RANGE_TOO_LARGE,
    ReasonCode.REFUSED_CONSTRUCT,
    ReasonCode.SECRET_IN_CONFIG,
)
_PLAN_CONFLICTS: Final = (
    ReasonCode.CREDENTIAL_CHOICE_REQUIRED,
    ReasonCode.CREDENTIAL_UNAVAILABLE,
    ReasonCode.NETWORK_DIFFERS,
    ReasonCode.PORT_IN_USE,
    ReasonCode.PREEXISTING_OBJECTS,
    ReasonCode.SECRETS_UNREADABLE,
)
_COMPOSE_UNAVAILABLE: Final = (
    ReasonCode.COMPOSE_BUSY,
    ReasonCode.COMPOSE_UNAVAILABLE,
    ReasonCode.COMPOSE_VERSION_UNSUPPORTED,
    *HOST_FAILURES,
)
_NOT_FOUND = error_response(
    "The environment is not visible to the user or is not a Swarm manager, or the name is not "
    "a stack that dockmin manages in it, or the user may not see it"
)
_UNREAD = error_response("The host is unavailable", *HOST_FAILURES)
_DETAIL_RESPONSES: Final[Responses] = {
    401: UNAUTHORIZED,
    404: _NOT_FOUND,
    422: error_response("A parameter outside its bounds"),
    503: _UNREAD,
}
_LIST_RESPONSES: Final[Responses] = {**_DETAIL_RESPONSES, 400: BAD_CURSOR}


def _write_responses(*conflict: ReasonCode, redeploy: bool) -> Responses:
    declared: Responses = {
        401: UNAUTHORIZED,
        400: error_response(
            "A file or variables the checks refuse, or a published port range too large to check",
            *_PLAN_REFUSALS,
        ),
        403: error_response(
            "The user may read the stack but not change it, or a restriction refuses a service",
            ReasonCode.RESTRICTED,
        ),
        404: _NOT_FOUND,
        409: error_response(
            "A conflict: a credential choice is needed, an existing object differs from the "
            "file or a published port is held, or the stack changed since it was planned",
            *conflict,
        ),
        422: error_response(
            "A parameter or body outside its bounds, an unknown field or a malformed digest"
        ),
        503: error_response(
            "The host is unavailable, Compose is unavailable or too old, the server is busy, or "
            "the outcome is unknown",
            *_COMPOSE_UNAVAILABLE,
        ),
    }
    if redeploy:
        declared[429] = error_response(
            "The running stack operation limits are reached", ReasonCode.TOO_MANY_OPERATIONS
        )
        declared[502] = error_response(
            "Docker refused a step of the redeploy; `failed_object` names the object",
            ReasonCode.CREDENTIALS,
            ReasonCode.ENGINE,
            ReasonCode.ENGINE_REJECTED,
            ReasonCode.UNSUPPORTED,
        )
    return declared


_PLAN_RESPONSES: Final = _write_responses(*_PLAN_CONFLICTS, redeploy=False)
_REDEPLOY_RESPONSES: Final = _write_responses(
    *_PLAN_CONFLICTS,
    ReasonCode.CHANGED_SINCE_REVIEW,
    ReasonCode.OBJECT_BUSY,
    ReasonCode.SELF_IDENTITY_INCOMPLETE,
    ReasonCode.SELF_PROTECTED,
    redeploy=True,
)


@router.get(
    "",
    response_model=SwarmStackPageModel,
    **operation(
        Role.ANY_USER,
        "List managed Swarm stacks",
        "Return a page of the Swarm stacks dockmin manages in a Swarm environment, that the "
        "token's user may see, ordered by name. Namespaces dockmin does not manage and Compose "
        "stacks are not listed.",
    ),
    responses=_LIST_RESPONSES,
)
async def list_swarm_stacks(
    principal: Token,
    environment_id: EnvironmentId,
    swarm: Swarm,
    stacks: Stacks,
    limit: Annotated[
        int, Query(ge=1, le=MAX_PAGE_SIZE, description=LIMIT_TEXT)
    ] = DEFAULT_PAGE_SIZE,
    cursor: Annotated[str | None, Query(max_length=MAX_CURSOR, description=CURSOR_TEXT)] = None,
    q: Annotated[
        str | None,
        Query(max_length=MAX_QUERY, description="A case-insensitive name substring."),
    ] = None,
) -> SwarmStackPageModel | JSONResponse:
    async def read() -> SwarmStackPageModel:
        page = await swarm.stacks.managed_page(
            principal, environment_id, limit=limit, cursor=cursor, q=q
        )
        return SwarmStackPageModel(
            items=[_stack(item) for item in page.items], next_cursor=page.next_cursor
        )

    return await _attempt(read, principal, stacks, environment_id)


@router.get(
    "/{name}",
    response_model=SwarmStackDetailModel,
    **operation(
        Role.ANY_USER,
        "Get a managed Swarm stack",
        "Return one managed Swarm stack with its file, variables, files and members. A "
        "namespace dockmin does not manage, a Compose stack's name and a stack the user may "
        "not see are not found. The value of a secret variable and the content of a secret "
        "file are null.",
    ),
    responses=_DETAIL_RESPONSES,
)
async def get_swarm_stack(
    principal: Token,
    environment_id: EnvironmentId,
    name: StackName,
    swarm: Swarm,
    stacks: Stacks,
) -> SwarmStackDetailModel | JSONResponse:
    async def read() -> SwarmStackDetailModel:
        detail = await swarm.stacks.managed_detail(principal, environment_id, name)
        if detail is None:
            raise ResourceNotFound("not found")
        return _detail(detail)

    return await _attempt(read, principal, stacks, environment_id)


@router.post(
    "/{name}/plan",
    response_model=SwarmStackPlanModel,
    **operation(
        Role.ANY_USER,
        "Plan a Swarm stack redeploy",
        "Return what a redeploy of the stored file would create, update or leave, and the three "
        "values a redeploy must carry. `remove_orphans: true` is refused. Nothing is changed. The "
        "published port check runs; a port another service holds is refused, and a port held by a "
        "container on the manager is a warning. A credential choice that is outstanding is "
        "answered 409 with `references`.",
    ),
    responses=_PLAN_RESPONSES,
)
async def plan_swarm_stack(
    principal: Token,
    environment_id: EnvironmentId,
    name: StackName,
    body: SwarmStackPlanRequest,
    swarm: Swarm,
    stacks: Stacks,
) -> SwarmStackPlanModel | JSONResponse:
    if body.remove_orphans:
        return _orphans_refused()

    async def plan() -> SwarmStackPlanModel:
        return _plan(
            await swarm.stacks.redeploy_confirmation(
                principal,
                environment_id,
                name,
                remove_orphans=False,
                choices=_choices(body.credential_choices),
                check_collisions=True,
            )
        )

    return await _attempt(plan, principal, stacks, environment_id)


@router.post(
    "/{name}/redeploy",
    response_model=SwarmStackOutcomeModel,
    **operation(
        Role.ANY_USER,
        "Redeploy a Swarm stack",
        "Redeploy a stack to the plan the caller reviewed, answering when the sequence has "
        "finished. Nothing runs unless the stored file still has `expected_file_digest`, the "
        "stored variables and files `expected_inputs_digest`, and the plan still has "
        "`expected_plan`; any difference is refused as `changed_since_review`. No service is "
        "removed: `remove_orphans: true` is refused. The only objects removed are a config or "
        "secret the plan replaces. The request holds one of the user's stack operation slots "
        "while it runs.",
    ),
    responses=_REDEPLOY_RESPONSES,
)
async def redeploy_swarm_stack(
    principal: Token,
    environment_id: EnvironmentId,
    name: StackName,
    body: SwarmStackRedeployRequest,
    stacks: Stacks,
) -> SwarmStackOutcomeModel | JSONResponse:
    if body.remove_orphans:
        return _orphans_refused()

    async def deploy() -> SwarmStackOutcomeModel:
        with stacks.jobs.reserve(principal):
            outcome = await stacks.swarm_actions.redeploy(
                principal,
                environment_id,
                name,
                expected_file_digest=body.expected_file_digest,
                expected_inputs_digest=body.expected_inputs_digest or "",
                expected_plan=body.expected_plan,
                remove_orphans=False,
                choices=_choices(body.credential_choices),
                check_collisions=True,
            )
        return _outcome(outcome)

    return await _attempt(deploy, principal, stacks, environment_id)
