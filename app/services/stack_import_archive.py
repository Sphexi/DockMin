"""Validates a stack export archive and streams each volume's data for the Engine; blocking."""

import gzip
import hashlib
import tarfile
import zlib
from collections.abc import Generator, Iterator, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass, field
from itertools import chain, pairwise
from pathlib import Path
from typing import Final

from pydantic import ValidationError

from app.services.build_context_archive import (
    ContextRefused,
    InspectedContext,
    inspect_context,
)
from app.services.export_integrity import (
    INTEGRITY_MAX_BYTES,
    INTEGRITY_NAME,
    DigestingSource,
    IntegrityRecord,
    IntegrityRecordInvalid,
    VolumeDigest,
    parse_integrity_record,
)
from app.services.export_manifest import (
    MANIFEST_MAX_BYTES,
    MANIFEST_NAME,
    VOLUMES_DIRECTORY,
    CompanionFile,
    ContextEntry,
    ExportFormatError,
    ExportManifest,
    MemberRef,
    parse_manifest,
)
from app.services.volume_export_writer import ReadEntry, StreamMalformed, TarReader
from app.services.volume_import_archive import (
    MAX_EXTRACTED_BYTES,
    MAX_MEMBERS,
    ArchiveLimits,
    ArchiveSummary,
    Member,
    VolumeArchiveRefused,
    VolumeChecker,
    read_skipped,
    rewrite_members,
)
from app.services.volume_manifest import FORMAT_VERSION as VOLUME_FORMAT_VERSION
from app.services.volume_manifest import MANIFEST_NAME as VOLUME_MANIFEST_NAME
from app.services.volume_manifest import SKIPPED_NAME, VolumeManifest

__all__ = [
    "MAX_UPLOAD_BYTES",
    "ContextFacts",
    "StackArchiveRefused",
    "StackArchiveSummary",
    "StackLimits",
    "VolumeFeed",
    "VolumeSummary",
    "inspect_container_archive",
    "inspect_stack_archive",
    "read_contexts",
    "stack_volume_tar",
]

MAX_UPLOAD_BYTES: Final = 7 * 1024**3
_GZIP_MAGIC: Final = b"\x1f\x8b"
_READ_BYTES: Final = 256 * 1024
_DOCUMENT_CHUNK: Final = 1024 * 1024
_VOLUMES_PREFIX: Final = f"{VOLUMES_DIRECTORY}/"
_VOLUME_MANIFEST_MAX: Final = 1024 * 1024
_SKIPPED_MAX: Final = 16 * 1024 * 1024
_DOCUMENTS_ALLOWANCE: Final = 128 * 1024 + 20 * 65_536 + 64 * 1024 * 1024
_REGULAR: Final = (tarfile.REGTYPE, tarfile.AREGTYPE, tarfile.CONTTYPE)
_DISPLAY_CHARS: Final = 80


class StackArchiveRefused(Exception):
    """The archive broke a rule; `member` is a printable, truncated form of the entry at fault."""

    def __init__(
        self, message: str, member: str | None = None, *, version: int | None = None
    ) -> None:
        super().__init__(message)
        self.message = message
        self.member = None if member is None else _display(member)
        self.version = version


@dataclass(frozen=True, slots=True)
class StackLimits:
    """Bounds on a stack archive: entries and file data across every volume."""

    max_members: int = MAX_MEMBERS
    max_bytes: int = MAX_EXTRACTED_BYTES

    @property
    def volumes(self) -> ArchiveLimits:
        """Return the bounds applied to the volumes together."""
        return ArchiveLimits(self.max_members, self.max_bytes)

    @property
    def ceiling(self) -> int:
        """The most decompressed bytes read before the archive is refused."""
        return (
            self.volumes.ceiling
            + _DOCUMENTS_ALLOWANCE
            + MANIFEST_MAX_BYTES
            + INTEGRITY_MAX_BYTES
            + 64 * (_VOLUME_MANIFEST_MAX + _SKIPPED_MAX)
        )


@dataclass(frozen=True, slots=True)
class VolumeSummary:
    """One volume of the archive and what its data holds."""

    prefix: str
    manifest: VolumeManifest
    summary: ArchiveSummary


@dataclass(frozen=True, slots=True)
class ContextFacts:
    """What inspecting a build context found, as opposed to what the manifest declares."""

    member_count: int
    extracted_size: int
    compressed: bool


@dataclass(frozen=True, slots=True)
class StackArchiveSummary:
    """What a validated stack archive holds. File contents and the stack file are kept here.

    `digests` are those of the data that was read, equal to the ones in `integrity`; its MAC has
    not been checked. `integrity` is None for a version that ends without a record.
    """

    manifest: ExportManifest
    compose_text: str = field(repr=False)
    files: dict[str, str] = field(repr=False)
    volumes: tuple[VolumeSummary, ...]
    contexts: Mapping[str, ContextFacts] = field(default_factory=dict)
    digests: tuple[VolumeDigest, ...] = ()
    integrity: IntegrityRecord | None = None

    @property
    def data_bytes(self) -> int:
        """Return the file data of every volume."""
        return sum(item.summary.bytes for item in self.volumes)


def _display(name: str) -> str:
    return "".join(c if c.isprintable() else "?" for c in name)[:_DISPLAY_CHARS]


class _Entries(Iterator[ReadEntry]):
    """Each tar entry of the archive in order; its body must be read before the next.

    The digest of a volume covers its entries once the entry after them has been taken.
    """

    def __init__(self, path: Path, limits: StackLimits) -> None:
        self._limits = limits
        self._produced = 0
        self._unzipped: gzip.GzipFile | None = None
        self._source = DigestingSource(self._pull)
        self._read = self._walk(path)

    def __next__(self) -> ReadEntry:
        return next(self._read)

    def close(self) -> None:
        """Release the archive file."""
        self._read.close()

    def digest_of(self, prefix: str) -> VolumeDigest | None:
        """Return the digest of what was read of a volume; None when nothing was."""
        return self._source.digest_of(prefix)

    def _pull(self) -> bytes | None:
        if self._unzipped is None:
            return None
        chunk = self._unzipped.read(_READ_BYTES)
        self._produced += len(chunk)
        if self._produced > self._limits.ceiling:
            raise StackArchiveRefused("The archive extracts to more than the limit.")
        return chunk or None

    def _walk(self, path: Path) -> Generator[ReadEntry, None, None]:
        try:
            with path.open("rb") as raw:
                if raw.read(len(_GZIP_MAGIC)) != _GZIP_MAGIC:
                    raise StackArchiveRefused("The file is not a gzip archive.")
                raw.seek(0)
                with gzip.GzipFile(fileobj=raw, mode="rb") as self._unzipped:
                    reader = TarReader(self._source)
                    self._source.begin()
                    while (entry := reader.next()) is not None:
                        self._source.assign(entry.info.name)
                        yield entry
                        entry.body.drain()
                        self._source.begin()
                    self._source.assign(None)
                    self._source.finish()
        except (OSError, EOFError, zlib.error, StreamMalformed):
            raise StackArchiveRefused("The file is not a readable export archive.") from None


def _from_format(error: ExportFormatError) -> StackArchiveRefused:
    return StackArchiveRefused(str(error), version=error.version)


def _from_volume(index: str, error: VolumeArchiveRefused) -> StackArchiveRefused:
    return StackArchiveRefused(f"Volume {index}: {error.message}", error.member, version=None)


def _regular(entry: ReadEntry) -> bool:
    return entry.info.type in _REGULAR


def _read_whole(entry: ReadEntry, limit: int, name: str) -> bytes:
    if not _regular(entry) or entry.info.size > limit:
        raise StackArchiveRefused("The archive holds a document that is not usable.", name)
    try:
        return entry.body.read()
    except StreamMalformed:
        raise StackArchiveRefused("The file is not a readable export archive.") from None


def _read_manifest(entries: Iterator[ReadEntry]) -> tuple[ExportManifest, str]:
    """Return the manifest and the SHA-256 of its bytes in the archive."""
    first = next(entries, None)
    if first is None or first.info.name != MANIFEST_NAME or not _regular(first):
        raise StackArchiveRefused("The archive does not start with manifest.json.")
    if first.info.size > MANIFEST_MAX_BYTES:
        raise StackArchiveRefused("The archive's manifest.json is too large.")
    raw = _read_whole(first, MANIFEST_MAX_BYTES, MANIFEST_NAME)
    try:
        return parse_manifest(raw), hashlib.sha256(raw).hexdigest()
    except ExportFormatError as error:
        raise _from_format(error) from None


def _document_digest(entry: ReadEntry, ref: MemberRef | CompanionFile | ContextEntry) -> bytes:
    """Read a declared document, checking its size and SHA-256; return it."""
    name = entry.info.name
    if not _regular(entry) or entry.info.size != ref.size:
        raise StackArchiveRefused("The archive's members do not match its manifest.", name)
    digest = hashlib.sha256()
    parts: list[bytes] = []
    left = ref.size
    try:
        while left:
            chunk = entry.body.read(min(_DOCUMENT_CHUNK, left))
            if not chunk:
                raise StackArchiveRefused("The file is not a readable export archive.")
            left -= len(chunk)
            digest.update(chunk)
            parts.append(chunk)
    except StreamMalformed:
        raise StackArchiveRefused("The file is not a readable export archive.") from None
    if digest.hexdigest() != ref.sha256:
        raise StackArchiveRefused("The archive's members do not match its manifest.", name)
    return b"".join(parts)


def _decoded(data: bytes, name: str) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise StackArchiveRefused("A document of the archive is not UTF-8 text.", name) from None


def _inspect_whole(data: bytes, name: str) -> InspectedContext:
    try:
        return inspect_context(data)
    except ContextRefused as refused:
        raise StackArchiveRefused(
            f"A build context of the archive is refused: {refused}", name
        ) from None


def _inspected(data: bytes, name: str) -> ContextFacts:
    found = _inspect_whole(data, name)
    return ContextFacts(found.member_count, found.extracted_size, found.compressed)


def _read_documents(
    manifest: ExportManifest, entries: Iterator[ReadEntry]
) -> tuple[str, dict[str, str], dict[str, ContextFacts], ReadEntry | None]:
    """Read the stack file and plain companion files; check every declared document is there.

    Each build context is inspected as an upload would be. Returns the entry that ended the
    documents, the first one below `volumes/` or the integrity record, or None.
    """
    declared = manifest.documents()
    if manifest.stack is None and manifest.kind != "container":
        raise StackArchiveRefused("The archive does not hold a stack.")
    seen: set[str] = set()
    compose = ""
    files: dict[str, str] = {}
    contexts: dict[str, ContextFacts] = {}
    pending: ReadEntry | None = None
    for entry in entries:
        name = entry.info.name
        if name.startswith(_VOLUMES_PREFIX) or _is_record(manifest, entry):
            pending = entry
            break
        ref = declared.get(name)
        if ref is None or name in seen:
            raise StackArchiveRefused("The archive's members do not match its manifest.", name)
        seen.add(name)
        if isinstance(ref, ContextEntry):
            contexts[ref.name] = _inspected(_document_digest(entry, ref), name)
            continue
        text = _decoded(_document_digest(entry, ref), name)
        if isinstance(ref, CompanionFile):
            files[ref.name] = text
        else:
            compose = text
    if seen != declared.keys():
        raise StackArchiveRefused("The archive's members do not match its manifest.")
    return compose, files, contexts, pending


def _is_record(manifest: ExportManifest, entry: ReadEntry) -> bool:
    return manifest.has_integrity_record and entry.info.name == INTEGRITY_NAME


def _split(name: str) -> tuple[str, str]:
    parts = name.split("/", 2)
    if len(parts) < 3 or parts[0] != VOLUMES_DIRECTORY:
        raise StackArchiveRefused("The archive's members do not match its manifest.", name)
    return f"{parts[0]}/{parts[1]}", parts[2]


def _nested(entry: ReadEntry, prefix: str, rest: str) -> ReadEntry:
    info = entry.info.replace(name=rest, deep=False)
    if info.type == tarfile.LNKTYPE and info.linkname.startswith(f"{prefix}/"):
        info.linkname = info.linkname[len(prefix) + 1 :]
    return ReadEntry(info, entry.body)


@dataclass(slots=True)
class _Current:
    prefix: str
    manifest: VolumeManifest
    checker: VolumeChecker
    seen_manifest: bool = False
    finished: bool = False


def _volume_manifest(entry: ReadEntry, section: VolumeManifest, prefix: str) -> None:
    raw = _read_whole(entry, _VOLUME_MANIFEST_MAX, f"{prefix}/{VOLUME_MANIFEST_NAME}")
    try:
        parsed = VolumeManifest.model_validate_json(raw)
    except ValidationError:
        raise StackArchiveRefused(
            "A volume manifest of the archive is not valid.", f"{prefix}/{VOLUME_MANIFEST_NAME}"
        ) from None
    if parsed.format_version > VOLUME_FORMAT_VERSION or parsed != section:
        raise StackArchiveRefused(
            "A volume manifest of the archive differs from the archive's manifest.",
            f"{prefix}/{VOLUME_MANIFEST_NAME}",
        )


def _check_volumes(
    manifest: ExportManifest,
    pending: ReadEntry | None,
    entries: Iterator[ReadEntry],
    limits: StackLimits,
) -> tuple[tuple[VolumeSummary, ...], ReadEntry | None]:
    """Check every volume; return them with the integrity record's entry, which ended them."""
    order = [section.prefix for section in manifest.volumes]
    ordinals = [_ordinal(prefix) for prefix in order]
    # The importer reads the archive once and serves volumes by ascending index.
    if any(later <= earlier for earlier, later in pairwise(ordinals)):
        raise StackArchiveRefused("The archive's volumes are not in ascending order.")
    sections = {section.prefix: section.manifest for section in manifest.volumes}
    done: list[VolumeSummary] = []
    current: _Current | None = None
    used_members = 0
    used_bytes = 0
    record: ReadEntry | None = None

    def finish(volume: _Current) -> None:
        nonlocal used_members, used_bytes
        if not volume.seen_manifest:
            raise StackArchiveRefused(
                "A volume of the archive has no manifest.", f"{volume.prefix}/manifest.json"
            )
        index = volume.prefix.rpartition("/")[2]
        try:
            summary = volume.checker.summary(volume.manifest, require_data=False)
        except VolumeArchiveRefused as refused:
            raise _from_volume(index, refused) from None
        used_members += volume.checker.layout.members
        used_bytes += summary.bytes
        done.append(VolumeSummary(volume.prefix, volume.manifest, summary))

    for entry in chain([] if pending is None else [pending], entries):
        if _is_record(manifest, entry):
            record = entry
            break
        prefix, rest = _split(entry.info.name)
        if prefix not in sections:
            raise StackArchiveRefused(
                "The archive's members do not match its manifest.", entry.info.name
            )
        if current is None or prefix != current.prefix:
            if current is not None:
                finish(current)
            if len(done) >= len(order) or prefix != order[len(done)]:
                raise StackArchiveRefused(
                    "The archive's members do not match its manifest.", entry.info.name
                )
            budget = ArchiveLimits(
                max(0, limits.max_members - used_members), max(0, limits.max_bytes - used_bytes)
            )
            current = _Current(prefix, sections[prefix], VolumeChecker(budget))
        index = prefix.rpartition("/")[2]
        try:
            if current.finished:
                raise StackArchiveRefused(
                    "The archive's members do not match its manifest.", entry.info.name
                )
            if not current.seen_manifest:
                if rest != VOLUME_MANIFEST_NAME:
                    raise StackArchiveRefused(
                        "A volume of the archive has no manifest.", f"{prefix}/manifest.json"
                    )
                _volume_manifest(entry, current.manifest, prefix)
                current.seen_manifest = True
            elif rest == SKIPPED_NAME:
                current.checker.skipped = read_skipped(_nested(entry, prefix, rest))
                current.finished = True
            else:
                current.checker.check(_nested(entry, prefix, rest))
        except VolumeArchiveRefused as refused:
            raise _from_volume(index, refused) from None
    if current is not None:
        finish(current)
    if [item.prefix for item in done] != order:
        raise StackArchiveRefused("The archive's members do not match its manifest.")
    return tuple(done), record


def _check_integrity(
    manifest: ExportManifest, manifest_sha256: str, entry: ReadEntry | None, entries: _Entries
) -> tuple[tuple[VolumeDigest, ...], IntegrityRecord | None]:
    """Compare the record with what was read and check that it ends the archive.

    Returns the digests of the volumes and the record, whose MAC is left to the passphrase.
    """
    digests = tuple(
        digest
        for section in manifest.volumes
        if (digest := entries.digest_of(section.prefix)) is not None
    )
    if not manifest.has_integrity_record:
        return digests, None
    if entry is None:
        raise StackArchiveRefused(
            "The archive ends without its integrity record. It is incomplete or was changed."
        )
    try:
        record = parse_integrity_record(_read_whole(entry, INTEGRITY_MAX_BYTES, INTEGRITY_NAME))
    except IntegrityRecordInvalid:
        raise StackArchiveRefused("The archive's integrity record is not valid.") from None
    if (
        record.format_version != manifest.format_version
        or record.archive_id != manifest.archive_id
        or record.manifest_sha256 != manifest_sha256
        or [item.prefix for item in record.volumes] != [item.prefix for item in digests]
        or (record.mac is None) != (manifest.sealed is None)
    ):
        raise StackArchiveRefused("The archive's integrity record does not match its manifest.")
    for recorded, found in zip(record.volumes, digests, strict=True):
        _require_digest(found, recorded)
    if next(entries, None) is not None:
        raise StackArchiveRefused("The archive has a member after its integrity record.")
    return digests, record


def _require_digest(found: VolumeDigest | None, expected: VolumeDigest) -> None:
    if found != expected:
        raise StackArchiveRefused(
            f"Volume {expected.prefix.rpartition('/')[2]}: the data does not match the digest "
            "taken of it. The archive is damaged or was changed."
        )


def inspect_stack_archive(path: Path, limits: StackLimits | None = None) -> StackArchiveSummary:
    """Read the whole archive and return what it holds, or raise StackArchiveRefused.

    Every member passes the volume importer's rules, each volume under its own prefix, every
    document its declared size and SHA-256, and every volume its digest in the integrity record.
    Nothing is extracted.
    """
    bounds = limits or StackLimits()
    with closing(_Entries(path, bounds)) as entries:
        manifest, sha256 = _read_manifest(entries)
        compose, files, contexts, pending = _read_documents(manifest, entries)
        volumes, last = _check_volumes(manifest, pending, entries, bounds)
        digests, record = _check_integrity(manifest, sha256, last, entries)
    return StackArchiveSummary(manifest, compose, files, volumes, contexts, digests, record)


def inspect_container_archive(path: Path, limits: StackLimits | None = None) -> StackArchiveSummary:
    """Read the whole archive of a container export and return what it holds.

    The archive is checked as a stack archive is; the summary carries no stack file or companion
    files. StackArchiveRefused when the archive does not hold a container.
    """
    bounds = limits or StackLimits()
    with closing(_Entries(path, bounds)) as entries:
        manifest, sha256 = _read_manifest(entries)
        if manifest.kind != "container":
            raise StackArchiveRefused("The archive holds a stack, not a container.")
        _, _, _, pending = _read_documents(manifest, entries)
        volumes, last = _check_volumes(manifest, pending, entries, bounds)
        digests, record = _check_integrity(manifest, sha256, last, entries)
    return StackArchiveSummary(manifest, "", {}, volumes, digests=digests, integrity=record)


def read_contexts(
    path: Path, manifest: ExportManifest, limits: StackLimits | None = None
) -> dict[str, InspectedContext]:
    """Return the build contexts as uploaded, by name; each is digest-checked and inspected."""
    bounds = limits or StackLimits()
    if manifest.stack is None or not manifest.stack.contexts:
        return {}
    wanted = {context.member: context for context in manifest.stack.contexts}
    found: dict[str, InspectedContext] = {}
    with closing(_Entries(path, bounds)) as entries:
        _read_manifest(entries)
        for entry in entries:
            name = entry.info.name
            if name.startswith(_VOLUMES_PREFIX):
                break
            context = wanted.get(name)
            if context is not None:
                found[context.name] = _inspect_whole(_document_digest(entry, context), name)
    if len(found) != len(wanted):
        raise StackArchiveRefused("The archive's members do not match its manifest.")
    return found


def _ordinal(prefix: str) -> int:
    try:
        return int(prefix.rpartition("/")[2])
    except ValueError:
        raise StackArchiveRefused("The archive's members do not match its manifest.") from None


class VolumeFeed:
    """One read of the archive that serves each volume's data once, in the archive's order.

    The archive is decompressed once however many volumes are served. A volume asked for after a
    later one has been served is refused, as is a volume asked for twice. With `digests`, a volume
    whose data is no longer what was inspected is refused before its tar ends.
    """

    def __init__(
        self,
        path: Path,
        limits: StackLimits | None = None,
        *,
        digests: Sequence[VolumeDigest] = (),
    ) -> None:
        self._limits = limits or StackLimits()
        self._entries = _Entries(path, self._limits)
        self._digests = {item.prefix: item for item in digests}
        self._pending: ReadEntry | None = None
        self._served = -1

    def tar(self, prefix: str) -> Generator[bytes, None, None]:
        """Return the volume's data as a tar rooted at the volume, checked as it is read.

        Setuid and setgid bits are cleared and owner ids kept, as for a volume import. The volume's
        own root entry is not written. StackArchiveRefused if the file no longer passes validation
        or the volume is out of order.
        """
        ordinal = _ordinal(prefix)
        if ordinal <= self._served:
            raise StackArchiveRefused("A volume of the archive can be read once, in order.", prefix)
        self._served = ordinal
        return _refusing(rewrite_members(self._members(prefix, ordinal)), prefix.rpartition("/")[2])

    def close(self) -> None:
        """Release the archive file."""
        self._entries.close()

    def _next(self) -> ReadEntry | None:
        if self._pending is not None:
            entry, self._pending = self._pending, None
            return entry
        return next(self._entries, None)

    def _members(self, prefix: str, ordinal: int) -> Iterator[Member]:
        yield from self._checked(prefix, ordinal)
        expected = self._digests.get(prefix)
        if expected is not None:
            _require_digest(self._entries.digest_of(prefix), expected)

    def _checked(self, prefix: str, ordinal: int) -> Iterator[Member]:
        index = prefix.rpartition("/")[2]
        checker = VolumeChecker(self._limits.volumes)
        while (entry := self._next()) is not None:
            name = entry.info.name
            if not name.startswith(_VOLUMES_PREFIX):
                continue
            owner = _split(name)[0]
            if owner != prefix:
                if _ordinal(owner) > ordinal:
                    self._pending = entry
                    return
                continue
            rest = name[len(prefix) + 1 :]
            if rest in (VOLUME_MANIFEST_NAME, SKIPPED_NAME):
                continue
            try:
                yield checker.check(_nested(entry, prefix, rest))
            except VolumeArchiveRefused as refused:
                raise _from_volume(index, refused) from None


def stack_volume_tar(
    path: Path, prefix: str, limits: StackLimits | None = None
) -> Generator[bytes, None, None]:
    """Yield one volume's data as a tar rooted at the volume; the read ends after the volume."""
    feed = VolumeFeed(path, limits)
    return _closing(feed.tar(prefix), feed)


def _closing(
    chunks: Generator[bytes, None, None], feed: VolumeFeed
) -> Generator[bytes, None, None]:
    try:
        yield from chunks
    finally:
        chunks.close()
        feed.close()


def _refusing(chunks: Generator[bytes, None, None], index: str) -> Generator[bytes, None, None]:
    try:
        yield from chunks
    except VolumeArchiveRefused as refused:
        raise _from_volume(index, refused) from None
    finally:
        chunks.close()
