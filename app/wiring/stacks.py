"""Wiring for stacks and the jobs that deploy them."""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass

from app.auth.principal import Principal
from app.auth.services import AuthRuntime
from app.db.engine import Database, Session
from app.db.repositories.environment import EnvironmentRepository
from app.db.repositories.environment_tls import EnvironmentTlsRepository
from app.db.repositories.resource_control import ResourceControlRepository
from app.db.repositories.stack import StackKind, StackListRepository, StackRepository
from app.db.repositories.stack_dismissal import StackDismissalRepository
from app.db.repositories.stack_git_source import StackGitSourceRepository
from app.db.repositories.team import TeamRepository
from app.db.repositories.user import UserRepository
from app.runtime import AppRuntime
from app.self_identity import SelfIdentitySource, source_of
from app.services.activity import ActivityRecorder
from app.services.compose_setup import ComposeRuntime
from app.services.engine_setup import EngineRuntime
from app.services.git_snapshot import GitSnapshots
from app.services.git_sync import GitSlots, LazyGitSnapshots
from app.services.image_bindings import ImageBindingService
from app.services.object_inspector import EngineObjectInspector
from app.services.registry_setup import RegistryRuntime
from app.services.stack_candidates import StackCandidates
from app.services.stack_confirmations import StackConfirmations
from app.services.stack_contexts import StackContextService
from app.services.stack_credential_offers import StackCredentialOffers
from app.services.stack_deploy import StackValidator
from app.services.stack_detail_queries import StackDetailQueries
from app.services.stack_gate import StackGate
from app.services.stack_git import StackGitService
from app.services.stack_host_read import StackHostReader
from app.services.stack_inputs import StackInputs
from app.services.stack_jobs import JobResult as StackJobResult
from app.services.stack_jobs import StackJobKind, StackJobRegistry, StackProgress, StackReview
from app.services.stack_list_queries import StackListQueries
from app.services.stack_logs import StackLogService
from app.services.stack_name_checks import StackNameChecks
from app.services.stacks import StackService
from app.services.swarm_stack_actions import SwarmStackActions
from app.services.swarm_stack_adopt import SwarmStackAdopter
from app.services.swarm_stack_plan import SwarmStackPlanner
from app.wiring.access import AccessServices, open_session_services
from app.wiring.registries import build_image_bindings, build_pull_access


@dataclass(frozen=True, slots=True)
class StackServices:
    """The stack services for one request, and the running jobs."""

    gate: StackGate
    offers: StackCredentialOffers
    lists: StackListQueries
    details: StackDetailQueries
    candidates: StackCandidates
    confirmations: StackConfirmations
    actions: StackService
    jobs: StackJobRegistry
    swarm_planner: SwarmStackPlanner
    swarm_actions: SwarmStackActions
    swarm_adopter: SwarmStackAdopter
    logs: StackLogService
    reader: StackHostReader
    contexts: StackContextService
    git: StackGitService | None = None


@dataclass(frozen=True, slots=True)
class StackParts:
    """What the Compose and Swarm stack services share, built once per request."""

    stacks: StackRepository
    control_repo: ResourceControlRepository
    tls: EnvironmentTlsRepository
    bindings: ImageBindingService | None
    validator: StackValidator
    gate: StackGate
    inputs: StackInputs
    names: StackNameChecks
    offers: StackCredentialOffers
    lists: StackListQueries
    details: StackDetailQueries
    candidates: StackCandidates
    confirmations: StackConfirmations
    planner: SwarmStackPlanner
    logs: StackLogService


def build_stack_parts(
    db: Session,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    compose: ComposeRuntime,
    registries: RegistryRuntime | None,
    access: AccessServices,
    inspector: EngineObjectInspector,
    activity: ActivityRecorder,
    self_identity: SelfIdentitySource | None = None,
) -> StackParts:
    clock = runtime.clock
    hosts = inspector.hosts
    poke = engine.refresher.poke
    tls = EnvironmentTlsRepository(db, engine.vault, clock)
    stacks = StackRepository(db, engine.vault, clock)
    control_repo = ResourceControlRepository(db, clock)
    credentials = build_pull_access(db, runtime, registries)
    bindings = (
        None
        if registries is None
        else build_image_bindings(db, runtime, access.authoriser, hosts, activity)
    )
    validator = StackValidator(
        authoriser=access.authoriser,
        inspector=inspector,
        controls=control_repo,
        credentials=credentials,
        imported=engine.imported_volumes,
    )
    gate = StackGate(
        authoriser=access.authoriser, inspector=inspector, stacks=stacks, locks=engine.locks
    )
    inputs = StackInputs(stacks=stacks, runtime=compose)
    names = StackNameChecks(inspector=inspector, stacks=stacks, poke=poke)
    offers = StackCredentialOffers(bindings)
    lists = StackListQueries(
        authoriser=access.authoriser,
        inspector=inspector,
        stacks=stacks,
        listing=StackListRepository(db),
        dismissals=StackDismissalRepository(db, clock),
        runtime=compose,
    )
    details = StackDetailQueries(
        authoriser=access.authoriser,
        inspector=inspector,
        gate=gate,
        controls=access.controls,
        stacks=stacks,
        users=UserRepository(db, clock),
        teams=TeamRepository(db, clock),
        runtime=compose,
        locks=engine.locks,
        git_sources=StackGitSourceRepository(db, engine.vault, clock),
    )
    candidates = StackCandidates(
        authoriser=access.authoriser,
        inspector=inspector,
        gate=gate,
        inputs=inputs,
        names=names,
        validator=validator,
        runtime=compose,
        tls=tls,
    )
    confirmations = StackConfirmations(
        authoriser=access.authoriser,
        inspector=inspector,
        gate=gate,
        inputs=inputs,
        control_repo=control_repo,
        stacks=stacks,
        runtime=compose,
        tls=tls,
        self_identity=self_identity,
    )
    planner = SwarmStackPlanner(
        authoriser=access.authoriser,
        inspector=inspector,
        hosts=hosts,
        environments=EnvironmentRepository(db, clock),
        stacks=stacks,
        inputs=inputs,
        names=names,
        offers=offers,
        credentials=credentials,
        control_repo=control_repo,
        tls=tls,
        locks=engine.locks,
        poke=poke,
        imported=engine.imported_volumes,
    )
    logs = StackLogService(
        authoriser=access.authoriser,
        inspector=inspector,
        stacks=gate,
        rows=stacks,
        slots=engine.stream_slots,
        poke=poke,
        instance_name=engine.instance_name,
    )
    return StackParts(
        stacks=stacks,
        control_repo=control_repo,
        tls=tls,
        bindings=bindings,
        validator=validator,
        gate=gate,
        inputs=inputs,
        names=names,
        offers=offers,
        lists=lists,
        details=details,
        candidates=candidates,
        confirmations=confirmations,
        planner=planner,
        logs=logs,
    )


def build_stack_services(
    db: Session,
    database: Database,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    registries: RegistryRuntime | None,
    access: AccessServices,
    inspector: EngineObjectInspector,
    activity: ActivityRecorder,
    self_identity: SelfIdentitySource | None = None,
    git_slots: GitSlots | None = None,
    git_snapshots: GitSnapshots | None = None,
) -> StackServices:
    """Wire the stack services around the request's authoriser, inspector and recorder.

    Without a registry runtime every pull is anonymous and writes no binding. The Git service
    is built only with `git_slots`, reading through `git_snapshots` when given.
    """
    compose = engine.compose
    if compose is None:
        raise RuntimeError("the Compose runtime has not been started")
    clock = runtime.clock
    hosts = inspector.hosts
    parts = build_stack_parts(
        db, runtime, engine, compose, registries, access, inspector, activity, self_identity
    )
    stacks, control_repo, tls = parts.stacks, parts.control_repo, parts.tls
    bindings, validator, planner = parts.bindings, parts.validator, parts.planner
    gate, inputs, names = parts.gate, parts.inputs, parts.names
    bindings_factory = (
        None
        if registries is None
        else lambda session, recorder: build_image_bindings(
            session, runtime, access.authoriser, hosts, recorder
        )
    )
    poke = engine.refresher.poke
    actions = StackService(
        db=db,
        database=database,
        authoriser=access.authoriser,
        inspector=inspector,
        gate=gate,
        inputs=inputs,
        names=names,
        confirmations=parts.confirmations,
        stacks=stacks,
        environments=EnvironmentRepository(db, clock),
        controls=access.controls,
        control_repo=control_repo,
        validator=validator,
        tls=tls,
        locks=engine.locks,
        runtime=compose,
        activity=activity,
        clock=clock,
        vault=engine.vault,
        bindings=bindings,
        bindings_factory=bindings_factory,
        self_identity=self_identity,
        imported=engine.imported_volumes,
    )
    git = (
        None
        if git_slots is None
        else StackGitService(
            db=db,
            actions=actions,
            authoriser=access.authoriser,
            inspector=inspector,
            gate=gate,
            inputs=inputs,
            stacks=stacks,
            environments=EnvironmentRepository(db, clock),
            validator=validator,
            tls=tls,
            locks=engine.locks,
            runtime=compose,
            activity=activity,
            clock=clock,
            vault=engine.vault,
            snapshots=git_snapshots or LazyGitSnapshots(git_slots),
        )
    )
    return StackServices(
        gate=gate,
        offers=parts.offers,
        lists=parts.lists,
        details=parts.details,
        candidates=parts.candidates,
        confirmations=parts.confirmations,
        actions=actions,
        git=git,
        jobs=engine.stack_jobs,
        logs=parts.logs,
        reader=StackHostReader(
            authoriser=access.authoriser,
            inspector=inspector,
            names=names,
            inputs=inputs,
            planner=planner,
            locks=engine.locks,
            activity=activity,
            poke=poke,
            self_identity=self_identity,
        ),
        contexts=StackContextService(
            db=db,
            inspector=inspector,
            gate=gate,
            stacks=stacks,
            locks=engine.locks,
            activity=activity,
        ),
        swarm_planner=planner,
        swarm_actions=SwarmStackActions(
            db=db,
            database=database,
            authoriser=access.authoriser,
            inspector=inspector,
            planner=planner,
            inputs=inputs,
            stacks=stacks,
            environments=EnvironmentRepository(db, clock),
            controls=access.controls,
            control_repo=control_repo,
            locks=engine.locks,
            runtime=compose,
            activity=activity,
            clock=clock,
            vault=engine.vault,
            bindings=bindings,
            poke=poke,
            bindings_factory=bindings_factory,
            self_identity=self_identity,
            imported=engine.imported_volumes,
        ),
        swarm_adopter=SwarmStackAdopter(
            db=db,
            authoriser=access.authoriser,
            inspector=inspector,
            planner=planner,
            inputs=inputs,
            stacks=stacks,
            environments=EnvironmentRepository(db, clock),
            controls=access.controls,
            locks=engine.locks,
            runtime=compose,
            activity=activity,
            clock=clock,
            poke=poke,
        ),
    )


@asynccontextmanager
async def open_stack_services(
    database: Database,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    registries: RegistryRuntime | None,
    self_identity: SelfIdentitySource | None = None,
    git_slots: GitSlots | None = None,
) -> AsyncIterator[StackServices]:
    """Open the stack services on a database session of their own, closed with the block.

    For work that outlives a request: a job opens its services here and holds the session only
    while it runs.
    """
    async with open_session_services(database, runtime, engine) as own:
        yield build_stack_services(
            own.db,
            database,
            runtime,
            engine,
            registries,
            own.access,
            own.inspector,
            own.activity,
            self_identity,
            git_slots,
        )


def app_stack_services(state: AppRuntime) -> AbstractAsyncContextManager[StackServices]:
    """Open the stack services on a fresh session of the running application's database."""
    engine = state.require_engine()
    return open_stack_services(
        state.require_database(),
        state.auth,
        engine,
        state.registries,
        source_of(state),
        state.git_fetch_slots,
    )


type StackWork = Callable[[StackServices, StackProgress], Awaitable[StackJobResult]]


def start_stack_job(
    state: AppRuntime,
    principal: Principal,
    environment_id: int,
    kind: StackJobKind,
    stack: str,
    work: StackWork,
    *,
    stack_kind: StackKind = "compose",
    review: StackReview | None = None,
) -> str:
    """Start a stack operation in the background and return the job id; TooManyStackJobs.

    `work` runs on services opened for the job, so the operation authorises again on a session
    of its own and a grant revoked since the form was shown stops it.
    """
    engine = state.require_engine()
    registries = state.registries

    async def run(progress: StackProgress) -> StackJobResult:
        async with open_stack_services(
            state.require_database(),
            state.auth,
            engine,
            registries,
            source_of(state),
        ) as services:
            return await work(services, progress)

    return engine.stack_jobs.start(
        kind, principal, environment_id, stack, run, stack_kind=stack_kind, review=review
    )
