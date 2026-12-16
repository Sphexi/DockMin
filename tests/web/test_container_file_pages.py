"""The container Files tab over a fake daemon."""

from collections.abc import AsyncIterator
from urllib.parse import quote

import pytest
from httpx import AsyncClient

from app.docker_engine.archive_listing import MAX_LISTING_ENTRIES
from app.docker_engine.registry import EngineClientRegistry
from app.services.container_files import ContainerFilesService
from app.services.object_inspector import ObjectTooLarge
from tests.access_support import container_id
from tests.archive_support import END_OF_ARCHIVE, GO_MODE_DIR, raw_member, stat_header
from tests.docker_engine.container_engine import ContainerEngine
from tests.docker_engine.fake_engine import Reply, Stream, error_reply
from tests.object_support import add_container
from tests.web.environment_support import World
from tests.web.html_tree import Node, Page

OK, BAD, NOT_FOUND, SERVICE_UNAVAILABLE = 200, 400, 404, 503
CONTAINER = container_id(1)
ARCHIVE = f"/containers/{CONTAINER}/archive"
CHUNK = 4096
HIDDEN_NAME = "we\x1bird"
BODY = b"x" * 700
LINK_TARGET = "/usr/lib"
SRV_MODE = GO_MODE_DIR | 0o755


@pytest.fixture
async def host(world: World) -> AsyncIterator[ContainerEngine]:
    fake = ContainerEngine()
    add_container(fake, 1, "web", state="running")
    registry = EngineClientRegistry(lambda settings: fake.bundle())
    world.app.state.runtime.engine.registry = registry
    yield fake
    await registry.aclose()


def serve(host: ContainerEngine, tar: bytes, name: str = "/") -> None:
    pieces = [tar[i : i + CHUNK] for i in range(0, len(tar), CHUNK)] or [b""]
    host.route("GET", ARCHIVE, Stream(pieces, headers=stat_header(name, 0, SRV_MODE)))


def files_path(world: World, path: str | None = None) -> str:
    base = f"/environments/{world.remote_id}/containers/{CONTAINER}/files"
    return base if path is None else f"{base}?path={quote(path)}"


def root_tar() -> bytes:
    return (
        raw_member("", typeflag=b"5")
        + raw_member("srv", typeflag=b"5")
        + raw_member("srv/deeper", BODY)
        + raw_member("motd", BODY, mode=0o640)
        + raw_member("lib", typeflag=b"2", linkname=LINK_TARGET)
        + raw_member(HIDDEN_NAME, BODY)
        + END_OF_ARCHIVE
    )


def row_of(page: Page, name: str) -> Node:
    return next(r for r in page.tags("tr") if r.text().startswith(name))


def hrefs(node: Node) -> list[str]:
    return [a.attrs["href"] for a in node.walk() if a.tag == "a" and "href" in a.attrs]


async def test_the_root_lists_each_entry_with_its_type_and_the_right_actions(
    admin_client: AsyncClient, world: World, host: ContainerEngine
) -> None:
    serve(host, root_tar())

    response = await admin_client.get(files_path(world))

    page = Page(response.status_code, response.text)
    assert response.status_code == OK
    assert "cache-control" in response.headers
    field = next(n for n in page.tags("input") if n.attrs.get("name") == "path")
    form = next(f for f in page.tags("form") if field in list(f.walk()))
    assert form.attrs["method"] == "get"
    assert hrefs(row_of(page, "srv"))[0] == files_path(world, "/srv")
    download = [h for h in hrefs(row_of(page, "motd")) if "/files/download" in h]
    assert download == [
        f"/environments/{world.remote_id}/containers/{CONTAINER}/files/download?path=/motd"
    ]
    link_row = row_of(page, "lib")
    assert hrefs(link_row) == [] and LINK_TARGET in link_row.text()
    assert "U+001B" in response.text and HIDDEN_NAME not in response.text
    assert "0640" in row_of(page, "motd").text()
    assert not any("Download this directory" in a.text() for a in page.tags("a"))
    assert not any(a.text().startswith("Up to") for a in page.tags("a"))


async def test_a_subdirectory_offers_its_parent_and_a_download_of_itself(
    admin_client: AsyncClient, world: World, host: ContainerEngine
) -> None:
    serve(host, raw_member("srv/data", BODY) + END_OF_ARCHIVE, "srv")

    response = await admin_client.get(files_path(world, "/srv"))

    page = Page(response.status_code, response.text)
    links = {a.text(): a.attrs["href"] for a in page.tags("a") if "href" in a.attrs}
    assert response.status_code == OK
    assert links["Up to /"] == files_path(world, "/")
    assert links["Download this directory"].endswith("/files/download?path=/srv")
    assert any(n.attrs.get("aria-current") == "page" and n.text() == "srv" for n in page.nodes)


async def test_an_empty_directory_shows_an_empty_state(
    admin_client: AsyncClient, world: World, host: ContainerEngine
) -> None:
    serve(host, END_OF_ARCHIVE, "srv")

    response = await admin_client.get(files_path(world, "/srv"))

    assert response.status_code == OK and "This directory is empty" in response.text
    assert "<table" not in response.text


async def test_a_listing_cut_at_the_entry_limit_says_so(
    admin_client: AsyncClient, world: World, host: ContainerEngine
) -> None:
    tar = b"".join(raw_member(f"f{i:04d}") for i in range(MAX_LISTING_ENTRIES + 1))
    serve(host, tar + END_OF_ARCHIVE)

    response = await admin_client.get(files_path(world))

    assert response.status_code == OK
    assert f"after {MAX_LISTING_ENTRIES} entries" in response.text


@pytest.mark.parametrize(
    ("path", "probe", "status"),
    [
        pytest.param("/gone", error_reply(404), NOT_FOUND, id="missing"),
        pytest.param("relative", None, BAD, id="not-absolute"),
    ],
)
async def test_a_path_that_cannot_be_listed_shows_the_reason_and_keeps_the_field(
    admin_client: AsyncClient,
    world: World,
    host: ContainerEngine,
    path: str,
    probe: Reply | None,
    status: int,
) -> None:
    if probe is not None:
        host.route("GET", ARCHIVE, probe)

    response = await admin_client.get(files_path(world, path))

    page = Page(response.status_code, response.text)
    field = next(n for n in page.tags("input") if n.attrs.get("name") == "path")
    assert response.status_code == status
    assert field.attrs["value"] == path
    assert any("state--error" in n.classes() for n in page.nodes)


async def test_a_standard_user_gets_one_not_found_and_no_engine_call(
    standard_client: AsyncClient, world: World, host: ContainerEngine
) -> None:
    serve(host, root_tar())

    response = await standard_client.get(files_path(world))

    assert response.status_code == NOT_FOUND
    assert host.calls("GET", ARCHIVE) == []


async def test_a_listing_whose_inspect_reply_is_too_large_shows_the_problem_page(
    admin_client: AsyncClient,
    world: World,
    host: ContainerEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def too_large(*args: object, **kwargs: object) -> None:
        raise ObjectTooLarge

    monkeypatch.setattr(ContainerFilesService, "list", too_large)

    response = await admin_client.get(files_path(world))

    page = Page(response.status_code, response.text)
    assert response.status_code == SERVICE_UNAVAILABLE
    assert "too large to read" in response.text
    assert any("state--error" in n.classes() for n in page.nodes)
