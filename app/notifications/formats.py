"""Per-kind renderings of notification events from one shared field list, fitted to limits."""

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, fields, replace
from datetime import datetime
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from typing import Any, Final, Literal, TypedDict, cast

from app.notifications.content import (
    MAX_EVENTS_PER_MESSAGE,
    ActorType,
    NotificationEvent,
    UnsentNote,
    as_utc,
    clean,
    defang,
    escape_discord,
    escape_slack,
    escape_teams,
    iso_utc,
    safe_link,
    utf16_len,
    validate_address,
)
from app.notifications.details import EventDetails

SCHEMA_VERSION: Final = 1
SUBJECT_PREFIX: Final = "dockmin: "
TITLE_CHARS: Final = 120
RESULT_CHARS: Final = 32
INLINE_CHARS: Final = 32
FIELD_ORDER: Final = (
    "Target",
    "Environment",
    "Automation",
    "Actor",
    "Reason",
    "Exit code",
    "Reference",
    "Image",
    "Digest",
    "Role",
    "Address",
    "Run",
    "Event",
)
# mrkdwn has no escape for these; full-width forms cannot open or close a span.
_SLACK_FORMATTING: Final = str.maketrans("*_~`", "\uff0a\uff3f\uff5e\uff40")
DROP_ORDER: Final = ("Address", "Role", "Digest", "Image", "Reference", "Exit code", "Run")

DISCORD_MAX_EMBEDS: Final = 10
DISCORD_EMBED_BUDGET: Final = 6000
DISCORD_CONTENT_LIMIT: Final = 2000
SLACK_HEADER_LIMIT: Final = 150
SLACK_SECTION_LIMIT: Final = 3000
SLACK_MAX_FIELDS: Final = 10
TEAMS_BUDGET: Final = 28_000
NTFY_BUDGET: Final = 4096

type Rendering = dict[str, Any]
type Escape = Callable[[str], str]

_COLOR_FAILURE: Final = 0xE74C3C
_COLOR_SUCCESS: Final = 0x2ECC71
_COLOR_OTHER: Final = 0x3498DB
_LINK_TEXT: Final = "Open in dockmin"


class ActorBody(TypedDict):
    type: ActorType
    name: str
    rule: str | None


class TargetBody(TypedDict):
    type: str
    name: str
    id: str | None


class EnvironmentBody(TypedDict):
    id: int
    name: str | None


class DetailsBody(TypedDict, total=False):
    exit_code: str
    reference: str
    image_before: str
    image_after: str
    digest_before: str
    digest_after: str
    role_before: str
    role_after: str
    address: str


class EventBody(TypedDict):
    id: int
    type: str
    label: str
    result: str
    actor: ActorBody
    target: TargetBody
    environment: EnvironmentBody | None
    time: str
    link: str | None
    run_id: int | None
    reason: str | None
    details: DetailsBody


class NotSentBody(TypedDict):
    type: str
    label: str
    count: int


class WebhookBody(TypedDict):
    schema_version: Literal[1]
    sent_at: str
    channel: str
    events: list[EventBody]
    not_sent: list[NotSentBody]


@dataclass(frozen=True, slots=True)
class Fitted[T]:
    """A rendering, the number of leading events it carries and the unsent notes it shows."""

    rendering: T
    carried: int
    reported: tuple[UnsentNote, ...]


@dataclass(frozen=True, slots=True)
class NtfyMessage:
    """An ntfy publication: `title` and `tags` go in headers, `body` is the text."""

    title: str
    tags: str
    body: str


@dataclass(frozen=True, slots=True)
class _Field:
    name: str
    value: str


@dataclass(frozen=True, slots=True)
class _View:
    event: NotificationEvent
    label: str
    heading: str
    result: str
    state: str
    actor_name: str
    actor_rule: str | None
    target_type: str
    target_name: str
    environment_name: str | None
    time: str
    link: str | None
    fields: tuple[_Field, ...]


def encode_json(value: Mapping[str, object]) -> bytes:
    """Encode a rendering as compact UTF-8 JSON."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def webhook_body(
    channel_name: str,
    events: Sequence[NotificationEvent],
    sent_at: datetime,
    *,
    unsent: Sequence[UnsentNote] = (),
) -> Fitted[bytes]:
    """Render the generic webhook body: the exact bytes to send and to sign."""
    views = _views(events)

    def render(shown: Sequence[_View], notes: Sequence[UnsentNote]) -> bytes:
        body: WebhookBody = {
            "schema_version": SCHEMA_VERSION,
            "sent_at": iso_utc(sent_at),
            "channel": clean(channel_name),
            "events": [_webhook_event(view) for view in shown],
            "not_sent": [
                {"type": clean(note.event_type), "label": clean(note.label), "count": note.count}
                for note in notes
            ],
        }
        return encode_json(body)

    return _fit(views, unsent, render, _unbounded)


def ntfy_message(
    events: Sequence[NotificationEvent], *, unsent: Sequence[UnsentNote] = ()
) -> Fitted[NtfyMessage]:
    """Render an ntfy publication in plain text, its body within 4096 UTF-8 bytes."""

    def render(shown: Sequence[_View], notes: Sequence[UnsentNote]) -> NtfyMessage:
        tag = {"failure": "x", "success": "white_check_mark"}.get(
            _overall(shown), "information_source"
        )
        return NtfyMessage(title=_prefixed(shown, defang), tags=tag, body=_plain_text(shown, notes))

    return _fit(
        _views(events),
        unsent,
        render,
        lambda message: len(message.body.encode("utf-8")),
        budget=NTFY_BUDGET,
    )


def gotify_payload(
    events: Sequence[NotificationEvent], *, unsent: Sequence[UnsentNote] = ()
) -> Fitted[Rendering]:
    """Render a Gotify message body in plain text."""

    def render(shown: Sequence[_View], notes: Sequence[UnsentNote]) -> Rendering:
        return {
            "title": _prefixed(shown, defang),
            "message": _plain_text(shown, notes),
            "priority": 5,
        }

    return _fit(_views(events), unsent, render, _unbounded)


def email_message(
    *,
    sender: str,
    recipients: Sequence[str],
    events: Sequence[NotificationEvent],
    sent_at: datetime,
    unsent: Sequence[UnsentNote] = (),
) -> Fitted[EmailMessage]:
    """Build a plain-text message; every value placed in a header has CR and LF removed."""
    views = _views(events)
    sender = validate_address(sender)
    mailboxes = [validate_address(recipient) for recipient in recipients]
    if not mailboxes:
        raise ValueError("a message needs a recipient")

    def render(shown: Sequence[_View], notes: Sequence[UnsentNote]) -> EmailMessage:
        message = EmailMessage()
        message["From"] = _header_value(sender)
        message["To"] = ", ".join(_header_value(mailbox) for mailbox in mailboxes)
        message["Subject"] = _header_value(_prefixed(shown, defang))
        message["Date"] = format_datetime(as_utc(sent_at))
        message["Message-ID"] = make_msgid(domain=sender.rpartition("@")[2])
        message.set_content(_plain_text(shown, notes) + "\n")
        return message

    return _fit(views, unsent, render, _unbounded)


def discord_payload(
    events: Sequence[NotificationEvent], *, unsent: Sequence[UnsentNote] = ()
) -> Fitted[Rendering]:
    """Render a Discord webhook body: an embed per event, no mentions, markdown escaped."""

    def render(shown: Sequence[_View], notes: Sequence[UnsentNote]) -> Rendering:
        title, lines = _discord_content(shown, notes)
        return {
            "content": "\n".join([title, *lines]),
            "embeds": [_discord_embed(view) for view in shown],
            "allowed_mentions": {"parse": []},
        }

    return _fit(
        _views(events),
        unsent,
        render,
        _discord_size,
        budget=DISCORD_EMBED_BUDGET,
        max_events=DISCORD_MAX_EMBEDS,
        present=lambda shown, notes: len(_discord_content(shown, notes)[1]),
        sized_notes=False,
    )


def slack_payload(
    events: Sequence[NotificationEvent], *, unsent: Sequence[UnsentNote] = ()
) -> Fitted[Rendering]:
    """Render a Slack webhook body in blocks; `&`, `<` and `>` are escaped in every value."""

    def render(shown: Sequence[_View], notes: Sequence[UnsentNote]) -> Rendering:
        title = _title(shown)
        header = SUBJECT_PREFIX + _escaped_within(
            title, SLACK_HEADER_LIMIT - len(SUBJECT_PREFIX), _slack_text
        )
        blocks: list[Rendering] = [
            {"type": "header", "text": {"type": "plain_text", "text": header, "emoji": False}}
        ]
        for index, view in enumerate(shown):
            if index:
                blocks.append({"type": "divider"})
            blocks.append(_slack_section(view))
        lines = _slack_note_lines(notes)
        if lines:
            blocks.append({"type": "divider"})
            blocks.append(
                {
                    "type": "section",
                    "text": {"type": "plain_text", "text": "\n".join(lines), "emoji": False},
                }
            )
        return {"text": _prefixed(shown, _slack_text), "blocks": blocks}

    return _fit(
        _views(events),
        unsent,
        render,
        _unbounded,
        field_cap=SLACK_MAX_FIELDS,
        present=lambda _, notes: len(_slack_note_lines(notes)),
    )


def teams_payload(
    events: Sequence[NotificationEvent], *, unsent: Sequence[UnsentNote] = ()
) -> Fitted[Rendering]:
    """Render a Teams incoming-webhook message: one Adaptive Card, markdown escaped."""

    def render(shown: Sequence[_View], notes: Sequence[UnsentNote]) -> Rendering:
        body: list[Rendering] = [
            {
                "type": "TextBlock",
                "text": _prefixed(shown, _teams_text),
                "weight": "Bolder",
                "wrap": True,
            }
        ]
        body.extend(_teams_container(view, separated=index > 0) for index, view in enumerate(shown))
        lines = _unsent_lines(notes, _teams_text)
        if lines:
            body.append(
                {
                    "type": "TextBlock",
                    "text": "\n\n".join(lines),
                    "wrap": True,
                    "spacing": "Medium",
                }
            )
        return {
            "type": "message",
            "attachments": [
                {
                    "contentType": "application/vnd.microsoft.card.adaptive",
                    "contentUrl": None,
                    "content": {
                        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
                        "type": "AdaptiveCard",
                        "version": "1.4",
                        "body": body,
                    },
                }
            ],
        }

    return _fit(
        _views(events),
        unsent,
        render,
        lambda card: len(encode_json(card).decode("utf-8").encode("utf-16-le")),
        budget=TEAMS_BUDGET,
    )


def _unbounded(_: object) -> int:
    return 0


def _fit[T](
    views: Sequence[_View],
    notes: Sequence[UnsentNote],
    render: Callable[[Sequence[_View], Sequence[UnsentNote]], T],
    size: Callable[[T], int],
    *,
    budget: int = 0,
    max_events: int = MAX_EVENTS_PER_MESSAGE,
    field_cap: int | None = None,
    present: Callable[[Sequence[_View], Sequence[UnsentNote]], int] | None = None,
    sized_notes: bool = True,
) -> Fitted[T]:
    entries = list(views[:max_events])
    if field_cap is not None:
        entries = [_capped(view, field_cap) for view in entries]

    def fits(shown: Sequence[_View], kept: Sequence[UnsentNote]) -> bool:
        return size(render(shown, kept)) <= budget

    def result(shown: Sequence[_View], kept: Sequence[UnsentNote]) -> Fitted[T]:
        taken = len(kept) if present is None else present(shown, kept)
        return Fitted(render(shown, kept), len(shown), tuple(kept[:taken]))

    shown = _cheapest(entries, notes, fits)
    if shown is not None:
        return result(shown, notes)
    stripped = [_without_all(view, set(DROP_ORDER)) for view in entries]
    count = 1
    for candidate in range(len(stripped) - 1, 0, -1):
        if fits(stripped[:candidate], notes):
            count = candidate
            break
    kept = list(notes)
    if count == 1 and sized_notes:
        while kept and not fits(stripped[:1], kept):
            kept.pop()
    return result(_cheapest(entries[:count], kept, fits) or stripped[:count], kept)


def _cheapest(
    entries: Sequence[_View],
    notes: Sequence[UnsentNote],
    fits: Callable[[Sequence[_View], Sequence[UnsentNote]], bool],
) -> list[_View] | None:
    steps = [
        (name, index)
        for name in DROP_ORDER
        for index in reversed(range(len(entries)))
        if any(item.name == name for item in entries[index].fields)
    ]

    def after(taken: int) -> list[_View]:
        gone = steps[:taken]
        return [
            _without_all(view, {name for name, at in gone if at == index})
            for index, view in enumerate(entries)
        ]

    if not fits(after(len(steps)), notes):
        return None
    low, high = 0, len(steps)
    while low < high:
        middle = (low + high) // 2
        if fits(after(middle), notes):
            high = middle
        else:
            low = middle + 1
    return after(low)


def _without(view: _View, name: str) -> _View:
    return replace(view, fields=tuple(item for item in view.fields if item.name != name))


def _without_all(view: _View, names: set[str]) -> _View:
    if not names:
        return view
    return replace(view, fields=tuple(item for item in view.fields if item.name not in names))


def _capped(view: _View, cap: int) -> _View:
    for name in DROP_ORDER:
        if len(view.fields) <= cap:
            break
        view = _without(view, name)
    return view


def _views(events: Sequence[NotificationEvent]) -> list[_View]:
    if not 1 <= len(events) <= MAX_EVENTS_PER_MESSAGE:
        raise ValueError("a message carries between 1 and MAX_EVENTS_PER_MESSAGE events")
    return [_view(event) for event in events]


def _view(event: NotificationEvent) -> _View:
    rule = clean(event.actor_rule) if event.actor_rule is not None else None
    actor_name = clean(event.actor_name)
    shown_actor = "anonymous" if event.actor_type == "anonymous" else actor_name
    target_type = clean(event.target_type)
    target_name = clean(event.target_name)
    environment_name = clean(event.environment_name) if event.environment_name else None
    details = event.details
    values = {
        "Target": clean(f"{target_type} {target_name}"),
        "Environment": environment_name or "",
        "Automation": rule or "",
        "Actor": shown_actor,
        "Reason": _text(details.reason),
        "Exit code": _text(details.exit_code),
        "Reference": _text(details.reference),
        "Image": _pair(details.image_before, details.image_after),
        "Digest": _pair(details.digest_before, details.digest_after),
        "Role": _pair(details.role_before, details.role_after),
        "Address": _text(details.address),
        "Run": "" if event.run_id is None else str(event.run_id),
        "Event": str(event.id) if event.id > 0 else "",
    }
    return _View(
        event=event,
        label=clean(event.label),
        heading=clean(event.label, TITLE_CHARS),
        result=clean(event.result),
        state=clean(event.result, RESULT_CHARS),
        actor_name=actor_name,
        actor_rule=rule or None,
        target_type=target_type,
        target_name=target_name,
        environment_name=environment_name,
        time=iso_utc(event.time),
        link=safe_link(event.link),
        fields=tuple(_Field(name, values[name]) for name in FIELD_ORDER if values[name]),
    )


def _text(value: str | None) -> str:
    return clean(value) if value else ""


def _pair(before: str | None, after: str | None) -> str:
    left, right = _text(before), _text(after)
    if left and right:
        return f"{left} → {right}"
    if left:
        return f"before: {left}"
    return f"after: {right}" if right else ""


def _webhook_event(view: _View) -> EventBody:
    event = view.event
    environment: EnvironmentBody | None = None
    if event.environment_id is not None:
        environment = {"id": event.environment_id, "name": view.environment_name}
    target_id = _text(event.target_id)
    return {
        "id": event.id,
        "type": event.type,
        "label": view.label,
        "result": view.result,
        "actor": {"type": event.actor_type, "name": view.actor_name, "rule": view.actor_rule},
        "target": {"type": view.target_type, "name": view.target_name, "id": target_id or None},
        "environment": environment,
        "time": view.time,
        "link": view.link,
        "run_id": event.run_id,
        "reason": _text(event.details.reason) or None,
        "details": _webhook_details(event.details),
    }


def _webhook_details(details: EventDetails) -> DetailsBody:
    shown: dict[str, str] = {}
    for item in fields(details):
        if item.name == "reason":
            continue
        value = _text(getattr(details, item.name))
        if value:
            shown[item.name] = value
    return cast(DetailsBody, shown)


def _overall(views: Sequence[_View]) -> str:
    results = {view.result for view in views}
    if "failure" in results:
        return "failure"
    return "success" if results == {"success"} else "mixed"


def _title(views: Sequence[_View]) -> str:
    return views[0].heading if len(views) == 1 else f"{len(views)} events"


def _prefixed(views: Sequence[_View], escape: Escape) -> str:
    return SUBJECT_PREFIX + escape(_title(views))


def _escaped_within(text: str, limit: int, escape: Escape) -> str:
    chars = len(text)
    shown = escape(text)
    while utf16_len(shown) > limit and chars > 1:
        chars -= 1
        shown = escape(clean(text, chars))
    return shown


def _unsent_lines(notes: Sequence[UnsentNote], escape: Escape) -> list[str]:
    return [f"{note.count} more {escape(clean(note.label))} events not sent" for note in notes]


def _cap_lines(lines: Sequence[str], limit: int, measure: Callable[[str], int] = len) -> list[str]:
    kept: list[str] = []
    used = 0
    for line in lines:
        used += measure(line) + 1
        if used > limit:
            break
        kept.append(line)
    return kept


def _plain_text(views: Sequence[_View], notes: Sequence[UnsentNote]) -> str:
    blocks = ["\n".join(_plain_lines(view)) for view in views]
    if notes:
        blocks.append("\n".join(_unsent_lines(notes, defang)))
    return "\n\n".join(blocks)


def _plain_lines(view: _View) -> list[str]:
    lines = [f"{defang(view.heading)} ({defang(view.state)})"]
    lines.extend(f"  {item.name}: {defang(item.value)}" for item in view.fields)
    lines.append(f"  Time: {view.time}")
    if view.link:
        lines.append(f"  Link: {view.link}")
    return lines


def _header_value(text: str) -> str:
    return "".join(char for char in text if char not in "\r\n")


def _discord_embed(view: _View) -> Rendering:
    title = clean(
        f"{view.heading}: {view.target_name}" if view.target_name else view.heading, TITLE_CHARS
    )
    embed: Rendering = {
        "title": escape_discord(title),
        "color": {"failure": _COLOR_FAILURE, "success": _COLOR_SUCCESS}.get(
            view.result, _COLOR_OTHER
        ),
        "timestamp": view.time,
        "fields": [
            {
                "name": item.name,
                "value": escape_discord(item.value),
                "inline": len(item.value) <= INLINE_CHARS,
            }
            for item in view.fields
        ],
    }
    if view.link:
        embed["url"] = view.link
    return embed


def _discord_content(shown: Sequence[_View], notes: Sequence[UnsentNote]) -> tuple[str, list[str]]:
    title = _prefixed(shown, escape_discord)
    lines = _unsent_lines(notes, escape_discord)
    return title, _cap_lines(lines, DISCORD_CONTENT_LIMIT - utf16_len(title), utf16_len)


def _discord_size(payload: Rendering) -> int:
    return sum(
        utf16_len(embed["title"])
        + sum(utf16_len(item["name"]) + utf16_len(item["value"]) for item in embed["fields"])
        for embed in payload["embeds"]
    )


def _slack_note_lines(notes: Sequence[UnsentNote]) -> list[str]:
    return _cap_lines(_unsent_lines(notes, _slack_text), SLACK_SECTION_LIMIT)


def _slack_text(text: str) -> str:
    return escape_slack(defang(text))


def _teams_text(text: str) -> str:
    return escape_teams(defang(text))


def _slack_section(view: _View) -> Rendering:
    lines = [f"*{_slack_inert(view.heading)}* ({_slack_inert(view.state)})", view.time]
    if view.link:
        link = _slack_link(view.link)
        if len("\n".join([*lines, link])) <= SLACK_SECTION_LIMIT:
            lines.append(link)
    return {
        "type": "section",
        "text": {"type": "mrkdwn", "text": "\n".join(lines)},
        "fields": [
            {
                "type": "plain_text",
                "text": f"{item.name}: {_slack_text(item.value)}",
                "emoji": False,
            }
            for item in view.fields
        ],
    }


def _slack_inert(text: str) -> str:
    return _slack_text(text).translate(_SLACK_FORMATTING)


def _slack_link(url: str) -> str:
    return f"<{escape_slack(url).replace('|', '%7C')}|{_LINK_TEXT}>"


def _teams_container(view: _View, *, separated: bool) -> Rendering:
    facts = [{"title": item.name, "value": _teams_text(item.value)} for item in view.fields]
    facts.append({"title": "Time", "value": view.time})
    items: list[Rendering] = [
        {
            "type": "TextBlock",
            "text": f"**{_teams_text(view.heading)}** ({_teams_text(view.state)})",
            "wrap": True,
        },
        {"type": "FactSet", "facts": facts},
    ]
    if view.link:
        items.append(
            {
                "type": "ActionSet",
                "actions": [{"type": "Action.OpenUrl", "title": _LINK_TEXT, "url": view.link}],
            }
        )
    container: Rendering = {"type": "Container", "items": items}
    if separated:
        container["separator"] = True
        container["spacing"] = "Medium"
    return container
