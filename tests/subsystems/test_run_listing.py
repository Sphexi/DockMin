"""The listing a run keeps: how often the host is read and when a stack's rows are read again."""

from types import SimpleNamespace
from typing import Any, cast

import pytest

from app.docker_engine.models import ContainerSummary, Network, SwarmService
from app.services.containers import ContainerListTooLarge
from app.services.swarm_stacks import NamespaceMembers
from app.subsystems import run_listing
from app.subsystems.run_listing import MAX_AGE, RunListing
from tests.auth_support import FakeClock
from tests.environment_passes import passed

ENVIRONMENT_ID = 1
PROJECT = "com.docker.compose.project"
SHARED = {"shared": {"NetworkID": "n1"}}
BRIDGED = {"bridge": {"NetworkID": "n0"}}


class Host:
    """Answers the host reads from rows a test sets, and counts them."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.rows: list[ContainerSummary] = []
        self.namespaces: dict[str, NamespaceMembers] = {}
        self.error: Exception | None = None
        self.reads = 0
        self.clock = FakeClock()
        monkeypatch.setattr(run_listing, "read_project_containers", self._containers)
        monkeypatch.setattr(run_listing, "read_namespaces", self._namespaces)

    async def client(self, environment_id: int) -> None:
        return None

    async def _containers(self, client: Any) -> list[ContainerSummary]:
        self.reads += 1
        if self.error is not None:
            raise self.error
        return list(self.rows)

    async def _namespaces(self, *arguments: Any, **options: Any) -> dict[str, NamespaceMembers]:
        self.reads += 1
        return dict(self.namespaces)

    def listing(self, *names: str) -> RunListing:
        context = cast(Any, SimpleNamespace(clock=self.clock))
        return RunListing(context, cast(Any, self), passed(ENVIRONMENT_ID), names)


@pytest.fixture
def host(monkeypatch: pytest.MonkeyPatch) -> Host:
    return Host(monkeypatch)


def box(
    number: int, project: str, networks: dict[str, Any] | None = None, mode: str = ""
) -> ContainerSummary:
    return ContainerSummary.model_validate(
        {
            "Id": f"{number:064x}",
            "Names": [f"/{project}-{number}"],
            "Image": "i",
            "Created": 0,
            "State": "running",
            "Labels": {PROJECT: project},
            "NetworkSettings": {"Networks": networks or {}},
            "HostConfig": {"NetworkMode": mode},
        }
    )


def namespace(number: int, network: str) -> NamespaceMembers:
    service = SwarmService.model_validate(
        {
            "ID": f"s{number}",
            "Version": {"Index": 1},
            "Spec": {"TaskTemplate": {"Networks": [{"Target": network}]}},
        }
    )
    return NamespaceMembers(services=(service,))


async def test_stacks_are_served_from_one_read_by_folded_name_until_it_is_too_old(
    host: Host,
) -> None:
    host.rows = [box(1, "Shop"), box(2, "blog")]
    projects = host.listing("shop", "blog", "gone").projects

    shop = await projects.members("shop")
    blog = await projects.members("blog")
    gone = await projects.members("gone")
    reads_while_fresh = host.reads
    host.clock.advance(MAX_AGE)
    await projects.members("shop")

    assert ([row.id for row in shop], [row.id for row in blog]) == (
        [f"{1:064x}"],
        [f"{2:064x}"],
    )
    assert (gone, reads_while_fresh, host.reads) == ((), 1, 2)


@pytest.mark.parametrize(
    ("other", "reads"),
    [
        pytest.param(box(2, "blog", SHARED), 2, id="shared-network"),
        pytest.param(box(2, "blog", mode=f"container:{1:064x}"), 2, id="joined-by-id"),
        pytest.param(box(2, "blog", mode="container:shop-1"), 2, id="joined-by-name"),
        pytest.param(box(2, "blog", BRIDGED), 1, id="default-network-only"),
    ],
)
async def test_acting_on_a_stack_has_only_the_stacks_that_depend_on_it_read_again(
    host: Host, other: ContainerSummary, reads: int
) -> None:
    host.rows = [box(1, "shop", SHARED | BRIDGED), other]
    projects = host.listing("shop", "blog").projects
    await projects.members("shop")

    projects.changed("shop")
    await projects.members("blog")

    assert host.reads == reads


async def test_a_stack_the_run_changed_is_never_served_from_the_old_rows(host: Host) -> None:
    host.rows = [box(1, "shop")]
    projects = host.listing("shop").projects
    await projects.members("shop")
    host.rows = [box(2, "shop")]

    projects.changed("shop")

    assert [row.id for row in await projects.members("shop")] == [f"{2:064x}"]


async def test_a_listing_too_large_to_read_fails_every_stack_after_one_read(host: Host) -> None:
    host.error = ContainerListTooLarge()
    projects = host.listing("shop", "blog").projects

    with pytest.raises(ContainerListTooLarge):
        await projects.members("shop")
    with pytest.raises(ContainerListTooLarge):
        await projects.members("blog")

    assert host.reads == 1


async def test_a_namespace_on_a_network_the_changed_one_owns_is_read_again(host: Host) -> None:
    owned = Network.model_validate({"Id": "n1", "Name": "shop_default"})
    host.namespaces = {
        "shop": NamespaceMembers(networks=(owned,)),
        "blog": namespace(2, "n1"),
        "apart": namespace(3, "n2"),
    }
    namespaces = host.listing("shop", "blog", "apart").namespaces
    await namespaces.members("shop")
    namespaces.changed("shop")

    await namespaces.members("apart")
    reads_for_apart = host.reads
    await namespaces.members("blog")

    assert (reads_for_apart, host.reads) == (1, 2)
