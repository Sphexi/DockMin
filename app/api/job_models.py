"""Response models shared by the job and automation rule JSON routes."""

from pydantic import BaseModel, Field

from app.db.repositories.job_run import JobRun
from app.db.repositories.scheduled_job import ScheduledJob


class JobScheduleModel(BaseModel):
    """When a job fires; description is the schedule in words."""

    kind: str = Field(description="`interval`, `cron` or `webhook`.")
    expression: str = Field(description="The schedule expression; empty for a webhook job.")
    time_zone: str = Field(description="The time zone the expression is read in.")
    description: str = Field(
        description="The schedule in words; a webhook job is described as `When called`."
    )


class JobRunModel(BaseModel):
    """One execution of a job. Message and detail are bounded and scrubbed when stored."""

    id: int = Field(description="The run id.")
    job_id: int = Field(description="The id of the job the run belongs to.")
    trigger: str = Field(
        description="`schedule`, `catch_up`, `queued`, `manual`, `dry_run` or `webhook`."
    )
    requested_by_user_id: int | None = Field(
        description="The administrator who asked for a manual or dry run."
    )
    scheduled_for: str | None = Field(description="The time the run was scheduled for.")
    started_at: str = Field(description="The time the run started.")
    finished_at: str | None = Field(
        description="The time the run finished; null while in progress."
    )
    outcome: str | None = Field(
        description="`success`, `partial`, `failure`, `skipped` or `interrupted`; null while in "
        "progress."
    )
    reason: str | None = Field(description="The reason recorded with the outcome.")
    message: str | None = Field(description="The message recorded with the outcome.")
    detail: dict[str, str | int | bool | None] = Field(
        description="A flat object; values are strings, numbers, booleans or null."
    )


class JobRunPageModel(BaseModel):
    """One page of runs, newest first; next_cursor is null on the last page."""

    items: list[JobRunModel] = Field(description="The runs of the page, newest first.")
    next_cursor: str | None = Field(
        description="The cursor of the next page; null on the last page."
    )


def schedule_model(job: ScheduledJob, description: str) -> JobScheduleModel:
    return JobScheduleModel(
        kind=job.schedule_kind,
        expression=job.schedule_expression,
        time_zone=job.time_zone,
        description=description,
    )


def run_model(run: JobRun) -> JobRunModel:
    return JobRunModel(
        id=run.id,
        job_id=run.scheduled_job_id,
        trigger=run.trigger,
        requested_by_user_id=run.requested_by_user_id,
        scheduled_for=run.scheduled_for,
        started_at=run.started_at,
        finished_at=run.finished_at,
        outcome=run.outcome,
        reason=run.reason,
        message=run.message,
        detail=dict(run.detail),
    )
