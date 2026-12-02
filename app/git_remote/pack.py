"""Git packfile reader with bounded inflation, delta resolution and object id verification."""

import asyncio
import hashlib
import struct
import zlib
from dataclasses import dataclass
from typing import Final

from app.git_remote.errors import GitFailure
from app.git_remote.objects import GitObject, ObjectKind, ObjectStore

MIB: Final = 1024 * 1024
PACK_SIGNATURE: Final = b"PACK"
PACK_VERSIONS: Final = frozenset({2, 3})
HEADER_BYTES: Final = 12
CHECKSUM_BYTES: Final = 20
INFLATE_CHUNK: Final = 64 * 1024
MAX_VARINT_BYTES: Final = 10
OID_RAW_LENGTH: Final = 20
OFS_DELTA: Final = 6
REF_DELTA: Final = 7
TYPE_NAMES: Final[dict[int, ObjectKind]] = {1: "commit", 2: "tree", 3: "blob", 4: "tag"}
COPY_OFFSET_BITS: Final = ((0x01, 0), (0x02, 8), (0x04, 16), (0x08, 24))
COPY_SIZE_BITS: Final = ((0x10, 0), (0x20, 8), (0x40, 16))
COPY_ZERO_SIZE: Final = 0x10000


@dataclass(frozen=True, slots=True)
class PackLimits:
    max_pack_bytes: int = 32 * MIB
    max_total_inflated: int = 64 * MIB
    max_blob_bytes: int = 1 * MIB
    max_tree_bytes: int = 4 * MIB
    max_objects: int = 50_000
    max_delta_depth: int = 50

    def object_cap(self, kind: ObjectKind) -> int:
        return self.max_tree_bytes if kind == "tree" else self.max_blob_bytes

    @property
    def delta_cap(self) -> int:
        return max(self.max_tree_bytes, self.max_blob_bytes)


@dataclass(slots=True)
class _Entry:
    offset: int
    kind: ObjectKind | None
    data: bytes
    base_offset: int | None = None
    base_oid: str | None = None


@dataclass(slots=True)
class _Resolved:
    kind: ObjectKind
    data: bytes
    depth: int


class _Budget:
    def __init__(self, limit: int) -> None:
        self._remaining = limit

    def spend(self, amount: int) -> None:
        self._remaining -= amount
        if self._remaining < 0:
            raise GitFailure("git_too_large")


def _invalid() -> GitFailure:
    return GitFailure("git_invalid_response")


def _too_large() -> GitFailure:
    return GitFailure("git_too_large")


def _byte(view: memoryview | bytes, pos: int) -> int:
    if pos >= len(view):
        raise _invalid()
    return view[pos]


def _read_object_header(view: memoryview, pos: int) -> tuple[int, int, int]:
    byte = _byte(view, pos)
    pos += 1
    code = (byte >> 4) & 0x07
    size = byte & 0x0F
    shift = 4
    count = 1
    while byte & 0x80:
        if count >= MAX_VARINT_BYTES:
            raise _invalid()
        byte = _byte(view, pos)
        pos += 1
        count += 1
        size |= (byte & 0x7F) << shift
        shift += 7
    return code, size, pos


def _read_ofs_distance(view: memoryview, pos: int) -> tuple[int, int]:
    byte = _byte(view, pos)
    pos += 1
    distance = byte & 0x7F
    count = 1
    while byte & 0x80:
        if count >= MAX_VARINT_BYTES:
            raise _invalid()
        byte = _byte(view, pos)
        pos += 1
        count += 1
        distance = ((distance + 1) << 7) | (byte & 0x7F)
    return distance, pos


def _inflate(view: memoryview, pos: int, expected: int) -> tuple[bytes, int]:
    """Inflate one zlib stream, never holding more than `expected` + 1 bytes of output."""
    stream = zlib.decompressobj()
    out = bytearray()
    cursor = pos
    try:
        while not stream.eof:
            chunk: bytes | memoryview
            if stream.unconsumed_tail:
                chunk = stream.unconsumed_tail
            else:
                if cursor >= len(view):
                    raise _invalid()
                chunk = view[cursor : cursor + INFLATE_CHUNK]
                cursor += len(chunk)
            out += stream.decompress(chunk, expected - len(out) + 1)
            if len(out) > expected:
                raise _invalid()
    except zlib.error:
        raise _invalid() from None
    if len(out) != expected:
        raise _invalid()
    return bytes(out), cursor - len(stream.unused_data)


def _read_entry(
    view: memoryview, pos: int, limits: PackLimits, budget: _Budget
) -> tuple[_Entry, int]:
    offset = pos
    code, size, pos = _read_object_header(view, pos)
    if code in TYPE_NAMES:
        kind = TYPE_NAMES[code]
        if size > limits.object_cap(kind):
            raise _too_large()
        budget.spend(size)
        data, pos = _inflate(view, pos, size)
        return _Entry(offset, kind, data), pos
    base_offset: int | None = None
    base_oid: str | None = None
    if code == OFS_DELTA:
        distance, pos = _read_ofs_distance(view, pos)
        base_offset = offset - distance
    elif code == REF_DELTA:
        raw = bytes(view[pos : pos + OID_RAW_LENGTH])
        if len(raw) != OID_RAW_LENGTH:
            raise _invalid()
        base_oid = raw.hex()
        pos += OID_RAW_LENGTH
    else:
        raise _invalid()
    if size > limits.delta_cap:
        raise _too_large()
    budget.spend(size)
    data, pos = _inflate(view, pos, size)
    return _Entry(offset, None, data, base_offset, base_oid), pos


def _delta_varint(delta: bytes, pos: int) -> tuple[int, int]:
    value = 0
    shift = 0
    for _ in range(MAX_VARINT_BYTES):
        byte = _byte(delta, pos)
        pos += 1
        value |= (byte & 0x7F) << shift
        shift += 7
        if not byte & 0x80:
            return value, pos
    raise _invalid()


def _apply_delta(base: bytes, delta: bytes, cap: int, budget: _Budget) -> bytes:
    base_size, pos = _delta_varint(delta, 0)
    result_size, pos = _delta_varint(delta, pos)
    if base_size != len(base):
        raise _invalid()
    if result_size > cap:
        raise _too_large()
    budget.spend(result_size)
    out = bytearray()
    while pos < len(delta):
        op = delta[pos]
        pos += 1
        if op & 0x80:
            offset = 0
            size = 0
            for bit, shift in COPY_OFFSET_BITS:
                if op & bit:
                    offset |= _byte(delta, pos) << shift
                    pos += 1
            for bit, shift in COPY_SIZE_BITS:
                if op & bit:
                    size |= _byte(delta, pos) << shift
                    pos += 1
            size = size or COPY_ZERO_SIZE
            if offset + size > len(base) or len(out) + size > result_size:
                raise _invalid()
            out += base[offset : offset + size]
        elif op:
            if pos + op > len(delta) or len(out) + op > result_size:
                raise _invalid()
            out += delta[pos : pos + op]
            pos += op
        else:
            raise _invalid()
    if len(out) != result_size:
        raise _invalid()
    return bytes(out)


def _object_id(kind: ObjectKind, data: bytes) -> str:
    digest = hashlib.sha1(f"{kind} {len(data)}".encode("ascii") + b"\0" + data)
    return digest.hexdigest()


def _resolve(entries: list[_Entry], limits: PackLimits, budget: _Budget) -> ObjectStore:
    offsets = {entry.offset for entry in entries}
    by_offset: dict[int, _Resolved] = {}
    by_oid: dict[str, _Resolved] = {}
    objects: dict[str, GitObject] = {}

    def register(offset: int, resolved: _Resolved) -> None:
        by_offset[offset] = resolved
        oid = _object_id(resolved.kind, resolved.data)
        by_oid[oid] = resolved
        objects[oid] = GitObject(resolved.kind, resolved.data)

    pending: list[_Entry] = []
    for entry in entries:
        if entry.kind is not None:
            register(entry.offset, _Resolved(entry.kind, entry.data, 0))
        elif entry.base_offset is not None and entry.base_offset not in offsets:
            raise _invalid()
        else:
            pending.append(entry)

    while pending:
        unresolved: list[_Entry] = []
        for entry in pending:
            base = (
                by_offset.get(entry.base_offset)
                if entry.base_offset is not None
                else by_oid.get(entry.base_oid or "")
            )
            if base is None:
                unresolved.append(entry)
                continue
            depth = base.depth + 1
            if depth > limits.max_delta_depth:
                raise _too_large()
            data = _apply_delta(base.data, entry.data, limits.object_cap(base.kind), budget)
            register(entry.offset, _Resolved(base.kind, data, depth))
        if len(unresolved) == len(pending):
            raise _invalid()
        pending = unresolved
    return ObjectStore(objects)


def _read_pack(data: bytes, limits: PackLimits) -> ObjectStore:
    if len(data) > limits.max_pack_bytes:
        raise _too_large()
    if len(data) < HEADER_BYTES + CHECKSUM_BYTES or data[:4] != PACK_SIGNATURE:
        raise _invalid()
    version, count = struct.unpack(">II", data[4:HEADER_BYTES])
    if version not in PACK_VERSIONS:
        raise _invalid()
    if count > limits.max_objects:
        raise _too_large()
    body_end = len(data) - CHECKSUM_BYTES
    view = memoryview(data)[:body_end]
    if hashlib.sha1(view).digest() != data[body_end:]:
        raise _invalid()
    budget = _Budget(limits.max_total_inflated)
    entries: list[_Entry] = []
    pos = HEADER_BYTES
    for _ in range(count):
        entry, pos = _read_entry(view, pos, limits, budget)
        entries.append(entry)
    if pos != body_end:
        raise _invalid()
    return _resolve(entries, limits, budget)


async def read_pack(data: bytes, *, limits: PackLimits = PackLimits()) -> ObjectStore:  # noqa: B008
    return await asyncio.to_thread(_read_pack, data, limits)
