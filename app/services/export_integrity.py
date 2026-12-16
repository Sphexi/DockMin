"""The last member of a stack or container export: digests of its volumes, under the passphrase."""

import hashlib
import io
import json
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from enum import StrEnum
from tarfile import TarFile
from typing import Any, Final

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.auth.errors import ProductError
from app.services.export_manifest import (
    FORMAT_VERSION,
    MAX_VOLUMES,
    VOLUMES_DIRECTORY,
    ExportManifest,
    open_manifest,
)
from app.services.export_sealing import IntegrityKey
from app.services.volume_export_writer import ChunkSource

INTEGRITY_NAME: Final = "integrity.json"
INTEGRITY_MAX_BYTES: Final = 64 * 1024

_SHA256: Final = r"^[0-9a-f]{64}$"
_VOLUMES_PREFIX: Final = f"{VOLUMES_DIRECTORY}/"


class IntegrityRecordInvalid(Exception):
    """The integrity record cannot be read."""


class IntegrityMismatch(ProductError):
    """The passphrase opened the manifest, and the integrity record was not written with it."""

    def __init__(self) -> None:
        super().__init__("The archive's integrity record does not match its passphrase.")


class ArchiveIntegrity(StrEnum):
    """What is known of whether an archive was changed since its export."""

    VERIFIED = "verified"
    NOT_VERIFIED = "not_verified"
    UNPROTECTED = "unprotected"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class VolumeDigest(_Model):
    """The digest of every tar byte of one volume, from its first header to its last padding."""

    prefix: str = Field(
        pattern=r"^volumes/[0-9]{1,3}$", description="Member prefix `volumes/{index}`."
    )
    members: int = Field(
        ge=1, description="Number of members under the prefix, `manifest.json` included."
    )
    size: int = Field(
        ge=1, description="Tar bytes of those members: headers, contents and padding."
    )
    sha256: str = Field(
        pattern=_SHA256, description="SHA-256 of those bytes in archive order, 64 hex digits."
    )


class IntegrityRecord(_Model):
    """What `integrity.json` records of the archive it ends."""

    format_version: int = Field(
        ge=1,
        json_schema_extra={"const": FORMAT_VERSION},
        description="Archive format version, equal to the manifest's.",
    )
    archive_id: str = Field(pattern=r"^[0-9a-f]{32}$", description="The manifest's `archive_id`.")
    manifest_sha256: str = Field(
        pattern=_SHA256, description="SHA-256 of the archive's `manifest.json`, 64 hex digits."
    )
    volumes: list[VolumeDigest] = Field(
        max_length=MAX_VOLUMES, description="One entry for each volume, in archive order."
    )
    mac: str | None = Field(
        pattern=r"^[A-Za-z0-9+/]{43}=$",
        description=(
            "Base64 HMAC-SHA-256 over the record without `mac`, under a key derived from the "
            "passphrase; null when the archive has no sealed values."
        ),
    )


def authenticated_record(record: IntegrityRecord) -> bytes:
    """Return the bytes the MAC covers: the whole record except the MAC itself."""
    document = record.model_dump(mode="json", exclude={"mac"})
    return json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")


def integrity_record(
    manifest: ExportManifest,
    manifest_content: bytes,
    volumes: Sequence[VolumeDigest],
    key: IntegrityKey | None,
) -> bytes:
    """Encode the record of an archive that holds `manifest_content` and these volumes."""
    record = IntegrityRecord(
        format_version=manifest.format_version,
        archive_id=manifest.archive_id,
        manifest_sha256=hashlib.sha256(manifest_content).hexdigest(),
        volumes=list(volumes),
        mac=None,
    )
    if key is not None:
        record = record.model_copy(update={"mac": key.mac(authenticated_record(record))})
    document = record.model_dump(mode="json")
    return (json.dumps(document, sort_keys=True, indent=2) + "\n").encode("utf-8")


def parse_integrity_record(data: bytes) -> IntegrityRecord:
    """Parse a record of at most INTEGRITY_MAX_BYTES, or raise IntegrityRecordInvalid."""
    if len(data) > INTEGRITY_MAX_BYTES:
        raise IntegrityRecordInvalid
    try:
        return IntegrityRecord.model_validate(json.loads(data))
    except (ValueError, ValidationError, RecursionError):
        raise IntegrityRecordInvalid from None


def open_verified(
    manifest: ExportManifest, record: IntegrityRecord | None, passphrase: str
) -> dict[str, bytes]:
    """Verify the manifest and the record, then return the sealed values, with one derivation.

    The caller has compared the record with the digests of the data it describes. Blocking and
    memory-hungry: run it with `asyncio.to_thread`. SealError as `open_manifest_secrets`;
    IntegrityMismatch when only the record fails.
    """
    opened, key = open_manifest(manifest, passphrase)
    if manifest.has_integrity_record and (
        record is None or not key.matches(record.mac, authenticated_record(record))
    ):
        raise IntegrityMismatch
    return opened


def archive_integrity(manifest: ExportManifest, *, opened: bool) -> ArchiveIntegrity:
    """Say what is known of the archive; `opened` is whether its passphrase has opened it."""
    if manifest.sealed is None:
        return ArchiveIntegrity.UNPROTECTED
    return ArchiveIntegrity.VERIFIED if opened else ArchiveIntegrity.NOT_VERIFIED


class _Running:
    def __init__(self, prefix: str) -> None:
        self._prefix = prefix
        self._hash = hashlib.sha256()
        self._size = 0
        self.members = 0

    def absorb(self, data: bytes) -> None:
        self._hash.update(data)
        self._size += len(data)

    def digest(self) -> VolumeDigest:
        return VolumeDigest(
            prefix=self._prefix,
            members=self.members,
            size=self._size,
            sha256=self._hash.hexdigest(),
        )


class _Tap(io.RawIOBase):
    def __init__(self, inner: Any, running: _Running) -> None:
        super().__init__()
        self._inner = inner
        self._running = running

    def write(self, data: Any) -> int:
        self._inner.write(data)
        self._running.absorb(data)
        return len(data)


class WrittenVolume:
    """The digest of one volume as it is written."""

    def __init__(self, prefix: str) -> None:
        self._running = _Running(prefix)

    @contextmanager
    def tap(self, out: TarFile) -> Iterator[None]:
        """Digest every byte `out` is given until the context ends."""
        inner = out.fileobj
        out.fileobj = _Tap(inner, self._running)
        try:
            yield
        finally:
            out.fileobj = inner

    def digest(self, members: int) -> VolumeDigest:
        """Return the digest of what was written, as `members` tar members."""
        self._running.members = members
        return self._running.digest()


class DigestingSource(ChunkSource):
    """A tar source that digests each volume's members as they are read, headers included.

    Call `begin` before a header is read and `assign` with the member's name after it; what is
    read until the next `begin` belongs to that member, its padding included once it is drained.
    """

    def __init__(self, pull: Callable[[], bytes | None]) -> None:
        super().__init__(pull)
        self._volumes: dict[str, _Running] = {}
        self._held: bytearray | None = None
        self._current: _Running | None = None

    def read_exact(self, size: int) -> bytes:
        data = super().read_exact(size)
        if self._held is not None:
            self._held += data
        elif self._current is not None:
            self._current.absorb(data)
        return data

    def begin(self) -> None:
        """Hold what is read until `assign` says which member it belongs to."""
        self._held = bytearray()
        self._current = None

    def assign(self, name: str | None) -> None:
        """Give what was held, and what follows, to the volume the member `name` is in."""
        held, self._held = self._held, None
        if name is None or not name.startswith(_VOLUMES_PREFIX):
            self._current = None
            return
        prefix = "/".join(name.split("/", 2)[:2])
        self._current = self._volumes.setdefault(prefix, _Running(prefix))
        self._current.members += 1
        self._current.absorb(bytes(held or b""))

    def digest_of(self, prefix: str) -> VolumeDigest | None:
        """Return the digest of what was read of a volume; None when nothing was."""
        running = self._volumes.get(prefix)
        return None if running is None else running.digest()
