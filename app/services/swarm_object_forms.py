"""Form fields and label arithmetic for Swarm config and secret writes."""

import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Literal

from app.docker_engine.swarm_resources import SecretDriver
from app.services.access import RESERVED_LABELS
from app.services.containers import redact_label

__all__ = [
    "DRIVER_NAME",
    "MAX_DRIVER_OPTIONS",
    "MAX_DRIVER_OPTION_VALUE",
    "LabelDelta",
    "carry_redacted",
    "count_changes",
    "diff_labels",
    "keys_text",
    "parse_driver",
    "parse_source",
    "parse_templating",
    "replaced_hidden",
    "reserved_labels",
    "shown_value",
]

MAX_DRIVER_OPTIONS: Final = 16
MAX_DRIVER_OPTION_VALUE: Final = 1024
KEYS_TEXT_CHARS: Final = 512

DRIVER_NAME: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}")
_OPTION_KEY: Final = re.compile(r"[a-z0-9_.-]{1,64}")
_OPTION_ROW: Final = re.compile(r"driver-opt-([0-9]{1,4})-(key|value)")
_RESERVED_FOLDED: Final = frozenset(label.casefold() for label in RESERVED_LABELS)

type Templating = Literal["golang"]


@dataclass(frozen=True, slots=True)
class LabelDelta:
    """One label key that is added, changed or removed."""

    key: str
    before: str | None
    after: str | None


def parse_templating(form: Mapping[str, str], errors: dict[str, str]) -> Templating | None:
    """Read the `templating` field: empty for none, or `golang`."""
    chosen = form.get("templating", "").strip()
    if not chosen:
        return None
    if chosen != "golang":
        errors["templating"] = "Choose no templating or Go template."
        return None
    return "golang"


def parse_source(kind: str, form: Mapping[str, str], errors: dict[str, str]) -> bool:
    """Return whether the secret's value comes from a driver; a config never does."""
    chosen = form.get("source", "value").strip() or "value"
    if chosen not in ("value", "driver"):
        errors["source"] = "Choose an entered value or a driver."
        return False
    if chosen == "driver" and kind != "secret":
        errors["source"] = "Only a secret can take its value from a driver."
        return False
    return chosen == "driver"


def parse_driver(form: Mapping[str, str], errors: dict[str, str]) -> SecretDriver | None:
    """Read the driver name and its option rows; messages never quote an option value."""
    name = form.get("driver", "").strip()
    if DRIVER_NAME.fullmatch(name) is None:
        errors["driver"] = "Choose a driver."
        return None
    rows: dict[int, dict[str, str]] = {}
    for field, value in form.items():
        match = _OPTION_ROW.fullmatch(field)
        if match is not None:
            rows.setdefault(int(match[1]), {})[match[2]] = value
    options: dict[str, str] = {}
    for index in sorted(rows):
        key, value = rows[index].get("key", ""), rows[index].get("value", "")
        if not key.strip() and not value:
            continue
        if len(options) >= MAX_DRIVER_OPTIONS:
            errors["driver_options"] = f"At most {MAX_DRIVER_OPTIONS} options are allowed."
            break
        if _OPTION_KEY.fullmatch(key) is None:
            errors[f"driver-opt-{index}-key"] = (
                "Option key must be 1 to 64 lower-case letters, digits, periods, "
                "hyphens and underscores."
            )
        elif key in options:
            errors[f"driver-opt-{index}-key"] = "Option keys must be unique."
        elif len(value) > MAX_DRIVER_OPTION_VALUE or "\0" in value:
            errors[f"driver-opt-{index}-value"] = (
                f"Option value must be at most {MAX_DRIVER_OPTION_VALUE} characters, without NUL."
            )
        else:
            options[key] = value
    return SecretDriver(name, options)


def reserved_labels(labels: Mapping[str, str]) -> dict[str, str]:
    """Return the stored labels the product owns, which an edit carries and cannot change."""
    return {
        key: value for key, value in labels.items() if key.strip().casefold() in _RESERVED_FOLDED
    }


def diff_labels(
    before: Mapping[str, str], after: Mapping[str, str], replaced: Collection[str] = ()
) -> tuple[LabelDelta, ...]:
    """Return the added, changed and removed keys in key order; `replaced` keys always count."""
    return tuple(
        LabelDelta(key, before.get(key), after.get(key))
        for key in sorted(before.keys() | after.keys())
        if before.get(key) != after.get(key) or key in replaced
    )


def keys_text(changes: Sequence[LabelDelta]) -> str:
    """Return the changed keys, comma-joined and cut for an activity row."""
    return ",".join(change.key for change in changes)[:KEYS_TEXT_CHARS]


def count_changes(changes: Sequence[LabelDelta]) -> tuple[int, int, int]:
    """Return how many of the changes add, change and remove a key."""
    added = sum(1 for c in changes if c.before is None)
    removed = sum(1 for c in changes if c.after is None)
    return added, len(changes) - added - removed, removed


def shown_value(key: str, value: str, viewer_is_administrator: bool) -> tuple[str, bool]:
    """Return a label value as the viewer may see it, and whether it was altered."""
    return (value, False) if viewer_is_administrator else redact_label(key, value)


def carry_redacted(
    stored: Mapping[str, str], submitted: Mapping[str, str], viewer_is_administrator: bool
) -> dict[str, str]:
    """Return the submitted labels, restoring values a standard user was shown redacted."""
    if viewer_is_administrator:
        return dict(submitted)
    carried: dict[str, str] = {}
    for key, value in submitted.items():
        kept = stored.get(key)
        if kept is not None:
            shown, altered = redact_label(key, kept)
            if altered and value == shown:
                value = kept
        carried[key] = value
    return carried


def replaced_hidden(
    stored: Mapping[str, str], submitted: Mapping[str, str], viewer_is_administrator: bool
) -> frozenset[str]:
    """Return the hidden keys a standard user resubmitted with anything but the placeholder."""
    if viewer_is_administrator:
        return frozenset()
    replaced: set[str] = set()
    for key, value in submitted.items():
        kept = stored.get(key)
        if kept is not None:
            shown, altered = redact_label(key, kept)
            if altered and value != shown:
                replaced.add(key)
    return frozenset(replaced)
