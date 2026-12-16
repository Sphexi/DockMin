dockmin writes three record formats as newline-delimited JSON (container and service log records, activity event records) and one as lines on standard output (its own log). The first two have schema files; the log lines are described here.

## Schema files

| Format | Schema file | Written by |
|---|---|---|
| Container and service log record, and its notice record (version 2) | [`schemas/log-record-v2.schema.json`](https://github.com/Sphexi/DockMin/blob/main/schemas/log-record-v2.schema.json) | NDJSON log downloads; the log exporter |
| Activity event record (version 2) | [`schemas/activity-record-v2.schema.json`](https://github.com/Sphexi/DockMin/blob/main/schemas/activity-record-v2.schema.json) | NDJSON activity download; the activity log export |
| dockmin's own log lines | None | Standard output |
| Access record | None | Standard output, when the access log is on |

- The schema files hold every key, its type, when it is present and its meaning.
- `schema_version` of a record family changes only when an existing field changes meaning or is removed. A new event or a new optional field does not change it.
- Log events by name: [Application log events](Reference-Log-Format-Events).

## Container log record

A log record is one JSON object per line, written by a container log download, a Compose stack download, a Swarm service or Swarm stack download, and the log exporter ([Logs](Usage-Containers-Logs-and-Stats#download), [Log exporter](Operations-Automation-Log-Exporter)). A download and an exported object write the same key set, so the same line gives the same record in both. The key sets are in [`schemas/log-record-v2.schema.json`](https://github.com/Sphexi/DockMin/blob/main/schemas/log-record-v2.schema.json).

| Item | Value |
|---|---|
| Media type | `application/x-ndjson` |
| Line | One JSON object ending in `\n`. No header line, no byte order mark |
| Encoding | UTF-8. Compact JSON: no spaces after `,` or `:`. Non-ASCII characters are written as themselves |
| Escaped | U+0085, U+2028 and U+2029 are written as `\u0085`, `\u2028` and `\u2029`, so a reader that splits on any Unicode line break gets one object per line |
| Key order | As in the schema's key tables |
| `schema_version` | The integer `2` on every object, notices included |
| `time` | UTC with nine fractional digits: `YYYY-MM-DDTHH:MM:SS.nnnnnnnnnZ` |
| Order | Oldest first |
| Filter and caps | As for the text download |

- A record has the common keys followed by the keys of its source. Container, Compose stack and the log exporter's container, Compose stack, label and environment targets write the container keys. Swarm service, Swarm stack and the log exporter's service target write the service keys.
- Keys 5 to 7 of the common keys take one place: a text record has `message`, a JSON record has `payload` and then `level` when it has one.
- A Compose stack download writes the `Image` of the container list for `image`, which is the image id when the reference no longer names the image the container runs. Its container keys are `container_id`, `container_name`, `image`, `compose_project` and `compose_service`.

- Container and service lines reach a reader by download or by bucket objects from `container-log-exporter`, as NDJSON.
- Container and service lines are not scrubbed. They are shipped as the container wrote them, after line handling. A secret that a container prints is in the downloaded file and in the bucket.
- Classification of a line as `json` or `text`, the `level` rule, notice objects and the text download line forms: [Container record details](Reference-Log-Format-Container-Records).

## Activity event record

An activity event record is one JSON object per event, written by the NDJSON download and by the activity log export ([Activity](Administration-Activity), [Log ingestion](Administration-Activity-Log-Ingestion)). The keys follow the order of the CSV columns after `schema_version` and are in [`schemas/activity-record-v2.schema.json`](https://github.com/Sphexi/DockMin/blob/main/schemas/activity-record-v2.schema.json).

| Item | Value |
|---|---|
| Content type | `application/x-ndjson` |
| Line | One object per event, ending in `\n`; no header line and no byte order mark |
| Encoding | UTF-8, compact JSON without spaces after `,` or `:`; non-ASCII characters are written as themselves |
| Escaped | `\u0085`, `\u2028` and `\u2029` stand for U+0085, U+2028 and U+2029 |
| Unencodable character | An unpaired surrogate is written as `?` |
| Order | Newest first in the download, oldest first in an exported object |
| Key order | The order of the schema, which is the order of the CSV columns after `schema_version` |
| Types | Integers are JSON numbers. Timestamps are strings |
| `schema_version` | `2` on every line |
| Neutralisation | None. Values are not prefixed with `'` |

- Every key is present on every line. An absent value is `null`.
- `summary`, the last key, is the event as one sentence, for people ([Summaries](Administration-Activity#summaries)). Its wording may change. Records exported by a release without the key do not have it.
- The scheduled export writes the same lines.
- The activity log reaches a reader by download, `GET /api/v1/activity` ([JSON API](Reference-JSON-API#pagination)), or bucket objects from `activity-log-exporter`, as NDJSON, CSV or JSON. Only NDJSON carries `schema_version`.
- The NDJSON download is for administrators only. Bucket objects are gzip-compressed and set `File format` to NDJSON; an automation saved without a format writes CSV.

## Application log lines

dockmin's own log is one JSON object on standard output per line, ending in a newline. The events by name, with their fields, are on [Application log events](Reference-Log-Format-Events).

| Key | Content |
|---|---|
| `timestamp` | UTC, ISO 8601 with the offset `+00:00`. The fractional seconds are omitted when zero |
| `level` | `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL` |
| `logger` | The logger's name. Lines of uvicorn's `uvicorn.error` logger are written with `uvicorn.server` |
| `message` | The event name, or the library's own text |
| `request_id` | The id of the HTTP request or WebSocket connection being served ([Request id](Reference-JSON-API#request-id)). `null` outside a request and on every line of the redirect listener |
| Event fields | The fields of the event, after `request_id` |
| `exception` | The error's frames, causes and message, on a line about an unexpected error ([Unexpected errors](#unexpected-errors)) |

- Keys appear in the order above.
- Output goes to the standard output of the dockmin container. Where it goes from there is decided by the logging driver of the Docker host.
- Sign-in lines are `login_succeeded`, `login_failed`, `login_refused` and `logout_succeeded`.
- `level` here is the upper-case level of the line. It is not the `level` of a container record.
- One HTTP request gives its `http_request` line, sign-in line, other log lines and activity rows the same `request_id`. One WebSocket connection gives its `websocket_connection` line, other log lines and activity rows the same `request_id`. Container and service records carry none.
- A client or proxy may supply the id in `X-Request-Id`, so it is a correlation key and not a unique or authenticated value. Join on `request_id` together with `actor_user_id` of the activity row and `user_id` of the log line.
- An activity row with an `anonymous` actor has no `actor_user_id`; sign-in lines of an unknown account have no `user_id`. An authentication row holds the client address in `detail.address`, and the log line holds it in `address`.
- The lines have no `schema_version`.
- `color_message`, which uvicorn adds to its lines, is not written.
- The characters ESC (U+001B) and CSI (U+009B) in a string field value are written as the text `\u001b` and `\u009b`.
- Secrets are scrubbed before the line is serialised.
- `httpx`, `httpcore` and the `websockets` loggers log at `WARNING` or above whatever the log level.
- `DOCKMIN_LOG_LEVEL` sets the level ([Configuration](Reference-Configuration#logging-and-diagnostics)).

## Unexpected errors

A line about an error dockmin did not expect carries `exception`, whatever the settings. An expected failure, such as a host that does not answer, carries only the class name in `error`.

| Part of `exception` | Content |
|---|---|
| Frames | File, line and function, at most the last 20 of each error |
| Class and message | `<class>: <message>` after the frames |
| Causes | At most 5 errors in all, joined by `caused by:` |

| Message | Written as |
|---|---|
| Any error | At most 500 characters, with secrets redacted |
| An address in it | Scheme and host only. Sign-in details, path and query are left out |
| A quoted HTTP header value | `[REDACTED]` |
| A validation error | The fields and the kind of problem. The submitted values are left out |
| Several errors raised together | Their number and class names |
| An error raised in code that handles credentials | `(message withheld)`: sign-in, encryption, backups and restore, registries, Git, object storage, notifications, webhooks, Compose, stacks and Swarm secrets |

## Access log lines

`DOCKMIN_ACCESS_LOG` is `false` by default ([Configuration](Reference-Configuration#logging-and-diagnostics)). When `true`, dockmin writes one `http_request` line for each HTTP request and one `websocket_connection` line for each WebSocket connection. The redirect listener writes lines for refusals only.

| Item | Value |
|---|---|
| Logger, level | `dockmin.access`, `INFO`. Written only when `DOCKMIN_LOG_LEVEL` is `INFO` or lower |
| `http_request` written | After the response has been sent, or after the application raised |
| `websocket_connection` written | Once, when the application call ends: after the connection closed, after the application raised, or when the upgrade was refused |
| Not logged | `/api/health` and `/api/ready` on every listener; a `308` redirect of the redirect listener |
| Covered | Every answer of the application, including `413`, `429` and `503` from the request limits |

### `http_request`

| Field | Type | Content |
|---|---|---|
| `method` | string | The HTTP method |
| `path` | string | The request path without the query string, cut at 1,024 characters with `…` appended. A restore progress path is written with its identifier as `[REDACTED]` |
| `status` | integer | The status sent. `500` when the application raised before it sent one |
| `duration_ms` | integer | Milliseconds from the start of the request until the response was sent or the application raised |
| `address` | string | The client address after the trusted proxy headers are applied. `unknown` when there is none |
| `user_id` | integer or `null` | The user of the browser sign-in or API token. `null` for an anonymous request and for a webhook call |
| `listener` | string | `redirect` on lines written by the redirect listener. Absent on every other line |

- A standard user answered `404` on an administrator route keeps their `user_id` on the line.

### `websocket_connection`

| Field | Type | Content |
|---|---|---|
| `path` | string | As in `http_request` |
| `status` | integer | `101` for an accepted connection. For a connection not accepted: the status of the HTTP response the application sent; `403` when it closed before accepting; `500` when it raised or returned without answering |
| `close_code` | integer or `null` | The first close of the connection. `1005`: the client's disconnect carries no code. `1000`: the application returned without a close. `1011`: it raised after accepting. `null`: refused by an HTTP response or no close |
| `duration_ms` | integer | Milliseconds from the start of the handshake until the application call ended |
| `address` | string | As in `http_request` |
| `user_id` | integer or `null` | As in `http_request` |
| `listener` | string | As in `http_request` |

- The line has no `method`.
- `request_id` is the id of the connection: the `X-Request-Id` header of the upgrade request when it is 1 to 64 letters, digits, `.`, `_` or `-`, otherwise a generated 32-digit hexadecimal id. The id is not sent back.
- No ticket, header value or frame content is logged.
- The `request_id` of a terminal's line is also on the terminal's activity rows.

### Redirect listener

Written only when `DOCKMIN_HTTP_MODE` is `redirect`, with `listener` set to `redirect`.

| Response | Line | `status` | `close_code` |
|---|---|---|---|
| `400`, another method or a `Host` that is not accepted | `http_request` | `400` | none |
| WebSocket handshake | `websocket_connection` | `403` | `1008` |
| `308` | None | none | none |

- `user_id` and `request_id` are `null`.
- `address` is the address of the connecting socket. The listener reads no forwarded header.

### Redaction

- Query strings are never logged.
- A webhook token in a path is written as `dkwh_<prefix>_[REDACTED]`, as in every line.

## See also

- [Application log events](Reference-Log-Format-Events)
- [Activity](Administration-Activity)
- [Archive formats](Reference-Archive-Formats)
- [Configuration](Reference-Configuration)
- [JSON API](Reference-JSON-API)
