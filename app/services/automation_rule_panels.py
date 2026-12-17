"""The automations that act on one object, and those the object can be added to."""

from collections.abc import Mapping, Sequence
from typing import Final

from app.auth.errors import PermissionDenied, ResourceNotFound, ValidationFailed
from app.auth.principal import Principal
from app.db.engine import Session
from app.db.repositories.automation_rule import AutomationRule, AutomationRuleRepository
from app.db.repositories.clocked import Clock
from app.db.repositories.job_run import JobRunRepository
from app.db.repositories.resource_control import canonical_stack_key
from app.db.repositories.stack import StackListRepository
from app.scheduler.registry import HandlerRegistry
from app.services.access import (
    COMPOSE_PROJECT_LABEL,
    SWARM_SERVICE_LABEL,
    ResourceKey,
    is_canonical_id,
)
from app.services.activity import SUBSYSTEMS
from app.services.authorisation import Authoriser
from app.services.automation_quick_add import (
    Addition,
    ObjectKind,
    QuickAddHelp,
    QuickAddObject,
    QuickAddOffer,
    QuickAddOption,
    names_services,
    qualify,
)
from app.services.automation_rule_access import AutomationRuleAccess, owns
from app.services.automation_rule_jobs import AutomationRuleJobs
from app.services.automation_rule_queries import RECENT_RUNS
from app.services.automation_rule_views import PanelRule, PanelRules, describe_target, last_real_run
from app.services.jobs import describe_schedule, effective_pause
from app.services.object_inspector import EnvironmentUnavailable, ObjectTooLarge
from app.services.stack_document import SWARM_STACK_NAME
from app.subsystems.base import Subsystem
from app.subsystems.selectors import (
    ALL_KINDS,
    EnvironmentTarget,
    ServicePatternTarget,
    ServiceTarget,
    StackPatternTarget,
    StackTarget,
    matches,
    parse_selector_text,
    pattern_matches,
)

PANEL_RULES_SHOWN: Final = 10
PANEL_SCAN_LIMIT: Final = 500


class AutomationRulePanels:
    """Builds the automation panel of an object's page from its environment's rules."""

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
    ) -> None:
        self._db = db
        self._rules = rules
        self._access = access
        self._rule_jobs = rule_jobs
        self._runs = JobRunRepository(db, clock)
        self._authoriser = authoriser
        self._subsystems = subsystems
        self._clock = clock

    async def for_object(
        self,
        viewer: Principal,
        environment_id: int,
        *,
        name: str,
        labels: Mapping[str, str],
        stack: str | None,
        kind: ObjectKind,
        key: str | None = None,
    ) -> PanelRules:
        """Return the rules whose target is, contains or matches one object.

        A rule matches a container by its name, its Compose stack, its labels, or because it
        targets the whole environment; a Compose stack by its name or the whole environment; a
        Swarm service by its name or its stack's name; a Swarm stack only by its name, and only
        when the rule's automation acts on Swarm stacks. A rule of another user is returned
        without its id, name or target. With `key`, the object's container or service id or its
        stack's name, the automations it can be added to are listed as well.
        """
        await self._authoriser.require_environment(viewer, environment_id)
        ruled = [subsystem for subsystem, takes_rules in SUBSYSTEMS.items() if takes_rules]
        candidates = await self._rules.for_environment(
            environment_id, ruled, limit=PANEL_SCAN_LIMIT
        )
        matched = [
            rule
            for rule in candidates
            if (kind != "swarm_stack" or self._acts_on_swarm_stacks(rule.subsystem))
            and _targets(rule.target_selector, name=name, labels=labels, stack=stack, kind=kind)
        ]
        shown = matched[:PANEL_RULES_SHOWN]
        jobs = await self._rule_jobs.jobs_of(shown)
        recent = await self._runs.recent_outcomes([job.id for job in jobs], per_job=RECENT_RUNS)
        now = self._clock()
        switches: dict[str, bool] = {}
        rows: list[PanelRule] = []
        for rule, job in zip(shown, jobs, strict=True):
            runs = recent[job.id]
            manageable = viewer.is_administrator or rule.created_by_user_id == viewer.user_id
            last = last_real_run(runs)
            state = await self._rule_jobs.state_of(rule, job, runs, now, switches)
            rows.append(
                PanelRule(
                    subsystem=rule.subsystem,
                    schedule=describe_schedule(job),
                    schedule_kind=job.schedule_kind,
                    state=state,
                    next_run_at=job.next_run_at,
                    paused_until=effective_pause(job, rule, now),
                    last_outcome=None if last is None else last.outcome,
                    manageable=manageable,
                    rule_id=rule.id if manageable else None,
                    name=rule.name if manageable else None,
                    target=describe_target(rule.target_selector) if manageable else None,
                    last_run_id=None if last is None or not manageable else last.id,
                )
            )
        can_add = await self._authoriser.may_create(viewer, environment_id)
        offer = (
            QuickAddOffer()
            if key is None
            else await self.quick_add_options(
                viewer,
                QuickAddObject(environment_id, kind, key, name, labels),
                candidates,
                can_create=can_add,
            )
        )
        return PanelRules(
            rules=tuple(rows),
            more=len(matched) - len(shown),
            can_add=can_add,
            quick_add=offer.options,
            quick_add_help=offer.help,
        )

    async def quick_add_options(
        self,
        viewer: Principal,
        obj: QuickAddObject,
        candidates: Sequence[AutomationRule],
        *,
        can_create: bool,
    ) -> QuickAddOffer:
        """List the enabled automations the viewer may add the object to, with no host read each.

        Empty unless can_create and the viewer may write the object; both are checked only when
        some automation qualifies. The full target check runs when the add is previewed and
        again when it is confirmed.
        """
        options: list[QuickAddOption] = []
        compose_left_out = False
        names_service = False
        for rule in candidates:
            handler = self._offerable(viewer, rule)
            if handler is None:
                continue
            names_service = names_service or (
                obj.is_swarm_task and names_services(rule.target_selector)
            )
            verdict = qualify(handler, rule, obj)
            if isinstance(verdict, Addition):
                options.append(
                    QuickAddOption(
                        rule.id, rule.name, rule.subsystem, describe_target(rule.target_selector)
                    )
                )
            elif verdict.reason == "compose_managed":
                compose_left_out = True
        if not (options or compose_left_out or names_service):
            return QuickAddOffer()
        if not can_create or not await self._may_write_object(viewer, obj):
            return QuickAddOffer()
        return QuickAddOffer(
            tuple(options), await self._quick_add_help(viewer, obj, compose_left_out, names_service)
        )

    def _offerable(self, viewer: Principal, rule: AutomationRule) -> Subsystem | None:
        if not rule.is_enabled or not (viewer.is_administrator or owns(viewer, rule)):
            return None
        try:
            handler = self._access.handler(rule.subsystem)
        except ValidationFailed:
            return None
        return None if handler.administrators_only and not viewer.is_administrator else handler

    async def _may_write_object(self, viewer: Principal, obj: QuickAddObject) -> bool:
        try:
            await self._authoriser.require_access(viewer, obj.resource_key, "write")
        except (PermissionDenied, ResourceNotFound, EnvironmentUnavailable, ObjectTooLarge):
            return False
        return True

    async def _may_read_object(self, viewer: Principal, key: ResourceKey) -> bool:
        try:
            await self._authoriser.require_access(viewer, key, "read")
        except (PermissionDenied, ResourceNotFound, EnvironmentUnavailable, ObjectTooLarge):
            return False
        return True

    async def _quick_add_help(
        self, viewer: Principal, obj: QuickAddObject, compose_left_out: bool, names_service: bool
    ) -> QuickAddHelp:
        project = obj.labels.get(COMPOSE_PROJECT_LABEL, "")
        valid = compose_left_out and SWARM_STACK_NAME.fullmatch(project) is not None
        stack: str | None = None
        if valid:
            found = await StackListRepository(self._db).kinds_folded(obj.environment_id, [project])
            row = next(iter(found.values()), None)
            if (
                row is not None
                and row[1] == "compose"
                and await self._may_read_object(
                    viewer, ResourceKey(obj.environment_id, "stack", row[0])
                )
            ):
                stack = row[0]
        service = obj.labels.get(SWARM_SERVICE_LABEL, "")
        readable_service = (
            names_service
            and is_canonical_id("service", service)
            and await self._may_read_object(
                viewer, ResourceKey(obj.environment_id, "service", service)
            )
        )
        return QuickAddHelp(
            compose_left_out=compose_left_out,
            compose_project=project if valid else None,
            compose_stack=stack,
            swarm_service_id=service if readable_service else None,
        )

    def _acts_on_swarm_stacks(self, subsystem: str) -> bool:
        handler = self._subsystems.get(subsystem)
        return isinstance(handler, Subsystem) and "swarm" in handler.stack_kinds


def _targets(
    selector: str,
    *,
    name: str,
    labels: Mapping[str, str],
    stack: str | None,
    kind: ObjectKind,
) -> bool:
    try:
        parsed = parse_selector_text(selector, ALL_KINDS)
    except ValidationFailed:
        return False
    if isinstance(parsed, StackTarget | StackPatternTarget):
        owner = name if kind in ("stack", "swarm_stack") else stack
        if owner is None:
            return False
        if isinstance(parsed, StackPatternTarget):
            return pattern_matches(parsed, owner)
        return canonical_stack_key(owner) in {canonical_stack_key(each) for each in parsed.names}
    if kind == "service":
        if isinstance(parsed, ServicePatternTarget):
            return pattern_matches(parsed, name)
        return isinstance(parsed, ServiceTarget) and name in parsed.names
    if kind == "swarm_stack":
        return False
    if kind == "stack":
        return isinstance(parsed, EnvironmentTarget)
    return matches(parsed, name=name, labels=labels)
