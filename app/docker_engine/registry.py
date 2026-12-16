"""One long-lived Engine client per environment, replaced when its connection changes."""

import asyncio
import inspect
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Final

from app.docker_engine.client import EngineClient
from app.docker_engine.errors import EnvironmentUnreachable
from app.docker_engine.transport import ConnectionSettings, TransportBundle, create_transport
from app.logging import get_logger

FAILURE_MEMORY_SECONDS: Final = 5.0
# An attempt replaced by another is followed once, so callers cannot replace each other forever.
ATTEMPTS_JOINED: Final = 2

_log = get_logger(__name__)


@dataclass(slots=True)
class _Entry:
    fingerprint: str
    settings: ConnectionSettings
    client: EngineClient


@dataclass(slots=True)
class _Attempt:
    """A connection being made, or one that found the host unreachable a moment ago."""

    fingerprint: str
    settings: ConnectionSettings
    task: asyncio.Task[EngineClient]
    failed_at: float | None = None
    replaced: bool = False


class EngineClientRegistry:
    """Hands out one negotiated EngineClient per environment id.

    Callers that need a client at the same time share one connection attempt and its outcome. An
    unreachable host is not tried again for FAILURE_MEMORY_SECONDS.
    """

    def __init__(
        self,
        bundle_factory: Callable[[ConnectionSettings], TransportBundle] = create_transport,
        *,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._bundle_factory = bundle_factory
        self._monotonic = monotonic
        self._entries: dict[int, _Entry] = {}
        self._attempts: dict[int, _Attempt] = {}
        self._locks: dict[int, asyncio.Lock] = {}

    async def get(
        self, environment_id: int, settings: ConnectionSettings, fingerprint: str
    ) -> EngineClient:
        """Return the live client, replacing it when the fingerprint or the settings changed.

        The fingerprint must cover the endpoint as well as the TLS material: `settings` is also
        compared, but its equality ignores the PEM text, so the fingerprint is the only thing that
        notices a changed certificate. Negotiation runs before a new client is returned and raises
        VersionUnsupported from here; a client that fails to negotiate is closed and not cached.
        """
        for _ in range(ATTEMPTS_JOINED):
            async with self._lock_for(environment_id):
                entry = self._live(environment_id, fingerprint)
                if entry is not None and entry.settings == settings:
                    return entry.client
                attempt = self._current_attempt(environment_id, fingerprint)
                if attempt is None or attempt.settings != settings:
                    attempt = await self._start(environment_id, fingerprint, settings)
            client = await self._outcome(environment_id, attempt)
            if client is not None:
                return client
        raise _ended(environment_id)

    async def client_for(
        self,
        environment_id: int,
        fingerprint: str,
        settings_factory: Callable[[], ConnectionSettings | Awaitable[ConnectionSettings]],
    ) -> EngineClient:
        """Return the live client for a matching fingerprint without building any settings.

        `settings_factory` runs only on a miss, so a hit never decrypts the client key. The
        fingerprint is the only comparison here and must cover the endpoint and the TLS material
        as they are stored. A factory that raises leaves the existing entry untouched.
        """
        entry = self._live(environment_id, fingerprint)
        if entry is not None:
            return entry.client
        for _ in range(ATTEMPTS_JOINED):
            async with self._lock_for(environment_id):
                entry = self._live(environment_id, fingerprint)
                if entry is not None:
                    return entry.client
                attempt = self._current_attempt(environment_id, fingerprint)
                if attempt is None:
                    # Built by the caller, whose database session may end before the attempt does.
                    built = settings_factory()
                    settings = await built if inspect.isawaitable(built) else built
                    attempt = await self._start(environment_id, fingerprint, settings)
            client = await self._outcome(environment_id, attempt)
            if client is not None:
                return client
        raise _ended(environment_id)

    def _live(self, environment_id: int, fingerprint: str) -> _Entry | None:
        entry = self._entries.get(environment_id)
        if entry is None or entry.fingerprint != fingerprint or entry.client.closed:
            return None
        return entry

    def _current_attempt(self, environment_id: int, fingerprint: str) -> _Attempt | None:
        attempt = self._attempts.get(environment_id)
        if attempt is None or attempt.fingerprint != fingerprint:
            return None
        if attempt.failed_at is None:
            return None if attempt.task.done() else attempt
        recent = self._monotonic() - attempt.failed_at < FAILURE_MEMORY_SECONDS
        return attempt if recent else None

    async def _start(
        self, environment_id: int, fingerprint: str, settings: ConnectionSettings
    ) -> _Attempt:
        await self._abandon(environment_id, replaced=True)
        attempt = _Attempt(
            fingerprint,
            settings,
            asyncio.create_task(self._install(environment_id, fingerprint, settings)),
        )
        self._attempts[environment_id] = attempt

        def settle(task: asyncio.Task[EngineClient]) -> None:
            if task.cancelled():
                return
            # Reading the exception also marks it as seen when every caller has gone.
            if isinstance(task.exception(), EnvironmentUnreachable):
                attempt.failed_at = self._monotonic()
            elif self._attempts.get(environment_id) is attempt:
                del self._attempts[environment_id]

        attempt.task.add_done_callback(settle)
        return attempt

    async def _outcome(self, environment_id: int, attempt: _Attempt) -> EngineClient | None:
        """Return the attempt's client, or None when it was replaced and may be joined anew."""
        # wait() leaves the shared attempt running when this caller is cancelled.
        await asyncio.wait({attempt.task})
        if not attempt.task.cancelled():
            return attempt.task.result()
        if attempt.replaced:
            return None
        raise _ended(environment_id)

    async def _abandon(self, environment_id: int, *, replaced: bool = False) -> None:
        attempt = self._attempts.pop(environment_id, None)
        if attempt is not None and not attempt.task.done():
            attempt.replaced = replaced
            attempt.task.cancel()
            await asyncio.wait({attempt.task})

    async def _install(
        self, environment_id: int, fingerprint: str, settings: ConnectionSettings
    ) -> EngineClient:
        client = EngineClient(environment_id, self._bundle_factory(settings), settings)
        try:
            await client.negotiate()
        except BaseException:
            await client.aclose()
            raise

        previous = self._entries.get(environment_id)
        self._entries[environment_id] = _Entry(fingerprint, settings, client)
        if previous is not None:
            _log.info("engine client replaced", extra={"environment_id": environment_id})
            await previous.client.aclose()
        return client

    async def host_answered(self, environment_id: int) -> None:
        """Forget a failed attempt and start a running one over, after a test reached the host."""
        await self._abandon(environment_id, replaced=True)

    async def invalidate(self, environment_id: int) -> None:
        """Close and forget an environment's client, if it has one."""
        async with self._lock_for(environment_id):
            await self._abandon(environment_id)
            entry = self._entries.pop(environment_id, None)
            if entry is not None:
                await entry.client.aclose()

    async def aclose(self) -> None:
        """Close every client; call once at shutdown."""
        for environment_id in {*self._entries, *self._attempts}:
            await self.invalidate(environment_id)
        # Shutdown only: dropping a lock while a caller waits on it would let two callers race.
        self._locks.clear()

    def _lock_for(self, environment_id: int) -> asyncio.Lock:
        return self._locks.setdefault(environment_id, asyncio.Lock())


def _ended(environment_id: int) -> EnvironmentUnreachable:
    return EnvironmentUnreachable(environment_id, "the connection was changed or closed")
