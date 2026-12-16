"""Pure per-environment classifier turning container events into host-change rows."""

import re
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Final

from app.docker_engine.models import EngineEvent

EXITED_ACTION: Final = "container_exited"
UNHEALTHY_ACTION: Final = "container_unhealthy"
HEALTH_RECOVERED_ACTION: Final = "container_health_recovered"

KILL_MEMORY_SECONDS: Final = 15 * 60.0
OOM_MEMORY_SECONDS: Final = 60.0
MAX_KILLS: Final = 1_024
MAX_OOMS: Final = 1_024
MAX_UNHEALTHY: Final = 4_096
NAME_LIMIT: Final = 256
REFERENCE_LIMIT: Final = 512
MAX_EXIT_CODE: Final = 255
MAX_EXIT_CODE_DIGITS: Final = 3

_SERVICE_ID = re.compile(r"[A-Za-z0-9]{1,64}")
_CONTAINER_ID = re.compile(r"[0-9a-f]{64}")

type Clock = Callable[[], float]


@dataclass(frozen=True, slots=True)
class HostChange:
    action: str
    container_id: str
    service_key: str | None
    detail: dict[str, object]
    unhealthy_nano: int = 0


@dataclass(slots=True)
class _Unhealthy:
    time_nano: int
    stopped: bool = False
    unwatched: bool = False


class ContainerStateClassifier:
    """State for one environment; `clock` is monotonic seconds."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._kills: OrderedDict[str, float] = OrderedDict()
        self._ooms: OrderedDict[str, float] = OrderedDict()
        self._unhealthy: OrderedDict[str, _Unhealthy] = OrderedDict()

    def classify(self, event: EngineEvent) -> HostChange | None:
        container_id = event.actor.id
        if event.type != "container" or not _CONTAINER_ID.fullmatch(container_id):
            return None
        match event.action:
            case "kill":
                _remember(self._kills, container_id, self._clock(), MAX_KILLS)
            case "oom":
                _remember(self._ooms, container_id, self._clock(), MAX_OOMS)
            case "die":
                return self._exited(container_id, event)
            case "destroy":
                self._unhealthy.pop(container_id, None)
            case "health_status: unhealthy":
                self._unhealthy[container_id] = _Unhealthy(event.time_nano)
                self._unhealthy.move_to_end(container_id)
                while len(self._unhealthy) > MAX_UNHEALTHY:
                    self._unhealthy.popitem(last=False)
                return _change(UNHEALTHY_ACTION, container_id, event)
            case "health_status: healthy":
                turn = self._unhealthy.pop(container_id, None)
                if turn is not None:
                    return _recovered(container_id, event, turn)
        return None

    def interrupted(self) -> None:
        """Note that events were missed, so a restart since an unhealthy turn may be unknown."""
        for turn in self._unhealthy.values():
            turn.unwatched = True

    def _exited(self, container_id: str, event: EngineEvent) -> HostChange | None:
        now = self._clock()
        requested = _live(self._kills.pop(container_id, None), now, KILL_MEMORY_SECONDS)
        oom = _live(self._ooms.pop(container_id, None), now, OOM_MEMORY_SECONDS)
        if (turn := self._unhealthy.get(container_id)) is not None:
            turn.stopped = True
        if requested:
            return None
        code = _exit_code(event.actor.attributes.get("exitCode"))
        if code == 0 or (code is None and not oom):
            return None
        self._unhealthy.pop(container_id, None)
        change = _change(EXITED_ACTION, container_id, event)
        if code is not None and code <= MAX_EXIT_CODE:
            change.detail["exit_code"] = code
        if oom:
            change.detail["oom_killed"] = True
        return change


def _recovered(container_id: str, event: EngineEvent, turn: _Unhealthy) -> HostChange:
    change = replace(
        _change(HEALTH_RECOVERED_ACTION, container_id, event), unhealthy_nano=turn.time_nano
    )
    if turn.stopped or not turn.unwatched:
        change.detail["recovered_by"] = "restart" if turn.stopped else "itself"
    if 0 < turn.time_nano <= event.time_nano:
        change.detail["unhealthy_seconds"] = (event.time_nano - turn.time_nano) // 1_000_000_000
    return change


def _remember(store: OrderedDict[str, float], key: str, now: float, limit: int) -> None:
    store[key] = now
    store.move_to_end(key)
    while len(store) > limit:
        store.popitem(last=False)


def _live(stamp: float | None, now: float, memory: float) -> bool:
    return stamp is not None and now - stamp <= memory


def _exit_code(raw: str | None) -> int | None:
    if raw is None or len(raw) > MAX_EXIT_CODE_DIGITS or not raw.isascii() or not raw.isdigit():
        return None
    return int(raw)


def _change(action: str, container_id: str, event: EngineEvent) -> HostChange:
    attributes = event.actor.attributes
    detail: dict[str, object] = {}
    if name := attributes.get("name"):
        detail["name"] = name[:NAME_LIMIT]
    if image := attributes.get("image"):
        detail["reference"] = image[:REFERENCE_LIMIT]
    if event.time_nano > 0:
        detail["engine_time_nano"] = event.time_nano
    service_id = attributes.get("com.docker.swarm.service.id", "")
    service_key = service_id if _SERVICE_ID.fullmatch(service_id) else None
    return HostChange(action, container_id, service_key, detail)
