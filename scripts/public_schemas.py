"""Generate and check the committed JSON Schema and OpenAPI files under schemas/."""

import argparse
import copy
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from app.api.openapi_metadata import SECURITY_SCHEMES
from app.backup.manifest import BackupManifestDocument
from app.main import AppOptions, build_app
from app.notifications.formats import SCHEMA_VERSION as WEBHOOK_SCHEMA_VERSION
from app.notifications.formats import WebhookBody
from app.services.activity_ndjson import ActivityRecord
from app.services.export_integrity import IntegrityRecord
from app.services.export_manifest import ExportManifest
from app.services.log_ndjson import LogFileRecord
from app.services.volume_manifest import VolumeManifest

SCHEMAS_DIRECTORY = Path(__file__).resolve().parent.parent / "schemas"
JSON_SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"
API_VERSION = "v1"
BUILD_MAX_CONCURRENT_REQUESTS = 64
FORBIDDEN_COMPONENTS = frozenset({"HTTPValidationError", "ValidationError"})
VALIDATION_FREE_OPERATIONS = (("post", "/api/v1/hooks/{token}"),)
HTTP_METHODS = frozenset({"get", "put", "post", "delete", "options", "head", "patch", "trace"})
REGENERATE_COMMAND = "run: python scripts/public_schemas.py --write"

FORMATS: tuple[tuple[str, Any, str, dict[str, Any]], ...] = (
    (
        "log-record-v2.schema.json",
        LogFileRecord,
        "dockmin log record, version 2",
        {"schema_version": 2},
    ),
    (
        "activity-record-v2.schema.json",
        ActivityRecord,
        "dockmin activity record, version 2",
        {"schema_version": 2},
    ),
    (
        "export-manifest-v2.schema.json",
        ExportManifest,
        "dockmin export manifest, version 2",
        {"format_version": 2},
    ),
    (
        "export-integrity-v2.schema.json",
        IntegrityRecord,
        "dockmin export integrity record, version 2",
        {"format_version": 2},
    ),
    (
        "volume-manifest-v1.schema.json",
        VolumeManifest,
        "dockmin volume manifest, version 1",
        {"format_version": 1},
    ),
    (
        "backup-manifest-v1.schema.json",
        BackupManifestDocument,
        "dockmin backup manifest, version 1",
        {"format_version": 1, "format": "dockmin-backup"},
    ),
    (
        "notification-webhook-v1.schema.json",
        WebhookBody,
        "dockmin notification webhook body, version 1",
        {"schema_version": WEBHOOK_SCHEMA_VERSION},
    ),
)


def _references(node: Any) -> Iterator[str]:
    match node:
        case {"$ref": str(ref)}:
            yield ref
            for value in node.values():
                yield from _references(value)
        case dict():
            for value in node.values():
                yield from _references(value)
        case list():
            for value in node:
                yield from _references(value)


def _component_name(ref: str) -> tuple[str, str] | None:
    prefix = "#/components/"
    if not ref.startswith(prefix):
        return None
    section, _, name = ref.removeprefix(prefix).partition("/")
    return section, name


def _prune_components(document: dict[str, Any]) -> None:
    components: dict[str, dict[str, Any]] = document.get("components", {})
    reachable: set[tuple[str, str]] = set()
    pending = list(_references(document["paths"]))
    while pending:
        key = _component_name(pending.pop())
        if key is None or key in reachable:
            continue
        section, name = key
        target = components.get(section, {}).get(name)
        if target is None:
            continue
        reachable.add(key)
        pending.extend(_references(target))
    for section in list(components):
        if section == "securitySchemes":
            continue
        components[section] = {
            name: value
            for name, value in components[section].items()
            if (section, name) in reachable
        }
        if not components[section]:
            del components[section]


def _operations(document: dict[str, Any]) -> Iterator[tuple[str, str]]:
    for path, item in document.get("paths", {}).items():
        for method in item:
            if method in HTTP_METHODS:
                yield method.upper(), path


def _drop_automatic_validation_responses(document: dict[str, Any]) -> None:
    """Remove FastAPI's generated 422 where the endpoint answers malformed input itself."""
    for method, path in VALIDATION_FREE_OPERATIONS:
        responses = document["paths"][path][method]["responses"]
        schema = responses.get("422", {}).get("content", {}).get("application/json", {})
        if schema.get("schema", {}).get("$ref") == "#/components/schemas/HTTPValidationError":
            del responses["422"]


def _build_openapi() -> dict[str, Any]:
    app = build_app(AppOptions(BUILD_MAX_CONCURRENT_REQUESTS, development_checks=False))
    document = copy.deepcopy(app.openapi())

    document["paths"] = {
        path: item
        for path, item in document["paths"].items()
        if path == "/api" or path.startswith("/api/")
    }
    _drop_automatic_validation_responses(document)
    document.setdefault("components", {})["securitySchemes"] = copy.deepcopy(SECURITY_SCHEMES)
    _prune_components(document)
    document["info"]["version"] = API_VERSION

    leftover = FORBIDDEN_COMPONENTS & set(document["components"].get("schemas", {}))
    if leftover:
        referencing = sorted(
            f"{method} {path}"
            for method, path in _operations(document)
            if any(
                (key := _component_name(ref)) is not None and key[1] in FORBIDDEN_COMPONENTS
                for ref in _references(document["paths"][path][method.lower()])
            )
        )
        raise SystemExit(
            f"openapi.json still references {sorted(leftover)} from: {', '.join(referencing)}"
        )
    return document


def _has_constants(schema: dict[str, Any], constants: dict[str, Any]) -> bool:
    properties = schema.get("properties", {})
    return all(
        name in properties and properties[name].get("const") == value
        for name, value in constants.items()
    )


def _resolve(schema: dict[str, Any], root: dict[str, Any]) -> dict[str, Any]:
    ref = schema.get("$ref")
    if ref is None:
        return schema
    target: dict[str, Any] = root
    for part in ref.removeprefix("#/").split("/"):
        target = target[part]
    return target


def _members(schema: dict[str, Any]) -> list[dict[str, Any]]:
    options = schema.get("anyOf") or schema.get("oneOf")
    if options is None:
        return [_resolve(schema, schema)]
    return [_resolve(option, schema) for option in options]


def _build_format(
    name: str, annotation: Any, title: str, constants: dict[str, Any]
) -> dict[str, Any]:
    generated = TypeAdapter(annotation).json_schema(mode="validation")
    members = _members(generated)
    missing = [
        member.get("title", "?") for member in members if not _has_constants(member, constants)
    ]
    if missing:
        raise SystemExit(f"{name}: no const {constants} on: {', '.join(missing)}")
    return {"$schema": JSON_SCHEMA_DIALECT, "$id": name, "title": title, **generated}


def _encode(document: dict[str, Any]) -> bytes:
    return (json.dumps(document, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def build() -> dict[str, bytes]:
    """Return every generated file's bytes keyed by its name under schemas/."""
    files = {"openapi.json": _encode(_build_openapi())}
    for name, annotation, title, constants in FORMATS:
        files[name] = _encode(_build_format(name, annotation, title, constants))
    return files


def _enum_values(schema: dict[str, Any]) -> set[str]:
    return {json.dumps(value) for value in schema.get("enum", [])}


def _removed_properties(old: dict[str, Any], new: dict[str, Any], prefix: str) -> list[str]:
    kept = new.get("properties", {})
    return [
        f"removed property: {prefix}/properties/{field}"
        for field in old.get("properties", {})
        if field not in kept
    ]


def _operation_details(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    for method, path in _operations(old):
        replacement = new.get("paths", {}).get(path, {}).get(method.lower())
        if replacement is None:
            lines.append(f"removed operation: {method} {path}")
            continue
        before = old["paths"][path][method.lower()]
        lines.extend(
            f"removed response: {method} {path} {status}"
            for status in before.get("responses", {})
            if status not in replacement.get("responses", {})
        )
        kept = {(p.get("in"), p.get("name")) for p in replacement.get("parameters", [])}
        lines.extend(
            f"removed parameter: {method} {path} {p.get('in')} {p.get('name')}"
            for p in before.get("parameters", [])
            if (p.get("in"), p.get("name")) not in kept
        )
    return lines


def _schema_details(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    old_schemas = old.get("components", {}).get("schemas", {})
    new_schemas = new.get("components", {}).get("schemas", {})
    for model, definition in old_schemas.items():
        replacement = new_schemas.get(model, {})
        lines.extend(_removed_properties(definition, replacement, f"#/components/schemas/{model}"))
        lines.extend(
            f"removed enum value: #/components/schemas/{model} {value}"
            for value in sorted(_enum_values(definition) - _enum_values(replacement))
        )
    return lines


def _format_details(name: str, old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    lines = _removed_properties(old, new, f"{name}#")
    for model, definition in old.get("$defs", {}).items():
        lines.extend(
            _removed_properties(
                definition, new.get("$defs", {}).get(model, {}), f"{name}#/$defs/{model}"
            )
        )
    return lines


def _stale_details(name: str, committed: bytes, built: bytes) -> list[str]:
    try:
        old = json.loads(committed)
    except ValueError:
        return []
    new = json.loads(built)
    if name != "openapi.json":
        return _format_details(name, old, new)
    return [*_operation_details(old, new), *_schema_details(old, new)]


def _write(files: dict[str, bytes]) -> int:
    SCHEMAS_DIRECTORY.mkdir(exist_ok=True)
    for name, content in files.items():
        path = SCHEMAS_DIRECTORY / name
        path.write_bytes(content)
        print(f"schemas/{name}")
    return 0


def _check(files: dict[str, bytes]) -> int:
    stale = False
    for name, content in files.items():
        path = SCHEMAS_DIRECTORY / name
        committed = path.read_bytes() if path.is_file() else None
        if committed == content:
            continue
        stale = True
        print(f"stale: schemas/{name}")
        if committed is not None:
            for line in _stale_details(name, committed, content):
                print(line)
    if stale:
        print(REGENERATE_COMMAND)
    return 1 if stale else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true", help="write the files into schemas/")
    mode.add_argument("--check", action="store_true", help="fail when a committed file is stale")
    arguments = parser.parse_args(argv)
    files = build()
    return _write(files) if arguments.write else _check(files)


if __name__ == "__main__":
    raise SystemExit(main())
