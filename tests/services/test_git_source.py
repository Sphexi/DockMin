"""Git source grammars, refusal wording and the snapshot."""

from typing import Any

import pytest

from app.auth.errors import ValidationFailed
from app.services.git_source import (
    COMMIT_INVALID,
    GIT_MESSAGES,
    PATH_FIELD,
    REF_FIELD,
    REF_KIND_FIELD,
    TOKEN_FIELD,
    TOKEN_INVALID,
    URL_FIELD,
    URL_NOT_HTTPS,
    URL_USERINFO,
    USERNAME_FIELD,
    GitSourceForm,
    Snapshot,
    parse_compose_path,
    parse_ref,
    parse_ref_kind,
    parse_repository_url,
    parse_token,
    parse_username,
    repository_origin,
)

COMMIT = "0123456789abcdef0123456789abcdef01234567"
FIELDS: dict[str, Any] = {
    "repository_url": "https://git.example.com/team/app.git",
    "ref_kind": "branch",
    "ref": "main",
    "compose_path": "deploy/compose.yaml",
}


def refusal(parse: Any, *arguments: Any) -> dict[str, str]:
    with pytest.raises(ValidationFailed) as refused:
        parse(*arguments)
    return refused.value.fields


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("https://git.example.com/team/app.git", "https://git.example.com/team/app.git"),
        ("  https://git.example.com/a  ", "https://git.example.com/a"),
        ("HTTPS://Git.Example.COM/Team/App", "https://git.example.com/Team/App"),
        ("https://git.example.com:8443/a/b", "https://git.example.com:8443/a/b"),
        ("https://git.example.com:08443/a", "https://git.example.com:8443/a"),
        ("https://git.example.com/a/", "https://git.example.com/a/"),
        ("https://git.example.com/a%20b", "https://git.example.com/a%20b"),
        ("https://[2001:db8::1]/a", "https://[2001:db8::1]/a"),
        ("https://[2001:DB8:0::1]:444/a", "https://[2001:db8::1]:444/a"),
        ("https://203.0.113.9/a", "https://203.0.113.9/a"),
    ],
)
def test_a_valid_repository_url_is_normalised(text: str, expected: str) -> None:
    assert parse_repository_url(text) == expected


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("http://git.example.com/a", URL_NOT_HTTPS),
        ("git.example.com/a", URL_NOT_HTTPS),
        ("ssh://git.example.com/a", URL_NOT_HTTPS),
        ("https://user@git.example.com/a", URL_USERINFO),
        ("https://user:token@git.example.com/a", URL_USERINFO),
        ("https://git.example.com/a?x=1", None),
        ("https://git.example.com/a#frag", None),
        ("https://git.example.com/a b", None),
        ("https://git.example.com/a\tb", None),
        ("https://git.example.com/a\\b", None),
        ("https://git.example.com/é", None),
        ("https://git.example.com", None),
        ("https://git.example.com/", None),
        ("https://git.example.com//a", None),
        ("https://git.example.com/a//b", None),
        ("https://git.example.com/a/./b", None),
        ("https://git.example.com/a/../b", None),
        ("https://git.example.com/a/%2e%2E/b", None),
        ("https://git.example.com/a/%2E", None),
        ("https://git.example.com:0/a", None),
        ("https://git.example.com:65536/a", None),
        ("https://git.example.com:80a/a", None),
        ("https://git.example.com:/a", None),
        ("https://-bad.example.com/a", None),
        ("https://bad_host.example.com/a", None),
        ("https://exa..mple.com/a", None),
        ("https://[::1/a", None),
        ("https://[not-an-address]/a", None),
        ("https://[::1]x/a", None),
        ("https:///a", None),
        ("", None),
        ("   ", None),
    ],
)
def test_an_invalid_repository_url_is_refused_on_its_field(text: str, message: str | None) -> None:
    fields = refusal(parse_repository_url, text)

    assert set(fields) == {URL_FIELD}
    if message is not None:
        assert fields[URL_FIELD] == message


def test_a_repository_url_of_the_longest_length_is_accepted_and_one_more_refused() -> None:
    prefix = "https://git.example.com/"
    fits = prefix + "a" * (400 - len(prefix))

    assert parse_repository_url(fits) == fits
    assert URL_FIELD in refusal(parse_repository_url, fits + "a")


@pytest.mark.parametrize(
    "text",
    ["https://127.0.0.1/a", "https://localhost/a", "https://[::1]/a", "https://169.254.169.254/a"],
)
def test_a_repository_url_with_an_internal_host_is_refused_with_the_policy_text(text: str) -> None:
    fields = refusal(parse_repository_url, text)

    assert set(fields) == {URL_FIELD}
    assert "https://" not in fields[URL_FIELD]


@pytest.mark.parametrize(
    ("url", "origin"),
    [
        ("https://Git.Example.com/a/b", "https://git.example.com"),
        ("https://git.example.com:8443/a", "https://git.example.com:8443"),
        ("https://[2001:db8::1]:444/a", "https://[2001:db8::1]:444"),
    ],
)
def test_the_origin_of_a_stored_address_is_its_scheme_host_and_port(url: str, origin: str) -> None:
    assert repository_origin(url) == origin


@pytest.mark.parametrize(
    ("kind", "text", "expected"),
    [
        ("branch", "main", "main"),
        ("branch", "feature/a-b_c.d", "feature/a-b_c.d"),
        ("tag", "v1.2.3", "v1.2.3"),
        ("branch", " main ", "main"),
        ("branch", "a" * 255, "a" * 255),
        ("commit", COMMIT, COMMIT),
        ("commit", COMMIT.upper(), COMMIT),
        ("commit", " " + COMMIT + " ", COMMIT),
        ("commit", "0123456789ABCDEF0123456789abcdef01234567", COMMIT),
    ],
)
def test_a_valid_ref_is_returned_in_its_stored_form(kind: Any, text: str, expected: str) -> None:
    assert parse_ref(kind, text) == expected


@pytest.mark.parametrize("kind", ["branch", "tag"])
@pytest.mark.parametrize(
    "text",
    [
        "",
        "a" * 256,
        "a..b",
        "a//b",
        "a@{b",
        "a@b",
        "-a",
        "/a",
        "a/",
        "a.",
        "a.lock",
        "a/b.lock",
        "a.lock/b",
        ".a",
        "a/.b",
        "a/.hidden/c",
        "a b",
        "a:b",
        "a~b",
        "a^b",
        "a?b",
        "a*b",
        "a[b",
        "a\\b",
        "é",
    ],
)
def test_a_branch_or_tag_name_git_would_refuse_is_refused(kind: Any, text: str) -> None:
    assert set(refusal(parse_ref, kind, text)) == {REF_FIELD}


@pytest.mark.parametrize(
    "text",
    [
        "",
        "main",
        COMMIT[:7],
        COMMIT[:39],
        COMMIT + "0",
        "0" * 64,
        "g" + COMMIT[1:],
        COMMIT[:20] + " " + COMMIT[21:],
    ],
)
def test_a_commit_that_is_not_the_full_40_hex_id_is_refused_with_the_fixed_text(text: str) -> None:
    assert refusal(parse_ref, "commit", text) == {REF_FIELD: COMMIT_INVALID}


def test_the_commit_refusal_text_names_the_full_id() -> None:
    assert COMMIT_INVALID == "Enter the full 40-character commit id."


@pytest.mark.parametrize("text", ["branch", "tag", "commit", " tag "])
def test_a_known_ref_kind_is_accepted(text: str) -> None:
    assert parse_ref_kind(text) == text.strip()


@pytest.mark.parametrize("text", ["", "Branch", "head", "refs/heads/x"])
def test_an_unknown_ref_kind_is_refused(text: str) -> None:
    assert set(refusal(parse_ref_kind, text)) == {REF_KIND_FIELD}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("compose.yaml", "compose.yaml"),
        ("deploy/prod/compose.yml", "deploy/prod/compose.yml"),
        (" a/b ", "a/b"),
        ("a.b/.c/_d-e", "a.b/.c/_d-e"),
        ("/".join(["a"] * 16), "/".join(["a"] * 16)),
        ("a" * 256, "a" * 256),
    ],
)
def test_a_valid_compose_path_is_accepted(text: str, expected: str) -> None:
    assert parse_compose_path(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "",
        "/compose.yaml",
        "compose.yaml/",
        "a//b",
        ".",
        "..",
        "./compose.yaml",
        "a/../b",
        "a/./b",
        "a b",
        "a\\b",
        "é.yaml",
        "a:b",
        "/".join(["a"] * 17),
        "a" * 257,
    ],
)
def test_an_invalid_compose_path_is_refused(text: str) -> None:
    assert set(refusal(parse_compose_path, text)) == {PATH_FIELD}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", None),
        ("   ", None),
        ("deploy", "deploy"),
        (" ci-bot ", "ci-bot"),
        ("a" * 256, "a" * 256),
    ],
)
def test_a_user_name_is_optional_and_trimmed(text: str, expected: str | None) -> None:
    assert parse_username(text) == expected


@pytest.mark.parametrize("text", ["a" * 257, "a:b", "a\x00b", "a\nb", "a​b"])
def test_a_user_name_with_a_colon_a_control_or_too_long_is_refused(text: str) -> None:
    assert set(refusal(parse_username, text)) == {USERNAME_FIELD}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", None),
        ("  ", None),
        ("ghp_abc123", "ghp_abc123"),
        (" tokentok ", "tokentok"),
        ("x" * 8, "x" * 8),
        ("x" * 1024, "x" * 1024),
    ],
)
def test_a_token_is_optional_and_trimmed(text: str, expected: str | None) -> None:
    assert parse_token(text) == expected


@pytest.mark.parametrize("text", ["x" * 1025, "x" * 7, "a", "a b", "a\nb", "é", "a\x00"])
def test_a_token_with_whitespace_inside_a_non_ascii_character_or_too_short_or_long_is_refused(
    text: str,
) -> None:
    fields = refusal(parse_token, text)

    assert set(fields) == {TOKEN_FIELD}
    assert fields[TOKEN_FIELD] == TOKEN_INVALID


def test_a_form_with_every_field_valid_keeps_them_and_hides_the_token() -> None:
    form = GitSourceForm.parse(**FIELDS, username="bot", token="secret-token")

    assert form == GitSourceForm(
        repository_url="https://git.example.com/team/app.git",
        ref_kind="branch",
        ref="main",
        compose_path="deploy/compose.yaml",
        username="bot",
        token="secret-token",
    )
    assert "secret-token" not in repr(form)


def test_a_form_without_credentials_has_none_for_both() -> None:
    form = GitSourceForm.parse(**FIELDS, username=" ", token="")

    assert form.username is None
    assert form.token is None


def test_a_form_lower_cases_a_pinned_commit() -> None:
    form = GitSourceForm.parse(**{**FIELDS, "ref_kind": "commit", "ref": COMMIT.upper()})

    assert form.ref == COMMIT


def test_a_form_reports_every_refused_field_at_once() -> None:
    fields = refusal(
        lambda: GitSourceForm.parse(
            repository_url="http://x/a",
            ref_kind="branch",
            ref="-bad",
            compose_path="../x",
            username="a:b",
            token="a b",
        )
    )

    assert set(fields) == {URL_FIELD, REF_FIELD, PATH_FIELD, USERNAME_FIELD, TOKEN_FIELD}


def test_a_form_with_an_unknown_ref_kind_refuses_that_field_without_judging_the_ref() -> None:
    fields = refusal(lambda: GitSourceForm.parse(**{**FIELDS, "ref_kind": "head"}))

    assert set(fields) == {REF_KIND_FIELD}


G5_CODES = {
    "git_not_https", "git_userinfo_refused", "git_address_refused", "git_timeout", "git_tls",
    "git_network", "git_status", "git_auth_failed", "git_repository_not_found",
    "git_too_many_redirects", "git_redirect_refused", "git_protocol_unsupported",
    "git_object_format_unsupported", "git_ref_not_found", "git_path_not_found", "git_not_a_file",
    "git_symlink_refused", "git_submodule_refused", "git_lfs_refused", "git_file_too_large",
    "git_too_large", "git_invalid_response", "git_remote_error", "git_busy", "git_managed",
    "git_file_conflict", "git_commit_not_fetchable",
}  # fmt: skip


def test_every_refusal_code_and_the_pinned_skip_has_fixed_wording() -> None:
    assert set(GIT_MESSAGES) == G5_CODES | {"commit_pinned"}
    assert all(text.endswith(".") and text.strip() for text in GIT_MESSAGES.values())
    assert len(set(GIT_MESSAGES.values())) == len(GIT_MESSAGES)


def test_a_snapshot_hides_the_compose_text_in_its_repr() -> None:
    snapshot = Snapshot(commit=COMMIT, compose_text="services: {}  # private")

    assert snapshot.files == ()
    assert "private" not in repr(snapshot)
