"""Wiring for the Swarm services."""

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from typing import cast

from app.auth.services import AuthRuntime
from app.db.engine import Database, Session
from app.db.repositories.environment import EnvironmentRepository
from app.db.repositories.stack import StackListRepository
from app.db.repositories.stack_dismissal import StackDismissalRepository
from app.db.repositories.team import TeamRepository
from app.db.repositories.user import UserRepository
from app.runtime import AppRuntime
from app.self_identity import SelfIdentitySource, source_of
from app.services.activity import ActivityRecorder
from app.services.compose_setup import ComposeRuntime
from app.services.engine_setup import EngineRuntime
from app.services.image_bindings import ImageBindingService
from app.services.object_inspector import EngineObjectInspector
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
from app.wiring.access import AccessServices, open_session_services
from app.wiring.registries import build_image_bindings, build_pull_access
from app.wiring.stacks import build_stack_parts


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
    credentials = build_pull_access(db, runtime, registries)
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
            clock=clock,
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
    async with open_session_services(database, runtime, engine) as own:
        yield build_swarm_services(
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


def app_swarm_services(state: AppRuntime) -> AbstractAsyncContextManager[SwarmServices]:
    """Open the Swarm services on a fresh session of the running application's database."""
    engine = state.require_engine()
    return open_swarm_services(
        state.require_database(),
        state.auth,
        engine,
        state.registries,
        source_of(state),
    )
