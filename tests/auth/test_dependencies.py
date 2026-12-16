"""Tests for the redirect-target rule in app/auth/dependencies.py."""

from typing import Any

import pytest
from starlette.requests import Request

from app.auth.dependencies import require_user, safe_next
from app.auth.errors import RedirectRequired
from tests.serving.asgi import http_scope

HOME = "/"

LOCAL_PATHS = ["/users", "/users/3?tab=sessions", "/ui-kit?limit=5"]
FOREIGN_TARGETS = [
    pytest.param(None, id="absent"),
    pytest.param("", id="empty"),
    pytest.param("https://evil.example/", id="absolute-url"),
    pytest.param("//evil.example/", id="scheme-relative"),
    pytest.param(r"/\evil.example", id="backslash"),
    pytest.param("/ok\r\nSet-Cookie: x=1", id="control-characters"),
    pytest.param("users", id="relative-path"),
]


@pytest.mark.parametrize("target", LOCAL_PATHS)
def test_safe_next_keeps_a_path_on_this_site(target: str) -> None:
    assert safe_next(target) == target


@pytest.mark.parametrize("target", FOREIGN_TARGETS)
def test_safe_next_falls_back_to_the_home_page_for_anything_else(target: str | None) -> None:
    assert safe_next(target) == HOME


@pytest.mark.parametrize(
    ("scope", "location"),
    [
        pytest.param(
            {"path": "/users", "query": b"tab=a%20b&x=1"},
            "/login?next=%2Fusers%3Ftab%3Da%2520b%26x%3D1",
            id="path-and-query",
        ),
        pytest.param(
            {"path": "/dockmin/users", "root_path": "/dockmin"},
            "/login?next=%2Fdockmin%2Fusers",
            id="prefix-kept",
        ),
        pytest.param({"path": "/a?b"}, "/login?next=%2Fa%253Fb", id="question-mark-in-the-path"),
        pytest.param({"path": "/users", "host": "x/api"}, "/login?next=%2Fusers", id="odd-host"),
    ],
)
async def test_a_signed_out_page_view_is_sent_to_sign_in_with_the_routed_path(
    scope: dict[str, Any], location: str
) -> None:
    with pytest.raises(RedirectRequired) as raised:
        await require_user(Request(http_scope(**scope)))

    assert raised.value.location == location
