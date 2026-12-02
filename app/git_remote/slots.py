"""Concurrency limits for Git fetches, per user and per instance."""

from collections import Counter
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from app.git_remote.errors import GitFailure


class GitFetchSlots:
    """Counts running fetches; a fetch over either limit is refused at once, never queued."""

    def __init__(self, per_user: int = 2, per_instance: int = 4) -> None:
        self._per_user = per_user
        self._per_instance = per_instance
        self._by_user: Counter[int] = Counter()
        self._total = 0

    @asynccontextmanager
    async def hold(self, user_id: int) -> AsyncIterator[None]:
        """Hold one slot for user_id until the block ends; raise git_busy when none is free."""
        if self._total >= self._per_instance or self._by_user[user_id] >= self._per_user:
            raise GitFailure("git_busy")
        self._total += 1
        self._by_user[user_id] += 1
        try:
            yield
        finally:
            self._total -= 1
            self._by_user[user_id] -= 1
            if not self._by_user[user_id]:
                del self._by_user[user_id]
