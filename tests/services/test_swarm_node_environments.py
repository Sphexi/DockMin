"""Matching a Swarm node to the environment registered for the same Engine."""

import asyncio
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import pytest

from app.auth.errors import ResourceNotFound
from app.db.repositories.environment import Environment
from app.docker_engine.client import EngineClient
from app.docker_engine.errors import EnvironmentUnreachable
from app.docker_engine.models import SwarmInfo
from app.services.environment_pass import EnvironmentPass
from app.services.object_inspector import HostClients
from app.services.swarm_node_environments import (
    AMBIGUOUS_REASON,
    MAX_NODE_CANDIDATES,
    NODE_PROBE_TIMEOUT_SECONDS,
    NodeEnvironmentAmbiguous,
    NodeEnvironmentChoice,
    _Hosts,
    node_environment_choices,
    resolve_node_environment,
    verifies,
)
from tests.access_support import ADMIN
from tests.docker_engine.swarm_engine import MANAGER, WORKER, SwarmEngine
from tests.environment_passes import passed

MANAGER_ENV = 1
MANAGER_NODE = "m" * 25
WORKER_NODE = "w" * 25
OTHER_NODE = "o" * 25


def swarm_info(
    *, node: str = WORKER_NODE, state: str = "active", managers: tuple[str, ...] = (MANAGER_NODE,)
) -> SwarmInfo:
    return SwarmInfo.model_validate(
        {
            "NodeID": node,
            "LocalNodeState": state,
            "RemoteManagers": [{"NodeID": m, "Addr": "10.0.0.1:2377"} for m in managers],
        }
    )


@pytest.mark.parametrize(
    ("info", "node_id", "manager_node_id", "expected"),
    [
        pytest.param(swarm_info(), WORKER_NODE, MANAGER_NODE, True, id="matches"),
        pytest.param(swarm_info(state="inactive"), WORKER_NODE, MANAGER_NODE, False, id="inactive"),
        pytest.param(
            swarm_info(node=OTHER_NODE), WORKER_NODE, MANAGER_NODE, False, id="other node"
        ),
        pytest.param(swarm_info(managers=()), WORKER_NODE, MANAGER_NODE, False, id="no managers"),
        pytest.param(
            swarm_info(managers=(OTHER_NODE,)), WORKER_NODE, MANAGER_NODE, False, id="other manager"
        ),
        pytest.param(swarm_info(), "", MANAGER_NODE, False, id="empty node id"),
        pytest.param(swarm_info(node=""), "", MANAGER_NODE, False, id="empty both node ids"),
        pytest.param(swarm_info(), WORKER_NODE, "", False, id="empty manager id"),
    ],
)
def test_verifies_requires_active_state_node_id_and_the_manager_among_remote_managers(
    info: SwarmInfo, node_id: str, manager_node_id: str, expected: bool
) -> None:
    assert verifies(info, node_id, manager_node_id) is expected


@dataclass
class Host:
    info: SwarmInfo
    nodes: dict[str, str] = field(default_factory=dict)
    fail: Exception | None = None
    hang: bool = False
    swarm_state: str | None = "active"
    calls: list[str] = field(default_factory=list)


class Rig:
    def __init__(self) -> None:
        self.hosts: dict[int, Host] = {
            MANAGER_ENV: Host(
                swarm_info(node=MANAGER_NODE, managers=()),
                nodes={WORKER_NODE: WORKER_NODE, OTHER_NODE: OTHER_NODE},
            )
        }
        self.hidden: set[int] = set()
        self.vanished: set[int] = set()

    def add(self, environment_id: int, host: Host | None = None) -> Host:
        self.hosts[environment_id] = host or Host(swarm_info())
        return self.hosts[environment_id]

    async def list_ids_page(self, *, limit: int, after_id: int = 0) -> list[int]:
        return [i for i in sorted(self.hosts) if i > after_id][:limit]

    async def environment_pass(self, principal: Any, environment_id: int) -> EnvironmentPass | None:
        return None if environment_id in self.hidden else passed(environment_id)

    async def environment(self, environment_id: int) -> Environment:
        if environment_id in self.vanished:
            raise ResourceNotFound("not found")
        return Environment(
            id=environment_id,
            name=f"host-{environment_id}",
            type=None,
            connection_kind="tcp_tls",
            socket_path=None,
            url="tcp://host.example.test:2376",
            environment_group_id=None,
            status="reachable",
            failed_stage=None,
            status_message=None,
            last_checked_at=None,
            last_contacted_at=None,
            engine_version=None,
            api_version=None,
            swarm_state=self.hosts[environment_id].swarm_state,  # type: ignore[arg-type]
            swarm_control_available=None,
            compose_cli_version=None,
            engine_host_name=None,
            engine_architecture=None,
            created_at="",
            updated_at="",
        )

    async def client(self, environment_id: int) -> Any:
        host = self.hosts[environment_id]

        async def info() -> Any:
            host.calls.append("info")
            if host.fail is not None:
                raise host.fail
            if host.hang:
                await asyncio.sleep(NODE_PROBE_TIMEOUT_SECONDS * 10)
            return SimpleNamespace(swarm=host.info)

        async def inspect(node_id: str) -> Any:
            host.calls.append("inspect")
            return SimpleNamespace(id=host.nodes.get(node_id, "different"))

        return SimpleNamespace(
            system=SimpleNamespace(info=info), swarm_nodes=SimpleNamespace(inspect=inspect)
        )

    async def resolve(self, node_id: str = WORKER_NODE) -> int | None:
        return await resolve_node_environment(ADMIN, self, self, self, passed(MANAGER_ENV), node_id)

    async def choices(self) -> tuple[NodeEnvironmentChoice, ...]:
        return await node_environment_choices(ADMIN, self, self, self, passed(MANAGER_ENV))


@pytest.fixture
def rig(monkeypatch: pytest.MonkeyPatch) -> Rig:
    monkeypatch.setattr("app.services.swarm_node_environments.NODE_PROBE_TIMEOUT_SECONDS", 0.05)
    return Rig()


async def test_resolve_returns_none_when_no_candidate_verifies(rig: Rig) -> None:
    rig.add(2, Host(swarm_info(node=OTHER_NODE)))

    assert await rig.resolve() is None


async def test_resolve_returns_the_one_environment_that_verifies(rig: Rig) -> None:
    rig.add(2, Host(swarm_info(node=OTHER_NODE)))
    rig.add(3)

    assert await rig.resolve() == 3


async def test_resolve_refuses_two_environments_for_one_node_as_ambiguous(rig: Rig) -> None:
    rig.add(2)
    rig.add(3)

    with pytest.raises(NodeEnvironmentAmbiguous) as raised:
        await rig.resolve()

    assert raised.value.reason == AMBIGUOUS_REASON


async def test_resolve_ignores_a_pin_to_the_connected_manager(rig: Rig) -> None:
    rig.add(2)

    assert await rig.resolve(MANAGER_NODE) is None
    assert rig.hosts[2].calls == []


async def test_resolve_skips_candidates_that_cannot_be_verified(rig: Rig) -> None:
    rig.add(2, Host(swarm_info(), swarm_state="inactive"))
    rig.add(3)
    rig.hidden.add(3)
    rig.add(4)
    rig.vanished.add(4)
    rig.add(5, Host(swarm_info(), fail=EnvironmentUnreachable(5, "unreachable")))
    rig.add(6, Host(swarm_info(), hang=True))
    rig.add(7, Host(swarm_info(managers=(OTHER_NODE,))))

    assert await rig.resolve() is None
    assert rig.hosts[2].calls == []
    assert rig.hosts[3].calls == []


async def test_resolve_ignores_a_candidate_the_manager_does_not_return_for_that_node(
    rig: Rig,
) -> None:
    rig.hosts[MANAGER_ENV].nodes.clear()
    rig.add(2)

    assert await rig.resolve() is None


async def test_resolve_is_unresolved_when_the_manager_cannot_be_read(rig: Rig) -> None:
    rig.add(2)
    rig.hosts[MANAGER_ENV].fail = EnvironmentUnreachable(1, "unreachable")

    assert await rig.resolve() is None


async def test_a_timed_out_candidate_leaves_the_other_candidate_as_the_match(rig: Rig) -> None:
    rig.add(2, Host(swarm_info(), hang=True))
    rig.add(3)

    assert await rig.resolve() == 3


async def test_more_candidates_than_the_bound_is_unresolved_without_probing(rig: Rig) -> None:
    for environment_id in range(2, MAX_NODE_CANDIDATES + 3):
        rig.add(environment_id)

    assert await rig.resolve() is None
    assert all(host.calls == [] for env, host in rig.hosts.items() if env != MANAGER_ENV)


async def test_exactly_the_bound_of_candidates_is_still_resolved(rig: Rig) -> None:
    for environment_id in range(2, MAX_NODE_CANDIDATES + 1):
        rig.add(environment_id, Host(swarm_info(node=OTHER_NODE)))
    rig.add(MAX_NODE_CANDIDATES + 1)

    assert await rig.resolve() == MAX_NODE_CANDIDATES + 1


async def test_choices_lists_verified_environments_in_id_order_with_their_nodes(rig: Rig) -> None:
    rig.add(5, Host(swarm_info(node=OTHER_NODE)))
    rig.add(3)
    rig.add(4, Host(swarm_info(node="x" * 25)))
    rig.add(6, Host(swarm_info(state="inactive")))

    assert await rig.choices() == (
        NodeEnvironmentChoice(WORKER_NODE, passed(3), "host-3"),
        NodeEnvironmentChoice(OTHER_NODE, passed(5), "host-5"),
    )


async def test_choices_is_empty_beyond_the_candidate_bound(rig: Rig) -> None:
    for environment_id in range(2, MAX_NODE_CANDIDATES + 3):
        rig.add(environment_id)

    assert await rig.choices() == ()


def host_clients_satisfy_the_resolver_protocol(hosts: HostClients) -> _Hosts:
    return hosts


def engine_clients_satisfy_the_host_client_protocol(client: EngineClient) -> Any:
    return client.system, client.swarm_nodes


async def test_resolve_reads_the_manager_node_through_a_real_engine_client() -> None:
    daemon = SwarmEngine()
    manager = EngineClient(MANAGER_ENV, daemon.bundle())
    rig = Rig()
    rig.add(2, Host(swarm_info(node=WORKER, managers=(MANAGER,))))
    fake_client = rig.client

    async def client(environment_id: int) -> Any:
        return manager if environment_id == MANAGER_ENV else await fake_client(environment_id)

    rig.client = client  # type: ignore[method-assign]

    try:
        resolved = await resolve_node_environment(ADMIN, rig, rig, rig, passed(MANAGER_ENV), WORKER)
    finally:
        daemon.release_gates()

    assert resolved == 2
