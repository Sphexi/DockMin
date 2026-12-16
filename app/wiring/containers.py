"""Wiring for containers: lists, actions, recreation, files, export, import and their jobs."""

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from app.auth.services import AuthRuntime, build_session_service
from app.config import Settings
from app.db.engine import Database, Session
from app.db.repositories.team import TeamRepository
from app.db.repositories.user import UserRepository
from app.runtime import AppRuntime
from app.self_identity import SelfIdentitySource, source_of
from app.services.activity import ActivityRecorder
from app.services.authorisation import Authoriser
from app.services.container_actions import ContainerActionService
from app.services.container_create import ContainerCreateService
from app.services.container_export import ContainerExportService
from app.services.container_files import ContainerFileSlots, ContainerFilesService
from app.services.container_import import ContainerImportService
from app.services.container_jobs import ContainerJobHost
from app.services.container_joiners import ContainerJoinerService
from app.services.container_logs import ContainerLogService
from app.services.container_recreate import ContainerRecreateService
from app.services.container_stats import ContainerStatsService
from app.services.containers import ContainerService
from app.services.engine_setup import EngineRuntime
from app.services.image_bindings import ImageBindingService
from app.services.object_inspector import EngineObjectInspector
from app.services.open_recreates import RecreateHost
from app.services.pull_credentials import PullCredentialResolver
from app.services.registry_setup import RegistryRuntime
from app.services.terminals import TerminalService
from app.wiring.access import AccessServices, open_session_services
from app.wiring.registries import build_image_bindings, build_pull_access


@dataclass(frozen=True, slots=True)
class ContainerServices:
    """The container services for one request."""

    queries: ContainerService
    actions: ContainerActionService
    creation: ContainerCreateService
    recreation: ContainerRecreateService
    joiners: ContainerJoinerService
    stats: ContainerStatsService
    logs: ContainerLogService
    terminals: TerminalService
    bindings: ImageBindingService


def build_container_queries(
    db: Session, runtime: AuthRuntime, access: AccessServices, inspector: EngineObjectInspector
) -> ContainerService:
    """Wire the container list and detail reads."""
    return ContainerService(
        authoriser=access.authoriser,
        inspector=inspector,
        controls=access.controls,
        effective=access.effective,
        users=UserRepository(db, runtime.clock),
        teams=TeamRepository(db, runtime.clock),
    )


def build_container_actions(
    db: Session,
    database: Database,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    access: AccessServices,
    inspector: EngineObjectInspector,
    activity: ActivityRecorder,
    self_identity: SelfIdentitySource | None = None,
) -> ContainerActionService:
    """Wire the actions on existing containers."""
    return ContainerActionService(
        db=db,
        database=database,
        authoriser=access.authoriser,
        inspector=inspector,
        locks=engine.locks,
        controls=access.controls,
        activity=activity,
        clock=runtime.clock,
        self_identity=self_identity,
    )


def build_container_recreation(
    db: Session,
    database: Database,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    access: AccessServices,
    inspector: EngineObjectInspector,
    activity: ActivityRecorder,
    credentials: PullCredentialResolver,
    bindings: ImageBindingService | None,
    self_identity: SelfIdentitySource | None = None,
) -> ContainerRecreateService:
    """Wire container recreation; without `bindings` a pull writes none."""
    return ContainerRecreateService(
        db=db,
        database=database,
        authoriser=access.authoriser,
        inspector=inspector,
        locks=engine.locks,
        controls=access.controls,
        activity=activity,
        clock=runtime.clock,
        credentials=credentials,
        bindings=bindings,
        self_identity=self_identity,
        sections=engine.sections,
    )


def build_container_services(
    db: Session,
    database: Database,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    access: AccessServices,
    inspector: EngineObjectInspector,
    activity: ActivityRecorder,
    settings: Settings | None = None,
    registries: RegistryRuntime | None = None,
    self_identity: SelfIdentitySource | None = None,
) -> ContainerServices:
    """Wire the container services around the request's authoriser, inspector and recorder.

    Terminals need `settings` to re-check the browser session while one is open; without it a
    terminal cannot be opened. Without a registry runtime every pull is anonymous and writes
    no binding.
    """
    clock = runtime.clock
    bindings = build_image_bindings(db, runtime, access.authoriser, inspector.hosts, activity)
    credentials = build_pull_access(db, runtime, registries)
    actions = build_container_actions(
        db, database, runtime, engine, access, inspector, activity, self_identity
    )
    recreation = build_container_recreation(
        db,
        database,
        runtime,
        engine,
        access,
        inspector,
        activity,
        credentials,
        None if registries is None else bindings,
        self_identity,
    )
    return ContainerServices(
        queries=build_container_queries(db, runtime, access, inspector),
        actions=actions,
        creation=ContainerCreateService(
            db=db,
            database=database,
            authoriser=access.authoriser,
            inspector=inspector,
            locks=engine.locks,
            controls=access.controls,
            activity=activity,
            clock=clock,
            credentials=credentials,
            bindings=None if registries is None else bindings,
            self_identity=self_identity,
            sections=engine.sections,
        ),
        recreation=recreation,
        joiners=ContainerJoinerService(
            authoriser=access.authoriser,
            hosts=inspector.hosts,
            recreation=recreation,
            actions=actions,
            activity=activity,
        ),
        stats=ContainerStatsService(
            authoriser=access.authoriser, inspector=inspector, slots=engine.stream_slots
        ),
        logs=ContainerLogService(
            authoriser=access.authoriser,
            inspector=inspector,
            slots=engine.stream_slots,
            instance_name=engine.instance_name,
        ),
        terminals=TerminalService(
            database=database,
            authoriser=access.authoriser,
            inspector=inspector,
            runtime=engine,
            activity=activity,
            clock=clock,
            sessions=None if settings is None else build_session_service(db, settings, runtime),
            scope=partial(_terminal_scope, database, runtime, engine, settings, self_identity),
            self_identity=self_identity,
        ),
        bindings=bindings,
    )


@asynccontextmanager
async def open_container_services(
    database: Database,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    settings: Settings | None,
    registries: RegistryRuntime | None = None,
    self_identity: SelfIdentitySource | None = None,
) -> AsyncIterator[ContainerServices]:
    """Open the container services on a database session of their own, closed with the block.

    For work that outlives a request's session: a stream or terminal authorises on one of these,
    and holds no session while it runs.
    """
    async with open_session_services(database, runtime, engine) as own:
        yield build_container_services(
            own.db,
            database,
            runtime,
            engine,
            own.access,
            own.inspector,
            own.activity,
            settings,
            registries,
            self_identity,
        )


@asynccontextmanager
async def _terminal_scope(
    database: Database,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    settings: Settings | None,
    self_identity: SelfIdentitySource | None,
) -> AsyncIterator[TerminalService]:
    async with open_container_services(
        database, runtime, engine, settings, self_identity=self_identity
    ) as services:
        yield services.terminals


def app_container_services(state: AppRuntime) -> AbstractAsyncContextManager[ContainerServices]:
    """Open the container services on a fresh session of the running application's database."""
    engine = state.require_engine()
    return open_container_services(
        state.require_database(),
        state.auth,
        engine,
        state.settings,
        state.registries,
        source_of(state),
    )


def build_container_export_service(
    runtime: AuthRuntime,
    engine: EngineRuntime,
    access: AccessServices,
    inspector: EngineObjectInspector,
    activity: ActivityRecorder,
    containers: ContainerServices,
    self_identity: SelfIdentitySource | None = None,
) -> ContainerExportService:
    """Wire the container export service over the creation service's form state."""
    return ContainerExportService(
        authoriser=access.authoriser,
        inspector=inspector,
        creation=containers.creation,
        locks=engine.locks,
        activity=activity,
        clock=runtime.clock,
        self_identity=self_identity,
    )


@asynccontextmanager
async def open_container_export_service(state: AppRuntime) -> AsyncIterator[ContainerExportService]:
    """Open the export service on its own session, for a response that outlives the request."""
    engine = state.require_engine()
    runtime, database = state.auth, state.require_database()
    identity = source_of(state)
    async with open_session_services(database, runtime, engine) as own:
        containers = build_container_services(
            own.db,
            database,
            runtime,
            engine,
            own.access,
            own.inspector,
            own.activity,
            state.settings,
            state.registries,
            identity,
        )
        yield build_container_export_service(
            runtime, engine, own.access, own.inspector, own.activity, containers, identity
        )


def build_container_files(
    authoriser: Authoriser,
    inspector: EngineObjectInspector,
    activity: ActivityRecorder,
    slots: ContainerFileSlots,
    self_identity: SelfIdentitySource | None = None,
) -> ContainerFilesService:
    """Wire the container files service over the instance's shared slots."""
    return ContainerFilesService(
        authoriser=authoriser,
        inspector=inspector,
        activity=activity,
        self_identity=self_identity,
        slots=slots,
    )


@asynccontextmanager
async def open_container_files(state: AppRuntime) -> AsyncIterator[ContainerFilesService]:
    """Open the container files service on its own session."""
    engine = state.require_engine()
    async with open_session_services(state.require_database(), state.auth, engine) as own:
        yield build_container_files(
            own.access.authoriser,
            own.inspector,
            own.activity,
            state.container_file_slots,
            source_of(state),
        )


def build_container_import_service(
    db: Session,
    database: Database,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    access: AccessServices,
    inspector: EngineObjectInspector,
    activity: ActivityRecorder,
    data_dir: Path,
) -> ContainerImportService:
    """Wire the container import service over the instance's import stores."""
    return ContainerImportService(
        db=db,
        database=database,
        authoriser=access.authoriser,
        inspector=inspector,
        locks=engine.locks,
        controls=access.controls,
        activity=activity,
        clock=runtime.clock,
        store=engine.stack_imports,
        prepared=engine.prepared_containers,
        data_dir=data_dir,
    )


def container_job_host(state: AppRuntime) -> ContainerJobHost:
    """Return where container create and recreate jobs run."""
    return ContainerJobHost(
        jobs=state.require_engine().image_jobs,
        session=state.session,
        services=lambda: app_container_services(state),
    )


@asynccontextmanager
async def _open_recreation(state: AppRuntime) -> AsyncIterator[ContainerRecreateService]:
    async with app_container_services(state) as services:
        yield services.recreation


def recreate_host(state: AppRuntime) -> RecreateHost:
    """Return what settling open recreates works with."""
    engine = state.require_engine()
    return RecreateHost(
        clock=state.auth.clock,
        locks=engine.locks,
        sections=engine.sections,
        session=state.session,
        recreation=lambda: _open_recreation(state),
    )
