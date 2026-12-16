"""Wiring for the activity log, object storage, notification channels and backups."""

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager

from app.auth.services import AuthRuntime
from app.config import Settings
from app.crypto.vault import Vault
from app.db.engine import Database, Session
from app.runtime import AppRuntime
from app.services.activity import ActivityRecorder
from app.services.activity_log import ActivityLogService
from app.services.activity_targets import ActivityTargets
from app.services.backups import BackupProduction, BackupService
from app.services.engine_setup import EngineRuntime
from app.services.notifications import NotificationService
from app.services.object_storage_admin import ObjectStorageTargetService
from app.wiring.access import build_inspector


def build_activity_log_service(
    db: Session, runtime: AuthRuntime, settings: Settings
) -> ActivityLogService:
    """Wire the activity log service around a session and the retention setting."""
    return ActivityLogService(
        db=db, clock=runtime.clock, retention_days=settings.activity_retention_days
    )


@asynccontextmanager
async def open_activity_log_service(
    database: Database, runtime: AuthRuntime, settings: Settings
) -> AsyncIterator[ActivityLogService]:
    """Open the activity log service on its own session, for a response that outlives a request."""
    async with database.session() as db:
        yield build_activity_log_service(db, runtime, settings)


def app_activity_log_service(state: AppRuntime) -> AbstractAsyncContextManager[ActivityLogService]:
    """Open the activity log service on a fresh session of the running application's database."""
    return open_activity_log_service(
        state.require_database(),
        state.auth,
        state.settings,
    )


def build_object_storage_service(
    db: Session, runtime: AuthRuntime, vault: Vault, activity: ActivityRecorder
) -> ObjectStorageTargetService:
    """Wire the object storage target service around a session and the recorder."""
    return ObjectStorageTargetService(db, vault, runtime.clock, activity)


def build_notification_service(
    db: Session, runtime: AuthRuntime, vault: Vault, activity: ActivityRecorder
) -> NotificationService:
    """Wire the notification channel service around a session and the recorder."""
    return NotificationService(db, vault, runtime.clock, activity)


def build_backup_service(
    db: Session,
    runtime: AuthRuntime,
    vault: Vault,
    database: Database,
    production: BackupProduction,
    activity: ActivityRecorder,
) -> BackupService:
    """Wire the backup service around a session, the database and the production lock."""
    return BackupService(db, vault, database, production, runtime.clock, activity)


def build_activity_targets(
    db: Session, runtime: AuthRuntime, engine: EngineRuntime | None
) -> ActivityTargets:
    """Wire the target lookup of the activity pages; without an Engine runtime it reads no host."""
    return ActivityTargets(db, None if engine is None else build_inspector(db, runtime, engine))
