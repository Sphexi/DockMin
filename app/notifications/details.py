"""The allow-listed fields of an activity row's `detail` that a notification may carry."""

import ipaddress
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Final, get_args

from app.db.repositories.user import Role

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
