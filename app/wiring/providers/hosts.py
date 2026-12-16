"""Providers for what lives on the hosts: environments, containers, images, stacks and Swarm."""

from typing import Annotated

from fastapi import Depends

from app.auth.dependencies import get_activity, get_auth_services, get_runtime
from app.auth.services import AuthRuntime, AuthServices
from app.db.engine import Session, get_session
from app.self_identity import source_of
from app.services.activity import ActivityRecorder
from app.services.container_export import ContainerExportService
from app.services.container_import import ContainerImportService
from app.services.container_import_store import PreparedContainerStore
from app.services.engine_setup import EngineRuntime
from app.services.environment_overview import EnvironmentOverview
from app.services.name_suggestions import NameSuggestions
from app.services.registry_setup import RegistryRuntime
from app.services.reveal_access import RevealAccess
from app.services.stack_dismissals import StackDismissalService
from app.services.stack_export import StackExportService
from app.services.stack_import import StackImportService
from app.services.stack_variable_reveal import StackVariableReveal
from app.services.volume_backfill import VolumeBackfillService
from app.services.volume_export import VolumeExportService
from app.services.volume_import import VolumeImportService
from app.wiring.containers import (
    ContainerServices,
    build_container_export_service,
    build_container_import_service,
    build_container_services,
)
from app.wiring.environments import (
    EnvironmentServices,
    build_environment_overview,
    build_environment_services,
    connection_replaced_of,
    connections_changed_of,
)
from app.wiring.images import (
    BulkBindingServices,
    ImageServices,
    build_bulk_binding_services,
    build_image_services,
)
from app.wiring.networks import NetworkServices, build_network_services
from app.wiring.onboarding import OnboardingServices, build_onboarding_services
from app.wiring.providers.request import (
    Parts,
    RequestParts,
    get_engine_runtime,
    get_registry_runtime,
)
from app.wiring.stack_records import (
    build_reveal_access,
    build_stack_dismissal_service,
    build_stack_export_service,
    build_stack_import_service,
    build_stack_variable_reveal,
)
from app.wiring.stacks import StackServices, build_stack_services
from app.wiring.suggestions import build_name_suggestions
from app.wiring.swarm import SwarmServices, build_swarm_services
from app.wiring.volumes import (
    VolumeServices,
    build_volume_backfill,
    build_volume_export_service,
    build_volume_import_service,
    build_volume_services,
)


async def get_environment_services(parts: Parts) -> EnvironmentServices:
    """Provide the environment services bound to this request's session and authoriser."""
    return build_environment_services(
        parts.db,
        parts.runtime,
        parts.engine,
        parts.access.authoriser,
        parts.activity,
        connections_changed_of(parts.state),
        connection_replaced_of(parts.state),
    )


Environments = Annotated[EnvironmentServices, Depends(get_environment_services)]


def container_services_for(parts: RequestParts) -> ContainerServices:
    """Build the container services of a request."""
    return build_container_services(
        parts.db,
        parts.database,
        parts.runtime,
        parts.engine,
        parts.access,
        parts.inspector,
        parts.activity,
        parts.state.settings,
        parts.state.registries,
        source_of(parts.state),
    )


def stack_services_for(parts: RequestParts) -> StackServices:
    """Build the stack services of a request."""
    return build_stack_services(
        parts.db,
        parts.database,
        parts.runtime,
        parts.engine,
        parts.state.registries,
        parts.access,
        parts.inspector,
        parts.activity,
        source_of(parts.state),
        parts.state.git_fetch_slots,
    )


def swarm_services_for(parts: RequestParts) -> SwarmServices:
    """Build the Swarm services of a request."""
    return build_swarm_services(
        parts.db,
        parts.database,
        parts.runtime,
        parts.engine,
        parts.state.registries,
        parts.access,
        parts.inspector,
        parts.activity,
        source_of(parts.state),
    )


def network_services_for(parts: RequestParts) -> NetworkServices:
    """Build the network services of a request."""
    return build_network_services(
        parts.db,
        parts.database,
        parts.runtime,
        parts.engine,
        parts.access,
        parts.inspector,
        parts.activity,
        source_of(parts.state),
    )


def volume_services_for(parts: RequestParts) -> VolumeServices:
    """Build the volume services of a request."""
    return build_volume_services(
        parts.db,
        parts.database,
        parts.runtime,
        parts.engine,
        parts.access,
        parts.inspector,
        parts.activity,
        source_of(parts.state),
    )


def image_services_for(parts: RequestParts, registries: RegistryRuntime) -> ImageServices:
    """Build the image services of a request."""
    return build_image_services(
        parts.db,
        parts.database,
        parts.runtime,
        parts.engine,
        registries,
        parts.access,
        parts.inspector,
        parts.activity,
    )


async def get_container_services(parts: Parts) -> ContainerServices:
    """Provide the container services bound to this request's session and inspector."""
    return container_services_for(parts)


Containers = Annotated[ContainerServices, Depends(get_container_services)]


async def get_image_services(
    parts: Parts, registries: Annotated[RegistryRuntime, Depends(get_registry_runtime)]
) -> ImageServices:
    """Provide the image services bound to this request's session and inspector."""
    return image_services_for(parts, registries)


Images = Annotated[ImageServices, Depends(get_image_services)]


async def get_network_services(parts: Parts) -> NetworkServices:
    """Provide the network services bound to this request's session and inspector."""
    return network_services_for(parts)


Networks = Annotated[NetworkServices, Depends(get_network_services)]


async def get_volume_services(parts: Parts) -> VolumeServices:
    """Provide the volume services bound to this request's session and inspector."""
    return volume_services_for(parts)


Volumes = Annotated[VolumeServices, Depends(get_volume_services)]


async def get_stack_services(parts: Parts) -> StackServices:
    """Provide the stack services bound to this request's session and inspector."""
    return stack_services_for(parts)


Stacks = Annotated[StackServices, Depends(get_stack_services)]


async def get_swarm_services(parts: Parts) -> SwarmServices:
    """Provide the Swarm services bound to this request's session and inspector."""
    return swarm_services_for(parts)


Swarm = Annotated[SwarmServices, Depends(get_swarm_services)]


async def get_onboarding_services(
    parts: Parts, registries: Annotated[RegistryRuntime, Depends(get_registry_runtime)]
) -> OnboardingServices:
    """Provide the onboarding services bound to this request's session and inspector."""
    return build_onboarding_services(
        parts.db,
        parts.database,
        parts.runtime,
        parts.engine,
        registries,
        parts.access,
        parts.inspector,
        parts.activity,
        source_of(parts.state),
    )


Onboarding = Annotated[OnboardingServices, Depends(get_onboarding_services)]


async def get_bulk_binding_services(
    parts: Parts, registries: Annotated[RegistryRuntime, Depends(get_registry_runtime)]
) -> BulkBindingServices:
    """Provide the bulk binding services bound to this request's session and inspector."""
    return build_bulk_binding_services(
        parts.db,
        parts.database,
        parts.runtime,
        parts.engine,
        registries,
        parts.access,
        parts.inspector,
        parts.activity,
    )


BulkBinding = Annotated[BulkBindingServices, Depends(get_bulk_binding_services)]


async def get_container_export_service(
    parts: Parts, containers: Containers
) -> ContainerExportService:
    """Provide the container export service bound to this request's session and inspector."""
    return build_container_export_service(
        parts.runtime,
        parts.engine,
        parts.access,
        parts.inspector,
        parts.activity,
        containers,
        source_of(parts.state),
    )


ContainerExports = Annotated[ContainerExportService, Depends(get_container_export_service)]


async def get_container_import_service(parts: Parts) -> ContainerImportService:
    """Provide the container import service bound to this request's session and inspector."""
    return build_container_import_service(
        parts.db,
        parts.database,
        parts.runtime,
        parts.engine,
        parts.access,
        parts.inspector,
        parts.activity,
        parts.state.settings.data_dir,
    )


ContainerImports = Annotated[ContainerImportService, Depends(get_container_import_service)]


def get_prepared_containers(
    engine: Annotated[EngineRuntime, Depends(get_engine_runtime)],
) -> PreparedContainerStore:
    """Provide the store of form state that container imports produced."""
    return engine.prepared_containers


PreparedContainers = Annotated[PreparedContainerStore, Depends(get_prepared_containers)]


async def get_volume_export_service(parts: Parts) -> VolumeExportService:
    """Provide the volume export service bound to this request's session and inspector."""
    return build_volume_export_service(
        parts.runtime,
        parts.engine,
        parts.access,
        parts.inspector,
        parts.activity,
        source_of(parts.state),
    )


VolumeExports = Annotated[VolumeExportService, Depends(get_volume_export_service)]


async def get_volume_import_service(parts: Parts) -> VolumeImportService:
    """Provide the volume import service bound to this request's session and inspector."""
    return build_volume_import_service(
        parts.db,
        parts.database,
        parts.runtime,
        parts.engine,
        parts.access,
        parts.inspector,
        parts.activity,
        parts.state.settings.data_dir,
        source_of(parts.state),
    )


VolumeImports = Annotated[VolumeImportService, Depends(get_volume_import_service)]


async def get_volume_backfill(parts: Parts) -> VolumeBackfillService:
    """Provide the owner backfill bound to this request's session and inspector."""
    return build_volume_backfill(
        db=parts.db,
        clock=parts.runtime.clock,
        authoriser=parts.access.authoriser,
        inspector=parts.inspector,
        locks=parts.engine.locks,
        controls=parts.access.controls,
        activity=parts.activity,
    )


VolumeBackfill = Annotated[VolumeBackfillService, Depends(get_volume_backfill)]


async def get_stack_dismissal_service(parts: Parts) -> StackDismissalService:
    """Provide the dismissal service bound to this request's session and inspector."""
    return build_stack_dismissal_service(
        parts.db, parts.runtime, parts.engine, parts.access, parts.inspector, parts.activity
    )


StackDismissals = Annotated[StackDismissalService, Depends(get_stack_dismissal_service)]


async def get_stack_export_service(parts: Parts) -> StackExportService:
    """Provide the stack export service bound to this request's session and inspector."""
    return build_stack_export_service(
        parts.db,
        parts.runtime,
        parts.engine,
        parts.access,
        parts.inspector,
        parts.activity,
        source_of(parts.state),
    )


StackExports = Annotated[StackExportService, Depends(get_stack_export_service)]


async def get_stack_import_service(parts: Parts, stacks: Stacks) -> StackImportService:
    """Provide the stack import service bound to this request's stack services."""
    return build_stack_import_service(
        parts.database,
        parts.runtime,
        parts.engine,
        parts.access,
        parts.inspector,
        parts.activity,
        stacks,
        parts.state.settings.data_dir,
        source_of(parts.state),
    )


StackImports = Annotated[StackImportService, Depends(get_stack_import_service)]


async def get_stack_variable_reveal(parts: Parts, stacks: Stacks) -> StackVariableReveal:
    """Provide the reveal service bound to this request's session and recorder."""
    return build_stack_variable_reveal(
        parts.db, parts.runtime, parts.engine, parts.activity, stacks
    )


Reveals = Annotated[StackVariableReveal, Depends(get_stack_variable_reveal)]


async def get_reveal_access(
    services: Annotated[AuthServices, Depends(get_auth_services)],
    db: Annotated[Session, Depends(get_session)],
    runtime: Annotated[AuthRuntime, Depends(get_runtime)],
    activity: Annotated[ActivityRecorder, Depends(get_activity)],
) -> RevealAccess:
    """Provide the reveal window service bound to this request's session and recorder."""
    return build_reveal_access(db, runtime, services, activity)


RevealWindow = Annotated[RevealAccess, Depends(get_reveal_access)]


async def get_name_suggestions(
    parts: Parts, auth: Annotated[AuthServices, Depends(get_auth_services)]
) -> NameSuggestions:
    """Provide name suggestions over this request's list services, built for the kind asked."""
    return build_name_suggestions(
        parts.db,
        parts.database,
        parts.runtime,
        parts.engine,
        parts.state.registries,
        auth,
        parts.access,
        parts.inspector,
        parts.activity,
    )


Suggestions = Annotated[NameSuggestions, Depends(get_name_suggestions)]


async def get_environment_overview(parts: Parts) -> EnvironmentOverview:
    """Provide the environment page's figures over this request's container and stack queries."""
    return build_environment_overview(
        parts.db,
        parts.database,
        parts.runtime,
        parts.engine,
        parts.state.registries,
        parts.access,
        parts.inspector,
        parts.activity,
    )


Overview = Annotated[EnvironmentOverview, Depends(get_environment_overview)]
