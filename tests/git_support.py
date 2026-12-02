"""Fakes of the Git client and snapshot service, and the check that they match the real ones."""

import asyncio
import inspect
from collections.abc import Mapping, Sequence

from app.db.repositories.stack import StackKind
from app.git_remote.client import FetchedFiles
from app.git_remote.errors import GitCode, GitFailure
from app.git_remote.objects import parse_commit
from app.git_remote.pack import read_pack
from app.git_remote.spec import GitSourceSpec
from app.services.git_source import Snapshot
from tests.git_remote.transcripts import build_repo

type RepoFiles = Mapping[str, bytes | tuple[str, bytes | str]]
type SnapshotCall = tuple[str, GitSourceSpec, int | None, str | None]


class FakeGitRemote:
    """Serves one in-memory commit through real FetchedFiles objects."""

    def __init__(
        self,
        files: RepoFiles,
        *,
        resolve_failure: GitCode | None = None,
        read_failure: GitCode | None = None,
        gate: asyncio.Event | None = None,
    ) -> None:
        repo = build_repo(files)
        self.commit = repo.commit
        self._pack = repo.pack
        self.resolve_failure = resolve_failure
        self.read_failure = read_failure
        self.gate = gate
        self.resolve_calls: list[GitSourceSpec] = []
        self.read_calls: list[tuple[GitSourceSpec, str, tuple[str, ...]]] = []

    async def resolve_ref(self, spec: GitSourceSpec) -> str:
        self.resolve_calls.append(spec)
        if self.gate is not None:
            await self.gate.wait()
        if self.resolve_failure is not None:
            raise GitFailure(self.resolve_failure)
        return spec.ref if spec.ref_kind == "commit" else self.commit

    async def read_files(
        self, spec: GitSourceSpec, commit: str, paths: Sequence[str]
    ) -> FetchedFiles:
        self.read_calls.append((spec, commit, tuple(paths)))
        if self.read_failure is not None:
            raise GitFailure(self.read_failure)
        store = await read_pack(self._pack)
        found = store.find(commit)
        if found is None or found.kind != "commit":
            raise GitFailure("git_invalid_response")
        root = parse_commit(found.data).tree
        reader = FetchedFiles(commit, {}, store, root)
        return FetchedFiles(commit, {path: reader.read(path) for path in paths}, store, root)


class FakeGitSnapshots:
    """Returns a fixed snapshot, or raises a fixed Git failure, and records each call."""

    def __init__(
        self, snapshot: Snapshot, *, failure: GitCode | None = None, resolved: str | None = None
    ) -> None:
        self.snapshot = snapshot
        self.failure = failure
        self.resolved = resolved
        self.calls: list[SnapshotCall] = []

    async def resolve(self, spec: GitSourceSpec, *, user_id: int) -> str:
        self._record("resolve", spec, user_id, None)
        return self.resolved or self.snapshot.commit

    async def take(self, spec: GitSourceSpec, *, user_id: int, compose_path: str) -> Snapshot:
        self._record("take", spec, user_id, compose_path)
        return self.snapshot

    async def compose_only(
        self,
        spec: GitSourceSpec,
        *,
        user_id: int,
        compose_path: str,
        kind: StackKind = "compose",
    ) -> tuple[str, str]:
        self._record("compose_only", spec, user_id, compose_path)
        return self.snapshot.commit, self.snapshot.compose_text

    def _record(self, name: str, spec: GitSourceSpec, user_id: int, path: str | None) -> None:
        self.calls.append((name, spec, user_id, path))
        if self.failure is not None:
            raise GitFailure(self.failure)


def conformance_drift(fake: type, real: type) -> list[str]:
    """List each public method of real that fake lacks or declares with another signature."""
    drift: list[str] = []
    for name, member in inspect.getmembers(real, inspect.isfunction):
        if name.startswith("_"):
            continue
        counterpart = getattr(fake, name, None)
        if counterpart is None:
            drift.append(f"{name}: missing")
            continue
        wanted = inspect.signature(member)
        found = inspect.signature(counterpart)
        if list(wanted.parameters.values())[1:] != list(found.parameters.values())[1:]:
            drift.append(f"{name}: parameters differ")
        elif wanted.return_annotation != found.return_annotation:
            drift.append(f"{name}: return annotation differs")
        elif inspect.iscoroutinefunction(member) != inspect.iscoroutinefunction(counterpart):
            drift.append(f"{name}: sync and async differ")
    return drift
