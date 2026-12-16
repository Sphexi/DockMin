"""The integrity record that ends an export: what it covers and which archives it refuses."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from app.services.export_integrity import (
    INTEGRITY_MAX_BYTES,
    INTEGRITY_NAME,
    ArchiveIntegrity,
    IntegrityMismatch,
    archive_integrity,
    open_verified,
)
from app.services.export_sealing import IntegrityKey, SealError
from app.services.stack_import_archive import (
    StackArchiveRefused,
    StackArchiveSummary,
    VolumeFeed,
    inspect_stack_archive,
)
from tests.container_import_support import with_manifest
from tests.export_archive_support import (
    FIXTURE,
    FIXTURE_2,
    FIXTURE_PASSPHRASE,
    FIXTURE_SECRET_NAME,
    FIXTURE_SECRET_VALUE,
    PASSPHRASE,
    members_of,
    with_changed_data,
    with_digests_redone,
    with_record,
)
from tests.stack_import_support import build_archive

TWO_VOLUMES = {"shop_data": {"a.txt": b"first"}, "shop_logs": {"b.txt": b"second"}}

type Change = Callable[[dict[str, Any]], object]


def inspected(directory: Path, archive: bytes) -> StackArchiveSummary:
    path = directory / "upload.tar.gz"
    path.write_bytes(archive)
    return inspect_stack_archive(path)


def record_of(archive: bytes) -> dict[str, Any]:
    record: dict[str, Any] = json.loads(members_of(archive)[INTEGRITY_NAME][1])
    return record


def with_changed_record(archive: bytes, change: Change) -> bytes:
    record = record_of(archive)
    change(record)
    return with_record(archive, json.dumps(record).encode("utf-8"))


def opened(summary: StackArchiveSummary, passphrase: str = PASSPHRASE) -> dict[str, bytes]:
    return open_verified(summary.manifest, summary.integrity, passphrase)


async def test_each_digest_covers_a_volumes_tar_bytes_from_first_header_to_last_padding() -> None:
    archive = await build_archive(volumes=TWO_VOLUMES)

    redone = with_digests_redone(archive)

    assert record_of(redone) == record_of(archive)
    assert [item["prefix"] for item in record_of(archive)["volumes"]] == ["volumes/0", "volumes/1"]


def test_the_format_2_fixture_verifies_with_the_test_passphrase() -> None:
    summary = inspect_stack_archive(FIXTURE_2)

    values = opened(summary, FIXTURE_PASSPHRASE)

    assert values[FIXTURE_SECRET_NAME] == FIXTURE_SECRET_VALUE
    assert summary.integrity is not None
    assert summary.digests == tuple(summary.integrity.volumes)


async def test_one_changed_byte_in_a_volume_is_refused_at_upload_naming_the_volume(
    tmp_path: Path,
) -> None:
    changed = with_changed_data(await build_archive(volumes=TWO_VOLUMES))

    with pytest.raises(StackArchiveRefused, match=r"^Volume 0: the data does not match"):
        inspected(tmp_path, changed)


async def test_changed_data_with_matching_digests_is_refused_by_the_passphrase(
    tmp_path: Path,
) -> None:
    changed = with_digests_redone(with_changed_data(await build_archive()))
    summary = inspected(tmp_path, changed)

    with pytest.raises(IntegrityMismatch):
        opened(summary)


async def test_the_mac_of_another_archive_under_the_same_passphrase_is_refused(
    tmp_path: Path,
) -> None:
    other = record_of(await build_archive())["mac"]
    moved = with_changed_record(await build_archive(), lambda r: r.update(mac=other))
    summary = inspected(tmp_path, moved)

    with pytest.raises(IntegrityMismatch):
        opened(summary)


CHANGES: dict[str, Change] = {
    "volumes reordered": lambda r: r["volumes"].reverse(),
    "volume dropped": lambda r: r["volumes"].pop(),
    "volume repeated": lambda r: r["volumes"].append(r["volumes"][0]),
    "member count": lambda r: r["volumes"][0].update(members=1),
    "size": lambda r: r["volumes"][0].update(size=512),
    "other archive": lambda r: r.update(archive_id="0" * 32),
    "other manifest": lambda r: r.update(manifest_sha256="0" * 64),
    "other version": lambda r: r.update(format_version=1),
    "mac removed": lambda r: r.update(mac=None),
    "mac malformed": lambda r: r.update(mac="short"),
    "unknown field": lambda r: r.update(extra=1),
    "number as text": lambda r: r["volumes"][0].update(size="512"),
}


@pytest.mark.parametrize("label", list(CHANGES))
async def test_a_record_that_does_not_fit_its_archive_is_refused_at_upload(
    tmp_path: Path, label: str
) -> None:
    changed = with_changed_record(await build_archive(volumes=TWO_VOLUMES), CHANGES[label])

    with pytest.raises(StackArchiveRefused):
        inspected(tmp_path, changed)


@pytest.mark.parametrize(
    ("records", "message"),
    [
        ([], "ends without its integrity record"),
        ([b"not json"], "integrity record is not valid"),
        ([b"[" * INTEGRITY_MAX_BYTES], "integrity record is not valid"),
        ([b" " * (INTEGRITY_MAX_BYTES + 1)], "holds a document that is not usable"),
    ],
    ids=["missing", "not json", "nested deeply", "over the cap"],
)
async def test_a_missing_or_unreadable_record_is_refused(
    tmp_path: Path, records: list[bytes], message: str
) -> None:
    archive = with_record(await build_archive(), *records)

    with pytest.raises(StackArchiveRefused, match=message):
        inspected(tmp_path, archive)


async def test_a_member_after_the_record_is_refused(tmp_path: Path) -> None:
    archive = await build_archive()
    record = members_of(archive)[INTEGRITY_NAME][1]

    with pytest.raises(StackArchiveRefused, match="after its integrity record"):
        inspected(tmp_path, with_record(archive, record, record))


async def test_an_archive_relabelled_as_version_1_without_its_record_does_not_open(
    tmp_path: Path,
) -> None:
    relabelled = with_record(with_manifest(await build_archive(), format_version=1))
    summary = inspected(tmp_path, relabelled)

    with pytest.raises(SealError):
        opened(summary)


async def test_an_archive_relabelled_as_version_1_with_its_record_is_refused(
    tmp_path: Path,
) -> None:
    relabelled = with_manifest(await build_archive(), format_version=1)

    with pytest.raises(StackArchiveRefused):
        inspected(tmp_path, relabelled)


async def test_an_archive_without_a_passphrase_has_digests_and_no_mac(tmp_path: Path) -> None:
    archive = await build_archive(passphrase=None)

    summary = inspected(tmp_path, archive)

    assert summary.integrity is not None and summary.integrity.mac is None
    assert archive_integrity(summary.manifest, opened=False) is ArchiveIntegrity.UNPROTECTED
    with pytest.raises(StackArchiveRefused):
        inspected(tmp_path, with_changed_data(archive))


def test_a_version_1_archive_is_read_without_a_record() -> None:
    summary = inspect_stack_archive(FIXTURE)

    assert summary.integrity is None and not summary.manifest.has_integrity_record
    assert archive_integrity(summary.manifest, opened=True) is ArchiveIntegrity.VERIFIED


async def test_a_feed_refuses_data_that_changed_after_inspection_before_its_tar_ends(
    tmp_path: Path,
) -> None:
    archive = await build_archive(volumes=TWO_VOLUMES)
    digests = inspected(tmp_path, archive).digests
    path = tmp_path / "changed.tar.gz"
    path.write_bytes(with_changed_data(archive))
    feed = VolumeFeed(path, digests=digests)
    served: list[bytes] = []

    with pytest.raises(StackArchiveRefused, match="does not match"):
        served.extend(feed.tar("volumes/0"))
    feed.close()

    assert served == []


def test_the_integrity_key_is_not_in_its_repr() -> None:
    key = b"k" * 32

    assert key.decode() not in repr(IntegrityKey(key))
