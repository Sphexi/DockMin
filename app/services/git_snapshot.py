"""Reads a stack's Compose file and companion files from one commit of a Git source."""

import asyncio
import re
from typing import Final

from app.db.repositories.stack import StackKind
from app.git_remote.client import FetchedFiles, GitRemote
from app.git_remote.slots import GitFetchSlots
from app.git_remote.spec import GitSourceSpec
from app.services.git_source import Snapshot
from app.services.stack_document import (
    MISSING_MESSAGE,
    CompanionFile,
    ComposeDocumentRejected,
    decode_compose,
    decode_file,
    precheck,
)

_MISSING_FILE: Final = re.compile(
    re.escape(MISSING_MESSAGE).replace(re.escape("{name}"), r"(?P<name>[A-Za-z0-9._-]+)")
)
_FILES_FIELD: Final = "files"


class GitSnapshots:
    """Takes snapshots of Git sources; never call inside a transaction."""

    def __init__(self, remote: GitRemote, slots: GitFetchSlots) -> None:
        self._remote = remote
        self._slots = slots

    async def resolve(self, spec: GitSourceSpec, *, user_id: int) -> str:
        """Return the commit id the source's ref names now."""
        async with self._slots.hold(user_id):
            return await self._remote.resolve_ref(spec)

    async def take(self, spec: GitSourceSpec, *, user_id: int, compose_path: str) -> Snapshot:
        """Read the Compose file and every companion file it names, all from one commit."""
        fetched = await self._fetch(spec, user_id, compose_path)
        text = decode_compose(fetched.files[compose_path])
        files = await asyncio.to_thread(_companions, text, compose_path, fetched)
        return Snapshot(fetched.commit, text, files)

    async def compose_only(
        self,
        spec: GitSourceSpec,
        *,
        user_id: int,
        compose_path: str,
        kind: StackKind = "compose",
    ) -> tuple[str, str]:
        """Return the commit and the checked Compose text; no other path is read."""
        fetched = await self._fetch(spec, user_id, compose_path)
        text = decode_compose(fetched.files[compose_path])
        await asyncio.to_thread(precheck, text, kind=kind)
        return fetched.commit, text

    async def _fetch(self, spec: GitSourceSpec, user_id: int, compose_path: str) -> FetchedFiles:
        async with self._slots.hold(user_id):
            commit = await self._remote.resolve_ref(spec)
            return await self._remote.read_files(spec, commit, [compose_path])


def _companions(text: str, compose_path: str, fetched: FetchedFiles) -> tuple[CompanionFile, ...]:
    directory = compose_path.rpartition("/")[0]
    files: list[CompanionFile] = []
    while True:
        try:
            precheck(text, files=files)
        except ComposeDocumentRejected as rejected:
            name = _missing_name(rejected)
            if name is None:
                raise
            path = f"{directory}/{name}" if directory else name
            files.append(_read(fetched, path, name))
        else:
            return tuple(files)


def _missing_name(rejected: ComposeDocumentRejected) -> str | None:
    if rejected.reason != "file_missing":
        return None
    for message in rejected.fields.values():
        found = _MISSING_FILE.search(message)
        if found is not None:
            return found["name"]
    return None


def _read(fetched: FetchedFiles, path: str, name: str) -> CompanionFile:
    raw = fetched.read(path)
    try:
        content = decode_file(raw)
    except ComposeDocumentRejected as rejected:
        message = "; ".join(rejected.fields.values())
        raise ComposeDocumentRejected(
            {_FILES_FIELD: f"{name}: {message}"}, rejected.reason, file=name
        ) from None
    return CompanionFile(name, content)
