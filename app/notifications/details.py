"""The allow-listed fields of an activity row's `detail` that a notification may carry."""

import ipaddress
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Final, get_args

from app.db.repositories.user import Role
from app.notifications.detail_keys import OUTPUT_KEYS, SENT_KEYS, label_of, value_text
from app.notifications.facts import Fact

MAX_DETAIL_CHARS: Final = 512
MAX_NAME_CHARS: Final = 256
MAX_EXIT_CODE: Final = 255
OOM_SUFFIX: Final = ", out of memory"

_REASON: Final = re.compile(r"[a-z0-9_]{1,64}", re.ASCII)
_DIGEST: Final = re.compile(r"sha256:[0-9a-f]{64}", re.ASCII)
_ROLES: Final = frozenset(get_args(Role))

type _Validator = Callable[[Any], str | None]


def _bounded(limit: int) -> _Validator:
    def check(value: Any) -> str | None:
        if not isinstance(value, str) or not value.strip():
            return None
        return value[:limit]

    return check


def _matching(pattern: re.Pattern[str]) -> _Validator:
    def check(value: Any) -> str | None:
        if isinstance(value, str) and pattern.fullmatch(value):
            return value
        return None

    return check


def _role(value: Any) -> str | None:
    return value if isinstance(value, str) and value in _ROLES else None


def _address(value: Any) -> str | None:
    if not isinstance(value, str) or len(value) > 64:
        return None
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


def _exit_code(value: Any) -> str | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        number = value
    elif isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 3:
        number = int(value)
    else:
        return None
    return str(number) if 0 <= number <= MAX_EXIT_CODE else None


_text: Final = _bounded(MAX_DETAIL_CHARS)
_name: Final = _bounded(MAX_NAME_CHARS)
_digest: Final = _matching(_DIGEST)

ALLOWED_DETAIL_KEYS: Final[Mapping[str, tuple[str, _Validator]]] = {
    "reason": ("reason", _matching(_REASON)),
    "reference": ("reference", _text),
    "image_before": ("image_before", _text),
    "image_after": ("image_after", _text),
    "digest_before": ("digest_before", _digest),
    "digest_after": ("digest_after", _digest),
    "old_role": ("role_before", _role),
    "new_role": ("role_after", _role),
    "address": ("address", _address),
    "exit_code": ("exit_code", _exit_code),
}


_ADDRESS_ACTIONS: Final = frozenset(
    {
        "login",
        "user_created",
        "user_updated",
        "user_enabled",
        "user_disabled",
        "user_deleted",
        "password_reset",
        "lockout_cleared",
        "sessions_revoked",
    }
)
_KEY_ACTIONS: Final[Mapping[str, frozenset[str]]] = {"address": _ADDRESS_ACTIONS}


@dataclass(frozen=True, slots=True)
class EventDetails:
    """Validated per-event fields; `None` where the row carried none or an invalid value."""

    reason: str | None = None
    reference: str | None = None
    image_before: str | None = None
    image_after: str | None = None
    digest_before: str | None = None
    digest_after: str | None = None
    role_before: str | None = None
    role_after: str | None = None
    address: str | None = None
    exit_code: str | None = None


def details_of(action: str, detail: Mapping[str, Any] | None) -> EventDetails:
    """Build the allow-listed view of a row's detail; unlisted keys are never read."""
    if not detail:
        return EventDetails()
    fields: dict[str, str] = {}
    for key, (field, validate) in ALLOWED_DETAIL_KEYS.items():
        if key in _KEY_ACTIONS and action not in _KEY_ACTIONS[key]:
            continue
        value = validate(detail.get(key))
        if value is not None:
            fields[field] = value
    if "exit_code" in fields and detail.get("oom_killed") is True:
        fields["exit_code"] += OOM_SUFFIX
    return EventDetails(**fields)


def detail_name(detail: Mapping[str, Any] | None) -> str | None:
    """Return the row's `name` detail when it is a bounded, non-blank string."""
    return _name(detail.get("name")) if detail else None


def detail_rule_name(detail: Mapping[str, Any] | None) -> str | None:
    """Return the row's `rule_name` detail when it is a bounded, non-blank string."""
    return _name(detail.get("rule_name")) if detail else None


# Values the headline, the reason, the check line or a field of its own gives.
_TOLD_KEYS: Final = frozenset(
    {
        *ALLOWED_DETAIL_KEYS,
        "attempted",
        "cause_event_id",
        "commit_after",
        "commit_before",
        "consecutive_failures",
        "done",
        "done_names",
        "failed",
        "failed_names",
        "failed_stage",
        "failing_streak",
        "health_checked_at",
        "health_duration_ms",
        "health_exit_code",
        "health_unavailable",
        "interrupted",
        "joined",
        "joined_recreated",
        "last_reason",
        "locked",
        "locks_lifted",
        "matched",
        "max_restarts",
        "message",
        "name",
        "old_username",
        "oom_killed",
        "previous_status",
        "ran_seconds",
        "recovered_by",
        "released",
        "restarted_by",
        "restarts",
        "restarts_in_window",
        "rollback_reason",
        "sessions_ended",
        "start_failure",
        "trigger",
        "unhealthy",
        "unhealthy_seconds",
        "unreachable_seconds",
        "updated_references",
        "verify_failure",
        "window_seconds",
    }
)
_CHECK_MISSING: Final[Mapping[str, str]] = {
    "unreachable": "no result, the host did not answer",
    "timeout": "no result, the host took too long to answer",
    "too_large": "no result, the container's description is too large to read",
    "no_result": "Docker holds no failed check",
    "replaced": "no result, the container was replaced",
    "removed": "no result, the container was removed",
    "read_failed": "no result, Docker refused the read",
}


def facts_of(action: str, detail: Mapping[str, Any] | None, *, output: bool) -> tuple[Fact, ...]:
    """Return every recorded value a message may carry, in key order.

    False and empty values are left out, and text a workload or the Engine wrote unless `output`
    is set.
    """
    allowed = SENT_KEYS | OUTPUT_KEYS if output else SENT_KEYS
    return tuple(
        Fact(
            key,
            label_of(key),
            value_text(key, value),
            value,
            told=key in _TOLD_KEYS or key in _OUTPUT_ORDER,
        )
        for key, value in sorted((detail or {}).items())
        if key in allowed
        and action in _KEY_ACTIONS.get(key, {action})
        and isinstance(value, str | int)
        and value not in ("", False)
    )


_OUTPUT_ORDER: Final = ("health_output", "start_error", "progress", "log_excerpt")


def output_of(detail: Mapping[str, Any] | None) -> str:
    """Return the text a workload or the Engine wrote on the row, or nothing."""
    found = (value for key in _OUTPUT_ORDER if isinstance(value := (detail or {}).get(key), str))
    return next((text for text in found if text.strip()), "")


def check_of(detail: Mapping[str, Any] | None) -> str:
    """Describe the failed health check on one line, or why there is no result."""
    values = detail or {}
    missing = values.get("health_unavailable")
    if isinstance(missing, str):
        return _CHECK_MISSING.get(missing, "")
    code = values.get("health_exit_code")
    if not isinstance(code, int):
        return ""
    parts = ["ran out of time" if code == -1 else f"exit code {code}"]
    ran = values.get("health_duration_ms")
    if isinstance(ran, int):
        parts.append(f"ran {value_text('health_duration_ms', ran)}")
    ended = values.get("health_checked_at")
    if isinstance(ended, str):
        parts.append(f"{ended.replace('T', ' ').rstrip('Z')} UTC")
    return ", ".join(parts)
