"""Image update availability: compare the local digest of a bound reference with the registry's."""

import asyncio
import re
from collections.abc import Awaitable, Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from functools import partial
from typing import Final, Literal

from app.auth.errors import Category, PermissionDenied, ProductError, ValidationFailed
from app.auth.principal import Principal
from app.db.engine import retry_busy
from app.db.repositories.clocked import Clock, format_timestamp, utc_now
from app.db.repositories.image_binding import ImageBindingRepository, StoredBinding
from app.db.repositories.image_update_status import (
    ImageUpdateStatusRepository,
    StoredUpdateStatus,
)
from app.logging import get_logger
from app.registry_client.manifests import ManifestCheckFailed, ManifestCheckKind, ManifestClient
from app.registry_client.probe import RegistryLogin, RegistryTarget
from app.registry_client.references import (
    ImageReference,
    ReferenceInvalid,
    digests_for,
    parse_reference,
)
from app.registry_client.reuse import CallReuse, SetReuse
from app.services.authorisation import Authoriser
from app.services.environment_pass import EnvironmentPass
from app.services.image_bindings import bare_image_id, canonical_keys, public_target
from app.services.image_listing import read_images
from app.services.object_inspector import HostClients
from app.services.registry_resolution import CredentialSetUnavailable, RegistryCredentialResolver

logger = get_logger(__name__)

MAX_CHECK_REFERENCES: Final = 25
MAX_CONCURRENT_CHECKS: Final = 4
MAX_REQUESTS_PER_USER: Final = 2
SLOT_WAIT_SECONDS: Final = 10.0
BUSY_REASON: Final = "busy"
CACHE_TTL: Final = timedelta(seconds=30)
STATUS_RETENTION: Final = timedelta(days=30)
MAX_CACHED_RESULTS: Final = 2048
IMAGE_ID_REASON: Final = "image_id_reference"
INVALID_REASON: Final = "invalid_reference"
AUTHENTICATION_REQUIRED: Final = "authentication_required"
_NOT_STORED: Final = frozenset({BUSY_REASON, INVALID_REASON, IMAGE_ID_REASON})
_CALLER_SCOPED: Final = frozenset({"credential_not_available", "credential_mismatch"})
_IMAGE_ID_REFERENCE: Final = re.compile(r"(?:sha256:)?[0-9a-f]{12,64}")
_DEPLOYED_DIGEST: Final = re.compile(r"sha256:[0-9a-f]{64}")

type UpdateStateName = Literal["up_to_date", "update_available", "unknown", "pinned", "not_bound"]
type _Key = tuple[int, str, int | None, tuple[str, ...]]


class TooManyUpdateChecks(ProductError):
    """The user already has the most update checks running that one user may."""

    category = Category.LIMITED

    def __init__(self) -> None:
        super().__init__("You have update checks running. Wait for them to finish.")


@dataclass(frozen=True, slots=True)
class UpdateStatus:
    """Whether a reference has an update on its registry.

    `reference` is the canonical key and `display` the form people write. `reason` explains an
    unknown: no_local_digest, no_digest, credential_not_available, credential_mismatch,
    invalid_reference, image_id_reference (the text names an image id, not a registry
    reference), busy (not checked: no check slot came free in time), authentication_required
    (the registry refused an anonymous check), or a registry failure (dns, tcp, tls,
    certificate, authentication, not_found, rate_limited, protocol, timeout). `local_image_id`
    is the bare 64-hex id of the local image carrying the tag, None when no image does, and for
    a reference checked against a deployed digest. `anonymous_fallback` is true when the
    reference's bound set is gone and the check ran anonymously instead; `missing_reason` then
    says whether the set was deleted or the registry address changed.
    """

    reference: str
    display: str
    state: UpdateStateName
    reason: str | None
    local_digest: str | None
    remote_digest: str | None
    checked_at: datetime
    local_image_id: str | None = None
    anonymous_fallback: bool = False
    missing_reason: str | None = None


@dataclass(frozen=True, slots=True)
class _LocalImage:
    image_id: str | None
    digests: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _Verdict:
    state: Literal["up_to_date", "update_available", "unknown"]
    reason: str | None
    remote_digest: str | None


type _Waiter = tuple[asyncio.Future[None], int | None]


class _Slots:
    """A fixed number of slots; each queue serves its owners in turn, and each owner in order.

    Users go first, and scheduled checks never hold every slot; when they hold none, a waiting one
    takes the next free slot.
    """

    def __init__(self, total: int) -> None:
        self._total = total
        self._scheduled_limit = max(1, total - 1)
        self._held = {False: 0, True: 0}
        self._waiting: dict[bool, list[_Waiter]] = {False: [], True: []}
        self._grants = 0
        self._last_grant: dict[int | None, int] = {}

    async def acquire(self, *, scheduled: bool, owner_id: int | None = None) -> None:
        turn: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._waiting[scheduled].append((turn, owner_id))
        self._grant()
        try:
            await turn
        except asyncio.CancelledError:
            if not turn.cancelled():
                self.release(scheduled=scheduled)
            raise

    def release(self, *, scheduled: bool) -> None:
        self._held[scheduled] -= 1
        self._grant()

    def _grant(self) -> None:
        while sum(self._held.values()) < self._total:
            scheduled = self._next()
            if scheduled is None:
                return
            self._held[scheduled] += 1
            queue = self._waiting[scheduled]
            chosen = min(queue, key=lambda waiter: self._last_grant.get(waiter[1], 0))
            queue.remove(chosen)
            self._grants += 1
            self._last_grant[chosen[1]] = self._grants
            chosen[0].set_result(None)

    def _next(self) -> bool | None:
        for queue in self._waiting.values():
            queue[:] = [waiter for waiter in queue if not waiter[0].done()]
        if not any(self._waiting.values()) and not any(self._held.values()):
            self._last_grant.clear()
        users, runs = bool(self._waiting[False]), bool(self._waiting[True])
        held = self._held[True]
        runs_turn = not users or (held == 0 and self._total > 1)
        if runs and runs_turn and held < self._scheduled_limit:
            return True
        return False if users else None


@dataclass(slots=True, eq=False)
class _Flight:
    task: asyncio.Future[_Verdict]
    started: asyncio.Event
    waiters: int = 0


class UpdateCheckState:
    """Process-wide state of update checks: the concurrency cap, the cache and single flight.

    Results are held in memory only, every one for the same short time. A user's check that finds
    no free slot within ten seconds is unknown with reason busy and is not kept; a scheduled one
    waits until its caller gives up.
    """

    def __init__(
        self,
        clock: Clock = utc_now,
        *,
        concurrency: int = MAX_CONCURRENT_CHECKS,
        per_user: int = MAX_REQUESTS_PER_USER,
        ttl: timedelta = CACHE_TTL,
        slot_wait: float = SLOT_WAIT_SECONDS,
    ) -> None:
        self._clock = clock
        self._slots = _Slots(concurrency)
        self._slot_wait = slot_wait
        self._per_user = per_user
        self._ttl = ttl
        self._cache: dict[_Key, tuple[datetime, _Verdict]] = {}
        self._inflight: dict[tuple[_Key, bool], _Flight] = {}
        self._requests: dict[int, int] = {}

    @contextmanager
    def request(self, user_id: int | None) -> Iterator[None]:
        """Count one check request against the user for the block; TooManyUpdateChecks past two."""
        if user_id is None:
            yield
            return
        if self._requests.get(user_id, 0) >= self._per_user:
            raise TooManyUpdateChecks()
        self._requests[user_id] = self._requests.get(user_id, 0) + 1
        try:
            yield
        finally:
            remaining = self._requests[user_id] - 1
            if remaining:
                self._requests[user_id] = remaining
            else:
                del self._requests[user_id]

    async def verdict(
        self,
        key: _Key,
        work: Callable[[], Awaitable[_Verdict]],
        *,
        scheduled: bool = False,
        owner_id: int | None = None,
    ) -> _Verdict:
        """Return the cached answer for the key, or run `work` once however many ask at once.

        A check nobody waits for any more leaves the queue; one already running finishes.
        """
        cached = self._cached(key)
        if cached is not None:
            return cached
        flight = self._joinable(key, scheduled)
        if flight is None:
            flight = self._launch(key, work, scheduled, owner_id)
        flight.waiters += 1
        try:
            return await asyncio.shield(flight.task)
        finally:
            flight.waiters -= 1
            if not flight.waiters and not flight.started.is_set() and not flight.task.done():
                self._forget((key, scheduled), flight)
                flight.task.cancel()

    async def aclose(self) -> None:
        """Cancel the checks still running; none survives."""
        pending = [f.task for f in self._inflight.values() if not f.task.done()]
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.wait(pending, timeout=5.0)
        self._cache.clear()

    def _cached(self, key: _Key) -> _Verdict | None:
        cached = self._cache.get(key)
        return cached[1] if cached is not None and cached[0] > self._clock() else None

    def _joinable(self, key: _Key, scheduled: bool) -> _Flight | None:
        """Return a check of the same question that waits under the same limit or has started."""
        own = self._inflight.get((key, scheduled))
        if own is not None:
            return own
        other = self._inflight.get((key, not scheduled))
        return other if other is not None and other.started.is_set() else None

    def _launch(
        self,
        key: _Key,
        work: Callable[[], Awaitable[_Verdict]],
        scheduled: bool,
        owner_id: int | None,
    ) -> _Flight:
        started = asyncio.Event()
        task = asyncio.ensure_future(self._gated(key, work, scheduled, owner_id, started))
        flight = _Flight(task, started)
        self._inflight[(key, scheduled)] = flight
        task.add_done_callback(lambda _: self._finished((key, scheduled), flight))
        return flight

    async def _gated(
        self,
        key: _Key,
        work: Callable[[], Awaitable[_Verdict]],
        scheduled: bool,
        owner_id: int | None,
        started: asyncio.Event,
    ) -> _Verdict:
        try:
            async with asyncio.timeout(None if scheduled else self._slot_wait):
                await self._slots.acquire(scheduled=scheduled, owner_id=owner_id)
        except TimeoutError:
            return _Verdict("unknown", BUSY_REASON, None)
        started.set()
        try:
            cached = self._cached(key)
            if cached is not None:
                return cached
            outcome = await work()
        finally:
            self._slots.release(scheduled=scheduled)
        now = self._clock()
        if len(self._cache) >= MAX_CACHED_RESULTS:
            self._cache = {k: v for k, v in self._cache.items() if v[0] > now}
        if len(self._cache) >= MAX_CACHED_RESULTS:
            self._cache.pop(next(iter(self._cache)))
        self._cache[key] = (now + self._ttl, outcome)
        return outcome

    def _finished(self, slot: tuple[_Key, bool], flight: _Flight) -> None:
        self._forget(slot, flight)
        if not flight.task.cancelled():
            flight.task.exception()

    def _forget(self, slot: tuple[_Key, bool], flight: _Flight) -> None:
        if self._inflight.get(slot) is flight:
            del self._inflight[slot]


class ImageUpdateService:
    """Reports whether bound references have newer images on their registry, and stores the result.

    It changes nothing on the host. The check runs from this server, so a registry reachable only
    from the Docker host reads as unknown. A bound reference is checked with its set; any other,
    including one whose set was deleted, is checked anonymously at its own registry.
    """

    def __init__(
        self,
        *,
        bindings: ImageBindingRepository,
        resolver: RegistryCredentialResolver,
        hosts: HostClients,
        authoriser: Authoriser,
        manifests: ManifestClient,
        state: UpdateCheckState,
        clock: Clock = utc_now,
        statuses: ImageUpdateStatusRepository | None = None,
    ) -> None:
        self._bindings = bindings
        self._resolver = resolver
        self._hosts = hosts
        self._authoriser = authoriser
        self._manifests = manifests
        self._state = state
        self._clock = clock
        self._statuses = statuses

    async def check(
        self,
        principal: Principal | None,
        environment_id: int,
        references: Sequence[str],
        *,
        authorise_set: Callable[[int], Awaitable[None]] | None = None,
        deployed: Mapping[str, str] | None = None,
        owner_id: int | None = None,
    ) -> tuple[UpdateStatus, ...]:
        """Check up to 25 references of an environment, in the order given.

        None for the principal is the scheduler, which has no user to rate-limit and waits for a
        check slot until the caller cancels, in turn with the checks for other `owner_id`s; a
        user's check waits ten seconds. A standard
        user needs the environment, and uses only a bound set they hold a grant on. Raises
        ValidationFailed, TooManyUpdateChecks, EnvironmentUnavailable and ImageListTooLarge;
        every failure of one reference is that reference's unknown, never up to date. Results
        are stored afterwards; a failed write is logged and never fails the check.

        `authorise_set` is the scheduler's stand-in for a user's grant: it is called with the
        bound set before the set is used, and a refusal makes that reference unknown with
        `credential_not_available`. A result that depends on who asked is not stored.

        `deployed` maps a reference, as written in `references`, to the digest a Swarm service
        runs. Such a reference is compared with that digest alone: the host's images are not
        read for it (not at all when every reference is deployed), `local_digest` is the
        deployed digest, and the result is not stored, because it describes a service and not
        the host's image. One call must not carry a reference under two deployed digests.
        """
        if principal is not None:
            checked = await self._authoriser.require_environment(principal, environment_id)
        elif isinstance(environment_id, EnvironmentPass):
            checked = environment_id
        else:
            raise TypeError("a check for no user needs an environment pass")
        distinct = list(dict.fromkeys(references))
        if not distinct or len(distinct) > MAX_CHECK_REFERENCES:
            raise ValidationFailed(
                {"references": f"Check between 1 and {MAX_CHECK_REFERENCES} references at once."}
            )
        running = deployed or {}
        with self._state.request(None if principal is None else principal.user_id):
            parsed = [_parse(text) for text in distinct]
            valid = [p for p in parsed if isinstance(p, ImageReference)]
            reads_host = any(
                isinstance(p, ImageReference) and text not in running
                for text, p in zip(distinct, parsed, strict=True)
            )
            local = await self._local_images(checked) if reads_host else {}
            stored = await self._bindings.for_references(environment_id, [r.key for r in valid])
            scoped: set[str] = set()
            reuse = CallReuse()
            checks = [
                asyncio.ensure_future(
                    self._status(
                        principal,
                        environment_id,
                        p,
                        stored,
                        local,
                        authorise_set,
                        scoped if text not in running else set(),
                        reuse,
                        running.get(text),
                        owner_id,
                    )
                )
                for text, p in zip(distinct, parsed, strict=True)
            ]
            try:
                statuses = await asyncio.gather(*checks)
            finally:
                for unfinished in checks:
                    unfinished.cancel()
                reuse.close()
        counts = {name: sum(1 for s in statuses if s.state == name) for name in _STATE_NAMES}
        logger.info("image_update_checked", extra={"environment_id": environment_id, **counts})
        hosted = [s for text, s in zip(distinct, statuses, strict=True) if text not in running]
        if principal is not None:
            scoped.update(s.reference for s in hosted if s.reason in _CALLER_SCOPED)
        await self._store(environment_id, hosted, scoped)
        return tuple(statuses)

    async def _local_images(self, environment_id: EnvironmentPass) -> dict[str, _LocalImage]:
        images = await read_images(await self._hosts.client(environment_id))
        local: dict[str, _LocalImage] = {}
        for image in images:
            for key in canonical_keys(image.repo_tags):
                local.setdefault(
                    key,
                    _LocalImage(
                        bare_image_id(image.id),
                        digests_for(image.repo_digests, parse_reference(key).repository),
                    ),
                )
        return local

    async def _store(
        self, environment_id: int, statuses: Sequence[UpdateStatus], scoped: set[str]
    ) -> None:
        if self._statuses is None:
            return
        rows: dict[str, StoredUpdateStatus] = {}
        for status in statuses:
            if status.reason not in _NOT_STORED and status.reference not in scoped:
                rows.setdefault(
                    status.reference,
                    StoredUpdateStatus(
                        reference=status.reference,
                        state=status.state,
                        reason=status.reason,
                        local_digest=status.local_digest,
                        remote_digest=status.remote_digest,
                        checked_at=format_timestamp(status.checked_at),
                    ),
                )
        if not rows:
            return
        repository = self._statuses
        prune_before = format_timestamp(self._clock() - STATUS_RETENTION)
        try:
            await retry_busy(
                partial(
                    repository.upsert,
                    environment_id,
                    list(rows.values()),
                    prune_before=prune_before,
                )
            )
        except Exception as error:
            logger.warning(
                "image_update_status_write_failed",
                extra={"error": type(error).__name__},
                exc_info=error,
            )

    async def _status(
        self,
        principal: Principal | None,
        environment_id: int,
        parsed: ImageReference | str,
        stored: dict[str, StoredBinding],
        local: dict[str, _LocalImage],
        authorise_set: Callable[[int], Awaitable[None]] | None,
        scoped: set[str],
        reuse: CallReuse,
        deployed: str | None = None,
        owner_id: int | None = None,
    ) -> UpdateStatus:
        now = self._clock()
        if isinstance(parsed, str):
            reason = IMAGE_ID_REASON if is_image_id_reference(parsed) else INVALID_REASON
            return UpdateStatus(parsed, parsed, "unknown", reason, None, None, now)
        reference = parsed
        image = None if deployed is not None else local.get(reference.key)
        digests: tuple[str, ...]
        if deployed is not None:
            digests = (deployed,) if _DEPLOYED_DIGEST.fullmatch(deployed) else ()
        else:
            digests = image.digests if image else ()

        def made(
            state: UpdateStateName,
            reason: str | None = None,
            remote: str | None = None,
        ) -> UpdateStatus:
            return UpdateStatus(
                reference.key,
                reference.familiar,
                state,
                reason,
                digests[0] if digests else None,
                remote,
                now,
                image.image_id if image else None,
            )

        if reference.pinned:
            return made("pinned")
        if not digests:
            return made("unknown", "no_local_digest")
        binding = stored.get(reference.key)
        fallback = binding is not None and binding.state == "credential_missing"
        target: RegistryTarget
        login: RegistryLogin | None
        set_id = binding.registry_credential_id if binding is not None else None
        if binding is not None and set_id is not None:
            if binding.credential_url != reference.registry_address:
                return made("unknown", "credential_mismatch")
            if authorise_set is not None:
                try:
                    await authorise_set(set_id)
                except (CredentialSetUnavailable, PermissionDenied):
                    scoped.add(reference.key)
                    return made("unknown", "credential_not_available")
            try:
                resolved = await self._resolver.resolve_login(
                    set_id,
                    environment_id=environment_id,
                    principal=principal,
                    registry_address=reference.registry_address,
                )
            except CredentialSetUnavailable as error:
                mismatch = error.reason == "credential_mismatch"
                return made(
                    "unknown", "credential_mismatch" if mismatch else "credential_not_available"
                )
            target, login = resolved.target, resolved.login
        else:
            entry = await self._bindings.has_granted_set_at(
                environment_id, reference.registry_address
            )
            target, login = public_target(reference.registry_address, public_only=not entry), None
        key: _Key = (environment_id, reference.key, set_id, tuple(sorted(digests)))
        verdict = await self._state.verdict(
            key,
            partial(self._compare, target, reference, login, digests, reuse.for_set(set_id)),
            scheduled=principal is None,
            owner_id=owner_id,
        )
        refusal = verdict.reason
        if set_id is None and refusal == ManifestCheckKind.AUTHENTICATION.value:
            refusal = AUTHENTICATION_REQUIRED
        return replace(
            made(verdict.state, refusal, verdict.remote_digest),
            anonymous_fallback=fallback,
            missing_reason=binding.missing_reason if fallback and binding is not None else None,
        )

    async def _compare(
        self,
        target: RegistryTarget,
        reference: ImageReference,
        login: RegistryLogin | None,
        digests: tuple[str, ...],
        reuse: SetReuse,
    ) -> _Verdict:
        try:
            remote = await self._manifests.head_digest(target, reference, login, reuse=reuse)
        except ManifestCheckFailed as failure:
            return _Verdict("unknown", failure.kind.value, None)
        except Exception as error:
            logger.error(
                "image_update_check_crashed", extra={"error": type(error).__name__}, exc_info=error
            )
            return _Verdict("unknown", "protocol", None)
        return _Verdict("up_to_date" if remote in digests else "update_available", None, remote)


_STATE_NAMES: Final = ("up_to_date", "update_available", "unknown", "pinned", "not_bound")


def is_image_id_reference(text: str) -> bool:
    """Whether the text is an image id, which Docker resolves before it reads a name."""
    return _IMAGE_ID_REFERENCE.fullmatch(text) is not None


def _parse(text: str) -> ImageReference | str:
    if is_image_id_reference(text):
        return text
    try:
        return parse_reference(text)
    except ReferenceInvalid:
        return text[:128]
