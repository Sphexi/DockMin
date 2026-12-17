"""Services that fail with one chosen error, and what a page or a JSON route answers with it."""

import re
from collections.abc import Callable, Mapping
from html import unescape
from types import SimpleNamespace
from typing import Any, NamedTuple, Self

from fastapi import FastAPI
from fastapi.routing import iter_route_contexts
from httpx import AsyncClient, Response

from app.auth.errors import ValidationFailed
from app.services.activity import UserActor
from app.services.container_actions import BusyView
from app.services.object_inspector import EnvironmentUnavailable, ObjectTooLarge
from app.services.object_locks import LockHolder, ObjectBusy
from app.web.swarm_routes import require_swarm_manager
from app.wiring.providers import hosts, instance
from tests.auth_support import csrf_headers
from tests.web.route_support import fill

PARAMETERS = {
    "action": "stop",
    "container_id": "a" * 64,
    "image_id": "c" * 64,
    "namespace": "shop",
    "network_id": "b" * 64,
    "node_id": "d" * 25,
    "object_id": "d" * 25,
    "service_id": "d" * 25,
    "stack_name": "shop",
    "token": "t" * 22,
    "upload_id": "a" * 32,
    "volume_name": "data",
}
PROVIDERS = (
    hosts.get_bulk_binding_services,
    hosts.get_container_export_service,
    hosts.get_container_import_service,
    hosts.get_container_services,
    hosts.get_image_services,
    hosts.get_network_services,
    hosts.get_onboarding_services,
    hosts.get_stack_export_service,
    hosts.get_stack_import_service,
    hosts.get_stack_services,
    hosts.get_swarm_services,
    hosts.get_volume_export_service,
    hosts.get_volume_import_service,
    hosts.get_volume_services,
    instance.get_backup_service,
    instance.get_job_services,
    instance.get_restore_coordinator,
)
BUSY = BusyView(action="remove", age_seconds=5, holder="another user", held_by_you=False)
LOCKED = ObjectBusy(LockHolder(UserActor(99), "holder", "remove"))
WRONG = ValidationFailed({"field": "The value is wrong."})
UNREACHABLE = EnvironmentUnavailable()
UNDECIDED = EnvironmentUnavailable("outcome_unknown")
TOO_LARGE = ObjectTooLarge()

HEADING = re.compile(r"<h1[^>]*>(.*?)</h1>", re.DOTALL)
TITLE = re.compile(r'<h2 class="(?:state|dialog)__title"[^>]*>(.*?)</h2>', re.DOTALL)
TEXT = re.compile(
    r'(?:<p class="state__body">|<div id="action-dialog-body">\s*<p>)(.*?)</p>', re.DOTALL
)
BARE_TEXT = re.compile(r"</h1>.*?<p>(.*?)(?: Reference <span|</p>)", re.DOTALL)
DETAIL = re.compile(r'<pre class="stderr__text[^>]*>(.*?)</pre>', re.DOTALL)


class FailingService:
    """Raises the error from every awaited call, except the calls named in `answers`."""

    def __init__(self, error: Exception, answers: Mapping[str, Any] | None = None) -> None:
        self._error = error
        self._answers = {"describe_busy": lambda *_: BUSY, **(answers or {})}

    def __getattr__(self, name: str) -> Any:
        return self._answers.get(name, self)

    def __await__(self) -> Any:
        raise self._error

    def __call__(self, *_: Any, **__: Any) -> Self:
        return self

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> None:
        return None


class Notice(NamedTuple):
    """What an answer shows; the bare error page shows its title as the heading."""

    status: int
    title: str
    text: str
    heading: str | None = None
    detail: str | None = None
    retry_after: str | None = None


def _plain(pattern: re.Pattern[str], html: str) -> str | None:
    found = pattern.search(html)
    if found is None:
        return None
    return " ".join(unescape(re.sub(r"<[^>]+>", "", found[1])).split())


def notice_of(response: Response) -> Notice:
    """Read the notice of a problem page, a fragment or the bare error page."""
    html = response.text
    heading, title = _plain(HEADING, html), _plain(TITLE, html)
    return Notice(
        response.status_code,
        title or heading or "",
        _plain(BARE_TEXT if title is None else TEXT, html) or "",
        heading,
        _plain(DETAIL, html),
        response.headers.get("Retry-After"),
    )


def answering(value: Any) -> Callable[..., Any]:
    """Return an async call that answers the value."""

    async def answer(*_: Any, **__: Any) -> Any:
        return value

    return answer


def failing(error: Exception) -> Callable[..., Any]:
    """Return an async call that raises the error."""

    async def fail(*_: Any, **__: Any) -> Any:
        raise error

    return fail


SUMMARY = SimpleNamespace(id=1, name="", type="swarm", status="reachable")
ENVIRONMENTS = SimpleNamespace(
    environments=SimpleNamespace(get=answering(SimpleNamespace(summary=SUMMARY)))
)


def serve(app: FastAPI, service: FailingService) -> None:
    """Give every route the stand-in for its service, and one reachable Swarm environment."""
    for provider in PROVIDERS:
        app.dependency_overrides[provider] = lambda: service
    app.dependency_overrides[hosts.get_environment_services] = lambda: ENVIRONMENTS
    app.dependency_overrides[require_swarm_manager] = lambda: None


async def send(
    client: AsyncClient,
    app: FastAPI,
    route: str,
    data: Mapping[str, str] | None = None,
    *,
    htmx: bool = False,
) -> Response:
    """Request a named route, with any query after `?`, and follow it; `data` makes it a post."""
    route, _, query = route.partition("?")
    path = next(
        found.path
        for found in iter_route_contexts(app.router.routes)
        if found.name == route and found.path is not None
    )
    return await client.request(
        "GET" if data is None else "POST",
        fill(path, **PARAMETERS) + (f"?{query}" if query else ""),
        data=data,
        headers=csrf_headers(client) | ({"HX-Request": "true"} if htmx else {}),
        follow_redirects=True,
    )
