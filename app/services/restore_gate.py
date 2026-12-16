"""The offline gate: refuses requests while a restore or re-key holds the instance."""

import asyncio
from datetime import datetime
from typing import Final, Literal

from app.paths import HEALTH_PATH
from app.web.csrf import SAFE_METHODS

type GatePhase = Literal["open", "engaged", "swapping", "failed"]
type GatePurpose = Literal["restore", "rekey"]

OFFLINE_MESSAGE: Final = (
    "This instance is offline for a restore. Changes are refused until the restore finishes "
    "or is cancelled."
)
REKEY_MESSAGE: Final = (
    "This instance is re-encrypting stored secrets. Changes are refused until it finishes."
)
SWAPPING_MESSAGE: Final = (
    "This instance is replacing its data from a backup. Requests are refused until the restore "
    "finishes."
)
FAILED_MESSAGE: Final = (
    "A restore failed and the data could not be put back. Restore the files by hand from the "
    "paths below, then restart the container."
)
AUTOMATION_PAUSED_MESSAGE: Final = (
    "Automation is paused after a restore. Scheduled jobs do not run until an administrator "
    "resumes it."
)
LOGIN_PATH: Final = "/login"
LOGIN_CONTINUE_PATH: Final = "/login/continue"
LOGOUT_PATH: Final = "/logout"
RESTORE_PATH: Final = "/restore"
PROGRESS_PREFIX: Final = "/restore/progress/"
STATIC_PREFIX: Final = "/static/"


class RestoreGate:
    """The instance phase under a restore or re-key, and the requests admitted so far."""

    def __init__(self) -> None:
        self.phase: GatePhase = "open"
        self.restore_id: str | None = None
        self.started_at: datetime | None = None
        self._purpose: GatePurpose | None = None
        self.failed_paths: tuple[str, ...] = ()
        self.automation_paused = False
        self._inflight = 0
        self._idle = asyncio.Event()
        self._idle.set()

    @property
    def banner_message(self) -> str | None:
        """Return the notice every page shows in this phase, or None when there is none."""
        match self.phase:
            case "engaged":
                return REKEY_MESSAGE if self._purpose == "rekey" else OFFLINE_MESSAGE
            case "swapping":
                return SWAPPING_MESSAGE
            case "failed":
                return FAILED_MESSAGE
            case _:
                return AUTOMATION_PAUSED_MESSAGE if self.automation_paused else None

    @property
    def purpose(self) -> GatePurpose | None:
        """Return what engaged the gate, or None while it is open."""
        return self._purpose

    @property
    def inflight(self) -> int:
        """Return how many admitted requests have not finished."""
        return self._inflight

    def engage(self, owner_id: str, at: datetime, *, purpose: GatePurpose) -> None:
        """Refuse mutating requests from now on."""
        self.phase = "engaged"
        self.restore_id = owner_id
        self.started_at = at
        self._purpose = purpose

    def begin_swap(self) -> None:
        """Refuse everything but the progress page, static files and liveness."""
        self.phase = "swapping"

    def reopen(self) -> None:
        """Admit requests again; a gate that failed stays failed until the process restarts."""
        if self.phase == "failed":
            return
        self.phase = "open"
        self.restore_id = None
        self.started_at = None
        self._purpose = None

    def hold_automation(self) -> None:
        """Note that the scheduler stays suspended until an administrator resumes it."""
        self.automation_paused = True

    def release_automation(self) -> None:
        """Note that the scheduler is no longer held."""
        self.automation_paused = False

    def mark_failed(self, paths: tuple[str, ...]) -> None:
        """Refuse every request and name the paths an operator needs."""
        self.phase = "failed"
        self.failed_paths = paths

    def enter(self) -> None:
        """Count an admitted request."""
        self._inflight += 1
        self._idle.clear()

    def leave(self) -> None:
        """Stop counting a finished request."""
        self._inflight -= 1
        if self._inflight <= 0:
            self._inflight = 0
            self._idle.set()

    async def drain(self, seconds: float) -> bool:
        """Wait up to the given seconds for admitted requests to finish; report whether they did."""
        if self._inflight == 0:
            return True
        try:
            async with asyncio.timeout(seconds):
                await self._idle.wait()
        except TimeoutError:
            return False
        return True


def admits(
    phase: GatePhase,
    method: str,
    path: str,
    *,
    websocket: bool = False,
    purpose: GatePurpose | None = None,
) -> bool:
    """Report whether a request is let through in this phase."""
    match phase:
        case "open":
            return True
        case "engaged":
            if websocket:
                return False
            if method in SAFE_METHODS or (
                method == "POST" and path in (LOGIN_PATH, LOGIN_CONTINUE_PATH, LOGOUT_PATH)
            ):
                return True
            return purpose != "rekey" and (
                path == RESTORE_PATH or path.startswith(f"{RESTORE_PATH}/")
            )
        case "swapping":
            return not websocket and _always_served(method, path)
        case _:
            return False


def _always_served(method: str, path: str) -> bool:
    return (
        path == HEALTH_PATH
        or path.startswith(STATIC_PREFIX)
        or (method in ("GET", "HEAD") and path.startswith(PROGRESS_PREFIX))
    )
