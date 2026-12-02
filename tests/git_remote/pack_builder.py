"""Builds Git packs, objects and corrupt variants in pure Python for tests."""

import hashlib
import struct
import zlib
from collections.abc import Sequence
from dataclasses import dataclass, field

TYPE_CODES = {"commit": 1, "tree": 2, "blob": 3, "tag": 4}
OFS_DELTA = 6
REF_DELTA = 7
SIGNATURE = b"PACK"
INSERT_CHUNK = 127


def object_id(kind: str, data: bytes) -> str:
    return hashlib.sha1(f"{kind} {len(data)}".encode("ascii") + b"\0" + data).hexdigest()


def commit_data(
    tree: str, parents: Sequence[str] = (), message: str = "message", extra_header: str = ""
) -> bytes:
    lines = [f"tree {tree}", *(f"parent {parent}" for parent in parents)]
    lines += ["author A <a@example.test> 0 +0000", "committer A <a@example.test> 0 +0000"]
    if extra_header:
        lines.append(extra_header)
    return ("\n".join(lines) + "\n\n" + message + "\n").encode("utf-8")


def tree_data(entries: Sequence[tuple[str, str, str]]) -> bytes:
    """Entries are (mode, name, oid)."""
    return b"".join(
        mode.encode("ascii") + b" " + name.encode("utf-8") + b"\0" + bytes.fromhex(oid)
        for mode, name, oid in entries
    )


def tag_data(target: str, kind: str, name: str = "v1") -> bytes:
    return (
        f"object {target}\ntype {kind}\ntag {name}\ntagger A <a@example.test> 0 +0000\n\nmessage\n"
    ).encode()


def size_varint(value: int) -> bytes:
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def entry_header(type_code: int, size: int) -> bytes:
    first = (type_code << 4) | (size & 0x0F)
    size >>= 4
    out = bytearray()
    if size:
        out.append(first | 0x80)
        out += size_varint(size)
    else:
        out.append(first)
    return bytes(out)


def ofs_distance(distance: int) -> bytes:
    out = bytearray([distance & 0x7F])
    distance >>= 7
    while distance:
        distance -= 1
        out.insert(0, 0x80 | (distance & 0x7F))
        distance >>= 7
    return bytes(out)


def copy_op(offset: int, size: int) -> bytes:
    op = 0x80
    args = bytearray()
    for index in range(4):
        part = (offset >> (8 * index)) & 0xFF
        if part:
            op |= 1 << index
            args.append(part)
    for index in range(3):
        part = (size >> (8 * index)) & 0xFF
        if part:
            op |= 0x10 << index
            args.append(part)
    return bytes([op]) + bytes(args)


def insert_ops(data: bytes) -> bytes:
    return b"".join(
        bytes([len(piece)]) + piece
        for piece in (data[i : i + INSERT_CHUNK] for i in range(0, len(data), INSERT_CHUNK))
    )


def delta_bytes(base_size: int, result_size: int, instructions: bytes) -> bytes:
    return size_varint(base_size) + size_varint(result_size) + instructions


def delta_between(base: bytes, target: bytes) -> bytes:
    """Delta that copies the shared prefix from the base and inserts the remainder."""
    common = 0
    while common < min(len(base), len(target)) and base[common] == target[common]:
        common += 1
    instructions = (copy_op(0, common) if common else b"") + insert_ops(target[common:])
    return delta_bytes(len(base), len(target), instructions)


@dataclass
class PackBuilder:
    entries: list[bytes] = field(default_factory=list)
    offsets: list[int] = field(default_factory=list)
    _next_offset: int = 12

    def _append(self, raw: bytes) -> int:
        self.offsets.append(self._next_offset)
        self.entries.append(raw)
        self._next_offset += len(raw)
        return len(self.entries) - 1

    def add(self, kind: str, data: bytes) -> str:
        self._append(entry_header(TYPE_CODES[kind], len(data)) + zlib.compress(data))
        return object_id(kind, data)

    def add_raw(self, type_code: int, declared_size: int, body: bytes) -> int:
        return self._append(entry_header(type_code, declared_size) + body)

    def add_ofs_delta(self, base_index: int, delta: bytes) -> int:
        distance = self._next_offset - self.offsets[base_index]
        header = entry_header(OFS_DELTA, len(delta)) + ofs_distance(distance)
        return self._append(header + zlib.compress(delta))

    def add_ofs_delta_at(self, distance: int, delta: bytes) -> int:
        header = entry_header(OFS_DELTA, len(delta)) + ofs_distance(distance)
        return self._append(header + zlib.compress(delta))

    def add_ref_delta(self, base_oid: str, delta: bytes) -> int:
        header = entry_header(REF_DELTA, len(delta)) + bytes.fromhex(base_oid)
        return self._append(header + zlib.compress(delta))

    def build(
        self,
        *,
        version: int = 2,
        count: int | None = None,
        signature: bytes = SIGNATURE,
        trailing: bytes = b"",
        valid_checksum: bool = True,
    ) -> bytes:
        declared = len(self.entries) if count is None else count
        body = signature + struct.pack(">II", version, declared) + b"".join(self.entries) + trailing
        checksum = hashlib.sha1(body).digest()
        if not valid_checksum:
            checksum = bytes([checksum[0] ^ 0xFF]) + checksum[1:]
        return body + checksum


def pack_of(objects: Sequence[tuple[str, bytes]]) -> bytes:
    builder = PackBuilder()
    for kind, data in objects:
        builder.add(kind, data)
    return builder.build()
