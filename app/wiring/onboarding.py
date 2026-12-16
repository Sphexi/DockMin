"""Wiring for the onboarding flow: its service, the review jobs and the held reviews."""

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass

from app.auth.principal import Principal
from app.auth.services import AuthRuntime
from app.db.engine import Database, Session
from app.db.repositories.image_binding import ImageBindingRepository
from app.db.repositories.resource_control import ResourceControlRepository
from app.db.repositories.team import TeamRepository
from app.db.repositories.user import UserRepository
from app.runtime import AppRuntime
from app.self_identity import SelfIdentitySource, source_of
from app.services.activity import ActivityRecorder
from app.services.engine_setup import EngineRuntime
from app.services.grantees import GranteeDirectory
from app.services.image_jobs import ImageJobRegistry, JobProgress, JobResult
from app.services.object_inspector import EngineObjectInspector
from app.services.onboarding import OnboardingService
from app.services.onboarding_objects import UncontrolledObjectScanner
from app.services.onboarding_store import OnboardingReviewStore
from app.services.registry_setup import RegistryRuntime
from app.wiring.access import AccessServices, open_session_services
from app.wiring.images import build_image_services
from app.wiring.stacks import build_stack_services
from app.wiring.swarm import build_swarm_services
from app.wiring.volumes import build_volume_backfill

REVIEW_JOB_LABEL = "Adopt everything on this host"


@dataclass(frozen=True, slots=True)
class OnboardingServices:
    """The onboarding service for one request, the registry of running reviews, and held ones."""

    onboarding: OnboardingService
    jobs: ImageJobRegistry
    reviews: OnboardingReviewStore


def build_onboarding_services(
    db: Session,
    database: Database,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    registries: RegistryRuntime,
    access: AccessServices,
    inspector: EngineObjectInspector,
    activity: ActivityRecorder,
    self_identity: SelfIdentitySource,
) -> OnboardingServices:
    """Wire the onboarding service over the stack, Swarm and image services of one session."""
    clock = runtime.clock
    hosts = inspector.hosts
    stacks = build_stack_services(
        db, database, runtime, engine, registries, access, inspector, activity, self_identity
    )
    swarm = build_swarm_services(
        db, database, runtime, engine, registries, access, inspector, activity, self_identity
    )
    images = build_image_services(
        db, database, runtime, engine, registries, access, inspector, activity
    )
    control_rows = ResourceControlRepository(db, clock)
    backfill = build_volume_backfill(
        db=db,
        clock=clock,
        authoriser=access.authoriser,
        inspector=inspector,
        locks=engine.locks,
        controls=access.controls,
        activity=activity,
    )
    service = OnboardingService(
        db=db,
        authoriser=access.authoriser,
        hosts=hosts,
        stacks=stacks.actions,
        swarm_stacks=stacks.swarm_adopter,
        reader=stacks.reader,
        stack_queries=stacks.queries,
        swarm_queries=swarm.stacks,
        scanner=images.binding_candidates,
        bindings=images.bindings,
        binding_rows=ImageBindingRepository(db),
        controls=access.controls,
        control_rows=control_rows,
        objects=UncontrolledObjectScanner(
            hosts=hosts,
            controls=control_rows,
            identity=self_identity,
            backfill=backfill,
            poke=engine.refresher.poke,
        ),
        grantees=GranteeDirectory(UserRepository(db, clock), TeamRepository(db, clock)),
        locks=engine.locks,
        activity=activity,
    )
    return OnboardingServices(service, engine.image_jobs, engine.onboarding_reviews)


@asynccontextmanager
async def open_onboarding_services(
    database: Database,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    registries: RegistryRuntime,
    self_identity: SelfIdentitySource,
) -> AsyncIterator[OnboardingServices]:
    """Open the onboarding services on a database session of their own, closed with the block."""
    async with open_session_services(database, runtime, engine) as own:
        yield build_onboarding_services(
            own.db,
            database,
            runtime,
            engine,
            registries,
            own.access,
            own.inspector,
            own.activity,
            self_identity,
        )


def app_onboarding_services(state: AppRuntime) -> AbstractAsyncContextManager[OnboardingServices]:
    """Open the onboarding services on a fresh session of the running application's database."""
    engine, registries = state.require_engine(), state.require_registries()
    return open_onboarding_services(
        state.require_database(),
        state.auth,
        engine,
        registries,
        source_of(state),
    )


def start_onboarding_review(state: AppRuntime, principal: Principal, environment_id: int) -> str:
    """Start the review in the background and return the job id; TooManyJobs at the limits.

    The job authorises again on a session of its own, and keeps its finished review in the
    engine's store under a token it reports in the job's result.
    """
    engine = state.require_engine()

    async def run(progress: JobProgress) -> JobResult:
        async with app_onboarding_services(state) as services:
            review = await services.onboarding.review(principal, environment_id, progress)
            token = services.reviews.put(principal.user_id, environment_id, review)
        return JobResult("The review is ready.", flags={"review": token})

    return engine.image_jobs.start(
        "onboarding_review", principal, environment_id, REVIEW_JOB_LABEL, run
    )
