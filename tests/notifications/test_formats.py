"""Renderers: field content, hygiene, limits, the fit rule and the generic body."""

import json
import re
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import fields, replace
from datetime import UTC, datetime
from typing import Any, Final

import pytest

from app.notifications import formats
from app.notifications.content import (
    MAX_EVENTS_PER_MESSAGE,
    NotificationEvent,
    UnsentNote,
    utf16_len,
)
from app.notifications.details import ALLOWED_DETAIL_KEYS, EventDetails, details_of
from app.notifications.formats import (
    DISCORD_CONTENT_LIMIT,
    DISCORD_EMBED_BUDGET,
    DISCORD_MAX_EMBEDS,
    DROP_ORDER,
    FIELD_ORDER,
    NTFY_BUDGET,
    SLACK_HEADER_LIMIT,
    SLACK_MAX_FIELDS,
    SLACK_SECTION_LIMIT,
    SUBJECT_PREFIX,
    TEAMS_BUDGET,
    TITLE_CHARS,
    DetailsBody,
    Fitted,
    discord_payload,
    email_message,
    gotify_payload,
    ntfy_message,
    slack_payload,
    teams_payload,
    webhook_body,
)
from tests.notification_support import maximal_event, sample_event

SENT_AT = datetime(2030, 1, 2, 3, 4, 5, tzinfo=UTC)
SENDER = "dockmin@example.test"
RECIPIENT = "ops@example.test"
DIGEST_BEFORE = "sha256:" + "ab" * 32
DIGEST_AFTER = "sha256:" + "cd" * 32
FIRST_ID = 1000
DISCORD_TITLE_LIMIT = 256
DISCORD_FIELDS_LIMIT = 25
DISCORD_NAME_LIMIT = 256
DISCORD_VALUE_LIMIT = 1024
SLACK_MAX_BLOCKS = 50
SLACK_FIELD_TEXT_LIMIT = 2000
EMAIL_LINE_LIMIT = 998
NOTE_COUNT = 30
WORD_JOINER = "\u2060"
LINK = "https://dockmin.example.test/activity/7"
SUPPLIED_URL = "https://evil.example/x"
DEFANGED_URL = f"https:/{WORD_JOINER}/evil.example/x"
NOTES = [UnsentNote("a_type", "Alpha", 3), UnsentNote("b_type", "Beta", 1)]
HOSTILE = "@everyone <@123> <!channel> *bold* [x](https://e) <at>x</at> ‮\x07​\x1b"
NEVER_DROPPED: Final = frozenset(
    {"Target", "Environment", "Automation", "Actor", "Reason", "Event"}
)
STRUCTURAL_LINES: Final = frozenset({"Time", "Link"})
ENTITIES: Final = re.compile(r"&(?:lt|gt|amp);")
SLACK_UNESCAPED: Final = re.compile(r"[<>&]")
DISCORD_UNESCAPED: Final = re.compile(r"(?<!\\)[*_~`|>#\[\]()<:@!]")
TEAMS_UNESCAPED: Final = re.compile(r"(?<!\\)[*_~`|>#\[\]()<]")

KINDS = ("webhook", "ntfy", "gotify", "discord", "slack", "teams", "email")
FIELD_KINDS = ("ntfy", "gotify", "discord", "slack", "teams", "email")
BUDGETS: Final = {"ntfy": NTFY_BUDGET, "discord": DISCORD_EMBED_BUDGET, "teams": TEAMS_BUDGET}
CAPS: Final = {
    "ntfy": MAX_EVENTS_PER_MESSAGE,
    "discord": DISCORD_MAX_EMBEDS,
    "teams": MAX_EVENTS_PER_MESSAGE,
}

RUN_FAILED = sample_event(
    id=11,
    type="automation_run_failed",
    label="Automation run failed",
    result="failure",
    run_id=42,
    details=EventDetails(reason="image_pull_failed"),
)
SERVICE_UPDATED = sample_event(
    id=12,
    type="service_updated",
    label="Service updated",
    target_type="service",
    target_name="api",
    details=EventDetails(
        image_before="app:1",
        image_after="app:2",
        digest_before=DIGEST_BEFORE,
        digest_after=DIGEST_AFTER,
    ),
)
PLAIN = sample_event()
BASE_NAMES = ["Target", "Environment", "Automation", "Actor"]
SHAPES = [
    pytest.param(RUN_FAILED, [*BASE_NAMES, "Reason", "Run", "Event"], id="failed-run"),
    pytest.param(SERVICE_UPDATED, [*BASE_NAMES, "Image", "Digest", "Event"], id="service-updated"),
    pytest.param(PLAIN, [*BASE_NAMES, "Event"], id="plain"),
]
PLANTED = {
    "password": "planted-password",
    "token": "planted-token",
    "message": "planted-message",
    "username": "planted-username",
    "identity": "planted-identity",
    "reason": "badpassword",
}
HOSTILE_EVENT = sample_event(
    label=HOSTILE,
    actor_name=HOSTILE,
    actor_rule=HOSTILE,
    target_name=HOSTILE,
    environment_name=HOSTILE,
    details=EventDetails(reference=HOSTILE, image_before=HOSTILE, image_after=HOSTILE),
)
HOSTILE_NOTES = [UnsentNote("hostile", HOSTILE, 2)]
LONG_NOTES = [UnsentNote(f"type_{n}", f"Label {n} " + "l" * 150, 5) for n in range(NOTE_COUNT)]
SHORT_NOTES = [UnsentNote(f"type_{n}", "x" * 20, 7) for n in range(NOTE_COUNT)]

type Render = Callable[[Sequence[NotificationEvent], Sequence[UnsentNote]], Fitted[Any]]


def ids(count: int) -> list[NotificationEvent]:
    return [maximal_event(id=FIRST_ID + number) for number in range(count)]


def heavy(char: str, count: int) -> list[NotificationEvent]:
    run = char * 160
    return [
        maximal_event(
            id=FIRST_ID + number,
            label=run,
            actor_name=run,
            actor_rule=run,
            target_name=run,
            environment_name=run,
            details=EventDetails(reference=run, image_before=run, image_after=run),
        )
        for number in range(count)
    ]


def renderers() -> dict[str, Render]:
    return {
        "webhook": lambda events, unsent: webhook_body("chat", events, SENT_AT, unsent=unsent),
        "ntfy": lambda events, unsent: ntfy_message(events, unsent=unsent),
        "gotify": lambda events, unsent: gotify_payload(events, unsent=unsent),
        "discord": lambda events, unsent: discord_payload(events, unsent=unsent),
        "slack": lambda events, unsent: slack_payload(events, unsent=unsent),
        "teams": lambda events, unsent: teams_payload(events, unsent=unsent),
        "email": lambda events, unsent: email_message(
            sender=SENDER, recipients=[RECIPIENT], events=events, sent_at=SENT_AT, unsent=unsent
        ),
    }


def render(
    kind: str, events: Sequence[NotificationEvent], unsent: Sequence[UnsentNote] = ()
) -> Fitted[Any]:
    return renderers()[kind](events, unsent)


def leaves(value: Any) -> list[str]:
    match value:
        case str():
            return [value]
        case dict():
            return [text for item in value.values() for text in leaves(item)]
        case list():
            return [text for item in value for text in leaves(item)]
        case _:
            return []


def strings_of(kind: str, fitted: Fitted[Any]) -> list[str]:
    rendering = fitted.rendering
    match kind:
        case "webhook":
            return leaves(json.loads(rendering))
        case "ntfy":
            return [rendering.title, rendering.body]
        case "email":
            return [str(rendering[name]) for name in ("From", "To", "Subject")] + [
                rendering.get_content()
            ]
        case _:
            return leaves(rendering)


def document_of(kind: str, fitted: Fitted[Any]) -> str:
    return "\n".join(strings_of(kind, fitted))


def stable_bytes(kind: str, fitted: Fitted[Any]) -> bytes:
    rendering = fitted.rendering
    match kind:
        case "webhook":
            return bytes(rendering)
        case "ntfy":
            return f"{rendering.title}\n{rendering.tags}\n{rendering.body}".encode()
        case "email":
            del rendering["Message-ID"]
            wire: bytes = rendering.as_bytes()
            return wire
        case _:
            compact = json.dumps(rendering, ensure_ascii=False, separators=(",", ":"))
            return compact.encode("utf-8")


def split_field(text: str) -> tuple[str, str]:
    name, _, value = text.partition(": ")
    return name, value


def text_blocks(text: str) -> list[list[tuple[str, str]]]:
    return [
        [
            split_field(line.strip())
            for line in block.splitlines()
            if line.startswith("  ") and split_field(line.strip())[0] not in STRUCTURAL_LINES
        ]
        for block in text.split("\n\n")
    ]


def field_blocks(kind: str, fitted: Fitted[Any]) -> list[list[tuple[str, str]]]:
    rendering = fitted.rendering
    match kind:
        case "ntfy":
            return text_blocks(rendering.body)
        case "gotify":
            return text_blocks(rendering["message"])
        case "email":
            return text_blocks(rendering.get_content())
        case "discord":
            return [
                [(item["name"], item["value"]) for item in embed["fields"]]
                for embed in rendering["embeds"]
            ]
        case "slack":
            return [
                [split_field(item["text"]) for item in block["fields"]]
                for block in rendering["blocks"]
                if "fields" in block
            ]
        case _:
            body = rendering["attachments"][0]["content"]["body"]
            return [
                [
                    (fact["title"], fact["value"])
                    for item in container["items"]
                    if item["type"] == "FactSet"
                    for fact in item["facts"]
                    if fact["title"] != "Time"
                ]
                for container in body
                if container["type"] == "Container"
            ]


def names_per_event(kind: str, fitted: Fitted[Any]) -> list[list[str]]:
    return [[name for name, _ in block] for block in field_blocks(kind, fitted)]


def size_of(kind: str, fitted: Fitted[Any]) -> int:
    rendering = fitted.rendering
    match kind:
        case "ntfy":
            return len(rendering.body.encode("utf-8"))
        case "discord":
            return sum(
                utf16_len(embed["title"])
                + sum(
                    utf16_len(item["name"]) + utf16_len(item["value"]) for item in embed["fields"]
                )
                for embed in rendering["embeds"]
            )
        case _:
            compact = json.dumps(rendering, ensure_ascii=False, separators=(",", ":"))
            return len(compact.encode("utf-16-le"))


ABSENT_FROM_MAXIMAL: Final = frozenset({"Exit code"})
MAXIMAL_DROP_ORDER: Final = tuple(name for name in DROP_ORDER if name not in ABSENT_FROM_MAXIMAL)


def assert_fit_discipline(names: list[list[str]]) -> None:
    dropped = [len(set(MAXIMAL_DROP_ORDER) - set(shown)) for shown in names]
    prefixes = [set(MAXIMAL_DROP_ORDER[:count]) for count in dropped]
    assert [set(MAXIMAL_DROP_ORDER) - set(shown) for shown in names] == prefixes
    assert dropped == sorted(dropped)
    assert max(dropped) - min(dropped) <= 1
    assert all(set(shown) >= NEVER_DROPPED for shown in names)


def control_characters(text: str) -> list[str]:
    return [
        char
        for char in text.replace("\n", "")
        if char != WORD_JOINER and unicodedata.category(char) in {"Cc", "Cf", "Cs", "Co", "Cn"}
    ]


@pytest.mark.parametrize("kind", FIELD_KINDS)
@pytest.mark.parametrize(("shown", "names"), SHAPES)
def test_each_event_shape_carries_exactly_its_own_non_empty_fields(
    kind: str, shown: NotificationEvent, names: list[str]
) -> None:
    [block] = field_blocks(kind, render(kind, [shown]))

    assert [name for name, _ in block] == names
    assert all(value for _, value in block)


def test_a_failed_run_puts_reason_run_and_event_in_separate_fields() -> None:
    [block] = field_blocks("ntfy", render("ntfy", [RUN_FAILED]))

    assert dict(block) == {
        "Target": "container web",
        "Environment": "prod",
        "Automation": "nightly",
        "Actor": "container-updater",
        "Reason": "image_pull_failed",
        "Run": "42",
        "Event": "11",
    }


def test_a_service_update_shows_image_and_digest_each_as_one_before_and_after_field() -> None:
    [block] = field_blocks("ntfy", render("ntfy", [SERVICE_UPDATED]))

    shown = dict(block)
    assert shown["Image"] == "app:1 → app:2"
    assert shown["Digest"] == f"{DIGEST_BEFORE} → {DIGEST_AFTER}"


def test_a_role_change_and_an_address_are_fields_of_their_own() -> None:
    changed = sample_event(
        details=EventDetails(
            role_before="standard", role_after="administrator", address="192.0.2.7"
        )
    )

    [block] = field_blocks("ntfy", render("ntfy", [changed]))

    shown = dict(block)
    assert (shown["Role"], shown["Address"]) == ("standard → administrator", "192.0.2.7")


def test_an_exit_code_is_a_field_after_the_reason_and_a_webhook_detail() -> None:
    exited = sample_event(
        type="container_exited",
        details=EventDetails(reason="oom", exit_code="137, out of memory", reference="web-1"),
    )

    [block] = field_blocks("ntfy", render("ntfy", [exited]))

    names = [name for name, _ in block]
    assert names.index("Exit code") == names.index("Reason") + 1
    assert dict(block)["Exit code"] == "137, out of memory"
    [rendered] = webhook_events([exited])["events"]
    assert rendered["details"]["exit_code"] == "137, out of memory"


def test_the_exit_code_field_is_dropped_after_the_reference_and_before_the_run() -> None:
    assert DROP_ORDER.index("Exit code") == DROP_ORDER.index("Reference") + 1
    assert DROP_ORDER.index("Exit code") + 1 == DROP_ORDER.index("Run")


@pytest.mark.parametrize("kind", KINDS)
def test_a_detail_key_outside_the_allow_list_never_reaches_any_kind(kind: str) -> None:
    refused = sample_event(
        type="sign_in_refused",
        label="Sign-in refused",
        result="failure",
        details=details_of("sign_in_refused", PLANTED),
    )
    planted_values = [value for key, value in PLANTED.items() if key not in ALLOWED_DETAIL_KEYS]

    document = document_of(kind, render(kind, [refused]))

    assert [value for value in planted_values if value in document] == []
    assert "badpassword" in document


@pytest.mark.parametrize("kind", ("discord", "slack", "teams"))
def test_chat_kinds_render_a_hostile_value_inert_in_the_title_and_every_field(kind: str) -> None:
    fitted = render(kind, [HOSTILE_EVENT], HOSTILE_NOTES)

    assert control_characters(document_of(kind, fitted)) == []
    assert chat_inert(kind, fitted) == []


def chat_inert(kind: str, fitted: Fitted[Any]) -> list[str]:
    rendering = fitted.rendering
    match kind:
        case "discord":
            embeds = rendering["embeds"]
            texts = [rendering["content"].replace(SUBJECT_PREFIX, "")]
            texts += [embed["title"] for embed in embeds]
            texts += [item["value"] for embed in embeds for item in embed["fields"]]
            return [text for text in texts if DISCORD_UNESCAPED.search(text)]
        case "slack":
            texts = [ENTITIES.sub("", text) for text in leaves(rendering)]
            return [text for text in texts if SLACK_UNESCAPED.search(text)]
        case _:
            body = rendering["attachments"][0]["content"]["body"]
            texts = [body[0]["text"].replace(SUBJECT_PREFIX, "")]
            texts += [body[-1]["text"]]
            for container in body[1:-1]:
                texts.append(container["items"][0]["text"].removeprefix("**").split("** (")[0])
                texts += [fact["value"] for fact in container["items"][1]["facts"][:-1]]
            return [text for text in texts if TEAMS_UNESCAPED.search(text)]


@pytest.mark.parametrize("kind", KINDS)
def test_control_and_bidi_characters_are_removed_from_every_kind(kind: str) -> None:
    fitted = render(kind, [HOSTILE_EVENT], HOSTILE_NOTES)

    assert control_characters(document_of(kind, fitted)) == []


@pytest.mark.parametrize("events", [ids(1), ids(MAX_EVENTS_PER_MESSAGE)], ids=["one", "twenty"])
def test_a_discord_message_of_maximal_events_stays_inside_every_limit(
    events: list[NotificationEvent],
) -> None:
    fitted = discord_payload(events, unsent=LONG_NOTES)

    embeds = fitted.rendering["embeds"]
    assert 1 <= len(embeds) <= DISCORD_MAX_EMBEDS
    assert fitted.carried == len(embeds)
    assert all(utf16_len(embed["title"]) <= DISCORD_TITLE_LIMIT for embed in embeds)
    assert all(len(embed["fields"]) <= DISCORD_FIELDS_LIMIT for embed in embeds)
    assert all(
        utf16_len(item["name"]) <= DISCORD_NAME_LIMIT
        and utf16_len(item["value"]) <= DISCORD_VALUE_LIMIT
        for embed in embeds
        for item in embed["fields"]
    )
    assert size_of("discord", fitted) <= DISCORD_EMBED_BUDGET
    assert utf16_len(fitted.rendering["content"]) <= DISCORD_CONTENT_LIMIT


def test_a_discord_message_whose_escapes_double_every_character_stays_inside_the_limits() -> None:
    fitted = discord_payload(heavy("*", MAX_EVENTS_PER_MESSAGE), unsent=LONG_NOTES)

    embeds = fitted.rendering["embeds"]
    assert all(len(embed["title"]) <= DISCORD_TITLE_LIMIT for embed in embeds)
    assert all(
        len(item["value"]) <= DISCORD_VALUE_LIMIT for embed in embeds for item in embed["fields"]
    )
    assert size_of("discord", fitted) <= DISCORD_EMBED_BUDGET
    assert len(fitted.rendering["content"]) <= DISCORD_CONTENT_LIMIT


@pytest.mark.parametrize("char", ["<", "😀"], ids=["escaped-to-four", "wide"])
def test_a_slack_message_of_maximal_events_stays_inside_every_limit(char: str) -> None:
    fitted = slack_payload(heavy(char, MAX_EVENTS_PER_MESSAGE), unsent=LONG_NOTES)

    blocks = fitted.rendering["blocks"]
    sections = [block for block in blocks if block["type"] == "section"]
    assert len(blocks) <= SLACK_MAX_BLOCKS
    assert utf16_len(blocks[0]["text"]["text"]) <= SLACK_HEADER_LIMIT
    assert all(len(section["text"]["text"]) <= SLACK_SECTION_LIMIT for section in sections)
    assert all(len(section.get("fields", [])) <= SLACK_MAX_FIELDS for section in sections)
    assert all(
        len(item["text"]) <= SLACK_FIELD_TEXT_LIMIT
        for section in sections
        for item in section.get("fields", [])
    )
    assert fitted.carried == MAX_EVENTS_PER_MESSAGE


def test_a_slack_section_of_twelve_fields_loses_address_and_role_to_stay_at_ten() -> None:
    [names] = names_per_event("slack", slack_payload([maximal_event()]))

    assert names == [
        name for name in FIELD_ORDER if name not in {"Address", "Role", *ABSENT_FROM_MAXIMAL}
    ]
    assert len(names) == SLACK_MAX_FIELDS


@pytest.mark.parametrize("kind", ("ntfy", "discord", "teams"))
@pytest.mark.parametrize("count", [1, MAX_EVENTS_PER_MESSAGE])
def test_maximal_events_fit_the_budget_and_a_single_one_is_never_held_back(
    kind: str, count: int
) -> None:
    fitted = render(kind, ids(count))

    assert size_of(kind, fitted) <= BUDGETS[kind]
    assert 1 <= fitted.carried <= min(count, CAPS[kind])


@pytest.mark.parametrize("kind", ("ntfy", "discord", "teams"))
@pytest.mark.parametrize("count", [1, 2, 4, MAX_EVENTS_PER_MESSAGE])
def test_optional_fields_are_dropped_in_the_fixed_order_before_any_event_is_held_back(
    kind: str, count: int
) -> None:
    fitted = render(kind, ids(count))

    names = names_per_event(kind, fitted)
    assert_fit_discipline(names)
    assert len(names) == fitted.carried


@pytest.mark.parametrize("kind", ("ntfy", "discord", "teams"))
def test_a_message_that_holds_events_back_carries_the_leading_ones_in_order(kind: str) -> None:
    events = ids(MAX_EVENTS_PER_MESSAGE)

    fitted = render(kind, events)

    shown = [dict(block)["Event"] for block in field_blocks(kind, fitted)]
    assert shown == [str(event.id) for event in events[: fitted.carried]]
    assert fitted.carried < MAX_EVENTS_PER_MESSAGE


def test_an_ntfy_message_within_the_budget_keeps_every_field_of_every_event() -> None:
    fitted = ntfy_message([SERVICE_UPDATED, RUN_FAILED])

    assert fitted.carried == 2
    assert names_per_event("ntfy", fitted) == [
        [*BASE_NAMES, "Image", "Digest", "Event"],
        [*BASE_NAMES, "Reason", "Run", "Event"],
    ]


def test_unsent_lines_are_trimmed_last_when_one_event_with_no_optional_field_still_overflows() -> (
    None
):
    fitted = ntfy_message([maximal_event()], unsent=SHORT_NOTES)

    body = fitted.rendering.body
    names = names_per_event("ntfy", fitted)[0]
    assert fitted.carried == 1
    assert len(body.encode("utf-8")) <= NTFY_BUDGET
    assert_fit_discipline([names])
    assert 0 < body.count("events not sent") < NOTE_COUNT


@pytest.mark.parametrize("kind", ("discord", "slack", "teams", "ntfy", "gotify", "email"))
def test_an_unsent_note_is_rendered_as_a_line_in_every_text_kind(kind: str) -> None:
    note = UnsentNote("update_applied", "Update applied", 3)

    document = document_of(kind, render(kind, [PLAIN], [note]))

    assert "3 more Update applied events not sent" in document


@pytest.mark.parametrize("kind", KINDS)
def test_two_renderings_of_the_same_events_are_byte_identical(kind: str) -> None:
    events = [maximal_event(id=1), RUN_FAILED, SERVICE_UPDATED, PLAIN]
    notes = [UnsentNote("update_applied", "Update applied", 3)]

    first = stable_bytes(kind, render(kind, events, notes))
    second = stable_bytes(kind, render(kind, events, notes))

    assert first == second


def test_an_email_has_no_wire_line_of_998_octets_or_more_whatever_the_fields_hold() -> None:
    message = email_message(
        sender=SENDER,
        recipients=[RECIPIENT],
        events=ids(MAX_EVENTS_PER_MESSAGE),
        sent_at=SENT_AT,
        unsent=LONG_NOTES,
    ).rendering

    wire = message.as_bytes(policy=message.policy.clone(linesep="\r\n"))
    assert max(len(line) for line in wire.split(b"\r\n")) < EMAIL_LINE_LIMIT


WEBHOOK_BODY_KEYS = {"schema_version", "sent_at", "channel", "events", "not_sent"}
BASELINE_EVENT_KEYS = {
    "id",
    "type",
    "label",
    "result",
    "actor",
    "target",
    "environment",
    "time",
    "link",
}
ADDED_EVENT_KEYS = {"run_id", "reason", "details"}


def webhook_events(shown: Sequence[NotificationEvent]) -> dict[str, Any]:
    body: dict[str, Any] = json.loads(webhook_body("chat", shown, SENT_AT).rendering)
    return body


def test_the_generic_body_adds_only_the_documented_keys_to_a_full_event() -> None:
    rich = replace(SERVICE_UPDATED, target_id="svc-9", run_id=42)

    body = webhook_events([rich])

    [rendered] = body["events"]
    assert set(body) == WEBHOOK_BODY_KEYS and body["schema_version"] == 1
    assert set(rendered) == BASELINE_EVENT_KEYS | ADDED_EVENT_KEYS
    assert set(rendered["target"]) == {"type", "name", "id"}
    assert set(rendered["actor"]) == {"type", "name", "rule"}
    assert set(rendered["environment"]) == {"id", "name"}


def test_the_generic_body_keeps_the_values_of_the_existing_keys_when_new_ones_are_added() -> None:
    rich = replace(SERVICE_UPDATED, target_id="svc-9", run_id=42)
    plain = replace(rich, target_id=None, run_id=None, details=EventDetails())

    [with_extras] = webhook_events([rich])["events"]
    [without] = webhook_events([plain])["events"]

    kept = BASELINE_EVENT_KEYS - {"target"}
    assert {key: with_extras[key] for key in kept} == {key: without[key] for key in kept}
    assert with_extras["target"]["name"] == without["target"]["name"]


def test_the_generic_body_carries_target_id_run_reason_and_the_other_details() -> None:
    both = replace(
        RUN_FAILED,
        target_id="svc-9",
        details=replace(
            RUN_FAILED.details, image_before="app:1", image_after="app:2", address="192.0.2.7"
        ),
    )

    [rendered] = webhook_events([both])["events"]

    assert rendered["target"]["id"] == "svc-9"
    assert (rendered["run_id"], rendered["reason"]) == (42, "image_pull_failed")
    assert rendered["details"] == {
        "image_before": "app:1",
        "image_after": "app:2",
        "address": "192.0.2.7",
    }


def test_the_generic_body_details_use_only_the_allow_listed_field_names() -> None:
    wide = maximal_event()

    [rendered] = webhook_events([wide])["events"]

    allowed = {item.name for item in fields(EventDetails)} - {"reason"}
    assert set(rendered["details"]) <= allowed
    assert rendered["details"]["role_before"] == "administrator"


def test_the_generic_body_lists_each_unsent_type_with_its_label_and_count() -> None:
    notes = [UnsentNote("update_applied", "Update applied", 3), UnsentNote("b_type", "B", 1)]

    body = json.loads(webhook_body("chat", [PLAIN], SENT_AT, unsent=notes).rendering)

    assert body["not_sent"] == [
        {"type": "update_applied", "label": "Update applied", "count": 3},
        {"type": "b_type", "label": "B", "count": 1},
    ]


def test_slack_section_leaves_no_mrkdwn_formatting_character_from_the_label_active() -> None:
    label = "a*b_c~d`e"

    payload = slack_payload([sample_event(label=label)]).rendering
    section = next(block for block in payload["blocks"] if block["type"] == "section")
    first_line = section["text"]["text"].split("\n")[0]

    assert first_line.startswith("*") and first_line.count("*") == 2
    assert not set("_~`") & set(first_line)


@pytest.mark.parametrize("kind", KINDS)
def test_every_unsent_note_is_reported_when_the_rendering_shows_all_of_them(kind: str) -> None:
    fitted = render(kind, [PLAIN], NOTES)

    assert fitted.reported == tuple(NOTES)


@pytest.mark.parametrize(
    ("kind", "events", "notes"),
    [
        pytest.param("discord", ids(1), LONG_NOTES, id="discord-content"),
        pytest.param("slack", ids(1), LONG_NOTES, id="slack-section"),
        pytest.param("ntfy", [maximal_event()], SHORT_NOTES, id="ntfy-budget"),
    ],
)
def test_only_the_unsent_notes_left_in_the_rendering_are_reported(
    kind: str, events: list[NotificationEvent], notes: list[UnsentNote]
) -> None:
    fitted = render(kind, events, notes)

    shown = document_of(kind, fitted).count("events not sent")
    assert 0 < shown < NOTE_COUNT
    assert fitted.reported == tuple(notes[:shown])


def test_discord_keeps_its_unsent_notes_when_an_event_alone_exceeds_the_embed_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(formats, "DISCORD_EMBED_BUDGET", 10)

    fitted = discord_payload([PLAIN], unsent=NOTES)

    assert fitted.carried == 1
    assert fitted.reported == tuple(NOTES)
    assert fitted.rendering["content"].count("events not sent") == len(NOTES)


def test_a_discord_embed_budget_counts_utf16_units_not_code_points() -> None:
    fitted = discord_payload(ids(DISCORD_MAX_EMBEDS))

    code_points = sum(
        len(embed["title"])
        + sum(len(item["name"]) + len(item["value"]) for item in embed["fields"])
        for embed in fitted.rendering["embeds"]
    )
    assert code_points < size_of("discord", fitted) <= DISCORD_EMBED_BUDGET


def test_a_slack_header_of_wide_characters_is_cut_to_the_limit_in_utf16_units() -> None:
    fitted = slack_payload([sample_event(label="\U0001f600" * TITLE_CHARS)])

    header = fitted.rendering["blocks"][0]["text"]["text"]
    assert utf16_len(header) <= SLACK_HEADER_LIMIT
    assert utf16_len(header) >= SLACK_HEADER_LIMIT - 1


@pytest.mark.parametrize("kind", ("ntfy", "gotify", "slack", "teams", "email"))
def test_a_scheme_separator_in_a_supplied_value_is_defanged_and_the_real_link_is_not(
    kind: str,
) -> None:
    event = sample_event(actor_rule=SUPPLIED_URL, target_name=SUPPLIED_URL, link=LINK)

    text = document_of(kind, render(kind, [event], [UnsentNote("a_type", SUPPLIED_URL, 2)]))

    assert SUPPLIED_URL not in text
    assert DEFANGED_URL in text
    assert LINK in text


@pytest.mark.parametrize("kind", ("webhook", "discord"))
def test_a_scheme_separator_is_left_alone_where_the_kind_cannot_auto_link(kind: str) -> None:
    text = document_of(kind, render(kind, [sample_event(target_name=SUPPLIED_URL)]))

    assert WORD_JOINER not in text


@pytest.mark.parametrize("kind", FIELD_KINDS)
def test_an_anonymous_actor_is_named_anonymous_in_every_text_kind(kind: str) -> None:
    event = sample_event(actor_type="anonymous", actor_name="203.0.113.9", actor_rule=None)

    assert ("Actor", "anonymous") in field_blocks(kind, render(kind, [event]))[0]


def test_the_generic_body_carries_an_anonymous_actor_type() -> None:
    event = sample_event(actor_type="anonymous", actor_name="203.0.113.9")

    actor = webhook_events([event])["events"][0]["actor"]

    assert actor["type"] == "anonymous"


@pytest.mark.parametrize(
    ("details", "name", "value"),
    [
        pytest.param(EventDetails(image_after="app:2"), "Image", "after: app:2", id="image-after"),
        pytest.param(
            EventDetails(image_before="app:1"), "Image", "before: app:1", id="image-before"
        ),
        pytest.param(
            EventDetails(digest_before=DIGEST_BEFORE),
            "Digest",
            f"before: {DIGEST_BEFORE}",
            id="digest-before",
        ),
        pytest.param(
            EventDetails(digest_after=DIGEST_AFTER),
            "Digest",
            f"after: {DIGEST_AFTER}",
            id="digest-after",
        ),
        pytest.param(
            EventDetails(role_before="standard"), "Role", "before: standard", id="role-before"
        ),
        pytest.param(
            EventDetails(role_after="administrator"),
            "Role",
            "after: administrator",
            id="role-after",
        ),
        pytest.param(
            EventDetails(image_before="app:1", image_after="app:2"),
            "Image",
            "app:1 \u2192 app:2",
            id="both",
        ),
    ],
)
def test_a_pair_with_one_side_shows_that_value_labelled_and_a_full_pair_shows_both(
    details: EventDetails, name: str, value: str
) -> None:
    fitted = ntfy_message([sample_event(details=details)])

    assert (name, value) in field_blocks("ntfy", fitted)[0]


@pytest.mark.parametrize("kind", ("ntfy", "discord", "teams"))
def test_events_kept_after_holding_some_back_regain_the_optional_fields_that_now_fit(
    kind: str,
) -> None:
    fitted = render(kind, ids(MAX_EVENTS_PER_MESSAGE))

    assert fitted.carried < min(MAX_EVENTS_PER_MESSAGE, CAPS[kind])
    assert all(set(DROP_ORDER) & set(shown) for shown in names_per_event(kind, fitted))


@pytest.mark.parametrize("kind", ("ntfy", "discord", "teams"))
@pytest.mark.parametrize("count", [2, 4, MAX_EVENTS_PER_MESSAGE])
def test_a_message_holds_back_an_event_only_when_one_more_would_not_fit_stripped(
    kind: str, count: int
) -> None:
    events = ids(count)
    fitted = render(kind, events)
    held_back = fitted.carried < min(count, CAPS[kind])

    assert not held_back or render(kind, events[: fitted.carried + 1]).carried == fitted.carried


def test_the_generic_body_details_schema_lists_every_detail_field_but_the_reason() -> None:
    expected = {item.name for item in fields(EventDetails)} - {"reason"}

    assert set(DetailsBody.__annotations__) == expected
