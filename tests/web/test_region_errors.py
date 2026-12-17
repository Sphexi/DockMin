"""Errors raised outside a page's own handling: the region that asked stays, and the copy fits."""

from typing import Any

import pytest
from httpx import AsyncClient, Response

from app.web.csrf import CSRF_HEADER
from app.web.limits import MAX_BODY_BYTES
from app.web.problems import ORIGIN_REFUSED, STALE_FORM, STALE_PAGE, error_copy
from tests.auth_support import ADMIN_SESSION_TOKEN, STANDARD_SESSION_TOKEN, Browsers, csrf_headers

pytestmark = [
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.usefixtures("module_app_guard"),
]

FORBIDDEN = 403
HTMX = {"HX-Request": "true"}
KEEP_REGION = "none"
WRONG_TOKEN = "W" * 43
FOREIGN_HOST = "evil.example"
RULE_PAUSE = "/api/v1/rules/1/pause"
OVER_THE_CAP = {"Content-Length": str(MAX_BODY_BYTES + 1)}


def _keeps_region(response: Response) -> bool:
    return response.headers.get("HX-Reswap") == KEEP_REGION and 'role="alert"' in response.text


@pytest.mark.parametrize(
    ("method", "path", "arguments", "status"),
    [
        pytest.param("GET", "/no-such-page", {}, 404, id="no route"),
        pytest.param("PUT", "/tags", {}, 405, id="method"),
        pytest.param("GET", "/groups/0", {}, 422, id="validation"),
        pytest.param("POST", "/tags", {"headers": OVER_THE_CAP}, 413, id="body cap middleware"),
        pytest.param("POST", "/tags", {"data": {"name": "a"}}, FORBIDDEN, id="stale token"),
    ],
)
async def test_an_htmx_error_leaves_the_region_that_asked_in_the_page(
    module_browsers: Browsers, method: str, path: str, arguments: dict[str, Any], status: int
) -> None:
    client = module_browsers.open(session_token=ADMIN_SESSION_TOKEN)
    headers = arguments.get("headers", {})

    fragment = await client.request(method, path, **arguments | {"headers": headers | HTMX})
    page = await client.request(method, path, **arguments)

    assert (fragment.status_code, page.status_code) == (status, status)
    assert _keeps_region(fragment)
    assert "HX-Reswap" not in page.headers


async def _post_with_a_stale_token(client: AsyncClient, path: str, **headers: str) -> Response:
    return await client.post(path, data={"name": "a"}, headers={CSRF_HEADER: WRONG_TOKEN} | headers)


async def test_a_stale_token_is_told_as_an_out_of_date_page_and_a_role_refusal_is_not(
    module_browsers: Browsers,
) -> None:
    admin = module_browsers.open(session_token=ADMIN_SESSION_TOKEN)
    standard = module_browsers.open(session_token=STANDARD_SESSION_TOKEN)

    page = await _post_with_a_stale_token(admin, "/tags")
    fragment = await _post_with_a_stale_token(admin, "/tags", **HTMX)
    role = await standard.get("/users")

    role_title = error_copy(FORBIDDEN).title
    assert [r.status_code for r in (page, fragment, role)] == [FORBIDDEN] * 3
    assert STALE_FORM.title in page.text and STALE_FORM.message in page.text
    assert STALE_PAGE.title in fragment.text and STALE_PAGE.message in fragment.text
    assert role_title not in page.text + fragment.text
    assert role_title in role.text and STALE_PAGE.title not in role.text
    assert WRONG_TOKEN not in page.text + fragment.text


async def test_a_refused_origin_has_its_own_copy_and_is_not_echoed(
    module_browsers: Browsers,
) -> None:
    client = module_browsers.open(session_token=ADMIN_SESSION_TOKEN)
    headers = csrf_headers(client) | {"Origin": f"https://{FOREIGN_HOST}"}

    page = await client.post("/tags", data={"name": "a"}, headers=headers)
    fragment = await client.post("/tags", data={"name": "a"}, headers=headers | HTMX)

    assert (page.status_code, fragment.status_code) == (FORBIDDEN, FORBIDDEN)
    assert ORIGIN_REFUSED.title in page.text and ORIGIN_REFUSED.message in page.text
    assert ORIGIN_REFUSED.title in fragment.text and ORIGIN_REFUSED.message in fragment.text
    assert STALE_PAGE.title not in page.text + fragment.text
    assert FOREIGN_HOST not in page.text + fragment.text


async def test_a_csrf_refusal_on_the_json_surface_keeps_its_status_and_body(
    module_browsers: Browsers,
) -> None:
    client = module_browsers.open(session_token=ADMIN_SESSION_TOKEN)
    foreign = csrf_headers(client) | {"Origin": f"https://{FOREIGN_HOST}"}

    stale = await _post_with_a_stale_token(client, RULE_PAUSE)
    refused = await client.post(RULE_PAUSE, headers=foreign)

    body = {"error": {"status": FORBIDDEN, "message": "Forbidden"}}
    assert (stale.status_code, refused.status_code) == (FORBIDDEN, FORBIDDEN)
    assert (stale.json(), refused.json()) == (body, body)
