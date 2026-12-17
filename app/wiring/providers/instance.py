"""Providers for the instance: registries, automation, the activity log, templates and backups."""

from typing import Annotated

from fastapi import Depends, Request

from app.auth.dependencies import get_activity, get_runtime
from app.auth.services import AuthRuntime
from app.config import Settings, get_settings
from app.db.engine import Session, get_session
from app.runtime import runtime_of
from app.scheduler.setup import SchedulerRuntime
from app.self_identity import source_of
from app.services.activity import ActivityRecorder
from app.services.activity_log import ActivityLogService
from app.services.activity_targets import ActivityTargets
from app.services.authorisation import ObjectInspector
from app.services.backups import BackupService
from app.services.custom_template_git import CustomTemplateGitService
from app.services.custom_templates import CustomTemplateService, StackDraftSource
from app.services.engine_setup import EngineRuntime
from app.services.instance import InstanceService
from app.services.notifications import NotificationService
from app.services.object_inspector import EngineObjectInspector
from app.services.object_storage_admin import ObjectStorageTargetService
from app.services.registry_setup import RegistryRuntime
from app.services.restore import RestoreCoordinator
from app.services.restore_gate import RestoreGate
from app.services.template_catalogues import TemplateCatalogueService
from app.services.template_reader import TemplateReader
from app.services.template_targets import TemplateTargetService
from app.services.webhooks import WebhookService
from app.wiring.administration import (
    build_activity_log_service,
    build_activity_targets,
    build_backup_service,
    build_notification_service,
    build_object_storage_service,
)
from app.wiring.automation import JobServices, build_job_services, build_webhook_service
from app.wiring.instance import build_instance_service
from app.wiring.providers.hosts import Environments, Images
from app.wiring.providers.request import (
    Access,
    get_engine_runtime,
    get_object_inspector,
    get_registry_runtime,
    get_scheduler_runtime,
)
from app.wiring.registries import RegistryServices, build_registry_services
from app.wiring.templates import (
    build_custom_template_git,
    build_custom_templates,
    build_stack_drafts,
    build_template_catalogue_service,
    build_template_reader,
    build_template_targets,
)

Db = Annotated[Session, Depends(get_session)]
Auth = Annotated[AuthRuntime, Depends(get_runtime)]
Recorder = Annotated[ActivityRecorder, Depends(get_activity)]


async def get_registry_services(
    db: Db,
    runtime: Auth,
    registries: Annotated[RegistryRuntime, Depends(get_registry_runtime)],
    activity: Recorder,
) -> RegistryServices:
    """Provide the registry services bound to this request's session."""
    return build_registry_services(db, runtime, registries, activity)


Registries = Annotated[RegistryServices, Depends(get_registry_services)]


async def get_job_services(
    db: Db,
    runtime: Auth,
    scheduler: Annotated[SchedulerRuntime, Depends(get_scheduler_runtime)],
    access: Access,
    activity: Recorder,
    inspector: Annotated[ObjectInspector, Depends(get_object_inspector)],
    engine: Annotated[EngineRuntime, Depends(get_engine_runtime)],
) -> JobServices:
    """Provide the job and rule services bound to this request's session."""
    return build_job_services(
        db,
        runtime,
        access,
        scheduler,
        activity,
        inspector if isinstance(inspector, EngineObjectInspector) else None,
        engine,
    )


Jobs = Annotated[JobServices, Depends(get_job_services)]


async def get_webhook_service(
    request: Request,
    db: Db,
    runtime: Auth,
    scheduler: Annotated[SchedulerRuntime, Depends(get_scheduler_runtime)],
    jobs: Jobs,
) -> WebhookService:
    """Provide the webhook service, which may rotate what the caller may write."""
    state = runtime_of(request)
    return build_webhook_service(
        db,
        runtime,
        scheduler,
        limiter=state.webhook_limiter,
        tls_enabled=state.settings.tls_enabled,
        authorise_write=jobs.access.authorise_write,
    )


Webhooks = Annotated[WebhookService, Depends(get_webhook_service)]


async def get_activity_log_service(
    db: Db, runtime: Auth, settings: Annotated[Settings, Depends(get_settings)]
) -> ActivityLogService:
    """Provide the activity log service bound to this request's session."""
    return build_activity_log_service(db, runtime, settings)


ActivityLog = Annotated[ActivityLogService, Depends(get_activity_log_service)]


async def get_activity_targets(request: Request, db: Db, runtime: Auth) -> ActivityTargets:
    """Provide the target lookup of the event page, reading hosts only once the Engine runs."""
    return build_activity_targets(db, runtime, runtime_of(request).engine)


TargetLookup = Annotated[ActivityTargets, Depends(get_activity_targets)]


async def get_object_storage_service(
    request: Request, db: Db, runtime: Auth, activity: Recorder
) -> ObjectStorageTargetService:
    """Provide the object storage target service bound to this request's session."""
    return build_object_storage_service(db, runtime, runtime_of(request).require_vault(), activity)


TargetAdmin = Annotated[ObjectStorageTargetService, Depends(get_object_storage_service)]


async def get_template_catalogue_service(
    db: Db, runtime: Auth, activity: Recorder
) -> TemplateCatalogueService:
    """Provide the template catalogue service bound to this request's session."""
    return build_template_catalogue_service(db, runtime, activity)


CatalogueAdmin = Annotated[TemplateCatalogueService, Depends(get_template_catalogue_service)]


async def get_template_reader(db: Db) -> TemplateReader:
    """Provide the template reader bound to this request's session."""
    return build_template_reader(db)


TemplateReads = Annotated[TemplateReader, Depends(get_template_reader)]


async def get_template_targets(environments: Environments, access: Access) -> TemplateTargetService:
    """Provide the lookup of environments the viewer may create from a template in."""
    return build_template_targets(environments, access)


TemplateTargets = Annotated[TemplateTargetService, Depends(get_template_targets)]


async def get_custom_templates(
    request: Request,
    db: Db,
    runtime: Auth,
    access: Access,
    inspector: Annotated[ObjectInspector, Depends(get_object_inspector)],
    activity: Recorder,
) -> CustomTemplateService:
    """Provide the custom template service; stacks can be read from it once the Engine runs."""
    state = runtime_of(request)
    engine = state.engine
    drafts: StackDraftSource | None = None
    if (
        engine is not None
        and engine.compose is not None
        and isinstance(inspector, EngineObjectInspector)
    ):
        drafts = build_stack_drafts(
            db,
            runtime,
            engine,
            engine.compose,
            state.registries,
            access,
            inspector,
            activity,
            source_of(state),
        )
    return build_custom_templates(db, runtime, activity, drafts=drafts)


CustomTemplates = Annotated[CustomTemplateService, Depends(get_custom_templates)]


async def get_custom_template_reader(
    db: Db, runtime: Auth, activity: Recorder
) -> CustomTemplateService:
    """Provide the custom template service for resolving a reference; it reads no stack."""
    return build_custom_templates(db, runtime, activity)


CustomTemplateReader = Annotated[CustomTemplateService, Depends(get_custom_template_reader)]


async def get_template_git(
    request: Request, db: Db, runtime: Auth, activity: Recorder
) -> CustomTemplateGitService | None:
    """Provide the Git template service, or None when the instance has no fetch slots."""
    state = runtime_of(request)
    if state.git_fetch_slots is None:
        return None
    return build_custom_template_git(
        db, runtime, state.require_vault(), activity, state.git_fetch_slots
    )


TemplateGit = Annotated[CustomTemplateGitService | None, Depends(get_template_git)]


async def get_notification_service(
    request: Request, db: Db, runtime: Auth, activity: Recorder
) -> NotificationService:
    """Provide the notification channel service bound to this request's session."""
    return build_notification_service(db, runtime, runtime_of(request).require_vault(), activity)


NotificationAdmin = Annotated[NotificationService, Depends(get_notification_service)]


async def get_backup_service(
    request: Request, db: Db, runtime: Auth, activity: Recorder
) -> BackupService:
    """Provide the backup service bound to this request's session."""
    state = runtime_of(request)
    return build_backup_service(
        db,
        runtime,
        state.require_vault(),
        state.require_database(),
        state.backup_production,
        activity,
    )


Backups = Annotated[BackupService, Depends(get_backup_service)]


def get_restore_coordinator(request: Request) -> RestoreCoordinator:
    """Return the restore coordinator the application was built with."""
    return runtime_of(request).restore


Restores = Annotated[RestoreCoordinator, Depends(get_restore_coordinator)]


def get_restore_gate(request: Request) -> RestoreGate:
    """Return the offline gate the application was built with."""
    return runtime_of(request).restore_gate


RestoreGates = Annotated[RestoreGate, Depends(get_restore_gate)]


async def get_instance_service(
    request: Request,
    db: Db,
    activity: Recorder,
    images: Images,
    settings: Annotated[Settings, Depends(get_settings)],
) -> InstanceService:
    """Provide the instance service bound to this request's session."""
    return build_instance_service(db, runtime_of(request), settings, activity, images.bindings)


Instance = Annotated[InstanceService, Depends(get_instance_service)]
