"""Tests for app/docker_engine/documents.py."""

from typing import Any

import pytest

from app.docker_engine.documents import (
    HostConfigView,
    ServiceSpecView,
    TaskTemplateView,
    entries_of,
)

WRONG_TYPE = 3.5
CONTAINER = {
    "Image": "busybox:1",
    "Labels": {"a": "b"},
    "Env": ["A=b"],
    "Mounts": [{"Target": "/a"}],
    "Configs": [{"ConfigID": "c"}],
    "Secrets": [{"SecretID": "s"}],
}
SPEC: dict[str, Any] = {
    "Labels": {"l": "m"},
    "Mode": {"Global": {}},
    "UpdateConfig": {"Order": "start-first"},
    "EndpointSpec": {"Mode": "vip", "Ports": [{"TargetPort": 80}]},
    "TaskTemplate": {
        "ContainerSpec": CONTAINER,
        "Resources": {"Limits": {"Pids": 1}, "Reservations": {"NanoCPUs": 2}},
        "RestartPolicy": {"Condition": "any"},
        "Placement": {
            "Constraints": ["node.role==manager", WRONG_TYPE],
            "Preferences": [{"Spread": {"SpreadDescriptor": "node.id"}}, WRONG_TYPE],
        },
        "Networks": [{"Target": "n"}],
        "ForceUpdate": 4,
    },
}


def contents(spec: ServiceSpecView) -> list[Any]:
    task, container = spec.task, spec.task.container
    return [
        *(spec.labels, spec.mode, spec.update_config, spec.endpoint, spec.ports),
        *(task.limits, task.reservations, task.restart_policy, task.placement),
        *(task.constraints, task.spread_descriptors, task.networks, task.force_update),
        *(container.image, container.labels, container.env),
        *(container.mounts, container.configs, container.secrets),
    ]


def test_every_part_of_a_service_specification_is_read_from_its_own_key() -> None:
    task = SPEC["TaskTemplate"]

    assert contents(ServiceSpecView(SPEC)) == [
        *(SPEC["Labels"], SPEC["Mode"], SPEC["UpdateConfig"], SPEC["EndpointSpec"]),
        SPEC["EndpointSpec"]["Ports"],
        *(task["Resources"]["Limits"], task["Resources"]["Reservations"]),
        *(task["RestartPolicy"], task["Placement"]),
        *(("node.role==manager",), ("node.id", None), task["Networks"], 4),
        *CONTAINER.values(),
    ]


@pytest.mark.parametrize("value", [None, WRONG_TYPE, "text"], ids=["null", "number", "text"])
def test_a_part_of_the_wrong_type_reads_as_empty_at_every_level(value: Any) -> None:
    top = ServiceSpecView(dict.fromkeys(SPEC, value))
    task = ServiceSpecView({"TaskTemplate": dict.fromkeys(SPEC["TaskTemplate"], value)})

    assert not any(contents(top))
    assert not any(contents(task))


@pytest.mark.parametrize("value", [None, True, "4", -1, 1.0])
def test_a_force_update_counter_that_is_not_a_count_reads_as_zero(value: Any) -> None:
    assert TaskTemplateView({"ForceUpdate": value}).force_update == 0


def test_a_host_config_reads_its_parts_and_an_unreadable_one_as_empty() -> None:
    host = HostConfigView({"NetworkMode": "host", "Binds": ["a:/b"], "Mounts": [{}]})
    broken = HostConfigView({"NetworkMode": WRONG_TYPE, "Binds": "a:/b", "Mounts": None})

    assert (host.network_mode, host.binds, host.mounts) == ("host", ["a:/b"], [{}])
    assert (broken.network_mode, broken.binds, broken.mounts) == ("", (), ())


def test_the_entries_of_a_list_leave_out_what_is_not_a_mapping() -> None:
    assert entries_of([{"a": 1}, "x", None]) == [{"a": 1}]


def test_a_view_does_not_show_the_document_in_its_text() -> None:
    assert "A=b" not in repr(ServiceSpecView(SPEC).task.container)
