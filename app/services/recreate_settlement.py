"""Reads a host a recreate left unfinished and takes the one safe step each state allows."""

import asyncio
import time
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Final, Literal

from app.db.repositories.open_recreate import OpenRecreate
from app.docker_engine.client import EngineClient
from app.docker_engine.errors import (
    Conflict,
    EngineError,
    EnvironmentUnreachable,
    NotFound,
    RequestOutcomeUnknown,
)
from app.docker_engine.models import ContainerInspect
from app.logging import get_logger
from app.services.container_names import display_name, parse_engine_time

logger = get_logger(__name__)

SETTLE_READ_SECONDS: Final = 60.0
CONFIRM_SECONDS: Final = 15.0
POLL_SECONDS: Final = 2.0
DEFAULT_STOP_SECONDS: Final = 10
STOP_MARGIN_SECONDS: Final = 5.0
MAX_SENDS: Final = 2
LATE_STOP_MARGIN: Final = timedelta(seconds=10)
REPLACEMENT_RUN: Final = timedelta(seconds=60)

_LIVE: Final = frozenset({"running", "paused", "restarting"})
_STARTABLE: Final = frozenset({"created", "exited"})

type SettleAction = Literal["remove_new", "rename_original", "start_original"]
type SettleEnd = Literal["restored", "completed", "uncertain"]
type SettleFinding = Literal[
    "restored",
    "replacement_stands",
    "host_unanswered",
    "stop_pending",
    "original_gone",
    "original_renamed",
    "original_unusable",
    "original_stopped_again",
    "replacement_changed",
    "name_taken",
    "step_refused",
    "replacement_runs",
    "replacement_used",
    "original_runs",
    "original_stopped_by_other",
    "acted_on",
    "access_changed",
    "not_permitted",
    "too_old",
]
type Forbids = Callable[[], Awaitable[SettleFinding | None]]
type MonotonicClock = Callable[[], float]
type Sleep = Callable[[float], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class SeenContainer:
    """One container as the host reported it."""

    container_id: str
    name: str
    state: str
    started_at: str
    finished_at: str = ""

    @property
    def live(self) -> bool:
        """Report whether its process exists."""
        return self.state in _LIVE

    def __str__(self) -> str:
        return f"{self.name} ({self.container_id}, {self.state})"


@dataclass(frozen=True, slots=True)
class HostReading:
    """One complete reading; None means the host answered that there is no such container."""

    original: SeenContainer | None
    replacement: SeenContainer | None
    name_holder: SeenContainer | None
    parked_holder: SeenContainer | None

    def containers(self) -> tuple[SeenContainer, ...]:
        """Return each container read, once."""
        found = (self.original, self.replacement, self.name_holder, self.parked_holder)
        return tuple({seen.container_id: seen for seen in found if seen is not None}.values())


@dataclass(frozen=True, slots=True)
class Verdict:
    """What a reading allows: one action, or an end."""

    finding: SettleFinding
    end: SettleEnd | None = None
    step: SettleAction | None = None


@dataclass(frozen=True, slots=True)
class Settlement:
    """How a recovery ended and the last complete reading, None when the host never answered.

    `acted` says that a request which changes the host was sent, and `unsure` that one of them got
    no answer, so that its effect may still come.
    """

    end: SettleEnd
    finding: SettleFinding
    reading: HostReading | None
    step: SettleAction | None = None
    acted: bool = False
    unsure: bool = False

    @property
    def left(self) -> str:
        """Name every container involved with its name, id and state."""
        return "" if self.reading is None else "; ".join(map(str, self.reading.containers()))

    @property
    def own_left(self) -> str:
        """Name only the original and the recorded replacement, whoever else is involved."""
        if self.reading is None:
            return ""
        own = (self.reading.original, self.reading.replacement)
        return "; ".join(str(seen) for seen in own if seen is not None)


def _uncertain(finding: SettleFinding) -> Verdict:
    return Verdict(finding, end="uncertain")


def _stands(entry: OpenRecreate, reading: HostReading) -> bool:
    """Report whether the recorded replacement carries the original's name."""
    replacement, holder = reading.replacement, reading.name_holder
    return (
        replacement is not None
        and replacement.name == entry.name
        and holder is not None
        and holder.container_id == replacement.container_id
    )


def judge(entry: OpenRecreate, reading: HostReading) -> Verdict:
    """Return what the reading allows the recreate itself, seconds after its own steps.

    Only a recorded replacement is ever to be removed.
    """
    original, replacement = reading.original, reading.replacement
    holder = reading.name_holder
    stands = _stands(entry, reading)
    if original is None:
        if stands and reading.parked_holder is None:
            return Verdict("replacement_stands", end="completed")
        return _uncertain("original_gone")
    if original.name not in (entry.name, entry.parked_name):
        return _uncertain("original_renamed")
    if not original.live and original.state not in _STARTABLE:
        return _uncertain("original_unusable")
    if entry.replaced:
        if stands and original.name == entry.parked_name:
            return Verdict("replacement_stands", end="completed")
        return _uncertain("replacement_changed")
    if original.name == entry.parked_name:
        if replacement is not None:
            if stands:
                return Verdict("restored", step="remove_new")
            return _uncertain("replacement_changed")
        if holder is not None:
            return _uncertain("name_taken")
        return Verdict("restored", step="rename_original")
    if replacement is not None:
        return _uncertain("replacement_changed")
    if holder is None or holder.container_id != original.container_id:
        return _uncertain("name_taken")
    if original.live or not entry.was_live:
        return Verdict("restored", end="restored")
    if original.started_at != entry.started_at:
        return _uncertain("original_stopped_again")
    return Verdict("restored", step="start_original")


def judge_late(entry: OpenRecreate, reading: HostReading) -> Verdict:
    """Return what the reading allows once the recreate's own call is over.

    A running container is never to be touched, and a stopped one only when its times show that
    nothing but the recreate started or ended it.
    """
    original, replacement = reading.original, reading.replacement
    if original is None or entry.replaced or original.name not in (entry.name, entry.parked_name):
        return judge(entry, reading)
    if replacement is not None and replacement.live:
        return _uncertain("replacement_runs")
    if original.live and (original.name != entry.name or replacement is not None):
        return _uncertain("original_runs")
    verdict = judge(entry, reading)
    if verdict.step is None:
        return verdict
    if original.started_at != entry.started_at:
        return _uncertain("original_stopped_again")
    if entry.was_live and not _ended_by_stop(entry, original):
        return _uncertain("original_stopped_by_other")
    if replacement is not None and _was_used(entry, replacement):
        return _uncertain("replacement_used")
    return verdict


def _ended_by_stop(entry: OpenRecreate, original: SeenContainer) -> bool:
    """Report whether the original finished within the time the recreate's own stop had."""
    wait = DEFAULT_STOP_SECONDS if entry.stop_timeout is None else entry.stop_timeout
    sent = parse_engine_time(entry.stop_sent_at or "")
    finished = parse_engine_time(original.finished_at)
    if sent is None or finished is None or wait < 0:
        return False
    return sent <= finished <= sent + timedelta(seconds=wait) + LATE_STOP_MARGIN


def _was_used(entry: OpenRecreate, replacement: SeenContainer) -> bool:
    """Report whether the replacement ran at any time but right after the recreate started it."""
    started = parse_engine_time(replacement.started_at)
    finished = parse_engine_time(replacement.finished_at)
    if started is None and finished is None:
        return replacement.state != "created"
    sent = parse_engine_time(entry.start_sent_at or "")
    if started is None or finished is None or sent is None:
        return True
    return not sent <= started <= finished <= sent + REPLACEMENT_RUN


def _seen(found: ContainerInspect) -> SeenContainer:
    state = found.state
    return SeenContainer(
        found.id,
        display_name([found.name], found.id),
        state.status,
        state.started_at,
        state.finished_at,
    )


class RecreateSettler:
    """Brings the containers of one open recreate to a certain state, or says what is left.

    Starts and renames only the original, and removes only the replacement whose id the entry
    holds. The caller holds the locks of both containers. `give_up` ends the wait for a host that
    does not answer. `stop_age` is how many seconds ago a stop was sent that may still be under
    way, None when none is. With `forbids` the settlement is a late one: it is judged by
    `judge_late`, and a finding `forbids` returns before a request ends it.
    """

    def __init__(
        self,
        client: EngineClient,
        entry: OpenRecreate,
        *,
        sleep: Sleep = asyncio.sleep,
        monotonic: MonotonicClock = time.monotonic,
        give_up: Callable[[], bool] = lambda: False,
        stop_age: float | None = None,
        forbids: Forbids | None = None,
    ) -> None:
        self._client = client
        self._entry = entry
        self._sleep = sleep
        self._monotonic = monotonic
        self._give_up = give_up
        self._stop_age = stop_age
        self._forbids = forbids
        self._judge = judge if forbids is None else judge_late
        self._last: HostReading | None = None
        self._sent: Counter[SettleAction] = Counter()
        self._unsure = False

    async def settle(self) -> Settlement:
        """Read, act and read again until the state is certain or the time for it ends."""
        began = self._monotonic()
        deadline = began + SETTLE_READ_SECONDS
        previous: HostReading | None = None
        while True:
            reading = await self._read()
            if reading is not None and reading == previous:
                verdict = self._judge(self._entry, reading)
                if verdict.step is not None:
                    finding = None if self._forbids is None else await self._forbids()
                    if finding is not None:
                        return self._ended("uncertain", finding)
                    effect = await self._act(verdict.step)
                    if isinstance(effect, Settlement):
                        return effect
                    if effect:
                        deadline = max(deadline, self._monotonic() + CONFIRM_SECONDS)
                        previous = None
                        continue
                elif not self._may_still_stop(reading, self._monotonic() - began):
                    return self._ended(verdict.end or "uncertain", verdict.finding)
            previous = reading
            if self._monotonic() >= deadline or (reading is None and self._give_up()):
                return self._out_of_time(reading)
            await self._sleep(POLL_SECONDS)

    async def look(self, refused: SettleAction | None) -> Settlement:
        """Read once and report what is left after Docker refused a step; change nothing."""
        await self._read()
        return self._ended("uncertain", "step_refused", refused)

    def _out_of_time(self, reading: HostReading | None) -> Settlement:
        if reading is None:
            return self._ended("uncertain", "host_unanswered")
        verdict = self._judge(self._entry, reading)
        if verdict.step is not None:
            finding: SettleFinding = (
                "name_taken" if verdict.step == "rename_original" else "host_unanswered"
            )
            return self._ended("uncertain", finding, verdict.step)
        if verdict.end == "restored":
            return self._ended("uncertain", "stop_pending")
        return self._ended("uncertain", verdict.finding)

    def _may_still_stop(self, reading: HostReading, elapsed: float) -> bool:
        """Report whether a stop sent before the first reading can still take the original down."""
        original = reading.original
        if self._stop_age is None or original is None or not original.live:
            return False
        if original.name != self._entry.name or original.started_at != self._entry.started_at:
            return False
        wait = self._entry.stop_timeout
        if wait is None:
            wait = DEFAULT_STOP_SECONDS
        return wait < 0 or self._stop_age + elapsed < wait + STOP_MARGIN_SECONDS

    async def _read(self) -> HostReading | None:
        entry = self._entry
        try:
            self._last = HostReading(
                original=await self._by_id(entry.container_id),
                replacement=(
                    None
                    if entry.replacement_id is None
                    else await self._by_id(entry.replacement_id)
                ),
                name_holder=await self._by_name(entry.name),
                parked_holder=await self._by_name(entry.parked_name),
            )
        except EngineError as error:
            self._log("container_recreate_unread", error)
            return None
        return self._last

    async def _by_id(self, container_id: str) -> SeenContainer | None:
        try:
            found = await self._client.containers.inspect(container_id)
        except NotFound:
            return None
        if found.id != container_id:
            raise EngineError(self._entry.environment_id, "the reply names another container")
        return _seen(found)

    async def _by_name(self, name: str) -> SeenContainer | None:
        """Return the container that carries the name; Docker also resolves an id prefix."""
        try:
            found = _seen(await self._client.containers.inspect(name))
        except NotFound:
            return None
        return found if found.name == name else None

    async def _act(self, action: SettleAction) -> Settlement | bool:
        """Send the one allowed request and report whether it may have had an effect.

        Returns the end instead when Docker refuses it for good.
        """
        if self._sent[action] >= MAX_SENDS:
            return self._ended("uncertain", "host_unanswered", action)
        try:
            await self._send(action)
        except RequestOutcomeUnknown as error:
            self._unsure = True
            self._log("container_recreate_step_unanswered", error, action)
        except EnvironmentUnreachable as error:
            self._log("container_recreate_step_unanswered", error, action)
            return False
        except NotFound:
            pass
        except EngineError as error:
            self._log("container_recreate_step_refused", error, action)
            # A name a create reserved, or a removal under way, conflicts until it ends.
            if isinstance(error, Conflict) and action != "start_original":
                return False
            return self._ended("uncertain", "step_refused", action)
        self._sent[action] += 1
        return True

    async def _send(self, action: SettleAction) -> None:
        containers, entry = self._client.containers, self._entry
        match action:
            case "remove_new":
                if entry.replacement_id is None:
                    raise RuntimeError("no replacement was recorded, so none may be removed")
                # Without force Docker refuses a replacement that started since it was read.
                force = self._forbids is None
                await containers.remove(entry.replacement_id, force=force, volumes=False)
            case "rename_original":
                await containers.rename(entry.container_id, entry.name)
            case "start_original":
                await containers.start(entry.container_id)

    def _ended(
        self, end: SettleEnd, finding: SettleFinding, step: SettleAction | None = None
    ) -> Settlement:
        return Settlement(end, finding, self._last, step, bool(self._sent), self._unsure)

    def _log(self, event: str, error: EngineError, action: SettleAction | None = None) -> None:
        logger.warning(
            event,
            extra={
                "environment_id": self._entry.environment_id,
                "container_id": self._entry.container_id,
                "step": action,
                "error": type(error).__name__,
                "status": error.status_code,
            },
        )
