"""ContainerFilesService over a fake daemon and the seeded database."""

import dataclasses
import gzip
import io
import tarfile

import pytest

from app.auth.errors import ResourceNotFound, SelfProtected
from app.docker_engine.archive import STAT_HEADER
from app.docker_engine.errors import EnvironmentUnreachable
from app.self_identity import SelfIdentity
from app.services.container_files import (
    ContainerFileBusy,
    ContainerFileRefused,
    ContainerFileSlots,
    ContainerFilesService,
    DownloadStream,
    content_disposition,
)
from tests.access_support import ADMIN, ENV_A, STANDARD, container_id
from tests.archive_support import (
    END_OF_ARCHIVE,
    GO_MODE_DEVICE,
    GO_MODE_DIR,
    GO_MODE_SYMLINK,
    raw_member,
    single_file_tar,
    stat_header,
)
from tests.docker_engine.container_engine import ContainerEngine
from tests.docker_engine.fake_engine import Ending, Reply, Stream, error_reply
from tests.object_support import add_container, rows_of, volume_mount
from tests.self_support import Held, home_identity
from tests.services.conftest import ContainerRig

STARTED = "container_file_download_started"
FINISHED = "container_file_downloaded"
CONTAINER = container_id(1)
ARCHIVE = f"/containers/{CONTAINER}/archive"
FILE_PATH = "/etc/motd"
FILE_NAME = "motd"
CONTENT = bytes(range(256)) * 8
DIRECTORY_PATH = "/srv/site"
CHUNK = 700
OWN_SOURCE = "/srv/dockmin"


def exporter(
    rig: ContainerRig, identity: SelfIdentity | None = None, slots: ContainerFileSlots | None = None
) -> ContainerFilesService:
    return ContainerFilesService(
        authoriser=rig.access.authoriser,
        inspector=rig.inspector,
        activity=rig.recorder,
        self_identity=None if identity is None else Held(identity),
        slots=ContainerFileSlots() if slots is None else slots,
    )


def pieces(data: bytes) -> list[bytes]:
    return [data[i : i + CHUNK] for i in range(0, len(data), CHUNK)]


def serve_file(
    host: ContainerEngine, content: bytes = CONTENT, ending: Ending = Ending.COMPLETE
) -> None:
    probe = Reply(200, b"", stat_header(FILE_NAME, len(content)))
    body = single_file_tar(FILE_NAME, content)
    if ending is not Ending.COMPLETE:
        body = body[: len(body) // 2]
    host.route(
        "GET",
        ARCHIVE,
        probe,
        Stream(pieces(body), ending, headers=stat_header(FILE_NAME, len(content))),
    )


def directory_tar() -> bytes:
    return (
        raw_member("site", typeflag=b"5") + raw_member("site/index.html", CONTENT) + END_OF_ARCHIVE
    )


def with_mounts(identity: SelfIdentity) -> SelfIdentity:
    return dataclasses.replace(identity, mount_sources={ENV_A: frozenset({OWN_SOURCE})})


@pytest.fixture(autouse=True)
def container(host: ContainerEngine) -> None:
    add_container(host, 1, "web", state="running")


async def drain(stream: DownloadStream) -> bytes:
    try:
        return b"".join([chunk async for chunk in stream.body])
    finally:
        await stream.aclose()


async def test_a_listing_sorts_directories_first_shows_links_unfollowed_and_writes_no_row(
    rig: ContainerRig, host: ContainerEngine
) -> None:
    body = (
        raw_member("", typeflag=b"5")
        + raw_member("/zeta", b"z")
        + raw_member("/Beta", typeflag=b"5")
        + raw_member("/alpha", typeflag=b"5")
        + raw_member("/lib", typeflag=b"2", linkname="/usr/lib")
        + END_OF_ARCHIVE
    )
    host.route("GET", ARCHIVE, Reply(200, body, stat_header("/", 4096, GO_MODE_DIR | 0o755)))
    service = exporter(rig)

    listing = await service.list(ADMIN, ENV_A, CONTAINER, "/")

    assert [(e.name, e.kind) for e in listing.entries] == [
        ("alpha", "directory"),
        ("Beta", "directory"),
        ("lib", "symlink"),
        ("zeta", "regular"),
    ]
    assert listing.entries[2].link_target == "/usr/lib"
    assert (listing.parent, listing.truncated) == (None, None)
    assert [r.query for r in host.calls("GET", ARCHIVE)] == [{"path": "/"}]
    assert await rows_of(rig.db) == []


async def test_a_standard_user_is_refused_with_not_found_before_any_archive_call_or_row(
    rig: ContainerRig, host: ContainerEngine
) -> None:
    service = exporter(rig)

    with pytest.raises(ResourceNotFound):
        await service.list(STANDARD, ENV_A, CONTAINER, "/")
    with pytest.raises(ResourceNotFound):
        await service.download(STANDARD, ENV_A, CONTAINER, FILE_PATH)

    assert host.calls("GET", ARCHIVE) == [] and await rows_of(rig.db) == []


async def test_a_file_streams_its_content_with_the_started_row_before_the_first_byte(
    rig: ContainerRig, host: ContainerEngine
) -> None:
    serve_file(host)
    service = exporter(rig)

    stream = await service.download(ADMIN, ENV_A, CONTAINER, FILE_PATH)
    (started,) = await rows_of(rig.db, STARTED)
    before = await rows_of(rig.db, FINISHED)
    received = await drain(stream)

    (finished,) = await rows_of(rig.db, FINISHED)
    assert before == [] and received == CONTENT
    assert (stream.filename, stream.media_type) == (FILE_NAME, "application/octet-stream")
    assert stream.headers["X-Content-Type-Options"] == "nosniff"
    assert stream.headers["Cache-Control"] == "no-store"
    assert stream.headers["Content-Length"] == str(len(CONTENT))
    assert stream.headers["Content-Disposition"].startswith('attachment; filename="motd"')
    assert started["result"] == "success" and started["target_id"] == CONTAINER
    assert started["detail"]["path"] == FILE_PATH and started["detail"]["kind"] == "file"
    assert finished["detail"]["download"] == started["detail"]["download"]
    assert (finished["detail"]["bytes"], finished["detail"]["completed"]) == (len(CONTENT), True)


async def test_a_directory_streams_the_engine_tar_through_gzip_named_for_its_base(
    rig: ContainerRig, host: ContainerEngine
) -> None:
    tar = directory_tar()
    host.route(
        "GET",
        ARCHIVE,
        Stream(pieces(tar), headers=stat_header("site", 4096, GO_MODE_DIR | 0o755)),
    )
    service = exporter(rig)

    stream = await service.download(ADMIN, ENV_A, CONTAINER, DIRECTORY_PATH)
    received = await drain(stream)

    with tarfile.open(fileobj=io.BytesIO(gzip.decompress(received))) as unpacked:
        extracted = unpacked.extractfile("site/index.html")
        assert extracted is not None and extracted.read() == CONTENT
    (started,) = await rows_of(rig.db, STARTED)
    (finished,) = await rows_of(rig.db, FINISHED)
    assert (stream.filename, stream.media_type) == ("site.tar.gz", "application/gzip")
    assert "Content-Length" not in stream.headers and started["detail"]["kind"] == "directory"
    assert finished["detail"]["completed"] is True and finished["detail"]["bytes"] == len(received)


OTHER = container_id(2)


@pytest.mark.parametrize(
    ("identity", "mounts", "target"),
    [
        pytest.param(home_identity(container=CONTAINER), [], CONTAINER, id="own-container"),
        pytest.param(
            with_mounts(home_identity(volumes=("dockmin-data",))),
            [volume_mount("dockmin-data")],
            OTHER,
            id="protected-volume",
        ),
        pytest.param(
            with_mounts(home_identity()),
            [{"Type": "bind", "Source": OWN_SOURCE + "/db", "Destination": "/x", "RW": True}],
            OTHER,
            id="inside-protected-path",
        ),
        pytest.param(home_identity(), [], OTHER, id="mounts-unknown"),
    ],
)
async def test_a_container_sharing_dockmins_mounts_is_refused_with_a_failure_row(
    rig: ContainerRig,
    host: ContainerEngine,
    identity: SelfIdentity,
    mounts: list[dict[str, object]],
    target: str,
) -> None:
    add_container(host, 2, "shared", state="running", mounts=mounts)
    service = exporter(rig, identity)

    with pytest.raises(SelfProtected):
        await service.download(ADMIN, ENV_A, target, FILE_PATH)
    with pytest.raises(SelfProtected):
        await service.list(ADMIN, ENV_A, target, "/")

    (row,) = await rows_of(rig.db, STARTED)
    assert row["result"] == "failure" and row["detail"]["reason"] == "self_protected"
    assert host.calls("GET", f"/containers/{target}/archive") == []


@pytest.mark.parametrize(
    ("path", "probe", "reason"),
    [
        pytest.param(
            "/etc/link",
            Reply(200, b"", stat_header("link", 0, GO_MODE_SYMLINK | 0o777, "/etc/motd")),
            "symlink",
            id="symlink",
        ),
        pytest.param(
            "/dev/console",
            Reply(200, b"", stat_header("console", 0, GO_MODE_DEVICE | 0o600)),
            "not_regular_file",
            id="device",
        ),
        pytest.param("/gone", error_reply(404), "missing", id="missing"),
        pytest.param(
            "/bad",
            Reply(200, b"", {STAT_HEADER: "!!"}),
            "malformed",
            id="malformed-stat",
        ),
    ],
)
async def test_a_path_that_is_not_a_file_or_directory_is_refused_with_a_failure_row(
    rig: ContainerRig, host: ContainerEngine, path: str, probe: Reply, reason: str
) -> None:
    host.route("GET", ARCHIVE, probe)
    service = exporter(rig)

    with pytest.raises(ContainerFileRefused) as refused:
        await service.download(ADMIN, ENV_A, CONTAINER, path)

    (row,) = await rows_of(rig.db, STARTED)
    assert refused.value.reason == reason == row["detail"]["reason"]
    assert row["result"] == "failure" and row["detail"]["path"] == path
    assert await rows_of(rig.db, FINISHED) == []


@pytest.mark.parametrize("path", ["relative/path", "/a//b", "/a/../b", "/", "/with\ncontrol"])
async def test_an_invalid_path_is_refused_before_any_archive_call(
    rig: ContainerRig, host: ContainerEngine, path: str
) -> None:
    service = exporter(rig)

    with pytest.raises(ContainerFileRefused) as refused:
        await service.download(ADMIN, ENV_A, CONTAINER, path)

    (row,) = await rows_of(rig.db, STARTED)
    assert refused.value.reason == row["detail"]["reason"] == "invalid_path"
    assert host.calls("GET", ARCHIVE) == []


async def test_a_client_that_leaves_and_a_stall_write_a_finished_row_that_did_not_complete(
    rig: ContainerRig, host: ContainerEngine
) -> None:
    serve_file(host, ending=Ending.HOLD)
    service = exporter(rig)
    left = await service.download(ADMIN, ENV_A, CONTAINER, FILE_PATH)
    first = await left.body.__anext__()
    await left.aclose()
    await left.aclose()
    serve_file(host, ending=Ending.STALL)
    stalled = await service.download(ADMIN, ENV_A, CONTAINER, FILE_PATH)
    with pytest.raises(EnvironmentUnreachable):
        await drain(stalled)

    interrupted, unreachable = await rows_of(rig.db, FINISHED)
    assert interrupted["result"] == "failure" and unreachable["result"] == "failure"
    assert interrupted["detail"]["reason"] == "interrupted"
    assert interrupted["detail"]["completed"] is False
    assert interrupted["detail"]["bytes"] == len(first)
    assert unreachable["detail"]["reason"] == "unreachable"
    assert unreachable["detail"]["completed"] is False and unreachable["detail"]["bytes"] > 0


async def test_a_second_download_is_refused_while_one_runs_and_allowed_once_it_ends(
    rig: ContainerRig, host: ContainerEngine
) -> None:
    serve_file(host)
    service = exporter(rig)
    running = await service.download(ADMIN, ENV_A, CONTAINER, FILE_PATH)

    with pytest.raises(ContainerFileBusy):
        await service.download(ADMIN, ENV_A, CONTAINER, FILE_PATH)
    await drain(running)
    serve_file(host)
    again = await service.download(ADMIN, ENV_A, CONTAINER, FILE_PATH)
    await drain(again)

    reasons = [r["detail"].get("reason") for r in await rows_of(rig.db, STARTED)]
    assert reasons == [None, "download_busy", None]


def test_listing_slots_allow_two_per_user_and_eight_across_the_instance() -> None:
    slots = ContainerFileSlots()
    with slots.hold_listing(1), slots.hold_listing(1):
        with pytest.raises(ContainerFileBusy), slots.hold_listing(1):
            pass
        with slots.hold_listing(2):
            pass
    holders = [slots.hold_listing(user) for user in range(8)]
    for holder in holders:
        holder.__enter__()
    with pytest.raises(ContainerFileBusy), slots.hold_listing(99):
        pass
    for holder in holders:
        holder.__exit__(None, None, None)
    with slots.hold_listing(99):
        pass


def test_download_slots_allow_one_per_environment_and_two_across_the_instance() -> None:
    slots = ContainerFileSlots()
    first = slots.acquire_download(1)
    second = slots.acquire_download(2)

    with pytest.raises(ContainerFileBusy):
        slots.acquire_download(1)
    with pytest.raises(ContainerFileBusy):
        slots.acquire_download(3)
    first.release()
    first.release()
    slots.acquire_download(1).release()
    second.release()


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        pytest.param("motd", "attachment; filename=\"motd\"; filename*=UTF-8''motd", id="plain"),
        pytest.param(
            'a"b;c.txt',
            "attachment; filename=\"a_b_c.txt\"; filename*=UTF-8''a%22b%3Bc.txt",
            id="quote-and-semicolon",
        ),
        pytest.param(
            "café\n",
            "attachment; filename=\"caf__\"; filename*=UTF-8''caf%C3%A9%0A",
            id="non-ascii-and-control",
        ),
    ],
)
def test_the_disposition_carries_an_ascii_fallback_and_an_encoded_filename(
    name: str, expected: str
) -> None:
    assert content_disposition(name) == expected
