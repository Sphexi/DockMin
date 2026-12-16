"""Wiring for images, their pull and push jobs, and bulk binding."""

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass

from app.auth.principal import Principal
from app.auth.services import AuthRuntime
from app.db.engine import Database, Session
from app.db.repositories.environment_access import EnvironmentAccessRepository
from app.db.repositories.image_binding import ImageBindingRepository
from app.db.repositories.image_update_status import ImageUpdateStatusRepository
from app.db.repositories.registry_access import RegistryAccessRepository
from app.runtime import AppRuntime
from app.services.activity import ActivityRecorder
from app.services.binding_candidates import BindingCandidateScanner
from app.services.bulk_binding_store import BulkBindingReviewStore
from app.services.bulk_bindings import BulkBindingService
from app.services.engine_setup import EngineRuntime
from app.services.image_bindings import ImageBindingService, SetCandidates
from app.services.image_jobs import ImageJobRegistry, JobProgress, JobResult
from app.services.image_queries import ImageQueryService
from app.services.image_updates import ImageUpdateService
from app.services.image_views import PullPlan, PushPlan
from app.services.images import ImageActionService
from app.services.object_inspector import EngineObjectInspector, HostClients
from app.services.registry_setup import RegistryRuntime
from app.services.replaced_images import ReplacedImages
from app.wiring.access import AccessServices, open_session_services
from app.wiring.registries import (
    build_image_bindings,
    build_pull_credentials,
    build_registry_resolver,
)


@dataclass(frozen=True, slots=True)
class ImageServices:
    """The image services for one request, and the registry of running jobs."""

    queries: ImageQueryService
    actions: ImageActionService
    bindings: ImageBindingService
    binding_candidates: BindingCandidateScanner
    updates: ImageUpdateService
    jobs: ImageJobRegistry


def build_image_services(
    db: Session,
    database: Database,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    registries: RegistryRuntime,
    access: AccessServices,
    inspector: EngineObjectInspector,
    activity: ActivityRecorder,
) -> ImageServices:
    """Wire the image services around the request's authoriser, inspector and recorder."""
    clock = runtime.clock
    hosts = inspector.hosts
    bindings = build_image_bindings(
        db,
        runtime,
        access.authoriser,
        hosts,
        activity,
        resolver=build_registry_resolver(db, runtime, registries),
        manifests=registries.manifests,
    )
    statuses = ImageUpdateStatusRepository(db)
    return ImageServices(
        queries=ImageQueryService(
            authoriser=access.authoriser, hosts=hosts, bindings=bindings, statuses=statuses
        ),
        actions=ImageActionService(
            db=db,
            database=database,
            authoriser=access.authoriser,
            hosts=hosts,
            locks=engine.locks,
            credentials=build_pull_credentials(db, runtime, registries),
            bindings=bindings,
            activity=activity,
            clock=clock,
        ),
        bindings=bindings,
        binding_candidates=BindingCandidateScanner(
            bindings=ImageBindingRepository(db),
            candidates=SetCandidates(
                access=RegistryAccessRepository(db),
                environments=EnvironmentAccessRepository(db),
            ),
            resolver=build_registry_resolver(db, runtime, registries),
            manifests=registries.manifests,
            hosts=hosts,
            authoriser=access.authoriser,
        ),
        updates=ImageUpdateService(
            bindings=ImageBindingRepository(db),
            resolver=build_registry_resolver(db, runtime, registries),
            hosts=hosts,
            authoriser=access.authoriser,
            manifests=registries.manifests,
            state=registries.update_checks,
            clock=clock,
            statuses=statuses,
        ),
        jobs=engine.image_jobs,
    )


def build_replaced_images(
    db: Session,
    runtime: AuthRuntime,
    hosts: HostClients,
    images: ImageActionService,
    poke: Callable[[int], None],
) -> ReplacedImages:
    """Wire the replaced-image records and their removal around a run's own session."""
    return ReplacedImages(db=db, hosts=hosts, images=images, clock=runtime.clock, poke=poke)


@asynccontextmanager
async def open_image_services(
    database: Database, runtime: AuthRuntime, engine: EngineRuntime, registries: RegistryRuntime
) -> AsyncIterator[ImageServices]:
    """Open the image services on a database session of their own, closed with the block.

    For work that outlives a request: a job opens its services here and holds the session only
    while it runs.
    """
    async with open_session_services(database, runtime, engine) as own:
        yield build_image_services(
            own.db, database, runtime, engine, registries, own.access, own.inspector, own.activity
        )


def app_image_services(state: AppRuntime) -> AbstractAsyncContextManager[ImageServices]:
    """Open the image services on a fresh session of the running application's database."""
    engine, registries = state.require_engine(), state.require_registries()
    return open_image_services(state.require_database(), state.auth, engine, registries)


def start_pull_job(
    state: AppRuntime, principal: Principal, environment_id: int, plan: PullPlan
) -> str:
    """Start a pull in the background and return the job id; TooManyJobs at the limits.

    The job authorises again on a session of its own, so a grant revoked since the plan was made
    stops it.
    """
    engine, registries = state.require_engine(), state.require_registries()

    async def run(progress: JobProgress) -> JobResult:
        async with open_image_services(
            state.require_database(), state.auth, engine, registries
        ) as services:
            outcome = await services.actions.pull(
                principal, environment_id, plan, progress=progress
            )
        return JobResult(f"Pulled {outcome.reference.familiar}.", outcome.image_id, outcome.binding)

    return engine.image_jobs.start("pull", principal, environment_id, plan.reference.familiar, run)


def start_push_job(
    state: AppRuntime, principal: Principal, environment_id: int, plan: PushPlan
) -> str:
    """Start a push in the background and return the job id; TooManyJobs at the limits."""
    engine, registries = state.require_engine(), state.require_registries()

    async def run(progress: JobProgress) -> JobResult:
        async with open_image_services(
            state.require_database(), state.auth, engine, registries
        ) as services:
            outcome = await services.actions.push(
                principal, environment_id, plan, progress=progress
            )
        return JobResult(f"Pushed {outcome.reference.familiar}.", outcome.image_id, outcome.binding)

    return engine.image_jobs.start("push", principal, environment_id, plan.reference.familiar, run)


BINDING_REVIEW_JOB_LABEL = "Bind unbound images"


@dataclass(frozen=True, slots=True)
class BulkBindingServices:
    """The bulk binding service for one request and the store of held reviews."""

    service: BulkBindingService
    reviews: BulkBindingReviewStore


def build_bulk_binding_services(
    db: Session,
    database: Database,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    registries: RegistryRuntime,
    access: AccessServices,
    inspector: EngineObjectInspector,
    activity: ActivityRecorder,
) -> BulkBindingServices:
    """Wire the service over the image services of one session."""
    images = build_image_services(
        db, database, runtime, engine, registries, access, inspector, activity
    )
    service = BulkBindingService(
        authoriser=access.authoriser,
        hosts=inspector.hosts,
        scanner=images.binding_candidates,
        bindings=images.bindings,
        binding_rows=ImageBindingRepository(db),
        access=RegistryAccessRepository(db),
        reviews=engine.bulk_binding_reviews,
    )
    return BulkBindingServices(service, engine.bulk_binding_reviews)


@asynccontextmanager
async def open_bulk_binding_services(
    database: Database,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    registries: RegistryRuntime,
) -> AsyncIterator[BulkBindingServices]:
    """Open the services on a database session of their own, closed with the block."""
    async with open_session_services(database, runtime, engine) as own:
        yield build_bulk_binding_services(
            own.db, database, runtime, engine, registries, own.access, own.inspector, own.activity
        )


def app_bulk_binding_services(
    state: AppRuntime,
) -> AbstractAsyncContextManager[BulkBindingServices]:
    """Open the services on a fresh session of the running application's database."""
    engine, registries = state.require_engine(), state.require_registries()
    return open_bulk_binding_services(state.require_database(), state.auth, engine, registries)


def start_bulk_binding_review(state: AppRuntime, principal: Principal, environment_id: int) -> str:
    """Start the review in the background and return the job id; TooManyJobs at the limits.

    The job authorises again on a session of its own, and keeps its finished review in the
    engine's store under a token it reports in the job's result.
    """
    engine = state.require_engine()

    async def run(progress: JobProgress) -> JobResult:
        async with app_bulk_binding_services(state) as services:
            review = await services.service.review(principal, environment_id, progress)
            token = services.reviews.put(principal.user_id, environment_id, review)
        return JobResult("The review is ready.", flags={"review": token})

    return engine.image_jobs.start(
        "bulk_binding_review", principal, environment_id, BINDING_REVIEW_JOB_LABEL, run
    )
