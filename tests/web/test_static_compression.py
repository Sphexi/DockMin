"""Compression of static files, and of nothing else."""

import pytest

from tests.auth_support import ADMIN_SESSION_TOKEN, Browsers

pytestmark = [
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.usefixtures("module_app_guard"),
]

STYLESHEET = "/static/css/components.css"
SMALL_FILE = "/static/icons/favicon.svg"
GZIP = {"Accept-Encoding": "gzip"}
IDENTITY = {"Accept-Encoding": "identity"}
OK, NOT_MODIFIED = 200, 304


async def test_a_static_file_is_compressed_for_a_client_that_accepts_it(
    module_browsers: Browsers,
) -> None:
    client = module_browsers.open()

    compressed = await client.get(STYLESHEET, headers=GZIP)
    plain = await client.get(STYLESHEET, headers=IDENTITY)
    small = await client.get(SMALL_FILE, headers=GZIP)

    assert compressed.headers["content-encoding"] == "gzip"
    assert "content-encoding" not in plain.headers
    assert "content-encoding" not in small.headers
    assert [r.headers["vary"] for r in (compressed, plain)] == ["Accept-Encoding"] * 2
    assert compressed.content == plain.content
    assert compressed.num_bytes_downloaded < plain.num_bytes_downloaded / 2


async def test_a_compressed_static_file_still_answers_a_revalidation_and_a_head_request(
    module_browsers: Browsers,
) -> None:
    client = module_browsers.open()
    first = await client.get(STYLESHEET, headers=GZIP)

    again = await client.get(STYLESHEET, headers=GZIP | {"If-None-Match": first.headers["etag"]})
    head = await client.head(STYLESHEET, headers=GZIP)

    assert (again.status_code, again.content) == (NOT_MODIFIED, b"")
    assert (head.status_code, head.content) == (OK, b"")
    assert "content-encoding" not in again.headers


async def test_a_page_and_a_fragment_are_never_compressed(module_browsers: Browsers) -> None:
    client = module_browsers.open(session_token=ADMIN_SESSION_TOKEN)

    page = await client.get("/account", headers=GZIP)
    fragment = await client.get("/no-such-page", headers=GZIP | {"HX-Request": "true"})

    assert page.status_code == OK
    assert "content-encoding" not in page.headers
    assert "content-encoding" not in fragment.headers
