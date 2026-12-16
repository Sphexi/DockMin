"""Swarm services, stacks and nodes that run the container dockmin runs in."""

from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from app.auth.errors import ResourceNotFound, SelfIdentityIncomplete, SelfProtected
from app.self_identity import NOT_CONTAINERISED, SelfIdentity
from app.services.activity import ActivityRecorder
from app.services.object_inspector import EngineObjectInspector
from app.services.stack_deploy import file_digest
from app.services.swarm_nodes import labels_digest, placement_broken
from app.wiring.access import build_access_services, build_host_clients
from app.wiring.stacks import StackServices, build_stack_services
from app.wiring.swarm import SwarmServices, build_swarm_services
from tests.access_support import ADMIN, ENV_A, STANDARD
from tests.docker_engine.swarm_engine import MANAGER, WORKER, plain_spec
from tests.self_support import (
    INCOMPLETE_IDENTITIES,
    Held,
    home_identity,
    identity_incomplete_rows,
    self_protected_rows,
)
from tests.services.conftest import SwarmRig
from tests.stack_support import Rig
from tests.swarm_stack_support import NAME, StackDaemon, create_stack, deploy_stack, shop_file

STALE_VERSION = 1
UNRELATED_SERVICE = "u" * 25
SERVICE_REFUSAL = str(SelfProtected.service())
STACK_REFUSAL = str(SelfProtected.stack(NAME))

incomplete = pytest.mark.parametrize(
    "identity", INCOMPLETE_IDENTITIES.values(), ids=INCOMPLETE_IDENTITIES.keys()
)

type ServiceCall = Callable[[SwarmServices, str], Awaitable[Any]]

SERVICE_OPERATIONS: dict[str, tuple[ServiceCall, str]] = {
    "update": (
        lambda s, sid: s.service_actions.update(
            ADMIN, ENV_A, sid, {"name": "web", "image": "busybox:2"}, expected_version=STALE_VERSION
        ),
        "service_updated",
    ),
    "scale": (
        lambda s, sid: s.service_actions.scale(
            ADMIN, ENV_A, sid, replicas=3, expected_version=STALE_VERSION, expected_replicas=1
        ),
        "service_scaled",
    ),
    "force_update": (
        lambda s, sid: s.service_actions.force_update(
            ADMIN, ENV_A, sid, expected_version=STALE_VERSION
        ),
        "service_force_updated",
    ),
    "rollback": (
        lambda s, sid: s.service_actions.rollback(
            ADMIN, ENV_A, sid, expected_version=STALE_VERSION
        ),
        "service_rolled_back",
    ),
    "remove": (
        lambda s, sid: s.service_actions.remove(
            ADMIN, ENV_A, sid, expected_name="web", expected_version=STALE_VERSION
        ),
        "service_removed",
    ),
}


def guarded_swarm(rig: SwarmRig, held: Held) -> SwarmServices:
    return build_swarm_services(
        rig.db,
        rig.database,
        rig.runtime,
        rig.engine.as_runtime(),
        rig.registry.registries,
        rig.access,
        rig.inspector,
        rig.recorder,
        self_identity=held,
    )


def guarded_stacks(rig: Rig, held: Held) -> StackServices:
    recorder = ActivityRecorder(rig.db, rig.clock)
    inspector = EngineObjectInspector(build_host_clients(rig.db, rig.runtime, rig.engine))
    access = build_access_services(rig.db, rig.runtime, inspector, recorder)
    return build_stack_services(
        rig.db,
        rig.database,
        rig.runtime,
        rig.engine,
        rig.registry.registries,
        access,
        inspector,
        recorder,
        self_identity=held,
    )


@pytest.fixture
def own_service(swarm: SwarmRig) -> tuple[SwarmServices, str, str]:
    """Dockmin's service and another one on the manager, with services guarded for the first."""
    own = swarm.host.add_service(plain_spec("web"))
    other = swarm.host.add_service(plain_spec("other"))
    held = Held(home_identity(swarm_service=own, swarm_node=MANAGER))
    return guarded_swarm(swarm, held), own, other


@pytest.mark.parametrize("operation", list(SERVICE_OPERATIONS))
async def test_a_change_to_the_service_dockmin_runs_as_is_refused_with_a_row_and_no_engine_write(
    swarm: SwarmRig, own_service: tuple[SwarmServices, str, str], operation: str
) -> None:
    services, own, _ = own_service
    call, event = SERVICE_OPERATIONS[operation]

    with pytest.raises(SelfProtected) as refused:
        await call(services, own)

    [row] = await self_protected_rows(swarm.db)
    assert str(refused.value) == SERVICE_REFUSAL
    assert (row["action"], row["target_id"], row["environment_id"]) == (event, own, ENV_A)
    assert row["detail"]["message"] == SERVICE_REFUSAL
    assert swarm.host.mutating() == []
    assert len(swarm.engine.locks) == 0


@pytest.mark.parametrize("operation", list(SERVICE_OPERATIONS))
async def test_no_service_is_changed_while_the_one_dockmin_runs_as_is_unknown(
    swarm: SwarmRig, operation: str
) -> None:
    sid = swarm.host.add_service(plain_spec("web"))
    services = guarded_swarm(swarm, Held(INCOMPLETE_IDENTITIES["environment-unreadable"]))
    call, event = SERVICE_OPERATIONS[operation]

    with pytest.raises(SelfIdentityIncomplete) as refused:
        await call(services, sid)

    [row] = await identity_incomplete_rows(swarm.db)
    assert (row["action"], row["target_id"]) == (event, sid)
    assert row["detail"]["message"] == str(refused.value) == str(SelfIdentityIncomplete.service())
    assert swarm.host.mutating() == []


async def test_a_service_is_scaled_by_a_process_outside_a_container(swarm: SwarmRig) -> None:
    sid = swarm.host.add_service(plain_spec("web"))
    services = guarded_swarm(swarm, Held(NOT_CONTAINERISED))
    version = (await services.services.detail(ADMIN, ENV_A, sid)).version

    outcome = await services.service_actions.scale(
        ADMIN, ENV_A, sid, replicas=2, expected_version=version, expected_replicas=1
    )

    assert outcome.replicas_after == 2


async def test_another_service_is_scaled_while_dockmins_service_is_refused(
    swarm: SwarmRig, own_service: tuple[SwarmServices, str, str]
) -> None:
    services, _, other = own_service
    version = (await services.services.detail(ADMIN, ENV_A, other)).version

    outcome = await services.service_actions.scale(
        ADMIN, ENV_A, other, replicas=2, expected_version=version, expected_replicas=1
    )

    assert outcome.replicas_after == 2
    assert await self_protected_rows(swarm.db) == []


async def test_a_user_who_cannot_see_the_service_gets_the_not_found_any_hidden_service_gives(
    swarm: SwarmRig, own_service: tuple[SwarmServices, str, str]
) -> None:
    services, own, other = own_service

    with pytest.raises(ResourceNotFound) as hidden:
        await services.service_actions.remove(
            STANDARD, ENV_A, other, expected_name="other", expected_version=STALE_VERSION
        )
    with pytest.raises(ResourceNotFound) as protected:
        await services.service_actions.remove(
            STANDARD, ENV_A, own, expected_name="web", expected_version=STALE_VERSION
        )

    assert str(protected.value) == str(hidden.value)
    assert await self_protected_rows(swarm.db) == []
    assert swarm.host.mutating() == []


class TestNodeDrain:
    async def drain(self, services: SwarmServices, rig: SwarmRig, node: str, to: str) -> Any:
        document = rig.host.nodes[node]
        return await services.nodes.set_availability(
            ADMIN,
            ENV_A,
            node,
            availability=to,
            expected_version=document["Version"]["Index"],
            expected_availability=document["Spec"]["Availability"],
        )

    async def test_draining_the_node_that_runs_dockmin_is_refused_and_nothing_is_sent(
        self, swarm: SwarmRig, own_service: tuple[SwarmServices, str, str]
    ) -> None:
        services, _, _ = own_service

        with pytest.raises(SelfProtected) as refused:
            await self.drain(services, swarm, MANAGER, "drain")

        [row] = await self_protected_rows(swarm.db)
        assert str(refused.value) == str(SelfProtected.node())
        assert row["target_id"] == MANAGER
        assert swarm.host.mutating() == []
        assert swarm.host.nodes[MANAGER]["Spec"]["Availability"] == "active"

    @pytest.mark.parametrize(
        ("node", "availability"),
        [(MANAGER, "pause"), (WORKER, "drain")],
        ids=["pausing-its-node", "draining-another-node"],
    )
    async def test_other_changes_to_availability_are_allowed(
        self,
        swarm: SwarmRig,
        own_service: tuple[SwarmServices, str, str],
        node: str,
        availability: str,
    ) -> None:
        services, _, _ = own_service

        await self.drain(services, swarm, node, availability)

        assert swarm.host.nodes[node]["Spec"]["Availability"] == availability
        assert await self_protected_rows(swarm.db) == []

    @incomplete
    async def test_no_node_is_drained_while_the_one_that_runs_dockmin_is_unknown(
        self, swarm: SwarmRig, identity: SelfIdentity
    ) -> None:
        services = guarded_swarm(swarm, Held(identity))

        with pytest.raises(SelfIdentityIncomplete) as refused:
            await self.drain(services, swarm, WORKER, "drain")

        [row] = await identity_incomplete_rows(swarm.db)
        assert row["detail"]["message"] == str(refused.value) == str(SelfIdentityIncomplete.node())
        assert swarm.host.mutating() == []

    async def test_no_node_is_removed_while_the_one_that_runs_dockmin_is_unknown(
        self, swarm: SwarmRig
    ) -> None:
        swarm.host.nodes[WORKER]["Status"]["State"] = "down"
        services = guarded_swarm(swarm, Held(INCOMPLETE_IDENTITIES["environment-unreadable"]))

        with pytest.raises(SelfIdentityIncomplete):
            await services.nodes.remove(
                ADMIN, ENV_A, WORKER, expected_version=STALE_VERSION, expected_hostname="wrk"
            )

        [row] = await identity_incomplete_rows(swarm.db)
        assert row["action"] == "node_removed"
        assert swarm.host.mutating() == []


class TestNodeRoleAndLabels:
    """Changes that make Swarm move dockmin's own task off the node that runs it."""

    @staticmethod
    def own_service(
        swarm: SwarmRig, constraint: str, *, node: str = WORKER, role: str = "worker"
    ) -> SwarmServices:
        spec = plain_spec("dockmin")
        spec["TaskTemplate"]["Placement"] = {"Constraints": [constraint]}
        own = swarm.host.add_service(spec)
        swarm.host.nodes[WORKER]["Spec"].update(Role=role, Labels={"zone": "a"})
        swarm.host.nodes[WORKER]["ManagerStatus"] = {"Reachability": "reachable"}
        return guarded_swarm(swarm, Held(home_identity(swarm_service=own, swarm_node=node)))

    @staticmethod
    async def change_role(services: SwarmServices, rig: SwarmRig, role: str) -> Any:
        node = rig.host.nodes[WORKER]
        return await services.nodes.set_role(
            ADMIN,
            ENV_A,
            WORKER,
            role=role,
            expected_version=node["Version"]["Index"],
            expected_role=node["Spec"]["Role"],
        )

    @staticmethod
    async def change_zone(services: SwarmServices, rig: SwarmRig, zone: str) -> Any:
        node = rig.host.nodes[WORKER]
        return await services.nodes.set_labels(
            ADMIN,
            ENV_A,
            WORKER,
            form={"label-0-key": "zone", "label-0-value": zone},
            expected_version=node["Version"]["Index"],
            expected_labels=labels_digest(node["Spec"]["Labels"]),
        )

    @pytest.mark.parametrize(
        ("role", "to", "constraint"),
        [("manager", "worker", "node.role == manager"), ("worker", "manager", "node.role==worker")],
        ids=["demotion", "promotion"],
    )
    async def test_a_role_change_that_breaks_dockmins_constraint_is_refused(
        self, swarm: SwarmRig, role: str, to: str, constraint: str
    ) -> None:
        services = self.own_service(swarm, constraint, role=role)

        with pytest.raises(SelfProtected) as refused:
            await self.change_role(services, swarm, to)

        [row] = await self_protected_rows(swarm.db)
        assert str(refused.value) == str(SelfProtected.node_placement())
        assert (row["action"], row["target_id"]) == ("node_role_changed", WORKER)
        assert swarm.host.mutating() == []

    async def test_a_label_change_that_breaks_dockmins_constraint_is_refused(
        self, swarm: SwarmRig
    ) -> None:
        services = self.own_service(swarm, "node.labels.zone==a")

        with pytest.raises(SelfProtected) as refused:
            await self.change_zone(services, swarm, "b")

        [row] = await self_protected_rows(swarm.db)
        assert str(refused.value) == str(SelfProtected.node_placement())
        assert row["action"] == "node_labels_changed"
        assert swarm.host.mutating() == []

    @pytest.mark.parametrize(
        ("constraint", "node"),
        [("node.labels.zone==a", MANAGER), ("node.role==manager", WORKER)],
        ids=["another-node", "constraint-on-something-else"],
    )
    async def test_a_label_change_that_leaves_dockmin_where_it_is_goes_ahead(
        self, swarm: SwarmRig, constraint: str, node: str
    ) -> None:
        services = self.own_service(swarm, constraint, node=node)

        await self.change_zone(services, swarm, "b")

        assert swarm.host.nodes[WORKER]["Spec"]["Labels"] == {"zone": "b"}

    async def test_a_change_to_dockmins_node_is_refused_when_its_service_cannot_be_read(
        self, swarm: SwarmRig
    ) -> None:
        services = self.own_service(swarm, "node.labels.zone==a", role="manager")
        swarm.host.services.clear()

        with pytest.raises(SelfProtected) as refused:
            await self.change_role(services, swarm, "worker")

        assert str(refused.value) == str(SelfProtected.node_unverified())
        assert len(await self_protected_rows(swarm.db)) == 1
        assert swarm.host.mutating() == []

    async def test_no_role_or_label_is_changed_while_the_node_that_runs_dockmin_is_unknown(
        self, swarm: SwarmRig
    ) -> None:
        services = guarded_swarm(swarm, Held(INCOMPLETE_IDENTITIES["environment-unreadable"]))

        with pytest.raises(SelfIdentityIncomplete):
            await self.change_role(services, swarm, "manager")
        with pytest.raises(SelfIdentityIncomplete):
            await self.change_zone(services, swarm, "b")

        rows = await identity_incomplete_rows(swarm.db)
        assert {row["action"] for row in rows} == {"node_role_changed", "node_labels_changed"}
        assert swarm.host.mutating() == []


@pytest.mark.parametrize(
    ("constraint", "after", "broken"),
    [
        ("node.labels.zone==a", {"zone": "b"}, True),
        ("node.labels.zone==a", {}, True),
        ("node.labels.zone==a", {"zone": "A"}, False),
        ("NODE.LABELS.zone == a", {"zone": "b"}, True),
        ("node.labels.Zone==a", {"zone": "b"}, False),
        ("node.labels.zone!=b", {"zone": "b"}, True),
        ("node.labels.zone!=b", {"zone": "c"}, False),
        ("node.labels.zone==b", {"zone": "c"}, False),
        ("node.role==manager", {}, False),
        ("engine.labels.zone==a", {}, False),
        ("not a constraint", {}, True),
    ],
)
def test_a_label_change_breaks_a_constraint_exactly_when_it_matched_before_and_not_after(
    constraint: str, after: dict[str, str], broken: bool
) -> None:
    assert placement_broken([constraint], labels=({"zone": "a"}, after)) is broken


class TestSwarmStacks:
    @pytest.fixture
    async def deployed(self, swarm_stack_rig: Rig, stack_daemon: StackDaemon) -> Rig:
        await create_stack(swarm_stack_rig)
        view = await deploy_stack(swarm_stack_rig)
        assert view.state == "succeeded", view.outcome
        return swarm_stack_rig

    async def change_stored_file(self, rig: Rig) -> None:
        text = shop_file(web_replicas=3)
        await rig.db.execute(
            "UPDATE stack SET compose_file = ?, compose_file_digest = ? WHERE kind = 'swarm'",
            (text, file_digest(text)),
        )

    async def test_removing_a_stack_that_includes_dockmins_service_is_refused_and_removes_nothing(
        self, deployed: Rig, stack_daemon: StackDaemon
    ) -> None:
        held = Held(home_identity(swarm_service=stack_daemon.service_id("Shop_web")))
        review = deployed.fresh()
        row = await review.swarm_planner.require_stack(ADMIN, ENV_A, NAME, "write")
        plan = await review.swarm_planner.remove_plan(ADMIN, ENV_A, row)
        before = stack_daemon.mutations()

        with pytest.raises(SelfProtected) as refused:
            await guarded_stacks(deployed, held).swarm_actions.remove(
                ADMIN, ENV_A, NAME, stack_id=row.id, expected_members=plan.digest
            )

        [failure] = await self_protected_rows(deployed.db)
        assert str(refused.value) == STACK_REFUSAL
        assert failure["action"] == "stack_removed"
        assert stack_daemon.mutations() == before
        assert "Shop_web" in stack_daemon.service_names()

    @incomplete
    async def test_no_stack_is_removed_while_the_service_dockmin_runs_as_is_unknown(
        self, deployed: Rig, stack_daemon: StackDaemon, identity: SelfIdentity
    ) -> None:
        review = deployed.fresh()
        row = await review.swarm_planner.require_stack(ADMIN, ENV_A, NAME, "write")
        plan = await review.swarm_planner.remove_plan(ADMIN, ENV_A, row)
        before = stack_daemon.mutations()

        with pytest.raises(SelfIdentityIncomplete) as refused:
            await guarded_stacks(deployed, Held(identity)).swarm_actions.remove(
                ADMIN, ENV_A, NAME, stack_id=row.id, expected_members=plan.digest
            )

        [failure] = await identity_incomplete_rows(deployed.db)
        assert str(refused.value) == str(SelfIdentityIncomplete.stack(NAME))
        assert failure["action"] == "stack_removed"
        assert stack_daemon.mutations() == before

    async def test_a_redeploy_that_would_change_dockmins_service_is_refused_and_changes_nothing(
        self, deployed: Rig, stack_daemon: StackDaemon
    ) -> None:
        held = Held(home_identity(swarm_service=stack_daemon.service_id("Shop_web")))
        await self.change_stored_file(deployed)
        review = deployed.fresh()
        row = await review.swarm_planner.require_stack(ADMIN, ENV_A, NAME, "write")
        plan = await review.swarm_planner.deploy_plan(
            ADMIN, ENV_A, row, remove_orphans=False, resolve_images=True
        )
        before = stack_daemon.mutations()

        with pytest.raises(SelfProtected):
            await guarded_stacks(deployed, held).swarm_actions.redeploy(
                ADMIN,
                ENV_A,
                NAME,
                expected_file_digest=row.compose_file_digest,
                expected_inputs_digest=row.inputs_digest or "",
                expected_plan=plan.digest,
            )

        [failure] = await self_protected_rows(deployed.db)
        assert failure["action"] == "stack_redeployed"
        assert stack_daemon.mutations() == before
        assert stack_daemon.service("Shop_web")["Mode"]["Replicated"]["Replicas"] == 2

    async def test_no_stack_is_redeployed_while_the_service_dockmin_runs_as_is_unknown(
        self, deployed: Rig, stack_daemon: StackDaemon
    ) -> None:
        await self.change_stored_file(deployed)
        review = deployed.fresh()
        row = await review.swarm_planner.require_stack(ADMIN, ENV_A, NAME, "write")
        plan = await review.swarm_planner.deploy_plan(
            ADMIN, ENV_A, row, remove_orphans=False, resolve_images=True
        )
        held = Held(INCOMPLETE_IDENTITIES["environment-unreadable"])
        before = stack_daemon.mutations()

        with pytest.raises(SelfIdentityIncomplete):
            await guarded_stacks(deployed, held).swarm_actions.redeploy(
                ADMIN,
                ENV_A,
                NAME,
                expected_file_digest=row.compose_file_digest,
                expected_inputs_digest=row.inputs_digest or "",
                expected_plan=plan.digest,
            )

        [failure] = await identity_incomplete_rows(deployed.db)
        assert failure["action"] == "stack_redeployed"
        assert stack_daemon.mutations() == before

    async def test_a_redeploy_of_a_stack_that_does_not_include_dockmins_service_goes_ahead(
        self, deployed: Rig, stack_daemon: StackDaemon
    ) -> None:
        held = Held(home_identity(swarm_service=UNRELATED_SERVICE))
        await self.change_stored_file(deployed)
        review = deployed.fresh()
        row = await review.swarm_planner.require_stack(ADMIN, ENV_A, NAME, "write")
        plan = await review.swarm_planner.deploy_plan(
            ADMIN, ENV_A, row, remove_orphans=False, resolve_images=True
        )

        outcome = await guarded_stacks(deployed, held).swarm_actions.redeploy(
            ADMIN,
            ENV_A,
            NAME,
            expected_file_digest=row.compose_file_digest,
            expected_inputs_digest=row.inputs_digest or "",
            expected_plan=plan.digest,
        )

        assert "service:Shop_web" in outcome.updated
        assert await self_protected_rows(deployed.db) == []
