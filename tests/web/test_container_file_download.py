"""The container file download route over a fake daemon."""

import asyncio
import gzip
import io
import tarfile
from collections.abc import AsyncIterator, MutableMapping
from contextlib import AsyncExitStack
from typing import Any

import anyio
import pytest
from httpx import AsyncClient

from app.docker_engine.registry import EngineClientRegistry
from app.services.container_files import ContainerFileSlots
from app.web.container_file_routes import DownloadResponse
from app.wiring.containers import open_container_files
from tests.access_support import ADMIN, container_id
from tests.archive_support import (
    END_OF_ARCHIVE,
    GO_MODE_DIR,
    GO_MODE_SYMLINK,
    raw_member,
    single_file_tar,
    stat_header,
)
from tests.docker_engine.container_engine import ContainerEngine
from tests.docker_engine.fake_engine import Ending, Reply, Stream, error_reply
from tests.environment_support import activity_rows
from tests.object_support import add_container
from tests.web.environment_support import World

OK, BAD, NOT_FOUND, CONFLICT, TOO_MANY = 200, 400, 404, 409, 429
STARTED = "container_file_download_started"
FINISHED = "container_file_downloaded"
CONTAINER = container_id(1)
ARCHIVE = f"/containers/{CONTAINER}/archive"
FILE_PATH = "/etc/motd"
FILE_NAME = "motd"
CONTENT = bytes(range(256)) * 8
CHUNK = 700
DIRECTORY_PATH = "/srv/site"


@pytest.fixture
async def host(world: World) -> AsyncIterator[ContainerEngine]:
    fake = ContainerEngine()
    add_container(fake, 1, "web", state="running")
    engine = world.app.state.runtime.engine
    registry = EngineClientRegistry(lambda settings: fake.bundle())
    engine.registry = registry
    yield fake
    await registry.aclose()


def pieces(data: bytes) -> list[bytes]:
    return [data[i : i + CHUNK] for i in range(0, len(data), CHUNK)]


def serve_file(host: ContainerEngine, ending: Ending = Ending.COMPLETE) -> None:
    headers = stat_header(FILE_NAME, len(CONTENT))
    body = single_file_tar(FILE_NAME, CONTENT)
    if ending is not Ending.COMPLETE:
        body = body[: len(body) // 2]
    host.route(
        "GET", ARCHIVE, Reply(200, b"", headers), Stream(pieces(body), ending, headers=headers)
    )


def download_path(world: World, path: str, container: str = CONTAINER) -> str:
    return f"/environments/{world.remote_id}/containers/{container}/files/download?path={path}"


async def rows(world: World, action: str) -> list[dict[str, Any]]:
    async with world.app.state.runtime.database.session() as db:
        return [r for r in await activity_rows(db) if r["action"] == action]


async def test_a_file_downloads_as_an_attachment_with_paired_rows(
    admin_client: AsyncClient, world: World, host: ContainerEngine
) -> None:
    serve_file(host)

    response = await admin_client.get(download_path(world, FILE_PATH))

    (started,) = await rows(world, STARTED)
    (finished,) = await rows(world, FINISHED)
    assert response.status_code == OK and response.content == CONTENT
    assert response.headers["content-type"] == "application/octet-stream"
    assert response.headers["content-disposition"].startswith('attachment; filename="motd"')
    assert "filename*=UTF-8''motd" in response.headers["content-disposition"]
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    assert finished["detail"]["download"] == started["detail"]["download"]
    assert finished["detail"]["completed"] is True


async def test_a_directory_downloads_as_a_gzip_tar_named_for_its_base(
    admin_client: AsyncClient, world: World, host: ContainerEngine
) -> None:
    tar = (
        raw_member("site", typeflag=b"5") + raw_member("site/index.html", CONTENT) + END_OF_ARCHIVE
    )
    host.route(
        "GET", ARCHIVE, Stream(pieces(tar), headers=stat_header("site", 4096, GO_MODE_DIR | 0o755))
    )

    response = await admin_client.get(download_path(world, DIRECTORY_PATH))

    assert response.status_code == OK and response.headers["content-type"] == "application/gzip"
    assert 'filename="site.tar.gz"' in response.headers["content-disposition"]
    with tarfile.open(fileobj=io.BytesIO(gzip.decompress(response.content))) as unpacked:
        extracted = unpacked.extractfile("site/index.html")
        assert extracted is not None and extracted.read() == CONTENT


async def test_a_standard_user_gets_one_not_found_and_nothing_is_recorded(
    standard_client: AsyncClient, world: World, host: ContainerEngine
) -> None:
    serve_file(host)

    response = await standard_client.get(download_path(world, FILE_PATH))

    assert response.status_code == NOT_FOUND
    assert await rows(world, STARTED) == [] and host.calls("GET", ARCHIVE) == []


@pytest.mark.parametrize(
    ("path", "probe", "status"),
    [
        pytest.param("/gone", error_reply(404), NOT_FOUND, id="missing"),
        pytest.param(
            "/etc/link",
            Reply(200, b"", stat_header("link", 0, GO_MODE_SYMLINK | 0o777, "/etc/motd")),
            CONFLICT,
            id="symlink",
        ),
        pytest.param("relative/path", None, BAD, id="invalid"),
        pytest.param("/", None, BAD, id="root"),
    ],
)
async def test_a_path_that_cannot_be_downloaded_is_refused_with_a_failure_row(
    admin_client: AsyncClient,
    world: World,
    host: ContainerEngine,
    path: str,
    probe: Reply | None,
    status: int,
) -> None:
    if probe is not None:
        host.route("GET", ARCHIVE, probe)

    response = await admin_client.get(download_path(world, path))

    (started,) = await rows(world, STARTED)
    assert response.status_code == status and started["result"] == "failure"
    assert await rows(world, FINISHED) == []


async def test_a_path_beyond_the_bound_or_missing_is_a_validation_error(
    admin_client: AsyncClient, world: World, host: ContainerEngine
) -> None:
    missing = await admin_client.get(download_path(world, "")[: -len("?path=")])
    long = await admin_client.get(download_path(world, "/" + "a" * 5000))

    assert {missing.status_code, long.status_code} <= {400, 422}
    assert host.calls("GET", ARCHIVE) == []


async def test_a_busy_environment_answers_429_and_the_slot_is_free_afterwards(
    admin_client: AsyncClient, world: World, host: ContainerEngine
) -> None:
    serve_file(host)
    slots: ContainerFileSlots = world.app.state.runtime.container_file_slots
    held = slots.acquire_download(world.remote_id)

    refused = await admin_client.get(download_path(world, FILE_PATH))
    held.release()
    allowed = await admin_client.get(download_path(world, FILE_PATH))

    assert refused.status_code == TOO_MANY and refused.headers["retry-after"]
    assert allowed.status_code == OK


async def test_a_client_that_disconnects_mid_download_records_an_unfinished_row(
    world: World, host: ContainerEngine
) -> None:
    serve_file(host, Ending.HOLD)
    sent: list[MutableMapping[str, Any]] = []
    gone = asyncio.Event()

    async def receive() -> dict[str, str]:
        await gone.wait()
        return {"type": "http.disconnect"}

    async def send(message: MutableMapping[str, Any]) -> None:
        sent.append(message)
        if message["type"] == "http.response.body" and message.get("body"):
            gone.set()

    stack = AsyncExitStack()
    service = await stack.enter_async_context(open_container_files(world.app.state.runtime))
    stream = await service.download(ADMIN, world.remote_id, CONTAINER, FILE_PATH)
    response = DownloadResponse(stream, stack)

    with anyio.fail_after(10):
        await response({"type": "http", "asgi": {"spec_version": "2.3"}}, receive, send)

    (finished,) = await rows(world, FINISHED)
    assert finished["detail"]["completed"] is False
    assert finished["detail"]["bytes"] > 0
