"""Changes the host made although the connection was lost before it answered."""

from typing import Any

import pytest

from app.docker_engine.errors import EnvironmentUnreachable, RequestOutcomeUnknown
from app.services.object_inspector import EnvironmentUnavailable, change_unavailable_from
from tests.access_support import ADMIN, ENV_A, container_id
from tests.docker_engine.container_engine import ContainerEngine, created_id
from tests.docker_engine.fake_engine import Lost
from tests.environment_support import activity_rows
from tests.provisioning_support import IMAGE, create_form
from tests.services.conftest import ContainerRig

TARGET = container_id(0xF1)
MAY_HAVE_HAPPENED = "The action may still complete."


@pytest.mark.parametrize(
    ("verb", "method", "path", "state", "arguments"),
    [
        ("stop", "POST", f"/containers/{TARGET}/stop", "running", {}),
        ("start", "POST", f"/containers/{TARGET}/start", "exited", {}),
        ("remove", "DELETE", f"/containers/{TARGET}", "exited", {"expected_name": "web"}),
    ],
)
async def test_an_action_whose_answer_was_lost_is_not_said_to_have_done_nothing(
    rig: ContainerRig,
    host: ContainerEngine,
    verb: str,
    method: str,
    path: str,
    state: str,
    arguments: dict[str, Any],
) -> None:
    host.add(TARGET, "web", state=state)
    host.route(method, path, Lost())

    with pytest.raises(EnvironmentUnavailable) as lost:
        await getattr(rig.services.actions, verb)(ADMIN, ENV_A, TARGET, **arguments)

    assert lost.value.kind == "outcome_unknown"
    assert MAY_HAVE_HAPPENED in str(lost.value)
    [row] = await activity_rows(rig.db)
    assert (row["result"], row["detail"]["reason"]) == ("failure", "outcome_unknown")


@pytest.mark.parametrize(("applied", "started"), [(True, True), (False, False)])
async def test_a_created_container_whose_start_got_no_answer_is_reported_as_it_is(
    rig: ContainerRig, host: ContainerEngine, applied: bool, started: bool
) -> None:
    host.add_image(IMAGE)
    host.route("POST", f"/containers/{created_id(1)}/start", Lost(applied))

    outcome = await rig.services.creation.create(ADMIN, ENV_A, create_form(name="web"))

    assert (outcome.started, outcome.start_failed) == (started, not started)


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        (RequestOutcomeUnknown(ENV_A, "lost"), "outcome_unknown"),
        (EnvironmentUnreachable(ENV_A, "refused"), "unreachable"),
    ],
)
def test_the_failure_of_a_change_keeps_whether_it_was_sent(
    error: EnvironmentUnreachable, kind: str
) -> None:
    assert change_unavailable_from(error).kind == kind
