"""What a container inspect says about a failed health check or an exit, as activity detail."""

import unicodedata
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Final

from app.db.repositories.activity_event import DetailValue
from app.db.repositories.clocked import format_timestamp
from app.docker_engine.models import (
    HEALTH_OUTPUT_CHARS,
    ContainerInspect,
    ContainerState,
    HealthLogEntry,
)
from app.logging import DEFAULT_SCRUBBER
from app.services.container_names import parse_engine_time

EVIDENCE_OUTPUT_CHARS: Final = 512
COMMAND_READ_CHARS: Final = 4096
NO_RESULT: Final = "no_result"
START_ERROR_READ: Final = 4096
START_ERROR_SHOWN: Final = 300

_EPOCH: Final = datetime.fromtimestamp(0, UTC)


def readable_text(text: str, *, keep: str = "") -> str:
    """Drop control, format and unassigned characters other than those in `keep`."""
    return "".join(
        char for char in text if char in keep or not unicodedata.category(char).startswith("C")
    )


def check_output(output: str, limit: int) -> str:
    """Return a health check's output cleaned and scrubbed, cut to its last `limit` characters.

    Output the Engine or the read cut ends mid-word, so that word is dropped: a secret cut in
    half no longer matches the scrubber. The Engine counts bytes and marks its cut with dots.
    """
    text = output
    if len(text.encode("utf-8", "replace")) >= HEALTH_OUTPUT_CHARS:
        parts = text.rsplit(None, 1)
        text = parts[0] if len(parts) == 2 else ""
    cleaned = readable_text(text.replace("\r\n", "\n"), keep="\n\t")
    return DEFAULT_SCRUBBER.scrub_text(cleaned).strip()[-limit:].lstrip()


def start_error(state: ContainerState) -> str | None:
    """Return the Engine's start error scrubbed to one line, or None when it recorded none."""
    spaced = "".join(" " if char.isspace() else char for char in state.error[:START_ERROR_READ])
    text = " ".join(DEFAULT_SCRUBBER.scrub_text(readable_text(spaced)).split())
    return text[:START_ERROR_SHOWN] or None


def engine_moment(time_nano: int) -> datetime | None:
    """Convert an Engine event's nanosecond stamp, cut to microseconds; None for no stamp."""
    if time_nano <= 0:
        return None
    try:
        return _EPOCH + timedelta(microseconds=time_nano // 1000)
    except OverflowError:
        return None


def health_evidence(
    inspected: ContainerInspect, *, at: datetime | None = None
) -> dict[str, DetailValue]:
    """Return the newest failed check as detail; with `at`, the newest that had ended by then.

    Without one the detail says `health_unavailable`.
    """
    health = inspected.state.health
    log = [] if health is None else health.log
    chosen = next(
        (
            (index, entry)
            for index, entry in reversed(list(enumerate(log)))
            if entry.exit_code != 0 and _ended_by(entry, at)
        ),
        None,
    )
    if health is None or chosen is None:
        return {"health_unavailable": NO_RESULT}
    index, entry = chosen
    detail: dict[str, DetailValue] = {"health_exit_code": entry.exit_code}
    if output := check_output(entry.output, EVIDENCE_OUTPUT_CHARS):
        detail["health_output"] = output
    started, ended = parse_engine_time(entry.start), parse_engine_time(entry.end)
    if ended is not None:
        detail["health_checked_at"] = format_timestamp(ended)
        if started is not None and ended >= started:
            detail["health_duration_ms"] = (ended - started) // timedelta(milliseconds=1)
    streak = health.failing_streak - (len(log) - 1 - index)
    if health.status == "unhealthy" and streak > 0:
        detail["failing_streak"] = streak
    return detail


def health_command(inspected: ContainerInspect) -> str | None:
    """Return the configured check command scrubbed to one line, or None when there is none."""
    check = inspected.config_document.get("Healthcheck")
    test = check.get("Test") if isinstance(check, Mapping) else None
    if not isinstance(test, list):
        return None
    words = [word for word in test if isinstance(word, str)]
    if words and words[0] in ("CMD", "CMD-SHELL"):
        words = words[1:]
    joined = " ".join(words)
    if len(joined) > COMMAND_READ_CHARS:
        joined = joined[:COMMAND_READ_CHARS].rpartition(" ")[0]
    spaced = "".join(" " if char.isspace() else char for char in joined)
    text = " ".join(DEFAULT_SCRUBBER.scrub_text(readable_text(spaced)).split())
    return text[:EVIDENCE_OUTPUT_CHARS] or None


def exit_evidence(inspected: ContainerInspect, *, at: datetime | None) -> dict[str, DetailValue]:
    """Return how long the run that ended at `at` lasted, the restart count and the start error.

    The duration is left out when the container has already been started again.
    """
    state = inspected.state
    detail: dict[str, DetailValue] = {"restart_count": inspected.restart_count}
    started = parse_engine_time(state.started_at)
    if started is not None and at is not None and started <= at:
        detail["ran_seconds"] = (at - started) // timedelta(seconds=1)
    if error := start_error(state):
        detail["start_error"] = error
    return detail


def _ended_by(entry: HealthLogEntry, at: datetime | None) -> bool:
    if at is None:
        return True
    ended = parse_engine_time(entry.end)
    return ended is not None and ended <= at
