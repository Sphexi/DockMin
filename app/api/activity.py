"""JSON route for the activity log: read-only, administrators only, bearer token."""

from datetime import UTC, datetime
from typing import Annotated, Final, Literal, NoReturn

from fastapi import Depends, HTTPException, Query
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field

from app.api.openapi_metadata import (
    BAD_CURSOR,
    CURSOR_TEXT,
    FORBIDDEN_NOT_ADMINISTRATOR,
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
from app.db.repositories.activity_event import ActivityFilter
from app.db.repositories.pagination import MAX_PAGE_SIZE, MAX_ROW_ID, InvalidCursorError
from app.logging import REQUEST_ID_PATTERN, REQUEST_ID_RULE
from app.services.activity_log import ActivityEventView
from app.services.environments import DEFAULT_PAGE_SIZE
from app.services.guards import require_administrator
from app.wiring.providers.instance import ActivityLog

router = ApiRouter(prefix="/api/v1/activity", tags=["activity"])

MAX_SUBSYSTEM: Final = 64
MAX_TARGET_ID: Final = 256
NAME_PATTERN: Final = r"^[a-z_]{1,64}$"
MAX_REQUEST_ID: Final = 256
REQUEST_ID_MESSAGE: Final = f"Use {REQUEST_ID_RULE}."
EARLIEST_TIME: Final = datetime(1970, 1, 1, tzinfo=UTC)
LATEST_TIME: Final = datetime(9999, 1, 1, tzinfo=UTC)
YEARS: Final = f"{EARLIEST_TIME.year} to {LATEST_TIME.year - 1}"


async def require_token_administrator(
    principal: Annotated[Principal, Depends(require_token_user)],
) -> Principal:
    """Return the bearer token's user if an administrator; answered before the query is read."""
    require_administrator(principal)
    return principal


Administrator = Annotated[Principal, Depends(require_token_administrator)]


class ActivityItemModel(BaseModel):
    """One event as stored, with the current names of its actor and environment."""

    id: int = Field(description="The event id.")
    occurred_at: str = Field(description="UTC, `YYYY-MM-DDTHH:MM:SSZ`.")
    category: str = Field(description="`authentication`, `user_action` or `automation`.")
    actor_type: str = Field(description="`user`, `subsystem` or `anonymous`.")
    actor_user_id: int | None = Field(description="The acting user's id; null for other actors.")
    actor_username: str | None = Field(description="The acting user's current name.")
    actor_subsystem: str | None = Field(description="The acting subsystem's name.")
    rule_id: int | None = Field(description="The automation the event was written for.")
    job_run_id: int | None = Field(description="The run the event was written under.")
    request_id: str | None = Field(
        description="The request id; null for subsystem rows and rows written outside a request."
    )
    environment_id: int | None = Field(description="The environment the event concerns.")
    environment_name: str | None = Field(description="The environment's current name.")
    target_type: str = Field(description="The kind of object acted on.")
    target_id: str | None = Field(description="The id of the object acted on.")
    action: str = Field(description="The action name.")
    result: str = Field(description="`success` or `failure`.")
    detail: dict[str, str | int | bool | None] = Field(
        description="A flat object; values are strings, numbers, booleans or null; `{}` when "
        "there is none."
    )
    summary: str = Field(
        description="The event as one plain sentence, for people. Its wording may change."
    )


class ActivityPageModel(BaseModel):
    """One page of events, newest first; next_cursor is null on the last page."""

    items: list[ActivityItemModel] = Field(description="The events of the page, newest first.")
    next_cursor: str | None = Field(
        description="The cursor of the next page; null on the last page."
    )


def _item(view: ActivityEventView) -> ActivityItemModel:
    event = view.event
    return ActivityItemModel(
        id=event.id,
        occurred_at=event.occurred_at,
        category=event.category,
        actor_type=event.actor_type,
        actor_user_id=event.actor_user_id,
        actor_username=view.actor_username,
        actor_subsystem=event.actor_subsystem,
        rule_id=event.rule_id,
        job_run_id=event.job_run_id,
        request_id=event.request_id,
        environment_id=event.environment_id,
        environment_name=view.environment_name,
        target_type=event.target_type,
        target_id=event.target_id,
        action=event.action,
        result=event.result,
        detail=dict(event.detail or {}),
        summary=view.summary.text,
    )


def _unprocessable(fields: dict[str, str]) -> RequestValidationError:
    return RequestValidationError(
        [
            {"loc": ("query", name), "msg": message, "type": "value_error"}
            for name, message in fields.items()
        ]
    )


def _out_of_range(moment: datetime) -> bool:
    try:
        return not EARLIEST_TIME <= moment.astimezone(UTC) < LATEST_TIME
    except (OverflowError, ValueError):
        return True


def _invalid_cursor() -> NoReturn:
    raise HTTPException(status_code=400, detail="invalid cursor")


def _criteria(
    *,
    category: Literal["authentication", "user_action", "automation"] | None,
    actor_type: Literal["user", "subsystem", "anonymous"] | None,
    user_id: int | None,
    subsystem: str | None,
    rule_id: int | None,
    job_run_id: int | None,
    environment_id: int | None,
    target_type: str | None,
    target_id: str | None,
    action: str | None,
    result: Literal["success", "failure"] | None,
    occurred_from: datetime | None,
    occurred_to: datetime | None,
    request_id: str | None,
) -> ActivityFilter:
    problems: dict[str, str] = {}
    if request_id is not None and REQUEST_ID_PATTERN.fullmatch(request_id) is None:
        problems["request_id"] = REQUEST_ID_MESSAGE
    for name, moment in (("from", occurred_from), ("to", occurred_to)):
        if moment is None:
            continue
        if moment.tzinfo is None:
            problems[name] = "Give a time with an offset, such as 2026-01-31T09:00:00Z."
        elif _out_of_range(moment):
            problems[name] = "Give a time between 1970 and 9998 (UTC)."
    if target_id is not None and target_type is None:
        problems["target_type"] = "A target id needs a target type."
    if target_type is not None and target_id is None and environment_id is None:
        problems["target_id"] = "A target type needs a target id or an environment."
    if problems:
        raise _unprocessable(problems)
    return ActivityFilter(
        category=category,
        actor_type=actor_type,
        actor_user_id=user_id,
        actor_subsystem=subsystem,
        rule_id=rule_id,
        environment_id=environment_id,
        target_type=target_type,
        target_id=target_id,
        result=result,
        occurred_from=occurred_from,
        occurred_to=occurred_to,
        action=action,
        job_run_id=job_run_id,
        request_id=request_id,
    )


@router.get(
    "",
    response_model=ActivityPageModel,
    **operation(
        Role.ADMINISTRATOR,
        "List activity events",
        "Return a page of events, newest first. Filters combine with AND; a filter left out does "
        "not constrain. `target_type` needs a `target_id` or an `environment_id`, and `target_id` "
        "needs a `target_type`. Reading writes no activity row. The administrator check is "
        "answered before the query is read.",
    ),
    responses={
        400: BAD_CURSOR,
        401: UNAUTHORIZED,
        403: FORBIDDEN_NOT_ADMINISTRATOR,
        422: error_response(
            "A value outside the parameter rules: a `request_id` outside its grammar, a time with "
            f"no offset or outside {YEARS}, an unknown `subsystem`, a `target_id` without "
            "`target_type`, or a `target_type` with neither `target_id` nor `environment_id`"
        ),
    },
)
async def list_activity(
    principal: Administrator,
    log: ActivityLog,
    category: Annotated[
        Literal["authentication", "user_action", "automation"] | None,
        Query(description="The event category."),
    ] = None,
    actor_type: Annotated[
        Literal["user", "subsystem", "anonymous"] | None,
        Query(description="The kind of actor."),
    ] = None,
    user_id: Annotated[
        int | None,
        Query(ge=1, le=MAX_ROW_ID, description=f"The acting user's id, 1 to {MAX_ROW_ID}."),
    ] = None,
    subsystem: Annotated[
        str | None,
        Query(
            max_length=MAX_SUBSYSTEM,
            description="A subsystem name; events whose `actor_subsystem` is this name.",
        ),
    ] = None,
    rule_id: Annotated[
        int | None,
        Query(
            ge=1,
            le=MAX_ROW_ID,
            description="Events whose `rule_id` is this automation; events of a deleted "
            "automation no longer match.",
        ),
    ] = None,
    job_run_id: Annotated[
        int | None,
        Query(ge=1, le=MAX_ROW_ID, description="Events written under this run."),
    ] = None,
    request_id: Annotated[
        str | None,
        Query(
            max_length=MAX_REQUEST_ID,
            description=f"Exact, case-sensitive match on the request id: {REQUEST_ID_RULE}. "
            "Events with no request id never match.",
        ),
    ] = None,
    environment_id: Annotated[
        int | None,
        Query(
            ge=1,
            le=MAX_ROW_ID,
            description="Events in the environment, and events that name it as their target but "
            "record no environment.",
        ),
    ] = None,
    target_type: Annotated[
        str | None,
        Query(pattern=NAME_PATTERN, description=f"The exact target type: `{NAME_PATTERN}`."),
    ] = None,
    target_id: Annotated[
        str | None,
        Query(
            min_length=1,
            max_length=MAX_TARGET_ID,
            description=f"The exact target id, 1 to {MAX_TARGET_ID} characters; needs a target "
            "type.",
        ),
    ] = None,
    action: Annotated[
        str | None,
        Query(pattern=NAME_PATTERN, description=f"The exact action name: `{NAME_PATTERN}`."),
    ] = None,
    result: Annotated[
        Literal["success", "failure"] | None, Query(description="The event result.")
    ] = None,
    occurred_from: Annotated[
        datetime | None,
        Query(
            alias="from",
            description="Events at or after this time: RFC 3339 with an offset, such as "
            f"`2026-01-31T09:00:00Z`, years {YEARS} (UTC).",
        ),
    ] = None,
    occurred_to: Annotated[
        datetime | None,
        Query(
            alias="to",
            description=f"Events before this time: RFC 3339 with an offset, years {YEARS} (UTC).",
        ),
    ] = None,
    limit: Annotated[
        int, Query(ge=1, le=MAX_PAGE_SIZE, description=LIMIT_TEXT)
    ] = DEFAULT_PAGE_SIZE,
    cursor: Annotated[str | None, Query(max_length=MAX_CURSOR, description=CURSOR_TEXT)] = None,
) -> ActivityPageModel:
    criteria = _criteria(
        category=category,
        actor_type=actor_type,
        user_id=user_id,
        subsystem=subsystem,
        rule_id=rule_id,
        job_run_id=job_run_id,
        environment_id=environment_id,
        target_type=target_type,
        target_id=target_id,
        action=action,
        result=result,
        occurred_from=occurred_from,
        occurred_to=occurred_to,
        request_id=request_id,
    )
    try:
        page = await log.page(principal, criteria, limit=limit, cursor=cursor)
    except InvalidCursorError:
        _invalid_cursor()
    except ValidationFailed as error:
        raise _unprocessable(
            {
                "subsystem" if name == "actor_subsystem" else name: message
                for name, message in error.fields.items()
            }
        ) from None
    return ActivityPageModel(
        items=[_item(view) for view in page.items], next_cursor=page.next_cursor
    )
