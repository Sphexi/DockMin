"""JSON routes for automation rules: read, pause, resume, disable and run, by bearer token."""

import json
from collections.abc import Awaitable, Callable
from http import HTTPStatus
from typing import Annotated, Any, Final, Literal, NoReturn, Self

from fastapi import HTTPException, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.api.containers import Token
from app.api.job_models import (
    JobRunModel,
    JobRunPageModel,
    JobScheduleModel,
    run_model,
    schedule_model,
)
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
from app.auth.errors import ValidationFailed
from app.auth.principal import Principal
from app.db.repositories.pagination import MAX_PAGE_SIZE, InvalidCursorError
from app.scheduler.loop import SchedulerBusy
from app.services.automation_rules import RuleView, rule_digest
from app.services.environments import DEFAULT_PAGE_SIZE
from app.services.jobs import JobNotRunnable
from app.services.object_inspector import EnvironmentUnavailable, ObjectTooLarge
from app.web.identifiers import MAX_ID, PathId, QueryId
from app.wiring.providers.instance import Jobs

router = ApiRouter(prefix="/api/v1/rules", tags=["rules"])

MAX_SUBSYSTEM: Final = 64
DIGEST_PATTERN: Final = r"^[0-9a-f]{64}$"
DIGEST_REQUIRED: Final = "A real run needs expected_digest."
CHANGED_FIELD: Final = "job"


class RuleOwnerModel(BaseModel):
    """The user who created a rule."""

    id: int = Field(description="The owner's user id.")
    username: str | None = Field(description="The owner's current user name.")


class RuleWebhookModel(BaseModel):
    """A webhook rule's endpoint. The token is never returned; it is shown once, when issued."""

    prefix: str = Field(description="The 8 characters after `dkwh_` in the token.")
    state: str = Field(description="`active`, `revoked` or `revoked_by_recovery`.")
    issued_at: str = Field(
        description="UTC, `YYYY-MM-DDTHH:MM:SSZ`; when the current token was issued."
    )
    last_called_at: str | None = Field(
        description="UTC; the last accepted call; null when never called."
    )


class RuleModel(BaseModel):
    """An automation rule with its job's state; selector is null for an instance-wide rule."""

    id: int = Field(description="The rule id.")
    name: str = Field(description="The rule name.")
    subsystem: str = Field(description="The subsystem name.")
    environment_id: int | None = Field(
        description="The environment the rule acts on; null for a rule that acts on this instance."
    )
    environment_name: str | None = Field(description="The environment's current name.")
    selector: Any = Field(
        description="The stored target, parsed; an object, or null for a rule with no target."
    )
    target: str = Field(description="The target in words.")
    parameters: Any = Field(description="The rule's settings, as an object.")
    enabled: bool = Field(description="Whether the rule is enabled.")
    paused_until: str | None = Field(description="The pause in force; UTC, `YYYY-MM-DDTHH:MM:SSZ`.")
    state: str = Field(
        description="As the job `state`; `on_call` for a webhook rule with no call waiting."
    )
    schedule: JobScheduleModel = Field(
        description="When the rule fires; a webhook rule has kind `webhook`, an empty expression "
        "and the description `When called`."
    )
    next_run_at: str | None = Field(
        description="The next run; for a webhook rule, set while a call is waiting."
    )
    last_run: JobRunModel | None = Field(description="The newest run that was not a dry run.")
    supports_dry_run: bool = Field(description="Whether the subsystem supports a dry run.")
    subsystem_enabled: bool = Field(description="Whether the subsystem switch is on.")
    available: bool = Field(description="Whether this build implements the subsystem.")
    owner: RuleOwnerModel | None = Field(
        description="Present for an administrator's token only; null otherwise, and for a rule "
        "with no owner."
    )
    created_at: str = Field(description="UTC creation time.")
    updated_at: str = Field(description="UTC time of the last update.")
    digest: str = Field(
        description="SHA-256 of the target, the settings and the schedule. A real run names it as "
        "`expected_digest`."
    )
    webhook: RuleWebhookModel | None = Field(
        description="A `webhook-receiver` rule's URL state; null for every other rule."
    )


class RulePageModel(BaseModel):
    """One page of rules by id; next_cursor is null on the last page."""

    items: list[RuleModel] = Field(description="The rules of the page, by ascending id.")
    next_cursor: str | None = Field(
        description="The cursor of the next page; null on the last page."
    )


class PauseRequest(BaseModel):
    """How long to pause a rule."""

    model_config = ConfigDict(extra="forbid")

    duration: Literal["1h", "4h", "24h", "7d"] = Field(description="How long the pause lasts.")


class RunRequest(BaseModel):
    """A run now; a real run names the digest of the rule as reviewed."""

    model_config = ConfigDict(extra="forbid")

    dry_run: bool = Field(
        default=False,
        description="A dry run needs no `expected_digest` and may be asked of a disabled rule.",
    )
    expected_digest: str | None = Field(
        default=None,
        pattern=DIGEST_PATTERN,
        description="The `digest` of the rule as reviewed: 64 lower-case hexadecimal characters. "
        "A real run starts only if the rule's digest, read when the run is claimed, equals it.",
    )

    @model_validator(mode="after")
    def _digest_for_real_run(self) -> Self:
        if not self.dry_run and self.expected_digest is None:
            raise ValueError(DIGEST_REQUIRED)
        return self


class RunStartedModel(BaseModel):
    """The run a request started."""

    run_id: int = Field(description="The id of the run that started.")


def _structured(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError:
        return text


def _rule(view: RuleView, principal: Principal) -> RuleModel:
    rule = view.rule
    owner_id = rule.created_by_user_id
    return RuleModel(
        id=rule.id,
        name=rule.name,
        subsystem=rule.subsystem,
        environment_id=rule.environment_id,
        environment_name=view.environment_name,
        selector=_structured(rule.target_selector) if rule.target_selector else None,
        target=view.target,
        parameters=_structured(rule.parameters),
        enabled=rule.is_enabled,
        paused_until=view.paused_until,
        state=view.state,
        schedule=schedule_model(view.job, view.schedule),
        next_run_at=view.next_run_at,
        last_run=None if view.last_run is None else run_model(view.last_run),
        supports_dry_run=view.supports_dry_run,
        subsystem_enabled=view.subsystem_enabled,
        available=view.available,
        owner=(
            RuleOwnerModel(id=owner_id, username=view.owner)
            if principal.is_administrator and owner_id is not None
            else None
        ),
        created_at=rule.created_at,
        updated_at=rule.updated_at,
        digest=rule_digest(rule, view.job),
        webhook=(
            None
            if view.webhook is None
            else RuleWebhookModel(
                prefix=view.webhook.prefix,
                state=view.webhook.state,
                issued_at=view.webhook.issued_at,
                last_called_at=view.webhook.last_called_at,
            )
        ),
    )


def _problem(status: int, message: str, **extra: object) -> JSONResponse:
    body = {"error": {"status": status, "message": message, **extra}}
    return JSONResponse(body, status_code=status)


def _unprocessable(error: ValidationFailed, location: str) -> RequestValidationError:
    return RequestValidationError(
        [
            {"loc": (location, name), "msg": message, "type": "value_error"}
            for name, message in error.fields.items()
        ]
    )


def _invalid_cursor() -> NoReturn:
    raise HTTPException(status_code=HTTPStatus.BAD_REQUEST, detail="invalid cursor")


async def _attempt[T](call: Callable[[], Awaitable[T]]) -> T | JSONResponse:
    """Run a service call and answer its refusals; not found and denial propagate."""
    try:
        return await call()
    except ValidationFailed as error:
        if CHANGED_FIELD in error.fields:
            message = error.fields[CHANGED_FIELD]
            return _problem(HTTPStatus.CONFLICT, message, reason="changed_since_review")
        raise _unprocessable(error, "body") from None
    except SchedulerBusy as error:
        reason = error.reason if isinstance(error, JobNotRunnable) else "busy"
        return _problem(HTTPStatus.CONFLICT, str(error), reason=reason)
    except EnvironmentUnavailable as error:
        return _problem(HTTPStatus.SERVICE_UNAVAILABLE, str(error), reason=error.kind)
    except ObjectTooLarge as error:
        return _problem(HTTPStatus.SERVICE_UNAVAILABLE, str(error))


_RULE_NOT_FOUND = error_response("No such rule or run, or a rule the token's user may not see")
_LIST_RESPONSES: Final[Responses] = {
    400: BAD_CURSOR,
    401: UNAUTHORIZED,
    422: error_response("A parameter outside its bounds or an unknown `subsystem`"),
}
_ID_BOUNDS = f"An id outside 1 to {MAX_ID}"
_ITEM_RESPONSES: Final[Responses] = {
    401: UNAUTHORIZED,
    404: _RULE_NOT_FOUND,
    422: error_response(_ID_BOUNDS),
}
_RUNS_RESPONSES: Final[Responses] = {
    **_ITEM_RESPONSES,
    400: BAD_CURSOR,
    422: error_response(f"{_ID_BOUNDS} or a limit outside 1 to {MAX_PAGE_SIZE}"),
}
_FORBIDDEN_WRITE = error_response("The token's user lacks the access the change needs")
_HOST_UNREAD = error_response(
    "The host could not be read for the access check",
    *HOST_FAILURES,
)
_PAUSE_RESPONSES: Final[Responses] = {
    **_ITEM_RESPONSES,
    422: error_response(f"{_ID_BOUNDS} or an invalid body"),
}
_CHANGE_RESPONSES: Final[Responses] = {
    **_ITEM_RESPONSES,
    403: _FORBIDDEN_WRITE,
    503: _HOST_UNREAD,
}
_RUN_RESPONSES: Final[Responses] = {
    **_CHANGE_RESPONSES,
    409: error_response(
        "A run was refused, or the rule changed since it was reviewed",
        ReasonCode.AUTO_DISABLED,
        ReasonCode.BUSY,
        ReasonCode.CHANGED_SINCE_REVIEW,
        ReasonCode.DRY_RUN_UNSUPPORTED,
        ReasonCode.RULE_DISABLED,
        ReasonCode.RUNNING,
        ReasonCode.SUBSYSTEM_DISABLED,
        ReasonCode.UNAVAILABLE,
    ),
    422: error_response(
        f"{_ID_BOUNDS}, an unknown body key, or a real run without `expected_digest`"
    ),
}


@router.get(
    "",
    response_model=RulePageModel,
    **operation(
        Role.ANY_USER,
        "List rules",
        "Return a page of rules by ascending id: the caller's own, or every rule for an "
        "administrator.",
    ),
    responses=_LIST_RESPONSES,
)
async def list_rules(
    principal: Token,
    services: Jobs,
    limit: Annotated[
        int, Query(ge=1, le=MAX_PAGE_SIZE, description=LIMIT_TEXT)
    ] = DEFAULT_PAGE_SIZE,
    cursor: Annotated[str | None, Query(max_length=MAX_CURSOR, description=CURSOR_TEXT)] = None,
    subsystem: Annotated[
        str | None, Query(max_length=MAX_SUBSYSTEM, description="A subsystem name.")
    ] = None,
    environment_id: QueryId = None,
) -> RulePageModel:
    try:
        page = await services.rules.overview(
            principal,
            limit=limit,
            cursor=cursor,
            subsystem=subsystem,
            environment_id=environment_id,
        )
    except ValidationFailed as error:
        raise _unprocessable(error, "query") from None
    except InvalidCursorError:
        _invalid_cursor()
    return RulePageModel(
        items=[_rule(view, principal) for view in page.items], next_cursor=page.next_cursor
    )


@router.get(
    "/{rule_id}",
    response_model=RuleModel,
    **operation(Role.ANY_USER, "Get a rule", "Return one rule the caller may see."),
    responses=_ITEM_RESPONSES,
)
async def get_rule(rule_id: PathId, principal: Token, services: Jobs) -> RuleModel:
    return _rule(await services.rules.detail(principal, rule_id), principal)


@router.get(
    "/{rule_id}/runs",
    response_model=JobRunPageModel,
    **operation(
        Role.ANY_USER, "List the runs of a rule", "Return a page of the rule's runs, newest first."
    ),
    responses=_RUNS_RESPONSES,
)
async def list_rule_runs(
    rule_id: PathId,
    principal: Token,
    services: Jobs,
    limit: Annotated[
        int, Query(ge=1, le=MAX_PAGE_SIZE, description=LIMIT_TEXT)
    ] = DEFAULT_PAGE_SIZE,
    cursor: Annotated[str | None, Query(max_length=MAX_CURSOR, description=CURSOR_TEXT)] = None,
) -> JobRunPageModel:
    try:
        page = await services.rules.runs(principal, rule_id, limit=limit, cursor=cursor)
    except InvalidCursorError:
        _invalid_cursor()
    return JobRunPageModel(
        items=[run_model(run) for run in page.items], next_cursor=page.next_cursor
    )


@router.get(
    "/{rule_id}/runs/{run_id}",
    response_model=JobRunModel,
    **operation(
        Role.ANY_USER,
        "Get a rule run",
        "Return one run of the rule. A run of another job is not found.",
    ),
    responses=_ITEM_RESPONSES,
)
async def get_rule_run(
    rule_id: PathId, run_id: PathId, principal: Token, services: Jobs
) -> JobRunModel:
    _, run = await services.rules.run(principal, rule_id, run_id)
    return run_model(run)


@router.post(
    "/{rule_id}/pause",
    response_model=RuleModel,
    **operation(Role.ANY_USER, "Pause a rule", "Pause the rule for the chosen duration."),
    responses=_PAUSE_RESPONSES,
)
async def pause_rule(
    rule_id: PathId, body: PauseRequest, principal: Token, services: Jobs
) -> RuleModel | JSONResponse:
    async def act() -> RuleModel:
        await services.rules.pause(principal, rule_id, duration=body.duration)
        return _rule(await services.rules.detail(principal, rule_id), principal)

    return await _attempt(act)


@router.post(
    "/{rule_id}/resume",
    response_model=RuleModel,
    **operation(
        Role.ANY_USER,
        "Resume a rule",
        "Clear the rule's pause. Needs the access that enabling the rule needs. Takes no body.",
    ),
    responses=_CHANGE_RESPONSES,
)
async def resume_rule(
    rule_id: PathId, principal: Token, services: Jobs
) -> RuleModel | JSONResponse:
    async def act() -> RuleModel:
        await services.rules.resume(principal, rule_id)
        return _rule(await services.rules.detail(principal, rule_id), principal)

    return await _attempt(act)


@router.post(
    "/{rule_id}/disable",
    response_model=RuleModel,
    **operation(
        Role.ANY_USER, "Disable a rule", "Disable the rule; nothing is deleted. Takes no body."
    ),
    responses=_ITEM_RESPONSES,
)
async def disable_rule(
    rule_id: PathId, principal: Token, services: Jobs
) -> RuleModel | JSONResponse:
    async def act() -> RuleModel:
        await services.rules.disable(principal, rule_id)
        return _rule(await services.rules.detail(principal, rule_id), principal)

    return await _attempt(act)


@router.post(
    "/{rule_id}/run",
    response_model=RunStartedModel,
    status_code=HTTPStatus.ACCEPTED,
    **operation(
        Role.ANY_USER,
        "Start a rule run",
        "Start a run now. A real run starts only if the rule still matches `expected_digest` and "
        "needs the same write access to the target as `Run now`.",
    ),
    responses=_RUN_RESPONSES,
)
async def run_rule(
    rule_id: PathId, body: RunRequest, principal: Token, services: Jobs
) -> RunStartedModel | JSONResponse:
    async def act() -> RunStartedModel:
        run_id = await services.rules.run_now(
            principal, rule_id, dry_run=body.dry_run, expected_digest=body.expected_digest
        )
        return RunStartedModel(run_id=run_id)

    return await _attempt(act)
