"""What a container inspect contributes to a health or exit event."""

from typing import Any

import pytest

from app.docker_engine.models import HEALTH_OUTPUT_CHARS, ContainerInspect
from app.logging import DEFAULT_SCRUBBER, REDACTED
from app.services.container_evidence import (
    EVIDENCE_OUTPUT_CHARS,
    check_output,
    engine_moment,
    exit_evidence,
    health_command,
    health_evidence,
)

SECRET = "hunter2-correct-horse"
FIRST_END = "2026-01-01T00:00:10.500000100Z"
AT_FIRST_END = 1_767_225_610_500_000_900
NO_RESULT = {"health_unavailable": "no_result"}


def check(exit_code: int, output: str, start: str, end: str) -> dict[str, Any]:
    return {"ExitCode": exit_code, "Output": output, "Start": start, "End": end}


FIRST = check(1, "curl: (28) timed out\n", "2026-01-01T00:00:00.500000000Z", FIRST_END)
LATER = check(2, "later", "2026-01-01T00:00:20Z", "2026-01-01T00:00:21Z")
PASSED = check(0, "fine", "2026-01-01T00:00:30Z", "2026-01-01T00:00:31Z")


def inspected(
    log: list[dict[str, Any]] | None = None,
    *,
    status: str = "unhealthy",
    streak: int = 3,
    config: dict[str, Any] | None = None,
    **state: Any,
) -> ContainerInspect:
    health = (
        {} if log is None else {"Health": {"Status": status, "FailingStreak": streak, "Log": log}}
    )
    return ContainerInspect.model_validate(
        {
            "Id": "a" * 64,
            "Name": "/web",
            "Created": "2026-01-01T00:00:00Z",
            "Image": "sha256:aaa",
            "RestartCount": 4,
            "State": {"Status": "running", "Running": True, **health, **state},
            "Config": config or {},
        }
    )


def test_the_newest_failed_check_is_reported_with_its_output_time_and_duration() -> None:
    assert health_evidence(inspected([FIRST])) == {
        "health_exit_code": 1,
        "health_output": "curl: (28) timed out",
        "health_checked_at": "2026-01-01T00:00:10Z",
        "health_duration_ms": 10_000,
        "failing_streak": 3,
    }


def test_a_late_read_reports_the_check_that_caused_the_event_not_a_later_one() -> None:
    evidence = health_evidence(inspected([FIRST, LATER], streak=4), at=engine_moment(AT_FIRST_END))

    assert (evidence["health_exit_code"], evidence["failing_streak"]) == (1, 3)


def test_after_a_recovery_the_failed_check_is_still_found_without_a_streak() -> None:
    evidence = health_evidence(inspected([FIRST, PASSED], status="healthy", streak=0))

    assert evidence["health_exit_code"] == 1
    assert "failing_streak" not in evidence


@pytest.mark.parametrize("log", [None, [], [PASSED]])
def test_a_container_without_a_failed_check_says_there_is_no_result(
    log: list[dict[str, Any]] | None,
) -> None:
    assert health_evidence(inspected(log)) == NO_RESULT


def test_output_is_cut_from_the_end_and_loses_control_characters() -> None:
    output = "x" * EVIDENCE_OUTPUT_CHARS + " the\x1b[31m error‮ at\r\nthe end\n"

    cut = check_output(output, EVIDENCE_OUTPUT_CHARS)

    assert len(cut) == EVIDENCE_OUTPUT_CHARS
    assert cut.endswith("x the[31m error at\nthe end")


def test_a_secret_across_either_cut_is_never_kept_in_part() -> None:
    tail = " " + "y" * (EVIDENCE_OUTPUT_CHARS - 5)
    at_read_limit = "z " * ((HEALTH_OUTPUT_CHARS - 10) // 2) + SECRET[:10]

    with DEFAULT_SCRUBBER.scoped_secret(SECRET):
        kept = check_output(SECRET + tail, EVIDENCE_OUTPUT_CHARS)
        read_cut = check_output(at_read_limit, EVIDENCE_OUTPUT_CHARS)

    assert SECRET[-4:] not in kept
    assert SECRET[:4] not in read_cut


def test_a_secret_cut_by_the_engines_byte_limit_is_never_kept_in_part() -> None:
    sent = "é" * 2000 + f" {SECRET[:10]}" + "." * 90

    with DEFAULT_SCRUBBER.scoped_secret(SECRET):
        kept = check_output(sent, EVIDENCE_OUTPUT_CHARS)

    assert SECRET[:4] not in kept


@pytest.mark.parametrize(
    ("test", "expected"),
    [
        (["CMD-SHELL", "curl -f\n http://x || exit 1"], "curl -f http://x || exit 1"),
        (["CMD", "probe", "--token", SECRET], f"probe --token {REDACTED}"),
        (["NONE"], "NONE"),
        ([], None),
        ("curl", None),
    ],
)
def test_the_check_command_is_one_scrubbed_line(test: Any, expected: str | None) -> None:
    with DEFAULT_SCRUBBER.scoped_secret(SECRET):
        shown = health_command(inspected(config={"Healthcheck": {"Test": test}}))

    assert shown == expected


def test_an_exit_reports_its_run_time_restart_count_and_start_error() -> None:
    evidence = exit_evidence(
        inspected(StartedAt="2026-01-01T00:00:00Z", Error="exec:\n not found"),
        at=engine_moment(AT_FIRST_END),
    )

    assert evidence == {"restart_count": 4, "ran_seconds": 10, "start_error": "exec: not found"}


def test_an_exit_of_a_container_started_again_leaves_the_run_time_out() -> None:
    evidence = exit_evidence(
        inspected(StartedAt="2026-01-01T00:01:00Z"), at=engine_moment(AT_FIRST_END)
    )

    assert evidence == {"restart_count": 4}
