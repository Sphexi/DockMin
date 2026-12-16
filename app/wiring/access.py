"""Wiring for authorisation, the lookup of Engine clients, and a session of its own."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass

from app.auth.services import AuthRuntime
from app.db.engine import Database, Session
from app.db.repositories.clocked import Clock
from app.db.repositories.environment import EnvironmentRepository
from app.db.repositories.environment_access import EnvironmentAccessRepository
from app.db.repositories.environment_group import EnvironmentGroupRepository
from app.db.repositories.environment_tls import EnvironmentTlsRepository
from app.db.repositories.resource_control import ResourceControlRepository
from app.db.repositories.setting import SettingRepository
from app.db.repositories.team import TeamRepository
from app.db.repositories.team_membership import TeamMembershipRepository
from app.db.repositories.team_roster import TeamRosterRepository
from app.db.repositories.user import UserRepository
from app.runtime import AppRuntime
from app.services.access_policy import AccessPolicyService
from app.services.activity import ActivityRecorder
from app.services.authorisation import Authoriser, ObjectInspector
from app.services.effective_access import EffectiveAccessService
from app.services.engine_setup import EngineRuntime
from app.services.environment_access import EnvironmentAccessService
from app.services.environment_connector import EnvironmentConnector
from app.services.history_detach import HistoryDetacher
from app.services.object_inspector import EngineObjectInspector, HostClients
from app.services.resource_controls import ResourceControlService
from app.services.teams import TeamService


@dataclass(frozen=True, slots=True)
class AccessServices:
    """The authorisation services for one request."""

    authoriser: Authoriser
    policy: AccessPolicyService
    teams: TeamService
    controls: ResourceControlService
    effective: EffectiveAccessService


def build_access_services(
    db: Session,
    runtime: AuthRuntime,
    inspector: ObjectInspector,
    activity: ActivityRecorder,
) -> AccessServices:
    """Wire the services for one request; pass the request's recorder so every service shares it."""
    clock = runtime.clock
    controls = ResourceControlRepository(db, clock)
    users = UserRepository(db, clock)
    policy = AccessPolicyService(db=db, settings=SettingRepository(db, clock), activity=activity)
    authoriser = Authoriser(
        controls=controls,
        environments=EnvironmentAccessRepository(db),
        policy=policy,
        inspector=inspector,
    )
    return AccessServices(
        authoriser=authoriser,
        policy=policy,
        teams=TeamService(
            db=db,
            teams=TeamRepository(db, clock),
            memberships=TeamMembershipRepository(db, clock),
            roster=TeamRosterRepository(db, clock),
            users=users,
            activity=activity,
        ),
        controls=ResourceControlService(db=db, controls=controls, activity=activity),
        effective=EffectiveAccessService(
            authoriser=authoriser, policy=policy, controls=controls, users=users
        ),
    )


def build_environment_access(db: Session, clock: Clock) -> EnvironmentAccessService:
    """Wire the reads of who may use which environment."""
    return EnvironmentAccessService(
        grants=EnvironmentAccessRepository(db),
        environments=EnvironmentRepository(db, clock),
        groups=EnvironmentGroupRepository(db, clock),
        users=UserRepository(db, clock),
        teams=TeamRepository(db, clock),
    )


def build_history_detacher(
    db: Session, clock: Clock, engine: EngineRuntime | None
) -> HistoryDetacher:
    """Wire the detaching of history; without an Engine runtime a shutdown does not wait for it."""
    if engine is None:
        return HistoryDetacher(db, clock)
    return HistoryDetacher(db, clock, sections=engine.sections, batch=engine.detach_batch)


def build_host_clients(db: Session, runtime: AuthRuntime, engine: EngineRuntime) -> HostClients:
    """Wire the per-request lookup from environment id to a negotiated Engine client."""
    clock = runtime.clock
    tls = EnvironmentTlsRepository(db, engine.vault, clock)
    return HostClients(
        environments=EnvironmentRepository(db, clock),
        tls=tls,
        connector=EnvironmentConnector(tls=tls, registry=engine.registry, probes=engine.probes),
    )


def build_inspector(
    db: Session, runtime: AuthRuntime, engine: EngineRuntime
) -> EngineObjectInspector:
    """Wire the reader of objects on the hosts around a session."""
    return EngineObjectInspector(
        build_host_clients(db, runtime, engine), poke=engine.refresher.poke
    )


def host_clients_of(state: AppRuntime) -> Callable[[Session], HostClients]:
    """Return a builder of the Engine client lookup over the runtime held when it is called."""
    return lambda db: build_host_clients(db, state.auth, state.require_engine())


@dataclass(frozen=True, slots=True)
class SessionServices:
    """What work outside a request builds its services on."""

    db: Session
    activity: ActivityRecorder
    inspector: EngineObjectInspector
    access: AccessServices


@asynccontextmanager
async def open_session_services(
    database: Database, runtime: AuthRuntime, engine: EngineRuntime
) -> AsyncIterator[SessionServices]:
    """Open a database session with its own recorder, inspector and authoriser."""
    async with database.session() as db:
        activity = ActivityRecorder(db, runtime.clock)
        inspector = build_inspector(db, runtime, engine)
        access = build_access_services(db, runtime, inspector, activity)
        yield SessionServices(db, activity, inspector, access)
