"""Repository for updater_hold: what keeps an updating rule from trying a target again."""

import json
import sqlite3
from collections.abc import Collection
from dataclasses import dataclass
from typing import Final, Literal

from app.db.repositories.clocked import ClockedRepository
from app.db.repositories.errors import constraints_as_domain_errors

type HoldKind = Literal[
    "credential_refusal",
    "rollback",
    "recreate_refusal",
    "redeploy_refusal",
    "update_refusal",
    "force_update_refusal",
    "renewal_refusal",
]
type HoldTargetType = Literal["container", "service", "stack"]
type RefusedReference = tuple[str, str | None]

HOLD_KINDS: Final = 7
MAX_HELD_CONTAINERS: Final = 500
_COLUMNS: Final = (
    "kind, held_at, is_known, reason, refusals, digest, image_id, awaits_swarm_rollback"
)
_TARGET: Final = "rule_id = ? AND environment_id = ? AND target_type = ? AND target_id = ?"


@dataclass(frozen=True, slots=True)
class HoldTarget:
    """One object as one rule holds it; a stack's id is its name as the rule's runs record it."""

    rule_id: int
    environment_id: int
    target_type: HoldTargetType
    target_id: str


@dataclass(frozen=True, slots=True)
class Hold:
    """Why a target is held and what a run compares before it tries the target again.

    `is_known` is false when what the hold compares could not be read; it then holds whatever a
    run would do. `awaits_swarm_rollback` holds only while Swarm shows a rollback of the target.
    """

    kind: HoldKind
    is_known: bool = True
    reason: str | None = None
    refusals: tuple[RefusedReference, ...] = ()
    digest: str | None = None
    image_id: str | None = None
    awaits_swarm_rollback: bool = False


@dataclass(frozen=True, slots=True)
class StoredHold:
    """A hold with the stored UTC time of the event that started it."""

    hold: Hold
    held_at: str


class UpdaterHoldRepository(ClockedRepository[StoredHold]):
    """Reads and writes holds, at most one of each kind per target; they go with the rule."""

    def _map_row(self, row: sqlite3.Row) -> StoredHold:
        refusals = () if row["refusals"] is None else json.loads(row["refusals"])
        return StoredHold(
            Hold(
                kind=row["kind"],
                is_known=bool(row["is_known"]),
                reason=row["reason"],
                refusals=tuple((reference, reason) for reference, reason in refusals),
                digest=row["digest"],
                image_id=row["image_id"],
                awaits_swarm_rollback=bool(row["awaits_swarm_rollback"]),
            ),
            held_at=str(row["held_at"]),
        )

    async def find(self, target: HoldTarget) -> dict[HoldKind, StoredHold]:
        """Return the target's holds by kind."""
        rows = await self._session.fetch_limited(
            f"SELECT {_COLUMNS} FROM updater_hold WHERE {_TARGET}", _key(target), limit=HOLD_KINDS
        )
        return {stored.hold.kind: stored for stored in map(self._map_row, rows)}

    async def put(self, target: HoldTarget, hold: Hold) -> None:
        """Hold the target from now, replacing a hold of the same kind.

        Raises MissingReferenceError when the rule or the environment does not exist.
        """
        with constraints_as_domain_errors("updater hold"):
            await self._execute(
                "INSERT INTO updater_hold (rule_id, environment_id, target_type, target_id, "
                f"{_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (rule_id, environment_id, target_type, target_id, kind) "
                "DO UPDATE SET held_at = excluded.held_at, is_known = excluded.is_known, "
                "reason = excluded.reason, refusals = excluded.refusals, "
                "digest = excluded.digest, image_id = excluded.image_id, "
                "awaits_swarm_rollback = excluded.awaits_swarm_rollback",
                (
                    *_key(target),
                    hold.kind,
                    self._now(),
                    int(hold.is_known),
                    hold.reason,
                    json.dumps(hold.refusals) if hold.refusals else None,
                    hold.digest,
                    hold.image_id,
                    int(hold.awaits_swarm_rollback),
                ),
            )

    async def end_hold(self, target: HoldTarget, kinds: Collection[HoldKind]) -> None:
        """End the target's holds of the given kinds."""
        await self._execute(
            f"DELETE FROM updater_hold WHERE {_TARGET} "
            "AND kind IN (SELECT value FROM json_each(?))",
            (*_key(target), json.dumps(sorted(kinds))),
        )

    async def held_containers(self, rule_id: int, environment_id: int) -> frozenset[str]:
        """Return the ids of containers the rule holds, at most 500."""
        rows = await self._session.fetch_limited(
            "SELECT DISTINCT target_id FROM updater_hold "
            "WHERE rule_id = ? AND environment_id = ? AND target_type = 'container'",
            (rule_id, environment_id),
            limit=MAX_HELD_CONTAINERS,
        )
        return frozenset(str(row["target_id"]) for row in rows)

    async def end_containers(
        self, rule_id: int, environment_id: int, container_ids: Collection[str]
    ) -> None:
        """End every hold of the rule on the given containers."""
        await self._execute(
            "DELETE FROM updater_hold WHERE rule_id = ? AND environment_id = ? "
            "AND target_type = 'container' AND target_id IN (SELECT value FROM json_each(?))",
            (rule_id, environment_id, json.dumps(sorted(container_ids))),
        )

    async def clear_rollbacks(self, rule_id: int, target_types: Collection[HoldTargetType]) -> None:
        """End the rule's rollback holds on every target of the given types."""
        await self._execute(
            "DELETE FROM updater_hold WHERE rule_id = ? AND kind = 'rollback' "
            "AND target_type IN (SELECT value FROM json_each(?))",
            (rule_id, json.dumps(sorted(target_types))),
        )


def _key(target: HoldTarget) -> tuple[int, int, str, str]:
    return target.rule_id, target.environment_id, target.target_type, target.target_id
