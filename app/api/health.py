"""Unauthenticated liveness and readiness endpoints."""

import asyncio
import os
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Literal

from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.api.openapi_metadata import ApiRouter, Role, operation
from app.config import Settings
from app.db import Database
from app.db.repositories.readiness import schema_is_readable
from app.logging import get_logger
from app.runtime import runtime_of

ReadinessCheck = Callable[[], Awaitable[bool]]

router = ApiRouter(prefix="/api", tags=["health"])
logger = get_logger(__name__)


class ReadinessModel(BaseModel):
    """The readiness answer: the overall status and the status of each check."""

    status: Literal["ready", "not_ready"] = Field(
        description="`ready` when every check is up, `not_ready` when a check is down."
    )
    checks: dict[str, Literal["up", "down"]] = Field(
        description="`up` or `down` for `data_dir` and, once the database has opened at start, "
        "`database`. A check that raises is reported `down`."
    )


def data_dir_check(settings: Settings) -> ReadinessCheck:
    """Build a check that the data directory exists and is writable."""

    def probe(path: Path) -> bool:
        return path.is_dir() and os.access(path, os.W_OK)

    async def check() -> bool:
        return await asyncio.to_thread(probe, settings.data_dir)

    return check


def database_check(database: Database) -> ReadinessCheck:
    """Build a check that a fresh connection opens and answers a query."""

    async def check() -> bool:
        async with database.session() as session:
            return await schema_is_readable(session)

    return check


async def _run(name: str, check: ReadinessCheck) -> bool:
    try:
        return await check()
    except Exception:
        # A failing check must report "down", never take the endpoint with it.
        logger.exception("readiness_check_failed", extra={"check": name})
        return False


@router.get(
    "/health",
    **operation(
        Role.NONE,
        "Report liveness",
        'Answer 200 `{"status": "ok"}` while the process serves requests. Not rate-limited and '
        "not counted toward the concurrency limit; answered before the first administrator exists.",
    ),
)
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get(
    "/ready",
    **operation(
        Role.NONE,
        "Report readiness",
        "Answer with the status of each check: 200 when every check is up, 503 when any is down. "
        "Not rate-limited; counted toward the concurrency limit; answered before the first "
        "administrator exists.",
    ),
    responses={
        200: {"model": ReadinessModel, "description": "Every check is up."},
        503: {"model": ReadinessModel, "description": "A check is down."},
    },
)
async def ready(request: Request) -> JSONResponse:
    checks = runtime_of(request).readiness_checks
    names = list(checks)
    outcomes = await asyncio.gather(*(_run(name, checks[name]) for name in names))
    results = {name: "up" if ok else "down" for name, ok in zip(names, outcomes, strict=True)}
    all_up = all(outcomes)
    return JSONResponse(
        {"status": "ready" if all_up else "not_ready", "checks": results},
        status_code=200 if all_up else 503,
    )
