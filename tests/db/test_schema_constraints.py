"""Tests for the CHECK constraints on activity, environment, credential and source tables."""

import sqlite3

import pytest

from app.services.activity import SUBSYSTEMS
from tests.db.helpers import ACTIVITY_INSERT, CREATED_STAMP, PASSWORD_HASH, activity_row

USER_ID = 7
SUBSYSTEM = "container-updater"
EXPIRES_STAMP = "2026-01-02T05:04:05Z"
CHECK_FAILED = "CHECK constraint failed"
MAX_REQUEST_ID = 64
MAX_HOST_NAME = 255
SET_REQUEST_ID = "UPDATE activity_event SET request_id = ?"
INSERT_ENVIRONMENT_HOST = (
    "INSERT INTO environment (name, connection_kind, socket_path, engine_host_name, created_at, "
    "updated_at) VALUES ('local', 'unix_socket', '/var/run/docker.sock', ?, ?, ?)"
)
MALFORMED_SUBSYSTEMS = [
    pytest.param("", id="empty"),
    pytest.param("scheduler", id="one-word"),
    pytest.param("container_updater", id="underscore"),
    pytest.param("Container-updater", id="upper-case"),
    pytest.param("container updater", id="space"),
    pytest.param("container--updater", id="double-hyphen"),
    pytest.param("-updater", id="leading-hyphen"),
    pytest.param("updater-", id="trailing-hyphen"),
    pytest.param("2-updater", id="leading-digit"),
    pytest.param("a-" + "b" * 63, id="too-long"),
]

VALID_ACTORS = [
    pytest.param("user", USER_ID, None, id="user"),
    pytest.param("subsystem", None, SUBSYSTEM, id="subsystem"),
    pytest.param("anonymous", None, None, id="anonymous"),
]
INVALID_ACTORS = [
    pytest.param("user", USER_ID, SUBSYSTEM, id="user-with-both-identities"),
    pytest.param("user", None, SUBSYSTEM, id="user-with-a-subsystem-only"),
    pytest.param("user", None, None, id="user-with-no-identity"),
    pytest.param("subsystem", USER_ID, SUBSYSTEM, id="subsystem-with-both-identities"),
    pytest.param("subsystem", USER_ID, None, id="subsystem-with-a-user-id-only"),
    pytest.param("subsystem", None, None, id="subsystem-with-no-identity"),
    pytest.param("anonymous", USER_ID, SUBSYSTEM, id="anonymous-with-both-identities"),
    pytest.param("anonymous", USER_ID, None, id="anonymous-with-a-user-id"),
    pytest.param("anonymous", None, SUBSYSTEM, id="anonymous-with-a-subsystem"),
    pytest.param("robot", None, None, id="unrecognised-actor-type"),
]

CREDENTIAL_INSERT = (
    "INSERT INTO registry_credential (name, provider, url, authentication_enabled, username, "
    "secret_kind, secret_ciphertext, derived_secret_ciphertext, derived_secret_expires_at, "
    "derived_secret_refreshed_at, created_at, updated_at) VALUES (:name, :provider, :url, "
    ":authentication_enabled, :username, :secret_kind, :secret_ciphertext, "
    ":derived_secret_ciphertext, :derived_secret_expires_at, :derived_secret_refreshed_at, "
    ":created_at, :updated_at)"
)
STATIC_CREDENTIAL = {
    "name": "registry",
    "provider": "custom",
    "url": "https://registry.example",
    "authentication_enabled": 1,
    "username": "service",
    "secret_kind": "static",
    "secret_ciphertext": "static-ciphertext",
    "derived_secret_ciphertext": None,
    "derived_secret_expires_at": None,
    "derived_secret_refreshed_at": None,
    "created_at": CREATED_STAMP,
    "updated_at": CREATED_STAMP,
}
DERIVED_SECRET = {
    "provider": "ecr",
    "secret_kind": "derived",
    "derived_secret_ciphertext": "derived-ciphertext",
    "derived_secret_expires_at": EXPIRES_STAMP,
    "derived_secret_refreshed_at": CREATED_STAMP,
}
INVALID_CREDENTIALS = [
    pytest.param(
        {**DERIVED_SECRET, "derived_secret_expires_at": None}, id="derived-secret-without-expiry"
    ),
    pytest.param(
        {**DERIVED_SECRET, "derived_secret_ciphertext": None}, id="expiry-without-derived-secret"
    ),
    pytest.param(
        {**DERIVED_SECRET, "provider": "custom", "secret_kind": "static"},
        id="derived-columns-on-static-kind",
    ),
    pytest.param({"authentication_enabled": 0}, id="anonymous-set-still-carrying-credentials"),
]


@pytest.fixture
def schema(raw_connection: sqlite3.Connection) -> sqlite3.Connection:
    """Return a migrated connection holding one user, the target of user-actor events."""
    raw_connection.execute(
        "INSERT INTO user (id, username, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?)",
        (USER_ID, "operator", PASSWORD_HASH, "standard", CREATED_STAMP),
    )
    return raw_connection


def insert_credential(connection: sqlite3.Connection, **overrides: object) -> None:
    connection.execute(CREDENTIAL_INSERT, {**STATIC_CREDENTIAL, **overrides})


@pytest.mark.parametrize(("actor_type", "user_id", "subsystem"), VALID_ACTORS)
def test_activity_event_accepts_each_actor_type_with_its_own_identity(
    schema: sqlite3.Connection, actor_type: str, user_id: int | None, subsystem: str | None
) -> None:
    schema.execute(ACTIVITY_INSERT, activity_row(actor_type, user_id, subsystem))

    stored = schema.execute("SELECT actor_type FROM activity_event").fetchone()[0]
    assert stored == actor_type


@pytest.mark.parametrize(("actor_type", "user_id", "subsystem"), INVALID_ACTORS)
def test_activity_event_rejects_an_actor_type_that_disagrees_with_its_identity(
    schema: sqlite3.Connection, actor_type: str, user_id: int | None, subsystem: str | None
) -> None:
    with pytest.raises(sqlite3.IntegrityError, match=CHECK_FAILED):
        schema.execute(ACTIVITY_INSERT, activity_row(actor_type, user_id, subsystem))


@pytest.mark.parametrize("subsystem", sorted(SUBSYSTEMS))
def test_activity_event_accepts_each_registered_subsystem_name(
    schema: sqlite3.Connection, subsystem: str
) -> None:
    schema.execute(ACTIVITY_INSERT, activity_row("subsystem", None, subsystem))

    stored = schema.execute("SELECT actor_subsystem FROM activity_event").fetchone()[0]
    assert stored == subsystem


@pytest.mark.parametrize("subsystem", MALFORMED_SUBSYSTEMS)
def test_activity_event_rejects_a_subsystem_name_that_is_not_bounded_kebab_case(
    schema: sqlite3.Connection, subsystem: str
) -> None:
    with pytest.raises(sqlite3.IntegrityError, match=CHECK_FAILED):
        schema.execute(ACTIVITY_INSERT, activity_row("subsystem", None, subsystem))


def test_registry_credential_accepts_static_and_derived_secrets_with_expiry_and_refresh(
    schema: sqlite3.Connection,
) -> None:
    insert_credential(schema, **DERIVED_SECRET)

    stored = schema.execute(
        "SELECT secret_ciphertext, derived_secret_ciphertext, derived_secret_expires_at, "
        "derived_secret_refreshed_at FROM registry_credential"
    ).fetchone()
    assert tuple(stored) == (
        STATIC_CREDENTIAL["secret_ciphertext"],
        DERIVED_SECRET["derived_secret_ciphertext"],
        EXPIRES_STAMP,
        CREATED_STAMP,
    )


def test_registry_credential_accepts_an_anonymous_set(schema: sqlite3.Connection) -> None:
    insert_credential(schema, authentication_enabled=0, username=None, secret_ciphertext=None)

    stored = schema.execute("SELECT authentication_enabled FROM registry_credential").fetchone()[0]
    assert stored == 0


@pytest.mark.parametrize("overrides", INVALID_CREDENTIALS)
def test_registry_credential_rejects_an_inconsistent_secret_shape(
    schema: sqlite3.Connection, overrides: dict[str, object]
) -> None:
    with pytest.raises(sqlite3.IntegrityError, match=CHECK_FAILED):
        insert_credential(schema, **overrides)


@pytest.mark.parametrize(
    "request_id",
    [None, "a", "0123456789abcdef.-_ABC", "x" * MAX_REQUEST_ID],
)
def test_activity_event_accepts_a_request_id_of_the_logged_shape_or_none(
    schema: sqlite3.Connection, request_id: str | None
) -> None:
    schema.execute(ACTIVITY_INSERT, activity_row("anonymous", None, None))

    schema.execute(SET_REQUEST_ID, (request_id,))

    assert schema.execute("SELECT request_id FROM activity_event").fetchone()[0] == request_id


@pytest.mark.parametrize("request_id", ["", "x" * (MAX_REQUEST_ID + 1), "has space", "a/b", "é"])
def test_activity_event_rejects_a_request_id_outside_the_logged_shape(
    schema: sqlite3.Connection, request_id: str
) -> None:
    schema.execute(ACTIVITY_INSERT, activity_row("anonymous", None, None))

    with pytest.raises(sqlite3.IntegrityError, match=CHECK_FAILED):
        schema.execute(SET_REQUEST_ID, (request_id,))


@pytest.mark.parametrize("host_name", [None, "h", "h" * MAX_HOST_NAME])
def test_environment_accepts_an_engine_host_name_of_one_to_255_characters_or_none(
    schema: sqlite3.Connection, host_name: str | None
) -> None:
    schema.execute(INSERT_ENVIRONMENT_HOST, (host_name, CREATED_STAMP, CREATED_STAMP))

    assert schema.execute("SELECT engine_host_name FROM environment").fetchone()[0] == host_name


@pytest.mark.parametrize("host_name", ["", "h" * (MAX_HOST_NAME + 1)])
def test_environment_rejects_an_empty_or_overlong_engine_host_name(
    schema: sqlite3.Connection, host_name: str
) -> None:
    with pytest.raises(sqlite3.IntegrityError, match=CHECK_FAILED):
        schema.execute(INSERT_ENVIRONMENT_HOST, (host_name, CREATED_STAMP, CREATED_STAMP))


STACK_SOURCE = "stack_git_source"
TEMPLATE_SOURCE = "custom_template_git_source"
GIT_SOURCE_TABLES = [STACK_SOURCE, TEMPLATE_SOURCE]
PARENT_COLUMN = {STACK_SOURCE: "stack_id", TEMPLATE_SOURCE: "template_id"}
COMMIT = "0123456789abcdef0123456789abcdef01234567"
MAX_URL = 400
MAX_REF = 255
MAX_PATH = 256
MAX_USERNAME = 256
MAX_CODE = 64
URL_PREFIX = "https://git.example/"
GIT_SOURCE = {
    "repository_url": URL_PREFIX + "team/app.git",
    "ref_kind": "branch",
    "ref_name": "main",
    "compose_path": "compose.yaml",
    "username": None,
    "secret_kind": "none",
    "secret_ciphertext": None,
    "derived_secret_ciphertext": None,
    "derived_secret_expires_at": None,
    "derived_secret_refreshed_at": None,
    "stored_commit": None,
    "last_checked_at": None,
    "last_check_code": None,
    "created_at": CREATED_STAMP,
    "updated_at": CREATED_STAMP,
}
STATIC_GIT_SECRET = {"username": "deploy", "secret_kind": "static", "secret_ciphertext": "c"}
DERIVED_GIT_SECRET = {
    "secret_kind": "derived",
    "secret_ciphertext": "c",
    "derived_secret_ciphertext": "d",
    "derived_secret_expires_at": EXPIRES_STAMP,
    "derived_secret_refreshed_at": CREATED_STAMP,
}
VALID_GIT_SOURCES = [
    pytest.param({}, id="no-credential"),
    pytest.param(STATIC_GIT_SECRET, id="static-token"),
    pytest.param(DERIVED_GIT_SECRET, id="derived-secret-with-expiry-and-refresh"),
    pytest.param({"ref_kind": "commit", "ref_name": COMMIT, "stored_commit": COMMIT}, id="pin"),
    pytest.param({"ref_kind": "tag", "ref_name": "release/v1.2-rc_3"}, id="tag-with-separators"),
    pytest.param(
        {
            "repository_url": URL_PREFIX + "a" * (MAX_URL - len(URL_PREFIX)),
            "ref_name": "r" * MAX_REF,
            "compose_path": "p" * MAX_PATH,
            "username": "u" * MAX_USERNAME,
            "last_check_code": "c" * MAX_CODE,
        },
        id="every-length-at-its-maximum",
    ),
]
INVALID_GIT_SOURCES = [
    pytest.param({"ref_kind": "sha"}, id="unknown-ref-kind"),
    pytest.param({"ref_kind": "commit", "ref_name": COMMIT.upper()}, id="pin-upper-case"),
    pytest.param({"ref_kind": "commit", "ref_name": COMMIT[:-1]}, id="pin-abbreviated"),
    pytest.param({"ref_kind": "commit", "ref_name": COMMIT + "0" * 24}, id="pin-sha256-length"),
    pytest.param({"ref_kind": "commit", "ref_name": COMMIT[:-1] + "g"}, id="pin-not-hex"),
    pytest.param({"ref_name": ""}, id="empty-ref"),
    pytest.param({"ref_name": "r" * (MAX_REF + 1)}, id="overlong-ref"),
    pytest.param({"ref_name": "main branch"}, id="ref-outside-the-ref-characters"),
    pytest.param({"repository_url": ""}, id="empty-url"),
    pytest.param(
        {"repository_url": URL_PREFIX + "a" * (MAX_URL + 1 - len(URL_PREFIX))}, id="overlong-url"
    ),
    pytest.param({"repository_url": "http://git.example/app.git"}, id="url-not-https"),
    pytest.param({"repository_url": URL_PREFIX + "app\n.git"}, id="url-with-a-control"),
    pytest.param({"repository_url": URL_PREFIX + "äpp.git"}, id="url-not-ascii"),
    pytest.param({"compose_path": ""}, id="empty-path"),
    pytest.param({"compose_path": "p" * (MAX_PATH + 1)}, id="overlong-path"),
    pytest.param({"compose_path": "/compose.yaml"}, id="path-leading-slash"),
    pytest.param({"compose_path": "deploy/"}, id="path-trailing-slash"),
    pytest.param({"compose_path": "deploy//compose.yaml"}, id="path-empty-segment"),
    pytest.param({"compose_path": "my compose.yaml"}, id="path-outside-the-segment-characters"),
    pytest.param({"username": ""}, id="empty-username"),
    pytest.param({"username": "u" * (MAX_USERNAME + 1)}, id="overlong-username"),
    pytest.param({"secret_kind": "token"}, id="unknown-secret-kind"),
    pytest.param({"secret_ciphertext": "c"}, id="no-credential-carrying-a-secret"),
    pytest.param(
        {**DERIVED_GIT_SECRET, "secret_kind": "none", "secret_ciphertext": None},
        id="no-credential-carrying-derived-columns",
    ),
    pytest.param({**STATIC_GIT_SECRET, "secret_ciphertext": None}, id="static-without-secret"),
    pytest.param({**DERIVED_GIT_SECRET, "secret_ciphertext": None}, id="derived-without-secret"),
    pytest.param(
        {**DERIVED_GIT_SECRET, "secret_kind": "static"}, id="derived-columns-on-static-kind"
    ),
    pytest.param(
        {**DERIVED_GIT_SECRET, "derived_secret_expires_at": None},
        id="derived-secret-without-expiry",
    ),
    pytest.param(
        {**DERIVED_GIT_SECRET, "derived_secret_ciphertext": None},
        id="expiry-without-derived-secret",
    ),
    pytest.param({"stored_commit": COMMIT.upper()}, id="stored-commit-upper-case"),
    pytest.param({"stored_commit": COMMIT[:-1]}, id="stored-commit-abbreviated"),
    pytest.param({"last_check_code": "Remote said no"}, id="check-code-free-text"),
    pytest.param({"last_check_code": "c" * (MAX_CODE + 1)}, id="overlong-check-code"),
]
INVALID_STACK_COMMITS = [
    pytest.param({"remote_commit": COMMIT.upper()}, id="remote-commit-upper-case"),
    pytest.param({"deployed_commit": COMMIT[:-1]}, id="deployed-commit-abbreviated"),
    pytest.param({"deployed_commit": "z" * len(COMMIT)}, id="deployed-commit-not-hex"),
]

MAX_TITLE = 128
MAX_DESCRIPTION = 2000
MAX_COMPOSE_BYTES = 131072
MAX_VARIABLE_ENTRIES = 100
MAX_VARIABLES_BYTES = 524288
TWO_BYTE_CHARACTER = "é"
VARIABLE_ENTRY = '{"name":"PORT","default":"80","secret":false}'
TEMPLATE = {
    "title": "Web",
    "kind": "compose",
    "compose_file": "services: {}",
    "owner_user_id": USER_ID,
    "created_at": CREATED_STAMP,
    "updated_at": CREATED_STAMP,
}
VALID_TEMPLATES = [
    pytest.param(
        {"kind": "swarm", "owner_user_id": None, "shared": 1}, id="shared-swarm-ownerless"
    ),
    pytest.param(
        {
            "title": "t" * MAX_TITLE,
            "description": "d" * MAX_DESCRIPTION,
            "compose_file": TWO_BYTE_CHARACTER * (MAX_COMPOSE_BYTES // 2),
            "variables": "[" + ",".join([VARIABLE_ENTRY] * MAX_VARIABLE_ENTRIES) + "]",
        },
        id="every-size-at-its-maximum",
    ),
]
INVALID_TEMPLATES = [
    pytest.param({"title": ""}, id="empty-title"),
    pytest.param({"title": "t" * (MAX_TITLE + 1)}, id="overlong-title"),
    pytest.param({"description": "d" * (MAX_DESCRIPTION + 1)}, id="overlong-description"),
    pytest.param({"kind": "container"}, id="container-kind"),
    pytest.param({"compose_file": ""}, id="empty-file"),
    pytest.param(
        {"compose_file": TWO_BYTE_CHARACTER * (MAX_COMPOSE_BYTES // 2) + "x"},
        id="file-one-byte-over",
    ),
    pytest.param({"variables": "[{"}, id="variables-not-json"),
    pytest.param({"variables": "{}"}, id="variables-not-an-array"),
    pytest.param(
        {"variables": "[" + ",".join([VARIABLE_ENTRY] * (MAX_VARIABLE_ENTRIES + 1)) + "]"},
        id="variables-over-the-entry-cap",
    ),
    pytest.param(
        {"variables": '["' + "v" * MAX_VARIABLES_BYTES + '"]'}, id="variables-over-the-byte-cap"
    ),
    pytest.param({"shared": 2}, id="shared-not-a-flag"),
]


def insert_row(connection: sqlite3.Connection, table: str, values: dict[str, object]) -> int:
    columns = ", ".join(values)
    placeholders = ", ".join(f":{name}" for name in values)
    written = connection.execute(
        f"INSERT INTO {table} ({columns}) VALUES ({placeholders})", values
    ).lastrowid
    assert written is not None
    return written


@pytest.fixture
def parents(schema: sqlite3.Connection) -> dict[str, int]:
    """Insert one stack and one template and return the id each source table refers to."""
    environment = schema.execute(INSERT_ENVIRONMENT_HOST, (None, CREATED_STAMP, CREATED_STAMP))
    stack = insert_row(
        schema,
        "stack",
        {
            "environment_id": environment.lastrowid,
            "name": "web",
            "kind": "compose",
            "origin": "created",
            "project_directory": "a" * 32,
            "compose_file": "services: {}",
            "compose_file_digest": "0" * 64,
            "created_at": CREATED_STAMP,
            "updated_at": CREATED_STAMP,
        },
    )
    template = insert_row(schema, "custom_template", TEMPLATE)
    return {STACK_SOURCE: stack, TEMPLATE_SOURCE: template}


def insert_source(
    connection: sqlite3.Connection, parents: dict[str, int], table: str, **overrides: object
) -> int:
    values = {PARENT_COLUMN[table]: parents[table], **GIT_SOURCE, **overrides}
    return insert_row(connection, table, values)


@pytest.mark.parametrize("table", GIT_SOURCE_TABLES)
@pytest.mark.parametrize("overrides", VALID_GIT_SOURCES)
def test_a_git_source_accepts_each_credential_shape_ref_kind_and_maximum_length(
    schema: sqlite3.Connection, parents: dict[str, int], table: str, overrides: dict[str, object]
) -> None:
    row_id = insert_source(schema, parents, table, **overrides)

    stored = schema.execute(f"SELECT ref_name FROM {table} WHERE id = ?", (row_id,)).fetchone()
    assert stored[0] == overrides.get("ref_name", GIT_SOURCE["ref_name"])


@pytest.mark.parametrize("table", GIT_SOURCE_TABLES)
@pytest.mark.parametrize("overrides", INVALID_GIT_SOURCES)
def test_a_git_source_rejects_a_value_outside_its_grammar_or_an_inconsistent_secret_shape(
    schema: sqlite3.Connection, parents: dict[str, int], table: str, overrides: dict[str, object]
) -> None:
    with pytest.raises(sqlite3.IntegrityError, match=CHECK_FAILED):
        insert_source(schema, parents, table, **overrides)


@pytest.mark.parametrize("overrides", INVALID_STACK_COMMITS)
def test_a_stack_git_source_rejects_a_remote_or_deployed_commit_that_is_not_40_lower_hex(
    schema: sqlite3.Connection, parents: dict[str, int], overrides: dict[str, object]
) -> None:
    with pytest.raises(sqlite3.IntegrityError, match=CHECK_FAILED):
        insert_source(schema, parents, STACK_SOURCE, **overrides)


def test_a_stack_git_source_accepts_a_remote_and_a_deployed_commit(
    schema: sqlite3.Connection, parents: dict[str, int]
) -> None:
    row_id = insert_source(
        schema, parents, STACK_SOURCE, remote_commit=COMMIT, deployed_commit=COMMIT
    )

    stored = schema.execute(
        "SELECT remote_commit, deployed_commit FROM stack_git_source WHERE id = ?", (row_id,)
    ).fetchone()
    assert tuple(stored) == (COMMIT, COMMIT)


@pytest.mark.parametrize(
    ("table", "parent_table"),
    [(STACK_SOURCE, "stack"), (TEMPLATE_SOURCE, "custom_template")],
)
def test_a_git_source_is_one_per_parent_and_is_removed_with_its_parent(
    schema: sqlite3.Connection, parents: dict[str, int], table: str, parent_table: str
) -> None:
    insert_source(schema, parents, table)

    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE constraint failed"):
        insert_source(schema, parents, table)
    schema.execute(f"DELETE FROM {parent_table} WHERE id = ?", (parents[table],))

    assert schema.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0


def test_a_custom_template_takes_an_empty_description_no_variables_and_unshared_by_default(
    schema: sqlite3.Connection,
) -> None:
    row_id = insert_row(schema, "custom_template", TEMPLATE)

    stored = schema.execute(
        "SELECT description, variables, shared FROM custom_template WHERE id = ?", (row_id,)
    ).fetchone()
    assert tuple(stored) == ("", "[]", 0)


@pytest.mark.parametrize("overrides", VALID_TEMPLATES)
def test_a_custom_template_accepts_each_kind_and_every_size_at_its_maximum(
    schema: sqlite3.Connection, overrides: dict[str, object]
) -> None:
    row_id = insert_row(schema, "custom_template", {**TEMPLATE, **overrides})

    stored = schema.execute("SELECT kind FROM custom_template WHERE id = ?", (row_id,)).fetchone()
    assert stored[0] == overrides.get("kind", TEMPLATE["kind"])


@pytest.mark.parametrize("overrides", INVALID_TEMPLATES)
def test_a_custom_template_rejects_a_value_outside_its_limits(
    schema: sqlite3.Connection, overrides: dict[str, object]
) -> None:
    with pytest.raises(sqlite3.IntegrityError, match=CHECK_FAILED):
        insert_row(schema, "custom_template", {**TEMPLATE, **overrides})


def test_a_custom_template_outlives_its_owner_with_no_owner(schema: sqlite3.Connection) -> None:
    row_id = insert_row(schema, "custom_template", TEMPLATE)

    schema.execute("DELETE FROM user WHERE id = ?", (USER_ID,))

    owner = schema.execute(
        "SELECT owner_user_id FROM custom_template WHERE id = ?", (row_id,)
    ).fetchone()
    assert tuple(owner) == (None,)
