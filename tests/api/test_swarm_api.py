"""The Swarm JSON routes: token access, field shapes, cursors, bound writes and refusals."""

import json
import re
from typing import Any

import pytest
from httpx import AsyncClient

from app.services.activity import UserActor
from app.services.object_locks import LockHolder, ObjectKey
from tests.api.test_declared_error_bodies import DOCUMENT, declared_reasons
from tests.auth_support import ADMIN_ID, ADMIN_USERNAME, Browsers, csrf_headers
from tests.container_support import plant_control
from tests.docker_engine.swarm_engine import MANAGER, SwarmEngine, plain_spec
from tests.self_support import INCOMPLETE_IDENTITIES, home_identity
from tests.web.conftest import swarm_host  # noqa: F401
from tests.web.environment_support import World, bearer, issue_token

OK, BAD_REQUEST, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND = 200, 400, 401, 403, 404
CONFLICT, PAYLOAD_TOO_LARGE, UNPROCESSABLE, BAD_GATEWAY, UNAVAILABLE = 409, 413, 422, 502, 503
ENV_SENTINEL = "ENV_VALUE_SENTINEL"
CONTENT_SENTINEL = "CONFIG_CONTENT_SENTINEL"
SECRET_SENTINEL = "SECRET_VALUE_SENTINEL"
LABEL_SECRET = "LABEL_SECRET_SENTINEL"
MISSING_ID = "z" * 25
MALFORMED_ID = "not-an-id"
NO_NODE_ID = "n" + "9" * 24
BANNED_FIELDS = frozenset(
    {
        "env",
        "environment",
        "value",
        "data",
        "content",
        "message",
        "error",
        "err",
        "registry_auth",
        "token",
        "join_token",
        "tls",
        "address",
        "hash",
        "compose_file",
    }
)
REDACTED = "[REDACTED]"
SWARM_PREFIX = "/api/v1/environments/{environment_id}/swarm"
ACCEPTED_FIELDS = frozenset(
    {"SwarmStackDetailModel.compose_file", "StackFileModel.content", "StackVariableModel.value"}
)


def base(world: World, environment_id: int | None = None) -> str:
    return f"/api/v1/environments/{environment_id or world.remote_id}/swarm"


def error_of(response: Any) -> dict[str, Any]:
    error: dict[str, Any] = response.json()["error"]
    return error


def web_spec(name: str, replicas: int = 2, **extra: Any) -> dict[str, Any]:
    spec = plain_spec(name, "nginx:1", replicas, **extra)
    spec["TaskTemplate"]["ContainerSpec"]["Env"] = [f"MODE={ENV_SENTINEL}"]
    return spec


@pytest.fixture
async def admin_api(browsers: Browsers, admin_client: AsyncClient) -> AsyncClient:
    caller = browsers.open()
    caller.headers.update(bearer(await issue_token(admin_client)))
    return caller


@pytest.fixture
async def user_api(browsers: Browsers, standard_client: AsyncClient) -> AsyncClient:
    caller = browsers.open()
    caller.headers.update(bearer(await issue_token(standard_client)))
    return caller


class Cluster:
    """The ids of what a test seeded on the fake manager."""

    def __init__(self, host: SwarmEngine) -> None:
        self.config = host.add_config("app-config", CONTENT_SENTINEL.encode(), {"tier": "web"})
        self.secret = host.add_secret(
            "app-secret", {"api_token": LABEL_SECRET}, data=SECRET_SENTINEL.encode()
        )
        spec = web_spec("web", 2, Labels={"api_token": LABEL_SECRET, "tier": "web"})
        container = spec["TaskTemplate"]["ContainerSpec"]
        container["Configs"] = [
            {"ConfigID": self.config, "ConfigName": "app-config", "File": {"Name": "/c"}}
        ]
        container["Secrets"] = [
            {"SecretID": self.secret, "SecretName": "app-secret", "File": {"Name": "s"}}
        ]
        container["Mounts"] = [{"Type": "bind", "Source": "/srv/data", "Target": "/data"}]
        self.web = host.add_service(spec)
        self.cache = host.add_service(plain_spec("cache", "redis:7", 1))
        self.batch = host.add_service(
            {
                "Name": "batch",
                "Mode": {"Global": {}},
                "TaskTemplate": {"ContainerSpec": {"Image": "busybox:1"}},
            }
        )


@pytest.fixture
def cluster(swarm_host: SwarmEngine) -> Cluster:  # noqa: F811
    return Cluster(swarm_host)


def read_routes(cluster: Cluster) -> list[str]:
    return [
        "/services",
        f"/services/{cluster.web}",
        f"/services/{cluster.web}/tasks",
        "/nodes",
        f"/nodes/{MANAGER}",
        "/configs",
        f"/configs/{cluster.config}",
        "/secrets",
        f"/secrets/{cluster.secret}",
    ]


def write_routes(cluster: Cluster) -> list[tuple[str, dict[str, Any]]]:
    version = {"expected_version": 0}
    return [
        (f"/services/{cluster.web}/scale", {"replicas": 1, **version, "expected_replicas": 2}),
        (f"/services/{cluster.web}/force-update", version),
    ]


async def test_only_a_valid_bearer_token_reaches_a_swarm_route_and_the_host_is_not_called(
    browsers: Browsers,
    admin_client: AsyncClient,
    world: World,
    swarm_host: SwarmEngine,  # noqa: F811
    cluster: Cluster,
) -> None:
    anonymous = browsers.open()
    forged = browsers.open()
    forged.headers.update(bearer("dkm_notatoken"))
    reads = [f"{base(world)}{path}" for path in read_routes(cluster)]
    writes = [(f"{base(world)}{path}", body) for path, body in write_routes(cluster)]
    headers = csrf_headers(admin_client)
    swarm_host.requests.clear()

    anonymous_reads = [(await anonymous.get(path)).status_code for path in reads]
    anonymous_writes = [(await anonymous.post(p, json=b)).status_code for p, b in writes]
    forged_statuses = [(await forged.get(path)).status_code for path in reads] + [
        (await forged.post(p, json=b)).status_code for p, b in writes
    ]
    session_reads = [(await admin_client.get(path)).status_code for path in reads]
    session_with_csrf = [
        (await admin_client.post(p, json=b, headers=headers)).status_code for p, b in writes
    ]
    session_without_csrf = [(await admin_client.post(p, json=b)).status_code for p, b in writes]

    assert anonymous_reads == [UNAUTHENTICATED] * len(reads)
    assert anonymous_writes == [FORBIDDEN] * len(writes)
    assert forged_statuses == [UNAUTHENTICATED] * (len(reads) + len(writes))
    assert session_reads == [UNAUTHENTICATED] * len(reads)
    assert session_with_csrf == [UNAUTHENTICATED] * len(writes)
    assert session_without_csrf == [FORBIDDEN] * len(writes)
    assert swarm_host.requests == []


async def test_an_administrator_reads_each_resource_with_the_fields_the_contract_names(
    admin_api: AsyncClient, world: World, cluster: Cluster
) -> None:
    url = base(world)

    services = (await admin_api.get(f"{url}/services")).json()
    detail = (await admin_api.get(f"{url}/services/{cluster.web}")).json()
    config = (await admin_api.get(f"{url}/configs/{cluster.config}")).json()
    secret = (await admin_api.get(f"{url}/secrets/{cluster.secret}")).json()
    node = (await admin_api.get(f"{url}/nodes/{MANAGER}")).json()
    listed = {item["name"]: item for item in services["items"]}
    in_a_stack = (await admin_api.get(f"{url}/configs", params={"stack": "none"})).json()

    assert sorted(listed) == ["batch", "cache", "web"] and services["next_cursor"] is None
    assert set(listed["web"]) == {
        "id",
        "name",
        "mode",
        "replicas",
        "running",
        "desired",
        "image",
        "stack",
        "ports",
        "updated_at",
        "update_state",
        "can_write",
    }
    assert listed["web"]["mode"] == "replicated" and listed["web"]["replicas"] == 2
    assert listed["batch"]["mode"] == "global" and listed["batch"]["replicas"] is None
    assert set(detail) - set(listed["web"]) == {
        "version",
        "created_at",
        "completed",
        "digest_pinned",
        "labels",
        "env_names",
        "constraints",
        "preferences",
        "max_replicas_per_node",
        "networks",
        "mounts",
        "configs",
        "secrets",
        "update_status",
        "previous_image",
        "force_counter",
        "can_scale",
        "can_roll_back",
    }
    assert detail["completed"] is None
    assert detail["env_names"] == ["MODE"] and detail["can_scale"] is True
    assert detail["labels"] == {"api_token": LABEL_SECRET, "tier": "web"}
    assert detail["mounts"] == [
        {"type": "bind", "source": "/srv/data", "target": "/data", "read_only": False}
    ]
    assert detail["configs"] == [{"id": cluster.config, "name": "app-config", "target": "/c"}]
    assert detail["secrets"] == [{"id": cluster.secret, "name": "app-secret", "target": "s"}]
    assert config["templated"] is False and config["size"] == len(CONTENT_SENTINEL)
    assert [user["name"] for user in config["services"]] == ["web"]
    assert config["services"][0]["mode"] == "replicated" and config["services_hidden"] == 0
    assert set(secret) == {
        "id",
        "name",
        "stack",
        "created_at",
        "updated_at",
        "version",
        "labels",
        "labels_truncated",
        "services",
        "services_more",
        "services_hidden",
        "has_driver",
    }
    assert isinstance(config["version"], int) and isinstance(secret["version"], int)
    assert node["hostname"] == "mgr" and node["is_this_manager"] is True
    assert node["manager_reachability"] == "reachable" and node["cpus"] == 2.0
    assert set(node) == {
        "id",
        "hostname",
        "role",
        "availability",
        "state",
        "manager_reachability",
        "is_this_manager",
        "engine_version",
        "version",
        "labels",
        "architecture",
        "os",
        "cpus",
        "memory_bytes",
    }
    assert in_a_stack["items"] == []


async def test_services_nodes_and_tasks_page_through_their_cursors_and_refuse_a_foreign_one(
    admin_api: AsyncClient,
    world: World,
    cluster: Cluster,
    swarm_host: SwarmEngine,  # noqa: F811
) -> None:
    url = base(world)
    swarm_host.add_service(plain_spec("extra", "nginx:1", 1))
    swarm_host.add_service(plain_spec("zeta", "nginx:1", 1))

    async def walk(path: str, key: str, size: int = 2) -> list[Any]:
        found: list[Any] = []
        params: dict[str, Any] = {"limit": size}
        for _ in range(8):
            page = (await admin_api.get(f"{url}{path}", params=params)).json()
            found += [item[key] for item in page["items"]]
            if page["next_cursor"] is None:
                break
            params = {"limit": size, "cursor": page["next_cursor"]}
        return found

    by_name = await walk("/services", "name")
    by_hostname = await walk("/nodes", "hostname")
    task_ids = await walk(f"/services/{cluster.web}/tasks", "id", 1)
    everything = (await admin_api.get(f"{url}/services/{cluster.web}/tasks")).json()
    tasks_url = f"{url}/services/{cluster.web}/tasks"
    node_cursor = (await admin_api.get(f"{url}/nodes", params={"limit": 1})).json()["next_cursor"]
    task_cursor = (await admin_api.get(tasks_url, params={"limit": 1})).json()["next_cursor"]
    node_cursor_on_tasks = await admin_api.get(tasks_url, params={"cursor": node_cursor})
    task_cursor_on_nodes = await admin_api.get(f"{url}/nodes", params={"cursor": task_cursor})
    garbage = await admin_api.get(f"{url}/services", params={"cursor": "!!"})

    assert by_name == ["batch", "cache", "extra", "web", "zeta"]
    assert by_hostname == ["mgr", "wrk"]
    assert task_ids == [item["id"] for item in everything["items"]] and len(task_ids) == 2
    assert everything["truncated"] is False
    assert [r.status_code for r in (node_cursor_on_tasks, task_cursor_on_nodes, garbage)] == [
        BAD_REQUEST
    ] * 3
    assert error_of(garbage)["fields"][0]["loc"] == ["query", "cursor"]
    assert error_of(node_cursor_on_tasks)["fields"][0]["loc"] == ["query", "cursor"]


async def test_the_task_list_is_newest_first_and_carries_only_the_fields_the_contract_names(
    admin_api: AsyncClient,
    world: World,
    cluster: Cluster,
    swarm_host: SwarmEngine,  # noqa: F811
) -> None:
    older = swarm_host.service_tasks(cluster.web)
    swarm_host.tasks[older[0]]["Version"]["Index"] = 900
    swarm_host.tasks[older[0]]["Status"]["Message"] = "STATUS_TEXT_SENTINEL"
    swarm_host.tasks[older[1]]["Status"]["Err"] = "STATUS_ERROR_SENTINEL"
    linked = swarm_host.tasks[older[0]]["Status"]["ContainerStatus"]["ContainerID"]
    swarm_host.add(linked, "task-container")

    response = await admin_api.get(f"{base(world)}/services/{cluster.web}/tasks")
    items = response.json()["items"]

    assert items[0]["id"] == older[0]
    assert set(items[0]) == {
        "id",
        "slot",
        "node_hostname",
        "state",
        "desired_state",
        "exit_code",
        "created_at",
        "container_id",
    }
    assert items[0]["container_id"] == linked and items[1]["container_id"] is None
    assert "STATUS_TEXT_SENTINEL" not in response.text
    assert "STATUS_ERROR_SENTINEL" not in response.text


def schemas_reachable_from(document: dict[str, Any], path_prefix: str) -> set[str]:
    schemas: dict[str, Any] = document["components"]["schemas"]
    pending = [
        node
        for path, operations in document["paths"].items()
        if path.startswith(path_prefix)
        for operation in operations.values()
        for node in (
            operation.get("requestBody", {}),
            *(
                response
                for status, response in operation.get("responses", {}).items()
                if status.startswith("2")
            ),
        )
    ]
    seen: set[str] = set()
    while pending:
        node = pending.pop()
        if isinstance(node, list):
            pending.extend(node)
        elif isinstance(node, dict):
            ref = node.get("$ref")
            if isinstance(ref, str):
                name = ref.rsplit("/", 1)[-1]
                if name not in seen:
                    seen.add(name)
                    pending.append(schemas[name])
            pending.extend(node.values())
    return seen


def banned_field_paths(document: dict[str, Any], path_prefix: str) -> set[str]:
    schemas = document["components"]["schemas"]
    return {
        f"{name}.{field}"
        for name in schemas_reachable_from(document, path_prefix)
        for field in schemas[name].get("properties", {})
        if field in BANNED_FIELDS
    }


def test_the_banned_field_walk_follows_references_into_nested_schemas() -> None:
    document = {
        "paths": {
            f"{SWARM_PREFIX}/x": {
                "get": {
                    "responses": {
                        "200": {
                            "content": {"a": {"schema": {"$ref": "#/components/schemas/Outer"}}}
                        }
                    }
                }
            }
        },
        "components": {
            "schemas": {
                "Outer": {
                    "properties": {"items": {"items": {"$ref": "#/components/schemas/Inner"}}}
                },
                "Inner": {"properties": {"token": {"type": "string"}}},
                "Unreached": {"properties": {"env": {"type": "string"}}},
            }
        },
    }

    assert banned_field_paths(document, SWARM_PREFIX) == {"Inner.token"}


def test_no_swarm_schema_reachable_from_a_swarm_route_names_a_banned_field() -> None:
    carried = banned_field_paths(DOCUMENT, SWARM_PREFIX)

    assert carried <= ACCEPTED_FIELDS


async def test_no_swarm_response_carries_a_value_content_or_engine_text(
    admin_api: AsyncClient, world: World, cluster: Cluster
) -> None:
    bodies = [(await admin_api.get(f"{base(world)}{path}")).text for path in read_routes(cluster)]

    assert all(ENV_SENTINEL not in body for body in bodies)
    assert all(CONTENT_SENTINEL not in body for body in bodies)
    assert all(SECRET_SENTINEL not in body for body in bodies)


async def test_every_route_answers_one_404_for_a_missing_hidden_malformed_or_non_swarm_target(
    user_api: AsyncClient,
    admin_api: AsyncClient,
    world: World,
    cluster: Cluster,
) -> None:
    def targets(environment_id: int | None, ident: str) -> list[tuple[str, str]]:
        prefix = base(world, environment_id)
        return [
            ("get", f"{prefix}/services/{ident}"),
            ("get", f"{prefix}/services/{ident}/tasks"),
            ("get", f"{prefix}/configs/{ident}"),
            ("get", f"{prefix}/secrets/{ident}"),
            ("get", f"{prefix}/nodes/{ident}"),
            ("post", f"{prefix}/services/{ident}/scale"),
            ("post", f"{prefix}/services/{ident}/force-update"),
        ]

    async def call(client: AsyncClient, method: str, path: str) -> Any:
        if method == "get":
            return await client.get(path)
        body = {"expected_version": 1}
        if path.endswith("/scale"):
            body |= {"replicas": 1, "expected_replicas": 1}
        return await client.post(path, json=body)

    cases = [
        *targets(None, MISSING_ID),
        *targets(None, MALFORMED_ID),
        *targets(world.local_id, cluster.web),
        *targets(world.down_id, cluster.web),
        *targets(999_999, cluster.web),
    ]
    admin_bodies = [await call(admin_api, m, p) for m, p in cases]
    visible_to_user = [t for t in targets(None, cluster.web) if "/nodes/" not in t[1]]
    hidden = [await call(user_api, m, p) for m, p in visible_to_user]
    node_hidden = await user_api.get(f"{base(world, world.local_id)}/nodes/{MANAGER}")

    assert {r.status_code for r in admin_bodies} == {NOT_FOUND}
    assert {r.text for r in admin_bodies} == {admin_bodies[0].text}
    assert {r.status_code for r in hidden} == {NOT_FOUND}
    assert {r.text for r in hidden} == {admin_bodies[0].text}
    assert node_hidden.status_code == NOT_FOUND


async def test_a_standard_token_sees_what_it_is_granted_with_secret_labels_redacted_and_no_nodes(
    user_api: AsyncClient, world: World, cluster: Cluster
) -> None:
    url = base(world)
    await plant_control(world.app, world.remote_id, "service", cluster.web, public=True)
    await plant_control(world.app, world.remote_id, "config", cluster.config, public=True)

    services = (await user_api.get(f"{url}/services")).json()
    detail = (await user_api.get(f"{url}/services/{cluster.web}")).json()
    configs = (await user_api.get(f"{url}/configs")).json()
    secrets = (await user_api.get(f"{url}/secrets")).json()
    other = await user_api.get(f"{url}/services/{cluster.cache}")
    nodes = await user_api.get(f"{url}/nodes")
    node = await user_api.get(f"{url}/nodes/{MANAGER}")
    unknown_node = await user_api.get(f"{url}/nodes/{NO_NODE_ID}")
    malformed_node = await user_api.get(f"{url}/nodes/{MALFORMED_ID}")

    assert [item["name"] for item in services["items"]] == ["web"]
    assert detail["labels"]["api_token"] == REDACTED and detail["labels"]["tier"] == "web"
    assert detail["mounts"][0]["source"] is None
    assert [item["name"] for item in configs["items"]] == ["app-config"]
    assert secrets["items"] == [] and other.status_code == NOT_FOUND
    assert (nodes.status_code, node.status_code) == (FORBIDDEN, FORBIDDEN)
    assert (unknown_node.status_code, malformed_node.status_code) == (FORBIDDEN, NOT_FOUND)
    assert error_of(nodes) == {"status": FORBIDDEN, "message": "Forbidden"}


async def test_a_scale_binds_the_reviewed_version_and_count_and_changes_only_the_count(
    admin_api: AsyncClient,
    world: World,
    cluster: Cluster,
    swarm_host: SwarmEngine,  # noqa: F811
) -> None:
    url = f"{base(world)}/services/{cluster.web}/scale"
    version = (await admin_api.get(f"{base(world)}/services/{cluster.web}")).json()["version"]
    reviewed = {"expected_version": version, "expected_replicas": 2}
    swarm_host.requests.clear()

    stale = await admin_api.post(url, json={"replicas": 4, **reviewed, "expected_version": 1})
    miscounted = await admin_api.post(url, json={"replicas": 4, **reviewed, "expected_replicas": 3})
    global_mode = await admin_api.post(
        f"{base(world)}/services/{cluster.batch}/scale",
        json={"replicas": 4, "expected_version": 1, "expected_replicas": 0},
    )
    refused_before = swarm_host.mutating()
    same = await admin_api.post(url, json={"replicas": 2, **reviewed})
    scaled = await admin_api.post(url, json={"replicas": 4, **reviewed})
    after = (await admin_api.get(f"{base(world)}/services/{cluster.web}")).json()

    assert (stale.status_code, miscounted.status_code) == (CONFLICT, CONFLICT)
    assert error_of(stale)["reason"] == error_of(miscounted)["reason"] == "changed_since_review"
    assert (
        global_mode.status_code == CONFLICT and error_of(global_mode)["reason"] == "not_replicated"
    )
    assert refused_before == []
    assert same.json() == {
        "name": "web",
        "replicas_before": 2,
        "replicas_after": 2,
        "unchanged": True,
    }
    assert scaled.json() == {
        "name": "web",
        "replicas_before": 2,
        "replicas_after": 4,
        "unchanged": False,
    }
    assert after["replicas"] == 4 and after["version"] == version + 1
    assert swarm_host.mutating() == [f"POST /services/{cluster.web}/update"]


@pytest.mark.parametrize(
    ("body", "status"),
    [
        pytest.param({"replicas": 1001}, BAD_REQUEST, id="above-the-administrator-ceiling"),
        pytest.param({"replicas": -1}, BAD_REQUEST, id="negative"),
        pytest.param({"replicas": "2"}, UNPROCESSABLE, id="text"),
        pytest.param({"replicas": True}, UNPROCESSABLE, id="boolean"),
        pytest.param({"replicas": 2.5}, UNPROCESSABLE, id="fraction"),
        pytest.param({"replicas": 2, "surprise": 1}, UNPROCESSABLE, id="unknown-field"),
        pytest.param({"replicas": 2, "expected_version": -1}, UNPROCESSABLE, id="negative-version"),
    ],
)
async def test_a_scale_body_the_route_or_the_service_refuses_changes_nothing(
    admin_api: AsyncClient,
    world: World,
    cluster: Cluster,
    swarm_host: SwarmEngine,  # noqa: F811
    body: dict[str, Any],
    status: int,
) -> None:
    swarm_host.requests.clear()
    sent = {"expected_version": 1, "expected_replicas": 2, **body}

    refused = await admin_api.post(f"{base(world)}/services/{cluster.web}/scale", json=sent)

    assert refused.status_code == status and swarm_host.mutating() == []


async def test_a_standard_token_is_refused_a_count_above_its_own_ceiling_with_the_field(
    user_api: AsyncClient, world: World, cluster: Cluster
) -> None:
    await plant_control(
        world.app, world.remote_id, "service", cluster.web, public=True, level="write"
    )
    version = (await user_api.get(f"{base(world)}/services/{cluster.web}")).json()["version"]

    refused = await user_api.post(
        f"{base(world)}/services/{cluster.web}/scale",
        json={"replicas": 101, "expected_version": version, "expected_replicas": 2},
    )

    assert refused.status_code == BAD_REQUEST
    assert error_of(refused)["reason"] == "invalid"
    assert error_of(refused)["fields"][0]["loc"] == ["body", "replicas"]


async def test_a_read_holder_gets_403_on_every_write_and_nothing_reaches_the_host(
    user_api: AsyncClient,
    world: World,
    cluster: Cluster,
    swarm_host: SwarmEngine,  # noqa: F811
) -> None:
    await plant_control(world.app, world.remote_id, "service", cluster.web, public=True)
    swarm_host.requests.clear()
    writes = [(f"{base(world)}{path}", body) for path, body in write_routes(cluster)]

    statuses = [(await user_api.post(path, json=body)).status_code for path, body in writes]

    assert statuses == [FORBIDDEN] * len(writes)
    assert swarm_host.mutating() == []


async def test_a_force_update_binds_the_version_and_refuses_the_busy_and_the_protected_service(
    admin_api: AsyncClient,
    world: World,
    cluster: Cluster,
    swarm_host: SwarmEngine,  # noqa: F811
) -> None:
    url = f"{base(world)}/services/{cluster.web}/force-update"
    version = (await admin_api.get(f"{base(world)}/services/{cluster.web}")).json()["version"]
    swarm_host.requests.clear()
    key = ObjectKey(world.remote_id, "service", cluster.web)
    holder = LockHolder(UserActor(ADMIN_ID), ADMIN_USERNAME, "scale")

    stale = await admin_api.post(url, json={"expected_version": version - 1})
    async with world.app.state.runtime.engine.locks.hold(key, holder):
        busy = await admin_api.post(url, json={"expected_version": version})
    world.app.state.runtime.self_identity = home_identity(
        world.remote_id, swarm_service=cluster.web
    )
    protected = await admin_api.post(url, json={"expected_version": version})
    world.app.state.runtime.self_identity = INCOMPLETE_IDENTITIES["environments-not-listed"]
    undecided = await admin_api.post(url, json={"expected_version": version})
    world.app.state.runtime.self_identity = None
    writes_before = swarm_host.mutating()
    forced = await admin_api.post(url, json={"expected_version": version})
    unknown = await admin_api.post(url, json={"expected_version": version, "replicas": 1})

    assert error_of(stale)["reason"] == "changed_since_review" and stale.status_code == CONFLICT
    assert busy.status_code == CONFLICT and error_of(busy)["reason"] == "object_busy"
    assert set(error_of(busy)["holder"]) == {"action", "age_seconds", "holder", "held_by_you"}
    assert protected.status_code == CONFLICT and error_of(protected)["reason"] == "self_protected"
    assert undecided.status_code == CONFLICT
    assert error_of(undecided)["reason"] == "self_identity_incomplete"
    assert writes_before == []
    assert forced.json() == {"name": "web", "tasks_running": 2}
    assert swarm_host.mutating() == [f"POST /services/{cluster.web}/update"]
    assert unknown.status_code == UNPROCESSABLE


async def test_a_refused_or_unreachable_update_answers_a_stable_reason_without_docker_text(
    admin_api: AsyncClient,
    world: World,
    cluster: Cluster,
    swarm_host: SwarmEngine,  # noqa: F811
) -> None:
    url = f"{base(world)}/services/{cluster.web}/force-update"
    version = (await admin_api.get(f"{base(world)}/services/{cluster.web}")).json()["version"]
    swarm_host.stale_next = True

    rejected = await admin_api.post(url, json={"expected_version": version})
    swarm_host.outage.add("services")
    unreachable = await admin_api.post(url, json={"expected_version": version})
    listing = await admin_api.get(f"{base(world)}/services")

    assert rejected.status_code == BAD_GATEWAY
    assert error_of(rejected)["reason"] == "engine_rejected"
    assert "out of sequence" not in rejected.text
    assert unreachable.status_code == UNAVAILABLE
    assert error_of(unreachable)["reason"] == "not_swarm_manager"
    assert (listing.status_code, error_of(listing)["reason"]) == (UNAVAILABLE, "not_swarm_manager")


async def test_a_body_over_256_kib_is_refused_on_a_swarm_write_and_one_at_the_cap_is_read(
    admin_api: AsyncClient, world: World, cluster: Cluster
) -> None:
    url = f"{base(world)}/services/{cluster.web}/force-update"
    padding = "x" * (256 * 1024)
    over = json.dumps({"expected_version": 1, "padding": padding})

    refused = await admin_api.post(url, content=over, headers={"Content-Type": "application/json"})

    assert refused.status_code == PAYLOAD_TOO_LARGE


def test_the_declared_reasons_of_the_swarm_writes_are_the_ones_the_routes_return() -> None:
    scale = ("post", "/api/v1/environments/{environment_id}/swarm/services/{service_id}/scale")
    force = (
        "post",
        "/api/v1/environments/{environment_id}/swarm/services/{service_id}/force-update",
    )
    node_read = ("get", "/api/v1/environments/{environment_id}/swarm/nodes")

    assert declared_reasons(scale, CONFLICT) == {
        "changed_since_review",
        "not_replicated",
        "object_busy",
        "self_identity_incomplete",
        "self_protected",
    }
    assert declared_reasons(force, CONFLICT) == {
        "changed_since_review",
        "object_busy",
        "self_identity_incomplete",
        "self_protected",
    }
    assert declared_reasons(scale, BAD_GATEWAY) == {"engine_rejected"}
    assert declared_reasons(scale, BAD_REQUEST) == {"invalid"}
    assert declared_reasons(node_read, UNAVAILABLE) >= {"not_swarm_manager", "unreachable"}
    assert re.search(r"administrator", DOCUMENT["paths"][node_read[1]]["get"]["description"])


async def test_a_job_service_reports_its_completed_count_and_a_replicated_one_null(
    admin_api: AsyncClient,
    world: World,
    cluster: Cluster,
    swarm_host: SwarmEngine,  # noqa: F811
) -> None:
    job = swarm_host.add_service(
        {
            "Name": "migrate",
            "Mode": {"ReplicatedJob": {"MaxConcurrent": 1, "TotalCompletions": 1}},
            "TaskTemplate": {"ContainerSpec": {"Image": "busybox:1"}},
        }
    )
    url = base(world)

    job_detail = (await admin_api.get(f"{url}/services/{job}")).json()
    web_detail = (await admin_api.get(f"{url}/services/{cluster.web}")).json()

    assert job_detail["completed"] == 0
    assert web_detail["completed"] is None
