"""Job services on the service detail and force update confirmation."""

from typing import Any

import pytest

from tests.access_support import ADMIN, ENV_A
from tests.docker_engine.swarm_engine import plain_spec
from tests.services.conftest import SwarmRig

TOTAL_COMPLETIONS = 3
COMPLETED = 2
GLOBAL_JOB_NODES = 2


def job_spec(name: str, mode: dict[str, Any]) -> dict[str, Any]:
    return {**plain_spec(name), "Mode": mode}


def add_job(rig: SwarmRig, name: str = "migrate") -> str:
    spec = job_spec(
        name,
        {
            "ReplicatedJob": {
                "MaxConcurrent": TOTAL_COMPLETIONS,
                "TotalCompletions": TOTAL_COMPLETIONS,
            }
        },
    )
    return rig.host.add_service(spec)


async def test_a_replicated_job_detail_reports_completed_and_desired_task_counts(
    swarm: SwarmRig,
) -> None:
    service_id = add_job(swarm)
    for _ in range(COMPLETED):
        task_id = swarm.host._add_task(service_id, None, "n1")
        swarm.host.complete_task(task_id)

    detail = await swarm.sw.services.detail(ADMIN, ENV_A, service_id)

    assert (detail.mode, detail.completed, detail.desired) == ("job", COMPLETED, TOTAL_COMPLETIONS)


async def test_a_global_job_desires_one_task_per_active_node(swarm: SwarmRig) -> None:
    service_id = swarm.host.add_service(job_spec("sweep", {"GlobalJob": {}}))

    detail = await swarm.sw.services.detail(ADMIN, ENV_A, service_id)

    assert (detail.mode, detail.completed) == ("job", 0)
    assert detail.desired == sum(
        1 for n in swarm.host.nodes.values() if n["Spec"]["Availability"] == "active"
    )


async def test_a_non_job_detail_has_no_completed_count(swarm: SwarmRig) -> None:
    service_id = swarm.host.add_service(plain_spec("web"))

    detail = await swarm.sw.services.detail(ADMIN, ENV_A, service_id)

    assert detail.completed is None


@pytest.mark.parametrize(
    ("spec", "is_job"),
    [
        (job_spec("migrate", {"ReplicatedJob": {"TotalCompletions": 1}}), True),
        (job_spec("sweep", {"GlobalJob": {}}), True),
        (plain_spec("web"), False),
    ],
)
async def test_force_impact_marks_only_job_services(
    swarm: SwarmRig, spec: dict[str, Any], is_job: bool
) -> None:
    service_id = swarm.host.add_service(spec)

    impact = await swarm.sw.services.force_impact(ADMIN, ENV_A, service_id)

    assert impact.is_job is is_job
