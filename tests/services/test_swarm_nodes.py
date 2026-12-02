"""Node role, label and removal changes, and the quorum arithmetic behind them."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import pytest

from app.auth.errors import PermissionDenied, ResourceNotFound, SelfProtected, ValidationFailed
from app.docker_engine.models import SwarmNode
from app.services.host_objects import MAX_LABEL_VALUE_CHARS
from app.services.swarm import NodeChangedSinceReview, NodeChangeRefused, NodeGone, NodeRefused
from app.services.swarm_assembly import build_swarm_services
from app.services.swarm_nodes import (
    fault_tolerance,
    labels_digest,
    parse_labels,
    plan_role,
    quorum,
    role_lines,
)
from tests.access_support import ADMIN, ENV_A, STANDARD
from tests.docker_engine.fake_engine import Reply, json_reply
from tests.docker_engine.swarm_engine import MANAGER, WORKER, SwarmEngine, plain_spec
from tests.object_support import rows_of
from tests.self_support import Held, home_identity, self_protected_rows
from tests.services.conftest import SwarmRig

THIRD = "n" + "0" * 23 + "3"
FOURTH = "n" + "0" * 23 + "4"
SECRET_VALUE = "label-value-never-recorded"
REACHABLE, UNREACHABLE = "reachable", "unreachable"
FLAGS = {"r": REACHABLE, "u": UNREACHABLE}


def pure_node(node_id: str, role: str, reachability: str = "", state: str = "ready") -> SwarmNode:
    document: dict[str, Any] = {
        "ID": node_id,
        "Version": {"Index": 1},
        "Spec": {"Role": role, "Availability": "active"},
        "Status": {"State": state},
    }
    if reachability:
        document["ManagerStatus"] = {"Reachability": reachability}
    return SwarmNode.model_validate(document)


def cluster(flags: str, workers: int = 0) -> list[SwarmNode]:
    managers = [pure_node(f"m{i}", "manager", FLAGS[flag]) for i, flag in enumerate(flags)]
    return managers + [pure_node(f"w{i}", "worker") for i in range(workers)]


@pytest.mark.parametrize(
    ("managers", "needed", "tolerated"),
    [(1, 1, 0), (2, 2, 0), (3, 2, 1), (4, 3, 1), (5, 3, 2), (6, 4, 2), (7, 4, 3)],
)
def test_quorum_and_fault_tolerance_follow_the_majority_rule(
    managers: int, needed: int, tolerated: int
) -> None:
    assert (quorum(managers), fault_tolerance(managers)) == (needed, tolerated)


@pytest.mark.parametrize(
    ("flags", "demote", "connected", "refusal", "reachable_after"),
    [
        ("r", "m0", "m9", "last_manager", 0),
        ("rrr", "m1", "m0", None, 2),
        ("rrr", "m0", "m0", "connected_manager", 2),
        ("rru", "m1", "m0", "quorum_lost", 1),
        ("rru", "m2", "m0", None, 2),
        ("rrruu", "m1", "m0", "quorum_lost", 2),
        ("rrrru", "m1", "m0", None, 3),
        ("rr", "m1", "m0", None, 1),
        ("ru", "m0", "m1", "quorum_lost", 0),
    ],
)
def test_a_demotion_is_refused_when_it_strands_the_swarm(
    flags: str, demote: str, connected: str, refusal: str | None, reachable_after: int
) -> None:
    plan = plan_role(cluster(flags), demote, "worker", connected)

    assert plan is not None
    assert (plan.refusal, plan.reachable_after) == (refusal, reachable_after)
    assert plan.managers_after == len(flags) - 1


@pytest.mark.parametrize(
    ("ready", "refusal", "reachable_after"), [(True, None, 3), (False, "node_not_ready", 2)]
)
def test_a_promotion_needs_a_ready_node_and_counts_it_reachable(
    ready: bool, refusal: str | None, reachable_after: int
) -> None:
    nodes = [*cluster("rr"), pure_node("w9", "worker", state="ready" if ready else "down")]

    plan = plan_role(nodes, "w9", "manager", "m0")

    assert plan is not None
    assert (plan.managers_after, plan.reachable_after, plan.refusal) == (
        3,
        reachable_after,
        refusal,
    )


def test_a_role_the_node_already_has_changes_nothing_and_a_missing_node_has_no_plan() -> None:
    nodes = cluster("rr", workers=1)

    same = plan_role(nodes, "w0", "worker", None)

    assert same is not None and same.refusal is None and same.managers_after == 2
    assert plan_role(nodes, "absent", "worker", None) is None


@pytest.mark.parametrize(
    ("flags", "node", "role", "expected"),
    [
        (
            "rrr",
            "m1",
            "worker",
            ("Managers: 3 now, 2 after. Reachable after: 2. Quorum after: 2. Quorum survives.",),
        ),
        (
            "r",
            "w0",
            "manager",
            (
                "Managers: 1 now, 2 after. Failures tolerated: 0 now, 0 after.",
                "An even number of managers tolerates no more failures than one fewer.",
            ),
        ),
        (
            "rr",
            "w0",
            "manager",
            ("Managers: 2 now, 3 after. Failures tolerated: 0 now, 1 after.",),
        ),
    ],
)
def test_the_confirmation_states_managers_quorum_and_failures_tolerated(
    flags: str, node: str, role: str, expected: tuple[str, ...]
) -> None:
    plan = plan_role(cluster(flags, workers=1), node, role, "m0")

    assert plan is not None
    assert role_lines(plan) == expected


def add_node(
    host: SwarmEngine,
    node_id: str,
    hostname: str,
    *,
    role: str = "worker",
    reachability: str = REACHABLE,
    state: str = "ready",
) -> None:
    node: dict[str, Any] = {
        "ID": node_id,
        "Version": {"Index": 20},
        "Spec": {"Labels": {}, "Role": role, "Availability": "active"},
        "Description": {"Hostname": hostname, "Engine": {"EngineVersion": "27.5.1"}},
        "Status": {"State": state, "Addr": "10.0.0.9"},
    }
    if role == "manager":
        node["ManagerStatus"] = {"Reachability": reachability, "Addr": "10.0.0.9:2377"}
    host.nodes[node_id] = node


def three_managers(host: SwarmEngine, reachability: str = REACHABLE) -> None:
    host.nodes[WORKER]["Spec"]["Role"] = "manager"
    host.nodes[WORKER]["ManagerStatus"] = {"Reachability": REACHABLE}
    add_node(host, THIRD, "third", role="manager", reachability=reachability)


@dataclass(slots=True)
class Removal:
    status: int | None = None
    moves_version: bool = False


def serve_removal(host: SwarmEngine, monkeypatch: pytest.MonkeyPatch) -> Removal:
    removal = Removal()
    original = host._nodes

    def nodes(method: str, parts: list[str], query: dict[str, str], body: bytes) -> Reply:
        if method != "DELETE" or len(parts) != 2:
            return original(method, parts, query, body)
        node = host.nodes.get(parts[1])
        if node is None:
            return json_reply({"message": "no node"}, 404)
        if removal.status is not None:
            if removal.moves_version:
                node["Version"]["Index"] += 1
            return json_reply({"message": "refused"}, removal.status)
        del host.nodes[parts[1]]
        return Reply(200, b"")

    monkeypatch.setattr(host, "_nodes", nodes)
    return removal


async def role_change(
    rig: SwarmRig, node_id: str, role: str, *, expected_role: str | None = None
) -> Any:
    node = rig.host.nodes[node_id]
    return await rig.sw.nodes.set_role(
        ADMIN,
        ENV_A,
        node_id,
        role=role,
        expected_version=node["Version"]["Index"],
        expected_role=expected_role or node["Spec"]["Role"],
    )


async def label_change(
    rig: SwarmRig, form: Mapping[str, str], *, node_id: str = WORKER, digest: str | None = None
) -> Any:
    node = rig.host.nodes[node_id]
    return await rig.sw.nodes.set_labels(
        ADMIN,
        ENV_A,
        node_id,
        form=form,
        expected_version=node["Version"]["Index"],
        expected_labels=digest or labels_digest(node["Spec"]["Labels"]),
    )


def label_form(**labels: str) -> dict[str, str]:
    form: dict[str, str] = {}
    for index, (key, value) in enumerate(labels.items()):
        form[f"label-{index}-key"] = key.replace("__", ".")
        form[f"label-{index}-value"] = value
    return form


async def last_reason(rig: SwarmRig, action: str) -> str:
    return str((await rows_of(rig.db, action))[-1]["detail"]["reason"])


@pytest.mark.parametrize("operation", ["role", "labels", "remove"])
async def test_a_standard_user_cannot_change_a_node_and_no_engine_write_happens(
    swarm: SwarmRig, operation: str
) -> None:
    nodes = swarm.sw.nodes
    calls = {
        "role": nodes.set_role(
            STANDARD, ENV_A, WORKER, role="manager", expected_version=1, expected_role="worker"
        ),
        "labels": nodes.set_labels(
            STANDARD, ENV_A, WORKER, form={}, expected_version=1, expected_labels=""
        ),
        "remove": nodes.remove(
            STANDARD, ENV_A, WORKER, expected_version=1, expected_hostname="wrk"
        ),
    }
    for name, call in calls.items():
        if name != operation:
            call.close()

    with pytest.raises(PermissionDenied):
        await calls[operation]

    assert swarm.host.mutating() == []


async def test_a_node_id_that_is_not_an_id_is_not_found_before_any_administrator_check(
    swarm: SwarmRig,
) -> None:
    with pytest.raises(ResourceNotFound):
        await swarm.sw.nodes.set_role(
            ADMIN, ENV_A, "wrk", role="manager", expected_version=1, expected_role="worker"
        )
    with pytest.raises(ResourceNotFound):
        await swarm.sw.queries.role_impact(ADMIN, ENV_A, "../x", "manager")


@pytest.mark.parametrize(
    ("setup", "node_id", "reason"),
    [
        ("single", MANAGER, "last_manager"),
        ("three", MANAGER, "connected_manager"),
        ("lost", WORKER, "quorum_lost"),
    ],
)
async def test_a_demotion_that_would_strand_the_swarm_is_refused_before_any_engine_write(
    swarm: SwarmRig, setup: str, node_id: str, reason: str
) -> None:
    if setup != "single":
        three_managers(swarm.host, UNREACHABLE if setup == "lost" else REACHABLE)

    with pytest.raises(NodeChangeRefused) as refused:
        await role_change(swarm, node_id, "worker")

    assert refused.value.reason == reason
    assert await last_reason(swarm, "node_role_changed") == reason
    assert swarm.host.mutating() == []
    impact = await swarm.sw.queries.role_impact(ADMIN, ENV_A, node_id, "worker")
    assert impact.refusal == reason and impact.refusal_text


async def test_demoting_a_manager_changes_only_the_role_and_records_the_quorum_arithmetic(
    swarm: SwarmRig,
) -> None:
    three_managers(swarm.host)
    swarm.host.nodes[WORKER]["Spec"]["Name"] = "kept"
    before = json.loads(json.dumps(swarm.host.nodes[WORKER]["Spec"]))
    impact = await swarm.sw.queries.role_impact(ADMIN, ENV_A, WORKER, "worker")
    swarm.fresh()

    changed = await role_change(swarm, WORKER, "worker")

    [row] = await rows_of(swarm.db, "node_role_changed")
    assert impact.refusal is None and impact.version == 5 + 1
    assert impact.lines == (
        "Managers: 3 now, 2 after. Reachable after: 2. Quorum after: 2. Quorum survives.",
    )
    assert swarm.host.nodes[WORKER]["Spec"] == {**before, "Role": "worker"}
    assert (changed.role_before, changed.role_after, changed.unchanged) == (
        "manager",
        "worker",
        False,
    )
    assert (row["target_type"], row["target_id"], row["result"]) == ("node", WORKER, "success")
    assert row["detail"] == {
        "hostname": "wrk",
        "role_before": "manager",
        "role_after": "worker",
        "managers_before": 3,
        "managers_after": 2,
        "reachable_before": 3,
        "reachable_after": 2,
        "quorum_after": 2,
        "fault_tolerance_before": 1,
        "fault_tolerance_after": 0,
    }


async def test_promoting_needs_a_ready_node_and_a_ready_one_becomes_a_manager(
    swarm: SwarmRig,
) -> None:
    swarm.host.nodes[WORKER]["Status"]["State"] = "down"

    with pytest.raises(NodeChangeRefused) as refused:
        await role_change(swarm, WORKER, "manager")
    swarm.host.nodes[WORKER]["Status"]["State"] = "ready"
    impact = await swarm.sw.queries.role_impact(ADMIN, ENV_A, WORKER, "manager")
    swarm.fresh()
    await role_change(swarm, WORKER, "manager")

    assert refused.value.reason == "node_not_ready"
    assert impact.lines[-1].startswith("An even number of managers")
    assert swarm.host.nodes[WORKER]["Spec"]["Role"] == "manager"
    assert (await rows_of(swarm.db, "node_role_changed"))[-1]["detail"]["managers_after"] == 2


async def test_a_role_the_node_already_has_sends_nothing_and_a_stale_review_is_refused(
    swarm: SwarmRig,
) -> None:
    same = await role_change(swarm, WORKER, "worker")
    with pytest.raises(NodeChangedSinceReview):
        await role_change(swarm, WORKER, "manager", expected_role="manager")
    with pytest.raises(ValidationFailed) as invalid:
        await role_change(swarm, WORKER, "observer")

    assert same.unchanged and swarm.host.mutating() == []
    assert "role" in invalid.value.fields
    assert {r["result"] for r in await rows_of(swarm.db, "node_role_changed")} == {"failure"}


async def test_a_500_on_a_role_update_is_decided_by_re_reading_the_node(
    swarm: SwarmRig,
) -> None:
    swarm.host.stale_next = True

    with pytest.raises(NodeRefused):
        await role_change(swarm, WORKER, "manager")
    swarm.host.stale_next = True
    swarm.host.stale_moves_version = True
    with pytest.raises(NodeChangedSinceReview):
        await role_change(swarm, WORKER, "manager")

    assert await last_reason(swarm, "node_role_changed") == "changed_since_review"


def pinned_to_zone() -> dict[str, Any]:
    spec = plain_spec("pinned")
    spec["TaskTemplate"]["Placement"] = {"Constraints": ["node.labels.zone==a"]}
    return spec


async def test_labels_are_replaced_in_the_raw_spec_and_the_row_holds_counts_and_keys_only(
    swarm: SwarmRig,
) -> None:
    swarm.host.nodes[WORKER]["Spec"]["Labels"] = {"zone": "a", "tier": "web", "old": "x"}
    swarm.host.nodes[WORKER]["Spec"]["Name"] = "kept"
    swarm.host.add_service(pinned_to_zone())
    form = label_form(zone="b", tier="web", fresh=SECRET_VALUE)
    impact = await swarm.sw.queries.labels_impact(ADMIN, ENV_A, WORKER, form)
    swarm.fresh()

    changed = await label_change(swarm, form, digest=impact.digest)

    [row] = await rows_of(swarm.db, "node_labels_changed")
    spec = swarm.host.nodes[WORKER]["Spec"]
    assert [(c.key, c.before, c.after) for c in impact.changes] == [
        ("fresh", None, SECRET_VALUE),
        ("old", "x", None),
        ("zone", "a", "b"),
    ]
    assert impact.services == ("pinned",) and "Swarm reschedules" in impact.lines[-1]
    assert spec == {
        "Labels": {"zone": "b", "tier": "web", "fresh": SECRET_VALUE},
        "Role": "worker",
        "Availability": "active",
        "Name": "kept",
    }
    assert (changed.added, changed.changed, changed.removed) == (1, 1, 1)
    assert row["detail"] == {
        "hostname": "wrk",
        "labels_before": 3,
        "labels_after": 3,
        "labels_added": 1,
        "labels_changed": 1,
        "labels_removed": 1,
        "keys": "fresh,old,zone",
        "services_affected": 1,
    }
    assert SECRET_VALUE not in json.dumps(row)


@pytest.mark.parametrize(
    ("form", "reason"),
    [
        (label_form(com__docker__stack__namespace="x"), "invalid"),
        ({"label-0-key": "", "label-0-value": "v"}, "invalid"),
    ],
)
async def test_a_reserved_or_keyless_label_is_invalid_before_the_node_is_read(
    swarm: SwarmRig, form: dict[str, str], reason: str
) -> None:
    with pytest.raises(ValidationFailed):
        await label_change(swarm, form)

    assert await last_reason(swarm, "node_labels_changed") == reason
    assert swarm.host.mutating() == []


async def test_labels_that_changed_since_the_review_or_are_too_large_to_show_are_refused(
    swarm: SwarmRig,
) -> None:
    stale = labels_digest({})
    swarm.host.nodes[WORKER]["Spec"]["Labels"] = {"zone": "a"}
    with pytest.raises(NodeChangedSinceReview):
        await label_change(swarm, label_form(zone="b"), digest=stale)
    swarm.host.nodes[WORKER]["Spec"]["Labels"] = {"big": "x" * 5000}

    with pytest.raises(NodeChangeRefused) as refused:
        await label_change(swarm, label_form(zone="b"))
    impact = await swarm.sw.queries.labels_impact(ADMIN, ENV_A, WORKER, label_form(zone="b"))

    assert refused.value.reason == "labels_truncated"
    assert impact.refusal == "labels_truncated"
    assert swarm.host.mutating() == []


def test_a_label_value_at_the_cap_is_accepted() -> None:
    value = "v" * MAX_LABEL_VALUE_CHARS

    assert parse_labels(label_form(zone=value)) == {"zone": value}


def test_a_label_value_over_the_cap_is_refused_with_a_message_for_its_field() -> None:
    with pytest.raises(ValidationFailed) as raised:
        parse_labels(label_form(zone="v" * (MAX_LABEL_VALUE_CHARS + 1)))

    assert set(raised.value.fields) == {"label-0-value"}


async def test_submitting_the_labels_a_node_already_has_sends_nothing(swarm: SwarmRig) -> None:
    swarm.host.nodes[WORKER]["Spec"]["Labels"] = {"zone": "a"}

    changed = await label_change(swarm, label_form(zone="a"))

    assert changed.unchanged and swarm.host.mutating() == []
    assert await rows_of(swarm.db, "node_labels_changed") == []


@pytest.mark.parametrize(
    ("setup", "reason"),
    [("manager", "node_is_manager"), ("ready", "node_not_down")],
)
async def test_only_a_down_worker_can_be_removed(
    swarm: SwarmRig, monkeypatch: pytest.MonkeyPatch, setup: str, reason: str
) -> None:
    serve_removal(swarm.host, monkeypatch)
    node_id = MANAGER if setup == "manager" else WORKER

    with pytest.raises(NodeChangeRefused) as refused:
        await swarm.sw.nodes.remove(
            ADMIN,
            ENV_A,
            node_id,
            expected_version=swarm.host.nodes[node_id]["Version"]["Index"],
            expected_hostname="mgr" if setup == "manager" else "wrk",
        )
    impact = await swarm.sw.queries.remove_node_impact(ADMIN, ENV_A, node_id)

    assert refused.value.reason == reason and impact.refusal == reason
    assert await last_reason(swarm, "node_removed") == reason
    assert swarm.host.mutating() == []


async def test_removing_a_down_worker_sends_one_delete_without_force_and_records_the_node(
    swarm: SwarmRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve_removal(swarm.host, monkeypatch)
    swarm.host.nodes[WORKER]["Status"]["State"] = "down"
    swarm.host.add_service(plain_spec("web", replicas=2))
    impact = await swarm.sw.queries.remove_node_impact(ADMIN, ENV_A, WORKER)
    swarm.fresh()

    removed = await swarm.sw.nodes.remove(
        ADMIN, ENV_A, WORKER, expected_version=impact.version, expected_hostname=impact.hostname
    )

    [row] = await rows_of(swarm.db, "node_removed")
    [call] = swarm.host.calls("DELETE")
    assert impact.refusal is None
    assert impact.lines[0].startswith(
        f"Removes wrk ({WORKER[:12]}) from the swarm. Its status is down."
    )
    assert impact.lines[0].endswith("Tasks Docker still lists on it: 1.")
    assert (call.path, dict(call.query)) == (f"/nodes/{WORKER}", {})
    assert WORKER not in swarm.host.nodes and removed.hostname == "wrk"
    assert row["detail"] == {
        "hostname": "wrk",
        "role": "worker",
        "state": "down",
        "availability": "active",
        "tasks": 1,
    }


async def test_removal_of_a_node_that_moved_or_vanished_is_refused_with_its_reason(
    swarm: SwarmRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    removal = serve_removal(swarm.host, monkeypatch)
    swarm.host.nodes[WORKER]["Status"]["State"] = "down"
    version = swarm.host.nodes[WORKER]["Version"]["Index"]

    with pytest.raises(NodeChangedSinceReview):
        await swarm.sw.nodes.remove(
            ADMIN, ENV_A, WORKER, expected_version=version, expected_hostname="renamed"
        )
    removal.status = 500
    with pytest.raises(NodeRefused):
        await swarm.sw.nodes.remove(
            ADMIN, ENV_A, WORKER, expected_version=version, expected_hostname="wrk"
        )
    removal.moves_version = True
    with pytest.raises(NodeChangedSinceReview):
        await swarm.sw.nodes.remove(
            ADMIN, ENV_A, WORKER, expected_version=version, expected_hostname="wrk"
        )
    removal.status = 404
    removal.moves_version = False
    with pytest.raises(NodeGone):
        await swarm.sw.nodes.remove(
            ADMIN,
            ENV_A,
            WORKER,
            expected_version=swarm.host.nodes[WORKER]["Version"]["Index"],
            expected_hostname="wrk",
        )

    reasons = [r["detail"]["reason"] for r in await rows_of(swarm.db, "node_removed")]
    assert reasons == [
        "changed_since_review",
        "engine_rejected",
        "changed_since_review",
        "node_gone",
    ]
    assert WORKER in swarm.host.nodes


async def test_the_node_that_runs_dockmin_is_never_removed(
    swarm: SwarmRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve_removal(swarm.host, monkeypatch)
    swarm.host.nodes[WORKER]["Status"]["State"] = "down"
    held = Held(home_identity(swarm_node=WORKER))
    guarded = build_swarm_services(
        swarm.db,
        swarm.database,
        swarm.runtime,
        swarm.engine.as_runtime(),
        swarm.registry.registries,
        swarm.access,
        swarm.inspector,
        swarm.recorder,
        self_identity=held,
    )

    with pytest.raises(SelfProtected):
        await guarded.nodes.remove(
            ADMIN, ENV_A, WORKER, expected_version=7, expected_hostname="wrk"
        )

    [row] = await self_protected_rows(swarm.db)
    assert row["action"] == "node_removed" and row["target_id"] == WORKER
    assert swarm.host.mutating() == [] and len(swarm.engine.locks) == 0
