"""List the immediate children of a container directory from its streamed tar headers."""

import asyncio
import posixpath
from collections.abc import Mapping
from contextlib import aclosing
from dataclasses import dataclass
from typing import Final, Literal

from app.docker_engine.archive import (
    ArchiveMalformed,
    DirectoryStream,
    open_directory,
)
from app.docker_engine.engine_http import EngineHttp

BLOCK: Final = 512
MAX_LISTING_BYTES: Final = 64 * 1024 * 1024
MAX_LISTING_ENTRIES: Final = 1000
LISTING_SECONDS: Final = 30.0
MAX_LONG_HEADER_BYTES: Final = 64 * 1024

type EntryKind = Literal["directory", "regular", "symlink", "hardlink", "device", "fifo", "other"]
type ListingCap = Literal["bytes", "entries", "time"]

_REGULAR: Final = frozenset({b"0", b"\0", b"7"})
_HEADER_ONLY: Final = frozenset({b"1", b"2", b"3", b"4", b"5", b"6"})
_KINDS: Final[Mapping[bytes, EntryKind]] = {
    b"0": "regular",
    b"\0": "regular",
    b"7": "regular",
    b"1": "hardlink",
    b"2": "symlink",
    b"3": "device",
    b"4": "device",
    b"5": "directory",
    b"6": "fifo",
}
_PAX_LOCAL: Final = b"x"
_PAX_GLOBAL: Final = b"g"
_GNU_LONG_NAME: Final = b"L"
_GNU_LONG_LINK: Final = b"K"
_BASE_256: Final = 0x80
_BASE_256_NEGATIVE: Final = 0x40
_PERMISSION_BITS: Final = 0o7777
_USTAR_MAGIC: Final = b"ustar\0"


class HeaderTooLarge(ArchiveMalformed):
    """A pax or GNU long-name header declares more than `MAX_LONG_HEADER_BYTES`."""


@dataclass(frozen=True, slots=True)
class ListingEntry:
    """One immediate child of the listed directory, as archived."""

    name: str
    kind: EntryKind
    size: int
    mode: int
    uid: int
    gid: int
    mtime: int
    link_target: str


@dataclass(frozen=True, slots=True)
class DirectoryListing:
    """The children read, in archive order; `truncated` names the cap that stopped the read."""

    entries: tuple[ListingEntry, ...]
    truncated: ListingCap | None
    bytes_read: int


async def list_container_directory(
    http: EngineHttp,
    container_id: str,
    path: str,
    *,
    max_bytes: int = MAX_LISTING_BYTES,
    max_entries: int = MAX_LISTING_ENTRIES,
    seconds: float = LISTING_SECONDS,
) -> DirectoryListing:
    """Open `path` (`/` included) and list its immediate children; see `read_listing`."""
    stream = await open_directory(http, container_id, path, listing=True)
    return await read_listing(
        stream,
        path,
        environment_id=http.environment_id,
        max_bytes=max_bytes,
        max_entries=max_entries,
        seconds=seconds,
    )


async def read_listing(
    stream: DirectoryStream,
    path: str,
    *,
    environment_id: int,
    max_bytes: int = MAX_LISTING_BYTES,
    max_entries: int = MAX_LISTING_ENTRIES,
    seconds: float = LISTING_SECONDS,
) -> DirectoryListing:
    """Read `stream` to its end or a cap and return the immediate children of `path`.

    The Engine names members from the base name of the requested path (`/` excepted), so
    children are matched by that prefix across the whole stream, since a directory's subtree
    sits between its direct children. The stream is closed before this returns. ArchiveMalformed
    for a bad checksum, an unparseable field, a pax or GNU header over `MAX_LONG_HEADER_BYTES`
    (HeaderTooLarge) or a stream that ends inside a header or its data.
    """
    walker = _Walker(_normalise(path), max_entries)
    cap: ListingCap | None = None
    received = 0
    try:
        async with aclosing(stream):
            try:
                async with asyncio.timeout(seconds):
                    async for chunk in stream:
                        received += len(chunk)
                        walker.feed(chunk)
                        if walker.finished:
                            break
                        if received > max_bytes:
                            cap = "bytes"
                            break
            except TimeoutError:
                cap = "time"
    except _Malformed as error:
        raise error.build(environment_id) from None
    if walker.full:
        cap = "entries"
    elif cap is None and not walker.finished:
        try:
            walker.end()
        except _Malformed as error:
            raise error.build(environment_id) from None
    return DirectoryListing(tuple(walker.children), cap, received)


class _Malformed(Exception):
    def __init__(self, message: str, too_large: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.too_large = too_large

    def build(self, environment_id: int) -> ArchiveMalformed:
        if self.too_large:
            return HeaderTooLarge(environment_id, self.message)
        return ArchiveMalformed(environment_id, self.message)


def _normalise(name: str) -> str:
    name = name.removeprefix("/")
    return posixpath.basename(posixpath.normpath(name)) if name.strip("/") else ""


def _text(raw: bytes) -> str:
    return raw.split(b"\0", 1)[0].decode("utf-8", errors="replace")


def _number(field: bytes) -> int:
    if field and field[0] & _BASE_256:
        if field[0] & _BASE_256_NEGATIVE:
            raise _Malformed("a header number is negative")
        return int.from_bytes(bytes([field[0] & 0x7F]) + field[1:], "big")
    digits = field.split(b"\0", 1)[0].strip(b" ")
    if not digits:
        return 0
    try:
        return int(digits, 8)
    except ValueError:
        raise _Malformed("a header number is not octal") from None


def _checksum_matches(block: bytes) -> bool:
    try:
        stored = _number(block[148:156])
    except _Malformed:
        return False
    rest = block[:148] + b" " * 8 + block[156:]
    unsigned = sum(rest)
    signed = sum(byte - 256 if byte > 127 else byte for byte in rest)
    return stored in (unsigned, signed)


def _pax_records(data: bytes) -> dict[str, str]:
    records: dict[str, str] = {}
    position = 0
    try:
        while position < len(data):
            space = data.index(b" ", position)
            length = int(data[position:space])
            end = position + length
            if length <= space - position + 1 or end > len(data) or data[end - 1 : end] != b"\n":
                raise ValueError
            key, separator, value = data[space + 1 : end - 1].partition(b"=")
            if not separator:
                raise ValueError
            records[key.decode("utf-8", errors="replace")] = value.decode("utf-8", errors="replace")
            position = end
    except ValueError:
        raise _Malformed("a pax header is malformed") from None
    return records


def _pax_int(value: str | None, default: int) -> int:
    if value is None:
        return default
    try:
        return max(int(float(value)), 0)
    except (ValueError, OverflowError):
        raise _Malformed("a pax header value is not a number") from None


class _Walker:
    """Incremental tar header reader; data is skipped by count and never stored."""

    def __init__(self, base: str, max_entries: int) -> None:
        self._base = base
        self._max_entries = max_entries
        self._buffer = bytearray()
        self._skip = 0
        self._collect: tuple[bytes, int] | None = None
        self._pax: dict[str, str] = {}
        self._long_name: str | None = None
        self._long_link: str | None = None
        self._seen: dict[str, None] = {}
        self.children: list[ListingEntry] = []
        self.finished = False
        self.full = False

    def feed(self, chunk: bytes) -> None:
        self._buffer += chunk
        position = 0
        buffer = self._buffer
        while not self.finished:
            if self._skip:
                step = min(self._skip, len(buffer) - position)
                position += step
                self._skip -= step
                if self._skip:
                    break
                continue
            if self._collect is not None:
                kind, size = self._collect
                padded = _padded(size)
                if len(buffer) - position < padded:
                    break
                data = bytes(buffer[position : position + size])
                position += padded
                self._collect = None
                self._apply_extension(kind, data)
                continue
            if len(buffer) - position < BLOCK:
                break
            block = bytes(buffer[position : position + BLOCK])
            position += BLOCK
            self._header(block)
        del buffer[:position]

    def end(self) -> None:
        if self._skip or self._collect is not None or self._buffer:
            raise _Malformed("the archive ends inside a member")

    def _header(self, block: bytes) -> None:
        if not any(block):
            self.finished = True
            return
        if not _checksum_matches(block):
            raise _Malformed("a header checksum is wrong")
        typeflag = block[156:157]
        size = _number(block[124:136])
        if typeflag in (_PAX_LOCAL, _PAX_GLOBAL, _GNU_LONG_NAME, _GNU_LONG_LINK):
            if size > MAX_LONG_HEADER_BYTES:
                raise _Malformed("a long header is over the limit", too_large=True)
            self._collect = (typeflag, size)
            return
        pax, self._pax = self._pax, {}
        long_name, self._long_name = self._long_name, None
        long_link, self._long_link = self._long_link, None
        header_only = typeflag in _HEADER_ONLY
        data_size = 0 if header_only else _pax_int(pax.get("size"), size)
        self._skip = _padded(data_size)
        name = pax.get("path")
        if name is None:
            name = long_name if long_name is not None else _header_name(block)
        link = pax.get("linkpath")
        if link is None:
            link = long_link if long_link is not None else _text(block[157:257])
        child = self._child_name(name)
        if child is None or child in self._seen:
            return
        if len(self.children) >= self._max_entries:
            self.full = True
            self.finished = True
            return
        kind: EntryKind = _KINDS.get(typeflag, "other")
        if kind == "hardlink":
            link = link.removeprefix("/")
        self._seen[child] = None
        self.children.append(
            ListingEntry(
                name=child,
                kind=kind,
                size=data_size if kind in ("regular", "other") else 0,
                mode=_number(block[100:108]) & _PERMISSION_BITS,
                uid=_pax_int(pax.get("uid"), _number(block[108:116])),
                gid=_pax_int(pax.get("gid"), _number(block[116:124])),
                mtime=_pax_int(pax.get("mtime"), _number(block[136:148])),
                link_target=link if kind in ("symlink", "hardlink") else "",
            )
        )

    def _apply_extension(self, kind: bytes, data: bytes) -> None:
        if kind == _PAX_LOCAL:
            self._pax = _pax_records(data)
        elif kind == _PAX_GLOBAL:
            _pax_records(data)
        elif kind == _GNU_LONG_NAME:
            self._long_name = _text(data)
        else:
            self._long_link = _text(data)

    def _child_name(self, raw: str) -> str | None:
        name = raw.removeprefix("/").rstrip("/")
        if not name:
            return None
        if self._base:
            if not name.startswith(self._base + "/"):
                return None
            name = name[len(self._base) + 1 :]
        if not name or "/" in name:
            return None
        return name


def _header_name(block: bytes) -> str:
    name = _text(block[0:100])
    if block[257:263] == _USTAR_MAGIC:
        prefix = _text(block[345:500])
        if prefix:
            return f"{prefix}/{name}"
    return name


def _padded(size: int) -> int:
    return -(-size // BLOCK) * BLOCK
