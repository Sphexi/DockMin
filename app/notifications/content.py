"""Notification events, text hygiene and the escapes each chat format needs."""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Final, Literal

from app.notifications.details import EventDetails
from app.notifications.facts import Fact

MAX_EVENTS_PER_MESSAGE: Final = 20
MAX_FIELD_CHARS: Final = 160
MAX_LINK_CHARS: Final = 600
MAX_ADDRESS_CHARS: Final = 254
MAX_OUTPUT_CHARS: Final = 512

type ActorType = Literal["user", "subsystem", "anonymous"]
type Tone = Literal["ok", "warn", "danger", "info"]

_LINK: Final = re.compile(r"https?://[\x21-\x7e]+", re.ASCII)
_WWW: Final = re.compile(r"\bwww(?=\.)", re.IGNORECASE)
_LINK_ENCODED: Final = str.maketrans({c: f"%{ord(c):02X}" for c in "()|<>\"'"})
_LOCAL_PART: Final = re.compile(r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~.-]{1,64}", re.ASCII)
_DOMAIN_LABEL: Final = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", re.ASCII)
_SPACING: Final = frozenset({"Cc", "Zl", "Zp"})
_DROPPED: Final = frozenset({"Cf", "Cs", "Co", "Cn"})
_DISCORD_SPECIALS: Final = frozenset("\\*_~`|>#[]()<:@!")
_TEAMS_SPECIALS: Final = frozenset("\\*_~`|>#[]()<")


@dataclass(frozen=True, slots=True)
class NotificationEvent:
    """A notification's fields: the row's columns plus the detail keys messages may carry.

    `output` is workload text and is set only for a channel that includes it; `output_withheld`
    says the row holds some that this channel leaves out.
    """

    id: int
    type: str
    label: str
    result: str
    actor_type: ActorType
    actor_name: str
    actor_rule: str | None
    target_type: str
    target_name: str
    environment_id: int | None
    environment_name: str | None
    time: datetime
    link: str | None = None
    target_id: str | None = None
    run_id: int | None = None
    details: EventDetails = field(default_factory=EventDetails)
    headline: str = ""
    why: str = ""
    summary: str = ""
    tone: Tone | None = None
    target_label: str = ""
    check: str = ""
    earlier: str = ""
    earlier_event_id: int | None = None
    output: str = ""
    output_withheld: bool = False
    facts: tuple[Fact, ...] = ()


@dataclass(frozen=True, slots=True)
class UnsentNote:
    """How many events of one type were not queued for a channel since its last message."""

    event_type: str
    label: str
    count: int


@dataclass(frozen=True, slots=True)
class Sent:
    """What a delivered message carried: its leading events and the unsent notes it showed."""

    carried: int
    reported: tuple[UnsentNote, ...]


def clean(text: str, limit: int = MAX_FIELD_CHARS) -> str:
    """Strip control, format, surrogate and unassigned characters, collapse space, cut to limit."""
    kept: list[str] = []
    for char in text[: limit * 4]:
        category = unicodedata.category(char)
        if category in _SPACING:
            kept.append(" ")
        elif category not in _DROPPED:
            kept.append(char)
    collapsed = " ".join("".join(kept).split())
    return collapsed if len(collapsed) <= limit else collapsed[: limit - 1] + "…"


def clean_block(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    """Strip what `clean` strips but keep line breaks, and cut to the last `limit` characters."""
    lines = (clean(line, len(line) + 1) for line in text[-limit * 4 :].split("\n"))
    return "\n".join(line for line in lines if line)[-limit:].lstrip()


def as_utc(moment: datetime) -> datetime:
    """Return the instant in UTC; a naive value is taken as UTC."""
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def iso_utc(moment: datetime) -> str:
    """Format an instant as ISO 8601 UTC with a Z suffix; a naive value is taken as UTC."""
    return as_utc(moment).strftime("%Y-%m-%dT%H:%M:%SZ")


def safe_link(link: str | None) -> str | None:
    """Return a plain http(s) address with markup-ending characters percent-encoded, else None."""
    if link is None or len(link) > MAX_LINK_CHARS or _LINK.fullmatch(link) is None:
        return None
    return link.translate(_LINK_ENCODED)


def validate_address(text: str) -> str:
    """Return a plain mailbox (local part, `@`, domain) unchanged, or raise ValueError."""
    local, separator, domain = text.partition("@")
    labels = domain.split(".")
    if (
        not separator
        or len(text) > MAX_ADDRESS_CHARS
        or _LOCAL_PART.fullmatch(local) is None
        or local.startswith(".")
        or local.endswith(".")
        or ".." in local
        or not all(_DOMAIN_LABEL.fullmatch(label) for label in labels)
    ):
        raise ValueError("not a plain mailbox address")
    return text


def channel_test_event(*, channel_name: str, actor_name: str, time: datetime) -> NotificationEvent:
    """Build the fixed event a channel test sends."""
    return NotificationEvent(
        id=0,
        type="test",
        label="Test notification",
        result="success",
        actor_type="user",
        actor_name=actor_name,
        actor_rule=None,
        target_type="notification_channel",
        target_name=channel_name,
        environment_id=None,
        environment_name=None,
        time=time,
    )


def utf16_len(text: str) -> int:
    """Return the length of text in UTF-16 code units."""
    return len(text.encode("utf-16-le")) // 2


def defang(text: str) -> str:
    """Break every scheme separator and `www.` so a chat or mail client does not link the text."""
    return _WWW.sub("\\g<0>\u2060", text.replace("://", ":/\u2060/"))


def escape_slack(text: str) -> str:
    """Escape the three characters Slack treats as control syntax."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def escape_discord(text: str) -> str:
    """Backslash-escape every character Discord markdown, emoji or mention syntax reads."""
    return "".join(f"\\{char}" if char in _DISCORD_SPECIALS else char for char in text)


def escape_teams(text: str) -> str:
    """Backslash-escape every character the Adaptive Card markdown subset reads."""
    return "".join(f"\\{char}" if char in _TEAMS_SPECIALS else char for char in text)
