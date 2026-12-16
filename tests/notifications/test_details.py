"""The allow-listed detail fields a notification may carry."""

from collections.abc import Mapping
from typing import Any

import pytest

from app.notifications.details import (
    ALLOWED_DETAIL_KEYS,
    MAX_DETAIL_CHARS,
    MAX_NAME_CHARS,
    EventDetails,
    check_of,
    detail_name,
    detail_rule_name,
    details_of,
    facts_of,
    output_of,
)

ACTION = "service_updated"
ADDRESS_ACTIONS = (
    "login",
    "user_created",
    "user_updated",
    "user_enabled",
    "user_disabled",
    "user_deleted",
    "password_reset",
    "lockout_cleared",
    "sessions_revoked",
)
DIGEST = "sha256:" + "ab" * 32
PLANTED_KEYS = ("password", "token", "message", "username", "identity")


class ReadRecorder(dict[str, Any]):
    def __init__(self, items: Mapping[str, Any]) -> None:
        super().__init__(items)
        self.read: list[str] = []

    def get(self, key: str, default: Any = None) -> Any:
        self.read.append(key)
        return super().get(key, default)

    def __getitem__(self, key: str) -> Any:
        self.read.append(key)
        return super().__getitem__(key)


@pytest.mark.parametrize(
    ("key", "field", "value"),
    [
        ("reason", "reason", "locked_out"),
        ("reason", "reason", "a1_b2"),
        ("reference", "reference", "registry.example/app:1"),
        ("image_before", "image_before", "app:1"),
        ("image_after", "image_after", "app:2"),
        ("digest_before", "digest_before", DIGEST),
        ("digest_after", "digest_after", DIGEST),
        ("old_role", "role_before", "administrator"),
        ("new_role", "role_after", "standard"),
    ],
)
def test_a_valid_value_is_carried_under_its_field(key: str, field: str, value: str) -> None:
    carried = details_of(ACTION, {key: value})

    assert getattr(carried, field) == value
    assert carried == EventDetails(**{field: value})


@pytest.mark.parametrize(
    ("key", "value"),
    [
        pytest.param("reason", "Bad Reason", id="reason-with-capitals-and-space"),
        pytest.param("reason", "x" * 65, id="reason-too-long"),
        pytest.param("reason", "", id="reason-empty"),
        pytest.param("reason", "café", id="reason-non-ascii"),
        pytest.param("digest_before", "sha256:" + "AB" * 32, id="digest-upper-case"),
        pytest.param("digest_after", "sha256:" + "ab" * 31, id="digest-short"),
        pytest.param("digest_after", "md5:" + "ab" * 32, id="digest-wrong-algorithm"),
        pytest.param("old_role", "root", id="role-outside-vocabulary"),
        pytest.param("new_role", "Administrator", id="role-wrong-case"),
        pytest.param("address", "not-an-address", id="address-not-an-ip"),
        pytest.param("address", "192.0.2.1\nX-Injected: 1", id="address-with-newline"),
        pytest.param("address", "1" * 65, id="address-too-long"),
        pytest.param("reference", "   ", id="reference-blank"),
        pytest.param("image_before", "", id="image-empty"),
    ],
)
def test_an_invalid_value_is_dropped(key: str, value: str) -> None:
    assert details_of(ACTION, {key: value}) == EventDetails()


@pytest.mark.parametrize("key", sorted(set(ALLOWED_DETAIL_KEYS) - {"exit_code"}))
@pytest.mark.parametrize("value", [1, 1.5, True, None, ["a"], {"a": "b"}, b"bytes"])
def test_a_value_that_is_not_a_string_is_dropped(key: str, value: object) -> None:
    assert details_of(ACTION, {key: value}) == EventDetails()


@pytest.mark.parametrize("key", ["reference", "image_before", "image_after"])
def test_a_text_value_is_cut_to_the_detail_limit(key: str) -> None:
    carried = details_of(ACTION, {key: "x" * (MAX_DETAIL_CHARS + 50)})

    assert getattr(carried, key) == "x" * MAX_DETAIL_CHARS


def test_an_address_is_carried_in_its_canonical_form() -> None:
    assert details_of("login", {"address": "2001:0db8:0000::0001"}).address == "2001:db8::1"


@pytest.mark.parametrize("action", sorted(ADDRESS_ACTIONS))
@pytest.mark.parametrize("value", ["192.0.2.7", "2001:db8::1"])
def test_an_address_is_carried_for_a_sign_in_and_a_user_action(action: str, value: str) -> None:
    assert details_of(action, {"address": value}) == EventDetails(address=value)


@pytest.mark.parametrize(
    "action", ["registry_credential_created", "registry_credential_updated", ACTION]
)
def test_an_address_is_not_carried_for_any_other_action(action: str) -> None:
    assert details_of(action, {"address": "192.0.2.7"}) == EventDetails()


@pytest.mark.parametrize("detail", [None, {}])
def test_a_row_with_no_detail_carries_nothing(detail: dict[str, Any] | None) -> None:
    assert details_of(ACTION, detail) == EventDetails()


@pytest.mark.parametrize("planted", PLANTED_KEYS)
def test_a_planted_key_is_never_read_or_carried(planted: str) -> None:
    detail = ReadRecorder({planted: "secret-value", "reason": "locked_out"})

    carried = details_of(ACTION, detail)

    assert planted not in detail.read
    assert carried == EventDetails(reason="locked_out")
    assert "secret-value" not in repr(carried)


def test_every_allow_listed_key_is_the_only_one_read() -> None:
    detail = ReadRecorder({**dict.fromkeys(PLANTED_KEYS, "x"), "name": "n", "rule_name": "r"})

    details_of("login", detail)

    assert set(detail.read) == set(ALLOWED_DETAIL_KEYS)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (0, "0"),
        (137, "137"),
        (255, "255"),
        ("0", "0"),
        ("143", "143"),
        (256, None),
        (-1, None),
        ("256", None),
        ("-1", None),
        ("1.5", None),
        ("", None),
        ("\u0663", None),
        ("0x10", None),
        (True, None),
        (1.0, None),
        (None, None),
        ([1], None),
    ],
)
def test_an_exit_code_is_carried_only_as_an_integer_of_a_byte(
    value: object, expected: str | None
) -> None:
    assert details_of("container_exited", {"exit_code": value}).exit_code == expected


@pytest.mark.parametrize(
    ("oom_killed", "expected"),
    [(True, "137, out of memory"), (False, "137"), ("true", "137"), (1, "137"), (None, "137")],
)
def test_an_exit_code_notes_an_out_of_memory_kill_only_for_a_true_flag(
    oom_killed: object, expected: str
) -> None:
    detail = {"exit_code": 137, "oom_killed": oom_killed}

    assert details_of("container_exited", detail).exit_code == expected


def test_an_out_of_memory_flag_without_a_valid_exit_code_carries_nothing() -> None:
    assert details_of("container_exited", {"exit_code": 999, "oom_killed": True}) == EventDetails()


READERS = [(detail_name, "name"), (detail_rule_name, "rule_name")]


@pytest.mark.parametrize(("reader", "key"), READERS)
@pytest.mark.parametrize("value", ["   ", "", 7, ["x"], None])
def test_a_name_reader_returns_nothing_for_a_blank_or_non_string_value(
    reader: Any, key: str, value: object
) -> None:
    assert reader({key: value}) is None


@pytest.mark.parametrize(("reader", "key"), READERS)
@pytest.mark.parametrize("detail", [None, {}])
def test_a_name_reader_returns_nothing_for_a_missing_detail_or_key(
    reader: Any, key: str, detail: dict[str, Any] | None
) -> None:
    assert reader(detail) is None


@pytest.mark.parametrize(("reader", "key"), READERS)
def test_a_name_reader_returns_the_value_cut_to_the_name_limit(reader: Any, key: str) -> None:
    assert reader({key: "web"}) == "web"
    assert reader({key: "x" * (MAX_NAME_CHARS + 10)}) == "x" * MAX_NAME_CHARS


def test_a_name_reader_ignores_the_other_names_key() -> None:
    detail = {"name": "web", "rule_name": "nightly"}

    assert detail_name(detail) == "web"
    assert detail_rule_name(detail) == "nightly"
    assert detail_name({"rule_name": "nightly"}) is None


@pytest.mark.parametrize(
    ("detail", "text"),
    [
        (
            {
                "health_exit_code": 1,
                "health_duration_ms": 10_000,
                "health_checked_at": "2030-01-02T03:04:05Z",
            },
            "exit code 1, ran 10.0 s, 2030-01-02 03:04:05 UTC",
        ),
        ({"health_exit_code": -1}, "ran out of time"),
        ({"health_unavailable": "timeout"}, "no result, the host took too long to answer"),
        ({"health_unavailable": "unlisted"}, ""),
        (None, ""),
    ],
    ids=["full", "timed-out", "no-result", "unknown-cause", "no-detail"],
)
def test_the_check_line_says_how_the_check_ended_or_why_there_is_no_result(
    detail: dict[str, Any] | None, text: str
) -> None:
    assert check_of(detail) == text


@pytest.mark.parametrize(
    ("detail", "text"),
    [
        ({"health_output": "first", "start_error": "second"}, "first"),
        ({"health_output": "  ", "progress": "second"}, "second"),
        ({"health_output": 7}, ""),
        (None, ""),
    ],
    ids=["first-in-order", "blank-is-skipped", "not-text", "no-detail"],
)
def test_the_output_is_the_first_recorded_text(detail: dict[str, Any] | None, text: str) -> None:
    assert output_of(detail) == text


def test_facts_leave_out_empty_false_and_unlisted_values_and_carry_units() -> None:
    detail = {"window_seconds": 3600, "force": False, "kind": "", "unlisted": "x", "pruned": True}

    facts = facts_of("stack_updated", detail, output=False)

    assert [(fact.key, fact.text) for fact in facts] == [
        ("pruned", "yes"),
        ("window_seconds", "1 hour"),
    ]
