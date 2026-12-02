"""Builders for tar archives and Engine path-stat headers."""

import base64
import io
import json
import tarfile
from dataclasses import dataclass

from app.docker_engine.archive import STAT_HEADER

GO_MODE_DIR = 1 << 31
GO_MODE_SYMLINK = 1 << 27
GO_MODE_DEVICE = 1 << 26
FILE_MODE = 0o644
HEADER = STAT_HEADER


@dataclass(frozen=True, slots=True)
class Member:
    """One tar member to write."""

    name: str
    data: bytes = b""
    type: bytes = tarfile.REGTYPE
    linkname: str = ""
    mode: int = FILE_MODE


def build_tar(*members: Member, encoding: str = "utf-8", tail: bytes = b"") -> bytes:
    """Write a tar of the members; `tail` is appended after the end-of-archive blocks.

    A name in another encoding needs the GNU format, since PAX records are always UTF-8.
    """
    buffer = io.BytesIO()
    layout = tarfile.PAX_FORMAT if encoding == "utf-8" else tarfile.GNU_FORMAT
    with tarfile.open(fileobj=buffer, mode="w", format=layout, encoding=encoding) as tar:
        for member in members:
            info = tarfile.TarInfo(member.name)
            info.type = member.type
            info.linkname = member.linkname
            info.mode = member.mode
            info.size = len(member.data)
            tar.addfile(info, io.BytesIO(member.data) if member.data else None)
    return buffer.getvalue() + tail


def single_file_tar(name: str, data: bytes) -> bytes:
    """Return the archive the Engine sends for one regular file."""
    return build_tar(Member(name, data))


def stat_header(
    name: str, size: int, mode: int = FILE_MODE, link_target: str = ""
) -> dict[str, str]:
    """Return the response header carrying a base64 JSON path stat."""
    document = {
        "name": name,
        "size": size,
        "mode": mode,
        "mtime": "2024-05-06T07:08:09Z",
        "linkTarget": link_target,
    }
    return {HEADER: encode_stat(document)}


def encode_stat(document: object) -> str:
    """Return the base64 form of a JSON document."""
    return base64.b64encode(json.dumps(document).encode("utf-8")).decode("ascii")


TAR_BLOCK = 512
END_OF_ARCHIVE = bytes(2 * TAR_BLOCK)


def header_block(
    name: str,
    *,
    size: int = 0,
    typeflag: bytes = b"0",
    linkname: str = "",
    mode: int = FILE_MODE,
    uid: int = 0,
    gid: int = 0,
    mtime: int = 0,
    checksum_error: int = 0,
) -> bytes:
    """Return one raw 512-byte ustar header; `checksum_error` is added to the stored checksum."""
    block = bytearray(TAR_BLOCK)
    block[0 : len(name.encode())] = name.encode()
    block[100:108] = f"{mode:07o}\0".encode()
    block[108:116] = f"{uid:07o}\0".encode()
    block[116:124] = f"{gid:07o}\0".encode()
    block[124:136] = f"{size:011o}\0".encode()
    block[136:148] = f"{mtime:011o}\0".encode()
    block[148:156] = b" " * 8
    block[156:157] = typeflag
    block[157 : 157 + len(linkname.encode())] = linkname.encode()
    block[257:263] = b"ustar\0"
    block[263:265] = b"00"
    block[148:156] = f"{sum(block) + checksum_error:06o}\0 ".encode()
    return bytes(block)


def padded(data: bytes) -> bytes:
    """Pad data with zeros to a whole number of tar blocks."""
    return data + bytes(-len(data) % TAR_BLOCK)


def raw_member(
    name: str,
    data: bytes = b"",
    *,
    typeflag: bytes = b"0",
    linkname: str = "",
    mode: int = FILE_MODE,
) -> bytes:
    """Return a header block followed by its padded data."""
    block = header_block(name, size=len(data), typeflag=typeflag, linkname=linkname, mode=mode)
    return block + padded(data)


def pax_record(key: str, value: str) -> bytes:
    """Return one pax extended-header record."""
    body = f" {key}={value}\n".encode()
    length = len(body) + 1
    while len(str(length)) + len(body) != length:
        length = len(str(length)) + len(body)
    return f"{length}".encode() + body
