"""Wiring for volumes: lists, actions, owners, export and import."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from app.auth.services import AuthRuntime
from app.db.engine import Database, Session
from app.db.repositories.activity_event import ActivityEventRepository
from app.db.repositories.clocked import Clock
from app.db.repositories.resource_control import ResourceControlRepository
from app.db.repositories.team import TeamRepository
from app.db.repositories.user import UserRepository
from app.runtime import AppRuntime
from app.self_identity import SelfIdentitySource, source_of
from app.services.activity import ActivityRecorder
from app.services.authorisation import Authoriser
from app.services.engine_setup import EngineRuntime
from app.services.object_inspector import EngineObjectInspector
from app.services.object_locks import ObjectLockRegistry
from app.services.resource_controls import ResourceControlService
from app.services.volume_backfill import VolumeBackfillService
from app.services.volume_export import VolumeExportService
from app.services.volume_import import VolumeImportService
from app.services.volumes import VolumeQueryService, VolumeService
from app.wiring.access import AccessServices, open_session_services
from app.wiring.containers import build_container_actions


@dataclass(frozen=True, slots=True)
class VolumeServices:
    """The volume services for one request."""

    queries: VolumeQueryService
    actions: VolumeService


def build_volume_services(
    db: Session,
    database: Database,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    access: AccessServices,
    inspector: EngineObjectInspector,
    activity: ActivityRecorder,
    self_identity: SelfIdentitySource | None = None,
) -> VolumeServices:
    """Wire the volume services; the force path removes containers through the audited action."""
    clock = runtime.clock
    containers = build_container_actions(
        db, database, runtime, engine, access, inspector, activity, self_identity
    )
    return VolumeServices(
        queries=VolumeQueryService(
            authoriser=access.authoriser,
            inspector=inspector,
            controls=access.controls,
            users=UserRepository(db, clock),
            teams=TeamRepository(db, clock),
            self_identity=self_identity,
        ),
        actions=VolumeService(
            db=db,
            database=database,
            authoriser=access.authoriser,
            inspector=inspector,
            locks=engine.locks,
            controls=access.controls,
            activity=activity,
            clock=clock,
            remove_container=containers.remove,
            self_identity=self_identity,
        ),
    )


def build_volume_backfill(
    *,
    db: Session,
    clock: Clock,
    authoriser: Authoriser,
    inspector: EngineObjectInspector,
    locks: ObjectLockRegistry,
    controls: ResourceControlService,
    activity: ActivityRecorder,
) -> VolumeBackfillService:
    """Wire the backfill over one request's session and the services it already holds."""
    return VolumeBackfillService(
        db=db,
        authoriser=authoriser,
        inspector=inspector,
        locks=locks,
        controls=controls,
        control_rows=ResourceControlRepository(db, clock),
        events=ActivityEventRepository(db, clock),
        users=UserRepository(db, clock),
        activity=activity,
    )


def build_volume_export_service(
    runtime: AuthRuntime,
    engine: EngineRuntime,
    access: AccessServices,
    inspector: EngineObjectInspector,
    activity: ActivityRecorder,
    self_identity: SelfIdentitySource | None = None,
) -> VolumeExportService:
    """Wire the volume export service over the lock registry and the recorder."""
    return VolumeExportService(
        authoriser=access.authoriser,
        inspector=inspector,
        locks=engine.locks,
        activity=activity,
        clock=runtime.clock,
        self_identity=self_identity,
    )


@asynccontextmanager
async def open_volume_export_service(state: AppRuntime) -> AsyncIterator[VolumeExportService]:
    """Open the export service on its own session, for a response that outlives the request."""
    engine = state.require_engine()
    runtime, database = state.auth, state.require_database()
    async with open_session_services(database, runtime, engine) as own:
        yield build_volume_export_service(
            runtime, engine, own.access, own.inspector, own.activity, source_of(state)
        )


def build_volume_import_service(
    db: Session,
    database: Database,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    access: AccessServices,
    inspector: EngineObjectInspector,
    activity: ActivityRecorder,
    data_dir: Path,
    self_identity: SelfIdentitySource | None = None,
) -> VolumeImportService:
    """Wire the volume import service over the instance's import store."""
    return VolumeImportService(
        db=db,
        database=database,
        authoriser=access.authoriser,
        inspector=inspector,
        locks=engine.locks,
        controls=access.controls,
        activity=activity,
        clock=runtime.clock,
        store=engine.volume_imports,
        data_dir=data_dir,
        self_identity=self_identity,
    )
