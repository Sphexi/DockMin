"""Git object model: the verified object store and commit, tree and tag parsers."""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Final, Literal

from app.git_remote.errors import GitFailure

ObjectKind = Literal["commit", "tree", "blob", "tag"]

MODE_TREE: Final = "40000"
MODE_SYMLINK: Final = "120000"
MODE_SUBMODULE: Final = "160000"

OID_HEX_LENGTH: Final = 40
OID_RAW_LENGTH: Final = 20
MAX_MODE_LENGTH: Final = 7
OBJECT_KINDS: Final = frozenset({"commit", "tree", "blob", "tag"})

_OID = re.compile(r"[0-9a-f]{40}")
_MODE = re.compile(rb"[0-7]{1,7}")


@dataclass(frozen=True, slots=True)
class GitObject:
    kind: ObjectKind
    data: bytes


@dataclass(frozen=True, slots=True)
class CommitObject:
    tree: str
    parents: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class TreeEntry:
    mode: str
    name: str
    oid: str


@dataclass(frozen=True, slots=True)
class TagObject:
    target: str
    kind: str


class ObjectStore:
    """Objects of one pack, keyed by the id computed from their content."""

    def __init__(self, objects: dict[str, GitObject]) -> None:
        self._objects = objects

    def get(self, oid: str) -> GitObject:
        found = self._objects.get(oid)
        if found is None:
            raise GitFailure("git_invalid_response")
        return found

    def find(self, oid: str) -> GitObject | None:
        return self._objects.get(oid)

    def __contains__(self, oid: object) -> bool:
        return oid in self._objects

    def __len__(self) -> int:
        return len(self._objects)

    def __iter__(self) -> Iterator[str]:
        return iter(self._objects)


def _invalid() -> GitFailure:
    return GitFailure("git_invalid_response")


def _oid(text: str) -> str:
    if not _OID.fullmatch(text):
        raise _invalid()
    return text


def _header_lines(data: bytes) -> list[str]:
    head, _, _ = data.partition(b"\n\n")
    try:
        text = head.decode("utf-8")
    except UnicodeDecodeError:
        raise _invalid() from None
    return text.split("\n")


def _field(line: str, name: str) -> str:
    prefix = name + " "
    if not line.startswith(prefix):
        raise _invalid()
    return line[len(prefix) :]


def parse_commit(data: bytes) -> CommitObject:
    lines = _header_lines(data)
    tree = _oid(_field(lines[0], "tree"))
    parents: list[str] = []
    for line in lines[1:]:
        if not line.startswith("parent "):
            break
        parents.append(_oid(line[len("parent ") :]))
    return CommitObject(tree=tree, parents=tuple(parents))


def parse_tag(data: bytes) -> TagObject:
    lines = _header_lines(data)
    if len(lines) < 2:
        raise _invalid()
    target = _oid(_field(lines[0], "object"))
    kind = _field(lines[1], "type")
    if kind not in OBJECT_KINDS:
        raise _invalid()
    return TagObject(target=target, kind=kind)


def parse_tree(data: bytes) -> tuple[TreeEntry, ...]:
    entries: list[TreeEntry] = []
    pos = 0
    while pos < len(data):
        space = data.find(b" ", pos)
        nul = data.find(b"\0", space + 1) if space >= 0 else -1
        if space < 0 or nul < 0 or space - pos > MAX_MODE_LENGTH:
            raise _invalid()
        mode = data[pos:space]
        raw_name = data[space + 1 : nul]
        raw_oid = data[nul + 1 : nul + 1 + OID_RAW_LENGTH]
        if not _MODE.fullmatch(mode) or len(raw_oid) != OID_RAW_LENGTH:
            raise _invalid()
        if not raw_name or b"/" in raw_name or raw_name in (b".", b".."):
            raise _invalid()
        try:
            name = raw_name.decode("utf-8")
        except UnicodeDecodeError:
            raise _invalid() from None
        entries.append(TreeEntry(mode=mode.decode("ascii"), name=name, oid=raw_oid.hex()))
        pos = nul + 1 + OID_RAW_LENGTH
    return tuple(entries)
