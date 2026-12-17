"""Automation rules: create, edit, switch and pause, each checked against the owner's access."""

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from functools import partial
from typing import Any, Final

from app.auth.errors import PermissionDenied, ResourceNotFound, ValidationFailed
from app.auth.principal import Principal
from app.db.engine import DatabaseError, Session
from app.db.repositories.automation_rule import AutomationRule, AutomationRuleRepository
from app.db.repositories.clocked import Clock, format_timestamp
from app.db.repositories.errors import DuplicateError, MissingReferenceError
from app.db.repositories.job_run import JobRunRepository
from app.db.repositories.object_storage_target import ObjectStorageTargetRepository
from app.db.repositories.replaced_image import ReplacedImageRepository
from app.db.repositories.scheduled_job import ScheduledJob, ScheduledJobRepository
from app.db.repositories.webhook import WebhookRepository
from app.scheduler.loop import SchedulerBusy
from app.services.access import ResourceKey, is_canonical_id
from app.services.activity import ActivityRecorder, audited, current_audit
from app.services.authorisation import Authoriser
from app.services.automation_rule_access import ADMINISTRATOR_ONLY, AutomationRuleAccess
from app.services.automation_rule_jobs import AutomationRuleJobs
from app.services.automation_rule_parameters import (
    TARGETED_SUBSYSTEMS,
    UPDATER,
    check_name,
    check_overrun,
    check_parameters,
    check_prune,
    check_schedule,
    check_selector,
    check_sync,
    normalised,
    prunes,
)
from app.services.automation_rule_views import rule_digest
from app.services.history_detach import HistoryDetacher, detached_note
from app.services.jobs import PAUSE_CHOICES, PAUSE_DURATIONS, JobService, RunGuard, after_commit
from app.services.restart_holds import HEALTH_CHECKER, RELEASED_ACTION, exhaustions, is_held
from app.services.updater_holds import release_rollbacks
from app.services.webhooks import WEBHOOK_SUBSYSTEM, IssuedWebhook, issue_token

TARGET_MISSING: Final = "That object storage target no longer exists."
MAX_RULES_PER_OWNER: Final = 50
NAME_TAKEN: Final = "You already have an automation with that name."
WEBHOOK_NEEDS_TOKEN: Final = "A webhook automation is created where its token can be shown."
TOO_MANY_RULES: Final = f"You can have at most {MAX_RULES_PER_OWNER} automations."
RULE_BUSY: Final = "This automation is running. Try again when the run ends."
CHANGED_SINCE_REVIEW: Final = "The automation changed since you reviewed it; nothing was deleted."
CHANGED_BEFORE_ENABLE: Final = (
    "The automation changed since you reviewed it; review it again to enable it."
)
CHANGED_BEFORE_RUN: Final = (
    "The automation changed since you reviewed it; review it again to run it."
)
NOT_HELD: Final = "This container is not held by this automation."


@dataclass(frozen=True, slots=True)
class CreatedRule:
    """A new rule; webhook holds the token of a webhook rule, which is shown once."""

    rule: AutomationRule
    webhook: IssuedWebhook | None


class RuleBusy(SchedulerBusy):
    """Raised when a rule cannot be deleted because a run of it has not finished."""

    def __init__(self, note: str = "") -> None:
        super().__init__(RULE_BUSY + note)


class AutomationRuleService:
    """Creates and changes rules; a rule's job is written in the same transaction as the rule.

    Rules start disabled. Administrators manage every rule; a standard user manages their own
    environment rules, and every write that can start work re-checks their access.
    """

    def __init__(
        self,
        *,
        db: Session,
        rules: AutomationRuleRepository,
        jobs: ScheduledJobRepository,
        access: AutomationRuleAccess,
        rule_jobs: AutomationRuleJobs,
        authoriser: Authoriser,
        activity: ActivityRecorder,
        clock: Clock,
        wake: Callable[[Iterable[int]], None],
        job_service: JobService,
        history: HistoryDetacher,
    ) -> None:
        self._history = history
        self._db = db
        self._rules = rules
        self._jobs = jobs
        self._access = access
        self._rule_jobs = rule_jobs
        self._runs = JobRunRepository(db, clock)
        self._webhooks = WebhookRepository(db, clock)
        self._job_service = job_service
        self._authoriser = authoriser
        self._activity = activity
        self._clock = clock
        self._wake = wake

    async def run_now(
        self,
        actor: Principal,
        rule_id: int,
        *,
        dry_run: bool = False,
        expected_updated_at: str | None = None,
        expected_digest: str | None = None,
    ) -> int:
        """Start a run of the rule outside its schedule and return the run's id.

        The owner and administrators may. A real run re-checks the caller's write access to the
        target; a dry run does not, since it changes nothing, and may be asked of a disabled rule.
        A real run given `expected_updated_at` or `expected_digest` starts only if the rule, read
        again when the run is claimed, still matches what the caller reviewed.
        """
        rule = await self._access.get(actor, rule_id)
        guard: RunGuard | None = None
        if not dry_run:
            await self._access.authorise_write(actor, rule)
            if expected_updated_at is not None or expected_digest is not None:
                guard = _reviewed(rule.id, expected_updated_at, expected_digest)
        return await self._job_service.run_rule_job(actor, rule, dry_run=dry_run, guard=guard)

    async def release_hold(self, actor: Principal, rule_id: int, container_id: str) -> None:
        """Release a held container so the rule's restart budget starts again; owner or admin.

        A caller without write access to the container is refused before anything is recorded.
        """
        rule = await self._access.get(actor, rule_id)
        environment_id = rule.environment_id
        if (
            rule.subsystem != HEALTH_CHECKER
            or environment_id is None
            or not is_canonical_id("container", container_id)
        ):
            raise ResourceNotFound("not found")
        await self._authoriser.require_access(
            actor, ResourceKey(environment_id, "container", container_id), "write"
        )
        await self._release_hold(actor, rule_id, container_id, environment_id=environment_id)

    async def create(
        self,
        actor: Principal,
        *,
        subsystem: str,
        name: str,
        environment_id: int | None,
        target_selector: str,
        parameters: Mapping[str, Any],
        schedule_kind: str,
        schedule_expression: str,
        time_zone: str = "UTC",
        overrun_policy: str | None = None,
    ) -> AutomationRule:
        """Create a disabled rule and its job; refuses a webhook rule, whose token would be lost."""
        if subsystem == WEBHOOK_SUBSYSTEM:
            raise ValidationFailed({"subsystem": WEBHOOK_NEEDS_TOKEN})
        created = await self.create_issuing(
            actor,
            subsystem=subsystem,
            name=name,
            environment_id=environment_id,
            target_selector=target_selector,
            parameters=parameters,
            schedule_kind=schedule_kind,
            schedule_expression=schedule_expression,
            time_zone=time_zone,
            overrun_policy=overrun_policy,
        )
        return created.rule

    @audited(
        action="automation_rule_created",
        target_type="automation_rule",
        environment_id=lambda a: a["environment_id"],
    )
    async def create_issuing(
        self,
        actor: Principal,
        *,
        subsystem: str,
        name: str,
        environment_id: int | None,
        target_selector: str,
        parameters: Mapping[str, Any],
        schedule_kind: str,
        schedule_expression: str,
        time_zone: str = "UTC",
        overrun_policy: str | None = None,
    ) -> CreatedRule:
        """Create a disabled rule and its job; refused where the caller could not act directly.

        A webhook rule also gets its webhook in the same transaction, and the token comes back
        once in the result.
        """
        handler = self._access.handler(subsystem)
        if not actor.is_administrator and not handler.requires_environment:
            raise PermissionDenied(ADMINISTRATOR_ONLY)
        if handler.requires_environment and environment_id is None:
            raise ValidationFailed({"environment": "Choose an environment."})
        clean_name = check_name(name)
        selector = check_selector(handler, target_selector)
        canonical, threshold = check_parameters(handler, parameters)
        check_prune(subsystem, canonical, selector, owner_is_administrator=actor.is_administrator)
        check_sync(subsystem, canonical, selector)
        schedule = check_schedule(handler, schedule_kind, schedule_expression, time_zone)
        policy = check_overrun(handler, overrun_policy)
        await self._access.authorise_target(actor, handler, environment_id, selector, canonical)
        with after_commit(self._db, partial(self._wake, ())):
            async with self._db.transaction():
                await self._require_target(subsystem, canonical)
                if await self._rules.count_for_owner(actor.user_id) >= MAX_RULES_PER_OWNER:
                    raise ValidationFailed({"rules": TOO_MANY_RULES})
                if await self._rules.name_taken(subsystem, actor.user_id, clean_name):
                    raise ValidationFailed({"name": NAME_TAKEN})
                try:
                    rule = await self._rules.insert(
                        name=clean_name,
                        subsystem=subsystem,
                        environment_id=environment_id,
                        target_selector=selector,
                        parameters=canonical,
                        is_enabled=False,
                        created_by_user_id=actor.user_id,
                    )
                except DuplicateError:
                    raise ValidationFailed({"name": NAME_TAKEN}) from None
                except MissingReferenceError:
                    raise ValidationFailed(
                        {"environment": "Choose an existing environment."}
                    ) from None
                await self._jobs.insert(
                    subsystem=subsystem,
                    rule_id=rule.id,
                    environment_id=environment_id,
                    schedule_kind=schedule.kind,
                    schedule_expression=schedule.expression,
                    time_zone=schedule.time_zone,
                    overrun_policy=policy,
                    catch_up=handler.catch_up,
                    failure_threshold=threshold or handler.failure_threshold,
                    next_run_at=None,
                )
                issued: IssuedWebhook | None = None
                if subsystem == WEBHOOK_SUBSYSTEM:

                    async def write(prefix: str, token_hash: str) -> None:
                        await self._webhooks.create(rule.id, prefix, token_hash)

                    issued = await issue_token(self._db, write)
                audit = current_audit()
                audit.target_id = str(rule.id)
                audit.detail.update(
                    subsystem=subsystem,
                    name=clean_name,
                    schedule_kind=schedule.kind,
                    schedule_expression=schedule.expression,
                    time_zone=schedule.time_zone,
                    overrun_policy=policy,
                )
                if issued is not None:
                    audit.detail["prefix"] = issued.prefix
        return CreatedRule(rule, issued)

    async def update(
        self,
        actor: Principal,
        rule_id: int,
        *,
        name: str,
        target_selector: str,
        parameters: Mapping[str, Any],
        schedule_kind: str,
        schedule_expression: str,
        time_zone: str,
        overrun_policy: str | None,
    ) -> AutomationRule:
        """Change a rule's name, target, parameters and schedule; its subsystem stays."""
        rule = await self._access.get(actor, rule_id)
        return await self._update(
            actor,
            rule_id,
            environment_id=rule.environment_id,
            name=name,
            target_selector=target_selector,
            parameters=parameters,
            schedule_kind=schedule_kind,
            schedule_expression=schedule_expression,
            time_zone=time_zone,
            overrun_policy=overrun_policy,
        )

    async def enable(
        self,
        actor: Principal,
        rule_id: int,
        *,
        expected_updated_at: str | None = None,
        expected_digest: str | None = None,
    ) -> None:
        """Enable a rule so its job runs on schedule, and re-enable the job if it auto-disabled.

        A given `expected_updated_at` or `expected_digest` binds the call to the rule as it was
        reviewed: a rule saved since, or whose digest differs, is refused.
        """
        rule = await self._access.get(actor, rule_id)
        await self._set_enabled(
            actor,
            rule_id,
            environment_id=rule.environment_id,
            enabled=True,
            expected_updated_at=expected_updated_at,
            expected_digest=expected_digest,
        )

    async def disable(self, actor: Principal, rule_id: int) -> None:
        """Disable a rule; its job stops firing and nothing is deleted."""
        rule = await self._access.get(actor, rule_id)
        await self._set_enabled(actor, rule_id, environment_id=rule.environment_id, enabled=False)

    async def pause(self, actor: Principal, rule_id: int, *, duration: str) -> None:
        """Pause a rule for 1h, 4h, 24h or 7d."""
        rule = await self._access.get(actor, rule_id)
        await self._set_paused(
            actor, rule_id, environment_id=rule.environment_id, duration=duration
        )

    async def resume(self, actor: Principal, rule_id: int) -> None:
        """Clear a rule's pause."""
        rule = await self._access.get(actor, rule_id)
        await self._set_paused(actor, rule_id, environment_id=rule.environment_id, duration=None)

    async def delete(self, actor: Principal, rule_id: int, *, expected_name: str) -> None:
        """Delete a rule, its job and the job's runs; owner or administrator.

        The rule is deleted only while its name is still expected_name, the one the caller
        reviewed, and not while a run of it is in flight. Activity events stay.
        """
        rule = await self._access.get(actor, rule_id)
        await self._delete(
            actor, rule_id, environment_id=rule.environment_id, expected_name=expected_name
        )

    async def _require_target(self, subsystem: str, canonical: str) -> None:
        if subsystem not in TARGETED_SUBSYSTEMS:
            return
        target_id = json.loads(canonical).get("object_storage_target_id")
        if await ObjectStorageTargetRepository(self._db).get(target_id) is None:
            raise ValidationFailed({"object_storage_target_id": TARGET_MISSING})

    @audited(
        action="automation_rule_updated",
        target_type="automation_rule",
        target_id=lambda a: str(a["rule_id"]),
        environment_id=lambda a: a["environment_id"],
    )
    async def _update(
        self,
        actor: Principal,
        rule_id: int,
        *,
        environment_id: int | None,
        name: str,
        target_selector: str,
        parameters: Mapping[str, Any],
        schedule_kind: str,
        schedule_expression: str,
        time_zone: str,
        overrun_policy: str | None,
    ) -> AutomationRule:
        rule = await self._access.get(actor, rule_id)
        handler = self._access.handler(rule.subsystem)
        clean_name = check_name(name)
        selector = check_selector(handler, target_selector)
        canonical, threshold = check_parameters(handler, parameters)
        check_prune(
            rule.subsystem,
            canonical,
            selector,
            owner_is_administrator=await self._access.owner_is_administrator(rule),
        )
        check_sync(rule.subsystem, canonical, selector)
        schedule = check_schedule(handler, schedule_kind, schedule_expression, time_zone)
        policy = check_overrun(handler, overrun_policy)
        await self._access.authorise_target(
            actor, handler, rule.environment_id, selector, canonical
        )
        rescheduled: list[int] = []
        with after_commit(self._db, partial(self._wake, rescheduled)):
            async with self._db.transaction():
                rule = await self._access.get(actor, rule_id)
                await self._require_target(rule.subsystem, canonical)
                job = await self._rule_jobs.job_of(rule)
                if rule.created_by_user_id is not None and await self._rules.name_taken(
                    rule.subsystem, rule.created_by_user_id, clean_name, excluding=rule_id
                ):
                    raise ValidationFailed({"name": NAME_TAKEN})
                schedule_changed = (
                    job.schedule_kind,
                    job.schedule_expression,
                    job.time_zone,
                ) != (schedule.kind, schedule.expression, schedule.time_zone)
                changes = {
                    "name_changed": rule.name != clean_name,
                    "target_changed": rule.target_selector != selector,
                    "parameters_changed": normalised(handler, rule.parameters) != canonical,
                    "schedule_changed": schedule_changed,
                    "overrun_changed": job.overrun_policy != policy,
                }
                if not any(changes.values()):
                    current_audit().unchanged()
                    return rule
                if any(changed for key, changed in changes.items() if key != "name_changed"):
                    rescheduled.append(job.id)
                try:
                    await self._rules.update(
                        rule_id, name=clean_name, target_selector=selector, parameters=canonical
                    )
                except DuplicateError:
                    raise ValidationFailed({"name": NAME_TAKEN}) from None
                if rule.subsystem == UPDATER and prunes(rule.parameters) and not prunes(canonical):
                    await ReplacedImageRepository(self._db, self._clock).delete_for_rule(rule_id)
                await release_rollbacks(
                    self._db, self._clock, rule, normalised(handler, rule.parameters), canonical
                )
                disables = rule.is_enabled and (
                    changes["target_changed"]
                    or changes["parameters_changed"]
                    or changes["schedule_changed"]
                )
                if disables:
                    await self._rules.set_enabled(rule_id, False)
                changed_job = replace(
                    job,
                    schedule_kind=schedule.kind,
                    schedule_expression=schedule.expression,
                    time_zone=schedule.time_zone,
                    next_run_at=None,
                )
                await self._jobs.update_schedule(
                    job.id,
                    schedule_kind=schedule.kind,
                    schedule_expression=schedule.expression,
                    time_zone=schedule.time_zone,
                    overrun_policy=policy,
                    catch_up=job.catch_up,
                    failure_threshold=threshold or handler.failure_threshold,
                    next_run_at=(
                        await self._rule_jobs.next_run(
                            changed_job, replace(rule, is_enabled=not disables)
                        )
                        if schedule_changed or disables
                        else job.next_run_at
                    ),
                )
                current_audit().detail.update(changes, name=clean_name)
                if changes["name_changed"]:
                    current_audit().detail["old_name"] = rule.name
                if disables:
                    current_audit().detail["rule_disabled"] = True
                updated = await self._rules.get(rule_id)
        if updated is None:
            raise DatabaseError("a rule written by this call could not be read back")
        return updated

    @audited(
        action=lambda a: "automation_rule_enabled" if a["enabled"] else "automation_rule_disabled",
        target_type="automation_rule",
        target_id=lambda a: str(a["rule_id"]),
        environment_id=lambda a: a["environment_id"],
    )
    async def _set_enabled(
        self,
        actor: Principal,
        rule_id: int,
        *,
        environment_id: int | None,
        enabled: bool,
        expected_updated_at: str | None = None,
        expected_digest: str | None = None,
    ) -> None:
        audit = current_audit()
        rule = await self._access.get(actor, rule_id)
        audit.detail["name"] = rule.name
        if enabled:
            await self._access.authorise_write(actor, rule)
        rescheduled: list[int] = []
        with after_commit(self._db, partial(self._wake, rescheduled)):
            async with self._db.transaction():
                rule = await self._access.get(actor, rule_id)
                if (
                    enabled
                    and expected_updated_at is not None
                    and rule.updated_at != expected_updated_at
                ):
                    audit.reason = "changed_since_review"
                    raise ValidationFailed({"rule": CHANGED_BEFORE_ENABLE})
                job = await self._rule_jobs.job_of(rule)
                if (
                    enabled
                    and expected_digest is not None
                    and rule_digest(rule, job) != expected_digest
                ):
                    audit.reason = "changed_since_review"
                    raise ValidationFailed({"rule": CHANGED_BEFORE_ENABLE})
                reenable = enabled and not job.is_enabled
                if rule.is_enabled == enabled and not reenable:
                    audit.unchanged()
                    return
                rescheduled.append(job.id)
                if rule.is_enabled != enabled:
                    await self._rules.set_enabled(rule_id, enabled)
                now_enabled = replace(rule, is_enabled=enabled)
                if reenable:
                    next_run = await self._rule_jobs.next_run(
                        replace(job, is_enabled=True), now_enabled
                    )
                    await self._jobs.enable(job.id, next_run)
                    audit.detail["job_reenabled"] = True
                else:
                    await self._jobs.set_next_run(
                        job.id, await self._rule_jobs.next_run(job, now_enabled)
                    )

    @audited(
        action=lambda a: (
            "automation_rule_resumed" if a["duration"] is None else "automation_rule_paused"
        ),
        target_type="automation_rule",
        target_id=lambda a: str(a["rule_id"]),
        environment_id=lambda a: a["environment_id"],
    )
    async def _set_paused(
        self, actor: Principal, rule_id: int, *, environment_id: int | None, duration: str | None
    ) -> None:
        length = None if duration is None else PAUSE_DURATIONS.get(duration)
        if duration is not None and length is None:
            raise ValidationFailed({"duration": PAUSE_CHOICES})
        rule = await self._access.get(actor, rule_id)
        current_audit().detail["name"] = rule.name
        if duration is None:
            await self._access.authorise_write(actor, rule)
        rescheduled: list[int] = []
        with after_commit(self._db, partial(self._wake, rescheduled)):
            async with self._db.transaction():
                rule = await self._access.get(actor, rule_id)
                if length is None and rule.paused_until is None:
                    current_audit().unchanged()
                    return
                until = None if length is None else format_timestamp(self._clock() + length)
                job = await self._rule_jobs.job_of(rule)
                rescheduled.append(job.id)
                await self._rules.set_paused(rule_id, until)
                await self._jobs.set_next_run(
                    job.id, await self._rule_jobs.next_run(job, replace(rule, paused_until=until))
                )
                if until is not None:
                    current_audit().detail.update(duration=duration, paused_until=until)

    @audited(
        action=RELEASED_ACTION,
        target_type="container",
        target_id=lambda a: a["container_id"],
        environment_id=lambda a: a["environment_id"],
    )
    async def _release_hold(
        self, actor: Principal, rule_id: int, container_id: str, *, environment_id: int
    ) -> None:
        audit = current_audit()
        async with self._db.transaction():
            rule = await self._access.get(actor, rule_id)
            found = await exhaustions(
                self._db, self._clock, rule.id, environment_id, container_ids=[container_id]
            )
            if not found or not is_held(rule, found[0]):
                audit.reason = "not_held"
                raise ValidationFailed({"container": NOT_HELD})
            audit.detail.update(
                rule_id=rule.id,
                rule_name=rule.name,
                name=found[0].name or container_id[:12],
                released="manual",
            )

    @audited(
        action="automation_rule_deleted",
        target_type="automation_rule",
        target_id=lambda a: str(a["rule_id"]),
        environment_id=lambda a: a["environment_id"],
    )
    async def _delete(
        self, actor: Principal, rule_id: int, *, environment_id: int | None, expected_name: str
    ) -> None:
        audit = current_audit()
        deleted: list[int] = []
        with self._history.deleting("rule", rule_id):
            detached = 0
            if await self._history.needs_batches("rule", rule_id):
                await self._require_deletable(actor, rule_id, expected_name)
                detached = await self._history.detach("rule", rule_id, actor)
            with after_commit(self._db, partial(self._wake, deleted)):
                async with self._db.transaction():
                    rule, job = await self._require_deletable(
                        actor, rule_id, expected_name, detached
                    )
                    runs = await self._runs.count_for_job(job.id)
                    await self._rules.delete(rule_id)
                    deleted.append(job.id)
                    audit.detail.update(
                        subsystem=rule.subsystem, name=rule.name, job_id=job.id, runs_deleted=runs
                    )

    async def _require_deletable(
        self, actor: Principal, rule_id: int, expected_name: str, detached: int = 0
    ) -> tuple[AutomationRule, ScheduledJob]:
        rule = await self._access.get(actor, rule_id)
        await self._history.require_standing(actor, detached)
        if rule.name != expected_name:
            current_audit().reason = "changed_since_review"
            raise ValidationFailed({"name": CHANGED_SINCE_REVIEW + detached_note(detached)})
        job = await self._rule_jobs.job_of(rule)
        if await self._runs.any_in_flight([job.id]):
            current_audit().reason = "rule_running"
            raise RuleBusy(detached_note(detached))
        return rule, job


def _reviewed(
    rule_id: int, expected_updated_at: str | None, expected_digest: str | None
) -> RunGuard:
    def guard(job: ScheduledJob, current: AutomationRule | None) -> str | None:
        if (
            current is None
            or current.id != rule_id
            or (expected_updated_at is not None and current.updated_at != expected_updated_at)
            or (expected_digest is not None and rule_digest(current, job) != expected_digest)
        ):
            return CHANGED_BEFORE_RUN
        return None

    return guard
