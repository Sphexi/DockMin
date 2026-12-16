"""Engine events consumer that runs a health rule sooner when a container turns unhealthy."""

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final

from app.auth.errors import ValidationFailed
from app.db.engine import Database
from app.db.repositories.automation_rule import AutomationRuleRepository
from app.db.repositories.clocked import Clock, parse_timestamp
from app.db.repositories.job_run import JobRunRepository
from app.db.repositories.scheduled_job import ScheduledJobRepository
from app.docker_engine.models import EngineEvent
from app.logging import get_logger
from app.scheduler.loop import Scheduler
from app.subsystems.container_health_checker import NAME, ContainerHealthChecker
from app.subsystems.selectors import ALL_KINDS, Selector, matches, parse_selector_text

logger = get_logger(__name__)

UNHEALTHY_ACTION: Final = "health_status: unhealthy"
JOB_LIST_SECONDS: Final = 1.0
QUEUE_SIZE: Final = 64
DROP_LOG_INTERVAL: Final = timedelta(seconds=60)
MIN_START_GAP: Final = timedelta(seconds=ContainerHealthChecker.min_interval_seconds)


@dataclass(frozen=True, slots=True)
class _OpenJob:
    id: int
    selector: Selector


class HealthEventConsumer:
    """Brings a health rule's next run forward when a container on its host turns unhealthy.

    The consumer writes nothing and acts as nobody: it only moves a job's own next fire to now,
    through the scheduler, which keeps every gate. A job moves only for an event about a
    container its selector names, and not within its minimum interval of its last start. A missed
    event costs at most one interval.
    """

    filters: Final = {"type": frozenset({"container"}), "event": frozenset({"health_status"})}

    def __init__(
        self,
        *,
        database: Database,
        scheduler: Scheduler,
        clock: Clock,
        debounce: float = 15.0,
    ) -> None:
        self._database = database
        self._scheduler = scheduler
        self._clock = clock
        self._debounce = debounce
        self._last_expedited: dict[int, datetime] = {}
        self._listed: dict[int, tuple[datetime, list[_OpenJob]]] = {}
        self._queues: dict[int, asyncio.Queue[EngineEvent]] = {}
        self._workers: dict[int, asyncio.Task[None]] = {}
        self._stopping: set[asyncio.Task[None]] = set()
        self._drop_logged: dict[int, datetime] = {}

    def wants(self, event: EngineEvent) -> bool:
        return event.type == "container" and event.action == UNHEALTHY_ACTION

    async def handle(self, environment_id: int, event: EngineEvent) -> None:
        queue = self._queues.get(environment_id)
        if queue is None:
            return
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:
            self._log_drop(environment_id)

    async def watcher_started(self, environment_id: int) -> None:
        await self._finish_stopping()
        self._queues[environment_id] = asyncio.Queue(QUEUE_SIZE)
        self._workers[environment_id] = asyncio.create_task(
            self._drain(environment_id, self._queues[environment_id]),
            name=f"health-events-{environment_id}",
        )

    def watcher_stopped(self, environment_id: int) -> None:
        self._listed.pop(environment_id, None)
        self._drop_logged.pop(environment_id, None)
        self._queues.pop(environment_id, None)
        worker = self._workers.pop(environment_id, None)
        if worker is not None:
            worker.cancel()
            self._stopping.add(worker)

    async def aclose(self) -> None:
        """Cancel every worker and wait for them to end."""
        for environment_id in list(self._workers):
            self.watcher_stopped(environment_id)
        await self._finish_stopping()

    async def _finish_stopping(self) -> None:
        pending = list(self._stopping)
        self._stopping.clear()
        await asyncio.gather(*pending, return_exceptions=True)

    async def _drain(self, environment_id: int, queue: asyncio.Queue[EngineEvent]) -> None:
        while True:
            await self._expedite(environment_id, await queue.get())

    def _log_drop(self, environment_id: int) -> None:
        now = self._clock()
        last = self._drop_logged.get(environment_id)
        if last is not None and now - last < DROP_LOG_INTERVAL:
            return
        self._drop_logged[environment_id] = now
        logger.warning("engine_events_health_queue_full", extra={"environment_id": environment_id})

    async def _expedite(self, environment_id: int, event: EngineEvent) -> None:
        now = self._clock()
        self._forget_stale(now)
        attributes = event.actor.attributes
        name = attributes.get("name", "")
        try:
            for job in await self._open_jobs(environment_id, now):
                if not matches(job.selector, name=name, labels=attributes):
                    continue
                last = self._last_expedited.get(job.id)
                if last is not None and (now - last).total_seconds() < self._debounce:
                    continue
                if await self._started_recently(job.id, now):
                    continue
                self._last_expedited[job.id] = now
                await self._scheduler.expedite(job.id)
        except Exception as error:
            logger.warning(
                "engine_events_health_expedite_failed",
                extra={"environment_id": environment_id, "error": type(error).__name__},
                exc_info=error,
            )

    def _forget_stale(self, now: datetime) -> None:
        self._last_expedited = {
            job_id: at
            for job_id, at in self._last_expedited.items()
            if (now - at).total_seconds() < self._debounce
        }

    async def _started_recently(self, job_id: int, now: datetime) -> bool:
        async with self._database.session() as db:
            latest = await JobRunRepository(db, self._clock).latest(job_id)
        return latest is not None and now - parse_timestamp(latest.started_at) < MIN_START_GAP

    async def _open_jobs(self, environment_id: int, now: datetime) -> list[_OpenJob]:
        held = self._listed.get(environment_id)
        if held is not None and (now - held[0]).total_seconds() < JOB_LIST_SECONDS:
            return held[1]
        found: list[_OpenJob] = []
        async with self._database.session() as db:
            jobs = ScheduledJobRepository(db, self._clock)
            rules = AutomationRuleRepository(db, self._clock)
            for job_id in await jobs.open_job_ids(NAME, environment_id):
                job = await jobs.get(job_id)
                rule = None if job is None or job.rule_id is None else await rules.get(job.rule_id)
                if rule is None:
                    continue
                try:
                    found.append(
                        _OpenJob(job_id, parse_selector_text(rule.target_selector, ALL_KINDS))
                    )
                except ValidationFailed:
                    continue
        self._listed[environment_id] = (now, found)
        return found
