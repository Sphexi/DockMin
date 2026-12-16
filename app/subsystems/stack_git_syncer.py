"""stack-git-syncer: redeploys Git-backed Compose stacks when their repository's ref has moved."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import timedelta
from typing import ClassVar, Final

from app.auth.errors import SELF_PROTECTED_REASON, ValidationFailed
from app.auth.principal import Principal
from app.db.repositories.activity_event import DetailValue
from app.db.repositories.registry_credential import SecretUnreadableError
from app.db.repositories.resource_control import canonical_stack_key
from app.db.repositories.scheduled_job import OverrunPolicy, ScheduleKind
from app.db.repositories.stack import StackKind, StackRepository
from app.db.repositories.stack_git_source import StackGitSourceRepository
from app.docker_engine.errors import EngineError
from app.scheduler.model import RunFailed, RunResult
from app.self_identity import SelfIdentity, SelfIdentitySource, no_identity
from app.services.access import is_canonical_id
from app.services.acting import AutomationAuthority
from app.services.activity import ActivityRecorder
from app.services.authorisation import Authoriser
from app.services.environment_pass import EnvironmentPass
from app.services.git_sync import SourceUnavailable, StackGitFetcher
from app.services.object_inspector import EnvironmentUnavailable, ObjectTooLarge, unavailable_from
from app.services.object_locks import ObjectKey
from app.services.stack_common import changed_since_deploy
from app.subsystems.acting_run import (
    ObjectStatus,
    ObjectTally,
    act_on,
    check_suppressed,
    failure_reason,
    forecast_busy,
    permitted,
    record_unwritable,
)
from app.subsystems.base import (
    OWNER_ACCESS_LOST,
    RuleParameters,
    RunContext,
    Subsystem,
    SubsystemDeps,
    TargetPreview,
    environment_outcome,
)
from app.subsystems.pattern_targets import no_match, rotated, visible_stack_names
from app.subsystems.run_listing import RunListing, guarding
from app.subsystems.selectors import (
    SelectorKind,
    StackPatternTarget,
    StackTarget,
    canonical,
    parse_selector_text,
)
from app.subsystems.target_previews import preview_matches
from app.wiring.runs import RunServices, check_target, run_services

NAME: Final = "stack-git-syncer"
TARGET_MISSING: Final = "The automation's target was not found."
COMPOSE_UNAVAILABLE: Final = "Compose is not available."
OWNER_MISSING: Final = "The automation has no owner to fetch as."
MAX_EXAMINED: Final = 200
NOT_GIT_BACKED: Final = "not_git_backed"
COMMIT_PINNED: Final = "commit_pinned"
CREDENTIAL_UNREADABLE: Final = "git_auth_failed"
UNCHANGED: Final = "unchanged"
SYNC_NOTE: Final[dict[str, DetailValue]] = {"trigger": "git"}
_RACED_REFUSALS: Final = frozenset(
    {
        COMMIT_PINNED,
        NOT_GIT_BACKED,
        "pending_changes",
        "not_running",
        "partly_stopped",
        "changed_since_review",
    }
)


class StackGitSyncerParameters(RuleParameters):
    """The syncer takes no parameters of its own."""


class SyncTally(ObjectTally):
    """Counts a sync run; a refusal that is also a verdict the run reaches counts as a skip."""

    def __init__(self) -> None:
        super().__init__(done_name="synced", plan_name="would_sync")
        self.track_targets()
        self.unchanged = 0
        self.failed = 0

    def record(
        self,
        status: ObjectStatus,
        *,
        attempted: bool,
        name: str | None = None,
        reason: str | None = None,
    ) -> None:
        """Count one target, turning a raced refusal into the skip it is."""
        if status == "failed" and reason in _RACED_REFUSALS:
            status = "skipped"
        if status == "skipped" and reason == UNCHANGED:
            self.unchanged += 1
        if status in ("failed", "exhausted"):
            self.failed += 1
        super().record(status, attempted=attempted, name=name, reason=reason)


class GitSyncFetcher:
    """Holds the fetcher a subsystem instance syncs through, built on first use."""

    def __init__(self, deps: SubsystemDeps, fetcher: StackGitFetcher | None = None) -> None:
        self._deps = deps
        self._fetcher = fetcher

    def get(self) -> StackGitFetcher:
        """Return the fetcher, taking the instance's fetch slots when it has them."""
        if self._fetcher is None:
            self._fetcher = StackGitFetcher(self._deps.git_slots)
        return self._fetcher


async def sync_target(
    context: RunContext,
    services: RunServices,
    deps: SubsystemDeps,
    fetcher: StackGitFetcher,
    identity: SelfIdentity,
    environment_id: int,
    host: RunListing,
    name: str,
    tally: SyncTally,
    *,
    single: bool,
    explicit: bool,
) -> None:
    """Sync one named stack from its repository as the run's actor, recording how it ended.

    Raises RunFailed `target_missing` for a stack the rule's owner cannot see or that is not a
    Compose stack, and EnvironmentUnavailable when the host cannot be read. A pinned or
    not Git-backed stack is skipped before anything is fetched or written.
    """
    stacks = StackRepository(context.db, deps.engine.vault, context.clock)
    row = await stacks.get_folded(environment_id, name)
    if row is None or row.kind != "compose":
        raise RunFailed("target_missing", TARGET_MISSING)
    key = ObjectKey(environment_id, "stack", canonical_stack_key(row.name))
    if await context.standing(key) == "hidden":
        raise RunFailed("target_missing", TARGET_MISSING)
    tally.resolved(name)
    sources = StackGitSourceRepository(context.db, deps.engine.vault, context.clock)
    source = await sources.get(row.id)
    if source is None:
        tally.record("skipped", attempted=False, reason=NOT_GIT_BACKED)
        return
    if source.ref_kind == "commit":
        tally.record("skipped", attempted=False, reason=COMMIT_PINNED)
        return
    try:
        project = await host.projects.members(key.object_id)
    except EngineError as error:
        raise unavailable_from(error) from None
    except ObjectTooLarge as error:
        tally.record("failed", attempted=False, reason=failure_reason(error))
        return
    members = tuple(
        ObjectKey(environment_id, "container", c.id)
        for c in project
        if is_canonical_id("container", c.id)
    )
    if identity.protects_stack(environment_id, row.name) or any(
        identity.protects_container(member.object_id) for member in members
    ):
        tally.record("skipped", attempted=False, reason=SELF_PROTECTED_REASON)
        return
    try:
        allowed = len(members) == len(project) and await permitted(context, key, *members)
    except ObjectTooLarge as error:
        tally.record("failed", attempted=False, reason=failure_reason(error))
        return
    if not allowed:
        record_unwritable(tally, explicit=explicit, name=name)
        return
    for held in (key, *members):
        if await check_suppressed(context, held, single=single, tally=tally, name=name):
            return
    rule, _ = context.rule_scope()
    owner = rule.created_by_user_id
    if owner is None:
        raise RunFailed(OWNER_ACCESS_LOST, OWNER_MISSING)
    try:
        token = sources.open_credential(source)
    except SecretUnreadableError:
        if not context.dry_run:
            await sources.record_check(row.id, remote_commit=None, code=CREDENTIAL_UNREADABLE)
        tally.record("failed", attempted=False, reason="secret_unreadable")
        return
    try:
        remote = await fetcher.resolve(source, token, user_id=owner)
    except SourceUnavailable as unavailable:
        if not context.dry_run:
            await sources.record_check(row.id, remote_commit=None, code=unavailable.reason)
        tally.record("failed", attempted=False, reason=unavailable.reason)
        return
    if not context.dry_run:
        await sources.record_check(row.id, remote_commit=remote, code=None)
    if remote == source.stored_commit and remote == source.deployed_commit:
        tally.record("skipped", attempted=False, reason=UNCHANGED)
        return
    if changed_since_deploy(
        row.compose_file_digest,
        row.deployed_file_digest,
        row.inputs_digest,
        row.deployed_inputs_digest,
    ):
        tally.record("skipped", attempted=False, reason="pending_changes")
        return
    running = [c for c in project if c.state == "running"]
    if not running:
        tally.record("skipped", attempted=False, reason="not_running")
        return
    if len(running) != len(project):
        tally.record("skipped", attempted=False, reason="partly_stopped")
        return
    if context.dry_run:
        if deps.engine.compose is None:
            raise RunFailed("compose_unavailable", COMPOSE_UNAVAILABLE)
        if forecast_busy(deps.engine.locks, [key, *members], single=single):
            tally.record("busy", attempted=False)
            return
        tally.record("done", attempted=False, name=row.name)
        return
    try:
        snapshot = await fetcher.take(source, token, user_id=owner)
    except SourceUnavailable as unavailable:
        await sources.record_check(row.id, remote_commit=None, code=unavailable.reason)
        tally.record("failed", attempted=False, reason=unavailable.reason)
        return
    await sources.record_check(row.id, remote_commit=snapshot.commit, code=None)
    snapshot = replace(snapshot, source_updated_at=source.updated_at)
    stack_service = services.stacks
    if stack_service is None:
        raise RunFailed("compose_unavailable", COMPOSE_UNAVAILABLE)
    synced_name = row.name

    async def sync(authority: AutomationAuthority) -> None:
        await stack_service.sync_from_git(
            guarding(context, authority, members),
            environment_id,
            synced_name,
            snapshot,
            SYNC_NOTE,
        )

    await act_on(
        context,
        key,
        explicit=explicit,
        single=single,
        work=sync,
        tally=tally,
        name=row.name,
    )
    host.projects.changed(key.object_id)


async def sync_names(
    context: RunContext,
    deps: SubsystemDeps,
    fetcher: StackGitFetcher,
    self_identity: SelfIdentitySource,
    environment_id: EnvironmentPass,
    names: Sequence[str],
    *,
    dynamic: bool,
    matched: int,
    extra: dict[str, DetailValue] | None = None,
) -> RunResult:
    """Sync each named stack in turn and return the run's result."""
    services = run_services(
        context,
        deps,
        stacks=not context.dry_run,
        self_identity=self_identity,
    )
    identity = self_identity()
    tally = SyncTally()
    for _ in range(matched - len(names)):
        tally.begin(None)
        tally.record("deferred", attempted=False)
    single = not dynamic and len(names) == 1
    host = RunListing(context, services.hosts, environment_id, names)
    for name in names:
        tally.begin(name)
        try:
            await sync_target(
                context,
                services,
                deps,
                fetcher,
                identity,
                environment_id,
                host,
                name,
                tally,
                single=single,
                explicit=not dynamic,
            )
        except EnvironmentUnavailable as error:
            raise environment_outcome(error) from None
        except RunFailed as failed:
            if single or failed.reason != "target_missing":
                raise
            if not dynamic:
                tally.missing(name)
    if tally.targets_found == 0:
        if dynamic:
            raise no_match()
        raise RunFailed("target_missing", TARGET_MISSING)
    detail: dict[str, DetailValue] = {
        "matched": matched,
        "unchanged": tally.unchanged,
        "failed": tally.failed,
    }
    detail.update(extra or {})
    return tally.result(dry_run=context.dry_run, extra=detail)


class StackGitSyncer(Subsystem):
    """Redeploys Compose stacks deployed from a repository when its ref has a newer commit."""

    name = NAME
    parameters_model = StackGitSyncerParameters
    event_policy = "per_action"
    schedule_kinds: ClassVar[frozenset[ScheduleKind]] = frozenset({"cron", "interval"})
    min_interval_seconds = 300
    overrun_policy = "skip"
    allowed_overrun_policies: ClassVar[frozenset[OverrunPolicy]] = frozenset({"skip"})
    cancellation_safe = False
    catch_up = False
    run_timeout = timedelta(minutes=30)
    lock_wait = 60.0
    suppression_window = timedelta(minutes=5)
    failure_threshold = 5
    max_concurrent_runs: ClassVar[int | None] = 2
    requires_environment = True
    supports_dry_run = True
    target_kinds: ClassVar[frozenset[SelectorKind]] = frozenset({"stack", "stack_pattern"})
    stack_kinds: ClassVar[frozenset[StackKind]] = frozenset({"compose"})

    def __init__(
        self,
        deps: SubsystemDeps,
        *,
        self_identity: SelfIdentitySource | None = None,
        fetcher: StackGitFetcher | None = None,
    ) -> None:
        super().__init__(deps)
        self._self_identity = self_identity or no_identity
        self._fetcher = GitSyncFetcher(deps, fetcher)

    def parse_selector(self, text: str) -> str:
        """Validate a stack or stack-pattern target and return its canonical form."""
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
        """List the stacks the selector matches that the viewer can read."""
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
        """Sync the rule's stacks; a dry run resolves refs and reports what would be synced."""
        rule, environment_id = context.rule_scope()
        try:
            selector = parse_selector_text(rule.target_selector, self.target_kinds)
        except ValidationFailed:
            raise RunFailed("selector_invalid", "The automation's target is not valid.") from None
        match selector:
            case StackTarget(names=named):
                return await sync_names(
                    context,
                    self._deps,
                    self._fetcher.get(),
                    self._self_identity,
                    environment_id,
                    named,
                    dynamic=False,
                    matched=len(named),
                )
            case StackPatternTarget():
                stacks = StackRepository(context.db, self._deps.engine.vault, context.clock)
                found = await visible_stack_names(
                    context, stacks, environment_id, selector, self.stack_kinds
                )
                if not found:
                    raise no_match()
                names = rotated(found, context.dispatch.run.id)[:MAX_EXAMINED]
                return await sync_names(
                    context,
                    self._deps,
                    self._fetcher.get(),
                    self._self_identity,
                    environment_id,
                    names,
                    dynamic=True,
                    matched=len(found),
                )
            case _:
                raise RunFailed("selector_invalid", "The automation's target is not valid.")
