"""The record of a recreate that is under way, and the recovery of one that was left open."""

import sqlite3
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import replace
from datetime import timedelta
from functools import partial
from typing import Final

from app.auth.errors import ProductError
from app.auth.principal import Principal
from app.db.engine import DatabaseError, Session, retry_busy
from app.db.repositories.activity_event import ActivityEventRepository, DetailValue
from app.db.repositories.automation_rule import AutomationRuleRepository
from app.db.repositories.clocked import parse_timestamp
from app.db.repositories.errors import RepositoryError
from app.db.repositories.open_recreate import OpenRecreate, OpenRecreateRepository
from app.db.repositories.resource_control import ResourceControlRepository
from app.db.repositories.user import UserRepository
from app.docker_engine.client import EngineClient
from app.docker_engine.errors import EngineError
from app.logging import get_logger
from app.services.access import ResourceKey
from app.services.activity import Actor, SubsystemActor, UserActor
from app.services.container_names import display_name
from app.services.container_provisioning import (
    ControlStep,
    Copy,
    Failure,
    ProvisioningBase,
    RecreateRun,
    Transfer,
)
from app.services.critical_sections import ShuttingDown
from app.services.environment_pass import system_pass
from app.services.network_joiners import joins_by_id, list_joiners
from app.services.object_inspector import EnvironmentUnavailable
from app.services.object_locks import LockHolder, ObjectBusy, ObjectKey, ObjectLockRegistry
from app.services.recreate_settlement import (
    DEFAULT_STOP_SECONDS,
    Forbids,
    RecreateSettler,
    SettleFinding,
    Settlement,
)

logger = get_logger(__name__)

RECREATED_ACTION: Final = "container_recreated"

RECOVERED_RESTORED: Final = "The recreate was interrupted. The original container was restored."

RECOVERY_REFUSED: Final = (
    "The recreate was interrupted and what it left was not put back. Nothing more was changed."
)

RECOVERED_LEFT: Final[Mapping[SettleFinding, str]] = {
    "replacement_runs": (
        "The recreate was interrupted. The new container is running and was left in place, and the "
        "original was kept."
    ),
    "host_unanswered": (
        "The recreate was interrupted and the Docker host does not answer. It is tried again once "
        "the host answers."
    ),
}

CONFIRM_RESTORED: Final = "confirm: restored"
CONFIRM_KEPT: Final = "confirm: original kept"
CONFIRM_AFTER: Final = timedelta(minutes=2)

# The activity log is kept for at least seven days, so later it no longer shows who acted.
MAX_LATE_AGE: Final = timedelta(days=6)


def actor_of_entry(entry: OpenRecreate) -> Actor:
    """Return the user or the automation run whose recreate the entry records."""
    if entry.subsystem is not None:
        return SubsystemActor(entry.subsystem, entry.rule_id, entry.job_run_id, entry.rule_name)
    if entry.actor_user_id is None:
        raise ValueError("an open recreate names a user or a subsystem")
    return UserActor(entry.actor_user_id)


def owned_by(entry: OpenRecreate, actor: Actor) -> OpenRecreate:
    """Return the entry carrying the actor the recreate is recorded under."""
    if isinstance(actor, UserActor):
        return replace(entry, actor_user_id=actor.user_id)
    return replace(
        entry,
        subsystem=actor.name,
        rule_id=actor.rule_id,
        rule_name=actor.rule_name,
        job_run_id=actor.job_run_id,
    )


def left_detail(settlement: Settlement) -> dict[str, DetailValue]:
    """Return what a row says about containers a recovery left as they were."""
    detail: dict[str, DetailValue] = {"recovery": settlement.finding}
    if settlement.left:
        detail["containers_left"] = settlement.left
    if settlement.step is not None:
        detail["rollback_step"] = settlement.step
    return detail


class RecreateRecovery(ProvisioningBase):
    """Keeps the open entry of each recreate and settles entries that outlived theirs."""

    async def _open_entry(self, run: RecreateRun, entry: OpenRecreate) -> None:
        """Store the entry before the first change; a failure here stops the recreate."""
        await self._with_entries(lambda entries: entries.open_recreate(entry))
        run.entry = entry

    async def _note_replacement(
        self,
        run: RecreateRun,
        replacement_id: str,
        *,
        replaced: bool = False,
        start_sent_at: str | None = None,
    ) -> None:
        if run.entry is None:
            return
        entry = replace(
            run.entry,
            replacement_id=replacement_id,
            replaced=replaced,
            start_sent_at=start_sent_at or run.entry.start_sent_at,
        )
        run.entry = entry
        await self._quietly(entry, lambda entries: entries.note_replacement(entry))

    async def _close_entry(self, run: RecreateRun) -> None:
        """End the entry, or leave it for one more look when a step's effect may still come."""
        entry, run.entry = run.entry, None
        if entry is None:
            return
        if not run.unsure:
            await self._forget_entry(entry)
            return
        said = CONFIRM_KEPT if entry.replaced else CONFIRM_RESTORED
        await self._quietly(
            entry,
            lambda entries: entries.note_reported(entry.environment_id, entry.container_id, said),
        )

    async def _forget_entry(self, entry: OpenRecreate) -> None:
        await self._quietly(
            entry, lambda entries: entries.close_recreate(entry.environment_id, entry.container_id)
        )

    async def _note_reported(self, entry: OpenRecreate, settlement: Settlement) -> None:
        await self._quietly(
            entry,
            lambda entries: entries.note_reported(
                entry.environment_id, entry.container_id, _report_of(settlement)
            ),
        )

    async def _with_entries(
        self, work: Callable[[OpenRecreateRepository], Awaitable[None]]
    ) -> None:
        async with self._database.session() as db:
            await retry_busy(partial(work, OpenRecreateRepository(db, self._clock)))

    async def _quietly(
        self, entry: OpenRecreate, work: Callable[[OpenRecreateRepository], Awaitable[None]]
    ) -> None:
        """Update the entry; a failure is logged, as the host has already been changed."""
        try:
            await self._with_entries(work)
        except (sqlite3.Error, DatabaseError, RepositoryError) as error:
            logger.error(
                "open_recreate_write_failed",
                extra={
                    "environment_id": entry.environment_id,
                    "container_id": entry.container_id,
                    "error": type(error).__name__,
                },
                exc_info=error,
            )

    def _settler(
        self,
        client: EngineClient,
        entry: OpenRecreate,
        *,
        stop_age: float | None = None,
        forbids: Forbids | None = None,
    ) -> RecreateSettler:
        return RecreateSettler(
            client,
            entry,
            sleep=self._sleep,
            monotonic=self._monotonic,
            give_up=lambda: self._sections.closing,
            stop_age=stop_age,
            forbids=forbids,
        )

    async def settle_left_open(
        self, environment_id: int, *, rule_id: int | None = None
    ) -> tuple[Settlement, ...]:
        """Settle the recreates left open in the environment, those of one rule when it is given.

        They are settled one after the other, each under its containers' locks. One that is busy,
        or whose recreate is still running, is left for later. The rows are written under the actor
        whose recreate it was. An entry that fails is logged and the next one follows; a host that
        does not answer ends the pass.
        """
        async with self._database.session() as db:
            entries = await OpenRecreateRepository(db, self._clock).list_open(
                environment_id=environment_id, rule_id=rule_id
            )
        settled: list[Settlement] = []
        for entry in entries:
            if self._sections.closing:
                break
            if self._sections.working_on(recreate_key(environment_id, entry.container_id)):
                continue
            try:
                async with hold_entries(self._locks, [entry]):
                    settlement = await self.settle_entry(entry)
            except ObjectBusy:
                continue
            except ShuttingDown:
                break
            except Exception as error:
                log_unsettled(entry, error)
                continue
            if settlement is None:
                continue
            settled.append(settlement)
            if settlement.finding == "host_unanswered":
                break
        return tuple(settled)

    async def settle_entry(self, entry: OpenRecreate) -> Settlement | None:
        """Settle one open recreate whose call is over, and write its row.

        The caller holds the locks of both containers. None when the entry ended, or recorded
        another replacement, since it was read. Every end closes the entry but a host that does
        not answer; a finding the last row already gave is not written again.
        """
        async with self._database.session() as db:
            current = await OpenRecreateRepository(db, self._clock).get_open(
                entry.environment_id, entry.container_id
            )
        if current is None or current.replacement_id != entry.replacement_id:
            return None
        entry = current
        if self._is_early(entry):
            return None
        joiners: list[str] = []
        with self._sections.enter("recovery of a recreate"):
            try:
                client = await self._hosts.client(system_pass(entry.environment_id))
            except ProductError as error:
                logger.warning(
                    "open_recreate_host_unavailable",
                    extra={
                        "environment_id": entry.environment_id,
                        "container_id": entry.container_id,
                        "error": type(error).__name__,
                    },
                )
                settlement = Settlement("uncertain", "host_unanswered", None)
            else:
                settlement = await self._settler(
                    client, entry, stop_age=self._age(entry), forbids=partial(self._forbids, entry)
                ).settle()
                if settlement.end == "completed" or settlement.finding == "replacement_runs":
                    joiners = await self._joiners_of(client, entry)
            await self._write_recovery(entry, settlement, joiners)
        self._inspector.forget(entry.environment_id, entry.container_id)
        return settlement

    def _is_early(self, entry: OpenRecreate) -> bool:
        """Report whether an effect that a finished recreate left open can still be expected."""
        stop = max(0, DEFAULT_STOP_SECONDS if entry.stop_timeout is None else entry.stop_timeout)
        due = stop + CONFIRM_AFTER.total_seconds()
        return entry.reported in (CONFIRM_RESTORED, CONFIRM_KEPT) and self._age(entry) < due

    async def _confirmed(self, entry: OpenRecreate, settlement: Settlement) -> bool:
        """Report whether the last event still says what is on the host, or others changed it."""
        if settlement.finding == "host_unanswered":
            return False
        if entry.reported == CONFIRM_RESTORED and settlement.end == "restored":
            return not settlement.acted
        if entry.reported == CONFIRM_KEPT and settlement.end == "completed":
            return settlement.reading is not None and settlement.reading.original is not None
        return entry.reported in (CONFIRM_RESTORED, CONFIRM_KEPT) and (
            await self._forbids(entry) == "acted_on"
        )

    def _age(self, entry: OpenRecreate) -> float:
        return max(0.0, (self._clock() - parse_timestamp(entry.opened_at)).total_seconds())

    async def _forbids(self, entry: OpenRecreate) -> SettleFinding | None:
        """Return why the containers may not be changed on this recreate's behalf any more."""
        if self._age(entry) > MAX_LATE_AGE.total_seconds():
            return "too_old"
        async with self._database.session() as db:
            events = ActivityEventRepository(db, self._clock)
            own = actor_of_entry(entry)
            if await events.acted_on_since(
                entry.environment_id,
                original=entry.container_id,
                replacement=entry.replacement_id,
                stack=entry.stack,
                since=entry.opened_at,
                own_user_id=own.user_id if isinstance(own, UserActor) else None,
                own_subsystem=own.name if isinstance(own, SubsystemActor) else None,
                own_rule_id=own.rule_id if isinstance(own, SubsystemActor) else None,
            ):
                return "acted_on"
            controls = ResourceControlRepository(db, self._clock)
            control = await controls.get_for(entry.environment_id, "container", entry.container_id)
            given = entry.replacement_id is not None and await controls.get_for(
                entry.environment_id, "container", entry.replacement_id
            )
            if given or (control is not None and control.updated_at > entry.opened_at):
                return "access_changed"
            requester = await self._requester(db, entry)
        if requester is None:
            return "not_permitted"
        self._authoriser.forget_decisions()
        try:
            await self._authoriser.require_access(
                requester,
                ResourceKey(entry.environment_id, "container", entry.container_id),
                "write",
            )
        except EnvironmentUnavailable:
            return "host_unanswered"
        except ProductError:
            return "not_permitted"
        return None

    async def _requester(self, db: Session, entry: OpenRecreate) -> Principal | None:
        """Return the user, or the rule's owner, as they stand now; None when they may not act."""
        user_id = entry.actor_user_id
        if entry.subsystem is not None:
            if entry.rule_id is None:
                return None
            rule = await AutomationRuleRepository(db, self._clock).get(entry.rule_id)
            if (
                rule is None
                or not rule.is_enabled
                or rule.subsystem != entry.subsystem
                or rule.created_at > entry.opened_at
                or (
                    rule.paused_until is not None
                    and parse_timestamp(rule.paused_until) > self._clock()
                )
            ):
                return None
            user_id = rule.created_by_user_id
        user = None if user_id is None else await UserRepository(db, self._clock).get(user_id)
        if user is None or not user.is_enabled:
            return None
        return Principal(user.id, user.username, user.role)

    async def _joiners_of(self, client: EngineClient, entry: OpenRecreate) -> list[str]:
        """Name the containers that still join the network of the original by its id."""
        try:
            rows = await list_joiners(client, entry.container_id, entry.name, all=True)
        except EngineError as error:
            logger.warning(
                "container_joiners_unread",
                extra={"environment_id": entry.environment_id, "error": type(error).__name__},
            )
            return []
        return sorted(
            display_name(row.names, row.id)
            for row in rows
            if joins_by_id(row.network_mode, entry.container_id)
        )

    async def _write_recovery(
        self, entry: OpenRecreate, settlement: Settlement, joiners: Sequence[str]
    ) -> None:
        detail: dict[str, DetailValue] = {
            "name": entry.name,
            "interrupted": True,
            "settled_late": True,
        }
        if entry.replacement_id is not None:
            detail["new_container_id"] = entry.replacement_id
        if joiners:
            detail["joiners_left"] = ", ".join(joiners)
        unanswered = settlement.finding == "host_unanswered"
        if await self._confirmed(entry, settlement):
            await self._forget_entry(entry)
            return
        failure: Failure | None = None
        control: ControlStep | None = None
        match settlement.end:
            case "restored":
                detail["rolled_back"] = True
                failure = Failure("interrupted", RECOVERED_RESTORED)
            case "completed":
                control = await self._surviving_control(entry, settlement, detail)
            case "uncertain":
                if entry.reported is not None and unanswered:
                    return
                if entry.reported == _report_of(settlement):
                    await self._forget_entry(entry)
                    return
                detail["rollback_failed"] = True
                detail.update(left_detail(settlement))
                failure = Failure(
                    "outcome_unknown", RECOVERED_LEFT.get(settlement.finding, RECOVERY_REFUSED)
                )
        written = await self._write_apart(
            actor_of_entry(entry),
            action=RECREATED_ACTION,
            environment_id=entry.environment_id,
            target_id=entry.container_id,
            detail=detail,
            failure=failure,
            control=control,
        )
        if not written:
            return
        if unanswered:
            await self._note_reported(entry, settlement)
        else:
            await self._forget_entry(entry)

    async def _surviving_control(
        self, entry: OpenRecreate, settlement: Settlement, detail: dict[str, DetailValue]
    ) -> ControlStep | None:
        """Return the step that puts the replacement under the original's access control."""
        if entry.replacement_id is None or settlement.reading is None:
            raise RuntimeError("a completed recreate has a replacement and a reading")
        original, replacement = settlement.reading.original, settlement.reading.replacement
        detail["old_removed"] = original is None
        if original is not None:
            detail["kept_as"] = original.name
        if replacement is not None and entry.was_live and not replacement.live:
            detail["containers_left"] = settlement.left
        old = ResourceKey(entry.environment_id, "container", entry.container_id)
        new = ResourceKey(entry.environment_id, "container", entry.replacement_id)
        async with self._database.session() as db:
            controls = ResourceControlRepository(db, self._clock)
            if await controls.get_for(new.environment_id, "container", new.resource_id):
                return None
        return Transfer(old, new) if original is None else Copy(old, new)


def recreate_key(environment_id: int, container_id: str) -> tuple[str, int, str]:
    """Name the recreate of a container among the process's critical sections."""
    return ("recreate", environment_id, container_id)


@asynccontextmanager
async def hold_entries(
    locks: ObjectLockRegistry, entries: Sequence[OpenRecreate]
) -> AsyncIterator[None]:
    """Hold every original and recorded replacement without waiting; ObjectBusy when one is taken.

    A container that several entries name is held once.
    """
    async with AsyncExitStack() as held:
        taken: set[ObjectKey] = set()
        for entry in entries:
            holder = LockHolder(actor_of_entry(entry), entry.subsystem or "dockmin", "recreate")
            for container_id in (entry.container_id, entry.replacement_id):
                if container_id is None:
                    continue
                key = ObjectKey(entry.environment_id, "container", container_id)
                if key not in taken:
                    await held.enter_async_context(locks.hold(key, holder))
                    taken |= {key}
        yield


def log_unsettled(entry: OpenRecreate, error: Exception) -> None:
    logger.error(
        "open_recreate_not_settled",
        extra={
            "environment_id": entry.environment_id,
            "container_id": entry.container_id,
            "error": type(error).__name__,
        },
        exc_info=error,
    )


def _report_of(settlement: Settlement) -> str:
    return f"{settlement.finding}: {settlement.left}"
