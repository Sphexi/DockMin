"""Descriptions, volume sources and readers for the stack and container export tests."""

import gzip
import hashlib
import io
import json
import tarfile
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

from app.services.export_archive_writer import ExportArchiveStream, VolumeSource
from app.services.export_build import (
    ContextInput,
    EnvironmentInput,
    ExportDescription,
    FileInput,
    PreparedExport,
    VariableInput,
    prepare_export,
)
from app.services.export_integrity import INTEGRITY_NAME
from app.services.export_manifest import ImageReference
from app.services.export_sealing import MINIMUM_COST
from app.services.volume_manifest import VolumeManifest, build_manifest
from tests.volume_export_support import ROOT, chunked, volume_tar

FIXTURE = (
    Path(__file__).resolve().parent / "fixtures" / "export_archive" / "format_version_1.tar.gz"
)
FIXTURE_2 = FIXTURE.with_name("format_version_2.tar.gz")
FIXTURE_PASSPHRASE = "fixture passphrase 1"
FIXTURE_SECRET_NAME = "variable:DB_PASSWORD"
FIXTURE_SECRET_VALUE = b"fixture-db-password"
PASSPHRASE = "sentinel passphrase 1"
SECRET_VALUE = "sentinel-secret-value"
SECRET_FILE_CONTENT = b"sentinel-secret-file-content"
SECRET_ENVIRONMENT_VALUE = "sentinel-environment-secret"
PLAIN_VALUE = "plain-value-visible"
COMPOSE = "services:\n  web:\n    image: nginx:1.27\n"
FILE_NAME = "nginx.conf"
FILE_CONTENT = b"worker_processes 1;\n"
EXPORTED_AT = datetime(2026, 11, 9, 12, 0, tzinfo=UTC)
DIGEST = "sha256:" + "ab" * 32
VOLUME_NAME = "shop-data"
VOLUME_NOTE = b"hello\n"
VOLUME_FILE = "notes/a.txt"


def volume_manifest(name: str = VOLUME_NAME) -> VolumeManifest:
    return build_manifest(
        exported_at=EXPORTED_AT,
        instance_version="0.2.2",
        name=name,
        driver="local",
        labels={"team": "core"},
        options={},
    )


def stack_description(
    *, secret: bool = True, volumes: tuple[VolumeManifest, ...] = (), **changes: object
) -> ExportDescription:
    fields: dict[str, object] = {
        "kind": "compose_stack",
        "name": "shop",
        "description": "Compose stack shop",
        "instance_version": "0.2.2",
        "exported_at": EXPORTED_AT,
        "compose_file": COMPOSE,
        "variables": (
            VariableInput("PLAIN", False, PLAIN_VALUE),
            *((VariableInput("DB_PASSWORD", True, SECRET_VALUE),) if secret else ()),
        ),
        "files": (
            FileInput(FILE_NAME, False, FILE_CONTENT),
            *((FileInput("tls.key", True, SECRET_FILE_CONTENT),) if secret else ()),
        ),
        "contexts": (ContextInput("app", b"context-archive-bytes", False, 1, 20),),
        "images": (ImageReference(reference="nginx:1.27", tag="1.27", digest=DIGEST),),
        "volumes": volumes,
    }
    fields.update(changes)
    return ExportDescription(**fields)  # type: ignore[arg-type]


def container_description(**changes: object) -> ExportDescription:
    fields: dict[str, object] = {
        "kind": "container",
        "name": "web",
        "description": "Container web",
        "instance_version": "0.2.2",
        "exported_at": EXPORTED_AT,
        "form": {"image": "nginx:1.27", "name": "web"},
        "environment": (
            EnvironmentInput("MODE", False, "production"),
            EnvironmentInput("TOKEN", True, SECRET_ENVIRONMENT_VALUE),
        ),
    }
    fields.update(changes)
    return ExportDescription(**fields)  # type: ignore[arg-type]


def prepared(description: ExportDescription, passphrase: str | None = PASSPHRASE) -> PreparedExport:
    return prepare_export(description, passphrase, cost=MINIMUM_COST)


class FakeVolume:
    """A volume source over a tar, recording how its context manager was entered and left."""

    def __init__(self, tar: bytes | None = None, *, fail_after: int | None = None) -> None:
        self.tar = tar if tar is not None else volume_tar({VOLUME_FILE: VOLUME_NOTE})
        self.fail_after = fail_after
        self.entered = 0
        self.exits: list[type[BaseException] | None] = []

    def source(self) -> VolumeSource:
        return VolumeSource(ROOT, self._open)

    def _open(self) -> AbstractAsyncContextManager[AsyncIterator[bytes]]:
        return self._manage()

    @asynccontextmanager
    async def _manage(self) -> AsyncIterator[AsyncIterator[bytes]]:
        self.entered += 1
        try:
            yield self._chunks()
        except BaseException as error:
            self.exits.append(type(error))
            raise
        else:
            self.exits.append(None)

    async def _chunks(self) -> AsyncIterator[bytes]:
        sent = 0
        async for chunk in chunked(self.tar, 1024):
            if self.fail_after is not None and sent >= self.fail_after:
                raise ConnectionError("the source failed")
            sent += 1
            yield chunk


def with_changed_data(archive: bytes) -> bytes:
    """Return the archive with one byte of its first volume file changed and nothing else."""
    raw = bytearray(gzip.decompress(archive))
    with tarfile.open(fileobj=io.BytesIO(bytes(raw))) as tar:
        target = next(m for m in tar if "/data/" in m.name and m.size)
    raw[target.offset_data] ^= 1
    return gzip.compress(bytes(raw), mtime=0)


def with_digests_redone(archive: bytes) -> bytes:
    """Return the archive with its record's digests made to fit it and the MAC left as it was."""
    raw = gzip.decompress(archive)
    with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
        members = tar.getmembers()
        manifest, last = (tar.extractfile(members[0]), tar.extractfile(members[-1]))
        assert manifest is not None and last is not None and members[-1].name == INTEGRITY_NAME
        manifest_content, record = manifest.read(), json.loads(last.read())
    document = json.loads(manifest_content)
    record.update(
        format_version=document["format_version"],
        archive_id=document["archive_id"],
        manifest_sha256=hashlib.sha256(manifest_content).hexdigest(),
    )
    for item in record["volumes"]:
        held = [i for i, m in enumerate(members) if m.name.startswith(f"{item['prefix']}/")]
        data = raw[members[held[0]].offset : members[held[-1] + 1].offset]
        item.update(members=len(held), size=len(data), sha256=hashlib.sha256(data).hexdigest())
    return with_record(archive, json.dumps(record).encode("utf-8"))


def with_record(archive: bytes, *records: bytes) -> bytes:
    """Return the archive ending with these integrity records in place of its own."""
    raw = gzip.decompress(archive)
    with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
        kept = raw[: tar.getmember(INTEGRITY_NAME).offset]
    tail = io.BytesIO()
    with tarfile.open(fileobj=tail, mode="w", format=tarfile.PAX_FORMAT) as out:
        for content in records:
            info = tarfile.TarInfo(INTEGRITY_NAME)
            info.size = len(content)
            out.addfile(info, io.BytesIO(content))
    return gzip.compress(kept + tail.getvalue(), mtime=0)


async def write_archive(stream: ExportArchiveStream) -> bytes:
    try:
        return b"".join([chunk async for chunk in stream])
    finally:
        await stream.aclose()


def members_of(archive: bytes) -> dict[str, tuple[tarfile.TarInfo, bytes]]:
    found: dict[str, tuple[tarfile.TarInfo, bytes]] = {}
    with tarfile.open(fileobj=io.BytesIO(gzip.decompress(archive))) as tar:
        for member in tar:
            source = tar.extractfile(member) if member.isreg() else None
            found[member.name] = (member, source.read() if source is not None else b"")
    return found
