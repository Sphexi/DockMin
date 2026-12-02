"""Records unrequested container exits and health transitions from the Engine events stream."""

import asyncio
import time
from collections import OrderedDict, deque
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Final, Protocol

from app.db.engine import Database
from app.db.repositories.activity_event import ActivityEventRepository, DetailValue
from app.db.repositories.clocked import Clock, utc_now
from app.docker_engine.errors import EngineError
from app.docker_engine.models import EngineEvent, SwarmService
from app.logging import get_logger
from app.services.activity import ActivityRecorder, SubsystemActor
from app.subsystems.container_state_classifier import (
    EXITED_ACTION,
    HEALTH_RECOVERED_ACTION,
    UNHEALTHY_ACTION,
    ContainerStateClassifier,
    HostChange,
)

logger = get_logger(__name__)

NAME: Final = "container-state-recorder"
TARGET_TYPE: Final = "container"
RECORDED_ACTIONS: Final = {TARGET_TYPE: (EXITED_ACTION, UNHEALTHY_ACTION, HEALTH_RECOVERED_ACTION)}
WINDOW_SECONDS: Final = 600.0
MAX_WINDOWS: Final = 4_096
BUCKET_CAPACITY: Final = 30.0
BUCKET_REFILL_PER_SECOND: Final = 0.5
CAP_LOG_SECONDS: Final = 60.0
QUEUE_SIZE: Final = 64
REPLAY_WITHIN: Final = timedelta(seconds=180)
REPLAY_ROWS: Final = 512
SERVICE_READ_SECONDS: Final = 60.0

_ACTIONS: Final = frozenset({"kill", "oom", "die", "destroy"})
_HEALTH_PREFIX: Final = "health_status"


class _ServicesApi(Protocol):
    def list(self) -> Awaitable[list[SwarmService]]: ...


class ServicesClient(Protocol):
    @property
    def swarm_services(self) -> _ServicesApi: ...


type ClientFor = Callable[[int], Awaitable[ServicesClient]]
type _WindowKey = tuple[str, str]
type _ReplayKey = tuple[str, str, int]


@dataclass(slots=True)
class _Window:
    recorded_at: float
    suppressed: int = 0


@dataclass(slots=True)
class _Environment:
    classifier: ContainerStateClassifier
    windows: OrderedDict[_WindowKey, _Window] = field(default_factory=OrderedDict)
    tokens: float = BUCKET_CAPACITY
    refilled_at: float | None = None
    dropped: int = 0
    last_capped_log: float | None = None
    replayed: frozenset[_ReplayKey] = frozenset()
    queue: deque[HostChange] = field(default_factory=deque)
    writer: asyncio.Task[None] | None = None
    service_ids: frozenset[str] = frozenset()
    services_read_at: float | None = None
    services_reader: asyncio.Task[None] | None = None


class ContainerStateRecorder:
    """Writes one activity row per unrequested exit, unhealthy turn and recovery, rate limited."""

    def __init__(
        self,
        database: Database,
        clock: Clock = utc_now,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        client_for: ClientFor | None = None,
    ) -> None:
        self._database = database
        self._clock = clock
        self._monotonic = monotonic
        self._client_for = client_for
        self._cancelled: set[asyncio.Task[None]] = set()
        self._environments: dict[int, _Environment] = {}
        self._closed = False

    @property
    def filters(self) -> Mapping[str, frozenset[str]]:
        return {
            "type": frozenset({TARGET_TYPE}),
            "event": frozenset({*_ACTIONS, _HEALTH_PREFIX}),
        }

    def wants(self, event: EngineEvent) -> bool:
        return event.type == "container" and (
            event.action in _ACTIONS or event.action.startswith(_HEALTH_PREFIX)
        )

    async def handle(self, environment_id: int, event: EngineEvent) -> None:
        if self._closed:
            return
        state = self._state(environment_id)
        now = self._monotonic()
        self._flush_dropped_after_window(environment_id, state, now)
        change = state.classifier.classify(event)
        if change is None:
            return
        self._refresh_services(environment_id, state, change, now)
        key = change.service_key if change.service_key in state.service_ids else None
        window_key = (key or change.container_id, change.action)
        window = state.windows.get(window_key)
        live = window if window and now - window.recorded_at < WINDOW_SECONDS else None
        if self._replayed(state, change):
            if live is None:
                self._open_window(state, window_key, now)
            return
        if live is not None:
            live.suppressed += 1
            return
        if len(state.queue) >= QUEUE_SIZE or not self._take_token(state, now):
            self._count_dropped(environment_id, state, now)
            return
        suppressed = 0 if window is None else window.suppressed
        self._open_window(state, window_key, now)
        if suppressed:
            change.detail["suppressed"] = suppressed
        state.queue.append(change)
        if state.writer is None or state.writer.done():
            state.writer = asyncio.get_running_loop().create_task(
                self._write_all(environment_id, state),
                name=f"container-state-recorder-{environment_id}",
            )

    async def watcher_started(self, environment_id: int) -> None:
        state = self._state(environment_id)
        try:
            async with self._database.session() as db:
                keys = await ActivityEventRepository(db, self._clock).recent_engine_event_keys(
                    environment_id, subsystem=NAME, within=REPLAY_WITHIN, limit=REPLAY_ROWS
                )
        except Exception as error:
            logger.warning(
                "host_change_replay_read_failed",
                extra={"environment_id": environment_id, "error": type(error).__name__},
            )
            return
        state.replayed = frozenset(keys)

    def watcher_stopped(self, environment_id: int) -> None:
        state = self._environments.get(environment_id)
        if state is not None:
            self._report_dropped(environment_id, state, self._monotonic())

    def environment_removed(self, environment_id: int) -> None:
        """Forget an environment's state, including what the classifier remembers."""
        state = self._environments.pop(environment_id, None)
        if state is None:
            return
        self._report_dropped(environment_id, state, self._monotonic())
        for task in (state.writer, state.services_reader):
            if task is not None:
                task.cancel()
                self._cancelled.add(task)

    async def aclose(self) -> None:
        """Cancel every writer and reader and wait for them to end."""
        self._closed = True
        now = self._monotonic()
        tasks = set(self._cancelled)
        for environment_id, state in self._environments.items():
            self._report_dropped(environment_id, state, now)
            tasks.update(t for t in (state.writer, state.services_reader) if t is not None)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._cancelled.clear()
        self._environments.clear()

    def _state(self, environment_id: int) -> _Environment:
        state = self._environments.get(environment_id)
        if state is None:
            state = _Environment(ContainerStateClassifier(self._monotonic))
            self._environments[environment_id] = state
        return state

    @staticmethod
    def _replayed(state: _Environment, change: HostChange) -> bool:
        stamp = change.detail.get("engine_time_nano")
        return (
            isinstance(stamp, int) and (change.container_id, change.action, stamp) in state.replayed
        )

    @staticmethod
    def _open_window(state: _Environment, window_key: _WindowKey, now: float) -> None:
        state.windows[window_key] = _Window(now)
        state.windows.move_to_end(window_key)
        while len(state.windows) > MAX_WINDOWS:
            state.windows.popitem(last=False)

    @staticmethod
    def _take_token(state: _Environment, now: float) -> bool:
        if state.refilled_at is not None:
            elapsed = max(0.0, now - state.refilled_at)
            state.tokens = min(BUCKET_CAPACITY, state.tokens + elapsed * BUCKET_REFILL_PER_SECOND)
        state.refilled_at = now
        if state.tokens < 1.0:
            return False
        state.tokens -= 1.0
        return True

    def _count_dropped(self, environment_id: int, state: _Environment, now: float) -> None:
        state.dropped += 1
        self._flush_dropped_after_window(environment_id, state, now)

    def _flush_dropped_after_window(
        self, environment_id: int, state: _Environment, now: float
    ) -> None:
        if state.dropped and (
            state.last_capped_log is None or now - state.last_capped_log >= CAP_LOG_SECONDS
        ):
            self._report_dropped(environment_id, state, now)

    @staticmethod
    def _report_dropped(environment_id: int, state: _Environment, now: float) -> None:
        if not state.dropped:
            return
        logger.warning(
            "host_change_recording_capped",
            extra={"environment_id": environment_id, "dropped": state.dropped},
        )
        state.last_capped_log = now
        state.dropped = 0

    def _refresh_services(
        self, environment_id: int, state: _Environment, change: HostChange, now: float
    ) -> None:
        if self._client_for is None or change.service_key is None:
            return
        if state.services_reader is not None and not state.services_reader.done():
            return
        if (
            state.services_read_at is not None
            and now - state.services_read_at < SERVICE_READ_SECONDS
        ):
            return
        state.services_read_at = now
        state.services_reader = asyncio.get_running_loop().create_task(
            self._read_services(environment_id, state, self._client_for),
            name=f"container-state-services-{environment_id}",
        )

    @staticmethod
    async def _read_services(
        environment_id: int, state: _Environment, client_for: ClientFor
    ) -> None:
        try:
            client = await client_for(environment_id)
            services = await client.swarm_services.list()
        except asyncio.CancelledError:
            raise
        except EngineError:
            state.service_ids = frozenset()
        except Exception as error:
            logger.warning(
                "host_change_services_read_failed",
                extra={"environment_id": environment_id, "error": type(error).__name__},
            )
            state.service_ids = frozenset()
        else:
            state.service_ids = frozenset(service.id for service in services)

    async def _write_all(self, environment_id: int, state: _Environment) -> None:
        while state.queue:
            change = state.queue.popleft()
            try:
                await self._write(environment_id, change)
            except Exception as error:
                logger.warning(
                    "host_change_record_failed",
                    extra={
                        "environment_id": environment_id,
                        "action": change.action,
                        "error": type(error).__name__,
                    },
                )

    async def _write(self, environment_id: int, change: HostChange) -> None:
        if change.action not in RECORDED_ACTIONS[TARGET_TYPE]:
            return
        detail: dict[str, DetailValue] = {}
        for key, value in change.detail.items():
            if isinstance(value, str | int | bool):
                detail[key] = value
        async with self._database.session() as db:
            await ActivityRecorder(db, self._clock).record_event(
                SubsystemActor(NAME, None),
                action=change.action,
                target_type=TARGET_TYPE,
                target_id=change.container_id,
                environment_id=environment_id,
                result="success",
                detail=detail,
            )
