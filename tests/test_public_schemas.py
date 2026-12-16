"""The committed OpenAPI document and JSON Schema files agree with the code that produces them."""

import ast
import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.routing import iter_route_contexts
from pydantic import TypeAdapter

from app.api.openapi_metadata import ReasonCode
from app.backup.manifest import (
    FORMAT,
    FORMAT_VERSION,
    ArchiveRefused,
    BackupManifestDocument,
    Manifest,
    MemberEntry,
    canonical_json,
    decode_manifest,
    encode_manifest,
)
from app.db.repositories.activity_event import ActivityEvent
from app.main import AppOptions, build_app
from app.notifications.content import NotificationEvent, UnsentNote
from app.notifications.details import EventDetails
from app.notifications.formats import webhook_body
from app.services.activity_csv import ExportRow
from app.services.activity_ndjson import ActivityRecord, ndjson_rows
from app.services.export_manifest import ExportManifest, manifest_bytes
from app.services.log_lines import LogLine
from app.services.log_ndjson import (
    LogContext,
    LogFileRecord,
    container_source,
    encode_log_line,
    encode_notice,
)
from app.services.volume_manifest import VolumeManifest
from app.services.volume_manifest import manifest_bytes as volume_manifest_bytes
from scripts import public_schemas
from scripts.public_schemas import (
    API_VERSION,
    BUILD_MAX_CONCURRENT_REQUESTS,
    JSON_SCHEMA_DIALECT,
    SCHEMAS_DIRECTORY,
    _stale_details,
    build,
)
from tests.export_archive_support import (
    container_description,
    prepared,
    stack_description,
    volume_manifest,
)

ROOT = Path(__file__).resolve().parent.parent
OPENAPI_FILE = "openapi.json"
REGENERATE_COMMAND = "python scripts/public_schemas.py --write"
HTTP_METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")
ERROR_RESPONSE_REF = "#/components/schemas/ErrorResponse"
READINESS_REF = "#/components/schemas/ReadinessModel"
READINESS_DOWN = ("get", "/api/ready", "503")
HOOKS_PATH = "/api/v1/hooks"
HOOKS_TOKEN_PATH = "/api/v1/hooks/{token}"
HOOK_STATUSES = ("202", "400", "404", "409", "413", "429")
WEBHOOK_ROLE = "Role: webhook token."
SECURITY_BY_ROLE: dict[str, list[dict[str, list[str]]] | None] = {
    "Role: none.": None,
    "Role: any user.": [{"apiToken": []}],
    "Role: administrator.": [{"apiToken": []}],
    WEBHOOK_ROLE: [{"webhookToken": []}],
}
SCHEMA_VERSIONS = {
    "log-record-v2.schema.json": ("schema_version", 2),
    "activity-record-v2.schema.json": ("schema_version", 2),
    "export-manifest-v1.schema.json": ("format_version", 1),
    "export-manifest-v2.schema.json": ("format_version", 2),
    "export-integrity-v2.schema.json": ("format_version", 2),
    "volume-manifest-v1.schema.json": ("format_version", 1),
    "backup-manifest-v1.schema.json": ("format_version", 1),
    "notification-webhook-v1.schema.json": ("schema_version", 1),
}
SCHEMA_FILES = sorted(SCHEMA_VERSIONS)
LOG_CONTEXT = LogContext("dockmin", 2, "production", None)
CONTAINER_SOURCE = container_source(
    container_id="c" * 64, container_name="web", image="nginx:1.27", labels={}
)
LOG_TIME_NS = 1_767_225_600_000_000_000
NOTICE_TEXT = "the download stopped"
PLACEHOLDER_MAC = "0" * 64
DIGEST = "ab" * 32
BACKUP_FIELDS = Manifest(
    format_version=FORMAT_VERSION,
    schema_version=15,
    created_at="2026-03-04T05:06:07Z",
    product_version="1.2.3",
    instance_id="a" * 32,
    key_version=2,
    key_fingerprint="0123456789abcdef",
    administrators=("alice", "bob"),
    members=(
        MemberEntry("database.sqlite3", 4096, DIGEST),
        MemberEntry(f"stacks/{'1' * 32}/compose.yaml", 12, DIGEST),
    ),
    mac="",
)


def _committed_openapi() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((SCHEMAS_DIRECTORY / OPENAPI_FILE).read_text("utf-8"))
    return loaded


DOCUMENT = _committed_openapi()
OPERATIONS = sorted(
    (method, path)
    for path, item in DOCUMENT["paths"].items()
    for method in item
    if method in HTTP_METHODS
)
OPERATION_PARAMS = [pytest.param(m, p, id=f"{m.upper()} {p}") for m, p in OPERATIONS]
SCHEMA_PARAMS = [pytest.param(name, id=name) for name in SCHEMA_FILES]


def _operation(method: str, path: str) -> dict[str, Any]:
    operation: dict[str, Any] = DOCUMENT["paths"][path][method]
    return operation


def _error_statuses(operation: dict[str, Any]) -> list[str]:
    return [code for code in operation["responses"] if code[0] in "45"]


def _expected_error_model(method: str, path: str, code: str) -> str:
    return READINESS_REF if (method, path, code) == READINESS_DOWN else ERROR_RESPONSE_REF


def _reference_of(response: dict[str, Any]) -> str | None:
    schema = response.get("content", {}).get("application/json", {}).get("schema", {})
    reference: str | None = schema.get("$ref")
    return reference


@pytest.fixture(scope="module")
def built() -> dict[str, bytes]:
    return build()


@pytest.fixture(scope="module")
def application_routes() -> set[tuple[str, str]]:
    application = build_app(AppOptions(BUILD_MAX_CONCURRENT_REQUESTS, development_checks=False))
    return {
        (method.lower(), context.path)
        for context in iter_route_contexts(application.router.routes)
        if context.path is not None and (context.path == "/api" or context.path.startswith("/api/"))
        for method in context.methods or ()
    }


def test_committed_schema_files_equal_a_fresh_build_and_a_second_build_is_identical(
    built: dict[str, bytes],
) -> None:
    second = build()

    stale = [
        name
        for name, content in built.items()
        if (SCHEMAS_DIRECTORY / name).read_bytes() != content
    ]

    assert not stale, f"stale schemas/{', schemas/'.join(stale)}; run: {REGENERATE_COMMAND}"
    assert second == built


def test_every_api_route_appears_in_the_openapi_paths_exactly_once_and_nothing_else_does(
    application_routes: set[tuple[str, str]],
) -> None:
    documented = [(method, path) for method, path in OPERATIONS]

    assert sorted(documented) == sorted(application_routes)
    assert len(documented) == len(set(documented))


@pytest.mark.parametrize(("method", "path"), OPERATION_PARAMS)
def test_an_operation_has_a_summary(method: str, path: str) -> None:
    assert _operation(method, path).get("summary", "").strip()


@pytest.mark.parametrize(("method", "path"), OPERATION_PARAMS)
def test_an_operation_description_begins_with_a_role_line(method: str, path: str) -> None:
    description = _operation(method, path).get("description", "")

    assert description.startswith(tuple(SECURITY_BY_ROLE))


@pytest.mark.parametrize(("method", "path"), OPERATION_PARAMS)
def test_an_operation_declares_the_security_its_role_implies(method: str, path: str) -> None:
    operation = _operation(method, path)
    role = next(role for role in SECURITY_BY_ROLE if operation["description"].startswith(role))
    path_form = (method, path) == ("post", HOOKS_TOKEN_PATH)
    expected = None if path_form else SECURITY_BY_ROLE[role]

    assert operation.get("security") == expected
    assert ("security" in operation) is (expected is not None)


@pytest.mark.parametrize(("method", "path"), OPERATION_PARAMS)
def test_every_declared_error_response_has_a_description_and_the_shared_error_model(
    method: str, path: str
) -> None:
    operation = _operation(method, path)

    problems = [
        code
        for code in _error_statuses(operation)
        if not operation["responses"][code].get("description", "").strip()
        or _reference_of(operation["responses"][code]) != _expected_error_model(method, path, code)
    ]

    assert not problems


@pytest.mark.parametrize("path", [HOOKS_PATH, HOOKS_TOKEN_PATH])
def test_a_hooks_operation_declares_the_webhook_role_and_its_statuses(path: str) -> None:
    operation = _operation("post", path)

    assert operation["description"].startswith(WEBHOOK_ROLE)
    assert set(HOOK_STATUSES) <= set(operation["responses"])
    assert _reference_of(operation["responses"]["202"]) == "#/components/schemas/WebhookAnswer"


def test_the_hooks_bearer_form_declares_the_webhook_scheme_and_no_validation_error() -> None:
    operation = _operation("post", HOOKS_PATH)

    assert operation["security"] == [{"webhookToken": []}]
    assert "422" not in operation["responses"]


def test_the_hooks_path_form_declares_no_security_or_422_and_describes_its_token_parameter() -> (
    None
):
    operation = _operation("post", HOOKS_TOKEN_PATH)
    [token] = [item for item in operation["parameters"] if item["name"] == "token"]

    assert "security" not in operation
    assert token["in"] == "path"
    assert "webhook token" in token["description"].lower()
    assert "422" not in operation["responses"]


def test_the_document_is_version_one_with_both_bearer_schemes_and_no_validation_components() -> (
    None
):
    schemas = DOCUMENT["components"]["schemas"]
    reasons = schemas["ReasonCode"]

    assert DOCUMENT["info"]["version"] == API_VERSION == "v1"
    for scheme in ("apiToken", "webhookToken"):
        assert DOCUMENT["components"]["securitySchemes"][scheme]["type"] == "http"
        assert DOCUMENT["components"]["securitySchemes"][scheme]["scheme"] == "bearer"
    assert reasons["enum"]
    assert reasons["enum"] == sorted(reasons["enum"])
    assert not {"HTTPValidationError", "ValidationError"} & set(schemas)


def _reason_constants(source: str) -> Iterator[str]:
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            for keyword in node.keywords:
                value = keyword.value
                if (
                    keyword.arg == "reason"
                    and isinstance(value, ast.Constant)
                    and isinstance(value.value, str)
                ):
                    yield value.value


def test_every_literal_reason_passed_in_the_api_modules_is_a_reason_code_member() -> None:
    literals = {
        f"{path.name}: {reason}"
        for path in sorted((ROOT / "app" / "api").glob("*.py"))
        for reason in _reason_constants(path.read_text(encoding="utf-8"))
    }
    members = {code.value for code in ReasonCode}

    unknown = sorted(entry for entry in literals if entry.split(": ", 1)[1] not in members)

    assert literals
    assert not unknown


@pytest.mark.parametrize("name", SCHEMA_FILES)
def test_a_json_schema_file_declares_its_dialect_id_title_and_version_constant(name: str) -> None:
    schema = json.loads((SCHEMAS_DIRECTORY / name).read_text("utf-8"))
    version_field, version = SCHEMA_VERSIONS[name]

    assert schema["$schema"] == JSON_SCHEMA_DIALECT
    assert schema["$id"] == name
    assert schema["title"].strip()
    assert _version_constants(schema, version_field) == {version}


def _version_constants(schema: dict[str, Any], field: str) -> set[int]:
    pools = [schema] if "properties" in schema else schema.get("$defs", {}).values()
    return {
        pool["properties"][field]["const"]
        for pool in pools
        if field in pool.get("properties", {}) and "const" in pool["properties"][field]
    }


def test_the_backup_manifest_schema_pins_the_format_name() -> None:
    schema = json.loads((SCHEMAS_DIRECTORY / "backup-manifest-v1.schema.json").read_text("utf-8"))

    assert schema["properties"]["format"]["const"] == "dockmin-backup" == FORMAT


def _log_lines() -> list[tuple[str, bytes]]:
    plain = LogLine("stdout", "hello", None, LOG_TIME_NS)
    structured = LogLine("stderr", '{"level":"ERROR","code":3}', None, LOG_TIME_NS)
    return [
        ("plain text line", encode_log_line(plain, LOG_CONTEXT, CONTAINER_SOURCE)),
        ("json line with a level", encode_log_line(structured, LOG_CONTEXT, CONTAINER_SOURCE)),
        ("notice", encode_notice(NOTICE_TEXT)),
    ]


@pytest.mark.parametrize(
    "data", [data for _, data in _log_lines()], ids=[label for label, _ in _log_lines()]
)
def test_a_log_record_the_producer_writes_validates_against_the_published_type(
    data: bytes,
) -> None:
    record = TypeAdapter(LogFileRecord).validate_json(data.splitlines()[0])

    assert record["schema_version"] == 2


@pytest.mark.parametrize(
    "detail", [{"reason": "budget", "attempt": 3}, None], ids=["with detail", "without detail"]
)
def test_an_activity_record_the_producer_writes_validates_against_the_published_type(
    detail: dict[str, Any] | None,
) -> None:
    event = ActivityEvent(
        id=1,
        category="user_action",
        actor_type="user",
        actor_user_id=None,
        actor_subsystem=None,
        rule_id=None,
        job_run_id=None,
        request_id=None,
        environment_id=None,
        target_type="container",
        target_id=None,
        action="container_started",
        result="success",
        detail=detail,
        occurred_at="2030-01-01T00:00:00Z",
    )
    data = ndjson_rows([ExportRow(event, "operator", None)])

    record = TypeAdapter(ActivityRecord).validate_json(data.splitlines()[0])

    assert record["detail"] == detail


@pytest.mark.parametrize(
    "description", [stack_description(), container_description()], ids=["stack", "container"]
)
def test_an_export_manifest_the_producer_writes_validates_against_the_published_type(
    description: Any,
) -> None:
    data = manifest_bytes(prepared(description).manifest)

    manifest = TypeAdapter(ExportManifest).validate_json(data)

    assert manifest.format_version == 2


def test_a_volume_manifest_the_producer_writes_validates_against_the_published_type() -> None:
    data = volume_manifest_bytes(volume_manifest())

    manifest = TypeAdapter(VolumeManifest).validate_json(data)

    assert manifest.format_version == 1


def _signed_backup() -> bytes:
    return encode_manifest(BACKUP_FIELDS, mac=lambda _payload: PLACEHOLDER_MAC)


def test_a_backup_manifest_the_producer_writes_is_accepted_by_the_decoder_and_the_type() -> None:
    data = _signed_backup()

    decoded = decode_manifest(data)
    document = TypeAdapter(BackupManifestDocument).validate_json(data)

    assert decoded.format_version == document["format_version"] == FORMAT_VERSION


def test_a_backup_manifest_with_an_unknown_key_is_refused_by_the_decoder_and_the_type() -> None:
    extended = canonical_json({**json.loads(_signed_backup()), "unexpected": 1})

    with pytest.raises(ArchiveRefused):
        decode_manifest(extended)
    with pytest.raises(ValueError):
        TypeAdapter(BackupManifestDocument).validate_json(extended)


STALE_PATH = "/api/v1/things"
STALE_SCHEMA = "Reason"
STALE_FORMAT = "thing-v1.schema.json"
STALE_DEFINITION = "Thing"


def _synthetic_openapi(*, statuses: list[str], parameters: list[str], reasons: list[str]) -> bytes:
    document = {
        "paths": {
            STALE_PATH: {
                "get": {
                    "parameters": [{"in": "query", "name": name} for name in parameters],
                    "responses": {status: {} for status in statuses},
                }
            }
        },
        "components": {"schemas": {STALE_SCHEMA: {"enum": reasons}}},
    }
    return json.dumps(document).encode("utf-8")


def _synthetic_format(properties: list[str]) -> bytes:
    definition: dict[str, Any] = {"properties": {name: {} for name in properties}}
    return json.dumps({"$defs": {STALE_DEFINITION: definition}}).encode("utf-8")


@pytest.fixture(scope="module")
def stale_openapi_lines() -> list[str]:
    committed = _synthetic_openapi(
        statuses=["200", "409"], parameters=["limit", "cursor"], reasons=["busy", "paused"]
    )
    rebuilt = _synthetic_openapi(statuses=["200"], parameters=["limit"], reasons=["busy"])

    return _stale_details(OPENAPI_FILE, committed, rebuilt)


@pytest.mark.parametrize(
    "expected",
    [
        f"removed response: GET {STALE_PATH} 409",
        f"removed parameter: GET {STALE_PATH} query cursor",
        f'removed enum value: #/components/schemas/{STALE_SCHEMA} "paused"',
    ],
    ids=["response code", "parameter", "enum value"],
)
def test_stale_details_reports_what_the_rebuilt_openapi_document_removed(
    stale_openapi_lines: list[str], expected: str
) -> None:
    assert expected in stale_openapi_lines


def test_stale_details_reports_a_property_removed_from_a_format_file_definition() -> None:
    committed = _synthetic_format(["kept", "dropped"])
    rebuilt = _synthetic_format(["kept"])

    lines = _stale_details(STALE_FORMAT, committed, rebuilt)

    assert lines == [
        f"removed property: {STALE_FORMAT}#/$defs/{STALE_DEFINITION}/properties/dropped"
    ]


def test_stale_details_reports_nothing_for_a_committed_file_that_is_not_json() -> None:
    assert _stale_details(OPENAPI_FILE, b"not json", b"{}") == []


WEBHOOK_SCHEMA_FILE = "notification-webhook-v1.schema.json"
WEBHOOK_SENT_AT = datetime(2030, 1, 2, 3, 4, 5, tzinfo=UTC)
WEBHOOK_EVENT_TIME = datetime(2030, 1, 2, 3, 4, 0, tzinfo=UTC)
WEBHOOK_TYPES = {
    "object": dict,
    "array": list,
    "string": str,
    "integer": int,
    "null": type(None),
}


def _webhook_schema() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(
        (SCHEMAS_DIRECTORY / WEBHOOK_SCHEMA_FILE).read_text("utf-8")
    )
    return loaded


def _violations(value: Any, schema: dict[str, Any], root: dict[str, Any], path: str) -> list[str]:
    """Check a value against the JSON Schema keywords the generated file uses."""
    if "$ref" in schema:
        target: Any = root
        for part in schema["$ref"].removeprefix("#/").split("/"):
            target = target[part]
        return _violations(value, target, root, path)
    if "anyOf" in schema:
        options = [_violations(value, option, root, path) for option in schema["anyOf"]]
        return [] if any(not found for found in options) else [f"{path}: matches no anyOf option"]
    if "const" in schema and value != schema["const"]:
        return [f"{path}: expected {schema['const']!r}"]
    if "enum" in schema and value not in schema["enum"]:
        return [f"{path}: not one of {schema['enum']!r}"]
    expected = WEBHOOK_TYPES[schema["type"]]
    if not isinstance(value, expected) or (expected is int and isinstance(value, bool)):
        return [f"{path}: expected {schema['type']}"]
    found: list[str] = []
    if isinstance(value, dict) and "properties" in schema:
        found += [
            f"{path}.{name}: missing" for name in schema.get("required", []) if name not in value
        ]
        for name, member in value.items():
            if name in schema["properties"]:
                found += _violations(member, schema["properties"][name], root, f"{path}.{name}")
    if isinstance(value, dict) and "additionalProperties" in schema:
        found += [
            problem
            for name, member in value.items()
            if name not in schema.get("properties", {})
            for problem in _violations(
                member, schema["additionalProperties"], root, f"{path}.{name}"
            )
        ]
    if isinstance(value, list):
        found += [
            problem
            for index, member in enumerate(value)
            for problem in _violations(member, schema["items"], root, f"{path}[{index}]")
        ]
    return found


def _webhook_event(**overrides: Any) -> NotificationEvent:
    fields: dict[str, Any] = {
        "id": 1,
        "type": "container_removed",
        "label": "Container removed",
        "result": "success",
        "actor_type": "user",
        "actor_name": "operator",
        "actor_rule": None,
        "target_type": "container",
        "target_name": "web",
        "environment_id": None,
        "environment_name": None,
        "time": WEBHOOK_EVENT_TIME,
    }
    return NotificationEvent(**{**fields, **overrides})


MAXIMAL_EVENT = _webhook_event(
    result="failure",
    actor_type="subsystem",
    actor_name="container-updater",
    actor_rule="nightly",
    environment_id=3,
    environment_name="production",
    link="https://dock.example.test/activity/1",
    target_id="c" * 64,
    run_id=9,
    details=EventDetails(
        reason="pull_failed",
        reference="evt-1",
        image_before="nginx:1.26",
        image_after="nginx:1.27",
        digest_before="sha256:" + "a" * 64,
        digest_after="sha256:" + "b" * 64,
        role_before="user",
        role_after="administrator",
        address="ops@example.test",
    ),
)
MINIMAL_EVENT = _webhook_event()
WEBHOOK_BODY_EVENTS = [
    pytest.param(
        MAXIMAL_EVENT, (UnsentNote("user_changed", "User or role changed", 2),), id="maximal"
    ),
    pytest.param(MINIMAL_EVENT, (), id="minimal"),
]


@pytest.mark.parametrize(("event", "unsent"), WEBHOOK_BODY_EVENTS)
def test_a_generic_webhook_body_the_renderer_produces_validates_against_the_published_schema(
    event: NotificationEvent, unsent: tuple[UnsentNote, ...]
) -> None:
    schema = _webhook_schema()
    rendered = webhook_body("chat", [event], WEBHOOK_SENT_AT, unsent=unsent).rendering

    body = json.loads(rendered)

    assert _violations(body, schema, schema, "$") == []


def test_the_published_webhook_schema_rejects_a_body_missing_a_key_or_with_a_wrong_type() -> None:
    schema = _webhook_schema()
    body = json.loads(webhook_body("chat", [MINIMAL_EVENT], WEBHOOK_SENT_AT).rendering)
    del body["events"][0]["actor"]["name"]
    body["schema_version"] = 2
    body["events"][0]["details"] = {"address": 5}
    body["events"][0]["actor"]["type"] = "robot"

    problems = _violations(body, schema, schema, "$")

    assert "$.schema_version: expected 1" in problems
    assert "$.events[0].actor.name: missing" in problems
    assert "$.events[0].details.address: expected string" in problems
    assert any(problem.startswith("$.events[0].actor.type: not one of") for problem in problems)


def test_the_published_webhook_schema_lists_anonymous_among_the_actor_types() -> None:
    schema = _webhook_schema()

    assert schema["$defs"]["ActorType"]["enum"] == [
        "user",
        "subsystem",
        "anonymous",
    ]


@pytest.fixture
def webhook_schema_only(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    committed = (SCHEMAS_DIRECTORY / WEBHOOK_SCHEMA_FILE).read_bytes()
    monkeypatch.setattr(public_schemas, "SCHEMAS_DIRECTORY", tmp_path)
    monkeypatch.setattr(public_schemas, "build", lambda: {WEBHOOK_SCHEMA_FILE: committed})
    return tmp_path


def test_check_mode_passes_for_a_matching_webhook_schema_and_fails_for_a_drifted_one(
    webhook_schema_only: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = webhook_schema_only / WEBHOOK_SCHEMA_FILE
    target.write_bytes((SCHEMAS_DIRECTORY / WEBHOOK_SCHEMA_FILE).read_bytes())
    matching = public_schemas.main(["--check"])
    drifted = json.loads(target.read_text("utf-8"))
    drifted["$defs"]["ActorBody"]["properties"]["extra"] = {"type": "string"}
    target.write_text(json.dumps(drifted), encoding="utf-8")

    stale = public_schemas.main(["--check"])

    output = capsys.readouterr().out
    assert (matching, stale) == (0, 1)
    assert f"stale: schemas/{WEBHOOK_SCHEMA_FILE}" in output
    assert f"removed property: {WEBHOOK_SCHEMA_FILE}#/$defs/ActorBody/properties/extra" in output
    assert REGENERATE_COMMAND in output
