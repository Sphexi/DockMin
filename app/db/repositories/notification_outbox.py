"""Repository for the notification outbox: the deliveries still to send, one row per channel."""

import json
import sqlite3
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Final

from app.db.repositories.clocked import ClockedRepository, format_timestamp

MAX_ROWS_PER_CALL: Final = 100
MAX_UNSENT_KEYS: Final = 64

_SELECT = (
    "SELECT id, channel_id, event_id, event_type, attempts, next_attempt_at, created_at "
    "FROM notification_outbox"
)

UNSENT_CAP: Final = 20

# One candidate per enabled channel that subscribes to a listed key and whose scope admits the
# environment. The key is the first listed one the channel subscribes to. A candidate is held back
# when its key is capped and the channel already holds UNSENT_CAP rows of it.
_CANDIDATES = (
    "WITH candidate AS ("
    "SELECT c.id AS channel_id, "
    "(SELECT k.value FROM json_each(:keys) AS k "
    "JOIN notification_subscription AS s ON s.channel_id = c.id AND s.event_type = k.value "
    "ORDER BY k.key LIMIT 1) AS event_type "
    "FROM notification_channel AS c "
    "WHERE c.is_enabled = 1 "
    "AND EXISTS (SELECT 1 FROM json_each(:keys) AS k "
    "JOIN notification_subscription AS s ON s.channel_id = c.id AND s.event_type = k.value) "
    "AND (:environment_id IS NULL OR c.environment_scope = 'all' OR EXISTS ("
    "SELECT 1 FROM notification_channel_environment AS e "
    "WHERE e.channel_id = c.id AND e.environment_id = :environment_id))), "
    "held AS ("
    "SELECT channel_id, event_type FROM candidate "
    "WHERE event_type IN (SELECT value FROM json_each(:capped)) "
    "AND (SELECT count(*) FROM notification_outbox AS o "
    "WHERE o.channel_id = candidate.channel_id AND o.event_type = candidate.event_type) "
    ">= :cap) "
)

# `WHERE true` resolves SQLite's ambiguity between a WHERE clause and an upsert after a SELECT.
_HOLD_BACK = (
    "INSERT INTO notification_unsent_count (channel_id, event_type, count) "
    f"{_CANDIDATES}"
    "SELECT channel_id, event_type, 1 FROM held WHERE true "
    "ON CONFLICT (channel_id, event_type) DO UPDATE SET count = count + 1"
)

_ENQUEUE = (
    "INSERT INTO notification_outbox (channel_id, event_id, event_type, next_attempt_at, "
    "created_at) "
    f"{_CANDIDATES}"
    "SELECT channel_id, :event_id, event_type, :now, :now FROM candidate "
    "WHERE NOT EXISTS (SELECT 1 FROM held WHERE held.channel_id = candidate.channel_id) "
    "AND (candidate.event_type IN (SELECT value FROM json_each(:capped))) = :capped_rows "
    "ON CONFLICT DO NOTHING"
)


@dataclass(frozen=True, slots=True)
class OutboxRow:
    """One delivery to one channel; `attempts` counts the tries already made."""

    id: int
    channel_id: int
    event_id: int
    event_type: str
    attempts: int
    next_attempt_at: str
    created_at: str


class NotificationOutboxRepository(ClockedRepository[OutboxRow]):
    """Queues and reads deliveries; rows leave only by delivery, final failure or a lost match."""

    def _map_row(self, row: sqlite3.Row) -> OutboxRow:
        return OutboxRow(
            id=int(row["id"]),
            channel_id=int(row["channel_id"]),
            event_id=int(row["event_id"]),
            event_type=str(row["event_type"]),
            attempts=int(row["attempts"]),
            next_attempt_at=str(row["next_attempt_at"]),
            created_at=str(row["created_at"]),
        )

    async def enqueue(
        self,
        event_id: int,
        event_types: Sequence[str],
        environment_id: int | None,
        *,
        capped: frozenset[str] = frozenset(),
    ) -> int:
        """Queue the event for each channel that wants it; return the uncapped rows queued."""
        if not self._session.in_transaction:
            raise RuntimeError("enqueue runs inside a transaction")
        if not event_types:
            return 0
        params = {
            "event_id": event_id,
            "keys": json.dumps(list(event_types)),
            "now": self._now(),
            "environment_id": environment_id,
            "capped": json.dumps(sorted(capped)),
            "cap": UNSENT_CAP,
        }
        if capped:
            await self._execute(_HOLD_BACK, params)
        uncapped = await self._execute(_ENQUEUE, params | {"capped_rows": 0})
        if capped:
            await self._execute(_ENQUEUE, params | {"capped_rows": 1})
        return max(uncapped.rowcount, 0)

    async def unsent_counts(self, channel_id: int) -> list[tuple[str, int]]:
        """List the events held back from a channel since its last message, by key."""
        rows = await self._session.fetch_limited(
            "SELECT event_type, count FROM notification_unsent_count WHERE channel_id = ? "
            "ORDER BY event_type LIMIT ?",
            (channel_id, MAX_UNSENT_KEYS),
            limit=MAX_UNSENT_KEYS,
        )
        return [(str(row["event_type"]), int(row["count"])) for row in rows]

    async def clear_unsent(self, channel_id: int, reported: Sequence[tuple[str, int]]) -> None:
        """Subtract the counts a delivered message reported; increments made since remain."""
        if not reported:
            return
        pairs = json.dumps([[event_type, count] for event_type, count in reported])
        await self._execute(
            "DELETE FROM notification_unsent_count WHERE channel_id = ? AND EXISTS ("
            "SELECT 1 FROM json_each(?) AS item "
            "WHERE json_extract(item.value, '$[0]') = notification_unsent_count.event_type "
            "AND notification_unsent_count.count <= json_extract(item.value, '$[1]'))",
            (channel_id, pairs),
        )
        await self._execute(
            "UPDATE notification_unsent_count SET count = count - ("
            "SELECT json_extract(item.value, '$[1]') FROM json_each(?) AS item "
            "WHERE json_extract(item.value, '$[0]') = notification_unsent_count.event_type) "
            "WHERE channel_id = ? AND event_type IN ("
            "SELECT json_extract(item.value, '$[0]') FROM json_each(?) AS item)",
            (pairs, channel_id, pairs),
        )

    async def due_channel_ids(self, *, limit: int, exclude: Collection[int] = ()) -> list[int]:
        """List up to limit channels with a row due now, the one waiting longest first."""
        rows = await self._session.fetch_limited(
            "SELECT channel_id FROM notification_outbox WHERE next_attempt_at <= ? "
            "AND channel_id NOT IN (SELECT value FROM json_each(?)) "
            "GROUP BY channel_id ORDER BY min(id) LIMIT ?",
            (self._now(), json.dumps(sorted(exclude)), limit),
            limit=limit,
        )
        return [int(row["channel_id"]) for row in rows]

    async def due_rows(
        self, channel_id: int, *, limit: int, capped: frozenset[str] = frozenset()
    ) -> list[OutboxRow]:
        """List up to limit of a channel's due rows, oldest first.

        Rows of an uncapped key come first; only a channel with none due gets rows of a capped key.
        """
        if not 1 <= limit <= MAX_ROWS_PER_CALL:
            raise ValueError(f"limit must be between 1 and {MAX_ROWS_PER_CALL}")
        for capped_rows in (0, 1):
            rows = await self._session.fetch_limited(
                f"{_SELECT} WHERE channel_id = ? AND next_attempt_at <= ? "
                "AND (event_type IN (SELECT value FROM json_each(?))) = ? ORDER BY id LIMIT ?",
                (channel_id, self._now(), json.dumps(sorted(capped)), capped_rows, limit),
                limit=limit,
            )
            if rows:
                return [self._map_row(row) for row in rows]
        return []

    async def delete(self, row_ids: Sequence[int]) -> int:
        """Remove rows that were delivered, failed finally or are unwanted; return how many went."""
        if not row_ids:
            return 0
        result = await self._execute(
            "DELETE FROM notification_outbox WHERE id IN (SELECT value FROM json_each(?))",
            (_ids(row_ids),),
        )
        return result.rowcount

    async def make_due(self, channel_id: int) -> None:
        """Make every queued row of a channel due now, so waiting ones keep their place."""
        now = self._now()
        await self._execute(
            "UPDATE notification_outbox SET next_attempt_at = ? "
            "WHERE channel_id = ? AND next_attempt_at > ?",
            (now, channel_id, now),
        )

    async def defer(self, row_ids: Sequence[int], next_attempt_at: datetime) -> int:
        """Count one failed try against rows and make them due again at next_attempt_at."""
        if not row_ids:
            return 0
        result = await self._execute(
            "UPDATE notification_outbox SET attempts = attempts + 1, next_attempt_at = ? "
            "WHERE id IN (SELECT value FROM json_each(?))",
            (format_timestamp(next_attempt_at), _ids(row_ids)),
        )
        return result.rowcount


def _ids(row_ids: Sequence[int]) -> str:
    if len(row_ids) > MAX_ROWS_PER_CALL:
        raise ValueError(f"at most {MAX_ROWS_PER_CALL} rows are changed at a time")
    return json.dumps(list(row_ids))
