"""Wiring for template catalogues and custom templates."""

import ssl

from app.auth.services import AuthRuntime
from app.crypto.vault import Vault
from app.db.engine import Session
from app.self_identity import SelfIdentitySource
from app.services.activity import ActivityRecorder
from app.services.compose_setup import ComposeRuntime
from app.services.custom_template_git import CustomTemplateGitService
from app.services.custom_templates import (
    CustomTemplateService,
    RepositoryStackDrafts,
    StackDraftSource,
)
from app.services.engine_setup import EngineRuntime
from app.services.git_sync import GitSlots, LazyGitSnapshots
from app.services.object_inspector import EngineObjectInspector
from app.services.registry_setup import RegistryRuntime
from app.services.template_catalogues import TemplateCatalogueService
from app.services.template_fetch import DocumentFetcher
from app.services.template_reader import TemplateReader
from app.services.template_targets import TemplateTargetService
from app.wiring.access import AccessServices
from app.wiring.environments import EnvironmentServices
from app.wiring.stacks import build_stack_parts


def build_template_catalogue_service(
    db: Session,
    runtime: AuthRuntime,
    activity: ActivityRecorder,
    *,
    fetcher: DocumentFetcher | None = None,
) -> TemplateCatalogueService:
    """Wire the template catalogue service around a session and the recorder."""
    return TemplateCatalogueService(db, runtime.clock, activity, fetcher=fetcher)


def build_custom_templates(
    db: Session,
    runtime: AuthRuntime,
    activity: ActivityRecorder,
    *,
    drafts: StackDraftSource | None = None,
) -> CustomTemplateService:
    """Wire the custom template service around a session, the recorder and a stack reader."""
    return CustomTemplateService(db, runtime.clock, activity, drafts=drafts)


def build_custom_template_git(
    db: Session,
    runtime: AuthRuntime,
    vault: Vault,
    activity: ActivityRecorder,
    slots: GitSlots,
    trust: ssl.SSLContext | None = None,
) -> CustomTemplateGitService:
    """Wire the service around a session; the system trust store verifies unless trust is given."""
    snapshots = LazyGitSnapshots(slots, trust=trust)
    return CustomTemplateGitService(db, vault, runtime.clock, activity, snapshots)


def build_stack_drafts(
    db: Session,
    runtime: AuthRuntime,
    engine: EngineRuntime,
    compose: ComposeRuntime,
    registries: RegistryRuntime | None,
    access: AccessServices,
    inspector: EngineObjectInspector,
    activity: ActivityRecorder,
    self_identity: SelfIdentitySource | None = None,
) -> StackDraftSource:
    """Wire the reader that turns a stored stack into a custom template's draft."""
    parts = build_stack_parts(
        db, runtime, engine, compose, registries, access, inspector, activity, self_identity
    )
    return RepositoryStackDrafts(parts.queries, parts.planner, parts.stacks)


def build_template_reader(db: Session) -> TemplateReader:
    """Wire the template reader around a session."""
    return TemplateReader(db)


def build_template_targets(
    environments: EnvironmentServices, access: AccessServices
) -> TemplateTargetService:
    """Wire the lookup of environments the viewer may create from a template in."""
    return TemplateTargetService(environments.environments, access.authoriser)
