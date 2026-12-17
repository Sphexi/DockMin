"""Wiring for jobs, automation rules and webhooks."""

from dataclasses import dataclass

from app.auth.services import AuthRuntime
from app.db.engine import Session
from app.db.repositories.automation_rule import AutomationRuleRepository
from app.db.repositories.job_run import JobRunRepository
from app.db.repositories.scheduled_job import ScheduledJobRepository
from app.db.repositories.setting import SettingRepository
from app.db.repositories.user import UserRepository
from app.db.repositories.webhook import WebhookRepository
from app.scheduler.setup import SchedulerRuntime
from app.services.activity import ActivityRecorder
from app.services.automation_rule_access import AutomationRuleAccess
from app.services.automation_rule_additions import AutomationRuleAdditions
from app.services.automation_rule_jobs import AutomationRuleJobs
from app.services.automation_rule_panels import AutomationRulePanels
from app.services.automation_rule_previews import AutomationRulePreviews
from app.services.automation_rule_queries import AutomationRuleQueries
from app.services.automation_rules import AutomationRuleService
from app.services.engine_setup import EngineRuntime
from app.services.jobs import JobService
from app.services.object_inspector import EngineObjectInspector
from app.services.webhooks import AuthoriseWrite, WebhookCallLimiter, WebhookService
from app.wiring.access import AccessServices, build_history_detacher
from app.wiring.containers import build_container_queries


@dataclass(frozen=True, slots=True)
class JobServices:
    """The job and rule services for one request."""

    rules: AutomationRuleService
    access: AutomationRuleAccess
    queries: AutomationRuleQueries
    previews: AutomationRulePreviews
    panels: AutomationRulePanels
    additions: AutomationRuleAdditions
    jobs: JobService


def build_job_services(
    db: Session,
    runtime: AuthRuntime,
    access: AccessServices,
    scheduler: SchedulerRuntime,
    activity: ActivityRecorder,
    inspector: EngineObjectInspector | None = None,
    engine: EngineRuntime | None = None,
) -> JobServices:
    """Wire the job and rule services around the request's authoriser and recorder.

    Without an inspector the rule detail cannot read the host, so it lists no held containers.
    Without an Engine runtime a shutdown does not wait for a deletion.
    """
    clock = runtime.clock
    rules = AutomationRuleRepository(db, clock)
    jobs = ScheduledJobRepository(db, clock)
    settings = SettingRepository(db, clock)
    job_service = JobService(
        db=db,
        jobs=jobs,
        runs=JobRunRepository(db, clock),
        rules=rules,
        settings_repo=settings,
        subsystems=scheduler.handlers,
        scheduler=scheduler.scheduler,
        activity=activity,
        clock=clock,
    )
    authoriser, handlers = access.authoriser, scheduler.handlers
    rule_access = AutomationRuleAccess(
        db=db, rules=rules, authoriser=authoriser, subsystems=handlers, clock=clock
    )
    rule_jobs = AutomationRuleJobs(
        jobs=jobs, settings_repo=settings, subsystems=handlers, clock=clock
    )
    queries = AutomationRuleQueries(
        db=db,
        rules=rules,
        access=rule_access,
        rule_jobs=rule_jobs,
        authoriser=authoriser,
        subsystems=handlers,
        clock=clock,
        containers=(
            None if inspector is None else build_container_queries(db, runtime, access, inspector)
        ),
    )
    return JobServices(
        rules=AutomationRuleService(
            db=db,
            rules=rules,
            jobs=jobs,
            access=rule_access,
            rule_jobs=rule_jobs,
            authoriser=authoriser,
            activity=activity,
            clock=clock,
            wake=scheduler.scheduler.wake,
            job_service=job_service,
            history=build_history_detacher(db, clock, engine),
        ),
        access=rule_access,
        queries=queries,
        previews=AutomationRulePreviews(db=db, access=rule_access, queries=queries, clock=clock),
        panels=AutomationRulePanels(
            db=db,
            rules=rules,
            access=rule_access,
            rule_jobs=rule_jobs,
            authoriser=authoriser,
            subsystems=handlers,
            clock=clock,
        ),
        additions=AutomationRuleAdditions(
            db=db,
            rules=rules,
            access=rule_access,
            rule_jobs=rule_jobs,
            queries=queries,
            authoriser=authoriser,
            activity=activity,
            clock=clock,
        ),
        jobs=job_service,
    )


def build_webhook_service(
    db: Session,
    runtime: AuthRuntime,
    scheduler: SchedulerRuntime | None,
    *,
    limiter: WebhookCallLimiter,
    tls_enabled: bool,
    authorise_write: AuthoriseWrite | None = None,
) -> WebhookService:
    """Wire the webhook service; rotating needs authorise_write and is refused without it."""
    clock = runtime.clock
    return WebhookService(
        db=db,
        webhooks=WebhookRepository(db, clock),
        rules=AutomationRuleRepository(db, clock),
        jobs=ScheduledJobRepository(db, clock),
        users=UserRepository(db, clock),
        settings_repo=SettingRepository(db, clock),
        subsystems=None if scheduler is None else scheduler.handlers,
        limiter=limiter,
        activity=ActivityRecorder(db, clock),
        clock=clock,
        poke=(lambda: None) if scheduler is None else scheduler.scheduler.poke,
        tls_enabled=tls_enabled,
        authorise_write=authorise_write,
    )
