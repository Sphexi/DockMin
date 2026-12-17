"""Checks of what a rule is saved with: name, target, parameters, schedule and overrun policy."""

import json
from collections.abc import Mapping
from typing import Any, Final

from pydantic import ValidationError

from app.auth.errors import ValidationFailed
from app.db.repositories.scheduled_job import OverrunPolicy
from app.scheduler.schedules import Schedule, parse_schedule
from app.services.jobs import NOT_AVAILABLE
from app.services.webhooks import WEBHOOK_SUBSYSTEM
from app.subsystems.activity_log_exporter import NAME as EXPORTER
from app.subsystems.backup_syncer import NAME as SYNCER
from app.subsystems.base import Subsystem
from app.subsystems.selectors import (
    ALL_KINDS,
    MAX_SELECTOR_BYTES,
    NOT_OFFERED,
    TOO_LARGE,
    ServiceTarget,
    StackTarget,
    parse_selector_text,
)

MAX_NAME_CHARS: Final = 64
MAX_PARAMETER_BYTES: Final = 16 * 1024
MAX_REPORTED_FIELDS: Final = 5
MAX_REPORTED_FIELD_CHARS: Final = 32
# The log exporter is named, not imported: its module imports the services that import this one.
TARGETED_SUBSYSTEMS: Final = frozenset({EXPORTER, "container-log-exporter", SYNCER})
UPDATER: Final = "container-updater"
DEFAULT_PRUNE_HOURS: Final = 24
PRUNE_NEEDS_UPDATE: Final = "Removing replaced images needs an automation that updates."
PRUNE_NOT_FOR_SERVICES: Final = "Replaced images are not removed for a Swarm service target."
PRUNE_NEEDS_ADMINISTRATOR: Final = "Only an administrator's automation can remove images."
NAME_RULE: Final = f"Use 1 to {MAX_NAME_CHARS} printable characters."


def check_name(name: str) -> str:
    """Return the trimmed name; ValidationFailed when it breaks the name rule."""
    clean = name.strip()
    if not clean or len(clean) > MAX_NAME_CHARS or not clean.isprintable():
        raise ValidationFailed({"name": NAME_RULE})
    return clean


def check_selector(handler: Subsystem, text: str) -> str:
    """Return the selector as the subsystem stores it; ValidationFailed when it is refused."""
    if len(text.encode("utf-8")) > MAX_SELECTOR_BYTES:
        raise ValidationFailed({"target_selector": TOO_LARGE})
    return handler.parse_selector(text)


def check_parameters(handler: Subsystem, raw: Mapping[str, Any]) -> tuple[str, int | None]:
    """Return the parameters as stored and the failure threshold they set, if any."""
    model = handler.parameters_model
    if model is None:
        raise ValidationFailed({"subsystem": NOT_AVAILABLE})
    try:
        validated = model.model_validate(dict(raw))
    except ValidationError as error:
        places = dict.fromkeys(
            ".".join(str(part) for part in item["loc"])[:MAX_REPORTED_FIELD_CHARS]
            for item in error.errors()
        )
        listed = ", ".join(list(places)[:MAX_REPORTED_FIELDS])
        raise ValidationFailed(
            {"parameters": f"These parameters are not valid: {listed}."}
        ) from None
    canonical = validated.model_dump_json()
    if len(canonical.encode("utf-8")) > MAX_PARAMETER_BYTES:
        raise ValidationFailed({"parameters": "Use at most 16 KiB."})
    return canonical, validated.max_consecutive_failures


def _stored_object(text: str) -> dict[str, Any]:
    try:
        loaded = json.loads(text)
    except ValueError:
        return {}
    return loaded if isinstance(loaded, dict) else {}


def prunes(parameters: str) -> bool:
    """Report whether stored parameters remove replaced images."""
    return _stored_object(parameters).get("prune_replaced") is True


def prune_hours(parameters: str) -> int:
    """Return how many hours replaced images are kept."""
    hours = _stored_object(parameters).get("prune_after_hours")
    return hours if isinstance(hours, int) and not isinstance(hours, bool) else DEFAULT_PRUNE_HOURS


def check_prune(
    subsystem: str, canonical: str, selector: str, *, owner_is_administrator: bool
) -> None:
    """Raise ValidationFailed when the rule may not remove replaced images."""
    if subsystem != UPDATER or not prunes(canonical):
        return
    message = None
    if _stored_object(canonical).get("action") != "update":
        message = PRUNE_NEEDS_UPDATE
    elif isinstance(parse_selector_text(selector, ALL_KINDS), ServiceTarget):
        message = PRUNE_NOT_FOR_SERVICES
    elif not owner_is_administrator:
        message = PRUNE_NEEDS_ADMINISTRATOR
    if message is not None:
        raise ValidationFailed({"prune_replaced": message})


def syncs(subsystem: str, parameters: str) -> bool:
    """Report whether a rule deploys Git-backed stacks when its webhook is called."""
    return subsystem == WEBHOOK_SUBSYSTEM and _stored_object(parameters).get("action") == "sync"


def check_sync(subsystem: str, canonical: str, selector: str) -> None:
    """Raise ValidationFailed when a syncing rule targets anything but named stacks."""
    if syncs(subsystem, canonical) and not isinstance(
        parse_selector_text(selector, ALL_KINDS), StackTarget
    ):
        raise ValidationFailed({"target_selector": NOT_OFFERED})


def normalised(handler: Subsystem, stored: str) -> str:
    """Return stored parameters as the model writes them, so a later default does not differ."""
    model = handler.parameters_model
    if model is None:
        return stored
    try:
        return model.model_validate_json(stored).model_dump_json()
    except ValidationError:
        return stored


def check_schedule(handler: Subsystem, kind: str, expression: str, time_zone: str) -> Schedule:
    """Return the schedule; ValidationFailed when the subsystem does not support it."""
    if handler.schedule_kinds == frozenset({"webhook"}):
        return parse_schedule("webhook", "", "UTC")
    if kind not in handler.schedule_kinds:
        raise ValidationFailed({"schedule": "This automation does not support that schedule type."})
    return parse_schedule(
        kind, expression.strip(), time_zone, min_interval=handler.min_interval_seconds
    )


def check_overrun(handler: Subsystem, requested: str | None) -> OverrunPolicy:
    """Return the overrun policy, the subsystem's own when none is asked for."""
    if requested is None:
        return handler.overrun_policy
    for policy in handler.allowed_overrun_policies:
        if policy == requested:
            if policy == "cancel_previous" and not handler.cancellation_safe:
                raise ValidationFailed(
                    {"overrun_policy": "This automation cannot be cancelled safely."}
                )
            return policy
    raise ValidationFailed({"overrun_policy": "This automation does not allow that policy."})
