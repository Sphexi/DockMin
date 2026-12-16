"""Wiring for networks and their attachments."""

from dataclasses import dataclass

from app.auth.services import AuthRuntime
from app.db.engine import Database, Session
from app.db.repositories.team import TeamRepository
from app.db.repositories.user import UserRepository
from app.self_identity import SelfIdentitySource
from app.services.activity import ActivityRecorder
from app.services.engine_setup import EngineRuntime
from app.services.network_attachments import NetworkAttachmentService
from app.services.networks import NetworkQueryService, NetworkService
from app.services.object_inspector import EngineObjectInspector
from app.wiring.access import AccessServices


@dataclass(frozen=True, slots=True)
class NetworkServices:
    """The network services for one request."""

    queries: NetworkQueryService
    actions: NetworkService
    attachments: NetworkAttachmentService


def build_network_services(
    db: Session,
    database: Database,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    access: AccessServices,
    inspector: EngineObjectInspector,
    activity: ActivityRecorder,
    self_identity: SelfIdentitySource | None = None,
) -> NetworkServices:
    """Wire the network services around the request's authoriser, inspector and recorder."""
    clock = runtime.clock
    return NetworkServices(
        queries=NetworkQueryService(
            authoriser=access.authoriser,
            inspector=inspector,
            controls=access.controls,
            users=UserRepository(db, clock),
            teams=TeamRepository(db, clock),
            poke=engine.refresher.poke,
        ),
        actions=NetworkService(
            db=db,
            database=database,
            authoriser=access.authoriser,
            inspector=inspector,
            locks=engine.locks,
            controls=access.controls,
            activity=activity,
            clock=clock,
            poke=engine.refresher.poke,
        ),
        attachments=NetworkAttachmentService(
            database=database,
            authoriser=access.authoriser,
            inspector=inspector,
            locks=engine.locks,
            activity=activity,
            clock=clock,
            self_identity=self_identity,
        ),
    )
