"""Wiring for the Instance page and the replacing of dockmin's own container."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from app.config import Settings
from app.db.engine import Session
from app.db.repositories.activity_event import ActivityEventRepository
from app.db.repositories.setting import SettingRepository
from app.runtime import AppRuntime
from app.self_identity import source_of
from app.services.activity import ActivityRecorder
from app.services.image_bindings import ImageBindingService
from app.services.images import ImageActionService
from app.services.instance import InstanceService, UpdateSupport
from app.services.self_identity_probe import EngineSelfProbe
from app.services.self_update import UpdateDispatcher, UpdateHost
from app.wiring.access import build_inspector, host_clients_of
from app.wiring.images import app_image_services
from app.wiring.registries import build_registry_resolver


def build_instance_service(
    db: Session,
    state: AppRuntime,
    settings: Settings,
    activity: ActivityRecorder,
    bindings: ImageBindingService,
) -> InstanceService:
    """Wire the instance service around a session and the request's recorder."""
    runtime, registries = state.auth, state.require_registries()
    update = UpdateSupport(
        data_dir=settings.data_dir,
        health_timeout_seconds=settings.update_health_timeout_seconds,
        bindings=bindings,
        resolver=build_registry_resolver(db, runtime, registries),
        manifests=registries.manifests,
        checks=registries.update_checks,
        settings=SettingRepository(db, runtime.clock),
        events=ActivityEventRepository(db, runtime.clock),
        dispatcher=update_dispatcher_of(state),
    )
    return InstanceService(
        db=db,
        activity=activity,
        inspector=build_inspector(db, runtime, state.require_engine()),
        identity=source_of(state),
        gate=state.restore_gate,
        boot=state.boot,
        update=update,
    )


@asynccontextmanager
async def _open_image_actions(state: AppRuntime) -> AsyncIterator[ImageActionService]:
    async with app_image_services(state) as services:
        yield services.actions


def update_host(state: AppRuntime) -> UpdateHost:
    """Return what updates of the instance read and act through."""
    return UpdateHost(
        data_dir=state.settings.data_dir,
        clock=state.auth.clock,
        session=state.session,
        hosts=host_clients_of(state),
        images=lambda: _open_image_actions(state),
        identity=source_of(state),
    )


def update_dispatcher_of(state: AppRuntime) -> UpdateDispatcher:
    """Return the application's update dispatcher, creating it on first use."""
    if state.update_dispatcher is None:
        state.update_dispatcher = UpdateDispatcher(update_host(state))
    return state.update_dispatcher


async def finish_updates(state: AppRuntime) -> None:
    """Record the updates that finished while dockmin was not running, and watch the rest."""
    await update_dispatcher_of(state).recover()


def build_self_probe(state: AppRuntime) -> EngineSelfProbe:
    """Wire what the self-identity resolver asks the environments through."""
    return EngineSelfProbe(session=state.session, hosts=host_clients_of(state))
