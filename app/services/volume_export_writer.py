"""Rewrites the Engine's tar of a volume into an export archive on the fly, in a worker thread."""

import asyncio
import concurrent.futures
import gzip
import json
import math
import tarfile
import threading
from collections.abc import AsyncIterator, Callable, Coroutine
from dataclasses import dataclass
from typing import Any, Final

from app.services.volume_manifest import DATA_DIRECTORY, FORMAT_VERSION, MANIFEST_NAME, SKIPPED_NAME

BLOCK: Final = tarfile.BLOCKSIZE
OUTPUT_CHUNK_BYTES: Final = 64 * 1024
OUTPUT_QUEUE_CHUNKS: Final = 4
EXTENSION_MAX_BYTES: Final = 1024 * 1024
MAX_ENTRY_EXTENSIONS: Final = 16
SKIPPED_LIST_MAX: Final = 10_000
GZIP_LEVEL: Final = 6
XATTR_PREFIX: Final = "SCHILY.xattr."

_ZERO_BLOCK: Final = bytes(BLOCK)
_REGULAR: Final = (tarfile.REGTYPE, tarfile.AREGTYPE, tarfile.CONTTYPE)
_SKIPPED_TYPES: Final = {
    tarfile.FIFOTYPE: "fifo",
    tarfile.CHRTYPE: "character_device",
    tarfile.BLKTYPE: "block_device",
}
_COPIED_TYPES: Final = (*_REGULAR, tarfile.DIRTYPE, tarfile.SYMTYPE, tarfile.LNKTYPE)
_EXTENSION_TYPES: Final = (
    tarfile.GNUTYPE_LONGNAME,
    tarfile.GNUTYPE_LONGLINK,
    tarfile.XHDTYPE,
    tarfile.SOLARIS_XHDTYPE,
    tarfile.XGLTYPE,
)
_PAX_TEXT: Final = ("path", "linkpath", "uname", "gname")
_PAX_INTEGER: Final = ("uid", "gid", "size")
_PAX_SPARSE_PREFIX: Final = "GNU.sparse."
_PAX_GLOBAL_REFUSED: Final = frozenset({"path", "linkpath", "size"})


class StreamMalformed(Exception):
    """The Engine's tar is not the archive of one directory; the message names no member."""


class UnsupportedMember(StreamMalformed):
    """A member uses a tar feature the readers refuse: a sparse file."""

    def __init__(self, message: str, member: str | None = None) -> None:
        super().__init__(message)
        self.member = member


class HeaderTooLarge(StreamMalformed):
    """An extension header is over the byte cap, or a member has more of them than the cap."""


class TooManyHeaders(StreamMalformed):
    """More extension headers than the reader was allowed."""


class _Aborted(Exception):
    """The stream was closed while the worker was running."""


@dataclass(frozen=True, slots=True)
class SkippedMember:
    """A member left out of the archive."""

    path: str
    kind: str


class ChunkSource:
    """A blocking reader over a stream of chunks; `pull` returns the next chunk or None."""

    def __init__(self, pull: Callable[[], bytes | None]) -> None:
        self._pull = pull
        self._chunk = b""
        self._position = 0
        self._ended = False

    def read_exact(self, size: int) -> bytes:
        """Return `size` bytes, fewer only at the end of the stream."""
        parts: list[bytes] = []
        wanted = size
        while wanted > 0:
            if self._position >= len(self._chunk):
                if self._ended:
                    break
                chunk = self._pull()
                if chunk is None:
                    self._ended = True
                    break
                self._chunk, self._position = chunk, 0
                continue
            part = self._chunk[self._position : self._position + wanted]
            self._position += len(part)
            wanted -= len(part)
            parts.append(part)
        return parts[0] if len(parts) == 1 else b"".join(parts)

    def skip(self, size: int) -> None:
        """Discard `size` bytes; StreamMalformed if the stream ends first."""
        while size > 0:
            taken = len(self.read_exact(min(size, OUTPUT_CHUNK_BYTES)))
            if taken == 0:
                raise StreamMalformed("the archive ends inside a member")
            size -= taken

    def finish(self) -> None:
        """Check that the rest of the stream is the end-of-archive padding."""
        remaining = 0
        while chunk := self.read_exact(OUTPUT_CHUNK_BYTES):
            if chunk.count(0) != len(chunk):
                raise StreamMalformed("the archive has data after its end")
            remaining += len(chunk)
        if remaining < BLOCK:
            raise StreamMalformed("the archive has no end marker")


class EntryBody:
    """The data of one member, readable once and consumed to its padding before the next."""

    def __init__(self, source: ChunkSource, size: int) -> None:
        self._source = source
        self.left = size
        self._padding = -size % BLOCK

    def read(self, size: int = -1) -> bytes:
        wanted = self.left if size < 0 else min(size, self.left)
        data = self._source.read_exact(wanted)
        if len(data) < wanted:
            raise StreamMalformed("the archive ends inside a member")
        self.left -= len(data)
        return data

    def drain(self) -> None:
        self._source.skip(self.left + self._padding)
        self.left = 0
        self._padding = 0


@dataclass(slots=True)
class ReadEntry:
    """One member header and the body it announces."""

    info: tarfile.TarInfo
    body: EntryBody


class TarReader:
    """Reads tar members one at a time.

    Extension headers are held at most `EXTENSION_MAX_BYTES` and `MAX_ENTRY_EXTENSIONS` for one
    member, and `max_extensions` bounds them over the whole stream when it is given.

    `stdlib_rules` accepts what the standard library's stream reader accepts: an archive that
    ends on a block boundary without an end marker, a short or unreadable block after the first
    member as the end, and invalid pax numbers read as zero. A global pax header that sets
    `path`, `linkpath` or `size` is refused.
    """

    def __init__(
        self,
        source: ChunkSource,
        *,
        max_extensions: int | None = None,
        stdlib_rules: bool = False,
    ) -> None:
        self._source = source
        self._current: EntryBody | None = None
        self._max_extensions = max_extensions
        self._stdlib_rules = stdlib_rules
        self._extensions = 0
        self._started = False

    def next(self) -> ReadEntry | None:
        """Return the next member, or None after the end-of-archive marker."""
        if self._current is not None:
            self._current.drain()
            self._current = None
        long_name: str | None = None
        long_link: str | None = None
        records: dict[str, str] = {}
        held = 0
        count = 0
        while True:
            ends_here = self._stdlib_rules and self._started and count == 0
            block = self._source.read_exact(BLOCK)
            if len(block) < BLOCK:
                if ends_here:
                    return None
                raise StreamMalformed("the archive has no end marker")
            if block == _ZERO_BLOCK:
                if self._stdlib_rules and count > 0:
                    raise StreamMalformed("the archive ends after an extension header")
                return None
            try:
                info = tarfile.TarInfo.frombuf(block, "utf-8", "surrogateescape")
            except tarfile.HeaderError:
                if ends_here:
                    return None
                raise StreamMalformed("the archive has a header that cannot be read") from None
            if info.type not in _EXTENSION_TYPES:
                return self._entry(info, long_name, long_link, records)
            count += 1
            self._extensions += 1
            if count > MAX_ENTRY_EXTENSIONS:
                raise HeaderTooLarge("the archive has too many headers for one member")
            if self._max_extensions is not None and self._extensions > self._max_extensions:
                raise TooManyHeaders("the archive has more headers than the limit allows")
            data = self._extension(info, EXTENSION_MAX_BYTES - held)
            held += len(data)
            if info.type in (tarfile.GNUTYPE_LONGNAME, tarfile.GNUTYPE_LONGLINK):
                text = data.split(b"\0", 1)[0].decode("utf-8", "surrogateescape")
                if info.type == tarfile.GNUTYPE_LONGNAME:
                    long_name = text
                else:
                    long_link = text
            elif info.type in (tarfile.XHDTYPE, tarfile.SOLARIS_XHDTYPE):
                records.update(_pax_records(data, self._stdlib_rules))
            elif (
                info.type == tarfile.XGLTYPE
                and self._stdlib_rules
                and _PAX_GLOBAL_REFUSED.intersection(_pax_records(data, True))
            ):
                raise StreamMalformed("the archive has a global header that names a member")

    def _extension(self, info: tarfile.TarInfo, allowance: int) -> bytes:
        if info.size < 0 or info.size > allowance:
            raise HeaderTooLarge("the archive has a header that is too large")
        data = self._source.read_exact(info.size)
        if len(data) < info.size:
            raise StreamMalformed("the archive ends inside a header")
        self._source.skip(-info.size % BLOCK)
        return data

    def _entry(
        self,
        info: tarfile.TarInfo,
        long_name: str | None,
        long_link: str | None,
        records: dict[str, str],
    ) -> ReadEntry:
        if long_name is not None:
            info.name = long_name
        if long_link is not None:
            info.linkname = long_link
        _apply_pax(info, records, self._stdlib_rules)
        self._started = True
        if self._stdlib_rules:
            info.uid, info.gid = max(0, info.uid), max(0, info.gid)
        if info.size < 0 or info.uid < 0 or info.gid < 0:
            raise StreamMalformed("the archive has a header with a negative number")
        info.mtime = max(0, info.mtime)
        info.name = info.name.rstrip("/") or info.name
        carries_data = (
            info.type in tarfile.REGULAR_TYPES or info.type not in tarfile.SUPPORTED_TYPES
        )
        body = EntryBody(self._source, info.size if carries_data else 0)
        self._current = body
        return ReadEntry(info, body)


def _pax_records(data: bytes, lenient: bool = False) -> dict[str, str]:
    records: dict[str, str] = {}
    position = 0
    try:
        while position < len(data):
            space = data.index(b" ", position)
            end = position + int(data[position:space])
            if end <= space + 1 or end > len(data) or data[end - 1 : end] != b"\n":
                raise StreamMalformed("the archive has a header that cannot be read")
            key, _, value = data[space + 1 : end - 1].partition(b"=")
            records[key.decode("utf-8", "surrogateescape" if lenient else "strict")] = value.decode(
                "utf-8", "surrogateescape"
            )
            position = end
    except ValueError:
        raise StreamMalformed("the archive has a header that cannot be read") from None
    return records


def _apply_pax(info: tarfile.TarInfo, records: dict[str, str], lenient: bool) -> None:
    if any(key.startswith(_PAX_SPARSE_PREFIX) for key in records):
        raise UnsupportedMember("the archive holds a sparse file", records.get("path", info.name))
    try:
        for key in _PAX_TEXT:
            if key in records:
                setattr(info, {"path": "name", "linkpath": "linkname"}.get(key, key), records[key])
        for key in _PAX_INTEGER:
            if key in records:
                setattr(info, key, _pax_integer(records[key], lenient))
        if "mtime" in records and not lenient:
            info.mtime = float(records["mtime"])
            if not math.isfinite(info.mtime):
                raise ValueError("mtime")
    except ValueError:
        raise StreamMalformed("the archive has a header that cannot be read") from None
    info.pax_headers = {k: v for k, v in records.items() if k.startswith(XATTR_PREFIX)}


def _pax_integer(value: str, lenient: bool) -> int:
    try:
        return int(value)
    except ValueError:
        if lenient:
            return 0
        raise


class _Sink:
    """Collects the gzip stream into chunks and hands each to `emit`."""

    def __init__(self, emit: Callable[[bytes], None]) -> None:
        self._emit = emit
        self._buffer = bytearray()
        self._dropped = False

    def write(self, data: bytes) -> int:
        if self._dropped:
            return len(data)
        self._buffer += data
        if len(self._buffer) >= OUTPUT_CHUNK_BYTES:
            self._hand_over()
        return len(data)

    def drop(self) -> None:
        """Discard buffered and later output, so a failed archive has no gzip trailer."""
        self._dropped = True
        self._buffer.clear()

    def flush(self) -> None:
        return None

    def finish(self) -> None:
        if self._buffer:
            self._hand_over()

    def _hand_over(self) -> None:
        chunk = bytes(self._buffer)
        self._buffer.clear()
        self._emit(chunk)


class GzipTarStream:
    """A gzip tar produced by a worker thread, handed on as chunks of at most a few queued blocks.

    The worker pulls input only when it needs it and writes output into a queue of four chunks,
    so memory stays bounded however large a member is. Subclasses write the members in
    `_write_members`. An error raised there reaches the reader as it came, and a failed archive
    ends without a gzip trailer. Call `aclose` when done reading.
    """

    def __init__(self) -> None:
        self._output: asyncio.Queue[bytes | BaseException | None] = asyncio.Queue(
            OUTPUT_QUEUE_CHUNKS
        )
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._finished = asyncio.Event()
        self._aborted = threading.Event()
        self._lock = threading.Lock()
        self._pending: set[concurrent.futures.Future[Any]] = set()
        self._done = False
        self.bytes_out = 0

    def __aiter__(self) -> "GzipTarStream":
        return self

    async def __anext__(self) -> bytes:
        if self._done:
            raise StopAsyncIteration
        if self._thread is None:
            self._start()
        item = await self._output.get()
        if item is None:
            self._done = True
            raise StopAsyncIteration
        if isinstance(item, BaseException):
            self._done = True
            raise item
        self.bytes_out += len(item)
        return item

    async def aclose(self) -> None:
        """Stop the worker and wait for it; safe to call after the last chunk or twice."""
        self._done = True
        self._abort()
        if self._thread is not None:
            await self._finished.wait()

    def _write_members(self, out: tarfile.TarFile) -> None:
        raise NotImplementedError

    def _start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._thread = threading.Thread(target=self._run, name="volume-export", daemon=True)
        self._thread.start()

    def _abort(self) -> None:
        self._aborted.set()
        with self._lock:
            pending = list(self._pending)
        for future in pending:
            future.cancel()

    def _run(self) -> None:
        loop = self._loop
        assert loop is not None
        try:
            self._rewrite()
            outcome: BaseException | None = None
        except _Aborted:
            outcome = _Aborted()
        except BaseException as error:
            outcome = error
        try:
            if not isinstance(outcome, _Aborted):
                self._call(self._output.put(outcome))
        except _Aborted:
            pass
        finally:
            loop.call_soon_threadsafe(self._finished.set)

    def _call[T](self, work: Coroutine[Any, Any, T]) -> T:
        loop = self._loop
        assert loop is not None
        if self._aborted.is_set():
            work.close()
            raise _Aborted
        future = asyncio.run_coroutine_threadsafe(work, loop)
        with self._lock:
            self._pending.add(future)
        if self._aborted.is_set():
            future.cancel()
        try:
            return future.result()
        except concurrent.futures.CancelledError:
            raise _Aborted from None
        finally:
            with self._lock:
                self._pending.discard(future)

    def _call_always[T](self, work: Coroutine[Any, Any, T]) -> T:
        """Run `work` on the loop to the end even after the stream was closed."""
        loop = self._loop
        assert loop is not None
        return asyncio.run_coroutine_threadsafe(work, loop).result()

    def _chunks_of(self, source: AsyncIterator[bytes]) -> ChunkSource:
        async def next_chunk() -> bytes | None:
            try:
                return await source.__anext__()
            except StopAsyncIteration:
                return None

        return ChunkSource(lambda: self._call(next_chunk()))

    def _rewrite(self) -> None:
        sink = _Sink(lambda chunk: self._call(self._output.put(chunk)))
        with (
            gzip.GzipFile(fileobj=sink, mode="wb", compresslevel=GZIP_LEVEL, mtime=0) as compressed,
            tarfile.open(
                fileobj=compressed,
                mode="w|",
                format=tarfile.PAX_FORMAT,
                bufsize=OUTPUT_CHUNK_BYTES,
            ) as out,
        ):
            try:
                self._write_members(out)
            except BaseException:
                sink.drop()
                raise
        sink.finish()


class VolumeCopier:
    """Copies the Engine's tar of one directory into an archive under `<prefix>data/`.

    Devices and FIFOs are left out and counted; `write_skipped` adds `<prefix>skipped.json`.
    StreamMalformed unless the tar is the complete archive of the directory named `root`.
    """

    def __init__(self, root: str, prefix: str = "") -> None:
        self._root = root
        self._prefix = prefix
        self._data = f"{prefix}{DATA_DIRECTORY}"
        self.skipped: list[SkippedMember] = []
        self.skipped_count = 0
        self.entries = 0

    def copy(self, source: ChunkSource, out: tarfile.TarFile) -> None:
        """Copy every member of the tar read from `source`, then check it ended cleanly."""
        reader = TarReader(source)
        first = reader.next()
        if first is None or first.info.name != self._root or not first.info.isdir():
            raise StreamMalformed("the archive does not start with the directory that was read")
        self._copy_entry(out, first, self._data)
        while (entry := reader.next()) is not None:
            relative = self._relative(entry.info.name)
            self._copy_entry(out, entry, f"{self._data}/{relative}", relative)
        source.finish()

    def write_skipped(self, out: tarfile.TarFile) -> None:
        """Add the list of members that were left out."""
        add_document(out, f"{self._prefix}{SKIPPED_NAME}", self._skipped_document())

    def _relative(self, name: str) -> str:
        prefix = f"{self._root}/"
        relative = name.removeprefix(prefix) if name.startswith(prefix) else ""
        if not relative or any(part in ("", ".", "..") for part in relative.split("/")):
            raise StreamMalformed("the archive has a member outside the directory that was read")
        return relative

    def _copy_entry(
        self, out: tarfile.TarFile, entry: ReadEntry, target: str, relative: str = ""
    ) -> None:
        info = entry.info
        if info.type in _SKIPPED_TYPES or info.type not in _COPIED_TYPES:
            self._skip(relative, _SKIPPED_TYPES.get(info.type, "other"))
            return
        written = tarfile.TarInfo(target)
        written.mode, written.uid, written.gid = info.mode, info.uid, info.gid
        written.uname, written.gname, written.mtime = info.uname, info.gname, info.mtime
        written.pax_headers = dict(info.pax_headers)
        if info.type == tarfile.DIRTYPE:
            written.type = tarfile.DIRTYPE
        elif info.type == tarfile.SYMTYPE:
            written.type, written.linkname = tarfile.SYMTYPE, info.linkname
        elif info.type == tarfile.LNKTYPE:
            written.type = tarfile.LNKTYPE
            written.linkname = f"{self._data}/{self._relative(info.linkname)}"
        else:
            written.type, written.size = tarfile.REGTYPE, info.size
        out.addfile(written, entry.body if written.size else None)
        self.entries += 1

    def _skip(self, path: str, kind: str) -> None:
        self.skipped_count += 1
        if len(self.skipped) < SKIPPED_LIST_MAX:
            self.skipped.append(SkippedMember(path, kind))

    def _skipped_document(self) -> bytes:
        document = {
            "format_version": FORMAT_VERSION,
            "count": self.skipped_count,
            "truncated": self.skipped_count > len(self.skipped),
            "skipped": [{"path": item.path, "type": item.kind} for item in self.skipped],
        }
        return (json.dumps(document, sort_keys=True, indent=2) + "\n").encode("utf-8")


class RewriteStream(GzipTarStream):
    """The export archive as gzip chunks, manifest first, with the volume's files under `data/`.

    Devices and FIFOs are left out and listed in a trailing `skipped.json`. StreamMalformed
    unless `source` is the complete tar of one directory; an error of `source` is raised as it
    came.
    """

    def __init__(self, source: AsyncIterator[bytes], manifest: bytes, *, root: str) -> None:
        super().__init__()
        self._source = source
        self._manifest = manifest
        self._copier = VolumeCopier(root)

    @property
    def skipped(self) -> list[SkippedMember]:
        """The members left out, up to the listing cap."""
        return self._copier.skipped

    @property
    def skipped_count(self) -> int:
        """How many members were left out."""
        return self._copier.skipped_count

    @property
    def entries(self) -> int:
        """How many members were copied."""
        return self._copier.entries

    def _write_members(self, out: tarfile.TarFile) -> None:
        add_document(out, MANIFEST_NAME, self._manifest)
        self._copier.copy(self._chunks_of(self._source), out)
        self._copier.write_skipped(out)


def add_document(out: tarfile.TarFile, name: str, content: bytes) -> None:
    """Add a regular file of the given bytes, mode 0644, to an archive being written."""
    info = tarfile.TarInfo(name)
    info.size = len(content)
    info.mode = 0o644
    out.addfile(info, _Memory(content))


class _Memory:
    def __init__(self, content: bytes) -> None:
        self._content = content
        self._position = 0

    def read(self, size: int = -1) -> bytes:
        end = len(self._content) if size < 0 else self._position + size
        data = self._content[self._position : end]
        self._position += len(data)
        return data
