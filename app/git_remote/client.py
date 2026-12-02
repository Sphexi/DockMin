"""Read-only Git client: resolves a ref to a commit and reads files from its tree."""

import asyncio
import ssl
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from typing import Final

from app.git_remote import smart_http
from app.git_remote.errors import GitFailure
from app.git_remote.objects import (
    MODE_SUBMODULE,
    MODE_SYMLINK,
    MODE_TREE,
    ObjectStore,
    TreeEntry,
    parse_commit,
    parse_tag,
    parse_tree,
)
from app.git_remote.pack import read_pack
from app.git_remote.spec import GitSourceSpec
from app.git_remote.transport import GitHttp, TransportFactory, basic_header
from app.logging import DEFAULT_SCRUBBER, Scrubber, get_logger

FETCH_TIMEOUT: Final = smart_http.FETCH_TIMEOUT
LFS_POINTER_PREFIX: Final = b"version https://git-lfs.github.com/spec/v1"
_FILE_MODE_PREFIX: Final = "100"

_log = get_logger(__name__)


class FetchedFiles:
    """The files of one fetched commit; further paths read from the same objects."""

    def __init__(
        self, commit: str, files: Mapping[str, bytes], store: ObjectStore, root_tree: str
    ) -> None:
        self.commit = commit
        self.files = files
        self._store = store
        self._root_tree = root_tree
        self._trees: dict[str, tuple[TreeEntry, ...]] = {}

    def _entries(self, tree_oid: str) -> tuple[TreeEntry, ...]:
        entries = self._trees.get(tree_oid)
        if entries is None:
            entries = self._trees[tree_oid] = parse_tree(self._store.get(tree_oid).data)
        return entries

    def read(self, path: str) -> bytes:
        """Return the content of a regular file at path in the commit's tree."""
        components = path.split("/")
        if not path or any(part in ("", ".", "..") for part in components):
            raise GitFailure("git_path_not_found")
        tree_oid = self._root_tree
        for index, name in enumerate(components):
            entry = next((e for e in self._entries(tree_oid) if e.name == name), None)
            if entry is None:
                raise GitFailure("git_path_not_found")
            last = index == len(components) - 1
            if entry.mode == MODE_SYMLINK:
                raise GitFailure("git_symlink_refused")
            if entry.mode == MODE_SUBMODULE:
                raise GitFailure("git_submodule_refused")
            if entry.mode == MODE_TREE:
                if last:
                    raise GitFailure("git_not_a_file")
                tree_oid = entry.oid
                continue
            if not last:
                raise GitFailure("git_path_not_found")
            if not entry.mode.startswith(_FILE_MODE_PREFIX):
                raise GitFailure("git_invalid_response")
            return self._blob(entry.oid)
        raise GitFailure("git_path_not_found")

    def _blob(self, oid: str) -> bytes:
        found = self._store.find(oid)
        if found is None:
            raise GitFailure("git_file_too_large")
        if found.kind != "blob":
            raise GitFailure("git_invalid_response")
        if found.data.startswith(LFS_POINTER_PREFIX):
            raise GitFailure("git_lfs_refused")
        return found.data


class GitRemote:
    """Reads from smart-HTTP Git servers; every failure is a GitFailure."""

    def __init__(
        self,
        *,
        trust: ssl.SSLContext,
        transport_factory: TransportFactory | None = None,
        scrubber: Scrubber | None = None,
    ) -> None:
        self._trust = trust
        self._transport_factory = transport_factory
        self._scrubber = scrubber or DEFAULT_SCRUBBER

    async def resolve_ref(self, spec: GitSourceSpec) -> str:
        """Return the 40-hex commit id the branch or tag names; a pinned commit needs no request."""
        if spec.ref_kind == "commit":
            return spec.ref
        async with self._session(spec) as http:
            advertisement = await smart_http.discover(http)
            if advertisement.version == 2:
                refs = await smart_http.ls_refs(
                    http, prefix=smart_http.ref_prefix(spec.ref_kind, spec.ref)
                )
            else:
                refs = advertisement.refs
            ref = smart_http.select_ref(refs, spec.ref_kind, spec.ref)
            if ref is None:
                raise GitFailure("git_ref_not_found")
            return ref.target

    async def read_files(
        self, spec: GitSourceSpec, commit: str, paths: Sequence[str]
    ) -> FetchedFiles:
        """Fetch the commit at depth one and read each path, refusing anything but regular files."""
        async with self._session(spec) as http:
            advertisement = await smart_http.discover(http)
            data = await smart_http.fetch_pack(
                http, advertisement, commit, pinned=spec.ref_kind == "commit"
            )
            store = await read_pack(data)
            found = store.find(commit)
            if found is not None and found.kind == "tag":
                tag = parse_tag(found.data)
                found = store.find(tag.target) if tag.kind == "commit" else None
            if found is None or found.kind != "commit":
                raise GitFailure("git_invalid_response")
            root = parse_commit(found.data).tree
            fetched = FetchedFiles(commit, {}, store, root)
            fetched.files = await asyncio.to_thread(
                lambda: {path: fetched.read(path) for path in paths}
            )
            return fetched

    @asynccontextmanager
    async def _session(self, spec: GitSourceSpec) -> AsyncIterator[GitHttp]:
        header = basic_header(spec.username, spec.token)
        terms = [spec.token, header, header.removeprefix("Basic ")] if spec.token and header else []
        with self._scrubber.scoped_secret(*terms):
            try:
                async with (
                    asyncio.timeout(FETCH_TIMEOUT),
                    GitHttp(
                        spec, trust=self._trust, transport_factory=self._transport_factory
                    ) as http,
                ):
                    yield http
            except TimeoutError:
                _log.warning("git_fetch_failed", extra={"code": "git_timeout"})
                raise GitFailure("git_timeout") from None
            except GitFailure as failure:
                _log.warning("git_fetch_failed", extra={"code": failure.code})
                raise
