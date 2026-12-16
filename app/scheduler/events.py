"""Detail the scheduler adds to the events it writes about a job."""

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final, Literal

from app.db.engine import Session
from app.db.repositories.activity_event import DetailValue
from app.db.repositories.automation_rule import AutomationRuleRepository
from app.db.repositories.clocked import Clock
from app.db.repositories.scheduled_job import ScheduledJob
from app.notifications.catalogue import JOB_UNSCHEDULED_ACTION
from app.services.activity import ActivityRecorder, SubsystemActor

type UnscheduledReason = Literal["serve_failed", "schedule_invalid", "schedule_exhausted"]

UNSCHEDULED_MESSAGES: Final[Mapping[str, str]] = MappingProxyType(
    {
        "serve_failed": "The scheduler could not start the job three times in a row.",
        "schedule_invalid": "The stored schedule cannot be read.",
        "schedule_exhausted": "The schedule has no further fire times.",
    }
)


async def rule_detail(db: Session, clock: Clock, job: ScheduledJob) -> dict[str, DetailValue]:
    """Return the rule's id and name, which an event keeps after the rule is deleted."""
    if job.rule_id is None:
        return {}
    detail: dict[str, DetailValue] = {"rule_id": job.rule_id}
    rule = await AutomationRuleRepository(db, clock).get(job.rule_id)
    if rule is not None:
        detail["rule_name"] = rule.name
    return detail


async def record_unscheduled(
    db: Session,
    clock: Clock,
    job: ScheduledJob,
    reason: UnscheduledReason,
    *,
    error: str | None = None,
) -> None:
    """Write the event of a job left with no next fire, in the transaction that clears the fire."""
    rule = await rule_detail(db, clock, job)
    name = rule.get("rule_name")
    detail: dict[str, DetailValue] = {
        "reason": reason,
        "message": UNSCHEDULED_MESSAGES[reason],
        "due_at": job.next_run_at,
        **rule,
    }
    if error is not None:
        detail["error"] = error
    await ActivityRecorder(db, clock).record_event(
        SubsystemActor(
            job.subsystem, job.rule_id, rule_name=name if isinstance(name, str) else None
        ),
        action=JOB_UNSCHEDULED_ACTION,
        target_type="scheduled_job",
        target_id=str(job.id),
        environment_id=job.environment_id,
        result="failure",
        detail=detail,
    )
