"""Repository for open_recreate: recreates that began changing a container and are not settled."""

import sqlite3
from dataclasses import dataclass
from typing import Final

from app.db.repositories.clocked import ClockedRepository
from app.db.repositories.errors import constraints_as_domain_errors

MAX_OPEN_RECREATES: Final = 500

_COLUMNS: Final = (
    "environment_id, container_id, name, parked_name, was_live, started_at, stop_timeout, "
    "stop_sent_at, start_sent_at, stack, replacement_id, replaced, actor_user_id, subsystem, "
    "rule_id, rule_name, job_run_id, reported, opened_at"
)


@dataclass(frozen=True, slots=True)
class OpenRecreate:
    """What identifies the containers of one recreate, and whose action it is.

    `started_at` is the original's own start time as the Engine gave it, compared as text.
    `stop_sent_at` and `start_sent_at` are read on the host's clock: when the original's stop and
    the replacement's start were sent, None when unknown. `stack` is the original's Compose project.
    `replaced` is set once the replacement may no longer be rolled back. `reported` is what the
    last event about it said, None while none was written. `opened_at` is set by the store.
    """

    environment_id: int
    container_id: str
    name: str
    parked_name: str
    was_live: bool
    started_at: str
    stop_timeout: int | None = None
    stop_sent_at: str | None = None
    start_sent_at: str | None = None
    stack: str | None = None
    replacement_id: str | None = None
    replaced: bool = False
    actor_user_id: int | None = None
    subsystem: str | None = None
    rule_id: int | None = None
    rule_name: str | None = None
    job_run_id: int | None = None
    reported: str | None = None
    opened_at: str = ""


class OpenRecreateRepository(ClockedRepository[OpenRecreate]):
    """Reads and writes the open recreates, at most one per container."""

    def _map_row(self, row: sqlite3.Row) -> OpenRecreate:
        fields = dict(row)
        fields["was_live"] = bool(fields["was_live"])
        fields["replaced"] = bool(fields["replaced"])
        return OpenRecreate(**fields)

    async def open_recreate(self, entry: OpenRecreate) -> None:
        """Store the recreate as begun now, replacing an older entry for the same container."""
        with constraints_as_domain_errors("open recreate"):
            await self._execute(
                f"INSERT OR REPLACE INTO open_recreate ({_COLUMNS}) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    entry.environment_id,
                    entry.container_id,
                    entry.name,
                    entry.parked_name,
                    int(entry.was_live),
                    entry.started_at,
                    entry.stop_timeout,
                    entry.stop_sent_at,
                    entry.start_sent_at,
                    entry.stack,
                    entry.replacement_id,
                    int(entry.replaced),
                    entry.actor_user_id,
                    entry.subsystem,
                    entry.rule_id,
                    entry.rule_name,
                    entry.job_run_id,
                    entry.reported,
                    self._now(),
                ),
            )

    async def note_replacement(self, entry: OpenRecreate) -> None:
        """Store the container the recreate made, when its start is sent, and whether it stands."""
        await self._execute(
            "UPDATE open_recreate SET replacement_id = ?, replaced = ?, start_sent_at = ? "
            "WHERE environment_id = ? AND container_id = ?",
            (
                entry.replacement_id,
                int(entry.replaced),
                entry.start_sent_at,
                entry.environment_id,
                entry.container_id,
            ),
        )

    async def note_reported(self, environment_id: int, container_id: str, text: str) -> None:
        """Store what the event about the unsettled recreate said."""
        await self._execute(
            "UPDATE open_recreate SET reported = ? WHERE environment_id = ? AND container_id = ?",
            (text, environment_id, container_id),
        )

    async def close_recreate(self, environment_id: int, container_id: str) -> None:
        """Delete the entry; deleting one that is not there is not an error."""
        await self._execute(
            "DELETE FROM open_recreate WHERE environment_id = ? AND container_id = ?",
            (environment_id, container_id),
        )

    async def get_open(self, environment_id: int, container_id: str) -> OpenRecreate | None:
        """Return the container's open recreate, or None."""
        return await self._one(
            f"SELECT {_COLUMNS} FROM open_recreate WHERE environment_id = ? AND container_id = ?",
            (environment_id, container_id),
        )

    async def list_open(
        self, *, environment_id: int | None = None, rule_id: int | None = None
    ) -> list[OpenRecreate]:
        """Return the oldest entries, at most 500, optionally of one environment and rule."""
        rows = await self._session.fetch_limited(
            f"SELECT {_COLUMNS} FROM open_recreate "
            "WHERE (?1 IS NULL OR environment_id = ?1) AND (?2 IS NULL OR rule_id = ?2) "
            "ORDER BY opened_at, environment_id, container_id",
            (environment_id, rule_id),
            limit=MAX_OPEN_RECREATES,
        )
        return [self._map_row(row) for row in rows]
