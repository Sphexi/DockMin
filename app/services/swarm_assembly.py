"""Per-request assembly of the Swarm services."""

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from typing import Annotated, cast

from fastapi import Depends, FastAPI, Request

from app.auth.dependencies import get_activity, get_runtime
from app.auth.services import AuthRuntime
from app.db.engine import Database, Session, get_session
from app.db.repositories.environment import EnvironmentRepository
from app.db.repositories.stack import StackListRepository
from app.db.repositories.stack_dismissal import StackDismissalRepository
from app.db.repositories.team import TeamRepository
from app.db.repositories.user import UserRepository
from app.self_identity import SelfIdentitySource, source_of
from app.services.activity import ActivityRecorder
from app.services.assembly import (
    AccessServices,
    build_access_services,
    build_host_clients,
    build_image_bindings,
    build_pull_credentials,
    build_stack_parts,
    get_access_services,
    get_engine_runtime,
    get_object_inspector,
)
from app.services.authorisation import ObjectInspector
from app.services.compose_setup import ComposeRuntime
from app.services.engine_setup import EngineRuntime
from app.services.image_bindings import ImageBindingService
from app.services.object_inspector import EngineObjectInspector
from app.services.pull_credentials import AnonymousPullCredentials, PullCredentialResolver
from app.services.registry_setup import RegistryRuntime
from app.services.service_logs import ServiceLogService
from app.services.stack_logs import StackLogService
from app.services.swarm import SwarmQueryService
from app.services.swarm_configs import (
    AccessPanelReader,
    SwarmConfigActions,
    SwarmConfigQueries,
    SwarmSecretActions,
    SwarmSecretQueries,
)
from app.services.swarm_nodes import NodeService
from app.services.swarm_service_queries import SwarmServiceQueries
from app.services.swarm_services import SwarmServiceActions
from app.services.swarm_stack_restart import SwarmStackRestart
from app.services.swarm_stacks import SwarmStackQueries


@dataclass(frozen=True, slots=True)
class SwarmServices:
    """The Swarm services for one request."""

    queries: SwarmQueryService
    nodes: NodeService
    services: SwarmServiceQueries
    service_actions: SwarmServiceActions
    stack_restart: SwarmStackRestart
    logs: ServiceLogService
    configs: SwarmConfigQueries
    config_actions: SwarmConfigActions
    secrets: SwarmSecretQueries
    secret_actions: SwarmSecretActions
    stacks: SwarmStackQueries
    stack_logs: StackLogService
    access: AccessServices
    bindings: ImageBindingService | None


def build_swarm_services(
    db: Session,
    database: Database,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    registries: RegistryRuntime | None,
    access: AccessServices,
    inspector: EngineObjectInspector,
    activity: ActivityRecorder,
    self_identity: SelfIdentitySource | None = None,
) -> SwarmServices:
    """Wire the Swarm services around the request's authoriser, inspector and recorder.

    Without a registry runtime every pull is anonymous and writes no binding.
    """
    clock = runtime.clock
    hosts = inspector.hosts
    poke = engine.refresher.poke
    credentials: PullCredentialResolver = (
        AnonymousPullCredentials()
        if registries is None
        else build_pull_credentials(db, runtime, registries)
    )
    bindings = (
        None
        if registries is None
        else build_image_bindings(db, runtime, access.authoriser, hosts, activity)
    )
    panels = AccessPanelReader(
        controls=access.controls, users=UserRepository(db, clock), teams=TeamRepository(db, clock)
    )
    # Only the stack operations use Compose, and without it they fail at their first call.
    stack_parts = build_stack_parts(
        db,
        runtime,
        engine,
        cast(ComposeRuntime, engine.compose),
        registries,
        access,
        inspector,
        activity,
        self_identity,
    )
    return SwarmServices(
        queries=SwarmQueryService(authoriser=access.authoriser, inspector=inspector, poke=poke),
        nodes=NodeService(
            database=database,
            authoriser=access.authoriser,
            inspector=inspector,
            locks=engine.locks,
            activity=activity,
            clock=clock,
            poke=poke,
            self_identity=self_identity,
        ),
        services=SwarmServiceQueries(
            authoriser=access.authoriser,
            inspector=inspector,
            environments=EnvironmentRepository(db, clock),
            pull=credentials,
            controls_read=panels,
            poke=poke,
        ),
        service_actions=SwarmServiceActions(
            db=db,
            database=database,
            authoriser=access.authoriser,
            inspector=inspector,
            environments=EnvironmentRepository(db, clock),
            locks=engine.locks,
            controls=access.controls,
            pull=credentials,
            bindings=bindings,
            activity=activity,
            clock=clock,
            poke=poke,
            bindings_factory=(
                None
                if registries is None
                else lambda session, recorder: build_image_bindings(
                    session, runtime, access.authoriser, hosts, recorder
                )
            ),
            self_identity=self_identity,
        ),
        stack_restart=SwarmStackRestart(
            database=database,
            authoriser=access.authoriser,
            inspector=inspector,
            stacks=stack_parts.stacks,
            activity=activity,
            clock=clock,
            poke=poke,
            self_identity=self_identity,
        ),
        logs=ServiceLogService(
            authoriser=access.authoriser,
            inspector=inspector,
            slots=engine.stream_slots,
            poke=poke,
            instance_name=engine.instance_name,
        ),
        configs=SwarmConfigQueries(
            authoriser=access.authoriser,
            inspector=inspector,
            hosts=hosts,
            locks=engine.locks,
            controls_read=panels,
            poke=poke,
        ),
        config_actions=SwarmConfigActions(
            db=db,
            database=database,
            authoriser=access.authoriser,
            inspector=inspector,
            hosts=hosts,
            locks=engine.locks,
            controls=access.controls,
            activity=activity,
            clock=clock,
            poke=poke,
        ),
        secrets=SwarmSecretQueries(
            authoriser=access.authoriser,
            inspector=inspector,
            hosts=hosts,
            locks=engine.locks,
            controls_read=panels,
            poke=poke,
        ),
        secret_actions=SwarmSecretActions(
            db=db,
            database=database,
            authoriser=access.authoriser,
            inspector=inspector,
            hosts=hosts,
            locks=engine.locks,
            controls=access.controls,
            activity=activity,
            clock=clock,
            poke=poke,
        ),
        stacks=SwarmStackQueries(
            authoriser=access.authoriser,
            inspector=inspector,
            hosts=hosts,
            controls_read=panels,
            stacks=StackListRepository(db),
            rows=stack_parts.stacks,
            planner=stack_parts.planner,
            locks=engine.locks,
            dismissals=StackDismissalRepository(db, clock),
            poke=poke,
        ),
        stack_logs=stack_parts.logs,
        access=access,
        bindings=bindings,
    )


@asynccontextmanager
async def open_swarm_services(
    database: Database,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    registries: RegistryRuntime | None,
    self_identity: SelfIdentitySource | None = None,
) -> AsyncIterator[SwarmServices]:
    """Open the Swarm services on a database session of their own, closed with the block.

    For work that outlives a request: a log stream authorises on one of these and holds no
    session while it runs.
    """
    async with database.session() as db:
        activity = ActivityRecorder(db, runtime.clock)
        inspector = EngineObjectInspector(
            build_host_clients(db, runtime, engine), poke=engine.refresher.poke
        )
        access = build_access_services(db, runtime, inspector, activity)
        yield build_swarm_services(
            db, database, runtime, engine, registries, access, inspector, activity, self_identity
        )


def app_swarm_services(app: FastAPI) -> AbstractAsyncContextManager[SwarmServices]:
    """Open the Swarm services on a fresh session of the running application's database."""
    engine: EngineRuntime | None = getattr(app.state, "engine", None)
    if engine is None:
        raise RuntimeError("the Engine runtime has not been started")
    return open_swarm_services(
        app.state.database,
        app.state.auth,
        engine,
        getattr(app.state, "registries", None),
        source_of(app),
    )


async def get_swarm_services(
    request: Request,
    db: Annotated[Session, Depends(get_session)],
    runtime: Annotated[AuthRuntime, Depends(get_runtime)],
    engine: Annotated[EngineRuntime, Depends(get_engine_runtime)],
    access: Annotated[AccessServices, Depends(get_access_services)],
    inspector: Annotated[ObjectInspector, Depends(get_object_inspector)],
    activity: Annotated[ActivityRecorder, Depends(get_activity)],
) -> SwarmServices:
    """Provide the Swarm services bound to this request's session and inspector."""
    if not isinstance(inspector, EngineObjectInspector):
        raise RuntimeError("the Engine runtime has not been started")
    database: Database = request.app.state.database
    return build_swarm_services(
        db,
        database,
        runtime,
        engine,
        getattr(request.app.state, "registries", None),
        access,
        inspector,
        activity,
        source_of(request.app),
    )


Swarm = Annotated[SwarmServices, Depends(get_swarm_services)]
