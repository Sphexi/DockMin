"""How long a stop may wait for work in progress, inside the container's own stop timeout."""

from typing import Final

ASSUMED_STOP_TIMEOUT: Final = 45
LISTENER_SECONDS: Final = 20
CLOSING_SECONDS: Final = 15
MIN_WORK_SECONDS: Final = 10.0
MAX_WORK_SECONDS: Final = 600.0


def work_seconds(stop_timeout: int | None) -> float:
    """Return the seconds a stop waits for work in progress.

    The rest of the stop timeout is kept for the listeners, which are drained before, and for
    closing clients and the database after. An unset or unlimited timeout counts as 45 seconds.
    """
    known = stop_timeout is not None and stop_timeout >= 0
    timeout = stop_timeout if known and stop_timeout is not None else ASSUMED_STOP_TIMEOUT
    left = float(timeout - LISTENER_SECONDS - CLOSING_SECONDS)
    return min(max(left, MIN_WORK_SECONDS), MAX_WORK_SECONDS)
