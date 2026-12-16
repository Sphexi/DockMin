"""Renderers: field content, hygiene, limits, the fit rule and the generic body."""

import json
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import fields, replace
from typing import Any, Final

import pytest

from app.notifications import formats
from app.notifications.content import (
    MAX_EVENTS_PER_MESSAGE,
    MAX_OUTPUT_CHARS,
    NotificationEvent,
    UnsentNote,
    utf16_len,
)
from app.notifications.details import EventDetails
from app.notifications.facts import Fact
from app.notifications.formats import (
    DISCORD_CONTENT_LIMIT,
    DISCORD_EMBED_BUDGET,
    DISCORD_MAX_EMBEDS,
    DISCORD_MAX_FIELDS,
    FENCED_LIMIT,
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
    ntfy_message,
    slack_payload,
    webhook_body,
)
from tests.notification_support import (
    FIELD_KINDS,
    KINDS,
    RECIPIENT,
    SENDER,
    SENT_AT,
    WIDE_CHAR,
    document_of,
    leaves,
    maximal_event,
    render,
    sample_event,
)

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
HOSTILE = "```@everyone <@123> <!channel> *bold* [x](https://e) <at>x</at> ‮\x07​\x1b"
HOSTILE_OUTPUT = f"{HOSTILE}\n```\n# heading\n{HOSTILE}"
NEVER_DROPPED: Final = frozenset({"Container", "Environment", "Automation", "Event"})
STRUCTURAL_LINES: Final = frozenset({"Time", "Link"})
FIELD_LINE: Final = re.compile(r"  ([^ :][^:]*):(?: (.*))?")
FENCE: Final = re.compile(r"(?:Output:\n)?```\n([^`]*)\n```")
ENTITIES: Final = re.compile(r"&(?:lt|gt|amp);")
SLACK_UNESCAPED: Final = re.compile(r"[<>&]")
DISCORD_UNESCAPED: Final = re.compile(r"(?<!\\)[*_~`|>#\[\]()<:@!]")
TEAMS_UNESCAPED: Final = re.compile(r"(?<!\\)[*_~`|>#\[\]()<]")

BUDGETS: Final = {"ntfy": NTFY_BUDGET, "discord": DISCORD_EMBED_BUDGET, "teams": TEAMS_BUDGET}
CAPS: Final = {
    "ntfy": MAX_EVENTS_PER_MESSAGE,
    "discord": DISCORD_MAX_EMBEDS,
    "teams": MAX_EVENTS_PER_MESSAGE,
}

FIXED_PARTS: Final = (
    "id",
    "headline",
    "label",
    "why",
    "link",
    "tone",
    "result",
    "actor_rule",
    "target_name",
    "environment_name",
    "output",
)

RUN_FAILED = sample_event(
    id=11,
    type="automation_run_failed",
    label="Automation run failed",
    result="failure",
    run_id=42,
    headline="nightly failed",
    why="The image could not be pulled",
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
BASE_NAMES = ["Container", "Environment", "Automation"]
SERVICE_NAMES = ["Service", "Environment", "Automation", "Image id", "Digest", "Event"]
SHAPES = [
    pytest.param(RUN_FAILED, [*BASE_NAMES, "Run", "Event"], id="failed-run"),
    pytest.param(SERVICE_UPDATED, SERVICE_NAMES, id="service-updated"),
    pytest.param(PLAIN, [*BASE_NAMES, "Event"], id="plain"),
]
HOSTILE_EVENT = sample_event(
    label=HOSTILE,
    actor_name=HOSTILE,
    actor_rule=HOSTILE,
    target_name=HOSTILE,
    environment_name=HOSTILE,
    headline=HOSTILE,
    why=HOSTILE,
    check=HOSTILE,
    earlier=HOSTILE,
    output=HOSTILE_OUTPUT,
    facts=(Fact("note", HOSTILE, HOSTILE, HOSTILE),),
    details=EventDetails(reference=HOSTILE, image_before=HOSTILE, image_after=HOSTILE),
)
HOSTILE_NOTES = [UnsentNote("hostile", HOSTILE, 2)]
LONG_NOTES = [UnsentNote(f"type_{n}", f"Label {n} " + "l" * 150, 5) for n in range(NOTE_COUNT)]
SHORT_NOTES = [UnsentNote(f"type_{n}", "x" * 20, 7) for n in range(NOTE_COUNT)]


def ids(count: int) -> list[NotificationEvent]:
    return [maximal_event(id=FIRST_ID + number) for number in range(count)]


def heavy(char: str, count: int) -> list[NotificationEvent]:
    run = char * 160
    return [
        maximal_event(
            id=FIRST_ID + number,
            headline=run,
            why=run * 2,
            output="",
            actor_type="user",
            actor_name=run,
            actor_rule=run,
            target_name=run,
            environment_name=run,
            details=EventDetails(reference=run, image_before=run, image_after=run),
        )
        for number in range(count)
    ]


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
    found = [
        [line for line in map(FIELD_LINE.fullmatch, block.splitlines()) if line is not None]
        for block in text.split("\n\n")
    ]
    return [
        [(line[1], line[2] or "") for line in block if line[1] not in STRUCTURAL_LINES]
        for block in found
    ]


def teams_fields(container: Any) -> list[tuple[str, str]]:
    facts = [
        (fact["title"], fact["value"])
        for item in container["items"]
        if item["type"] == "FactSet"
        for fact in item["facts"]
        if fact["title"] != "Time"
    ]
    literal = [("Output", item["text"]) for item in container["items"] if "fontType" in item]
    return facts + literal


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
            return [teams_fields(item) for item in body if item["type"] == "Container"]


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
                + utf16_len(embed.get("description", ""))
                + sum(
                    utf16_len(item["name"]) + utf16_len(item["value"]) for item in embed["fields"]
                )
                for embed in rendering["embeds"]
            )
        case _:
            compact = json.dumps(rendering, ensure_ascii=False, separators=(",", ":"))
            return len(compact.encode("utf-16-le"))


DROPPED_FIRST_TO_LAST: Final = (
    "Services",
    "Address",
    "Role",
    "Digest",
    "Image id",
    "Run",
    "Earlier",
    "Exit code",
    "Image",
    "Check",
    "Output",
)


def assert_fit_discipline(names: list[list[str]]) -> None:
    dropped = [len(set(DROPPED_FIRST_TO_LAST) - set(shown)) for shown in names]
    prefixes = [set(DROPPED_FIRST_TO_LAST[:count]) for count in dropped]
    assert [set(DROPPED_FIRST_TO_LAST) - set(shown) for shown in names] == prefixes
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


def test_a_failed_run_shows_the_reason_under_the_title_and_run_and_event_as_fields() -> None:
    fitted = ntfy_message([RUN_FAILED])

    [block] = field_blocks("ntfy", fitted)
    assert fitted.rendering.title == "dockmin: nightly failed"
    assert fitted.rendering.body.splitlines()[:2] == [
        "nightly failed",
        "The image could not be pulled",
    ]
    assert dict(block) == {
        "Container": "web",
        "Environment": "prod",
        "Automation": "nightly",
        "Run": "42",
        "Event": "11",
    }


def test_a_service_update_shows_image_id_and_digest_each_as_one_before_and_after_field() -> None:
    [block] = field_blocks("ntfy", render("ntfy", [SERVICE_UPDATED]))

    shown = dict(block)
    assert shown["Image id"] == "app:1 → app:2"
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


def test_an_exit_code_is_a_field_and_a_webhook_detail() -> None:
    exited = sample_event(details=EventDetails(exit_code="137, out of memory"))

    [block] = field_blocks("ntfy", render("ntfy", [exited]))
    [rendered] = webhook_events([exited])["events"]

    assert dict(block)["Exit code"] == "137, out of memory"
    assert rendered["details"]["exit_code"] == "137, out of memory"


@pytest.mark.parametrize(
    ("kind", "budget"),
    [("ntfy", "NTFY_BUDGET"), ("discord", "DISCORD_EMBED_BUDGET"), ("teams", "TEAMS_BUDGET")],
)
def test_the_output_is_the_last_optional_field_a_message_over_its_budget_loses(
    kind: str, budget: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    only_output = sample_event(output="boom")
    full = maximal_event(**{name: getattr(only_output, name) for name in FIXED_PARTS})
    monkeypatch.setattr(formats, budget, size_of(kind, render(kind, [only_output])))

    fitted = render(kind, [full])

    assert names_per_event(kind, fitted) == [[*BASE_NAMES, "Event", "Output"]]


@pytest.mark.parametrize("kind", FIELD_KINDS)
def test_withheld_output_is_replaced_by_a_line_that_says_where_to_read_it(kind: str) -> None:
    document = document_of(kind, render(kind, [sample_event(output_withheld=True)]))

    assert "Output recorded; open the event to read it" in document


@pytest.mark.parametrize(
    ("tone", "color", "tag"),
    [
        ("ok", 0x2ECC71, "white_check_mark"),
        ("warn", 0xF39C12, "warning"),
        ("danger", 0xE74C3C, "x"),
        ("info", 0x3498DB, "information_source"),
    ],
)
def test_the_colour_and_the_tag_follow_the_tone_and_not_the_result(
    tone: str, color: int, tag: str
) -> None:
    event = sample_event(tone=tone, result="success")

    assert discord_payload([event]).rendering["embeds"][0]["color"] == color
    assert ntfy_message([event]).rendering.tags == tag


@pytest.mark.parametrize("kind", ("discord", "slack", "teams"))
def test_chat_kinds_render_a_hostile_value_inert_in_the_title_and_every_field(kind: str) -> None:
    fitted = render(kind, [HOSTILE_EVENT], HOSTILE_NOTES)

    assert control_characters(document_of(kind, fitted)) == []
    assert chat_inert(kind, fitted) == []


def without_fences(texts: list[str]) -> list[str]:
    return [text for text in texts if FENCE.fullmatch(text) is None]


def chat_inert(kind: str, fitted: Fitted[Any]) -> list[str]:
    rendering = fitted.rendering
    match kind:
        case "discord":
            [embed] = rendering["embeds"]
            texts = [rendering["content"].replace(SUBJECT_PREFIX, "")]
            texts += [embed["title"], embed["description"]]
            texts += [item["name"] for item in embed["fields"]]
            texts += without_fences([item["value"] for item in embed["fields"]])
            return [text for text in texts if DISCORD_UNESCAPED.search(text)]
        case "slack":
            texts = [ENTITIES.sub("", text) for text in leaves(rendering)]
            return [text for text in texts if SLACK_UNESCAPED.search(text)]
        case _:
            heading, container, notes = rendering["attachments"][0]["content"]["body"]
            texts = [heading["text"].replace(SUBJECT_PREFIX, ""), notes["text"]]
            texts += [
                item["text"].removeprefix("**").removesuffix("**")
                for item in container["items"]
                if item["type"] == "TextBlock"
            ]
            texts += [text for field in teams_fields(container) for text in field]
            return [text for text in texts if TEAMS_UNESCAPED.search(text)]


def test_backticks_in_the_output_cannot_close_its_block_on_discord_or_slack() -> None:
    [embed] = discord_payload([HOSTILE_EVENT]).rendering["embeds"]
    section = slack_payload([HOSTILE_EVENT]).rendering["blocks"][-1]["text"]["text"]

    assert FENCE.fullmatch(embed["fields"][-1]["value"]) is not None
    assert FENCE.fullmatch(section[section.index("Output:") :]) is not None


@pytest.mark.parametrize("kind", ("ntfy", "gotify", "email"))
def test_output_cannot_imitate_a_field_of_a_plain_text_message(kind: str) -> None:
    event = sample_event(output="boom\n  Container: other\n\nAnother event")

    [block] = field_blocks(kind, render(kind, [event]))

    assert [name for name, _ in block] == [*BASE_NAMES, "Event", "Output"]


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
    events = [replace(event, output=char * 512) for event in heavy(char, MAX_EVENTS_PER_MESSAGE)]

    fitted = slack_payload(events, unsent=LONG_NOTES)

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


@pytest.mark.parametrize("char", ["<", "`", WIDE_CHAR], ids=["escaped-to-four", "fence", "wide"])
def test_the_longest_output_stays_inside_the_slack_section_and_the_discord_field(char: str) -> None:
    event = maximal_event(output=char * MAX_OUTPUT_CHARS)

    literal = slack_payload([event]).rendering["blocks"][-1]["text"]["text"]
    value = discord_payload([event]).rendering["embeds"][0]["fields"][-1]["value"]

    assert "\nOutput:\n```" in literal and len(literal) <= SLACK_SECTION_LIMIT
    assert FENCED_LIMIT // 2 < utf16_len(value) <= DISCORD_VALUE_LIMIT


def test_a_discord_embed_never_holds_more_fields_than_discord_accepts() -> None:
    facts = tuple(Fact(f"key_{n}", f"Key {n}", "1", 1) for n in range(40))

    [embed] = discord_payload([maximal_event(facts=facts)]).rendering["embeds"]

    assert len(embed["fields"]) <= DISCORD_MAX_FIELDS
    assert embed["fields"][-1]["name"] == "Output"


def test_an_ntfy_message_that_cannot_lose_more_fields_is_cut_to_the_limit() -> None:
    event = maximal_event(why=WIDE_CHAR * 300)

    body = ntfy_message([event]).rendering.body

    assert len(body.encode("utf-8")) <= NTFY_BUDGET


def test_a_slack_section_keeps_ten_fields_and_loses_the_first_ones_in_the_drop_order() -> None:
    [names] = names_per_event("slack", slack_payload([maximal_event()]))

    assert names == [
        "Container",
        "Environment",
        "Image",
        "Check",
        "Automation",
        "Exit code",
        "Image id",
        "Run",
        "Event",
        "Earlier",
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
        SERVICE_NAMES,
        [*BASE_NAMES, "Run", "Event"],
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
ADDED_EVENT_KEYS = {
    "run_id",
    "reason",
    "details",
    "summary",
    "facts",
    "output",
    "earlier_event_id",
}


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


def test_the_generic_body_carries_the_summary_the_facts_by_key_the_output_and_the_cause() -> None:
    event = sample_event(
        summary="web is unhealthy",
        output="boom\nagain",
        earlier_event_id=6,
        facts=(Fact("failing_streak", "Failed checks in a row", "3", 3, told=True),),
    )

    [rendered] = webhook_events([event])["events"]

    assert rendered["summary"] == "web is unhealthy"
    assert rendered["facts"] == {"failing_streak": 3}
    assert (rendered["output"], rendered["earlier_event_id"]) == ("boom\nagain", 6)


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


@pytest.mark.parametrize("kind", FIELD_KINDS)
def test_an_actor_is_shown_for_a_user_and_not_for_a_subsystem(kind: str) -> None:
    by_user = sample_event(actor_type="user", actor_name="ana", actor_rule=None)

    shown, hidden = field_blocks(kind, render(kind, [by_user, sample_event()]))[:2]

    assert ("Actor", "ana") in shown
    assert "Actor" not in dict(hidden)


@pytest.mark.parametrize("kind", FIELD_KINDS)
def test_the_target_field_is_named_by_the_type_in_words(kind: str) -> None:
    event = sample_event(target_type="scheduled_job", target_label="Automation", actor_rule=None)

    fitted = render(kind, [event])

    assert field_blocks(kind, fitted)[0][0] == ("Automation", "web")
    assert "scheduled_job" not in document_of(kind, fitted)


def test_a_told_fact_is_left_out_of_a_message_and_any_other_is_a_field_with_its_label() -> None:
    facts = (Fact("done", "Done", "1", 1, told=True), Fact("lines", "Lines", "7", 7))

    [block] = field_blocks("ntfy", ntfy_message([sample_event(facts=facts)]))

    assert dict(block).get("Lines") == "7" and "Done" not in dict(block)


def test_the_generic_body_carries_an_anonymous_actor_type() -> None:
    event = sample_event(actor_type="anonymous", actor_name="203.0.113.9")

    actor = webhook_events([event])["events"][0]["actor"]

    assert actor["type"] == "anonymous"


@pytest.mark.parametrize(
    ("details", "name", "value"),
    [
        pytest.param(
            EventDetails(image_after="app:2"), "Image id", "after: app:2", id="image-after"
        ),
        pytest.param(
            EventDetails(image_before="app:1"), "Image id", "before: app:1", id="image-before"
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
            "Image id",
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
    events = [maximal_event(id=FIRST_ID + number, output="boom") for number in range(CAPS[kind])]

    fitted = render(kind, events)

    assert fitted.carried < CAPS[kind]
    assert any("Output" in shown for shown in names_per_event(kind, fitted))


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
