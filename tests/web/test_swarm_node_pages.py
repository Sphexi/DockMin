"""The node role, label and removal pages: review, apply, refusals and access."""

import re
from html import unescape

import pytest
from httpx import AsyncClient

from tests.auth_support import csrf_form
from tests.docker_engine.fake_engine import Reply
from tests.docker_engine.swarm_engine import MANAGER, WORKER, SwarmEngine
from tests.web.environment_support import World
from tests.web.flash_support import landed_texts

OK, SEE_OTHER, BAD, CONFLICT, NOT_FOUND = 200, 303, 400, 409, 404
FORBIDDEN = 403
STALE_VERSION = "999"
STALE_DIGEST = "0" * 64
LABEL_KEY = "zone"
LABEL_VALUE = "east"


def base(world: World) -> str:
    return f"/environments/{world.remote_id}/swarm/nodes"


def hidden(html: str) -> dict[str, str]:
    return {
        unescape(name): unescape(value)
        for name, value in re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', html)
        if name != "csrf_token"
    }


def writes(host: SwarmEngine) -> list[str]:
    return [f"{r.method} {r.path}" for r in host.requests if r.method != "GET"]


async def test_promoting_and_demoting_a_node_is_reviewed_refused_and_applied(
    admin_client: AsyncClient, world: World, swarm_host: SwarmEngine
) -> None:
    url = f"{base(world)}/{WORKER}/role"
    swarm_host.requests.clear()

    review = await admin_client.get(f"{url}?role=manager")
    refused = await admin_client.get(f"{base(world)}/{MANAGER}/role?role=worker")
    unknown = await admin_client.get(f"{url}?role=owner")

    assert review.status_code == OK
    assert "Managers: 1 now, 2 after." in review.text
    assert "tolerates no more failures than one fewer" in review.text
    assert hidden(review.text) == {
        "role": "manager",
        "expected_version": str(swarm_host.nodes[WORKER]["Version"]["Index"]),
        "expected_role": "worker",
    }
    assert refused.status_code == OK
    assert "This is the only manager" in refused.text
    assert 'name="expected_version"' not in refused.text
    assert unknown.status_code == BAD
    assert writes(swarm_host) == []

    stale = await admin_client.post(
        url,
        data=csrf_form(
            admin_client, role="manager", expected_version=STALE_VERSION, expected_role="worker"
        ),
    )
    assert stale.status_code == CONFLICT and f"{url}?role=manager" in stale.text
    assert swarm_host.nodes[WORKER]["Spec"]["Role"] == "worker"

    applied = await admin_client.post(url, data=csrf_form(admin_client, **hidden(review.text)))

    assert swarm_host.nodes[WORKER]["Spec"]["Role"] == "manager"
    assert "Role changed." in await landed_texts(admin_client, applied)


async def test_node_labels_are_edited_reviewed_and_applied_with_the_services_that_read_them(
    admin_client: AsyncClient, world: World, swarm_host: SwarmEngine
) -> None:
    swarm_host.nodes[WORKER]["Spec"]["Labels"] = {"rack": "r1"}
    url = f"{base(world)}/{WORKER}/labels"
    detail = await admin_client.get(f"{base(world)}/{WORKER}")
    editor = await admin_client.get(url)
    edited = {"stage": "review", "label-0-key": "rack", "label-0-value": "r1"}
    edited |= {"label-1-key": LABEL_KEY, "label-1-value": LABEL_VALUE}

    more = await admin_client.post(url, data=csrf_form(admin_client, **edited, rows="label"))
    invalid = await admin_client.post(
        url,
        data=csrf_form(admin_client, **{**edited, "label-1-key": "com.docker.stack.namespace"}),
    )
    swarm_host.requests.clear()
    review = await admin_client.post(url, data=csrf_form(admin_client, **edited))

    assert "Edit labels" in detail.text
    assert 'value="rack"' in editor.text and 'value="r1"' in editor.text
    assert more.status_code == OK and "label-3-key" in more.text
    assert invalid.status_code == BAD and "Check the form" in invalid.text
    assert review.status_code == OK
    assert f"{LABEL_KEY}: unset → {LABEL_VALUE}" in review.text
    carried = hidden(review.text)
    assert carried["stage"] == "apply" and carried["label-1-key"] == LABEL_KEY
    assert writes(swarm_host) == []

    stale = await admin_client.post(
        url, data=csrf_form(admin_client, **{**carried, "expected_labels": STALE_DIGEST})
    )
    assert stale.status_code == CONFLICT
    assert swarm_host.nodes[WORKER]["Spec"]["Labels"] == {"rack": "r1"}

    applied = await admin_client.post(url, data=csrf_form(admin_client, **carried))

    assert swarm_host.nodes[WORKER]["Spec"]["Labels"] == {"rack": "r1", LABEL_KEY: LABEL_VALUE}
    assert any("Labels changed" in text for text in await landed_texts(admin_client, applied))


async def test_a_node_is_removed_only_when_it_is_a_worker_that_is_down(
    admin_client: AsyncClient,
    world: World,
    swarm_host: SwarmEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    node = f"{base(world)}/{WORKER}"
    ready = await admin_client.get(node)
    manager = await admin_client.get(f"{base(world)}/{MANAGER}")
    refused = await admin_client.get(f"{node}/remove")
    assert f"{node}/remove" not in ready.text
    assert "Only a node whose status is down can be removed." in ready.text
    assert f"{base(world)}/{MANAGER}/remove" not in manager.text
    assert "This node is a manager. Demote it first." in manager.text
    assert "This node cannot be removed" in refused.text

    swarm_host.nodes[WORKER]["Status"]["State"] = "down"
    original = swarm_host._nodes

    def nodes(method: str, parts: list[str], query: dict[str, str], body: bytes) -> Reply:
        if method != "DELETE":
            return original(method, parts, query, body)
        del swarm_host.nodes[parts[1]]
        return Reply(200, b"")

    monkeypatch.setattr(swarm_host, "_nodes", nodes)
    review = await admin_client.get(f"{node}/remove")
    down = await admin_client.get(node)
    swarm_host.requests.clear()
    applied = await admin_client.post(
        f"{node}/remove", data=csrf_form(admin_client, **hidden(review.text))
    )

    assert f"{node}/remove" in down.text
    assert "Removes wrk" in review.text and "rejoin only with a join token" in review.text
    assert hidden(review.text)["expected_hostname"] == "wrk"
    assert writes(swarm_host) == [f"DELETE /nodes/{WORKER}"]
    assert WORKER not in swarm_host.nodes
    assert "Node removed from the swarm." in await landed_texts(admin_client, applied)


async def test_node_changes_are_refused_to_a_standard_user_and_not_found_off_a_manager(
    standard_client: AsyncClient, admin_client: AsyncClient, world: World, swarm_host: SwarmEngine
) -> None:
    tails = ("role?role=manager", "labels", "remove")
    swarm_host.requests.clear()

    standard: set[int] = set()
    elsewhere: set[int] = set()
    for tail in tails:
        standard.add((await standard_client.get(f"{base(world)}/{WORKER}/{tail}")).status_code)
        post = await standard_client.post(
            f"{base(world)}/{WORKER}/{tail.split('?')[0]}",
            data=csrf_form(standard_client, expected_version="1", stage="apply"),
        )
        standard.add(post.status_code)
        other = f"/environments/{world.local_id}/swarm/nodes/{WORKER}/{tail}"
        elsewhere.add((await admin_client.get(other)).status_code)

    assert standard == {FORBIDDEN}
    assert elsewhere == {NOT_FOUND}
    assert swarm_host.requests == []


async def test_a_node_change_without_a_csrf_token_is_refused_and_writes_nothing(
    admin_client: AsyncClient, world: World, swarm_host: SwarmEngine
) -> None:
    swarm_host.requests.clear()

    codes = [
        (
            await admin_client.post(
                f"{base(world)}/{WORKER}/{tail}", data={"expected_version": "1"}
            )
        ).status_code
        for tail in ("role", "labels", "remove")
    ]

    assert codes == [FORBIDDEN] * 3
    assert writes(swarm_host) == []
