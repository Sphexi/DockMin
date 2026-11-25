"""The health of every container on a host, read through the Engine's health filter."""

import asyncio
from typing import Any, Final

from app.docker_engine.client import EngineClient

HEALTH_BADGES: Final[tuple[str, ...]] = ("unhealthy", "starting", "healthy")


async def read_health(client: EngineClient) -> dict[str, str]:
    """Map each container id with a health check to its health status.

    Raises the first EngineError of the reads; a container without a health check is absent.
    """
    outcomes: list[Any] = await asyncio.gather(
        *(
            client.containers.list_ids(all=True, filters={"health": [kind]})
            for kind in HEALTH_BADGES
        ),
        return_exceptions=True,
    )
    for outcome in outcomes:
        if isinstance(outcome, BaseException):
            raise outcome
    return {
        container_id: kind
        for kind, ids in zip(HEALTH_BADGES, outcomes, strict=True)
        for container_id in ids
    }
