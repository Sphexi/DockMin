"""Wiring for environments, their groups, tags and grants, and the environment page's figures."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from functools import partial
from typing import cast

from app.auth.services import AuthRuntime
from app.db.engine import Database, Session
from app.db.repositories.environment import EnvironmentDashboardRepository, EnvironmentRepository
from app.db.repositories.environment_access import EnvironmentAccessRepository
from app.db.repositories.environment_group import EnvironmentGroupRepository, GroupSummaryRepository
from app.db.repositories.environment_snapshot import EnvironmentSnapshotRepository
from app.db.repositories.environment_tls import EnvironmentTlsRepository
from app.db.repositories.registry_access import RegistryAccessRepository
from app.db.repositories.tag import TagRepository, TagSummaryRepository
from app.db.repositories.team import TeamRepository
from app.db.repositories.user import UserRepository
from app.runtime import AppRuntime
from app.services.activity import ActivityRecorder
from app.services.authorisation import Authoriser
from app.services.compose_setup import ORPHAN_MIN_AGE_SECONDS, ComposeRuntime
from app.services.engine_setup import EngineRuntime
from app.services.environment_access import EnvironmentAccessService
from app.services.environment_connector import EnvironmentConnector
from app.services.environment_deletion import DeletionHost
from app.services.environment_groups import EnvironmentGroupService
from app.services.environment_overview import EnvironmentOverview
from app.services.environments import EnvironmentService
from app.services.object_inspector import EngineObjectInspector
from app.services.registry_setup import RegistryRuntime
from app.services.stacks import remove_orphan_directories
from app.services.tags import TagService
from app.wiring.access import (
    AccessServices,
    build_environment_access,
    build_history_detacher,
    open_session_services,
)
from app.wiring.containers import build_container_queries
from app.wiring.images import build_image_services
from app.wiring.stacks import build_stack_parts


@dataclass(frozen=True, slots=True)
class EnvironmentServices:
    """The environment, group and tag services for one request."""

    environments: EnvironmentService
    groups: EnvironmentGroupService
    tags: TagService
    access: EnvironmentAccessService


def build_environment_services(
    db: Session,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    authoriser: Authoriser,
    activity: ActivityRecorder,
    connections_changed: Callable[[], None] | None = None,
    connection_replaced: Callable[[int], None] | None = None,
) -> EnvironmentServices:
    """Wire the environment services for one request around the request's authoriser."""
    clock = runtime.clock
    environments = EnvironmentRepository(db, clock)
    groups = EnvironmentGroupRepository(db, clock)
    tags = TagRepository(db, clock)
    grants = EnvironmentAccessRepository(db)
    users = UserRepository(db, clock)
    teams = TeamRepository(db, clock)
    tls = EnvironmentTlsRepository(db, engine.vault, clock)
    environment_service = EnvironmentService(
        db=db,
        environments=environments,
        dashboard=EnvironmentDashboardRepository(db),
        tls=tls,
        groups=groups,
        tags=tags,
        snapshots=EnvironmentSnapshotRepository(db),
        grants=grants,
        registry_access=RegistryAccessRepository(db),
        users=users,
        teams=teams,
        authoriser=authoriser,
        connector=EnvironmentConnector(tls=tls, registry=engine.registry, probes=engine.probes),
        registry=engine.registry,
        poker=engine.refresher,
        activity=activity,
        clock=clock,
        stale_after=engine.stale_after,
        history=build_history_detacher(db, clock, engine),
        connections_changed=connections_changed,
        connection_replaced=connection_replaced,
        after_delete=(
            None
            if engine.compose is None
            else partial(
                remove_orphan_directories,
                db,
                engine.compose.files,
                clock,
                min_age_seconds=ORPHAN_MIN_AGE_SECONDS,
            )
        ),
    )
    return EnvironmentServices(
        environments=environment_service,
        groups=EnvironmentGroupService(
            db=db,
            groups=groups,
            summaries=GroupSummaryRepository(db),
            environments=environments,
            grants=grants,
            users=users,
            teams=teams,
            environment_service=environment_service,
            activity=activity,
        ),
        tags=TagService(db=db, tags=tags, summaries=TagSummaryRepository(db), activity=activity),
        access=build_environment_access(db, clock),
    )


def connections_changed_of(state: AppRuntime) -> Callable[[], None]:
    """Return a callback that asks the running application to resolve its own container again."""

    def changed() -> None:
        resolver = state.self_identity_resolver
        if resolver is not None:
            resolver.request()

    return changed


def environment_recovered_of(state: AppRuntime) -> Callable[[int], None]:
    """Return a callback that has an environment that answers again read, if it is still unread."""

    def recovered(environment_id: int) -> None:
        resolver = state.self_identity_resolver
        if resolver is not None:
            resolver.recovered(environment_id)

    return recovered


def connection_replaced_of(state: AppRuntime) -> Callable[[int], None]:
    """Return a callback that drops what was read of an environment, then resolves again."""

    def replaced(environment_id: int) -> None:
        resolver = state.self_identity_resolver
        if resolver is not None:
            resolver.forget(environment_id)
            resolver.request()

    return replaced


def environment_deletion_host(state: AppRuntime) -> DeletionHost:
    """Return where environment deletions run."""
    engine = state.require_engine()

    @asynccontextmanager
    async def environments() -> AsyncIterator[EnvironmentService]:
        async with open_session_services(state.require_database(), state.auth, engine) as own:
            services = build_environment_services(
                own.db,
                state.auth,
                engine,
                own.access.authoriser,
                own.activity,
                connections_changed_of(state),
                connection_replaced_of(state),
            )
            yield services.environments

    return DeletionHost(jobs=engine.image_jobs, environments=environments)


def build_environment_overview(
    db: Session,
    database: Database,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    registries: RegistryRuntime | None,
    access: AccessServices,
    inspector: EngineObjectInspector,
    activity: ActivityRecorder,
) -> EnvironmentOverview:
    """Wire the environment page's figures; without a registry runtime it shows none of images."""
    compose = cast(ComposeRuntime, engine.compose)
    return EnvironmentOverview(
        authoriser=access.authoriser,
        hosts=inspector.hosts,
        containers=build_container_queries(db, runtime, access, inspector),
        stacks=build_stack_parts(
            db, runtime, engine, compose, registries, access, inspector, activity
        ).queries,
        images=(
            None
            if registries is None
            else build_image_services(
                db, database, runtime, engine, registries, access, inspector, activity
            ).queries
        ),
        db=db,
        clock=runtime.clock,
        poke=engine.refresher.poke,
    )
