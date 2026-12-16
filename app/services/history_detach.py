"""Detach the activity history of an environment or a rule in batches, ahead of its deletion."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import partial
from typing import Final

from app.auth.principal import Principal
from app.db.engine import Session, retry_busy
from app.db.repositories.activity_event import (
    HISTORY_LINKS,
    ActivityEventRepository,
    HistoryOwner,
)
from app.db.repositories.clocked import Clock
from app.db.repositories.user import UserRepository
from app.scheduler.loop import SchedulerBusy
from app.services.activity import current_audit
from app.services.critical_sections import CriticalSections

DETACH_BATCH: Final = 2_000
ALREADY_DELETING: Final = "It is already being deleted."
STOPPED: Final = "dockmin is shutting down, so it was not deleted."
NOT_PERMITTED: Final = "Your account may no longer delete it."


class DeletionInProgress(SchedulerBusy):
    """Another deletion of the same environment or rule has not ended."""

    def __init__(self) -> None:
        super().__init__(ALREADY_DELETING)


class DeletionStopped(SchedulerBusy):
    """A deletion ended before its last step; what it names still exists."""


class _Deletions(set[tuple[HistoryOwner, int]]):
    """The environments and rules being deleted, shared by every session of a database."""


def detached_note(detached: int) -> str:
    """Say what a deletion that was refused at its last step has already changed."""
    if not detached:
        return ""
    return (
        f" {detached:,} activity entries are already detached from it. Delete it again to finish."
    )


class HistoryDetacher:
    """Guards one deletion at a time of an environment or a rule and detaches its history."""

    def __init__(
        self,
        db: Session,
        clock: Clock,
        *,
        sections: CriticalSections | None = None,
        batch: int = DETACH_BATCH,
    ) -> None:
        self._db = db
        self._events = ActivityEventRepository(db, clock)
        self._users = UserRepository(db, clock)
        self._sections = CriticalSections() if sections is None else sections
        self._batch = batch

    @property
    def closing(self) -> bool:
        """Report whether the process is closing, so that no deletion may start."""
        return self._sections.closing

    async def count(self, owner: HistoryOwner, owner_id: int) -> int:
        """Return about how many events `detach` would change; 0 when one batch holds them all."""
        if not await self.needs_batches(owner, owner_id):
            return 0
        return await self._events.linked_count(owner, owner_id)

    async def needs_batches(self, owner: HistoryOwner, owner_id: int) -> bool:
        """Report whether the history is larger than one batch."""
        found = await self._events.linked_count(owner, owner_id, cap=self._batch + 1)
        return found > self._batch

    @contextmanager
    def deleting(self, owner: HistoryOwner, owner_id: int) -> Iterator[None]:
        """Hold the one deletion of the object for the block, which a shutdown waits for.

        Entered inside the deletion's audit scope. DeletionInProgress while another holds it;
        ShuttingDown once the process is closing.
        """
        held = self._db.shared.setdefault(_Deletions, _Deletions())
        key = (owner, owner_id)
        if key in held:
            current_audit().reason = "already_deleting"
            raise DeletionInProgress
        with self._sections.enter(f"deletion of {owner} {owner_id}"):
            held.add(key)
            try:
                yield
            finally:
                held.discard(key)

    async def require_standing(self, actor: Principal, detached: int) -> None:
        """Raise DeletionStopped unless the account is still enabled and has the role it had."""
        user = await self._users.get(actor.user_id)
        if (
            user is None
            or not user.is_enabled
            or (actor.is_administrator and user.role != "administrator")
        ):
            current_audit().reason = "not_permitted"
            raise DeletionStopped(NOT_PERMITTED + detached_note(detached))

    async def detach(
        self,
        owner: HistoryOwner,
        owner_id: int,
        actor: Principal,
        on_batch: Callable[[int], None] | None = None,
    ) -> int:
        """Detach the history one committed batch at a time and return how many events changed.

        Stops between two batches with DeletionStopped when the process is closing or the actor
        has lost the account or role. Repeating it goes on where it stopped.
        """
        detached = 0
        for link in HISTORY_LINKS[owner]:
            changed = self._batch
            while changed == self._batch:
                if self.closing:
                    current_audit().reason = "shutdown"
                    raise DeletionStopped(STOPPED + detached_note(detached))
                await self.require_standing(actor, detached)
                changed = await retry_busy(partial(self._detach_batch, owner, owner_id, link))
                detached += changed
                if on_batch is not None:
                    on_batch(changed)
        return detached

    async def _detach_batch(self, owner: HistoryOwner, owner_id: int, link: str) -> int:
        async with self._db.transaction(standalone=True):
            return await self._events.detach_batch(owner, owner_id, link, limit=self._batch)
