"""Controls over how a stack run is recorded and how long its cancelled request waits for it."""

import asyncio
import logging
from collections.abc import Iterable
from typing import Any

import pytest

from app.db.repositories.stack import StackRepository
from app.db.repositories.stack_git_source import GitSourceFields, StackGitSourceRepository
from app.services.object_locks import ObjectKey
from tests.stack_support import Rig
from tests.support import present

STORED_COMMIT = "a" * 40
SHORTEST_SETTLE_SECONDS = 30.0

REFUSE_STATE = (
    "CREATE {scope} TRIGGER refuse_state BEFORE UPDATE OF last_outcome ON main.stack "
    "BEGIN SELECT RAISE(ABORT, 'refused'); END"
)
REFUSE_BINDING = (
    "CREATE TRIGGER refuse_binding BEFORE INSERT ON image_credential_binding "
    "BEGIN SELECT RAISE(ABORT, 'refused'); END"
)


class SettleWindow:
    """Ends the wait of a cancelled request for its run at once, keeping the seconds it asked for.

    Shorter waits, such as those on a subprocess, are left alone.
    """

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.seconds: list[float] = []
        self._wait = asyncio.wait
        monkeypatch.setattr(asyncio, "wait", self._expire)

    async def _expire(self, tasks: Iterable[Any], **options: Any) -> tuple[set[Any], set[Any]]:
        seconds = options.get("timeout")
        if seconds is None or seconds < SHORTEST_SETTLE_SECONDS:
            return await self._wait(tasks, **options)
        self.seconds.append(seconds)
        return set(), set(tasks)


async def refuse_stack_state(rig: Rig) -> None:
    """Make every session fail to store the outcome of a stack operation."""
    await rig.db.execute(REFUSE_STATE.format(scope="").replace("main.", ""))


async def refuse_stack_state_of_the_request(rig: Rig) -> None:
    """Make only the request's own session fail to store the outcome of a stack operation."""
    await rig.db.execute(REFUSE_STATE.format(scope="TEMP"))


async def refuse_bindings(rig: Rig) -> None:
    """Make every session fail to store a new image binding."""
    await rig.db.execute(REFUSE_BINDING)


def watch_lock_while_recording(
    monkeypatch: pytest.MonkeyPatch, rig: Rig, key: ObjectKey
) -> list[bool]:
    """Return a list that gains, per attempt to store an outcome, whether the lock was held."""
    held: list[bool] = []
    record = StackRepository.record_operation

    async def watched(self: StackRepository, *args: Any, **kwargs: Any) -> bool:
        held.append(rig.engine.locks.holder_of(key) is not None)
        return await record(self, *args, **kwargs)

    monkeypatch.setattr(StackRepository, "record_operation", watched)
    return held


def stall_first_recording(monkeypatch: pytest.MonkeyPatch) -> asyncio.Event:
    """Hang the first attempt to store an outcome; the event returned is set once it has begun."""
    entered = asyncio.Event()
    record = StackRepository.record_operation

    async def stalled(self: StackRepository, *args: Any, **kwargs: Any) -> bool:
        if not entered.is_set():
            entered.set()
            await asyncio.Event().wait()
        return await record(self, *args, **kwargs)

    monkeypatch.setattr(StackRepository, "record_operation", stalled)
    return entered


async def attach_git_source(rig: Rig, stack_id: int) -> None:
    """Give a stack a Git source whose commit is stored and was never deployed."""
    sources = StackGitSourceRepository(rig.db, rig.registry.vault, rig.clock)
    fields = GitSourceFields(
        repository_url="https://git.example.test/team/shop.git",
        ref_kind="branch",
        ref="main",
        compose_path="compose.yaml",
        username=None,
    )
    await sources.insert(stack_id, fields, token=None)
    await sources.record_store(stack_id, commit=STORED_COMMIT)


async def deployed_commit(rig: Rig, stack_id: int) -> str | None:
    sources = StackGitSourceRepository(rig.db, rig.registry.vault, rig.clock)
    return present(await sources.get(stack_id)).deployed_commit


async def stack_state(rig: Rig) -> tuple[str, str | None, str | None]:
    """Return the status, last operation and last outcome of the only stack."""
    row = present(await rig.db.fetch_one("SELECT status, last_operation, last_outcome FROM stack"))
    return row["status"], row["last_operation"], row["last_outcome"]


async def cancelled(task: "asyncio.Future[Any]") -> None:
    """Cancel a request and wait for it to end as cancelled."""
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


def logged_errors(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records if record.levelno >= logging.ERROR]
