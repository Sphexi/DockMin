"""One Engine events stream per watched environment, fanned out to registered consumers."""

import asyncio
from collections.abc import AsyncGenerator, Awaitable, Callable, Collection, Mapping, Sequence
from contextlib import aclosing
from datetime import datetime
from typing import Final, Literal, Protocol, runtime_checkable

from app.auth.services import AuthRuntime
from app.db.engine import Database
from app.db.repositories.clocked import Clock
from app.db.repositories.environment import EnvironmentRepository
from app.db.repositories.scheduled_job import ScheduledJobRepository
from app.docker_engine.client import EngineClient
from app.docker_engine.models import EngineEvent
from app.docker_engine.resources import Filters
from app.docker_engine.streams import BackoffPolicy
from app.logging import get_logger
from app.services.engine_setup import EngineRuntime
from app.services.environment_pass import system_pass
from app.subsystems.container_health_checker import NAME as HEALTH_SUBSYSTEM
from app.wiring.access import build_host_clients

logger = get_logger(__name__)

type Mode = Literal["all", "health"]

DEFAULT_MAX_WATCHED: Final = 128
REPLAY_SECONDS: Final = 60
RECONNECT_MAXIMUM_SECONDS: Final = 60.0
RESTART_INITIAL_SECONDS: Final = 60.0
RESTART_MAXIMUM_SECONDS: Final = 900.0
RESTART_RESET_AFTER_SECONDS: Final = 600.0
FAILURE_LOG_INTERVAL_SECONDS: Final = 60.0
_PAGE = 256
_MAX_RESTART_EXPONENT = 16


class EventConsumer(Protocol):
    """A recipient of one environment's events.

    `filters` names the `type` and `event` values the consumer needs; the stream carries the
    union over all consumers, so `wants` decides per event. Every method must return promptly: a
    consumer that does slow work queues it itself. `watcher_started` completes before the first
    event of that stream is delivered, and runs again for each restart, which replays recent events.
    """

    @property
    def filters(self) -> Mapping[str, frozenset[str]]: ...

    def wants(self, event: EngineEvent) -> bool: ...

    async def handle(self, environment_id: int, event: EngineEvent) -> None: ...

    async def watcher_started(self, environment_id: int) -> None: ...

    def watcher_stopped(self, environment_id: int) -> None: ...


@runtime_checkable
class EnvironmentRemovalAware(Protocol):
    """A consumer that keeps per-environment state and is told when an environment is deleted."""

    def environment_removed(self, environment_id: int) -> None: ...


class _EventsApi(Protocol):
    def events(
        self, *, filters: Filters | None, backoff: BackoffPolicy | None, replay_seconds: int | None
    ) -> AsyncGenerator[EngineEvent, None]: ...


class EventsClient(Protocol):
    @property
    def system(self) -> _EventsApi: ...


type ClientFor = Callable[[int], Awaitable[EventsClient]]
type WantedIds = Callable[[int], Awaitable[list[int]]]
type ExistingIds = Callable[[Collection[int]], Awaitable[set[int]]]


def union_filters(consumers: Sequence[EventConsumer]) -> dict[str, list[str]]:
    """Merge the consumers' filter values per key, sorted."""
    merged: dict[str, set[str]] = {}
    for consumer in consumers:
        for key, values in consumer.filters.items():
            merged.setdefault(key, set()).update(values)
    return {key: sorted(values) for key, values in sorted(merged.items())}


def database_client_for(
    database: Database, auth: AuthRuntime, engine: EngineRuntime
) -> Callable[[int], Awaitable[EngineClient]]:
    """Build each environment's Engine client in a short session."""

    async def client_for(environment_id: int) -> EngineClient:
        async with database.session() as db:
            return await build_host_clients(db, auth, engine).client(system_pass(environment_id))

    return client_for


def database_wanted_ids(database: Database, clock: Clock, mode: Mode) -> WantedIds:
    """List environments to watch: open health jobs first, then (mode `all`) the rest by id."""

    async def wanted_ids(limit: int) -> list[int]:
        async with database.session() as db:
            ordered = await ScheduledJobRepository(db, clock).environments_with_open_jobs(
                HEALTH_SUBSYSTEM, limit=limit
            )
            if mode == "all" and len(ordered) < limit:
                seen = set(ordered)
                environments = EnvironmentRepository(db, clock)
                after = 0
                while len(ordered) < limit:
                    page = await environments.list_ids_page(limit=_PAGE, after_id=after)
                    if not page:
                        break
                    after = page[-1]
                    ordered.extend(i for i in page if i not in seen)
        return ordered[:limit]

    return wanted_ids


def database_existing_ids(database: Database, clock: Clock) -> ExistingIds:
    """Report which of the given ids still name an environment."""

    async def existing_ids(environment_ids: Collection[int]) -> set[int]:
        async with database.session() as db:
            return set(await EnvironmentRepository(db, clock).names(environment_ids))

    return existing_ids


class EngineEventWatchers:
    """Holds one events stream per wanted environment and hands each event to its consumers."""

    def __init__(
        self,
        *,
        clock: Clock,
        consumers: Sequence[EventConsumer],
        client_for: ClientFor,
        wanted_ids: WantedIds,
        existing_ids: ExistingIds | None = None,
        max_watched: int = DEFAULT_MAX_WATCHED,
        reconcile_every: float = 60.0,
        replay_seconds: int = REPLAY_SECONDS,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._clock = clock
        self._consumers = tuple(consumers)
        self._client_for = client_for
        self._wanted_ids = wanted_ids
        self._existing_ids = existing_ids
        self._seen: set[int] = set()
        self._max_watched = max_watched
        self._reconcile_every = reconcile_every
        self._replay_seconds = replay_seconds
        self._sleep = sleep
        self._filters = union_filters(self._consumers)
        self._backoff = BackoffPolicy(maximum=RECONNECT_MAXIMUM_SECONDS)
        self._tasks: dict[int, asyncio.Task[None]] = {}
        self._loop: asyncio.Task[None] | None = None
        self._gate = asyncio.Lock()
        self._closing = False
        self._capacity_logged = False
        self._failure_logs: dict[tuple[str, int], tuple[datetime, int]] = {}

    @classmethod
    def for_database(
        cls,
        *,
        database: Database,
        auth: AuthRuntime,
        engine: EngineRuntime,
        clock: Clock,
        consumers: Sequence[EventConsumer],
        mode: Mode,
        max_watched: int = DEFAULT_MAX_WATCHED,
        reconcile_every: float = 60.0,
    ) -> "EngineEventWatchers":
        """Watch the environments the database names, through the application's Engine clients."""
        return cls(
            clock=clock,
            consumers=consumers,
            client_for=database_client_for(database, auth, engine),
            wanted_ids=database_wanted_ids(database, clock, mode),
            existing_ids=database_existing_ids(database, clock),
            max_watched=max_watched,
            reconcile_every=reconcile_every,
        )

    async def start(self) -> None:
        """Watch the wanted environments now, then keep the set current."""
        if self._loop is not None or self._closing:
            return
        await self._reconcile_quietly()
        self._loop = asyncio.create_task(self._reconcile_forever(), name="engine-events-reconcile")

    async def reconcile(self) -> None:
        """Start a watcher for each wanted environment that has none and stop the rest."""
        async with self._gate:
            if self._closing:
                return
            found = await self._wanted_ids(self._max_watched + 1)
            wanted = found[: self._max_watched]
            over = len(found) > self._max_watched
            if over and not self._capacity_logged:
                logger.warning("engine_events_capacity", extra={"max_watched": self._max_watched})
            self._capacity_logged = over
            for environment_id in [e for e in self._tasks if e not in wanted]:
                await self._stop(environment_id)
            for environment_id in wanted:
                task = self._tasks.get(environment_id)
                if task is None or task.done():
                    self._seen.add(environment_id)
                    self._tasks[environment_id] = asyncio.create_task(
                        self._watch(environment_id), name=f"engine-events-{environment_id}"
                    )
            await self._announce_removed(set(wanted))

    async def _announce_removed(self, wanted: set[int]) -> None:
        unwatched = self._seen - wanted
        if not unwatched or self._existing_ids is None:
            return
        gone = unwatched - await self._existing_ids(unwatched)
        self._seen -= gone
        for environment_id in sorted(gone):
            for consumer in self._consumers:
                if isinstance(consumer, EnvironmentRemovalAware):
                    try:
                        consumer.environment_removed(environment_id)
                    except Exception as error:
                        self._consumer_failed(consumer, environment_id, error)
            for key in [k for k in self._failure_logs if k[1] == environment_id]:
                del self._failure_logs[key]

    async def aclose(self) -> None:
        """Stop the reconcile loop and every watcher, and wait for them to end."""
        self._closing = True
        tasks = list(self._tasks.values())
        if self._loop is not None:
            tasks.append(self._loop)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()
        self._loop = None

    async def _reconcile_forever(self) -> None:
        while True:
            await self._sleep(self._reconcile_every)
            await self._reconcile_quietly()

    async def _reconcile_quietly(self) -> None:
        try:
            await self.reconcile()
        except Exception as error:
            logger.error(
                "engine_events_reconcile_failed",
                extra={"error": type(error).__name__},
                exc_info=error,
            )

    async def _stop(self, environment_id: int) -> None:
        task = self._tasks.pop(environment_id)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    async def _watch(self, environment_id: int) -> None:
        failures = 0
        while True:
            began = self._clock()
            try:
                await self._stream(environment_id)
                return
            except Exception as error:
                logger.warning(
                    "engine_events_failed",
                    extra={"environment_id": environment_id, "error": type(error).__name__},
                    exc_info=error,
                )
            if (self._clock() - began).total_seconds() >= RESTART_RESET_AFTER_SECONDS:
                failures = 0
            delay = min(
                RESTART_INITIAL_SECONDS * 2 ** min(failures, _MAX_RESTART_EXPONENT),
                RESTART_MAXIMUM_SECONDS,
            )
            failures += 1
            await self._sleep(delay)

    async def _stream(self, environment_id: int) -> None:
        client = await self._client_for(environment_id)
        events = client.system.events(
            filters=self._filters, backoff=self._backoff, replay_seconds=self._replay_seconds
        )
        logger.info("engine_events_started", extra={"environment_id": environment_id})
        try:
            async with aclosing(events):
                await self._announce_started(environment_id)
                async for event in events:
                    await self._dispatch(environment_id, event)
        finally:
            self._announce_stopped(environment_id)
            logger.info("engine_events_stopped", extra={"environment_id": environment_id})

    async def _announce_started(self, environment_id: int) -> None:
        for consumer in self._consumers:
            try:
                await consumer.watcher_started(environment_id)
            except Exception as error:
                self._consumer_failed(consumer, environment_id, error)

    def _announce_stopped(self, environment_id: int) -> None:
        for consumer in self._consumers:
            try:
                consumer.watcher_stopped(environment_id)
            except Exception as error:
                self._consumer_failed(consumer, environment_id, error)

    async def _dispatch(self, environment_id: int, event: EngineEvent) -> None:
        for consumer in self._consumers:
            try:
                if consumer.wants(event):
                    await consumer.handle(environment_id, event)
            except Exception as error:
                self._consumer_failed(consumer, environment_id, error)

    def _consumer_failed(
        self, consumer: EventConsumer, environment_id: int, error: Exception
    ) -> None:
        name = type(consumer).__name__
        key = (name, environment_id)
        now = self._clock()
        held = self._failure_logs.get(key)
        if held is not None and (now - held[0]).total_seconds() < FAILURE_LOG_INTERVAL_SECONDS:
            self._failure_logs[key] = (held[0], held[1] + 1)
            return
        self._failure_logs[key] = (now, 0)
        logger.warning(
            "engine_event_consumer_failed",
            extra={
                "consumer": name,
                "error": type(error).__name__,
                "suppressed": 0 if held is None else held[1],
            },
            exc_info=error,
        )
