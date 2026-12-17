"""Which container dockmin runs in: read from /proc and verified against the environments."""

import asyncio
import re
import socket
import time
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, Literal, Protocol

from app.db.repositories.environment import ConnectionKind
from app.logging import get_logger

if TYPE_CHECKING:
    from app.runtime import AppRuntime

logger = get_logger(__name__)

MOUNTINFO_FILE: Final = Path("/proc/self/mountinfo")
CGROUP_FILE: Final = Path("/proc/self/cgroup")
PROBE_TIMEOUT_SECONDS: Final = 8.0
SEARCH_TIMEOUT_SECONDS: Final = 300.0
RECOVERY_SPACING_SECONDS: Final = 60.0
UNREPORTED_LOOKS: Final = 5
RETRY_INITIAL_SECONDS: Final = 5.0
RETRY_CEILING_SECONDS: Final = 300.0
HOST_FILES: Final = frozenset({"/etc/hostname", "/etc/hosts", "/etc/resolv.conf"})

_CONTAINER_ROOT = re.compile(r"/containers/([0-9a-f]{64})/")
_CGROUP_ID = re.compile(r"(?:^|[/-])([0-9a-f]{64})(?:\.scope)?(?=/|$)")
_MOUNTINFO_ESCAPE = re.compile(r"\\([0-7]{3})")

type IdentitySource = Literal["mountinfo", "cgroup"]


@dataclass(frozen=True, slots=True)
class Candidate:
    """A container id found in /proc and the file it came from."""

    container_id: str
    source: IdentitySource


@dataclass(frozen=True, slots=True)
class HomeEnvironment:
    """An environment whose Engine reports dockmin's own container."""

    environment_id: int
    connection_kind: ConnectionKind
    container_name: str


@dataclass(frozen=True, slots=True)
class EnvironmentRef:
    """An environment to ask about the candidate, as its row described it."""

    environment_id: int
    connection_kind: ConnectionKind
    is_swarm: bool = False
    address: str = ""

    def same_host(self, other: "EnvironmentRef") -> bool:
        """Report whether both describe the same connection."""
        return (self.connection_kind, self.address) == (other.connection_kind, other.address)


@dataclass(frozen=True, slots=True)
class SelfIdentity:
    """The container dockmin runs in, with what it owns in each environment that holds it.

    `read` holds each environment that answered for this container, as it was described then. It
    outlives a later failure to answer: a container never changes its service, node or mounts.
    """

    container_id: str | None = None
    source: IdentitySource | None = None
    verified: tuple[HomeEnvironment, ...] = ()
    volumes: Mapping[int, frozenset[str]] = field(default_factory=dict)
    compose_project: Mapping[int, str] = field(default_factory=dict)
    swarm_service: Mapping[int, str] = field(default_factory=dict)
    swarm_node: Mapping[int, str] = field(default_factory=dict)
    restartable_via: int | None = None
    unreadable: tuple[int, ...] = ()
    listing_failed: bool = False
    mount_sources: Mapping[int, frozenset[str]] = field(default_factory=dict)
    stop_timeout: int | None = None
    read: Mapping[int, EnvironmentRef] = field(default_factory=dict)

    @property
    def containerised(self) -> bool:
        """Report whether a container of its own was found."""
        return self.container_id is not None

    @property
    def incomplete(self) -> bool:
        """Report whether an environment could not be read, or the list not fetched, last time."""
        return self.listing_failed or bool(self.unreadable)

    def is_home(self, environment_id: int) -> bool:
        """Report whether the environment's Engine reports dockmin's own container."""
        return any(home.environment_id == environment_id for home in self.verified)

    def protects_container(self, container_id: str) -> bool:
        """Report whether the id is dockmin's own container, in any environment."""
        return self.container_id is not None and container_id == self.container_id

    def protects_volume(self, environment_id: int, name: str) -> bool:
        """Report whether the named volume is mounted in dockmin's container in this environment."""
        return name in self.volumes.get(environment_id, frozenset())

    def mounts_unknown(self, environment_id: int) -> bool:
        """Report whether dockmin's own mounts on this environment's host cannot be established.

        True for a containerised process that has not read the environment, or whose last
        resolution could not read it or list the environments, and for a home environment that
        recorded no mount list.
        """
        if self.container_id is None:
            return False
        if self.listing_failed or environment_id in self.unreadable:
            return True
        if environment_id not in self.read:
            return True
        return self.is_home(environment_id) and environment_id not in self.mount_sources

    def protects_path(self, environment_id: int, path: str) -> bool:
        """Report whether the path holds, lies inside, or is a source of dockmin's mounts.

        The path is compared after repeated slashes and `.` components are collapsed, a relative
        path being read from `/`. True for a path containing `..` or a control character, which
        cannot be normalised, and for every path while `mounts_unknown`.
        """
        if self.mounts_unknown(environment_id):
            return True
        candidate = _normalised(path)
        if candidate is None:
            return True
        for raw in self.mount_sources.get(environment_id, frozenset()):
            source = _normalised(raw)
            if (
                source is None
                or "/" in (source, candidate)
                or source == candidate
                or candidate.startswith(f"{source}/")
                or source.startswith(f"{candidate}/")
            ):
                return True
        return False

    def protects_stack(self, environment_id: int, name: str) -> bool:
        """Report whether the Compose project is the one dockmin's container belongs to."""
        project = self.compose_project.get(environment_id)
        return project is not None and project == name.casefold()

    def swarm_unknown(self, environment_id: int) -> bool:
        """Report whether the Swarm service and node dockmin runs as here cannot be established.

        True for a containerised process that has not read the environment as a Swarm manager at
        its present address, and for a home environment that recorded a Swarm service without its
        node or a node without its service.
        """
        if self.container_id is None:
            return False
        read = self.read.get(environment_id)
        if read is None or not read.is_swarm:
            return True
        return (environment_id in self.swarm_service) != (environment_id in self.swarm_node)

    def protects_service(self, environment_id: int, service_id: str) -> bool:
        """Report whether the Swarm service runs dockmin's container, or may while unknown."""
        if self.swarm_unknown(environment_id):
            return True
        return self.swarm_service.get(environment_id) == service_id

    def protects_node(self, environment_id: int, node_id: str) -> bool:
        """Report whether the Swarm node runs dockmin's container, or may while unknown."""
        if self.swarm_unknown(environment_id):
            return True
        return self.swarm_node.get(environment_id) == node_id


def _normalised(path: str) -> str | None:
    if any(ord(character) < 32 or ord(character) == 127 for character in path):
        return None
    parts = path.split("/")
    if ".." in parts:
        return None
    return "/" + "/".join(part for part in parts if part not in ("", "."))


NOT_CONTAINERISED: Final = SelfIdentity()

type SelfIdentitySource = Callable[[], SelfIdentity]


def no_identity() -> SelfIdentity:
    """Return the identity of a process that found no container of its own."""
    return NOT_CONTAINERISED


def source_of(runtime: "AppRuntime") -> SelfIdentitySource:
    """Return a reader of the identity the running application currently holds."""

    def current() -> SelfIdentity:
        held = runtime.self_identity
        return NOT_CONTAINERISED if held is None else held

    return current


def _unescape(field_text: str) -> str:
    return _MOUNTINFO_ESCAPE.sub(lambda match: chr(int(match[1], 8)), field_text)


def container_id_from_mountinfo(text: str) -> str | None:
    """Return the container id the mounts of the host files agree on, else None.

    Docker bind-mounts /etc/hostname, /etc/hosts and /etc/resolv.conf from a directory named for
    the container, so the mount roots carry the id even in a private cgroup namespace.
    """
    found: dict[str, str] = {}
    for line in text.splitlines():
        fields = line.split(" ")
        if len(fields) < 5:
            continue
        mount_point = _unescape(fields[4])
        if mount_point not in HOST_FILES:
            continue
        match = _CONTAINER_ROOT.search(_unescape(fields[3]))
        if match is None:
            found.pop(mount_point, None)
        else:
            found[mount_point] = match[1]
    ids = set(found.values())
    return next(iter(ids)) if len(ids) == 1 else None


def container_id_from_cgroup(text: str) -> str | None:
    """Return the single 64-hex id named by the cgroup paths, else None."""
    ids: set[str] = set()
    for line in text.splitlines():
        parts = line.split(":", 2)
        if len(parts) == 3:
            ids.update(_CGROUP_ID.findall(parts[2]))
    return next(iter(ids)) if len(ids) == 1 else None


def find_candidate(mountinfo: str, cgroup: str) -> Candidate | None:
    """Return the container id from the mounts, else from the cgroup, else None."""
    from_mounts = container_id_from_mountinfo(mountinfo)
    if from_mounts is not None:
        return Candidate(from_mounts, "mountinfo")
    from_cgroup = container_id_from_cgroup(cgroup)
    if from_cgroup is not None:
        return Candidate(from_cgroup, "cgroup")
    return None


@dataclass(frozen=True, slots=True)
class ContainerFacts:
    """What verification and protection need about one container.

    `hostname` is None when the container was matched by its exact id on a Swarm task, which
    carries no hostname. `swarm_task_id` is empty when the host that holds the container reports
    that it belongs to no Swarm task, and None when nothing settles that.
    """

    container_id: str
    name: str
    hostname: str | None
    volumes: frozenset[str] = frozenset()
    compose_project: str | None = None
    swarm_service_id: str | None = None
    swarm_node_id: str | None = None
    mount_sources: frozenset[str] | None = None
    stop_timeout: int | None = None
    swarm_task_id: str | None = None


class HostProbe(Protocol):
    """Reads environments and containers for one resolution."""

    async def environments(self) -> Sequence[EnvironmentRef]:
        """Return every environment."""
        ...

    async def inspect(self, ref: EnvironmentRef, container_id: str) -> ContainerFacts | None:
        """Return the container, or None when the host holds none with exactly this id.

        Raises when the environment cannot be read.
        """
        ...

    async def find_task(
        self, ref: EnvironmentRef, container_id: str, task_id: str | None
    ) -> ContainerFacts | None:
        """Return the container as the manager's task for it describes it, or None without one.

        `task_id` is the task the container's own host names, a hint that saves a search when the
        manager confirms it. Raises when the manager's answer does not settle whether one of its
        tasks runs the container.
        """
        ...

    def unreported(self) -> bool:
        """Report whether the last look settled a manager despite a task without a container id."""
        ...


type Reader = Callable[[Path], Awaitable[str]]


async def read_proc(path: Path) -> str:
    """Return a /proc file's text, or an empty string when it cannot be read."""

    def read() -> str:
        try:
            return path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    return await asyncio.to_thread(read)


@dataclass(frozen=True, slots=True)
class _Home:
    ref: EnvironmentRef
    facts: ContainerFacts


@dataclass(frozen=True, slots=True)
class _Unanswered:
    """No usable answer; `searching` when the host answered and only its tasks stayed unread."""

    searching: bool
    out_of_time: bool


type _Answer = ContainerFacts | _Unanswered | None


@dataclass(frozen=True, slots=True)
class _Look:
    candidate: Candidate
    answers: Mapping[EnvironmentRef, _Answer]

    @property
    def own_task(self) -> str | None:
        """Return the container's Swarm task, empty for none, or None when nothing settles it.

        Only the local socket reaches dockmin's own host for certain. A host over TCP could name
        any task, so its word never decides what another manager runs.
        """
        told = {
            answer.swarm_task_id
            for ref, answer in self.answers.items()
            if ref.connection_kind == "unix_socket" and isinstance(answer, ContainerFacts)
        }
        return told.pop() if len(told) == 1 else None

    @property
    def unfinished(self) -> tuple[EnvironmentRef, ...]:
        """Return the managers whose tasks are worth another, longer search."""
        return tuple(
            ref
            for ref, answer in self.answers.items()
            if isinstance(answer, _Unanswered)
            and answer.searching
            and (answer.out_of_time or self.own_task)
        )


class SelfIdentityResolver:
    """Resolves the identity, and re-resolves it in the background without blocking callers."""

    def __init__(
        self,
        *,
        probe: HostProbe,
        publish: Callable[[SelfIdentity], None],
        read: Reader = read_proc,
        hostname: Callable[[], str] = socket.gethostname,
        timeout: float = PROBE_TIMEOUT_SECONDS,
        search_timeout: float = SEARCH_TIMEOUT_SECONDS,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        retry_initial: float = RETRY_INITIAL_SECONDS,
        retry_ceiling: float = RETRY_CEILING_SECONDS,
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        self._probe = probe
        self._publish = publish
        self._read = read
        self._hostname = hostname
        self._timeout = timeout
        self._search_timeout = search_timeout
        self._sleep = sleep
        self._retry_initial = retry_initial
        self._retry_ceiling = retry_ceiling
        self._now = now
        self._recovered_at: dict[int, float] = {}
        self._current = NOT_CONTAINERISED
        self._look: _Look | None = None
        self._lock = asyncio.Lock()
        self._task: asyncio.Task[None] | None = None
        self._again = False
        self._replaced: set[int] = set()
        self._wake = asyncio.Event()
        self._closed = False

    @property
    def current(self) -> SelfIdentity:
        """Return the last identity published."""
        return self._current

    async def resolve(self) -> SelfIdentity:
        """Read /proc, verify the candidate against every environment, publish and return it.

        Takes no longer than the probe timeout; a task search it cuts short is finished by the
        background retries.
        """
        async with self._lock:
            self._replaced.clear()
            self._look = None
            mountinfo, cgroup = await asyncio.gather(
                self._read(MOUNTINFO_FILE), self._read(CGROUP_FILE)
            )
            candidate = find_candidate(mountinfo, cgroup)
            return self._settle(
                NOT_CONTAINERISED if candidate is None else await self._verified(candidate)
            )

    def _settle(self, identity: SelfIdentity) -> SelfIdentity:
        self._current = _without(identity, self._replaced)
        self._publish(self._current)
        return self._current

    async def _finish_searches(self) -> None:
        """Search the unfinished managers again, with time to finish and the task to look for.

        A request abandons the searches, so that they do not delay the look it asks for.
        """
        async with self._lock:
            look = self._look
            if look is None or not look.unfinished:
                return
            asking = asyncio.ensure_future(
                self._answers(
                    look.unfinished,
                    look.candidate.container_id,
                    self._search_timeout,
                    look.own_task,
                )
            )
            if await self._woken_during(asking):
                return
            self._look = replace(look, answers={**look.answers, **asking.result()})
            self._settle(self._identity_from(self._look))

    def forget(self, environment_id: int) -> None:
        """Drop at once that an environment was read, because its connection is replaced.

        A resolution in flight may have read the old connection, so its record is dropped too.
        """
        self._replaced.add(environment_id)
        self._current = _without(self._current, {environment_id})
        self._publish(self._current)

    def request(self) -> None:
        """Ask for a re-resolution soon; calls made while one runs are folded into one more."""
        if self._closed:
            return
        if self._task is not None and not self._task.done():
            self._again = True
            self._wake.set()
            return
        self._start(attempt_first=True)

    def recovered(self, environment_id: int) -> None:
        """Ask for a re-resolution because an environment answers again, if it is still unread.

        At most once a minute for each environment, so a host that comes and goes does not keep
        restarting the backoff.
        """
        identity = self._current
        if not identity.containerised or not (
            identity.listing_failed
            or environment_id in identity.unreadable
            or environment_id not in identity.read
        ):
            return
        now, last = self._now(), self._recovered_at.get(environment_id)
        if last is not None and now - last < RECOVERY_SPACING_SECONDS:
            return
        self._recovered_at[environment_id] = now
        self.request()

    def watch(self) -> None:
        """Retry with backoff while the current identity is incomplete; otherwise do nothing."""
        if self._closed or not self._current.incomplete:
            return
        if self._task is not None and not self._task.done():
            return
        self._start(attempt_first=False)

    async def aclose(self) -> None:
        """Cancel a re-resolution in flight and refuse further requests."""
        self._closed = True
        task = self._task
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    def _start(self, *, attempt_first: bool) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._task = loop.create_task(self._repeat(attempt_first=attempt_first))

    async def _repeat(self, *, attempt_first: bool) -> None:
        delay = self._retry_initial
        further_looks = UNREPORTED_LOOKS
        skip = not attempt_first
        incomplete = True
        while True:
            if not skip:
                self._again = False
                self._wake.clear()
                incomplete = await self._attempt()
                if self._again:
                    delay = self._retry_initial
                    continue
            skip = False
            if not incomplete:
                if further_looks == 0 or not self._unreported():
                    return
                further_looks -= 1
                await self._pause(self._retry_ceiling)
                delay = self._retry_initial
                continue
            if await self._pause(delay):
                delay = self._retry_initial
            else:
                delay = min(delay * 2, self._retry_ceiling)

    def _unreported(self) -> bool:
        return self._look is not None and self._look.own_task != "" and self._probe.unreported()

    async def _attempt(self) -> bool:
        try:
            await self.resolve()
            await self._finish_searches()
            return self._current.incomplete
        except Exception as error:
            logger.warning(
                "self_identity_resolution_failed",
                extra={"error": type(error).__name__},
                exc_info=error,
            )
            return True

    async def _pause(self, seconds: float) -> bool:
        """Wait out the delay; True when a request ended the wait early."""
        self._wake.clear()
        return await self._woken_during(asyncio.ensure_future(self._sleep(seconds)))

    async def _woken_during(self, work: asyncio.Future[Any]) -> bool:
        """Wait for the work and report whether a request came first, which cancels it."""
        waker = asyncio.ensure_future(self._wake.wait())
        try:
            done, _ = await asyncio.wait({work, waker}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            work.cancel()
            waker.cancel()
            await asyncio.gather(work, waker, return_exceptions=True)
        return waker in done

    async def _verified(self, candidate: Candidate) -> SelfIdentity:
        try:
            refs = await self._probe.environments()
            answers = await self._answers(refs, candidate.container_id, self._timeout, None)
        except Exception as error:
            logger.warning(
                "self_identity_probe_failed", extra={"error": type(error).__name__}, exc_info=error
            )
            previous = self._previous(candidate)
            if previous is not None:
                return replace(previous, listing_failed=True)
            return SelfIdentity(candidate.container_id, candidate.source, listing_failed=True)
        look = _Look(candidate, answers)
        if look.own_task == "":
            answers = {
                ref: None if _only_tasks_unread(answer) else answer
                for ref, answer in answers.items()
            }
            look = replace(look, answers=answers)
        self._look = look
        return self._identity_from(self._look)

    def _previous(self, candidate: Candidate) -> SelfIdentity | None:
        return self._current if self._current.container_id == candidate.container_id else None

    def _identity_from(self, look: _Look) -> SelfIdentity:
        previous = self._previous(look.candidate)
        homes: list[_Home] = []
        unreadable: list[int] = []
        read: dict[int, EnvironmentRef] = {}
        for ref, answer in look.answers.items():
            if not isinstance(answer, _Unanswered):
                read[ref.environment_id] = ref
                if answer is not None:
                    homes.append(_Home(ref, answer))
                continue
            record = None if previous is None else previous.read.get(ref.environment_id)
            if record is not None and record.same_host(ref):
                read[ref.environment_id] = record
            else:
                record = None
            kept = None if previous is None else _retained(previous, ref)
            if kept is not None:
                homes.append(kept)
            if kept is None or record is None or (ref.is_swarm and not record.is_swarm):
                unreadable.append(ref.environment_id)
        return _identity_of(look.candidate, homes, unreadable, read)

    async def _answers(
        self, refs: Sequence[EnvironmentRef], container_id: str, seconds: float, task_id: str | None
    ) -> dict[EnvironmentRef, _Answer]:
        found = await asyncio.gather(
            *(self._ask(ref, container_id, seconds, task_id) for ref in refs)
        )
        return dict(zip(refs, found, strict=True))

    async def _ask(
        self, ref: EnvironmentRef, container_id: str, seconds: float, task_id: str | None
    ) -> _Answer:
        searching = False
        try:
            async with asyncio.timeout(seconds):
                facts = await self._probe.inspect(ref, container_id)
                if facts is None and ref.is_swarm:
                    searching = True
                    facts = await self._probe.find_task(ref, container_id, task_id)
        except Exception as error:
            logger.debug(
                "self_identity_environment_unreadable",
                extra={"environment_id": ref.environment_id, "error": type(error).__name__},
                exc_info=error,
            )
            return _Unanswered(searching, isinstance(error, TimeoutError))
        if facts is None or facts.container_id != container_id:
            return None
        if facts.hostname is not None and facts.hostname != self._hostname():
            return None
        return facts


def _only_tasks_unread(answer: _Answer) -> bool:
    return isinstance(answer, _Unanswered) and answer.searching


def _without(identity: SelfIdentity, replaced: Collection[int]) -> SelfIdentity:
    """Return the identity with these environments counted as not read."""
    if identity.container_id is None or not replaced:
        return identity
    return replace(
        identity,
        read={key: ref for key, ref in identity.read.items() if key not in replaced},
        unreadable=tuple(sorted({*identity.unreadable, *replaced})),
    )


def _retained(previous: SelfIdentity, ref: EnvironmentRef) -> _Home | None:
    environment_id = ref.environment_id
    home = next((h for h in previous.verified if h.environment_id == environment_id), None)
    if home is None or previous.container_id is None:
        return None
    return _Home(
        ref,
        ContainerFacts(
            previous.container_id,
            home.container_name,
            None,
            previous.volumes.get(environment_id, frozenset()),
            previous.compose_project.get(environment_id),
            previous.swarm_service.get(environment_id),
            previous.swarm_node.get(environment_id),
            previous.mount_sources.get(environment_id),
            previous.stop_timeout,
        ),
    )


def _identity_of(
    candidate: Candidate,
    homes: Sequence[_Home],
    unreadable: Sequence[int],
    read: Mapping[int, EnvironmentRef],
) -> SelfIdentity:
    ordered = sorted(
        homes, key=lambda h: (h.ref.connection_kind != "unix_socket", h.ref.environment_id)
    )
    local = next((h for h in ordered if h.ref.connection_kind == "unix_socket"), None)
    return SelfIdentity(
        container_id=candidate.container_id,
        source=candidate.source,
        verified=tuple(
            HomeEnvironment(h.ref.environment_id, h.ref.connection_kind, h.facts.name)
            for h in ordered
        ),
        volumes={h.ref.environment_id: h.facts.volumes for h in ordered if h.facts.volumes},
        compose_project={
            h.ref.environment_id: h.facts.compose_project.casefold()
            for h in ordered
            if h.facts.compose_project
        },
        swarm_service={
            h.ref.environment_id: h.facts.swarm_service_id
            for h in ordered
            if h.facts.swarm_service_id
        },
        swarm_node={
            h.ref.environment_id: h.facts.swarm_node_id for h in ordered if h.facts.swarm_node_id
        },
        restartable_via=None if local is None else local.ref.environment_id,
        unreadable=tuple(sorted(unreadable)),
        mount_sources={
            h.ref.environment_id: h.facts.mount_sources
            for h in ordered
            if h.facts.mount_sources is not None
        },
        stop_timeout=next(
            (h.facts.stop_timeout for h in ordered if h.facts.stop_timeout is not None), None
        ),
        read=read,
    )
