"""Wiring for name suggestions, which build the list services of the kind asked only."""

from typing import cast

from app.auth.services import AuthRuntime, AuthServices
from app.db.engine import Database, Session
from app.services.activity import ActivityRecorder
from app.services.compose_setup import ComposeRuntime
from app.services.engine_setup import EngineRuntime
from app.services.image_queries import ImageQueryService
from app.services.name_suggestions import NameSuggestions, SuggestionSources
from app.services.object_inspector import EngineObjectInspector
from app.services.registry_setup import RegistryRuntime
from app.services.stack_list_queries import StackListQueries
from app.wiring.access import AccessServices
from app.wiring.containers import build_container_queries
from app.wiring.images import build_image_services
from app.wiring.networks import build_network_services
from app.wiring.stacks import build_stack_parts
from app.wiring.swarm import SwarmServices, build_swarm_services
from app.wiring.volumes import build_volume_services


def build_name_suggestions(
    db: Session,
    database: Database,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    registries: RegistryRuntime | None,
    auth: AuthServices,
    access: AccessServices,
    inspector: EngineObjectInspector,
    activity: ActivityRecorder,
) -> NameSuggestions:
    """Wire name suggestions over one session; image names need a registry runtime."""

    def images() -> ImageQueryService:
        if registries is None:
            raise RuntimeError("the registry runtime has not been started")
        return build_image_services(
            db, database, runtime, engine, registries, access, inspector, activity
        ).queries

    def swarm() -> SwarmServices:
        return build_swarm_services(
            db, database, runtime, engine, registries, access, inspector, activity
        )

    def stacks() -> StackListQueries:
        compose = cast(ComposeRuntime, engine.compose)
        return build_stack_parts(
            db, runtime, engine, compose, registries, access, inspector, activity
        ).lists

    return NameSuggestions(
        SuggestionSources(
            containers=lambda: build_container_queries(db, runtime, access, inspector),
            images=images,
            volumes=lambda: (
                build_volume_services(
                    db, database, runtime, engine, access, inspector, activity
                ).queries
            ),
            networks=lambda: (
                build_network_services(
                    db, database, runtime, engine, access, inspector, activity
                ).queries
            ),
            stacks=stacks,
            services=lambda: swarm().services,
            configs=lambda: swarm().configs,
            secrets=lambda: swarm().secrets,
            users=lambda: auth.user_admin,
            teams=lambda: access.teams,
        )
    )
