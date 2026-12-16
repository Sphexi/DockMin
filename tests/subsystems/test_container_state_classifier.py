"""Container event classification: requested versus unrequested exits and health transitions."""

from typing import Any

import pytest

from app.docker_engine.models import EngineEvent
from app.subsystems.container_state_classifier import (
    EXITED_ACTION,
    HEALTH_RECOVERED_ACTION,
    KILL_MEMORY_SECONDS,
    MAX_KILLS,
    MAX_UNHEALTHY,
    NAME_LIMIT,
    OOM_MEMORY_SECONDS,
    REFERENCE_LIMIT,
    UNHEALTHY_ACTION,
    ContainerStateClassifier,
    HostChange,
)


def ident(number: int) -> str:
    return format(number, "064x")


CID = ident(1)
OTHER = ident(2)
SERVICE = "abc123"
SERVICE_LABEL = "com.docker.swarm.service.id"


class Ticker:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now


def ev(
    action: str,
    cid: str = CID,
    type_: str = "container",
    **attributes: str,
) -> EngineEvent:
    return EngineEvent.model_validate(
        {
            "Type": type_,
            "Action": action,
            "Actor": {"ID": cid, "Attributes": attributes},
        }
    )


def timed(action: str, time_nano: int, **attributes: str) -> EngineEvent:
    return ev(action, **attributes).model_copy(update={"time_nano": time_nano})


def die(code: str = "3", cid: str = CID, **attributes: Any) -> EngineEvent:
    return ev("die", cid, exitCode=code, **attributes)


def run(events: list[EngineEvent]) -> list[HostChange | None]:
    classifier = ContainerStateClassifier(Ticker())
    return [classifier.classify(each) for each in events]


def actions(events: list[EngineEvent]) -> list[str | None]:
    return [None if each is None else each.action for each in run(events)]


UNHEALTHY_EVENT = "health_status: unhealthy"
HEALTHY_EVENT = "health_status: healthy"


@pytest.mark.parametrize(
    ("events", "expected"),
    [
        ([die("3")], [EXITED_ACTION]),
        ([ev("kill"), die("137")], [None, None]),
        ([ev("kill"), die("0"), die("3")], [None, None, EXITED_ACTION]),
        ([die("0")], [None]),
        ([ev("oom"), die("137")], [None, EXITED_ACTION]),
        ([ev("oom"), ev("kill"), die("137")], [None, None, None]),
        ([die("not-a-number")], [None]),
        ([die("-1")], [None]),
        ([ev("start"), ev("exec_start: sh"), ev("stop"), ev("restart")], [None] * 4),
        ([ev("die", exitCode="3", type_="network")], [None]),
        ([ev("die", cid="", exitCode="3")], [None]),
        ([die("3", cid="a" * 65)], [None]),
        ([die("3", cid="A" * 64)], [None]),
        ([die("3", cid=CID[:-1] + "\x00")], [None]),
        ([die("3", cid=CID + "\n")], [None]),
        ([die("3" * 4000)], [None]),
        ([ev(UNHEALTHY_EVENT)], [UNHEALTHY_ACTION]),
        ([ev("health_status: starting")], [None]),
        ([ev(HEALTHY_EVENT)], [None]),
        (
            [ev(UNHEALTHY_EVENT), ev(HEALTHY_EVENT), ev(HEALTHY_EVENT)],
            [UNHEALTHY_ACTION, HEALTH_RECOVERED_ACTION, None],
        ),
        ([ev(UNHEALTHY_EVENT), ev("destroy"), ev(HEALTHY_EVENT)], [UNHEALTHY_ACTION, None, None]),
        (
            [ev(UNHEALTHY_EVENT), die("1"), ev(HEALTHY_EVENT)],
            [UNHEALTHY_ACTION, EXITED_ACTION, None],
        ),
        (
            [ev(UNHEALTHY_EVENT), die("0"), ev(HEALTHY_EVENT)],
            [UNHEALTHY_ACTION, None, HEALTH_RECOVERED_ACTION],
        ),
        ([ev(UNHEALTHY_EVENT, OTHER), ev(HEALTHY_EVENT)], [UNHEALTHY_ACTION, None]),
    ],
)
def test_event_sequence_yields_expected_actions(
    events: list[EngineEvent], expected: list[str | None]
) -> None:
    assert actions(events) == expected


def test_oom_then_die_marks_oom_killed_with_exit_code() -> None:
    change = run([ev("oom"), die("137")])[1]

    assert change is not None
    assert change.detail == {"exit_code": 137, "oom_killed": True}


def test_oom_then_die_with_unusable_code_is_recorded_without_exit_code() -> None:
    change = run([ev("oom"), die("")])[1]

    assert change is not None
    assert change.detail == {"oom_killed": True}


def test_plain_exit_detail_has_no_oom_key_and_cuts_strings() -> None:
    long_name = "n" * (NAME_LIMIT + 5)
    long_image = "i" * (REFERENCE_LIMIT + 5)

    change = run([die("2", name=long_name, image=long_image, **{SERVICE_LABEL: SERVICE})])[0]

    assert change is not None
    assert change.detail == {
        "exit_code": 2,
        "name": long_name[:NAME_LIMIT],
        "reference": long_image[:REFERENCE_LIMIT],
    }
    assert change.container_id == CID
    assert change.service_key == SERVICE


def test_exit_code_above_255_is_recorded_without_exit_code_key() -> None:
    change = run([die("999")])[0]

    assert change is not None
    assert "exit_code" not in change.detail


def test_engine_time_is_carried_only_when_usable() -> None:
    with_time = run([timed(UNHEALTHY_EVENT, 42, name="web")])[0]
    without = run([ev(UNHEALTHY_EVENT, name="web")])[0]

    assert with_time is not None and with_time.detail == {"name": "web", "engine_time_nano": 42}
    assert without is not None and without.detail == {"name": "web"}


@pytest.mark.parametrize("label", ["", "has space", "x" * 65, "a/b"])
def test_invalid_service_id_gives_no_service_key(label: str) -> None:
    change = run([ev(UNHEALTHY_EVENT, **{SERVICE_LABEL: label})])[0]

    assert change is not None
    assert change.service_key is None
    assert "service" not in " ".join(change.detail)


@pytest.mark.parametrize(
    ("memory", "gap", "expected"),
    [
        (KILL_MEMORY_SECONDS, KILL_MEMORY_SECONDS, None),
        (KILL_MEMORY_SECONDS, KILL_MEMORY_SECONDS + 1, EXITED_ACTION),
    ],
)
def test_kill_memory_expires_after_fifteen_minutes(
    memory: float, gap: float, expected: str | None
) -> None:
    clock = Ticker()
    classifier = ContainerStateClassifier(clock)
    classifier.classify(ev("kill"))

    clock.now += gap
    change = classifier.classify(die("1"))

    assert (None if change is None else change.action) == expected


def test_oom_memory_expires_after_sixty_seconds() -> None:
    clock = Ticker()
    classifier = ContainerStateClassifier(clock)
    classifier.classify(ev("oom"))

    clock.now += OOM_MEMORY_SECONDS + 1
    change = classifier.classify(die("137"))

    assert change is not None
    assert "oom_killed" not in change.detail


def test_kill_map_evicts_oldest_beyond_capacity() -> None:
    classifier = ContainerStateClassifier(Ticker())
    for index in range(MAX_KILLS + 1):
        classifier.classify(ev("kill", ident(index)))

    evicted = classifier.classify(die("1", ident(0)))
    kept = classifier.classify(die("1", ident(MAX_KILLS)))

    assert evicted is not None
    assert kept is None


def test_unhealthy_map_evicts_oldest_and_recovers_the_rest() -> None:
    classifier = ContainerStateClassifier(Ticker())
    for index in range(MAX_UNHEALTHY + 1):
        classifier.classify(ev(UNHEALTHY_EVENT, ident(index)))

    evicted = classifier.classify(ev(HEALTHY_EVENT, ident(0)))
    kept = classifier.classify(ev(HEALTHY_EVENT, ident(MAX_UNHEALTHY)))

    assert evicted is None
    assert kept is not None and kept.action == HEALTH_RECOVERED_ACTION


def test_a_recovery_after_missed_events_does_not_say_what_fixed_it() -> None:
    classifier = ContainerStateClassifier(lambda: 0.0)
    classifier.classify(ev(UNHEALTHY_EVENT))
    classifier.interrupted()

    recovered = classifier.classify(ev(HEALTHY_EVENT))

    assert recovered is not None and "recovered_by" not in recovered.detail
