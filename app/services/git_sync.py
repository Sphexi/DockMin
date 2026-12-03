"""The Git side of automated stack syncs: fetch slots, a lazily built fetcher, fetch failures."""

import asyncio
import ssl
from contextlib import AbstractAsyncContextManager
from typing import Final, Protocol, cast

from app.db.repositories.stack_git_source import StoredStackGitSource
from app.git_remote.client import FetchedFiles, GitRemote
from app.git_remote.errors import GitFailure
from app.git_remote.slots import GitFetchSlots
from app.git_remote.spec import GitSourceSpec
from app.registry_client.tls import SystemTrustUnavailable, no_trust_context, system_trust_context
from app.services.git_snapshot import GitSnapshots
from app.services.git_source import Snapshot
from app.services.stack_document import ComposeDocumentRejected

TRUST_UNAVAILABLE: Final = "git_tls"


class GitSlots(Protocol):
    """What holders of the per-instance fetch limits need from them."""

    def hold(self, user_id: int) -> AbstractAsyncContextManager[None]: ...


class SourceUnavailable(Exception):
    """A Git source could not be read; `reason` is a product reason code with no remote text."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class LazyGitSnapshots(GitSnapshots):
    """Snapshots whose Git client, and so the system trust store, is built on the first fetch.

    A system without a trust store verifies against an empty one, so every fetch fails as `git_tls`.
    """

    def __init__(self, slots: GitSlots, *, trust: ssl.SSLContext | None = None) -> None:
        self._slots = cast(GitFetchSlots, slots)
        self._trust = trust
        self._built = False

    async def resolve(self, spec: GitSourceSpec, *, user_id: int) -> str:
        await self._build()
        return await super().resolve(spec, user_id=user_id)

    async def _fetch(self, spec: GitSourceSpec, user_id: int, compose_path: str) -> FetchedFiles:
        await self._build()
        return await super()._fetch(spec, user_id, compose_path)

    async def _build(self) -> None:
        if self._built:
            return
        trust = self._trust
        if trust is None:
            try:
                trust = await asyncio.to_thread(system_trust_context)
            except SystemTrustUnavailable:
                trust = no_trust_context()
        if self._built:
            return
        self._remote = GitRemote(trust=trust)
        self._built = True


def new_git_fetch_slots() -> GitFetchSlots:
    """Return the per-instance limits on concurrent Git fetches."""
    return GitFetchSlots()


class StackGitFetcher:
    """Resolves and reads a stack's Git source for an automated sync.

    The system trust store is read on first use, so an instance without one still starts.
    """

    def __init__(
        self,
        slots: GitSlots | None = None,
        *,
        snapshots: GitSnapshots | None = None,
        trust: ssl.SSLContext | None = None,
    ) -> None:
        self._slots: GitSlots = slots or new_git_fetch_slots()
        self._snapshots = snapshots
        self._trust = trust

    async def resolve(
        self, source: StoredStackGitSource, token: str | None, *, user_id: int
    ) -> str:
        """Return the commit id the source's ref names now."""
        snapshots = self._source()
        try:
            return await snapshots.resolve(_spec(source, token), user_id=user_id)
        except GitFailure as failure:
            raise SourceUnavailable(failure.code) from None

    async def take(
        self, source: StoredStackGitSource, token: str | None, *, user_id: int
    ) -> Snapshot:
        """Read the source's Compose file and companion files from one commit."""
        snapshots = self._source()
        try:
            return await snapshots.take(
                _spec(source, token), user_id=user_id, compose_path=source.compose_path
            )
        except GitFailure as failure:
            raise SourceUnavailable(failure.code) from None
        except ComposeDocumentRejected as rejected:
            raise SourceUnavailable(rejected.reason) from None

    def _source(self) -> GitSnapshots:
        if self._snapshots is None:
            try:
                trust = self._trust or system_trust_context()
            except SystemTrustUnavailable:
                raise SourceUnavailable(TRUST_UNAVAILABLE) from None
            self._snapshots = GitSnapshots(GitRemote(trust=trust), cast(GitFetchSlots, self._slots))
        return self._snapshots


def _spec(source: StoredStackGitSource, token: str | None) -> GitSourceSpec:
    return GitSourceSpec(
        url=source.repository_url,
        ref_kind=source.ref_kind,
        ref=source.ref,
        username=source.username if token is not None else None,
        token=token,
    )
