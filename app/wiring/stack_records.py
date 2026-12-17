"""Wiring for what is done with a stack's records: dismissals, export, import and reveals."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from app.auth.principal import Principal
from app.auth.services import AuthRuntime, AuthServices
from app.db.engine import Database, Session
from app.db.repositories.stack import StackRepository, StoredStack
from app.db.repositories.stack_dismissal import StackDismissalRepository
from app.db.repositories.user_session import UserSessionRepository
from app.runtime import AppRuntime
from app.self_identity import SelfIdentitySource, source_of
from app.services.activity import ActivityRecorder
from app.services.engine_setup import EngineRuntime
from app.services.environment_pass import EnvironmentPass
from app.services.object_inspector import EngineObjectInspector, HostClients
from app.services.reveal_access import RevealAccess
from app.services.stack_common import concurrent
from app.services.stack_deploy import in_project
from app.services.stack_dismissal_views import HostMembers, compose_members, swarm_members
from app.services.stack_dismissals import MemberReader, StackDismissalService
from app.services.stack_export import StackExportService
from app.services.stack_import import StackImportService
from app.services.stack_projects import labelled_networks, labelled_volumes, read_project_containers
from app.services.stack_variable_reveal import StackVariableReveal
from app.services.swarm_stacks import read_whole_namespace
from app.wiring.access import AccessServices, open_session_services
from app.wiring.stacks import StackServices


def _compose_reader(hosts: HostClients) -> MemberReader:
    async def read(environment_id: EnvironmentPass, key: str) -> HostMembers:
        client = await hosts.client(environment_id)
        async with concurrent() as group:
            containers = group.create_task(read_project_containers(client))
            networks = group.create_task(labelled_networks(client))
            volumes = group.create_task(labelled_volumes(client))
        return compose_members(
            [c for c in containers.result() if in_project(c.labels, key)],
            [v for v in volumes.result() if in_project(v.labels, key)],
            [n for n in networks.result() if in_project(n.labels, key)],
        )

    return read


def _swarm_reader(hosts: HostClients, engine: EngineRuntime) -> MemberReader:
    async def read(environment_id: EnvironmentPass, key: str) -> HostMembers:
        client = await hosts.client(environment_id)
        held = await read_whole_namespace(client, environment_id, engine.refresher.poke, key)
        return swarm_members(held.services, held.configs, held.secrets, held.networks)

    return read


def build_stack_dismissal_service(
    db: Session,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    access: AccessServices,
    inspector: EngineObjectInspector,
    activity: ActivityRecorder,
) -> StackDismissalService:
    """Wire the dismissal service around the request's session, authoriser and recorder."""
    hosts = inspector.hosts
    return StackDismissalService(
        db=db,
        authoriser=access.authoriser,
        hosts=hosts,
        stacks=StackRepository(db, engine.vault, runtime.clock),
        dismissals=StackDismissalRepository(db, runtime.clock),
        activity=activity,
        compose=_compose_reader(hosts),
        swarm=_swarm_reader(hosts, engine),
    )


def build_stack_export_service(
    db: Session,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    access: AccessServices,
    inspector: EngineObjectInspector,
    activity: ActivityRecorder,
    self_identity: SelfIdentitySource | None = None,
) -> StackExportService:
    """Wire the stack export service over the stack repository and the lock registry."""
    return StackExportService(
        authoriser=access.authoriser,
        inspector=inspector,
        stacks=StackRepository(db, engine.vault, runtime.clock),
        locks=engine.locks,
        activity=activity,
        clock=runtime.clock,
        self_identity=self_identity,
    )


@asynccontextmanager
async def open_stack_export_service(state: AppRuntime) -> AsyncIterator[StackExportService]:
    """Open the export service on its own session, for a response that outlives the request."""
    engine = state.require_engine()
    runtime, database = state.auth, state.require_database()
    async with open_session_services(database, runtime, engine) as own:
        yield build_stack_export_service(
            own.db, runtime, engine, own.access, own.inspector, own.activity, source_of(state)
        )


def build_stack_import_service(
    database: Database,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    access: AccessServices,
    inspector: EngineObjectInspector,
    activity: ActivityRecorder,
    stacks: StackServices,
    data_dir: Path,
    self_identity: SelfIdentitySource | None = None,
) -> StackImportService:
    """Wire the stack import service over the stack services of the same session."""
    return StackImportService(
        database=database,
        authoriser=access.authoriser,
        inspector=inspector,
        candidates=stacks.candidates,
        planner=stacks.swarm_planner,
        compose=stacks.actions,
        swarm=stacks.swarm_actions,
        locks=engine.locks,
        activity=activity,
        clock=runtime.clock,
        store=engine.stack_imports,
        imported=engine.imported_volumes,
        data_dir=data_dir,
        self_identity=self_identity,
    )


def build_stack_variable_reveal(
    db: Session,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    activity: ActivityRecorder,
    stacks: StackServices,
) -> StackVariableReveal:
    """Wire the reveal of one secret variable over the stack services of the same session."""

    async def compose(actor: Principal, environment_id: int, name: str) -> StoredStack:
        return await stacks.gate.require_stack(actor, environment_id, name, "read")

    async def cluster(actor: Principal, environment_id: int, name: str) -> StoredStack:
        return await stacks.swarm_planner.require_stack(actor, environment_id, name, "read")

    return StackVariableReveal(
        db=db,
        stacks=StackRepository(db, engine.vault, runtime.clock),
        sessions=UserSessionRepository(db, runtime.clock),
        compose=compose,
        swarm=cluster,
        activity=activity,
        clock=runtime.clock,
    )


def build_reveal_access(
    db: Session, runtime: AuthRuntime, services: AuthServices, activity: ActivityRecorder
) -> RevealAccess:
    """Wire the opening of a session's reveal window."""
    return RevealAccess(
        db=db,
        users=services.users,
        sessions=UserSessionRepository(db, runtime.clock),
        activity=activity,
        hasher=runtime.hasher,
        throttle=services.throttle,
        clock=runtime.clock,
    )
