"""Which of an updating rule's holds an edit of the rule ends."""

import json
from typing import Any, Final

from app.db.engine import Session
from app.db.repositories.automation_rule import AutomationRule
from app.db.repositories.clocked import Clock
from app.db.repositories.updater_hold import HoldTargetType, UpdaterHoldRepository

HOLDING_SUBSYSTEMS: Final = frozenset({"container-updater", "webhook-receiver"})
_VERIFIES: Final[dict[HoldTargetType, tuple[str, ...]]] = {
    "container": ("verify_seconds", "require_healthy"),
    "service": ("verify_seconds",),
}


def reverified_targets(before: str, after: str) -> frozenset[HoldTargetType]:
    """Return the target types whose updates are judged differently under the new parameters."""
    old, new = _object(before), _object(after)
    return frozenset(
        target_type
        for target_type, keys in _VERIFIES.items()
        if any(old.get(key) != new.get(key) for key in keys)
    )


async def release_rollbacks(
    db: Session, clock: Clock, rule: AutomationRule, before: str, after: str
) -> None:
    """End the rollback holds whose verification the edit changes, in the edit's transaction.

    `before` and `after` are the rule's parameters in canonical form.
    """
    if rule.subsystem not in HOLDING_SUBSYSTEMS:
        return
    target_types = reverified_targets(before, after)
    if target_types:
        await UpdaterHoldRepository(db, clock).clear_rollbacks(rule.id, target_types)


def _object(text: str) -> dict[str, Any]:
    try:
        loaded = json.loads(text)
    except ValueError:
        return {}
    return loaded if isinstance(loaded, dict) else {}
