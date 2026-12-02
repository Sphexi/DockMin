"""Tests for the directory listing reader over crafted tar streams."""

import asyncio
from collections.abc import AsyncGenerator

import pytest

from app.docker_engine.archive import (
    ArchiveMalformed,
    DirectoryStream,
    InvalidArchivePath,
    open_directory,
    read_archive,
)
from app.docker_engine.archive_listing import (
    MAX_LONG_HEADER_BYTES,
    DirectoryListing,
    HeaderTooLarge,
    ListingEntry,
    list_container_directory,
    read_listing,
)
from app.docker_engine.engine_http import EngineHttp
from tests.archive_support import (
    END_OF_ARCHIVE,
    GO_MODE_DIR,
    TAR_BLOCK,
    Member,
    build_tar,
    header_block,
    padded,
    pax_record,
    raw_member,
    stat_header,
)
from tests.docker_engine.fake_engine import FakeEngine, Stream

ENV_ID = 1
CONTAINER = "ab" * 32
ARCHIVE_PATH = f"/containers/{CONTAINER}/archive"
SMALL_CHUNK = 100
WHOLE = 1 << 20
TINY_CAP_BYTES = 2 * TAR_BLOCK
HOLD_SECONDS = 60.0
SHORT_SECONDS = 0.05
ARCHIVED_MTIME = 1_700_000_000
ARCHIVED_UID = 1000
ARCHIVED_MODE = 0o640
BODY = b"x" * 700


async def listing_of(
    data: bytes,
    path: str = "/",
    *,
    chunk: int = WHOLE,
    max_bytes: int = 1 << 30,
    max_entries: int = 1000,
    seconds: float = 5.0,
) -> DirectoryListing:
    pieces = [data[start : start + chunk] for start in range(0, len(data), chunk)] or [b""]

    async def chunks() -> AsyncGenerator[bytes, None]:
        for piece in pieces[1:]:
            yield piece

    stream = DirectoryStream(chunks(), pieces[0], path)
    return await read_listing(
        stream,
        path,
        environment_id=ENV_ID,
        max_bytes=max_bytes,
        max_entries=max_entries,
        seconds=seconds,
    )


def names(listing: DirectoryListing) -> list[str]:
    return [entry.name for entry in listing.entries]


def by_name(listing: DirectoryListing) -> dict[str, ListingEntry]:
    return {entry.name: entry for entry in listing.entries}


def root_archive() -> bytes:
    return (
        raw_member("", typeflag=b"5")
        + raw_member("/bin", typeflag=b"5")
        + raw_member("/bin/sh", BODY)
        + raw_member("/etc", typeflag=b"5")
        + raw_member("/etc/hosts", BODY)
        + raw_member("/passwd", BODY, mode=ARCHIVED_MODE)
        + raw_member("/lib", typeflag=b"2", linkname="/usr/lib")
        + raw_member("/copy", typeflag=b"1", linkname="/etc/hosts")
        + raw_member("/dev", typeflag=b"5")
        + raw_member("/dev/console", typeflag=b"3")
        + raw_member("/pipe", typeflag=b"6")
        + raw_member("/odd", typeflag=b"V")
        + END_OF_ARCHIVE
    )


@pytest.mark.parametrize("chunk", [WHOLE, SMALL_CHUNK])
async def test_root_listing_reports_each_type_and_skips_deeper_members(chunk: int) -> None:
    listing = await listing_of(root_archive(), "/", chunk=chunk)

    found = by_name(listing)
    assert names(listing) == ["bin", "etc", "passwd", "lib", "copy", "dev", "pipe", "odd"]
    assert {name: entry.kind for name, entry in found.items()} == {
        "bin": "directory",
        "etc": "directory",
        "passwd": "regular",
        "lib": "symlink",
        "copy": "hardlink",
        "dev": "directory",
        "pipe": "fifo",
        "odd": "other",
    }
    assert (found["passwd"].size, found["passwd"].mode) == (len(BODY), ARCHIVED_MODE)
    assert found["lib"].link_target == "/usr/lib" and found["lib"].size == 0
    assert found["copy"].link_target == "etc/hosts" and found["copy"].size == 0
    assert listing.truncated is None


async def test_a_two_level_path_matches_members_named_from_its_base_name() -> None:
    data = (
        raw_member("site", typeflag=b"5")
        + raw_member("site/inner", typeflag=b"5")
        + raw_member("site/inner/nested.txt", BODY)
        + raw_member("site/index.html", BODY)
        + END_OF_ARCHIVE
    )

    listing = await listing_of(data, "/data/site")

    assert names(listing) == ["inner", "index.html"]


async def test_a_three_level_path_matches_members_named_from_its_base_name() -> None:
    data = (
        raw_member("inner", typeflag=b"5")
        + raw_member("inner/nested.txt", BODY)
        + raw_member("inner/deep", typeflag=b"5")
        + raw_member("inner/deep/x", BODY)
        + END_OF_ARCHIVE
    )

    listing = await listing_of(data, "/data/site/inner/")

    assert names(listing) == ["nested.txt", "deep"]


async def test_a_nested_directory_lists_children_across_interleaved_subtrees() -> None:
    data = (
        raw_member("etc", typeflag=b"5")
        + raw_member("etc/a", typeflag=b"5")
        + raw_member("etc/a/inner", BODY)
        + raw_member("etc2/other", BODY)
        + raw_member("etc/b", BODY)
        + raw_member("etc", typeflag=b"5")
        + raw_member("etc/c", typeflag=b"5")
        + END_OF_ARCHIVE
    )

    listing = await listing_of(data, "/etc")

    assert names(listing) == ["a", "b", "c"]


async def test_a_device_member_lists_as_a_device_with_its_mode_bits() -> None:
    data = raw_member("/dev/console", typeflag=b"3", mode=0o620)

    listing = await listing_of(data, "/dev")

    assert listing.entries[0].kind == "device" and listing.entries[0].mode == 0o620


async def test_control_characters_in_a_name_are_kept_as_archived() -> None:
    data = raw_member("/we\x1bird", BODY)

    listing = await listing_of(data, "/")

    assert names(listing) == ["we\x1bird"]


async def test_pax_and_gnu_headers_supply_long_names_and_numbers() -> None:
    long_name = "n" * 150
    pax = build_tar(Member(f"dir/{long_name}", BODY)) + END_OF_ARCHIVE
    gnu = build_tar(Member(f"dir/{long_name}", BODY), encoding="latin-1") + END_OF_ARCHIVE
    numbers = (
        raw_member(
            "pax", pax_record("path", "dir/viaPax") + pax_record("uid", "4242"), typeflag=b"x"
        )
        + header_block("ignored", size=len(BODY), uid=ARCHIVED_UID, mtime=ARCHIVED_MTIME)
        + padded(BODY)
    )

    from_pax = await listing_of(pax, "/dir")
    from_gnu = await listing_of(gnu, "/dir")
    from_numbers = await listing_of(numbers, "/dir")

    assert names(from_pax) == names(from_gnu) == [long_name]
    assert names(from_numbers) == ["viaPax"]
    assert from_numbers.entries[0].uid == 4242
    assert from_numbers.entries[0].mtime == ARCHIVED_MTIME


@pytest.mark.parametrize("typeflag", [b"x", b"g", b"L", b"K"])
async def test_a_long_header_over_its_cap_is_refused_before_its_data_is_read(
    typeflag: bytes,
) -> None:
    refused = header_block("long", size=MAX_LONG_HEADER_BYTES + 1, typeflag=typeflag)

    with pytest.raises(HeaderTooLarge) as caught:
        await listing_of(refused)

    assert caught.value.code == "malformed"


async def test_a_long_header_at_its_cap_is_read() -> None:
    payload = b"a" * (MAX_LONG_HEADER_BYTES - 1) + b"\0"
    data = raw_member("L", payload, typeflag=b"L") + raw_member("short", BODY)

    listing = await listing_of(data, "/")

    assert len(listing.entries[0].name) == MAX_LONG_HEADER_BYTES - 1
    assert listing.truncated is None


@pytest.mark.parametrize(
    "data",
    [
        header_block("/file", size=len(BODY), checksum_error=1) + BODY,
        raw_member("/file", BODY)[: TAR_BLOCK // 2],
        raw_member("/file", BODY)[: TAR_BLOCK + 10],
    ],
    ids=["bad checksum", "ends inside a header", "ends inside data"],
)
async def test_a_damaged_stream_ends_the_listing_as_malformed(data: bytes) -> None:
    with pytest.raises(ArchiveMalformed) as caught:
        await listing_of(data)

    assert caught.value.code == "malformed"


async def test_a_stream_without_an_end_marker_is_accepted_at_a_member_boundary() -> None:
    listing = await listing_of(raw_member("/file", BODY))

    assert names(listing) == ["file"] and listing.truncated is None


async def test_the_end_of_archive_marker_stops_the_read() -> None:
    data = raw_member("/before", BODY) + END_OF_ARCHIVE + raw_member("/after", BODY)

    listing = await listing_of(data)

    assert names(listing) == ["before"]


async def test_a_listing_over_the_entry_cap_returns_the_cap_and_names_it() -> None:
    cap = 3
    data = b"".join(raw_member(f"/f{number}", BODY) for number in range(cap + 1)) + END_OF_ARCHIVE

    listing = await listing_of(data, max_entries=cap)

    assert names(listing) == ["f0", "f1", "f2"] and listing.truncated == "entries"


async def test_a_listing_exactly_at_the_entry_cap_is_complete() -> None:
    cap = 3
    data = b"".join(raw_member(f"/f{number}", BODY) for number in range(cap)) + END_OF_ARCHIVE

    listing = await listing_of(data, max_entries=cap)

    assert len(listing.entries) == cap and listing.truncated is None


async def test_a_listing_over_the_byte_cap_returns_what_was_read() -> None:
    data = b"".join(raw_member(f"/f{number}", BODY) for number in range(6)) + END_OF_ARCHIVE

    listing = await listing_of(data, chunk=TAR_BLOCK, max_bytes=TINY_CAP_BYTES)

    assert listing.truncated == "bytes"
    assert 0 < len(listing.entries) < 6
    assert TINY_CAP_BYTES < listing.bytes_read < len(data)


async def test_a_listing_over_the_time_cap_returns_what_was_read() -> None:
    first = raw_member("/seen", BODY)

    async def chunks() -> AsyncGenerator[bytes, None]:
        await asyncio.sleep(HOLD_SECONDS)
        yield b""

    stream = DirectoryStream(chunks(), first, "/")
    listing = await read_listing(stream, "/", environment_id=ENV_ID, seconds=SHORT_SECONDS)

    assert names(listing) == ["seen"] and listing.truncated == "time"


async def test_the_root_is_listed_through_the_engine_and_the_response_is_closed(
    engine: FakeEngine, engine_http: EngineHttp
) -> None:
    scripted = Stream([root_archive()], headers=stat_header("/", 4096, GO_MODE_DIR | 0o755))
    engine.route("GET", ARCHIVE_PATH, scripted)

    listing = await list_container_directory(engine_http, CONTAINER, "/")

    assert "bin" in names(listing)
    assert engine.calls("GET", ARCHIVE_PATH)[0].query == {"path": "/"}
    assert scripted.closed == 1


async def test_the_root_is_refused_outside_listing_mode(
    engine: FakeEngine, engine_http: EngineHttp
) -> None:
    with pytest.raises(InvalidArchivePath):
        await open_directory(engine_http, CONTAINER, "/")
    with pytest.raises(InvalidArchivePath):
        await read_archive(engine_http, CONTAINER, "/", limit=1)

    assert engine.calls("GET", ARCHIVE_PATH) == []
