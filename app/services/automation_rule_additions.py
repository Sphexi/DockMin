"""Adding one object to the target of an automation that already exists."""

from typing import Final

from app.auth.errors import PermissionDenied, ResourceNotFound, ValidationFailed
from app.auth.principal import Principal
from app.db.engine import DatabaseError, Session
from app.db.repositories.automation_rule import AutomationRule, AutomationRuleRepository
from app.db.repositories.clocked import Clock
from app.db.repositories.scheduled_job import ScheduledJob
from app.db.repositories.user import UserRepository
from app.services.activity import ActivityRecorder, audited, current_audit
from app.services.authorisation import Authoriser
from app.services.automation_quick_add import (
    Addition,
    Declined,
    OwnerStanding,
    QuickAddObject,
    names_in,
    qualify,
)
from app.services.automation_rule_access import AutomationRuleAccess
from app.services.automation_rule_jobs import AutomationRuleJobs
from app.services.automation_rule_parameters import check_prune, check_sync, normalised
from app.services.automation_rule_queries import AutomationRuleQueries
from app.services.automation_rule_views import QuickAddPreview, rule_digest
from app.services.object_inspector import EnvironmentUnavailable, ObjectTooLarge
from app.services.restart_holds import rule_holds
from app.subsystems.base import Subsystem, TargetPreview
from app.subsystems.selectors import (
    ALL_KINDS,
    ContainerTarget,
    ServiceTarget,
    StackTarget,
    canonical,
    only_name,
    parse_selector_text,
)

CHANGED_BEFORE_ADD: Final = (
    "The automation changed since you reviewed it; review it again to add to it."
)
OBJECT_RENAMED: Final = "The name changed since you reviewed it; review it again to add it."


class AutomationRuleAdditions:
    """Previews and makes an addition, which leaves the rule enabled."""

    def __init__(
        self,
        *,
        db: Session,
        rules: AutomationRuleRepository,
        access: AutomationRuleAccess,
        rule_jobs: AutomationRuleJobs,
        queries: AutomationRuleQueries,
        authoriser: Authoriser,
        activity: ActivityRecorder,
        clock: Clock,
    ) -> None:
        self._db = db
        self._rules = rules
        self._access = access
        self._rule_jobs = rule_jobs
        self._queries = queries
        self._authoriser = authoriser
        self._activity = activity
        self._clock = clock

    async def quick_add_preview(
        self, actor: Principal, rule_id: int, obj: QuickAddObject
    ) -> QuickAddPreview:
        """Return what adding the object to the rule would do, or the refusal; changes nothing.

        An unreachable host raises EnvironmentUnavailable.
        """
        view = await self._queries.detail(actor, rule_id, with_dry_run=False)
        rule = view.rule
        owner_is_other = rule.created_by_user_id != actor.user_id
        before = names_in(rule.target_selector)
        after = before
        refusal: str | None = None
        target: TargetPreview | None = None
        standing: OwnerStanding | None = None
        released = 0
        try:
            handler = self._access.handler(rule.subsystem)
            verdict = qualify(handler, rule, obj)
            if isinstance(verdict, Declined):
                raise ValidationFailed({"rule": verdict.message})
            check_prune(
                rule.subsystem,
                normalised(handler, rule.parameters),
                verdict.selector,
                owner_is_administrator=await self._access.owner_is_administrator(rule),
            )
            check_sync(rule.subsystem, normalised(handler, rule.parameters), verdict.selector)
            await self._access.authorise_added(
                actor, handler, obj, verdict.selector, normalised(handler, rule.parameters)
            )
        except ValidationFailed as invalid:
            refusal = " ".join(invalid.fields.values())
        except PermissionDenied as denied:
            refusal = str(denied)
        else:
            after = verdict.after
            target = await self._preview_added(actor, handler, rule, verdict.selector, obj)
            released = len(await rule_holds(self._db, self._clock, rule))
            if owner_is_other:
                standing = await self._owner_standing(rule, handler, obj)
        return QuickAddPreview(
            view=view,
            digest=rule_digest(rule, view.job),
            names_before=before,
            names_after=after,
            target=target,
            refusal=refusal,
            owner_is_other=owner_is_other,
            owner_standing=standing,
            released_holds=released,
        )

    async def quick_add(
        self,
        actor: Principal,
        rule_id: int,
        obj: QuickAddObject,
        *,
        expected_updated_at: str,
        expected_digest: str,
        expected_name: str,
    ) -> AutomationRule:
        """Add one object's name to an enabled rule's target, leaving the rule enabled.

        The rule is written only if it still matches what the caller reviewed and the object
        still has the reviewed name; the caller's access to every target is checked first.
        """
        rule = await self._access.get(actor, rule_id)
        return await self._quick_add(
            actor,
            rule_id,
            environment_id=rule.environment_id,
            obj=obj,
            expected_updated_at=expected_updated_at,
            expected_digest=expected_digest,
            expected_name=expected_name,
        )

    @audited(
        action="automation_rule_updated",
        target_type="automation_rule",
        target_id=lambda a: str(a["rule_id"]),
        environment_id=lambda a: a["environment_id"],
    )
    async def _quick_add(
        self,
        actor: Principal,
        rule_id: int,
        *,
        environment_id: int | None,
        obj: QuickAddObject,
        expected_updated_at: str,
        expected_digest: str,
        expected_name: str,
    ) -> AutomationRule:
        audit = current_audit()
        audit.detail["target_added"] = obj.name
        rule = await self._access.get(actor, rule_id)
        audit.detail["name"] = rule.name
        handler = self._access.handler(rule.subsystem)
        if obj.name != expected_name:
            audit.reason = "changed_since_review"
            raise ValidationFailed({"object": OBJECT_RENAMED})
        job = await self._rule_jobs.job_of(rule)
        self._require_reviewed(rule, job, expected_updated_at, expected_digest)
        added = self._require_addition(rule, handler, obj)
        check_prune(
            rule.subsystem,
            normalised(handler, rule.parameters),
            added.selector,
            owner_is_administrator=await self._access.owner_is_administrator(rule),
        )
        check_sync(rule.subsystem, normalised(handler, rule.parameters), added.selector)
        await self._access.authorise_added(
            actor, handler, obj, added.selector, normalised(handler, rule.parameters)
        )
        async with self._db.transaction():
            rule = await self._access.get(actor, rule_id)
            job = await self._rule_jobs.job_of(rule)
            self._require_reviewed(rule, job, expected_updated_at, expected_digest)
            added = self._require_addition(rule, handler, obj)
            await self._rules.update(
                rule_id,
                name=rule.name,
                target_selector=added.selector,
                parameters=rule.parameters,
            )
            audit.detail.update(
                name_changed=False,
                target_changed=True,
                parameters_changed=False,
                schedule_changed=False,
                overrun_changed=False,
            )
            updated = await self._rules.get(rule_id)
        if updated is None:
            raise DatabaseError("a rule written by this call could not be read back")
        return updated

    def _require_reviewed(
        self, rule: AutomationRule, job: ScheduledJob, updated_at: str, digest: str
    ) -> None:
        if rule.updated_at != updated_at or rule_digest(rule, job) != digest:
            current_audit().reason = "changed_since_review"
            raise ValidationFailed({"rule": CHANGED_BEFORE_ADD})

    def _require_addition(
        self, rule: AutomationRule, handler: Subsystem, obj: QuickAddObject
    ) -> Addition:
        verdict = qualify(handler, rule, obj)
        if isinstance(verdict, Declined):
            current_audit().reason = verdict.reason
            raise ValidationFailed({"rule": verdict.message})
        return verdict

    async def _owner_standing(
        self, rule: AutomationRule, handler: Subsystem, obj: QuickAddObject
    ) -> OwnerStanding:
        owner_id = rule.created_by_user_id
        owner = (
            None if owner_id is None else await UserRepository(self._db, self._clock).get(owner_id)
        )
        if owner is None or not owner.is_enabled:
            return "lost"
        principal = Principal(user_id=owner.id, username=owner.username, role=owner.role)
        if principal.is_administrator:
            return "write"
        if handler.administrators_only:
            return "lost"
        try:
            await self._authoriser.require_create(principal, obj.environment_id)
        except (ResourceNotFound, PermissionDenied):
            return "lost"
        self._authoriser.forget_decisions()
        try:
            await self._authoriser.require_access(principal, obj.resource_key, "write")
        except (PermissionDenied, ObjectTooLarge):
            return "read"
        except ResourceNotFound:
            return "hidden"
        return "write"

    async def _preview_added(
        self,
        actor: Principal,
        handler: Subsystem,
        rule: AutomationRule,
        selector: str,
        obj: QuickAddObject,
    ) -> TargetPreview | None:
        environment_id = rule.environment_id
        parsed = parse_selector_text(selector, ALL_KINDS)
        if environment_id is None or not isinstance(
            parsed, ServiceTarget | StackTarget | ContainerTarget
        ):
            return None
        try:
            return await handler.preview_targets(
                actor, environment_id, canonical(only_name(parsed, obj.name))
            )
        except (EnvironmentUnavailable, ObjectTooLarge) as error:
            return TargetPreview(names=(), others=0, note=str(error))
