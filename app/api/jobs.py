"""JSON routes for scheduled jobs and their runs, read-only and authenticated by bearer token."""

from typing import Annotated, Final, Literal, NoReturn

from fastapi import Depends, HTTPException, Path, Query
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field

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
    FORBIDDEN_NOT_ADMINISTRATOR,
    LIMIT_TEXT,
    MAX_CURSOR,
    UNAUTHORIZED,
    ApiRouter,
    Responses,
    Role,
    error_response,
    operation,
)
from app.auth.dependencies import require_token_user
from app.auth.errors import ValidationFailed
from app.auth.principal import Principal
from app.db.repositories.pagination import MAX_PAGE_SIZE, MAX_ROW_ID, InvalidCursorError
from app.services.environments import DEFAULT_PAGE_SIZE
from app.services.jobs import JobView
from app.wiring.providers.instance import Jobs

router = ApiRouter(prefix="/api/v1/jobs", tags=["jobs"])

MAX_SUBSYSTEM = 64
MAX_KIND = 16

Token = Annotated[Principal, Depends(require_token_user)]
JobId = Annotated[int, Path(ge=1, le=MAX_ROW_ID)]
RunId = Annotated[int, Path(ge=1, le=MAX_ROW_ID)]


class JobRuleModel(BaseModel):
    """The automation rule a job belongs to."""

    id: int = Field(description="The rule id.")
    name: str | None = Field(description="The rule name.")


class JobModel(BaseModel):
    """A scheduled job with its state and latest run."""

    id: int = Field(description="The job id.")
    subsystem: str = Field(description="The subsystem name.")
    kind: Literal["system", "automation"] = Field(
        description="`automation` when the job belongs to an automation, `system` otherwise."
    )
    rule: JobRuleModel | None = Field(
        description="The automation the job belongs to; null for a job without one."
    )
    environment_id: int | None = Field(description="The environment the job acts on, if any.")
    schedule: JobScheduleModel = Field(description="When the job fires.")
    next_run_at: str | None = Field(
        description="UTC, `YYYY-MM-DDTHH:MM:SSZ`; null when no run is due."
    )
    state: str = Field(
        description="One of `running`, `scheduled`, `paused`, `rule_disabled`, `auto_disabled`, "
        "`subsystem_disabled`, `unavailable`, `unscheduled` and `on_call`. When several apply the "
        "first of `unavailable`, `subsystem_disabled`, `auto_disabled`, `rule_disabled`, "
        "`running`, `paused`, `unscheduled` or `on_call`, `scheduled` is shown."
    )
    running: bool = Field(description="A run is in progress in this process.")
    enabled: bool = Field(description="False after an automatic disable.")
    rule_enabled: bool | None = Field(
        description="Whether the automation is enabled; null for a job without an automation."
    )
    subsystem_enabled: bool = Field(description="Whether the subsystem switch is on.")
    available: bool = Field(description="Whether this build implements the subsystem.")
    supports_dry_run: bool = Field(description="Whether the subsystem supports a dry run.")
    overrun_policy: str = Field(description="`skip`, `queue` or `cancel_previous`.")
    catch_up: bool = Field(description="Whether missed runs are made up.")
    consecutive_failures: int = Field(description="The failed runs in a row.")
    failure_threshold: int | None = Field(
        description="The failures that disable the job; null when failures never disable it."
    )
    paused_until: str | None = Field(
        description="The pause in force, from the job or its automation."
    )
    last_run: JobRunModel | None = Field(
        description="The latest run that has a history row; null when none. Older than "
        "`last_run_at` when a later run left no row."
    )
    last_run_at: str | None = Field(
        description="Start of the latest run, recorded or not; UTC, `YYYY-MM-DDTHH:MM:SSZ`; null "
        "when the job has never run."
    )
    last_run_outcome: str | None = Field(
        description="The outcome of that run; null when the job has never run or the run is in "
        "progress."
    )


class JobPageModel(BaseModel):
    """One page of jobs; next_cursor is null on the last page."""

    items: list[JobModel] = Field(description="The jobs of the page, by ascending id.")
    next_cursor: str | None = Field(
        description="The cursor of the next page; null on the last page."
    )


class JobRunDetailModel(JobRunModel):
    """A run with the job it belongs to."""

    job: JobModel = Field(description="The job the run belongs to.")


NOT_FOUND_JOB = error_response("No such job or run")
_ID_BOUNDS = f"An id that is not a number from 1 to {MAX_ROW_ID}"
_LIST_RESPONSES: Final[Responses] = {
    400: BAD_CURSOR,
    401: UNAUTHORIZED,
    403: FORBIDDEN_NOT_ADMINISTRATOR,
    422: error_response(
        "A parameter outside its bounds: an unknown `subsystem` or `kind`, or a limit outside 1 "
        f"to {MAX_PAGE_SIZE}"
    ),
}
_ITEM_RESPONSES: Final[Responses] = {
    401: UNAUTHORIZED,
    403: FORBIDDEN_NOT_ADMINISTRATOR,
    404: NOT_FOUND_JOB,
    422: error_response(_ID_BOUNDS),
}
_RUNS_RESPONSES: Final[Responses] = {
    **_ITEM_RESPONSES,
    400: BAD_CURSOR,
    422: error_response(f"{_ID_BOUNDS}, or a limit outside 1 to {MAX_PAGE_SIZE}"),
}


def _job(view: JobView) -> JobModel:
    summary = view.summary
    job = summary.job
    return JobModel(
        id=job.id,
        subsystem=job.subsystem,
        kind="system" if job.rule_id is None else "automation",
        rule=(
            None if job.rule_id is None else JobRuleModel(id=job.rule_id, name=summary.rule_name)
        ),
        environment_id=summary.environment_id,
        schedule=schedule_model(job, view.schedule),
        next_run_at=job.next_run_at,
        state=view.state,
        running=view.running,
        enabled=job.is_enabled,
        rule_enabled=view.rule_enabled,
        subsystem_enabled=view.subsystem_enabled,
        available=view.available,
        supports_dry_run=view.supports_dry_run,
        overrun_policy=job.overrun_policy,
        catch_up=job.catch_up,
        consecutive_failures=job.consecutive_failures,
        failure_threshold=job.failure_threshold,
        paused_until=view.paused_until,
        last_run=None if summary.last_run is None else run_model(summary.last_run),
        last_run_at=view.last_run_at,
        last_run_outcome=view.last_run_outcome,
    )


def _unprocessable(error: ValidationFailed) -> RequestValidationError:
    return RequestValidationError(
        [
            {"loc": ("query", name), "msg": message, "type": "value_error"}
            for name, message in error.fields.items()
        ]
    )


def _invalid_cursor() -> NoReturn:
    raise HTTPException(status_code=400, detail="invalid cursor")


@router.get(
    "",
    response_model=JobPageModel,
    **operation(
        Role.ADMINISTRATOR, "List jobs", "Return a page of scheduled jobs by ascending id."
    ),
    responses=_LIST_RESPONSES,
)
async def list_jobs(
    principal: Token,
    services: Jobs,
    limit: Annotated[
        int, Query(ge=1, le=MAX_PAGE_SIZE, description=LIMIT_TEXT)
    ] = DEFAULT_PAGE_SIZE,
    cursor: Annotated[str | None, Query(max_length=MAX_CURSOR, description=CURSOR_TEXT)] = None,
    subsystem: Annotated[
        str | None, Query(max_length=MAX_SUBSYSTEM, description="A subsystem name.")
    ] = None,
    kind: Annotated[
        str | None, Query(max_length=MAX_KIND, description="`system` or `automation`.")
    ] = None,
) -> JobPageModel:
    try:
        page = await services.jobs.page(
            principal, limit=limit, cursor=cursor, subsystem=subsystem, kind=kind
        )
    except ValidationFailed as error:
        raise _unprocessable(error) from None
    except InvalidCursorError:
        _invalid_cursor()
    return JobPageModel(items=[_job(view) for view in page.items], next_cursor=page.next_cursor)


@router.get(
    "/-/runs/{run_id}",
    response_model=JobRunDetailModel,
    **operation(Role.ADMINISTRATOR, "Get a job run", "Return one run with its job."),
    responses=_ITEM_RESPONSES,
)
async def get_job_run(run_id: RunId, principal: Token, services: Jobs) -> JobRunDetailModel:
    view, run = await services.jobs.run(principal, run_id)
    return JobRunDetailModel(**run_model(run).model_dump(), job=_job(view))


@router.get(
    "/{job_id}",
    response_model=JobModel,
    **operation(Role.ADMINISTRATOR, "Get a job", "Return one job."),
    responses=_ITEM_RESPONSES,
)
async def get_job(job_id: JobId, principal: Token, services: Jobs) -> JobModel:
    return _job(await services.jobs.detail(principal, job_id))


@router.get(
    "/{job_id}/runs",
    response_model=JobRunPageModel,
    **operation(
        Role.ADMINISTRATOR,
        "List the runs of a job",
        "Return a page of the job's runs, newest first.",
    ),
    responses=_RUNS_RESPONSES,
)
async def list_job_runs(
    job_id: JobId,
    principal: Token,
    services: Jobs,
    limit: Annotated[
        int, Query(ge=1, le=MAX_PAGE_SIZE, description=LIMIT_TEXT)
    ] = DEFAULT_PAGE_SIZE,
    cursor: Annotated[str | None, Query(max_length=MAX_CURSOR, description=CURSOR_TEXT)] = None,
) -> JobRunPageModel:
    try:
        page = await services.jobs.runs(principal, job_id, limit=limit, cursor=cursor)
    except InvalidCursorError:
        _invalid_cursor()
    return JobRunPageModel(
        items=[run_model(run) for run in page.items], next_cursor=page.next_cursor
    )
