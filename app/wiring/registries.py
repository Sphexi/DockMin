"""Wiring for registry credentials, image bindings and what a pull signs in with."""

from dataclasses import dataclass

from app.auth.services import AuthRuntime
from app.db.engine import Session
from app.db.repositories.environment import EnvironmentRepository
from app.db.repositories.environment_access import EnvironmentAccessRepository
from app.db.repositories.image_binding import ImageBindingRepository
from app.db.repositories.registry_access import RegistryAccessRepository
from app.db.repositories.registry_credential import (
    RegistryCredentialRepository,
    RegistryListRepository,
)
from app.db.repositories.team import TeamRepository
from app.db.repositories.user import UserRepository
from app.services.activity import ActivityRecorder
from app.services.authorisation import Authoriser
from app.services.image_bindings import (
    BindingPullCredentials,
    DigestSource,
    ImageBindingService,
    SetCandidates,
)
from app.services.object_inspector import HostClients
from app.services.pull_credentials import AnonymousPullCredentials, PullCredentialResolver
from app.services.registries import RegistryCredentialService
from app.services.registry_resolution import RegistryCredentialResolver
from app.services.registry_setup import RegistryRuntime
from app.wiring.access import build_environment_access


def build_registry_resolver(
    db: Session, runtime: AuthRuntime, registries: RegistryRuntime
) -> RegistryCredentialResolver:
    """Wire the pull-time resolver around a database session.

    The resolver reads on the session it is given; derived-secret refreshes write on sessions of
    their own. Automation that outlives a request builds one on a session it opened itself.
    """
    return RegistryCredentialResolver(
        credentials=RegistryCredentialRepository(db, registries.vault, runtime.clock),
        access=RegistryAccessRepository(db),
        environments=EnvironmentAccessRepository(db),
        cache=registries.cache,
    )


@dataclass(frozen=True, slots=True)
class RegistryServices:
    """The registry services and the pull-time resolver for one request."""

    credentials: RegistryCredentialService
    resolver: RegistryCredentialResolver


def build_registry_services(
    db: Session, runtime: AuthRuntime, registries: RegistryRuntime, activity: ActivityRecorder
) -> RegistryServices:
    """Wire the registry services for one request."""
    clock = runtime.clock
    environments = EnvironmentRepository(db, clock)
    users = UserRepository(db, clock)
    teams = TeamRepository(db, clock)
    return RegistryServices(
        credentials=RegistryCredentialService(
            db=db,
            credentials=RegistryCredentialRepository(db, registries.vault, clock),
            listing=RegistryListRepository(db),
            access=RegistryAccessRepository(db),
            bindings=ImageBindingRepository(db),
            environments=environments,
            environment_access=EnvironmentAccessRepository(db),
            grantees=build_environment_access(db, clock),
            users=users,
            teams=teams,
            probes=registries.probes,
            activity=activity,
            clock=clock,
        ),
        resolver=build_registry_resolver(db, runtime, registries),
    )


def build_image_bindings(
    db: Session,
    runtime: AuthRuntime,
    authoriser: Authoriser,
    hosts: HostClients,
    activity: ActivityRecorder,
    *,
    resolver: RegistryCredentialResolver | None = None,
    manifests: DigestSource | None = None,
) -> ImageBindingService:
    """Wire the binding service: what the pull forms offer and what pulls write."""
    return ImageBindingService(
        db=db,
        bindings=ImageBindingRepository(db),
        candidates=SetCandidates(
            access=RegistryAccessRepository(db), environments=EnvironmentAccessRepository(db)
        ),
        authoriser=authoriser,
        hosts=hosts,
        activity=activity,
        clock=runtime.clock,
        resolver=resolver,
        manifests=manifests,
    )


def build_pull_access(
    db: Session, runtime: AuthRuntime, registries: RegistryRuntime | None
) -> PullCredentialResolver:
    """Wire what a pull signs in with; without a registry runtime every pull is anonymous."""
    if registries is None:
        return AnonymousPullCredentials()
    return build_pull_credentials(db, runtime, registries)


def build_pull_credentials(
    db: Session, runtime: AuthRuntime, registries: RegistryRuntime
) -> BindingPullCredentials:
    """Wire the resolver every pull uses: choice, then binding, then the only fitting set."""
    return BindingPullCredentials(
        bindings=ImageBindingRepository(db),
        candidates=SetCandidates(
            access=RegistryAccessRepository(db), environments=EnvironmentAccessRepository(db)
        ),
        resolver=build_registry_resolver(db, runtime, registries),
    )
