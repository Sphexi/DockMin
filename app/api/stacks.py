"""JSON routes for Compose stacks, authenticated by bearer token only."""

from collections.abc import Awaitable, Callable, Coroutine, Sequence
from dataclasses import asdict
from http import HTTPStatus
from typing import Annotated, Any, Final

from fastapi import Depends, HTTPException, Path, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from starlette.types import Message, Receive

from app.api.containers import CredentialChoiceModel, EnvironmentId, Token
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
from app.auth.errors import ProductError, ResourceNotFound, SelfProtected, ValidationFailed
from app.auth.principal import Principal
from app.db.repositories.pagination import MAX_PAGE_SIZE
from app.services.assembly import Stacks, StackServices
from app.services.containers import ContainerListTooLarge
from app.services.host_objects import NetworkListTooLarge, VolumeListTooLarge
from app.services.object_inspector import EnvironmentUnavailable, ObjectTooLarge
from app.services.object_locks import ObjectBusy
from app.services.pull_credentials import CredentialChoice
from app.services.stack_deploy import (
    ComposeNotReady,
    PreexistingObjects,
    StackBusy,
    StackError,
    StackOperationFailed,
    StackRejected,
)
from app.services.stack_document import (
    FILE_NAME,
    MAX_FILES,
    MAX_VARIABLES,
    STACK_NAME,
    CompanionFile,
    VariableInput,
)
from app.services.stack_jobs import TooManyStackJobs
from app.services.stack_queries import DEFAULT_PAGE_SIZE, MAX_NAME_CHARS
from app.services.stack_views import (
    MAX_CHOICES,
    FileView,
    StackDetail,
    StackOutcome,
    StackRow,
    VariableView,
    read_intake,
)

MAX_BODY_BYTES: Final = 256 * 1024
MAX_REFERENCE: Final = 512
SAFE_METHODS: Final = frozenset({"GET", "HEAD", "OPTIONS"})
CHOICE_REASONS: Final = frozenset({"credential_choice_required", "credential_unavailable"})
CONFLICT_REASONS: Final = frozenset(
    {"container_name_in_use", "port_in_use", "not_running", "file_in_use", "file_missing"}
)
DIGEST_PATTERN: Final = r"^[0-9a-f]{64}$"
OPTIONAL_DIGEST_PATTERN: Final = r"^([0-9a-f]{64})?$"
FIELD_ROW_PREFIX: Final = "variable-"
BODY_FIELDS: Final = frozenset(
    {"name", "compose_file", "variables", "expected_containers", "files", "content"}
)

type Handler = Callable[[Request], Coroutine[Any, Any, Response]]
type Refusal = tuple[int, str, dict[str, object]]


def _problem(status: int, message: str, **extra: object) -> JSONResponse:
    body = {"error": {"status": status, "message": message, **extra}}
    return JSONResponse(body, status_code=status)


def _rejection(error: ValidationFailed) -> JSONResponse:
    fields = [{"loc": ["query", name], "msg": text} for name, text in error.fields.items()]
    return _problem(HTTPStatus.BAD_REQUEST, HTTPStatus.BAD_REQUEST.phrase, fields=fields)


def _capped(receive: Receive) -> Receive:
    received = 0

    async def limited() -> Message:
        nonlocal received
        message = await receive()
        if message["type"] == "http.request":
            received += len(message.get("body", b""))
            if received > MAX_BODY_BYTES:
                raise HTTPException(status_code=HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        return message

    return limited


class StackRoute(APIRoute):
    """Refuses a body over the cap while it is read, and answers query errors the services raise."""

    def get_route_handler(self) -> Handler:
        handle = super().get_route_handler()

        async def guarded(request: Request) -> Response:
            if request.method not in SAFE_METHODS:
                declared = request.headers.get("content-length", "")
                if declared.isascii() and declared.isdigit() and int(declared) > MAX_BODY_BYTES:
                    raise HTTPException(status_code=HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
                request = Request(request.scope, _capped(request.receive))
            try:
                return await handle(request)
            except ValidationFailed as error:
                return _rejection(error)

        return guarded


router = ApiRouter(
    prefix="/api/v1/environments/{environment_id}/stacks",
    tags=["stacks"],
    route_class=StackRoute,
)


def _stack_name(name: Annotated[str, Path()]) -> str:
    if STACK_NAME.fullmatch(name) is None:
        raise ResourceNotFound("not found")
    return name


def _file_name(file: Annotated[str, Path()]) -> str:
    if FILE_NAME.fullmatch(file) is None:
        raise ResourceNotFound("not found")
    return file


StackName = Annotated[str, Depends(_stack_name)]
FileName = Annotated[str, Depends(_file_name)]
ImageReference = Annotated[str, StringConstraints(min_length=1, max_length=MAX_REFERENCE)]


class StackModel(BaseModel):
    """A managed stack as listed."""

    name: str = Field(description="The stack name.")
    origin: str = Field(description="`created` or `adopted`.")
    status: str = Field(
        description="The status recorded when the last operation ended: `active`, `partial`, "
        "`inactive`, `error` or `unknown`. It is not updated by changes made to the containers "
        "elsewhere."
    )
    last_operation: str | None = Field(
        description="`deploy`, `redeploy`, `start`, `stop`, `adopt` or `remove`."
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


class StackPageModel(BaseModel):
    """One page of stacks; next_cursor is null on the last page."""

    items: list[StackModel] = Field(description="The managed stacks of the page, by name.")
    next_cursor: str | None = Field(
        description="The cursor of the next page; null on the last page."
    )


class StackVariableModel(BaseModel):
    """A variable by name; the value of a secret is always null."""

    name: str = Field(description="The variable name.")
    secret: bool = Field(description="Whether the variable is secret.")
    value: str | None = Field(description="The value; null for a secret.")


class StackFileUseModel(BaseModel):
    """A place a stack's documents name a file: the Compose path and how the file is read."""

    path: str = Field(description="The Compose path.")
    role: str = Field(description="`env`, `source` or `compose`.")
    document: str | None = Field(
        description="Null for the stack's own file; otherwise the name of the companion Compose "
        "file that names it."
    )


class StackFileModel(BaseModel):
    """A companion file by name; size, digest and content of a secret file are always null."""

    name: str = Field(description="The file name.")
    secret: bool = Field(description="Whether the file is secret.")
    size: int | None = Field(description="The size in bytes; null for a secret file.")
    digest: str | None = Field(
        description="SHA-256 of the content, lower-case hexadecimal; null for a secret file."
    )
    content: str | None = Field(description="The file's text; null for a secret file.")
    used_as: list[StackFileUseModel] = Field(
        description="Each place a document names the file; empty when none does."
    )


class StackContainerModel(BaseModel):
    """A container of a service, listed only when the caller may see it."""

    id: str = Field(description="The full container id.")
    name: str = Field(description="The container name.")
    state: str = Field(description="The container state.")
    status: str = Field(description="The container's status text.")
    image: str = Field(description="The image reference.")


class StackServiceModel(BaseModel):
    """A service with the containers the caller may see; hidden counts the rest."""

    name: str = Field(description="The service name.")
    image: str | None = Field(description="The service's image reference.")
    declared: bool = Field(description="False for a service the file does not define.")
    containers: list[StackContainerModel] = Field(description="The containers the user may see.")
    hidden: int = Field(description="The number of containers the user may not see.")


class StackDetailModel(StackModel):
    """A stack with its file, variables and services.

    The services list only what the file declares when containers_available is false.
    """

    compose_file: str = Field(description="The stored Compose file.")
    compose_file_digest: str = Field(
        description="SHA-256 of the stored file, lower-case hexadecimal."
    )
    deployed_file_digest: str | None = Field(
        description="SHA-256 of the deployed file; null while none is recorded."
    )
    inputs_digest: str | None = Field(
        description="SHA-256 over the variables and files; null while none is recorded. A "
        "redeploy names it."
    )
    deployed_inputs_digest: str | None = Field(
        description="The inputs digest as last deployed; null while none is recorded."
    )
    resolved_digest: str | None = Field(
        description="SHA-256 of the resolved model; null while none is recorded."
    )
    variables: list[StackVariableModel] = Field(
        description="The variables by name; `value` is null for a secret."
    )
    services: list[StackServiceModel] = Field(description="The stack's services.")
    hidden_containers: int = Field(
        description="The containers of the project the user may not see."
    )
    containers_available: bool = Field(
        description="False when the host could not be read; the services then list only what "
        "the file declares."
    )
    can_write: bool = Field(description="Whether the user may change the stack.")
    files: list[StackFileModel] = Field(description="The companion files, by name.")


class StackServiceStateModel(BaseModel):
    """The containers of one service after an operation."""

    service: str = Field(description="The service name.")
    containers: int = Field(description="The number of containers.")
    running: int = Field(description="The number of running containers.")


class StackOutcomeModel(BaseModel):
    """What an operation did; message is product text and carries no Compose output."""

    operation: str = Field(description="`deploy`, `redeploy`, `start`, `stop` or `restart`.")
    message: str = Field(
        description="Product text such as `Deployed {name}.`; holds no Compose output."
    )
    status: str | None = Field(description="The recorded status.")
    events: int = Field(description="The Compose events seen.")
    exit_code: int | None = Field(description="The exit status of Docker Compose.")
    pulled: list[str] = Field(description="The image references pulled.")
    services: list[StackServiceStateModel] = Field(
        description="The containers of each service after the operation."
    )
    services_running: int = Field(description="The number of running services.")
    orphans_removed: int = Field(description="The number of orphan containers removed.")
    preexisting_after_deploy: list[str] = Field(
        description="Objects that already existed after the deploy."
    )
    interrupted: bool = Field(description="Whether the operation was interrupted.")


class StackActionModel(BaseModel):
    """The stack an operation ran on, what it did, and the collision warnings it raised."""

    name: str = Field(description="The stack name.")
    outcome: StackOutcomeModel = Field(description="What the operation did.")
    warnings: list[str] = Field(
        description="The warnings of the container name and port check, each once; empty for "
        "start, stop and restart."
    )


class StackVariableRequest(BaseModel):
    """A variable to set; a secret with no value keeps the value already stored."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="The variable name.")
    value: str | None = Field(
        default=None,
        description="The value; a variable that is not secret needs one, and a secret with none "
        "keeps its stored value.",
    )
    secret: bool = Field(default=False, description="Whether the variable is secret.")

    @model_validator(mode="after")
    def _plain_values_are_given(self) -> "StackVariableRequest":
        if not self.secret and self.value is None:
            raise ValueError("a variable that is not secret needs a value")
        return self


class StackFileEntryRequest(BaseModel):
    """A companion file to add with a new stack."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="The file name.")
    content: str = Field(description="The file's text.")
    secret: bool = Field(default=False, description="Whether the file is secret.")


class StackFileRequest(BaseModel):
    """A companion file to add or replace.

    A null content keeps the value of a secret file that is already stored. A given
    expected_inputs_digest binds the write to the stack's inputs digest from the detail, the
    empty text standing for a null one; null leaves the write unbound.
    """

    model_config = ConfigDict(extra="forbid")

    content: str | None = Field(
        description="The file's text. Null keeps the content of a secret file already stored, "
        "which stays secret; for any other file it is refused."
    )
    secret: bool = Field(default=False, description="Whether the file is secret.")
    expected_inputs_digest: str | None = Field(
        default=None,
        pattern=OPTIONAL_DIGEST_PATTERN,
        description="The stack's `inputs_digest` when the change began; the empty string stands "
        "for none. A different digest refuses the write. Null or absent leaves it unbound.",
    )


type Choices = dict[ImageReference, CredentialChoiceModel]
type Variables = list[StackVariableRequest]
type Files = list[StackFileEntryRequest]


class StackCreateRequest(BaseModel):
    """A new stack's name, file and variables, and the credential sets to pull its images with."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(
        description="The stack name: 1 to 63 lower-case letters, digits, `-` and `_`."
    )
    compose_file: str = Field(description="The Compose file text.")
    variables: Annotated[
        Variables,
        Field(
            max_length=MAX_VARIABLES,
            description=f"The variables to set; at most {MAX_VARIABLES}.",
        ),
    ] = Field(default_factory=list)
    files: Annotated[
        Files,
        Field(
            max_length=MAX_FILES,
            description=f"The companion files to add; at most {MAX_FILES}.",
        ),
    ] = Field(default_factory=list)
    credential_choices: Annotated[
        Choices,
        Field(
            max_length=MAX_CHOICES,
            description=f"Maps an image reference (1 to {MAX_REFERENCE} characters) to a "
            "credential choice: exactly one of `credential_set_id` and `anonymous`. "
            f"At most {MAX_CHOICES}.",
        ),
    ] = Field(default_factory=dict)


class StackRedeployRequest(BaseModel):
    """What the caller reviewed, and the changes to deploy.

    A null compose_file or variables keeps what is stored; a given variables list replaces the
    stored set. The new file and variables are stored only when the redeploy succeeds.
    """

    model_config = ConfigDict(extra="forbid")

    expected_file_digest: str = Field(
        pattern=DIGEST_PATTERN,
        description="The stored file's `compose_file_digest`: 64 lower-case hexadecimal digits. "
        "A different stored file refuses the redeploy.",
    )
    expected_inputs_digest: str | None = Field(
        pattern=DIGEST_PATTERN,
        description="The stack's `inputs_digest`; null when the detail returned null. Variables "
        "or files that changed since refuse the redeploy.",
    )
    expected_containers: str | None = Field(
        default=None,
        pattern=DIGEST_PATTERN,
        description="SHA-256 over the sorted container ids of the project, joined by line "
        "feeds. When given, a different set refuses the redeploy. Required with "
        "`remove_orphans`.",
    )
    compose_file: str | None = Field(
        default=None,
        description="A new file, used for the run and stored only if the redeploy succeeds; "
        "null keeps the stored file.",
    )
    variables: Annotated[
        Variables | None,
        Field(
            max_length=MAX_VARIABLES,
            description="The whole variable set, stored only if the redeploy succeeds; names "
            "left out are deleted. Null keeps the stored variables.",
        ),
    ] = None
    pull: bool = Field(default=False, description="Pull every image.")
    remove_orphans: bool = Field(
        default=False, description="Remove containers of services no longer in the file."
    )
    credential_choices: Annotated[
        Choices,
        Field(
            max_length=MAX_CHOICES,
            description="As in the create request.",
        ),
    ] = Field(default_factory=dict)


class StackRestartRequest(BaseModel):
    """Optionally binds the restart to the containers a confirmation showed."""

    model_config = ConfigDict(extra="forbid")

    expected_containers: str | None = Field(
        default=None,
        pattern=DIGEST_PATTERN,
        description="SHA-256 over the sorted container ids of the project, as in the redeploy "
        "request. When given, a different set refuses the restart and nothing runs.",
    )


def _inputs(items: Variables | None) -> tuple[VariableInput, ...] | None:
    if items is None:
        return None
    return tuple(
        VariableInput(item.name, item.value, item.secret, False, row)
        for row, item in enumerate(items)
    )


def _companions(items: Files) -> tuple[CompanionFile, ...]:
    return tuple(CompanionFile(item.name, item.content, item.secret) for item in items)


def _choices(given: Choices) -> dict[str, CredentialChoice]:
    return {reference: choice.choice() for reference, choice in given.items()}


def _stack(row: StackRow) -> StackModel:
    return StackModel(
        name=row.name,
        origin=row.origin,
        status=row.status,
        last_operation=row.last_operation,
        last_outcome=row.last_outcome,
        last_operation_at=row.last_operation_at,
        last_deployed_at=row.last_deployed_at,
        changed_since_deploy=row.changed_since_deploy,
    )


def _variable(variable: VariableView) -> StackVariableModel:
    return StackVariableModel(
        name=variable.name,
        secret=variable.secret,
        value=None if variable.secret else variable.value,
    )


def _file(view: FileView) -> StackFileModel:
    return StackFileModel(
        name=view.name,
        secret=view.secret,
        size=None if view.secret else view.size,
        digest=None if view.secret else view.digest,
        content=None if view.secret else view.content,
        used_as=[
            StackFileUseModel(path=use.path, role=use.role, document=use.document)
            for use in view.uses
        ],
    )


def _detail(detail: StackDetail) -> StackDetailModel:
    return StackDetailModel(
        **_stack(detail.row).model_dump(),
        compose_file=detail.compose_file,
        compose_file_digest=detail.compose_file_digest,
        deployed_file_digest=detail.deployed_file_digest,
        inputs_digest=detail.inputs_digest,
        deployed_inputs_digest=detail.deployed_inputs_digest,
        resolved_digest=detail.resolved_digest,
        variables=[_variable(variable) for variable in detail.variables],
        services=[
            StackServiceModel(
                name=service.name,
                image=service.image,
                declared=service.declared,
                containers=[
                    StackContainerModel(
                        id=container.id,
                        name=container.name,
                        state=container.state,
                        status=container.status,
                        image=container.image,
                    )
                    for container in service.containers
                ],
                hidden=service.hidden,
            )
            for service in detail.services
        ],
        hidden_containers=detail.hidden_containers,
        containers_available=detail.containers_available,
        can_write=detail.can_write,
        files=[_file(view) for view in detail.files],
    )


def _action(outcome: StackOutcome, earlier: Sequence[str] = ()) -> StackActionModel:
    return StackActionModel(
        name=outcome.name,
        warnings=list(dict.fromkeys((*earlier, *outcome.warnings))),
        outcome=StackOutcomeModel(
            operation=outcome.operation,
            message=outcome.message,
            status=outcome.status,
            events=outcome.events,
            exit_code=outcome.exit_code,
            pulled=list(outcome.pulled),
            services=[
                StackServiceStateModel(
                    service=state.service, containers=state.containers, running=state.running
                )
                for state in outcome.services
            ],
            services_running=outcome.services_running,
            orphans_removed=outcome.orphans_removed,
            preexisting_after_deploy=list(outcome.preexisting_after_deploy),
            interrupted=outcome.interrupted,
        ),
    )


def _location(key: str) -> list[str | int]:
    if key in BODY_FIELDS:
        return ["body", key]
    if key.startswith(FIELD_ROW_PREFIX):
        row, _, part = key.removeprefix(FIELD_ROW_PREFIX).partition("-")
        if row.isascii() and row.isdigit() and part in {"name", "value"}:
            return ["body", "variables", int(row), part]
    if key == "stack":
        return []
    if key == "file":
        return ["path", "file"]
    return ["compose", key]


async def _references(
    error: StackRejected, principal: Principal, services: StackServices, environment_id: int
) -> list[dict[str, object]]:
    found: list[dict[str, object]] = []
    for reference, message in error.fields.items():
        try:
            offers = await services.queries.credential_offers(
                principal, environment_id, [reference]
            )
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
    error: StackRejected, principal: Principal, services: StackServices, environment_id: int
) -> Refusal:
    if error.reason in CHOICE_REASONS:
        references = await _references(error, principal, services, environment_id)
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
    status = (
        HTTPStatus.SERVICE_UNAVAILABLE
        if error.reason == "outcome_unknown"
        else HTTPStatus.BAD_GATEWAY
    )
    extra: dict[str, object] = {
        "reason": error.reason,
        "exit_code": error.exit_code,
        "events": error.event_count,
        "progress": error.progress,
    }
    if error.stderr:
        extra["stderr"] = error.stderr
    return status, str(error), extra


async def _refusal(
    error: ProductError, principal: Principal, services: StackServices, environment_id: int
) -> Refusal | None:
    match error:
        case ObjectBusy():
            holder = asdict(services.actions.describe_busy(error, principal))
            return HTTPStatus.CONFLICT, str(error), {"reason": "object_busy", "holder": holder}
        case StackRejected():
            return await _rejected(error, principal, services, environment_id)
        case StackOperationFailed():
            return _failed(error)
        case ComposeNotReady():
            extra: dict[str, object] = {
                "reason": error.reason,
                "installed": error.installed,
                "required": error.required,
            }
            return HTTPStatus.SERVICE_UNAVAILABLE, str(error), extra
        case SelfProtected():
            return HTTPStatus.CONFLICT, str(error), {"reason": error.reason}
        case StackBusy():
            return HTTPStatus.SERVICE_UNAVAILABLE, str(error), {"reason": error.reason}
        case PreexistingObjects():
            extra = {"reason": error.reason, "objects": list(error.objects)}
            return HTTPStatus.CONFLICT, str(error), extra
        case StackError():
            return HTTPStatus.CONFLICT, str(error), {"reason": error.reason}
        case EnvironmentUnavailable():
            return HTTPStatus.SERVICE_UNAVAILABLE, str(error), {"reason": error.kind}
        case TooManyStackJobs():
            return HTTPStatus.TOO_MANY_REQUESTS, str(error), {"reason": "too_many_operations"}
        case (
            ContainerListTooLarge()
            | NetworkListTooLarge()
            | VolumeListTooLarge()
            | ObjectTooLarge()
        ):
            return HTTPStatus.SERVICE_UNAVAILABLE, str(error), {}
        case _:
            return None


async def _attempt[T](
    call: Callable[[], Awaitable[T]],
    principal: Principal,
    services: StackServices,
    environment_id: int,
    created: list[str] | None = None,
) -> T | JSONResponse:
    """Run a service call and answer the refusals it raises; any other error propagates.

    A name in `created` marks a stack that exists although the call failed, and the answer says so.
    """
    try:
        return await call()
    except ProductError as error:
        refusal = await _refusal(error, principal, services, environment_id)
        if refusal is None:
            raise
        status, message, extra = refusal
        if created:
            extra = {**extra, "stack_created": True, "stack": created[0]}
        return _problem(status, message, **extra)


_CHECK_REFUSALS: Final = (
    ReasonCode.BUILD_NOT_AVAILABLE,
    ReasonCode.IMAGE_MISSING,
    ReasonCode.INVALID,
    ReasonCode.INVALID_COMPOSE,
    ReasonCode.PORT_RANGE_TOO_LARGE,
    ReasonCode.REFUSED_CONSTRUCT,
    ReasonCode.TOO_LARGE,
)
_CHECK_CONFLICTS: Final = (
    ReasonCode.CONTAINER_NAME_IN_USE,
    ReasonCode.CREDENTIAL_CHOICE_REQUIRED,
    ReasonCode.CREDENTIAL_UNAVAILABLE,
    ReasonCode.FILE_MISSING,
    ReasonCode.OBJECT_BUSY,
    ReasonCode.PORT_IN_USE,
    ReasonCode.PREEXISTING_OBJECTS,
    ReasonCode.SECRETS_UNREADABLE,
)
_DEPLOY_FAILURES: Final = (
    ReasonCode.ADDRESS_REFUSED,
    ReasonCode.COMPOSE_FAILED,
    ReasonCode.HOST_UNRESOLVED,
)
_PULLING_FAILURES: Final = (*_DEPLOY_FAILURES, ReasonCode.PULL_FAILED)
_COMPOSE_UNAVAILABLE: Final = (
    ReasonCode.COMPOSE_BUSY,
    ReasonCode.COMPOSE_UNAVAILABLE,
    ReasonCode.COMPOSE_VERSION_UNSUPPORTED,
    *HOST_FAILURES,
)
_NOT_FOUND = error_response(
    "The environment or stack is not visible to the user, or the name is not a valid stack name"
)
_TOO_MANY = error_response(
    "The running stack operation limits are reached", ReasonCode.TOO_MANY_OPERATIONS
)
_UNREAD = error_response("The host is unavailable", *HOST_FAILURES)
_DETAIL_RESPONSES: Final[Responses] = {
    401: UNAUTHORIZED,
    404: _NOT_FOUND,
    422: error_response("A parameter outside its bounds"),
    503: _UNREAD,
}
_READ_RESPONSES: Final[Responses] = {**_DETAIL_RESPONSES, 400: BAD_CURSOR}


def _write_responses(
    *,
    refused: str | None = None,
    conflict: tuple[ReasonCode, ...],
    forbidden: tuple[ReasonCode, ...] = (ReasonCode.RESTRICTED,),
    failures: tuple[ReasonCode, ...] = _DEPLOY_FAILURES,
    operation_limits: bool = True,
) -> Responses:
    declared: Responses = {
        401: UNAUTHORIZED,
        403: error_response(
            "The user may read the stack but not change it, may not create stacks in the "
            "environment, or a standard user writes in a local socket environment, or a "
            "restriction refuses the request",
            *forbidden,
        ),
        404: _NOT_FOUND,
        409: error_response(
            "A conflict: the object is busy, the stack changed since it was reviewed, a "
            "credential choice is needed, or the stack contains the container dockmin runs in",
            *conflict,
        ),
        422: error_response(
            "A parameter or body outside its bounds, an unknown field, a non-secret variable "
            "without a value, or a malformed digest"
        ),
        502: error_response("Docker Compose or an image pull failed", *failures),
        503: error_response(
            "The host is unavailable, Compose is unavailable or too old, the server is busy, or "
            "the outcome is unknown",
            *_COMPOSE_UNAVAILABLE,
        ),
    }
    if refused is not None:
        declared[400] = error_response(refused, *_CHECK_REFUSALS)
    if operation_limits:
        declared[429] = _TOO_MANY
    return declared


_CREATE_RESPONSES: Final = _write_responses(
    refused="A name, file or variables the checks refuse, or a stack that builds images",
    conflict=(*_CHECK_CONFLICTS, ReasonCode.NAME_IN_USE),
    failures=_PULLING_FAILURES,
)
_REDEPLOY_RESPONSES: Final = _write_responses(
    refused="A file or variables the checks refuse, or a stack that builds images",
    conflict=(*_CHECK_CONFLICTS, ReasonCode.CHANGED_SINCE_REVIEW, ReasonCode.SELF_PROTECTED),
    failures=_PULLING_FAILURES,
)
_START_RESPONSES: Final = _write_responses(
    conflict=(ReasonCode.NOT_DEPLOYED, ReasonCode.OBJECT_BUSY)
)
_STOP_RESPONSES: Final = _write_responses(
    conflict=(ReasonCode.NOT_DEPLOYED, ReasonCode.OBJECT_BUSY, ReasonCode.SELF_PROTECTED)
)
_RESTART_RESPONSES: Final = _write_responses(
    conflict=(
        ReasonCode.CHANGED_SINCE_REVIEW,
        ReasonCode.NOT_DEPLOYED,
        ReasonCode.NOT_RUNNING,
        ReasonCode.OBJECT_BUSY,
        ReasonCode.SELF_PROTECTED,
    ),
    failures=(*_DEPLOY_FAILURES, ReasonCode.SERVICE_NAME_INVALID),
)
_PUT_FILE_RESPONSES: Final = _write_responses(
    refused="A stack that would no longer pass the checks with the file; its files are kept",
    conflict=(ReasonCode.CHANGED_SINCE_REVIEW, ReasonCode.OBJECT_BUSY),
    operation_limits=False,
)
_DELETE_FILE_RESPONSES: Final = _write_responses(
    conflict=(ReasonCode.CHANGED_SINCE_REVIEW, ReasonCode.FILE_IN_USE, ReasonCode.OBJECT_BUSY),
    forbidden=(),
    operation_limits=False,
)


@router.get(
    "",
    response_model=StackPageModel,
    **operation(
        Role.ANY_USER,
        "List stacks",
        "Return a page of the managed Compose stacks the token's user may see, ordered by name. "
        "Unmanaged projects and Swarm stacks are not listed.",
    ),
    responses=_READ_RESPONSES,
)
async def list_stacks(
    principal: Token,
    environment_id: EnvironmentId,
    services: Stacks,
    limit: Annotated[
        int, Query(ge=1, le=MAX_PAGE_SIZE, description=LIMIT_TEXT)
    ] = DEFAULT_PAGE_SIZE,
    cursor: Annotated[str | None, Query(max_length=MAX_CURSOR, description=CURSOR_TEXT)] = None,
    q: Annotated[
        str | None, Query(max_length=MAX_NAME_CHARS, description="A name substring.")
    ] = None,
) -> StackPageModel | JSONResponse:
    async def read() -> StackPageModel:
        page = await services.queries.page(
            principal,
            environment_id,
            limit=limit,
            cursor=cursor,
            q=q,
            include_unmanaged=False,
            live=False,
        )
        return StackPageModel(
            items=[_stack(row) for row in page.items], next_cursor=page.next_cursor
        )

    return await _attempt(read, principal, services, environment_id)


@router.get(
    "/{name}",
    response_model=StackDetailModel,
    **operation(
        Role.ANY_USER,
        "Get a stack",
        "Return one stack by name with its file, variables, files and services. A stack the user "
        "may not see is not found, and a Swarm stack's name is not found.",
    ),
    responses=_DETAIL_RESPONSES,
)
async def get_stack(
    principal: Token,
    environment_id: EnvironmentId,
    name: StackName,
    services: Stacks,
) -> StackDetailModel | JSONResponse:
    async def read() -> StackDetailModel:
        return _detail(await services.queries.detail(principal, environment_id, name))

    return await _attempt(read, principal, services, environment_id)


@router.post(
    "",
    status_code=HTTPStatus.CREATED,
    response_model=StackActionModel,
    **operation(
        Role.ANY_USER,
        "Create a stack",
        "Create a stack and deploy it, answering when the deployment has finished. The container "
        "name and port check runs before any image is pulled. Nothing is created while a "
        "credential choice is outstanding (409 with `references`). A refusal before the stack is "
        "stored creates nothing; a stack whose deployment fails exists afterwards with status "
        "`error`, and the failure answer carries `stack_created` and `stack`. A Compose file "
        "with a service that builds is refused. A name a Swarm stack or namespace uses is "
        "refused with `name_in_use`.",
    ),
    responses=_CREATE_RESPONSES,
)
async def create_stack(
    principal: Token,
    environment_id: EnvironmentId,
    body: StackCreateRequest,
    services: Stacks,
) -> StackActionModel | JSONResponse:
    created: list[str] = []

    async def make() -> StackActionModel:
        text = read_intake(pasted=body.compose_file, uploaded=None)
        choices = _choices(body.credential_choices)
        with services.jobs.reserve(principal):
            made = await services.actions.create(
                principal,
                environment_id,
                name=body.name,
                compose_text=text,
                variables=_inputs(body.variables),
                choices=choices,
                resolve_pulls=True,
                check_collisions=True,
                files=_companions(body.files),
                allow_builds=False,
            )
            created.append(made.name)
            outcome = await services.actions.deploy(
                principal,
                environment_id,
                made.name,
                choices=choices,
                check_collisions=True,
                allow_builds=False,
            )
        return _action(outcome, made.warnings)

    return await _attempt(make, principal, services, environment_id, created)


@router.post(
    "/{name}/redeploy",
    response_model=StackActionModel,
    **operation(
        Role.ANY_USER,
        "Redeploy a stack",
        "Redeploy a stack the caller reviewed, answering when the deployment has finished. "
        "Nothing runs unless the stored file still has `expected_file_digest`, the stored "
        "variables and files `expected_inputs_digest`, and, when given, the project's "
        "containers `expected_containers`. The container name and port check runs before any "
        "image is pulled. A stack whose file has a service that builds is refused. The `files` "
        "of a stack are changed with the file routes first.",
    ),
    responses=_REDEPLOY_RESPONSES,
)
async def redeploy_stack(
    principal: Token,
    environment_id: EnvironmentId,
    name: StackName,
    body: StackRedeployRequest,
    services: Stacks,
) -> StackActionModel | JSONResponse:
    async def deploy() -> StackActionModel:
        text = (
            None
            if body.compose_file is None
            else read_intake(pasted=body.compose_file, uploaded=None)
        )
        with services.jobs.reserve(principal):
            outcome = await services.actions.redeploy(
                principal,
                environment_id,
                name,
                expected_file_digest=body.expected_file_digest,
                expected_inputs_digest=body.expected_inputs_digest or "",
                expected_containers=body.expected_containers,
                pull=body.pull,
                remove_orphans=body.remove_orphans,
                choices=_choices(body.credential_choices),
                compose_text=text,
                variables=_inputs(body.variables),
                check_collisions=True,
                allow_builds=False,
            )
        return _action(outcome)

    return await _attempt(deploy, principal, services, environment_id)


@router.post(
    "/{name}/start",
    response_model=StackActionModel,
    **operation(
        Role.ANY_USER,
        "Start a stack",
        "Start the containers of a deployed stack. Takes no body and runs no container name and "
        "port check.",
    ),
    responses=_START_RESPONSES,
)
async def start_stack(
    principal: Token,
    environment_id: EnvironmentId,
    name: StackName,
    services: Stacks,
) -> StackActionModel | JSONResponse:
    async def start() -> StackActionModel:
        with services.jobs.reserve(principal):
            return _action(await services.actions.start(principal, environment_id, name))

    return await _attempt(start, principal, services, environment_id)


@router.post(
    "/{name}/stop",
    response_model=StackActionModel,
    **operation(
        Role.ANY_USER,
        "Stop a stack",
        "Stop the containers of a deployed stack. Takes no body. The stack that contains the "
        "container dockmin runs in is refused.",
    ),
    responses=_STOP_RESPONSES,
)
async def stop_stack(
    principal: Token,
    environment_id: EnvironmentId,
    name: StackName,
    services: Stacks,
) -> StackActionModel | JSONResponse:
    async def stop() -> StackActionModel:
        with services.jobs.reserve(principal):
            return _action(await services.actions.stop(principal, environment_id, name))

    return await _attempt(stop, principal, services, environment_id)


@router.post(
    "/{name}/restart",
    response_model=StackActionModel,
    **operation(
        Role.ANY_USER,
        "Restart a stack",
        "Stop the running services of a deployed stack and start them again, answering when it "
        "has finished. Services that are stopped stay stopped. The body is optional. The stack "
        "that contains the container dockmin runs in is refused.",
    ),
    responses=_RESTART_RESPONSES,
)
async def restart_stack(
    principal: Token,
    environment_id: EnvironmentId,
    name: StackName,
    services: Stacks,
    body: StackRestartRequest | None = None,
) -> StackActionModel | JSONResponse:
    async def restart() -> StackActionModel:
        with services.jobs.reserve(principal):
            return _action(
                await services.actions.restart(
                    principal,
                    environment_id,
                    name,
                    expected_containers=body.expected_containers if body else None,
                )
            )

    return await _attempt(restart, principal, services, environment_id)


@router.put(
    "/{name}/files/{file}",
    response_model=StackFileModel,
    **operation(
        Role.ANY_USER,
        "Add or replace a stack file",
        "Add a companion file or replace one. The whole stack is checked with the file and "
        "nothing is deployed. The write takes the stack's lock. `loc` of a refused name is "
        '`["path", "file"]`; of refused text, `["body", "content"]`.',
    ),
    responses=_PUT_FILE_RESPONSES,
)
async def put_stack_file(
    principal: Token,
    environment_id: EnvironmentId,
    name: StackName,
    file: FileName,
    body: StackFileRequest,
    services: Stacks,
) -> StackFileModel | JSONResponse:
    async def write() -> StackFileModel:
        try:
            view = await services.actions.write_file(
                principal,
                environment_id,
                name,
                file,
                content=body.content,
                secret=body.secret,
                expected_inputs_digest=body.expected_inputs_digest,
            )
        except StackRejected as rejected:
            if "name" in rejected.fields:
                rejected.fields = {
                    ("file" if key == "name" else key): text
                    for key, text in rejected.fields.items()
                }
            raise
        return _file(view)

    return await _attempt(write, principal, services, environment_id)


@router.delete(
    "/{name}/files/{file}",
    status_code=HTTPStatus.NO_CONTENT,
    response_class=Response,
    **operation(
        Role.ANY_USER,
        "Delete a stack file",
        "Delete a companion file while no document names it. Nothing is deployed. A name that "
        "is not a file of the stack is not found.",
    ),
    responses=_DELETE_FILE_RESPONSES,
)
async def delete_stack_file(
    principal: Token,
    environment_id: EnvironmentId,
    name: StackName,
    file: FileName,
    services: Stacks,
    expected_inputs_digest: Annotated[
        str | None,
        Query(
            pattern=OPTIONAL_DIGEST_PATTERN,
            description="The stack's `inputs_digest` when the change began; as for the PUT body.",
        ),
    ] = None,
) -> Response:
    async def remove() -> Response:
        await services.actions.remove_file(
            principal, environment_id, name, file, expected_inputs_digest=expected_inputs_digest
        )
        return Response(status_code=HTTPStatus.NO_CONTENT)

    return await _attempt(remove, principal, services, environment_id)
