"""Turns Engine events that change a host's object lists into debounced snapshot refreshes."""

import asyncio
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Final, Protocol

from app.docker_engine.models import EngineEvent
from app.logging import get_logger

logger = get_logger(__name__)

QUIET_SECONDS: Final = 2.0
MAX_WAIT_SECONDS: Final = 15.0
MIN_GAP_SECONDS: Final = 15.0

_RELEVANT: Final[Mapping[str, frozenset[str]]] = {
    "container": frozenset(
        {"create", "destroy", "start", "die", "pause", "unpause", "health_status"}
    ),
    "image": frozenset({"pull", "delete", "tag", "untag", "load", "import"}),
    "network": frozenset({"create", "destroy"}),
    "volume": frozenset({"create", "destroy"}),
    "service": frozenset({"create", "remove"}),
    "node": frozenset({"create", "remove"}),
}
_HEALTH_PREFIX: Final = "health_status"


class PokeAfter(Protocol):
    def poke_after(self, environment_id: int, observed: float) -> None: ...


@dataclass(slots=True)
class _Burst:
    first: float | None = None
    last: float = 0.0
    last_poke: float | None = None
    task: asyncio.Task[None] | None = None


class SnapshotEventConsumer:
    """Pokes an environment's snapshot refresh once per burst of relevant events."""

    def __init__(
        self,
        pokes: PokeAfter,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._pokes = pokes
        self._monotonic = monotonic
        self._sleep = sleep
        self._bursts: dict[int, _Burst] = {}
        self._closed = False

    @property
    def filters(self) -> Mapping[str, frozenset[str]]:
        return {
            "type": frozenset(_RELEVANT),
            "event": frozenset().union(*_RELEVANT.values()),
        }

    def wants(self, event: EngineEvent) -> bool:
        actions = _RELEVANT.get(event.type)
        if actions is None:
            return False
        if event.type == "container" and event.action.startswith(_HEALTH_PREFIX):
            return True
        return event.action in actions

    async def handle(self, environment_id: int, event: EngineEvent) -> None:
        if self._closed or not self.wants(event):
            return
        now = self._monotonic()
        burst = self._bursts.setdefault(environment_id, _Burst())
        if burst.first is None:
            burst.first = now
        burst.last = now
        if burst.task is None or burst.task.done():
            burst.task = asyncio.get_running_loop().create_task(
                self._debounce(environment_id, burst)
            )

    async def watcher_started(self, environment_id: int) -> None:
        return None

    def watcher_stopped(self, environment_id: int) -> None:
        burst = self._bursts.pop(environment_id, None)
        if burst is not None and burst.task is not None:
            burst.task.cancel()

    async def aclose(self) -> None:
        """Cancel every pending timer and wait for them to end."""
        self._closed = True
        tasks = [b.task for b in self._bursts.values() if b.task is not None]
        self._bursts.clear()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _debounce(self, environment_id: int, burst: _Burst) -> None:
        while True:
            assert burst.first is not None
            due = min(burst.last + QUIET_SECONDS, burst.first + MAX_WAIT_SECONDS)
            if burst.last_poke is not None:
                due = max(due, burst.last_poke + MIN_GAP_SECONDS)
            delay = due - self._monotonic()
            if delay <= 0:
                break
            await self._sleep(delay)
        observed = burst.last
        burst.first = None
        burst.last_poke = self._monotonic()
        burst.task = None
        try:
            self._pokes.poke_after(environment_id, observed)
        except Exception:
            logger.warning(
                "snapshot_poke_failed",
                extra={"environment_id": environment_id},
                exc_info=True,
            )
