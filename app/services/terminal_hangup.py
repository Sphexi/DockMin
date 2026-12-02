"""Hang-up of an exec session's process group when its terminal session ends."""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Final

SHELLS: Final = frozenset({"sh", "bash", "ash", "dash"})
MARKER_PREFIX: Final = b"\x1b]5379;"
MARKER_END: Final = b"\x07"
MARKER_MAX_BYTES: Final = 32
MARKER_WAIT_SECONDS: Final = 1.0
MIN_PID: Final = 2
MAX_PID: Final = 4_194_304
WRAPPER_SCRIPT: Final = 'printf "\\033]5379;%s\\007" "$$"; exec "$@"'
SIGNAL_SCRIPT: Final = 'kill -HUP "-$1"'
WRAPPER_NAME: Final = "dockmin"


def is_shell(program: str) -> bool:
    """Return whether the program's basename is one of the shells that can be wrapped."""
    return PurePosixPath(program).name in SHELLS


def wrapped_command(command: tuple[str, ...]) -> tuple[tuple[str, ...], bool]:
    """Return the command to send and whether it was wrapped to report its process id."""
    if not command or not is_shell(command[0]):
        return command, False
    return (command[0], "-c", WRAPPER_SCRIPT, WRAPPER_NAME, *command), True


def signal_command(shell: str, pid: int) -> tuple[str, ...]:
    """Return the command that sends the process group of `pid` a hang-up."""
    return (shell, "-c", SIGNAL_SCRIPT, WRAPPER_NAME, str(pid))


class MarkerReader:
    """Strips the wrapper's process-id marker from the start of an output stream.

    Holds back at most `MARKER_MAX_BYTES` and at most `MARKER_WAIT_SECONDS` while the start of
    the stream could still become the marker; anything else is forwarded untouched.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._pending = b""
        self._since: float | None = None
        self._done = False
        self.pid: int | None = None

    @property
    def settled(self) -> bool:
        """Return whether the start of the stream has been decided."""
        return self._done

    def feed(self, data: bytes) -> bytes:
        """Return the bytes of `data` that go on to the browser."""
        if self._done:
            return data
        now = self._clock()
        if self._since is None:
            self._since = now
        buffered = self._pending + data
        self._pending = b""
        if now - self._since > MARKER_WAIT_SECONDS:
            return self._release(buffered)
        prefix_length = len(MARKER_PREFIX)
        if len(buffered) <= prefix_length:
            if MARKER_PREFIX.startswith(buffered):
                return self._hold(buffered)
            return self._release(buffered)
        if not buffered.startswith(MARKER_PREFIX):
            return self._release(buffered)
        end = buffered.find(MARKER_END, prefix_length)
        if end == -1:
            if len(buffered) >= MARKER_MAX_BYTES:
                return self._release(buffered)
            return self._hold(buffered)
        digits = buffered[prefix_length:end]
        pid = int(digits) if digits.isdigit() and end < MARKER_MAX_BYTES else 0
        if MIN_PID <= pid <= MAX_PID:
            self.pid = pid
            self._done = True
            return buffered[end + 1 :]
        return self._release(buffered)

    def flush(self) -> bytes:
        """Return what is still held back, when the stream ends before the marker completes."""
        self._done = True
        held, self._pending = self._pending, b""
        return held

    def _hold(self, buffered: bytes) -> bytes:
        self._pending = buffered
        return b""

    def _release(self, buffered: bytes) -> bytes:
        self._done = True
        return buffered


@dataclass(slots=True)
class HangupPlan:
    """What a session needs to hang up its process: the shell, the user and the marker state."""

    shell: str
    user: str | None
    reader: MarkerReader = field(default_factory=MarkerReader)
    attempted: bool = False
    sent: bool = False
