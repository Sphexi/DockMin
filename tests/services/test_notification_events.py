"""Notification events built from activity rows, and what each channel kind sends of them."""

from typing import Final

import pytest

from app.db.repositories.activity_event import ActivityEvent, DetailValue, Outcome
from app.notifications.catalogue import DELIVERY_FAILED_ACTION, EventType
from app.notifications.content import NotificationEvent
from app.notifications.detail_keys import OUTPUT_KEYS, WITHHELD_KEYS
from app.notifications.formats import discord_payload
from app.services.activity_csv import ExportRow
from app.services.activity_summary import BUILDERS, PLAIN
from app.services.notification_events import notification_event
from tests.notification_support import FIELD_KINDS, KINDS, document_of, render

OCCURRED_AT = "2030-01-02T03:04:05Z"
RULE_NAME = "restart-unhealthy"
CHECK_OUTPUT = "curl: (28) Operation timed out"
ACTIONS = sorted({*BUILDERS, *PLAIN} - {DELIVERY_FAILED_ACTION})
OUTPUT_ACTIONS = (
    "container_unhealthy",
    "container_exited",
    "container_restarted",
    "instance_update_lost",
    "stack_removed",
)
# A message shows the automation's name in a field of its own.
SHOWN_ANOTHER_WAY: Final = frozenset({"rule_name"})
WITHHELD: Final = frozenset().union(*WITHHELD_KEYS.values()) - SHOWN_ANOTHER_WAY


def sentinel(key: str) -> str:
    return f"leak{key.replace('_', '')}end"


def planted(keys: frozenset[str]) -> dict[str, DetailValue]:
    return {key: sentinel(key) for key in sorted(keys)}


def stored(
    action: str,
    detail: dict[str, DetailValue],
    *,
    event_id: int = 495,
    result: Outcome = "success",
    target_type: str = "container",
) -> ActivityEvent:
    return ActivityEvent(
        id=event_id,
        category="automation",
        actor_type="subsystem",
        actor_user_id=None,
        actor_subsystem="container-health-checker",
        rule_id=None,
        job_run_id=62447,
        request_id=None,
        environment_id=1,
        target_type=target_type,
        target_id="1",
        action=action,
        result=result,
        detail=detail,
        occurred_at=OCCURRED_AT,
    )


def built(
    event: ActivityEvent, *, earlier: ActivityEvent | None = None, include_output: bool = False
) -> NotificationEvent:
    return notification_event(
        ExportRow(event, None, "local"),
        EventType("sample", "Sample", frozenset({event.action})),
        None,
        "web",
        earlier=earlier,
        include_output=include_output,
    )


RESTARTED = stored(
    "container_restarted",
    {
        "name": "web",
        "reference": "registry.example.test/web:1",
        "rule_name": RULE_NAME,
        "trigger": "unhealthy",
        "failing_streak": 3,
        "health_exit_code": 1,
        "health_duration_ms": 10_000,
        "health_checked_at": "2030-01-02T03:04:00Z",
        "health_output": CHECK_OUTPUT,
        "restarts_in_window": 1,
        "max_restarts": 3,
        "window_seconds": 3600,
        "cause_event_id": 494,
    },
)


def test_a_health_restart_on_discord_says_what_was_done_to_what_and_why() -> None:
    cause = stored("container_unhealthy", {"name": "web"}, event_id=494)

    event = built(RESTARTED, earlier=cause, include_output=True)

    [embed] = discord_payload([event]).rendering["embeds"]
    assert embed["title"] == "web was restarted by restart-unhealthy"
    assert embed["description"] == (
        "It was unhealthy\\: 3 checks failed in a row, last exit code 1 "
        "\\(restart 1 of 3 in 1 hour\\)"
    )
    assert [(item["name"], item["value"]) for item in embed["fields"]] == [
        ("Container", "web"),
        ("Environment", "local"),
        ("Image", "registry.example.test/web\\:1"),
        ("Check", "exit code 1, ran 10.0 s, 2030-01-02 03\\:04\\:00 UTC"),
        ("Automation", RULE_NAME),
        ("Run", "62447"),
        ("Event", "495"),
        ("Earlier", "494\\: web is unhealthy"),
        ("Output", f"```\n{CHECK_OUTPUT}\n```"),
    ]


@pytest.mark.parametrize("result", ["success", "failure"])
@pytest.mark.parametrize("action", ACTIONS)
def test_no_event_carries_output_or_a_withheld_value_when_the_switch_is_off(
    action: str, result: Outcome
) -> None:
    detail = planted(OUTPUT_KEYS | WITHHELD)
    earlier = stored(action, detail, event_id=494, result=result)

    event = built(stored(action, detail, result=result), earlier=earlier)

    assert [key for key in detail if sentinel(key) in repr(event)] == []
    assert event.output_withheld is True


@pytest.mark.parametrize("action", ACTIONS)
def test_no_event_carries_a_withheld_value_when_the_switch_is_on(action: str) -> None:
    detail = planted(WITHHELD)
    earlier = stored(action, detail, event_id=494)

    event = built(stored(action, detail), earlier=earlier, include_output=True)

    assert [key for key in detail if sentinel(key) in repr(event)] == []


@pytest.mark.parametrize("action", OUTPUT_ACTIONS)
@pytest.mark.parametrize("kind", KINDS)
def test_no_rendering_holds_output_or_a_withheld_value_when_the_switch_is_off(
    kind: str, action: str
) -> None:
    detail = planted(OUTPUT_KEYS | WITHHELD)
    event = built(stored(action, detail), earlier=stored(action, detail, event_id=494))

    document = document_of(kind, render(kind, [event]))

    assert [key for key in detail if sentinel(key) in document] == []


@pytest.mark.parametrize("key", sorted(OUTPUT_KEYS))
@pytest.mark.parametrize("kind", KINDS)
def test_every_rendering_holds_the_output_when_the_switch_is_on(kind: str, key: str) -> None:
    detail = planted(frozenset({key}))
    event = built(stored("container_unhealthy", detail), include_output=True)

    document = document_of(kind, render(kind, [event]))

    assert sentinel(key) in document


def test_the_earlier_line_never_quotes_output_even_when_the_switch_is_on() -> None:
    detail = {"name": "web", **planted(OUTPUT_KEYS)}
    earlier = stored("container_unhealthy", detail, event_id=494)

    event = built(RESTARTED, earlier=earlier, include_output=True)

    assert event.earlier == "494: web is unhealthy"


@pytest.mark.parametrize(
    ("action", "result", "tone"),
    [
        ("container_unhealthy", "success", "warn"),
        ("container_exited", "success", "warn"),
        ("environment_unreachable", "success", "warn"),
        ("container_health_recovered", "success", "ok"),
        ("container_restarted", "success", "ok"),
        ("container_restarted", "failure", "danger"),
    ],
)
def test_the_tone_follows_the_state_that_was_observed(
    action: str, result: Outcome, tone: str
) -> None:
    assert built(stored(action, {}, result=result)).tone == tone


@pytest.mark.parametrize(
    ("target_type", "label"),
    [
        ("scheduled_job", "Automation"),
        ("automation_rule", "Automation"),
        ("registry_credential", "Registry"),
        ("object_storage_target", "Storage target"),
        ("custom_template", "Custom template"),
    ],
)
def test_a_target_type_is_shown_in_words(target_type: str, label: str) -> None:
    assert built(stored("x", {}, target_type=target_type)).target_label == label


@pytest.mark.parametrize("kind", FIELD_KINDS)
def test_a_run_never_names_a_scheduled_job_in_a_chat_message(kind: str) -> None:
    run = stored(
        "automation_run_succeeded",
        {"rule_name": RULE_NAME, "done": 1, "done_names": "web"},
        target_type="scheduled_job",
    )

    document = document_of(kind, render(kind, [built(run)]))

    assert "scheduled_job" not in document
    assert "restart-unhealthy restarted 1 container: web" in document.replace("\\", "")
