"""The stack-restarter subsystem: scheduled restarts of containers, Compose stacks and Swarm."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, ClassVar, Final, Literal

from app.auth.errors import ResourceNotFound, ValidationFailed
from app.auth.principal import Principal
from app.db.repositories.activity_event import ActivityEventRepository, ActivityFilter, DetailValue
from app.db.repositories.clocked import parse_timestamp
from app.db.repositories.resource_control import canonical_stack_key
from app.db.repositories.scheduled_job import OverrunPolicy, ScheduleKind
from app.db.repositories.stack import StackKind, StackRepository
from app.scheduler.model import RunFailed, RunResult
from app.self_identity import SelfIdentitySource, no_identity
from app.services.access import SWARM_SERVICE_LABEL, is_canonical_id
from app.services.acting import AutomationAuthority
from app.services.activity import ActivityRecorder
from app.services.authorisation import Authoriser
from app.services.container_actions import WaitBudget
from app.services.containers import display_name
from app.services.environment_pass import EnvironmentPass
from app.services.object_inspector import EnvironmentUnavailable, ObjectTooLarge
from app.services.object_locks import ObjectKey
from app.services.swarm_stack_restart import PlannedMember, StackRestartOutcome, member_kind
from app.subsystems.acting_run import (
    JOINER_RUN_WAIT_SECONDS,
    PERMISSION_DENIED,
    ObjectTally,
    act_on,
    check_authorised,
    check_suppressed,
    failure_reason,
    forecast_busy,
    permitted,
    rechecking,
    record_unwritable,
    settle_joiners,
)
from app.subsystems.base import (
    RuleParameters,
    RunContext,
    Subsystem,
    SubsystemDeps,
    TargetPreview,
    environment_outcome,
)
from app.subsystems.pattern_targets import (
    match_containers,
    no_match,
    readable_standings,
    rotated,
    visible_service_names,
    visible_stack_names,
)
from app.subsystems.run_listing import RunListing, guarding
from app.subsystems.selectors import (
    ContainerPatternTarget,
    ContainerTarget,
    Selector,
    SelectorKind,
    ServicePatternTarget,
    ServiceTarget,
    StackPatternTarget,
    StackTarget,
    canonical,
    find_container,
    find_service,
    parse_selector_text,
)
from app.subsystems.target_previews import preview_matches
from app.wiring.runs import RunServices, check_target, run_services

NAME: Final = "stack-restarter"
TARGET_MISSING: Final = "The automation's target was not found."
COMPOSE_UNAVAILABLE: Final = "Compose is not available."
SWARM_UNAVAILABLE: Final = "Swarm services are not available."
MAX_STACK_SERVICES: Final = 200
MAX_EXAMINED: Final = 200

type _Verdict = Literal[
    "act",
    "not_running",
    "swarm_managed",
    "unaddressable",
    "permission_denied",
    "self_protected",
    "self_identity_incomplete",
    "suppressed",
    "job_mode",
    "update_in_progress",
    "update_paused",
    "deferred",
]

_IN_PROGRESS: Final = frozenset({"updating", "rollback_started"})
_PAUSED: Final = frozenset({"paused", "rollback_paused"})


class StackRestarterParameters(RuleParameters):
    """The restarter takes no parameters of its own."""


@dataclass(frozen=True, slots=True)
class _Planned:
    kind: Literal["container", "stack", "service", "swarm_stack"]
    label: str
    key: ObjectKey
    verdict: _Verdict
    container_id: str = ""
    stack_name: str = ""
    members: tuple[ObjectKey, ...] = ()
    services: int = 0
    also_start: tuple[str, ...] = ()
    service_id: str = ""
    version: int = 0
    planned_members: tuple[PlannedMember, ...] = ()
    jobs_left: int = 0
    scaled_to_zero_left: int = 0


class StackRestarter(Subsystem):
    """Restarts containers and Compose stacks, force-updates Swarm services and stacks."""

    name = NAME
    parameters_model = StackRestarterParameters
    event_policy = "per_action"
    schedule_kinds: ClassVar[frozenset[ScheduleKind]] = frozenset({"cron", "interval"})
    min_interval_seconds = 3600
    overrun_policy = "skip"
    allowed_overrun_policies: ClassVar[frozenset[OverrunPolicy]] = frozenset({"skip"})
    cancellation_safe = True
    catch_up = False
    run_timeout = timedelta(minutes=30)
    lock_wait = 60.0
    suppression_window = timedelta(minutes=5)
    failure_threshold = 5
    requires_environment = True
    supports_dry_run = True
    target_kinds: ClassVar[frozenset[SelectorKind]] = frozenset(
        {
            "container",
            "stack",
            "service",
            "container_pattern",
            "stack_pattern",
            "service_pattern",
        }
    )
    stack_kinds: ClassVar[frozenset[StackKind]] = frozenset({"compose", "swarm"})

    def __init__(
        self, deps: SubsystemDeps, *, self_identity: SelfIdentitySource | None = None
    ) -> None:
        super().__init__(deps)
        self._self_identity = self_identity or no_identity

    def parse_selector(self, text: str) -> str:
        """Validate a container, stack or Swarm service target and return its canonical form."""
        return canonical(parse_selector_text(text, self.target_kinds))

    async def authorise_target(
        self,
        principal: Principal,
        environment_id: EnvironmentPass | None,
        selector: str,
        authoriser: Authoriser,
    ) -> None:
        """Raise unless the principal may write to the target."""
        await check_target(
            self._deps,
            principal,
            environment_id,
            selector,
            authoriser,
            self.target_kinds,
            stack_kinds=self.stack_kinds,
        )

    async def preview_targets(
        self, principal: Principal, environment_id: int, selector: str
    ) -> TargetPreview | None:
        """List what the selector matches that the viewer can read; an unreachable host raises."""
        try:
            parsed = parse_selector_text(selector, self.target_kinds)
        except ValidationFailed:
            return None
        deps = self._deps
        async with deps.database.session() as db:
            authoriser = self._authoriser(db, ActivityRecorder(db, deps.auth.clock))
            return await preview_matches(
                db,
                deps,
                authoriser,
                principal,
                environment_id,
                parsed,
                stack_kinds=self.stack_kinds,
            )

    async def run(self, context: RunContext) -> RunResult:
        """Restart or force-update the rule's target if it runs; a dry run reports only."""
        rule, environment_id = context.rule_scope()
        try:
            selector = parse_selector_text(rule.target_selector, self.target_kinds)
        except ValidationFailed:
            raise RunFailed("selector_invalid", "The automation's target is not valid.") from None
        if not isinstance(
            selector,
            ContainerTarget
            | StackTarget
            | ServiceTarget
            | ContainerPatternTarget
            | StackPatternTarget
            | ServicePatternTarget,
        ):
            raise RunFailed("selector_invalid", "The automation's target is not valid.")
        dynamic = isinstance(
            selector, ContainerPatternTarget | StackPatternTarget | ServicePatternTarget
        )
        services = run_services(
            context,
            self._deps,
            stacks=isinstance(selector, StackTarget | StackPatternTarget) and not context.dry_run,
            swarm_services=not isinstance(selector, ContainerTarget | ContainerPatternTarget),
            self_identity=self._self_identity,
        )
        tally = ObjectTally(done_name="restarted", plan_name="would_restart")
        tally.track_targets()
        matched = 0
        if isinstance(selector, ContainerTarget | StackTarget | ServiceTarget):
            names: Sequence[str] = selector.names
        else:
            try:
                found = await self._resolve(context, services, environment_id, selector)
            except EnvironmentUnavailable as error:
                raise environment_outcome(error) from None
            if not found:
                raise no_match()
            matched = len(found)
            names = rotated(found, context.dispatch.run.id)[:MAX_EXAMINED]
            for _ in range(matched - len(names)):
                tally.begin(None)
                tally.record("deferred", attempted=False)
        single = not dynamic and len(names) == 1
        joiners: Counter[str] = Counter()
        wait = services.container_actions.wait_budget(JOINER_RUN_WAIT_SECONDS)
        stack_services = 0
        jobs_left = 0
        scaled_to_zero_left = 0
        host = RunListing(
            context, services.hosts, environment_id, names, self._deps.engine.refresher.poke
        )
        for name in names:
            tally.begin(name)
            try:
                planned = await self._plan(
                    context, services, host, environment_id, selector, name, single
                )
            except EnvironmentUnavailable as error:
                raise environment_outcome(error) from None
            except ObjectTooLarge as error:
                if single:
                    raise RunFailed(failure_reason(error), str(error)) from None
                tally.resolved(name)
                tally.record("failed", attempted=False, reason=failure_reason(error))
                continue
            except RunFailed as failed:
                if single or failed.reason != "target_missing":
                    raise
                if not dynamic:
                    tally.missing(name)
                continue
            tally.resolved(name)
            match planned.verdict:
                case "permission_denied" if dynamic:
                    record_unwritable(tally, explicit=False, name=planned.label)
                case "permission_denied":
                    tally.record("failed", attempted=False, reason=PERMISSION_DENIED)
                case "suppressed":
                    tally.record("suppressed", attempted=False)
                case "deferred":
                    tally.record("deferred", attempted=False)
                case "act":
                    jobs_left += planned.jobs_left
                    scaled_to_zero_left += planned.scaled_to_zero_left
                    forced = await self._act(
                        context,
                        services,
                        environment_id,
                        planned,
                        tally,
                        single,
                        joiners,
                        wait,
                        explicit=not dynamic,
                    )
                    if not context.dry_run:
                        host.projects.changed(planned.key.object_id)
                        host.namespaces.changed(planned.key.object_id)
                    if forced is not None:
                        stack_services += forced
                        continue
                case reason:
                    tally.record("skipped", attempted=False, reason=reason)
            stack_services += planned.services
        if tally.targets_found == 0:
            if dynamic:
                raise no_match()
            raise RunFailed("target_missing", TARGET_MISSING)
        extra: dict[str, DetailValue] = {"target_kind": selector.kind}
        if dynamic:
            extra["matched"] = matched
        if isinstance(
            selector, StackTarget | ServiceTarget | StackPatternTarget | ServicePatternTarget
        ):
            extra["services"] = stack_services
        if jobs_left:
            extra["jobs_left"] = jobs_left
        if scaled_to_zero_left:
            extra["scaled_to_zero_left"] = scaled_to_zero_left
        extra.update({key: count for key, count in joiners.items() if count})
        return tally.result(dry_run=context.dry_run, extra=extra)

    async def _plan(
        self,
        context: RunContext,
        services: RunServices,
        host: RunListing,
        environment_id: EnvironmentPass,
        selector: Selector,
        name: str,
        single: bool,
    ) -> _Planned:
        if isinstance(selector, ContainerTarget | ContainerPatternTarget):
            return await self._plan_container(context, services, environment_id, name, single)
        if isinstance(selector, ServiceTarget | ServicePatternTarget):
            return await self._plan_service(context, services, environment_id, name, single)
        return await self._plan_stack(context, services, host, environment_id, name, single)

    async def _resolve(
        self,
        context: RunContext,
        services: RunServices,
        environment_id: EnvironmentPass,
        selector: ContainerPatternTarget | StackPatternTarget | ServicePatternTarget,
    ) -> list[str]:
        """Return the names the patterns match that the rule's owner can see, sorted."""
        match selector:
            case ContainerPatternTarget():
                rows = await match_containers(await services.hosts.client(environment_id), selector)
                seen = await readable_standings(
                    context,
                    [
                        (
                            display_name(row.names, row.id),
                            ObjectKey(environment_id, "container", row.id),
                        )
                        for row in rows
                        if is_canonical_id("container", row.id)
                    ],
                )
                return [name for name, _ in seen]
            case StackPatternTarget():
                stacks = StackRepository(context.db, self._deps.engine.vault, context.clock)
                return await visible_stack_names(
                    context, stacks, environment_id, selector, self.stack_kinds
                )
            case ServicePatternTarget():
                return await visible_service_names(
                    context,
                    services.hosts,
                    environment_id,
                    selector,
                    self._deps.engine.refresher.poke,
                )

    async def _plan_container(
        self,
        context: RunContext,
        services: RunServices,
        environment_id: EnvironmentPass,
        name: str,
        single: bool,
    ) -> _Planned:
        container = await find_container(await services.hosts.client(environment_id), name)
        if container is None or not is_canonical_id("container", container.id):
            raise RunFailed("target_missing", TARGET_MISSING)
        key = ObjectKey(environment_id, "container", container.id)
        if await context.standing(key) == "hidden":
            raise RunFailed("target_missing", TARGET_MISSING)

        def planned(verdict: _Verdict) -> _Planned:
            return _Planned("container", name, key, verdict, container_id=container.id)

        if not await check_authorised(context, key, explicit=True):
            return planned("permission_denied")
        if self._self_identity().protects_container(container.id):
            return planned("self_protected")
        if SWARM_SERVICE_LABEL in container.labels:
            return planned("swarm_managed")
        if container.labels_truncated:
            return planned("unaddressable")
        if await check_suppressed(context, key, single=single):
            return planned("suppressed")
        if container.state != "running":
            return planned("not_running")
        return planned("act")

    async def _plan_stack(
        self,
        context: RunContext,
        services: RunServices,
        host: RunListing,
        environment_id: int,
        name: str,
        single: bool,
    ) -> _Planned:
        stacks = StackRepository(context.db, self._deps.engine.vault, context.clock)
        row = await stacks.get_folded(environment_id, name)
        if row is None:
            raise RunFailed("target_missing", TARGET_MISSING)
        key = ObjectKey(environment_id, "stack", canonical_stack_key(row.name))
        if await context.standing(key) == "hidden":
            raise RunFailed("target_missing", TARGET_MISSING)
        if row.kind == "swarm":
            return await self._plan_swarm_stack(
                context, services, host, environment_id, row.name, key, single
            )
        project = await host.projects.members(key.object_id)
        members = tuple(
            ObjectKey(environment_id, "container", c.id)
            for c in project
            if is_canonical_id("container", c.id)
        )

        def planned(verdict: _Verdict, running: int = 0, also: tuple[str, ...] = ()) -> _Planned:
            return _Planned(
                "stack",
                f"stack {row.name}",
                key,
                verdict,
                stack_name=row.name,
                members=members,
                services=running,
                also_start=also,
            )

        if len(members) != len(project) or not await permitted(context, key, *members):
            return planned("permission_denied")
        identity = self._self_identity()
        if identity.protects_stack(environment_id, row.name) or any(
            identity.protects_container(c.id) for c in project
        ):
            return planned("self_protected")
        for held in (key, *members):
            if await check_suppressed(context, held, single=single):
                return planned("suppressed")
        running = {c.service for c in project if c.state == "running" and c.service}
        present = {c.service for c in project if c.service}
        also = tuple(sorted(set(await self._unstarted(context, row.name)) & present))
        if not any(c.state == "running" for c in project) and not also:
            return planned("not_running")
        return planned("act", len(running | set(also)), also)

    async def _require_swarm(self, services: RunServices, environment_id: int) -> None:
        try:
            environment = await services.hosts.environment(environment_id)
        except ResourceNotFound:
            raise RunFailed("target_missing", TARGET_MISSING) from None
        if environment.type != "swarm":
            raise RunFailed("target_missing", TARGET_MISSING)

    async def _plan_service(
        self,
        context: RunContext,
        services: RunServices,
        environment_id: EnvironmentPass,
        name: str,
        single: bool,
    ) -> _Planned:
        await self._require_swarm(services, environment_id)
        client = await services.hosts.client(environment_id)
        service = await find_service(client, name, environment_id, self._deps.engine.refresher.poke)
        if service is None:
            raise RunFailed("target_missing", TARGET_MISSING)
        key = ObjectKey(environment_id, "service", service.id)
        if await context.standing(key) == "hidden":
            raise RunFailed("target_missing", TARGET_MISSING)

        def planned(verdict: _Verdict) -> _Planned:
            return _Planned(
                "service",
                f"service {name}",
                key,
                verdict,
                services=int(verdict == "act"),
                service_id=service.id,
                version=service.version.index,
            )

        if not await check_authorised(context, key, explicit=True):
            return planned("permission_denied")
        identity = self._self_identity()
        if identity.swarm_unknown(environment_id):
            return planned("self_identity_incomplete")
        if identity.protects_service(environment_id, service.id):
            return planned("self_protected")
        if service.spec.labels_truncated:
            return planned("unaddressable")
        if await check_suppressed(context, key, single=single):
            return planned("suppressed")
        if member_kind(service) == "job":
            return planned("job_mode")
        running = 0 if service.service_status is None else service.service_status.running_tasks
        if member_kind(service) == "scaled_to_zero" or running == 0:
            return planned("not_running")
        state = None if service.update_status is None else service.update_status.state
        if state in _IN_PROGRESS:
            return planned("update_in_progress")
        if state in _PAUSED:
            return planned("update_paused")
        return planned("act")

    async def _plan_swarm_stack(
        self,
        context: RunContext,
        services: RunServices,
        host: RunListing,
        environment_id: int,
        name: str,
        key: ObjectKey,
        single: bool,
    ) -> _Planned:
        await self._require_swarm(services, environment_id)
        found = sorted(
            await host.namespaces.members(key.object_id), key=lambda service: service.spec.name
        )
        label = f"stack {name}"
        if len(found) > MAX_STACK_SERVICES:
            return _Planned("swarm_stack", label, key, "deferred", stack_name=name)
        keys = tuple(
            ObjectKey(environment_id, "service", service.id)
            for service in found
            if is_canonical_id("service", service.id)
        )

        def planned(verdict: _Verdict, **fields: Any) -> _Planned:
            return _Planned(
                "swarm_stack", label, key, verdict, stack_name=name, members=keys, **fields
            )

        if len(keys) != len(found) or not await permitted(context, key, *keys):
            return planned("permission_denied")
        identity = self._self_identity()
        if identity.swarm_unknown(environment_id):
            return planned("self_identity_incomplete")
        if identity.protects_stack(environment_id, name) or any(
            identity.protects_service(environment_id, service.id) for service in found
        ):
            return planned("self_protected")
        for held in (key, *keys):
            if await check_suppressed(context, held, single=single):
                return planned("suppressed")
        restarted = [service for service in found if member_kind(service) == "restart"]
        running = any(
            service.service_status is not None and service.service_status.running_tasks > 0
            for service in restarted
        )
        if not running:
            return planned("not_running")
        return planned(
            "act",
            services=len(restarted),
            planned_members=tuple(
                PlannedMember(service.id, service.spec.name, service.version.index)
                for service in restarted
            ),
            jobs_left=sum(member_kind(service) == "job" for service in found),
            scaled_to_zero_left=sum(member_kind(service) == "scaled_to_zero" for service in found),
        )

    async def _unstarted(self, context: RunContext, stack_name: str) -> list[str]:
        """List the services the rule's last restart of the stack stopped and could not start.

        A user acting on the stack since then ends the obligation: the stack is theirs again.
        """
        rule, environment_id = context.rule_scope()
        events = ActivityEventRepository(context.db)
        page = await events.page(
            ActivityFilter(
                actor_subsystem=NAME,
                rule_id=rule.id,
                environment_id=environment_id,
                target_type="stack",
                target_id=stack_name,
            ),
            limit=1,
        )
        if not page.items:
            return []
        last = page.items[0]
        names = (last.detail or {}).get("unstarted")
        if not isinstance(names, str) or not names:
            return []
        acted = await events.latest_user_action(
            environment_id, "stack", stack_name, last.occurred_at
        )
        if acted is not None and parse_timestamp(acted) > parse_timestamp(last.occurred_at):
            return []
        return [name for name in names.split(",") if name]

    async def _act(
        self,
        context: RunContext,
        services: RunServices,
        environment_id: int,
        planned: _Planned,
        tally: ObjectTally,
        single: bool,
        joiners: Counter[str],
        wait: WaitBudget,
        *,
        explicit: bool = True,
    ) -> int | None:
        """Act on one target; return the Swarm services force-updated, None for other kinds."""
        stack_needs_compose = planned.kind == "stack" and self._deps.engine.compose is None
        if context.dry_run:
            if stack_needs_compose:
                raise RunFailed("compose_unavailable", COMPOSE_UNAVAILABLE)
            if forecast_busy(
                self._deps.engine.locks, [planned.key, *planned.members], single=single
            ):
                tally.record("busy", attempted=False)
                return None
            tally.record("done", attempted=False, name=planned.label)
            return None

        outcome: list[StackRestartOutcome] = []

        async def restart(authority: AutomationAuthority) -> None:
            if planned.kind == "service":
                if services.service_actions is None:
                    raise RunFailed("swarm_unavailable", SWARM_UNAVAILABLE)
                await services.service_actions.force_update(
                    authority,
                    environment_id,
                    planned.service_id,
                    expected_version=planned.version,
                    note={"trigger": "schedule"},
                )
                return
            if planned.kind == "swarm_stack":
                if services.swarm_stack_restart is None:
                    raise RunFailed("swarm_unavailable", SWARM_UNAVAILABLE)
                outcome.append(
                    await services.swarm_stack_restart.restart(
                        rechecking(context, authority, planned.members),
                        environment_id,
                        planned.stack_name,
                        members=planned.planned_members,
                        note={"trigger": "schedule"},
                    )
                )
                return
            if planned.kind == "container":
                restarted = await services.container_actions.restart(
                    authority,
                    environment_id,
                    planned.container_id,
                    note={"trigger": "schedule"},
                    wait=wait,
                )
                settle_joiners(tally, restarted, joiners)
                return
            if services.stacks is None:
                raise RunFailed("compose_unavailable", COMPOSE_UNAVAILABLE)
            await services.stacks.restart(
                guarding(context, authority, planned.members),
                environment_id,
                planned.stack_name,
                also_start=planned.also_start,
            )

        status = await act_on(
            context,
            planned.key,
            explicit=explicit,
            single=single,
            work=restart,
            tally=tally,
            name=planned.label,
        )
        match planned.kind:
            case "service":
                return int(status == "done")
            case "swarm_stack" if outcome:
                return len(outcome[0].force_updated)
            case "swarm_stack":
                return await self._sent_before_failure(context, environment_id, planned.stack_name)
            case _:
                return None

    async def _sent_before_failure(
        self, context: RunContext, environment_id: int, stack_name: str
    ) -> int:
        page = await ActivityEventRepository(context.db).page(
            ActivityFilter(
                action="stack_restarted",
                job_run_id=context.dispatch.run.id,
                environment_id=environment_id,
                target_type="stack",
                target_id=stack_name,
            ),
            limit=1,
        )
        sent = (page.items[0].detail or {}).get("force_updated_count") if page.items else None
        return sent if isinstance(sent, int) else 0
