"""The holds of an updating rule: what starts one, what a run compares and what ends it."""

import asyncio
from collections.abc import AsyncIterator, Collection, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from functools import partial
from types import MappingProxyType
from typing import Final

from app.db.engine import Database, retry_busy
from app.db.repositories.activity_event import ActivityEventRepository
from app.db.repositories.clocked import parse_timestamp
from app.db.repositories.updater_hold import (
    Hold,
    HoldKind,
    HoldTarget,
    HoldTargetType,
    RefusedReference,
    StoredHold,
    UpdaterHoldRepository,
)
from app.docker_engine.client import EngineClient
from app.docker_engine.errors import EngineError
from app.logging import get_logger
from app.services.activity import completed
from app.services.image_bindings import bare_image_id
from app.subsystems.base import RecordedRow, RuleEventRecorder, RunContext

logger = get_logger(__name__)

REFUSED_ACTION: Final = "image_update_refused"
RECREATED_ACTION: Final = "container_recreated"
REDEPLOYED_ACTION: Final = "stack_redeployed"
SERVICE_UPDATED_ACTION: Final = "service_updated"
FORCE_UPDATED_ACTION: Final = "service_force_updated"
REFRESHED_ACTION: Final = "service_credentials_refreshed"
SIGNATURE_LIMIT: Final = 400

PERMANENT_REFUSALS: Final = frozenset({"restricted_option", "not_recreatable", "invalid"})
COMPOSE_REFUSED_FOR_GOOD: Final = frozenset({"restricted", "refused_construct", "invalid"})
STACK_REFUSED_FOR_GOOD: Final = frozenset({"would_remove", "would_create", "drifted", "restricted"})
SERVICE_REFUSED_FOR_GOOD: Final = frozenset({"restricted"})
REFRESH_REFUSED_FOR_GOOD: Final = frozenset({"legacy_networks"})


@dataclass(frozen=True, slots=True)
class _Attempt:
    """What a row of one action means: the holds it ends, and the failures it holds for."""

    ends: frozenset[HoldKind]
    refusal: HoldKind
    lasting: frozenset[str]


_ATTEMPTS: Final[Mapping[str, _Attempt]] = MappingProxyType(
    {
        RECREATED_ACTION: _Attempt(
            frozenset({"credential_refusal", "rollback", "recreate_refusal"}),
            "recreate_refusal",
            PERMANENT_REFUSALS,
        ),
        REDEPLOYED_ACTION: _Attempt(
            frozenset({"credential_refusal", "rollback", "redeploy_refusal"}),
            "redeploy_refusal",
            COMPOSE_REFUSED_FOR_GOOD | STACK_REFUSED_FOR_GOOD,
        ),
        SERVICE_UPDATED_ACTION: _Attempt(
            frozenset({"credential_refusal", "rollback", "update_refusal"}),
            "update_refusal",
            SERVICE_REFUSED_FOR_GOOD,
        ),
        FORCE_UPDATED_ACTION: _Attempt(
            frozenset({"force_update_refusal"}), "force_update_refusal", SERVICE_REFUSED_FOR_GOOD
        ),
        REFRESHED_ACTION: _Attempt(
            frozenset({"credential_refusal", "renewal_refusal"}),
            "renewal_refusal",
            REFRESH_REFUSED_FOR_GOOD,
        ),
    }
)
_TARGET_TYPES: Final[Mapping[str, HoldTargetType]] = MappingProxyType(
    {"container": "container", "service": "service", "stack": "stack"}
)


def refusal_signature(refusals: Sequence[RefusedReference]) -> str:
    """Return the text that says which references were refused and why; equal text, same refusal.

    A reference without a reason was cut from a longer text, and stands last.
    """
    ordered = sorted(refusals, key=lambda item: (item[1] is None, item[0], item[1] or ""))
    return ",".join(
        reference if reason is None else f"{reference}={reason}" for reference, reason in ordered
    )[:SIGNATURE_LIMIT]


@dataclass(slots=True)
class HoldKeeper:
    """Reads and writes the holds of the rule one run belongs to.

    An attempt recorded through the run's recorder ends and starts holds in the transaction that
    writes its row. `awaits_rollback` names the stacks whose redeploy Swarm may roll back.
    """

    context: RunContext
    database: Database
    rule_id: int
    environment_id: int
    awaits_rollback: set[str] = field(default_factory=set)

    def follow_run(self) -> None:
        """Settle holds from every row the run's recorder writes from now on."""
        recorder = self.context.activity
        if not isinstance(recorder, RuleEventRecorder):
            raise TypeError("holds follow the recorder of a run")
        recorder.follow(self._follow)

    def target(self, target_type: HoldTargetType, target_id: str) -> HoldTarget:
        """Name one object as this rule holds it."""
        return HoldTarget(self.rule_id, self.environment_id, target_type, target_id)

    async def _follow(self, row: RecordedRow) -> None:
        attempt = _ATTEMPTS.get(row.action)
        target_type = _TARGET_TYPES.get(row.target_type)
        if (
            attempt is None
            or target_type is None
            or row.target_id is None
            or row.environment_id != self.environment_id
        ):
            return
        holds = UpdaterHoldRepository(self.context.db, self.context.clock)
        target = self.target(target_type, row.target_id)
        await holds.end_hold(target, attempt.ends)
        if row.result == "failure" and row.reason in attempt.lasting:
            await holds.put(target, Hold(attempt.refusal, reason=row.reason))
        if target_type == "stack" and row.target_id in self.awaits_rollback:
            await holds.put(target, Hold("rollback", awaits_swarm_rollback=True))

    async def start_hold(self, target: HoldTarget, hold: Hold) -> None:
        """Hold the target from now; completes although the caller is cancelled.

        Uses its own session, so it must not be called inside a transaction. A hold that cannot be
        written is logged.
        """
        await completed(self._write(target, hold))

    async def _write(self, target: HoldTarget, hold: Hold) -> None:
        try:
            async with self.database.session() as db:
                holds = UpdaterHoldRepository(db, self.context.clock)
                await retry_busy(partial(holds.put, target, hold))
        except Exception as error:
            logger.error(
                "updater_hold_write_failed",
                extra={
                    "rule_id": target.rule_id,
                    "environment_id": target.environment_id,
                    "target_type": target.target_type,
                    "target_id": target.target_id,
                    "kind": hold.kind,
                    "error": type(error).__name__,
                },
                exc_info=error,
            )

    @asynccontextmanager
    async def holding(self, target: HoldTarget, hold: Hold) -> AsyncIterator[None]:
        """Hold the target before the block, and again from the block's end."""
        await self.start_hold(target, hold)
        try:
            yield
        except asyncio.CancelledError:
            raise
        except BaseException:
            await self.start_hold(target, hold)
            raise
        await self.start_hold(target, hold)

    async def drop_gone(self, client: EngineClient) -> None:
        """End the holds of containers the host no longer has; a container id is never reused."""
        holds = UpdaterHoldRepository(self.context.db, self.context.clock)
        held = await holds.held_containers(self.rule_id, self.environment_id)
        if not held:
            return
        try:
            present = await client.containers.list_ids(all=True)
        except EngineError as error:
            logger.warning(
                "updater_holds_not_checked",
                extra={"environment_id": self.environment_id, "error": type(error).__name__},
            )
            return
        if gone := held - present:
            await retry_busy(partial(holds.end_containers, self.rule_id, self.environment_id, gone))

    async def _stored(self, target: HoldTarget, kind: HoldKind) -> StoredHold | None:
        holds = UpdaterHoldRepository(self.context.db, self.context.clock)
        return (await holds.find(target)).get(kind)

    async def refuses(self, target: HoldTarget, refusals: Sequence[RefusedReference]) -> bool:
        """Report whether the target is already refused for the same references and reasons."""
        stored = await self._stored(target, "credential_refusal")
        if stored is None:
            return False
        hold = stored.hold
        if hold.is_known and refusal_signature(hold.refusals) != refusal_signature(refusals):
            return False
        return not await self._released(target, stored)

    async def refuses_reference(self, target: HoldTarget, reference: str) -> bool:
        """Report whether the target is already refused for this reference, whatever the reason."""
        stored = await self._stored(target, "credential_refusal")
        if stored is None:
            return False
        hold = stored.hold
        named = ",".join(name for name, _ in hold.refusals)[:SIGNATURE_LIMIT]
        if hold.is_known and named != reference[:SIGNATURE_LIMIT]:
            return False
        return not await self._released(target, stored)

    async def standing_refusal(self, target: HoldTarget) -> tuple[RefusedReference, ...] | None:
        """Return what the target is refused for, or None; a reason is None when it is not known."""
        stored = await self._stored(target, "credential_refusal")
        if stored is None or await self._released(target, stored):
            return None
        hold = stored.hold
        if not hold.is_known or len(refusal_signature(hold.refusals)) >= SIGNATURE_LIMIT:
            return (("", None),)
        return hold.refusals

    async def refused_for_good(
        self,
        target: HoldTarget,
        kind: HoldKind,
        reasons: Collection[str],
        *,
        members: Sequence[tuple[str, str]] = (),
    ) -> bool:
        """Report whether the rule's last attempt of this kind failed for one of the reasons.

        A user's action on the target, or on a `members` object given as (type, id), releases it.
        """
        stored = await self._stored(target, kind)
        if stored is None or (stored.hold.is_known and stored.hold.reason not in reasons):
            return False
        return not await self._released(target, stored, also=members)

    async def rolled_back(
        self,
        target: HoldTarget,
        *,
        digest: str | None = None,
        image_id: str | None = None,
        in_swarm_rollback: bool = False,
    ) -> bool:
        """Report whether the last update of the target to this digest or image was undone.

        `in_swarm_rollback` says whether Swarm shows a rollback of the target now.
        """
        stored = await self._stored(target, "rollback")
        if stored is None:
            return False
        hold = stored.hold
        if hold.awaits_swarm_rollback and not in_swarm_rollback:
            return False
        if hold.is_known:
            same_digest = digest is not None and hold.digest == digest
            same_image = image_id is not None and bare_image_id(hold.image_id or "") == image_id
            if not (same_digest or same_image):
                return False
        return not await self._released(target, stored)

    async def redeployed(self, target: HoldTarget) -> StoredHold | None:
        """Return the record of the stack's last redeploy, which Swarm may have rolled back."""
        return await self._stored(target, "rollback")

    async def released_by_user(
        self, target: HoldTarget, stored: StoredHold, members: Sequence[tuple[str, str]]
    ) -> bool:
        """Report whether a user acted on the target or a member after the hold started."""
        return await self._released(target, stored, also=members)

    async def _released(
        self, target: HoldTarget, stored: StoredHold, *, also: Sequence[tuple[str, str]] = ()
    ) -> bool:
        events = ActivityEventRepository(self.context.db)
        at = parse_timestamp(stored.held_at)
        for kind, identifier in ((target.target_type, target.target_id), *also):
            acted = await events.latest_user_action(
                target.environment_id, kind, identifier, stored.held_at
            )
            if acted is not None and parse_timestamp(acted) > at:
                return True
        return False
