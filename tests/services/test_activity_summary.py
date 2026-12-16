"""The sentence each activity event is shown as."""

from typing import Any

import pytest

from app.db.repositories.activity_event import ActivityEvent
from app.notifications.detail_keys import duration_words
from app.services.activity_summary import BUILDERS, MAX_SUMMARY, PLAIN, summary_of
from tests.test_activity_catalogue import UNCATALOGUED_ACTIONS, code_actions

CONTAINER_ID = "ab" * 32
RULE = "main-restarter"


def event(
    action: str,
    result: Any = "success",
    *,
    target_type: str = "container",
    target_id: str | None = CONTAINER_ID,
    subsystem: str | None = None,
    **detail: Any,
) -> ActivityEvent:
    return ActivityEvent(
        id=1,
        category="automation",
        actor_type="subsystem" if subsystem else "user",
        actor_user_id=None,
        actor_subsystem=subsystem,
        rule_id=None,
        job_run_id=None,
        request_id=None,
        environment_id=1,
        target_type=target_type,
        target_id=target_id,
        action=action,
        result=result,
        detail=detail,
        occurred_at="2026-01-01T00:00:00Z",
    )


BUDGET: dict[str, Any] = {"restarts_in_window": 1, "max_restarts": 3, "window_seconds": 3600}
CHECK: dict[str, Any] = {
    "failing_streak": 3,
    "health_exit_code": 1,
    "health_output": "curl: (28) Operation timed out",
}


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        (
            event("container_unhealthy", name="web", **CHECK),
            "web is unhealthy: 3 checks failed in a row, last exit code 1: "
            "curl: (28) Operation timed out",
        ),
        (
            event("container_unhealthy", name="web", failing_streak=1, health_exit_code=-1),
            "web is unhealthy: 1 check failed in a row, the last one ran out of time",
        ),
        (
            event("container_restarted", name="web", rule_name=RULE, trigger="unhealthy", **BUDGET),
            "web was restarted by main-restarter because it was unhealthy "
            "(restart 1 of 3 in 1 hour)",
        ),
        (
            event("container_restarted", name="torrent", joined="vpn", rule_name=RULE),
            "torrent was restarted because vpn, whose network it uses, was restarted",
        ),
        (
            event("container_restarted", "failure", name="web", reason="unreachable"),
            "web could not be restarted: the host did not answer",
        ),
        (
            event(
                "container_health_recovered",
                name="web",
                unhealthy_seconds=24,
                recovered_by="restart",
                restarted_by=RULE,
            ),
            "web is healthy again after 24 seconds, following a restart by main-restarter",
        ),
        (
            event(
                "container_exited", name="web", exit_code=137, oom_killed=True, ran_seconds=10_800
            ),
            "web stopped unexpectedly after 3 hours: exit code 137, out of memory",
        ),
        (
            event(
                "container_restart_budget_exhausted",
                "failure",
                name="web",
                rule_name=RULE,
                restarts=3,
                window_seconds=3600,
            ),
            "web is still failing and will not be restarted again by main-restarter: "
            "its restart limit was reached after 3 restarts in 1 hour",
        ),
        (
            event(
                "automation_run_succeeded",
                subsystem="container-health-checker",
                rule_name=RULE,
                done=1,
                done_names="web",
                matched=28,
                unhealthy=1,
            ),
            "main-restarter restarted 1 container: web (28 checked, 1 unhealthy)",
        ),
        (
            event(
                "automation_run_partial",
                "failure",
                subsystem="stack-git-syncer",
                rule_name="nightly",
                done=2,
                done_names="a, b",
                failed=1,
                failed_names="web (permission_denied)",
            ),
            "nightly synced 2 stacks: a, b; 1 failed: web (the automation's owner "
            "may not change it)",
        ),
        (
            event(
                "automation_run_failed", "failure", rule_name="nightly", message="No host answered."
            ),
            "nightly failed: No host answered",
        ),
        (
            event(
                "stack_redeployed",
                target_type="stack",
                target_id="shop",
                rule_name="nightly",
                updated_references="nginx:1, redis:7",
            ),
            "Stack shop was redeployed by nightly: new images for nginx:1, redis:7",
        ),
        (
            event(
                "user_updated", target_type="user", target_id="4", name="new", old_username="old"
            ),
            "User new was changed: renamed from old",
        ),
        (
            event(
                "environment_unreachable",
                target_type="environment",
                target_id="3",
                failed_stage="tls",
            ),
            "Environment 3 is unreachable: the tls step failed",
        ),
        (event("container_stopped"), "Container abababababab was stopped"),
        (
            event("container_removed", "failure", name="web", reason="ContainerGone"),
            "web could not be removed: container gone",
        ),
        (
            event(
                "image_update_refused", "failure", name="web", rule_name="nightly", message="No."
            ),
            "An update of web was refused by nightly: No",
        ),
        (
            event("container_restarted", name="torrent", joined="vpn", trigger="update"),
            "torrent was restarted because vpn, whose network it uses, was recreated",
        ),
        (
            event("automation_run_partial", "failure", rule_name="nightly", message="It stopped."),
            "nightly partly failed: It stopped",
        ),
        (
            event("container_stopped", "failure", name="web", reason="outcome_unknown"),
            "It is not known whether web was stopped: "
            "the host stopped answering before it confirmed",
        ),
        (
            event(
                "container_update_rolled_back",
                "failure",
                name="web",
                reason="rollback_failed",
                containers_left=f"web-old ({CONTAINER_ID}, exited)",
            ),
            "web could not be rolled back after a failed update: the previous version could not be "
            "put back. Left on the host: web-old (exited). "
            "To finish, rename the original to web and start it",
        ),
        (event("something_else", name="web"), "Something else: web"),
    ],
)
def test_an_event_reads_as_one_plain_sentence(row: ActivityEvent, expected: str) -> None:
    assert summary_of(row).text == expected


@pytest.mark.parametrize(
    ("seconds", "words"),
    [
        (0, "0 seconds"),
        (1, "1 second"),
        (90, "1 minute 30 seconds"),
        (3600, "1 hour"),
        (5400, "1 hour 30 minutes"),
        (86_399, "23 hours 59 minutes"),
        (90_000, "1 day 1 hour"),
        (86_460, "1 day"),
    ],
)
def test_a_duration_is_given_in_its_two_largest_units(seconds: int, words: str) -> None:
    assert duration_words(seconds) == words


def test_every_recorded_action_has_its_own_words() -> None:
    worded = {*BUILDERS, *PLAIN}

    assert code_actions() - UNCATALOGUED_ACTIONS - worded == set()
    assert not set(BUILDERS) & set(PLAIN)


@pytest.mark.parametrize("action", sorted({*BUILDERS, *PLAIN}))
@pytest.mark.parametrize("result", ["success", "failure"])
def test_an_event_without_detail_still_has_a_sentence(action: str, result: str) -> None:
    text = summary_of(event(action, result, target_id=None)).text

    assert text.strip()
    assert "None" not in text and "  " not in text


def test_workload_text_is_left_out_unless_asked_for() -> None:
    unhealthy = event("container_unhealthy", name="web", **CHECK)
    exited = event("container_exited", name="web", start_error="exec: not found")

    assert "curl" not in summary_of(unhealthy, output=False).text
    assert "exec" not in summary_of(exited, output=False).text


def test_hostile_names_are_cleaned_and_a_long_summary_is_cut() -> None:
    hostile = event("container_stopped", name="we‮b\n\x1b[31m")
    long = event("container_unhealthy", name="n" * 500, **{**CHECK, "health_output": "o" * 500})

    assert summary_of(hostile).text == "web [31m was stopped"
    assert len(summary_of(long).text) <= MAX_SUMMARY


OTHER_ID = "cd" * 32
PARKED = "web-recreating-abababababab"


def left(*containers: tuple[str, str, str]) -> str:
    return "; ".join(f"{name} ({identifier}, {state})" for name, identifier, state in containers)


@pytest.mark.parametrize(
    ("recovery", "containers", "names", "todo"),
    [
        (
            "replacement_runs",
            [(PARKED, CONTAINER_ID, "exited"), ("web", OTHER_ID, "running")],
            f"{PARKED} (exited), web (running)",
            "Keep one: remove the original, or remove web and rename the original to web "
            "and start it",
        ),
        (
            "replacement_used",
            [(PARKED, CONTAINER_ID, "exited"), ("web", OTHER_ID, "exited")],
            f"{PARKED} (exited), web (exited)",
            "Remove web, then rename the original to web and start it",
        ),
        (
            "name_taken",
            [(PARKED, CONTAINER_ID, "exited"), ("web", OTHER_ID, "running")],
            f"{PARKED} (exited), web (running)",
            "Another container has the name web: free it, then rename the original to web "
            "and start it",
        ),
        (
            "original_runs",
            [(PARKED, CONTAINER_ID, "running")],
            f"{PARKED} (running)",
            "To finish, rename the original to web",
        ),
        (
            "original_stopped_by_other",
            [("web", CONTAINER_ID, "exited")],
            "web (exited)",
            "To finish, start the original if it should run",
        ),
        (
            "stop_pending",
            [("web", CONTAINER_ID, "running")],
            "web (running)",
            "The stop may still take effect: start it again if it does",
        ),
        (
            "original_gone",
            [("web", OTHER_ID, "running")],
            "web (running)",
            "The original no longer exists; check that web is the one wanted",
        ),
    ],
)
def test_a_recreate_left_open_names_every_container_and_what_is_left_to_do(
    recovery: str, containers: list[tuple[str, str, str]], names: str, todo: str
) -> None:
    row = event(
        "container_recreated",
        "failure",
        name="web",
        interrupted=True,
        recovery=recovery,
        containers_left=left(*containers),
        message="The recreate was interrupted.",
    )

    text = summary_of(row).text

    assert text == (
        f"web could not be recreated: it was interrupted. Left on the host: {names}. {todo}"
    )
