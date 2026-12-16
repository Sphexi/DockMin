"""Turns activity rows into the events notification messages show."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Final

from app.db.engine import Session
from app.db.repositories.activity_event import ActivityEvent, ActivityEventRepository, DetailValue
from app.db.repositories.automation_rule import AutomationRuleRepository
from app.db.repositories.clocked import Clock, format_timestamp, parse_timestamp
from app.db.repositories.environment import EnvironmentRepository
from app.db.repositories.scheduled_job import ScheduledJobRepository
from app.db.repositories.user import UserRepository
from app.notifications.catalogue import EventType
from app.notifications.content import ActorType, NotificationEvent, Tone
from app.notifications.details import (
    check_of,
    detail_name,
    detail_rule_name,
    details_of,
    facts_of,
    output_of,
)
from app.services.activity import CLEAR_LOCKOUT_ACTION, LOGIN_ACTION, SUBSYSTEMS
from app.services.activity_csv import ExportRow
from app.services.activity_summary import state_of, summary_of

MAX_ID_DIGITS: Final = 18
NO_SUCH_ACCOUNT: Final = "no such account"
DELETED_USER: Final = "deleted user"
OPERATOR_COMMAND: Final = "operator command"
ANONYMOUS: Final = "anonymous"
TARGET_LABELS: Final = {
    "scheduled_job": "Automation",
    "automation_rule": "Automation",
    "registry_credential": "Registry",
    "object_storage_target": "Storage target",
}


def _numeric(text: str | None) -> int | None:
    if text is not None and text.isdecimal() and len(text) <= MAX_ID_DIGITS:
        return int(text)
    return None


async def target_names(db: Session, clock: Clock, rows: list[ExportRow]) -> dict[int, str]:
    """Name each event's target from one batch read per kind; the event id keys the result."""
    users: set[int] = set()
    rules: set[int] = set()
    jobs: set[int] = set()
    environments: set[int] = set()
    for row in rows:
        event = row.event
        target = _numeric(event.target_id)
        match event.target_type:
            case "user" if target is not None:
                users.add(target)
            case "automation_rule" if target is not None and detail_name(event.detail) is None:
                rules.add(target)
            case "scheduled_job" if detail_rule_name(event.detail) is None:
                if event.rule_id is not None:
                    rules.add(event.rule_id)
                if target is not None:
                    jobs.add(target)
            case "environment" if target is not None:
                environments.add(target)
    lookups = _Lookups(
        users=await UserRepository(db).usernames(users),
        rules=await AutomationRuleRepository(db, clock).names(rules),
        jobs=await ScheduledJobRepository(db, clock).subsystems(jobs),
        environments=await EnvironmentRepository(db).names(environments),
    )
    return {row.event.id: _target_name(row.event, lookups) for row in rows}


@dataclass(frozen=True, slots=True)
class _Lookups:
    users: dict[int, str]
    rules: dict[int, str]
    jobs: dict[int, str]
    environments: dict[int, str]


def _target_name(event: ActivityEvent, found: _Lookups) -> str:
    target = _numeric(event.target_id)
    named = detail_name(event.detail)
    resolved: str | None
    match event.target_type:
        case "user":
            if event.action == LOGIN_ACTION and event.result == "failure" and target is None:
                return NO_SUCH_ACCOUNT
            if target is None:
                if event.action == CLEAR_LOCKOUT_ACTION and event.target_id is None:
                    return OPERATOR_COMMAND
                return named or DELETED_USER
            return found.users.get(target) or named or DELETED_USER
        case "scheduled_job":
            resolved = detail_rule_name(event.detail)
            if resolved is None and event.rule_id is not None:
                resolved = found.rules.get(event.rule_id)
            if resolved is None and target is not None:
                resolved = found.jobs.get(target)
        case "automation_rule":
            resolved = named
            if resolved is None and target is not None:
                resolved = found.rules.get(target)
        case "environment":
            resolved = found.environments.get(target) if target is not None else None
            resolved = resolved or named
        case _:
            resolved = named
    return resolved or event.target_id or ""


async def earlier_events(
    db: Session, clock: Clock, events: Sequence[ActivityEvent]
) -> dict[int, ActivityEvent]:
    """Return the events the given ones name as their cause, by the id of the one naming it."""
    causes = {
        event.id: cause
        for event in events
        if isinstance(cause := (event.detail or {}).get("cause_event_id"), int)
    }
    if not causes:
        return {}
    found = await ActivityEventRepository(db, clock).by_ids(sorted(set(causes.values())))
    known = {event.id: event for event in found}
    return {event_id: known[cause] for event_id, cause in causes.items() if cause in known}


def notification_event(
    row: ExportRow,
    kind: EventType,
    link_base: str | None,
    target_name: str,
    *,
    earlier: ActivityEvent | None = None,
    include_output: bool = False,
) -> NotificationEvent:
    """Build the event a message shows; without `include_output` it says output was recorded."""
    event = row.event
    actor_type: ActorType
    if event.actor_type == "subsystem":
        actor_type, actor_name = "subsystem", event.actor_subsystem or "unknown"
    elif event.actor_user_id is None:
        actor_type, actor_name = "anonymous", ANONYMOUS
    else:
        actor_type, actor_name = "user", row.actor_username or f"user {event.actor_user_id}"
    summary = summary_of(
        event,
        environment_name=row.environment_name,
        target_name=target_name,
        output=include_output,
        private=False,
    )
    output = output_of(event.detail)
    cause = (event.detail or {}).get("cause_event_id")
    return NotificationEvent(
        id=event.id,
        type=kind.key,
        label=kind.label_for(event.result),
        result=event.result,
        actor_type=actor_type,
        actor_name=actor_name,
        actor_rule=detail_rule_name(event.detail),
        target_type=event.target_type,
        target_name=target_name,
        environment_id=event.environment_id,
        environment_name=row.environment_name,
        time=parse_timestamp(event.occurred_at),
        link=None if link_base is None else f"{link_base}/activity/{event.id}",
        target_id=event.target_id,
        run_id=event.job_run_id,
        details=details_of(event.action, event.detail),
        headline=summary.headline,
        why=summary.why,
        summary=summary.text,
        tone=_tone(event),
        target_label=TARGET_LABELS.get(
            event.target_type, event.target_type.replace("_", " ").capitalize()
        ),
        check=check_of(event.detail),
        earlier="" if earlier is None else _named(earlier),
        earlier_event_id=cause if isinstance(cause, int) else None,
        output=output if include_output else "",
        output_withheld=bool(output) and not include_output,
        facts=facts_of(event.action, event.detail, output=include_output),
    )


def _named(event: ActivityEvent) -> str:
    return f"{event.id}: {summary_of(event, output=False, private=False).headline}"


def _tone(event: ActivityEvent) -> Tone:
    match state_of(event).tone:
        case "danger":
            return "danger"
        case "warn":
            return "warn"
        case _:
            return "ok"


_SAMPLE_DETAIL: Final[dict[str, DetailValue]] = {
    "name": "example",
    "reference": "registry.example.com/example:1.0",
}
_SAMPLE_CHECK: Final[dict[str, DetailValue]] = {
    "failing_streak": 3,
    "health_exit_code": 1,
    "health_output": "connection refused on port 8080",
    "health_duration_ms": 1200,
}
_SAMPLES: Final[dict[str, dict[str, DetailValue]]] = {
    "container_unhealthy": _SAMPLE_CHECK,
    "container_restarted": {
        **_SAMPLE_CHECK,
        "trigger": "unhealthy",
        "restarts_in_window": 1,
        "max_restarts": 3,
        "window_seconds": 3600,
    },
    "container_exited": {"exit_code": 137, "oom_killed": True, "ran_seconds": 10_800},
    "container_health_recovered": {"unhealthy_seconds": 24, "recovered_by": "restart"},
    "automation_run_succeeded": {"done": 1, "done_names": "example"},
    "automation_run_failed": {"message": "The host did not answer."},
    "environment_reachable": {"unreachable_seconds": 180},
    "environment_unreachable": {"message": "The host did not answer."},
}


_AUTOMATED_ACTIONS: Final = ("activity_log_", "automation_", "container_", "scheduled_job_")


def sample_event(kind: EventType, *, actor_name: str, time: datetime) -> ExportRow:
    """Return an invented row of one event type, for a test message."""
    action = min(kind.actions)
    result = kind.result or "success"
    detail = {**_SAMPLE_DETAIL, **_SAMPLES.get(action, {})}
    if result == "failure":
        detail["message"] = "This is an example reason."
    automated = kind.actor_type != "user" and action.startswith(_AUTOMATED_ACTIONS)
    subsystem = kind.subsystem or ("stack-restarter" if automated else None)
    if subsystem is not None and SUBSYSTEMS[subsystem]:
        detail["rule_name"] = "example-automation"
    return ExportRow(
        ActivityEvent(
            id=0,
            category="user_action" if subsystem is None else "automation",
            actor_type="user" if subsystem is None else "subsystem",
            actor_user_id=0 if subsystem is None else None,
            actor_subsystem=subsystem,
            rule_id=None,
            job_run_id=None,
            request_id=None,
            environment_id=None,
            target_type=action.partition("_")[0],
            target_id=None,
            action=action,
            result=result,
            detail=detail,
            occurred_at=format_timestamp(time),
        ),
        actor_name,
        "example-host" if action.startswith("environment_") else None,
    )
