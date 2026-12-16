"""Settles the recreates whose own call is over: at a start, and from then on every few minutes."""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import Final

from app.db.engine import Session
from app.db.repositories.clocked import Clock
from app.db.repositories.environment import EnvironmentRepository
from app.db.repositories.open_recreate import OpenRecreate, OpenRecreateRepository
from app.logging import get_logger
from app.services.container_recovery import hold_entries, log_unsettled
from app.services.container_recreate import ContainerRecreateService
from app.services.critical_sections import CriticalSections, ShuttingDown
from app.services.object_locks import ObjectLockRegistry

logger = get_logger(__name__)

MAX_CONCURRENT: Final = 8
RETRY_SECONDS: Final = 300.0

type Sleep = Callable[[float], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class RecreateHost:
    """What settling works with; the openers must use the database held when they are called."""

    clock: Clock
    locks: ObjectLockRegistry
    sections: CriticalSections
    session: Callable[[], AbstractAsyncContextManager[Session]]
    recreation: Callable[[], AbstractAsyncContextManager[ContainerRecreateService]]


async def settle_open_recreates(host: RecreateHost, *, sleep: Sleep = asyncio.sleep) -> None:
    """Settle every open recreate in the background, now and again every five minutes.

    Returns once the containers of each are locked, so nothing started afterwards can act on them
    before they are settled.
    """
    entries = await _open_entries(host)
    environments: dict[int, list[OpenRecreate]] = {}
    for entry in entries:
        environments.setdefault(entry.environment_id, []).append(entry)
    if entries:
        logger.warning("open_recreates_found", extra={"count": len(entries)})
    slots = asyncio.Semaphore(MAX_CONCURRENT)
    locked: list[asyncio.Event] = []
    for environment_id, found in environments.items():
        ready = asyncio.Event()
        locked.append(ready)
        task = asyncio.create_task(_settle_environment(host, found, ready, slots))
        host.sections.track(task, f"recovery of recreates in environment {environment_id}")
    for ready in locked:
        await ready.wait()
    _watch(host, sleep)


async def _open_entries(host: RecreateHost) -> list[OpenRecreate]:
    async with host.session() as db:
        return await OpenRecreateRepository(db, host.clock).list_open()


async def _settle_environment(
    host: RecreateHost,
    entries: Sequence[OpenRecreate],
    ready: asyncio.Event,
    slots: asyncio.Semaphore,
) -> None:
    """Settle the entries one after the other, as two of them may name the same container."""
    entry = entries[0]
    try:
        async with hold_entries(host.locks, entries):
            ready.set()
            async with slots, host.recreation() as recreation:
                for entry in entries:
                    try:
                        settlement = await recreation.settle_entry(entry)
                    except ShuttingDown:
                        raise
                    except Exception as error:
                        log_unsettled(entry, error)
                        continue
                    if settlement is not None and settlement.finding == "host_unanswered":
                        return
    except ShuttingDown:
        return
    except Exception as error:
        log_unsettled(entry, error)
    finally:
        ready.set()


def _watch(host: RecreateHost, sleep: Sleep) -> None:
    idle = True

    async def passes() -> None:
        nonlocal idle
        while not host.sections.closing:
            await sleep(RETRY_SECONDS)
            idle = False
            try:
                await retry_open_recreates(host)
            except Exception as error:
                logger.error(
                    "open_recreates_pass_failed",
                    extra={"error": type(error).__name__},
                    exc_info=error,
                )
            idle = True

    def stop() -> None:
        if idle:
            task.cancel()

    task = asyncio.create_task(passes(), name="open-recreates")
    host.sections.track(task, "watch for open recreates", stop)


async def retry_open_recreates(host: RecreateHost) -> None:
    """Settle what is still open in the environments that were reachable when last looked at."""
    environments = dict.fromkeys(entry.environment_id for entry in await _open_entries(host))
    for environment_id in environments:
        async with host.session() as db:
            found = await EnvironmentRepository(db, host.clock).get(environment_id)
        if found is None or found.status != "reachable":
            continue
        async with host.recreation() as recreation:
            await recreation.settle_left_open(environment_id)
