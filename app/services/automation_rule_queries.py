"""Reads of automation rules: pages, details, runs, held containers and waiting images."""

from collections.abc import Sequence
from datetime import timedelta
from typing import Final

from app.auth.errors import PermissionDenied, ResourceNotFound, ValidationFailed
from app.auth.principal import Principal
from app.db.engine import Session
from app.db.repositories.automation_rule import AutomationRule, AutomationRuleRepository
from app.db.repositories.clocked import Clock
from app.db.repositories.environment import EnvironmentRepository
from app.db.repositories.job_run import JobRun, JobRunRepository
from app.db.repositories.pagination import MAX_ROW_ID, Page
from app.db.repositories.replaced_image import ReplacedImageRepository
from app.db.repositories.user import UserRepository
from app.db.repositories.webhook import WebhookRepository
from app.scheduler.registry import HandlerRegistry
from app.services.activity import SUBSYSTEMS
from app.services.authorisation import Authoriser
from app.services.automation_rule_access import AutomationRuleAccess
from app.services.automation_rule_jobs import AutomationRuleJobs
from app.services.automation_rule_parameters import UPDATER, prune_hours
from app.services.automation_rule_views import (
    HeldContainer,
    RuleHolds,
    RuleView,
    describe_target,
    last_real_run,
)
from app.services.containers import ContainerService
from app.services.jobs import describe_schedule, effective_pause
from app.services.object_inspector import EnvironmentUnavailable, ObjectTooLarge
from app.services.replaced_images import WaitingSummary, summarise_waiting
from app.services.restart_holds import rule_holds
from app.services.webhooks import WEBHOOK_SUBSYSTEM, WebhookView

HOLDS_UNAVAILABLE: Final = "Held containers cannot be listed while the environment is unreachable."
HOLDS_SHOWN: Final = 50
RECENT_RUNS: Final = 5


class AutomationRuleQueries:
    """Lists and describes rules: an administrator sees every rule, a standard user their own."""

    def __init__(
        self,
        *,
        db: Session,
        rules: AutomationRuleRepository,
        access: AutomationRuleAccess,
        rule_jobs: AutomationRuleJobs,
        authoriser: Authoriser,
        subsystems: HandlerRegistry,
        clock: Clock,
        containers: ContainerService | None = None,
    ) -> None:
        self._db = db
        self._rules = rules
        self._access = access
        self._rule_jobs = rule_jobs
        self._runs = JobRunRepository(db, clock)
        self._webhooks = WebhookRepository(db, clock)
        self._authoriser = authoriser
        self._subsystems = subsystems
        self._clock = clock
        self._containers = containers

    async def page(
        self,
        actor: Principal,
        *,
        limit: int,
        cursor: str | None = None,
        subsystem: str | None = None,
    ) -> Page[AutomationRule]:
        """Return one page of rules by ascending id, limited to the caller's own unless admin."""
        if subsystem is not None and subsystem not in SUBSYSTEMS:
            raise ValidationFailed({"subsystem": "Choose a known subsystem."})
        return await self._rules.page(
            limit=limit,
            cursor=cursor,
            subsystem=subsystem,
            owner_id=None if actor.is_administrator else actor.user_id,
        )

    async def overview(
        self,
        actor: Principal,
        *,
        limit: int,
        cursor: str | None = None,
        subsystem: str | None = None,
        environment_id: int | None = None,
    ) -> Page[RuleView]:
        """Return one page of rules by ascending id with their job state and latest runs.

        Administrators see every rule; a standard user sees their own.
        """
        if subsystem is not None and subsystem not in SUBSYSTEMS:
            raise ValidationFailed({"subsystem": "Choose a known subsystem."})
        page = await self._rules.page(
            limit=limit,
            cursor=cursor,
            subsystem=subsystem,
            owner_id=None if actor.is_administrator else actor.user_id,
            environment_id=environment_id,
        )
        views = await self._views_of_visible(actor, page.items)
        return Page(views, page.next_cursor)

    async def overview_count(
        self,
        actor: Principal,
        *,
        subsystem: str | None = None,
        environment_id: int | None = None,
    ) -> int:
        """Count the rules overview lists for the same caller and filters, across all pages."""
        if subsystem is not None and subsystem not in SUBSYSTEMS:
            raise ValidationFailed({"subsystem": "Choose a known subsystem."})
        return await self._rules.count(
            subsystem=subsystem,
            owner_id=None if actor.is_administrator else actor.user_id,
            environment_id=environment_id,
        )

    async def origin_name(self, actor: Principal, rule_id: int) -> str:
        """Return the name of a rule the caller may see; ResourceNotFound otherwise."""
        return (await self._access.get(actor, rule_id)).name

    async def detail(
        self, actor: Principal, rule_id: int, *, with_dry_run: bool = True
    ) -> RuleView:
        """Return one rule the caller may see, with its last dry run unless told otherwise."""
        rule = await self._access.get(actor, rule_id)
        [view] = await self._views_of_visible(actor, [rule], with_dry_run=with_dry_run)
        return view

    async def runs(
        self, actor: Principal, rule_id: int, *, limit: int, cursor: str | None = None
    ) -> Page[JobRun]:
        """Return a rule's runs, newest first."""
        rule = await self._access.get(actor, rule_id)
        job = await self._rule_jobs.job_of(rule)
        return await self._runs.page(job.id, limit=limit, cursor=cursor)

    async def run(self, actor: Principal, rule_id: int, run_id: int) -> tuple[RuleView, JobRun]:
        """Return one run of the rule; a run of any other job is not found."""
        rule = await self._access.get(actor, rule_id)
        job = await self._rule_jobs.job_of(rule)
        found = await self._runs.get(run_id) if 1 <= run_id <= MAX_ROW_ID else None
        if found is None or found.scheduled_job_id != job.id:
            raise ResourceNotFound("not found")
        [view] = await self._views_of_visible(actor, [rule], with_dry_run=True)
        return view, found

    async def holds(self, actor: Principal, rule_id: int) -> RuleHolds:
        """Return the containers a restart-budget rule holds that the caller can see on the host.

        Newest hold first, the first 50 listed; `more` counts the rest of those on the host.
        Any other automation holds nothing.
        """
        rule = await self._access.get(actor, rule_id)
        environment_id = rule.environment_id
        held = await rule_holds(self._db, self._clock, rule)
        if environment_id is None or not held:
            return RuleHolds()
        if self._containers is None:
            return RuleHolds(note=HOLDS_UNAVAILABLE)
        try:
            listing = await self._containers.brief_listing(actor, environment_id)
        except (ResourceNotFound, PermissionDenied):
            return RuleHolds()
        except (EnvironmentUnavailable, ObjectTooLarge):
            return RuleHolds(note=HOLDS_UNAVAILABLE)
        listed = {container.id for container in listing.containers}
        kept = [hold for hold in held if hold.container_id in listed]
        return RuleHolds(
            containers=tuple(
                HeldContainer(
                    container_id=hold.container_id,
                    name=hold.name,
                    held_since=hold.held_since,
                    last_unhealthy_at=hold.last_unhealthy_at,
                )
                for hold in kept[:HOLDS_SHOWN]
            ),
            more=max(len(kept) - HOLDS_SHOWN, 0),
        )

    async def waiting_images(self, actor: Principal, rule_id: int) -> WaitingSummary | None:
        """Summarise the replaced images an updater rule is holding; None for any other rule."""
        rule = await self._access.get(actor, rule_id)
        if rule.subsystem != UPDATER:
            return None
        found = await ReplacedImageRepository(self._db, self._clock).waiting(rule)
        return summarise_waiting(found, timedelta(hours=prune_hours(rule.parameters)))

    async def _views_of_visible(
        self, actor: Principal, rules: Sequence[AutomationRule], *, with_dry_run: bool = False
    ) -> list[RuleView]:
        """Return the rules as shown to the actor; unchecked, so pass only rules the actor may see.

        An environment is marked visible, and an owner named, only as the actor may see them.
        """
        jobs = await self._rule_jobs.jobs_of(rules)
        dry_runs = (
            await self._runs.latest_dry_runs([job.id for job in jobs]) if with_dry_run else {}
        )
        recent = await self._runs.recent_outcomes([job.id for job in jobs], per_job=RECENT_RUNS)
        now = self._clock()
        switches: dict[str, bool] = {}
        environments: dict[int | None, str | None] = {}
        visible_environments: dict[int, bool] = {}
        owners: dict[int | None, str | None] = {}
        views: list[RuleView] = []
        for rule, job in zip(rules, jobs, strict=True):
            runs = recent[job.id]
            if rule.environment_id not in environments:
                environments[rule.environment_id] = await _environment_name(
                    self._db, self._clock, rule.environment_id
                )
            if rule.environment_id is not None and rule.environment_id not in visible_environments:
                visible_environments[rule.environment_id] = (
                    actor.is_administrator
                    or await self._authoriser.environment_visible(actor, rule.environment_id)
                )
            if actor.is_administrator and rule.created_by_user_id not in owners:
                owners[rule.created_by_user_id] = await self._username(rule.created_by_user_id)
            handler = self._subsystems.get(rule.subsystem)
            dry_run = dry_runs.get(job.id)
            views.append(
                RuleView(
                    rule=rule,
                    job=job,
                    state=await self._rule_jobs.state_of(rule, job, runs, now, switches),
                    schedule=describe_schedule(job),
                    target=describe_target(rule.target_selector),
                    environment_name=environments[rule.environment_id],
                    owner=owners[rule.created_by_user_id] if actor.is_administrator else None,
                    paused_until=effective_pause(job, rule, now),
                    last_run=last_real_run(runs),
                    recent=tuple(runs),
                    last_dry_run_id=None if dry_run is None else dry_run.id,
                    supports_dry_run=handler is not None and handler.supports_dry_run,
                    subsystem_enabled=switches[rule.subsystem],
                    available=handler is not None,
                    environment_visible=visible_environments.get(rule.environment_id or 0, False),
                    webhook=await self._webhook_of(rule),
                )
            )
        return views

    async def _webhook_of(self, rule: AutomationRule) -> WebhookView | None:
        if rule.subsystem != WEBHOOK_SUBSYSTEM:
            return None
        webhook = await self._webhooks.get(rule.id)
        return None if webhook is None else WebhookView.of(webhook)

    async def _username(self, user_id: int | None) -> str | None:
        if user_id is None:
            return None
        user = await UserRepository(self._db, self._clock).get(user_id)
        return None if user is None else user.username


async def _environment_name(db: Session, clock: Clock, environment_id: int | None) -> str | None:
    if environment_id is None:
        return None
    environment = await EnvironmentRepository(db, clock).get(environment_id)
    return None if environment is None else environment.name
