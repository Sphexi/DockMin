"""Providers the others start from: the runtimes, the access services and the parts of a request."""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request

from app.auth.dependencies import get_activity, get_runtime
from app.auth.services import AuthRuntime
from app.db.engine import Database, Session, get_session
from app.runtime import AppRuntime, runtime_of
from app.scheduler.setup import SchedulerRuntime
from app.services.activity import ActivityRecorder, track_request_changes
from app.services.authorisation import ObjectInspector, UnavailableInspector
from app.services.engine_setup import EngineRuntime
from app.services.object_inspector import EngineObjectInspector
from app.services.registry_setup import RegistryRuntime
from app.wiring.access import AccessServices, build_access_services, build_inspector


def get_engine_runtime(request: Request) -> EngineRuntime:
    """Return the Engine runtime the application started with."""
    return runtime_of(request).require_engine()


def get_registry_runtime(request: Request) -> RegistryRuntime:
    """Return the registry runtime the application started with."""
    return runtime_of(request).require_registries()


def get_scheduler_runtime(request: Request) -> SchedulerRuntime:
    """Return the scheduler runtime the application started with."""
    return runtime_of(request).require_scheduler()


async def open_request_changes(request: Request) -> None:
    """Start recording whether an audited mutation commits during this request."""
    track_request_changes(request.scope)


async def get_object_inspector(
    request: Request,
    db: Annotated[Session, Depends(get_session)],
    runtime: Annotated[AuthRuntime, Depends(get_runtime)],
    _tracking: Annotated[None, Depends(open_request_changes)],
) -> ObjectInspector:
    """Return the request's container inspector, or one that fails if the Engine is not started."""
    engine = runtime_of(request).engine
    if engine is None:
        return UnavailableInspector()
    return build_inspector(db, runtime, engine)


async def get_access_services(
    db: Annotated[Session, Depends(get_session)],
    runtime: Annotated[AuthRuntime, Depends(get_runtime)],
    inspector: Annotated[ObjectInspector, Depends(get_object_inspector)],
    activity: Annotated[ActivityRecorder, Depends(get_activity)],
) -> AccessServices:
    """Provide the authorisation services bound to this request's database session."""
    return build_access_services(db, runtime, inspector, activity)


Access = Annotated[AccessServices, Depends(get_access_services)]


@dataclass(frozen=True, slots=True)
class RequestParts:
    """What the services of one request share; it exists only once the Engine runs."""

    state: AppRuntime
    db: Session
    database: Database
    runtime: AuthRuntime
    engine: EngineRuntime
    access: AccessServices
    inspector: EngineObjectInspector
    activity: ActivityRecorder


async def get_request_parts(
    request: Request,
    db: Annotated[Session, Depends(get_session)],
    runtime: Annotated[AuthRuntime, Depends(get_runtime)],
    engine: Annotated[EngineRuntime, Depends(get_engine_runtime)],
    access: Annotated[AccessServices, Depends(get_access_services)],
    inspector: Annotated[ObjectInspector, Depends(get_object_inspector)],
    activity: Annotated[ActivityRecorder, Depends(get_activity)],
) -> RequestParts:
    """Provide the parts bound to this request's session, recorder and inspector."""
    if not isinstance(inspector, EngineObjectInspector):
        raise RuntimeError("the Engine runtime has not been started")
    state = runtime_of(request)
    return RequestParts(
        state, db, state.require_database(), runtime, engine, access, inspector, activity
    )


Parts = Annotated[RequestParts, Depends(get_request_parts)]
