"""Settles the recreates whose own call is over: at a start, and from then on every few minutes."""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from typing import Final

from fastapi import FastAPI

from app.db.repositories.environment import EnvironmentRepository
from app.db.repositories.open_recreate import OpenRecreate, OpenRecreateRepository
from app.logging import get_logger
from app.services.assembly import app_container_services
from app.services.container_recovery import hold_entries, log_unsettled
from app.services.critical_sections import ShuttingDown
from app.services.engine_setup import EngineRuntime

logger = get_logger(__name__)

MAX_CONCURRENT: Final = 8
RETRY_SECONDS: Final = 300.0

type Sleep = Callable[[float], Awaitable[None]]


async def settle_open_recreates(app: FastAPI, *, sleep: Sleep = asyncio.sleep) -> None:
    """Settle every open recreate in the background, now and again every five minutes.

    Returns once the containers of each are locked, so nothing started afterwards can act on them
    before they are settled.
    """
    engine: EngineRuntime = app.state.engine
    entries = await _open_entries(app)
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
        task = asyncio.create_task(_settle_environment(app, found, ready, slots))
        engine.sections.track(task, f"recovery of recreates in environment {environment_id}")
    for ready in locked:
        await ready.wait()
    _watch(app, engine, sleep)


async def _open_entries(app: FastAPI) -> list[OpenRecreate]:
    async with app.state.database.session() as db:
        return await OpenRecreateRepository(db, app.state.auth.clock).list_open()


async def _settle_environment(
    app: FastAPI, entries: Sequence[OpenRecreate], ready: asyncio.Event, slots: asyncio.Semaphore
) -> None:
    """Settle the entries one after the other, as two of them may name the same container."""
    engine: EngineRuntime = app.state.engine
    entry = entries[0]
    try:
        async with hold_entries(engine.locks, entries):
            ready.set()
            async with slots, app_container_services(app) as services:
                for entry in entries:
                    try:
                        settlement = await services.recreation.settle_entry(entry)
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


def _watch(app: FastAPI, engine: EngineRuntime, sleep: Sleep) -> None:
    idle = True

    async def passes() -> None:
        nonlocal idle
        while not engine.sections.closing:
            await sleep(RETRY_SECONDS)
            idle = False
            try:
                await retry_open_recreates(app)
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
    engine.sections.track(task, "watch for open recreates", stop)


async def retry_open_recreates(app: FastAPI) -> None:
    """Settle what is still open in the environments that were reachable when last looked at."""
    environments = dict.fromkeys(entry.environment_id for entry in await _open_entries(app))
    for environment_id in environments:
        async with app.state.database.session() as db:
            found = await EnvironmentRepository(db, app.state.auth.clock).get(environment_id)
        if found is None or found.status != "reachable":
            continue
        async with app_container_services(app) as services:
            await services.recreation.settle_left_open(environment_id)
