"""NDJSON encoding of activity events, and the choice between it and CSV for exports."""

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Annotated, Final, Literal, NotRequired, TypedDict

from pydantic import Field

from app.db.repositories.activity_event import ActorType, Category, DetailValue, Outcome
from app.services.activity_csv import ExportFormat, ExportRow, csv_header, csv_rows

ACTIVITY_SCHEMA_VERSION: Final = 2
NDJSON_MEDIA_TYPE: Final = "application/x-ndjson"

# Python's str.splitlines treats these as line breaks, which would split a record in two.
_LINE_BREAKS: Final = str.maketrans({0x85: "\\u0085", 0x2028: "\\u2028", 0x2029: "\\u2029"})


class ActivityRecord(TypedDict):
    """One activity event."""

    schema_version: Annotated[Literal[2], Field(description="Version of the record format.")]
    id: Annotated[int, Field(description="The event id; never reused.")]
    occurred_at: Annotated[str, Field(description="UTC time of the event, `YYYY-MM-DDTHH:MM:SSZ`.")]
    category: Annotated[Category, Field(description="Kind of event.")]
    actor_type: Annotated[ActorType, Field(description="Kind of actor that caused the event.")]
    actor_user_id: Annotated[
        int | None, Field(description="The user, for the `user` actor type; otherwise null.")
    ]
    actor_username: Annotated[
        str | None,
        Field(
            description=(
                "The user's current username. "
                "Null when the user is gone or the actor is not a user."
            )
        ),
    ]
    actor_subsystem: Annotated[
        str | None, Field(description="The subsystem name, for the `subsystem` actor type.")
    ]
    rule_id: Annotated[
        int | None, Field(description="The automation that fired; null after it is deleted.")
    ]
    rule_name: Annotated[
        str | None, Field(description="Taken from `detail`; null when `detail` has none.")
    ]
    job_run_id: Annotated[
        int | None, Field(description="The run that wrote the row; null after it is deleted.")
    ]
    request_id: Annotated[
        str | None,
        Field(
            description=(
                "The request id. Null for a subsystem row and for a row written outside a request."
            )
        ),
    ]
    environment_id: Annotated[
        int | None,
        Field(
            description=(
                "The environment. Null for an event that is not about one host, "
                "and after the environment is deleted."
            )
        ),
    ]
    environment_name: Annotated[
        str | None, Field(description="The environment's current name; null when it is gone.")
    ]
    target_type: Annotated[str, Field(description="Type of the object acted on.")]
    target_id: Annotated[
        str | None, Field(description="The object acted on; null when no object is named.")
    ]
    action: Annotated[str, Field(description="The action name.")]
    result: Annotated[Outcome, Field(description="Whether the action succeeded.")]
    reason: Annotated[str | None, Field(description="Taken from `detail`; null when absent.")]
    message: Annotated[str | None, Field(description="Taken from `detail`; null when absent.")]
    detail: Annotated[
        dict[str, DetailValue] | None,
        Field(
            description=(
                "The whole `detail` object with keys sorted. At most 32 keys; string values "
                "are cut to 512 characters. Null when there is none."
            )
        ),
    ]
    summary: NotRequired[
        Annotated[
            str,
            Field(
                description=(
                    "The event as one plain sentence, for people. Its wording may change; "
                    "read the other fields to act on an event. Absent from older files."
                )
            ),
        ]
    ]


@dataclass(frozen=True, slots=True)
class ExportEncoding:
    """How one export format writes its header, its rows, its file name and its media type."""

    header: Callable[[], bytes]
    rows: Callable[[Sequence[ExportRow]], bytes]
    suffix: str
    media_type: str


def encode_object(record: Mapping[str, object]) -> bytes:
    """Return one JSON object as a compact UTF-8 line ending in a newline."""
    text = json.dumps(record, ensure_ascii=False, separators=(",", ":")).translate(_LINE_BREAKS)
    # A lone surrogate cannot be encoded, and one bad value must not end the stream.
    return text.encode("utf-8", errors="replace") + b"\n"


def ndjson_rows(rows: Sequence[ExportRow]) -> bytes:
    """Return one line per row; blocking work for large batches, so run it off the loop."""
    return b"".join(encode_object(_record(row)) for row in rows)


def export_encoding(export_format: ExportFormat) -> ExportEncoding:
    """Return the encoding for a format."""
    match export_format:
        case "ndjson":
            return ExportEncoding(_no_header, ndjson_rows, ".ndjson", NDJSON_MEDIA_TYPE)
        case "csv":
            return ExportEncoding(csv_header, csv_rows, ".csv", "text/csv; charset=utf-8")


def _no_header() -> bytes:
    return b""


def _record(row: ExportRow) -> ActivityRecord:
    event = row.event
    detail = event.detail or {}
    return {
        "schema_version": ACTIVITY_SCHEMA_VERSION,
        "id": event.id,
        "occurred_at": event.occurred_at,
        "category": event.category,
        "actor_type": event.actor_type,
        "actor_user_id": event.actor_user_id,
        "actor_username": row.actor_username,
        "actor_subsystem": event.actor_subsystem,
        "rule_id": event.rule_id,
        "rule_name": _string(detail.get("rule_name")),
        "job_run_id": event.job_run_id,
        "request_id": event.request_id,
        "environment_id": event.environment_id,
        "environment_name": row.environment_name,
        "target_type": event.target_type,
        "target_id": event.target_id,
        "action": event.action,
        "result": event.result,
        "reason": _string(detail.get("reason")),
        "message": _string(detail.get("message")),
        "detail": dict(sorted(detail.items())) or None,
        "summary": row.summary,
    }


def _string(value: DetailValue) -> str | None:
    match value:
        case None:
            return None
        case bool():
            return "true" if value else "false"
        case _:
            return str(value)
