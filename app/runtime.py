"""What one running application holds: its per-instance objects, and the parts a start builds."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from contextlib import AbstractAsyncContextManager

    from fastapi.templating import Jinja2Templates
    from starlette.applications import Starlette
    from starlette.requests import HTTPConnection

    from app.auth.services import AuthRuntime
    from app.config import Settings
    from app.crypto.vault import Vault
    from app.db.engine import Database, Session
    from app.instance_lock import InstanceLock
    from app.notifications.poker import NotificationPoker
    from app.scheduler.setup import SchedulerRuntime
    from app.self_identity import SelfIdentity, SelfIdentityResolver
    from app.selfcheck import StartupCheckFailed
    from app.services.activity import EnvironmentChangeHook
    from app.services.backups import BackupProduction
    from app.services.container_files import ContainerFileSlots
    from app.services.encryption import EncryptionService
    from app.services.engine_setup import EngineRuntime
    from app.services.git_sync import GitSlots
    from app.services.instance import ProcessBoot, RestartDispatcher
    from app.services.registry_setup import RegistryRuntime
    from app.services.restore import RestoreCoordinator
    from app.services.restore_gate import RestoreGate
    from app.services.self_update import UpdateDispatcher
    from app.services.webhooks import WebhookCallLimiter
    from app.subsystems.base import SubsystemFactory
    from app.subsystems.engine_events import EngineEventWatchers, EventConsumer
    from app.tls import CertificateSummary
    from app.web.rate_limit import AddressRateLimiter
    from app.web.results import ResultStore
    from app.web.suggestion_routes import SuggestionFlights


@dataclass(slots=True, kw_only=True, eq=False, repr=False)
class AppRuntime:
    """The application's state, typed.

    The last group is None, or empty, unless a start built it. A restore stops the runtime and
    starts another in the same process, so code that outlives one request reads a part from here
    when it needs it instead of keeping it.
    """

    settings: Settings
    auth: AuthRuntime
    boot: ProcessBoot
    templates: Jinja2Templates
    flash_key: bytes
    results: ResultStore
    rate_limiter: AddressRateLimiter
    webhook_limiter: WebhookCallLimiter
    git_fetch_slots: GitSlots | None
    container_file_slots: ContainerFileSlots
    suggestion_flights: SuggestionFlights
    readiness_checks: dict[str, Callable[[], Awaitable[bool]]]
    restart_dispatcher: RestartDispatcher
    backup_production: BackupProduction
    restore_gate: RestoreGate
    restore: RestoreCoordinator = field(init=False)
    encryption: EncryptionService = field(init=False)
    extra_subsystems: tuple[SubsystemFactory, ...] = ()
    flash_clock: Callable[[], float] = time.time
    instance_lock: InstanceLock | None = None
    served_certificate: CertificateSummary | None = None
    startup_failure: StartupCheckFailed | None = None
    compose_version: str | None = None

    database: Database | None = None
    vault: Vault | None = None
    running_key: bytes | None = None
    engine: EngineRuntime | None = None
    registries: RegistryRuntime | None = None
    scheduler: SchedulerRuntime | None = None
    engine_events: EngineEventWatchers | None = None
    engine_event_consumers: tuple[EventConsumer, ...] = ()
    self_identity: SelfIdentity | None = None
    self_identity_resolver: SelfIdentityResolver | None = None
    environment_change_hook: EnvironmentChangeHook | None = None
    notification_poker: NotificationPoker | None = None
    update_dispatcher: UpdateDispatcher | None = None

    def forget_started(self) -> None:
        """Drop what a stopped runtime left, so nothing of it is used again."""
        self.database = None
        self.vault = None
        self.running_key = None
        self.engine = None
        self.registries = None
        self.scheduler = None
        self.engine_events = None
        self.engine_event_consumers = ()
        self.self_identity = None
        self.self_identity_resolver = None
        self.environment_change_hook = None
        self.notification_poker = None
        self.update_dispatcher = None

    def session(self) -> AbstractAsyncContextManager[Session]:
        """Open a session on the database held now, which a restore replaces."""
        return self.require_database().session()

    def require_database(self) -> Database:
        """Return the open database; RuntimeError before a start and during a restore's swap."""
        if self.database is None:
            raise RuntimeError("the database has not been opened")
        return self.database

    def require_vault(self) -> Vault:
        """Return the vault; RuntimeError when no start has built it."""
        if self.vault is None:
            raise RuntimeError("the vault has not been opened")
        return self.vault

    def require_running_key(self) -> bytes:
        """Return the encryption key in use; RuntimeError when no start has resolved it."""
        if self.running_key is None:
            raise RuntimeError("the encryption key has not been resolved")
        return self.running_key

    def require_engine(self) -> EngineRuntime:
        """Return the Engine runtime; RuntimeError when no start has built it."""
        if self.engine is None:
            raise RuntimeError("the Engine runtime has not been started")
        return self.engine

    def require_registries(self) -> RegistryRuntime:
        """Return the registry runtime; RuntimeError when no start has built it."""
        if self.registries is None:
            raise RuntimeError("the registry runtime has not been started")
        return self.registries

    def require_scheduler(self) -> SchedulerRuntime:
        """Return the scheduler runtime; RuntimeError when no start has built it."""
        if self.scheduler is None:
            raise RuntimeError("the scheduler has not been started")
        return self.scheduler


def runtime_of_app(app: Starlette) -> AppRuntime:
    """Return the runtime attached to the application."""
    runtime: AppRuntime = app.state.runtime
    return runtime


def runtime_of(connection: HTTPConnection) -> AppRuntime:
    """Return the runtime of the application serving the request or WebSocket."""
    return runtime_of_app(connection.app)


def attached_runtime(app: Starlette | None) -> AppRuntime | None:
    """Return the application's runtime, or None for an application that has none."""
    found: AppRuntime | None = getattr(getattr(app, "state", None), "runtime", None)
    return found
