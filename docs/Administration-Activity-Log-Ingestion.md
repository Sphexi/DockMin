dockmin produces four kinds of records. Each has its own format and its own way out of dockmin.

## Record families

Field tables are in [Log format](Reference-Log-Format).

| Source | Content | Where it lands | Format | `schema_version` |
|---|---|---|---|---|
| Activity log | One row per recorded action: who did what, to which object, with what result | A download, `GET /api/v1/activity`, or objects in a bucket from `activity-log-exporter` | NDJSON, CSV, or JSON | `2` in NDJSON |
| Container logs | Output of containers | A download, or objects in a bucket from `container-log-exporter` | NDJSON | `2` |
| Service logs | Output of the tasks of Swarm services | A download, or objects in a bucket from `container-log-exporter` | NDJSON | `2` |
| dockmin's own output | Operational events, sign-in lines and, when switched on, access lines for HTTP requests, WebSocket connections and refusals by the redirect listener | The standard output of the dockmin container | One JSON object per line | None |

## Activity log records

| Route in | Detail |
|---|---|
| Download | `Download NDJSON` on the Activity page, administrators only, newest first ([Activity](Administration-Activity#csv-download)) |
| JSON route | `GET /api/v1/activity`, bearer token of an administrator, paged with `next_cursor` ([JSON API](Reference-JSON-API)) |
| Bucket | `activity-log-exporter` writes gzip-compressed objects, oldest first, with `File format` set to NDJSON. An automation that was saved without a format writes CSV ([Retention and export](Administration-Activity-Retention-and-Export#export-to-a-bucket)) |

- Object keys: [Object key](Administration-Activity-Retention-and-Export#object-key).
- One JSON object per event. The key order and types are in [Log format](Reference-Log-Format#activity-event-record).
- `id` identifies a row and is never reused. A row received twice has the same `id`.
- `summary` is the event as one sentence, for people. Its wording may change; match on `action`, `result` and `detail`.
- `occurred_at` is UTC to the second. Order rows by `id` within one dockmin instance.
- `actor_username` and `environment_name` are the names at the time of the export. `detail` is a flat object with secrets already redacted.

## Container and service log records

| Route in | Detail |
|---|---|
| Download | The `Download NDJSON` link of a container's Logs tab ([Containers](Usage-Containers-Logs-and-Stats#download)), of a Compose stack ([Stacks](Usage-Stacks)), of a Swarm service ([Swarm services](Usage-Swarm-Services)) and of a Swarm stack ([Swarm stacks](Usage-Stacks-Swarm)) |
| Bucket | `container-log-exporter` writes one gzip-compressed object per container, or per task of a service, for each run with new lines. Keys: [Object storage](Administration-Object-Storage#container-logs) and [Object storage](Administration-Object-Storage#service-logs) |

- A download and an exported object give the same record for the same line.
- The exporter runs on a schedule of 900 s or more, so records reach the bucket in batches ([Log exporter](Operations-Automation-Log-Exporter)).
- A line is not repeated across the objects of one automation, and a retried upload overwrites the same key ([Log exporter](Operations-Automation-Log-Exporter#cursor)).
- Every record has the common keys followed by the container keys or the service keys. A notice object has only `schema_version` and `notice` ([Log format](Reference-Log-Format#container-log-record)).

## dockmin's own output

| Item | Detail |
|---|---|
| Destination | The standard output of the dockmin container. Where it goes from there is decided by the logging driver of the Docker host |
| Format | One JSON object per line ([Log format](Reference-Log-Format#application-log-lines)) |
| Sign-in lines | `login_succeeded`, `login_failed`, `login_refused`, `logout_succeeded` |
| Subsystem events | One `activity_recorded` line for each activity row a subsystem writes, with the summary and without command output ([Log events](Reference-Log-Format-Events#activity-and-object-storage)) |
| Unexpected errors | Carry `exception`: the frames, the causes and a redacted message ([Unexpected errors](Reference-Log-Format#unexpected-errors)) |
| Access log | `http_request`, `websocket_connection`. Off by default: `DOCKMIN_ACCESS_LOG`, and `DOCKMIN_LOG_LEVEL` at `INFO` or lower ([Access records](#access-records)) |
| Start | `application_started` carries `version`, `revision`, `instance_name` and the effective listeners |

- The key `level` of one of these lines is the upper-case log level of the line. It is not the `level` of a container record.
- The lines have no `schema_version`. The fields of an event are the ones listed for it.
- `schema_version` of a record family changes only when an existing field changes meaning or is removed. A new event or a new optional field, such as `websocket_connection` and `listener`, does not change it.

## Access records

Written with `DOCKMIN_ACCESS_LOG` set to `true`, on the logger `dockmin.access` at `INFO`. Field tables, `status` and `close_code` values: [Log format](Reference-Log-Format#access-log-lines).

| Event | One line for | Written | `listener` |
|---|---|---|---|
| `http_request` | An HTTP request | When the response has been sent or the application raised | Absent, except on the redirect listener |
| `websocket_connection` | A WebSocket connection, the container terminal | When the connection ends, or when an upgrade is refused | Absent, except on the redirect listener |

| Source | Written | Null fields |
|---|---|---|
| Application listeners | Every request and connection except `/api/health` and `/api/ready` | `user_id` for an anonymous request and a webhook call |
| Redirect listener (`listener` is `redirect`) | Responses of 400 or above, and WebSocket connections not accepted. A redirect writes nothing | `user_id` and `request_id`, always |

- The line carries the path without the query string. A WebSocket line carries no ticket, header value or frame content.
- The `websocket_connection` line of a terminal carries the `request_id` of the connection, which is also on the terminal's activity rows.

## Parsing

| Subject | Rule |
|---|---|
| `format` | `json` means the record has `payload` and no `message`. `text` means it has `message` and no `payload` |
| `level` | Present only for a `json` record with a top-level `level`, `severity` or `lvl` string. Lower-cased. Never derived from `stream`, and absent for a numeric level |
| `time` | The Engine's timestamp of the line, UTC with nine fractional digits. Use it to order lines across containers. `null` when the host sent none |
| Application timestamp | Inside `payload`, as the application wrote it. Use it to order the lines of one application |
| Duplicate keys | A key repeated within a JSON line keeps its last value in `payload` |
| Notices | An object with `notice` and no other key marks a download or stream that stopped early. Handle it before reading a record as a log line |
| `environment_name`, `host_name` | The names when the lines were read. `host_name` is `null` until the environment's status refresh has stored the host's name. Use `environment_id` as the stable key |
| `instance_name` | `DOCKMIN_INSTANCE_NAME`. It distinguishes records of several dockmin instances writing to one platform |
| Lines that are not objects | JSON arrays, scalars, lines with `NaN` or `Infinity`, lines cut at 16 KiB and lines whose decoded strings hold control characters other than tab, line feed and carriage return arrive as `text` |

## Correlation

| Source | Field that joins |
|---|---|
| dockmin's own lines | `request_id`, on every line, `null` outside a request and on every line of the redirect listener |
| Activity rows | `request_id`, the same value ([Request id](Administration-Activity#request-id)) |
| Container and service records | None. They carry no request id |

- One request gives its `http_request` line, its sign-in line, its other log lines and its activity rows the same `request_id`. One WebSocket connection gives its `websocket_connection` line, its other log lines and its activity rows the same `request_id`.
- To read the activity rows of one id, filter by it: `GET /api/v1/activity?request_id=<id>` ([Request id filter](Administration-Activity#filters)).
- A client or a proxy may supply the id in the `X-Request-Id` header, so it is a correlation key and not a unique or authenticated value. Join on `request_id` together with `actor_user_id` of the activity row and `user_id` of the log line.
- A row with an `anonymous` actor has no `actor_user_id`, and the sign-in lines of an unknown account have no `user_id`. An authentication row holds the client address in `detail.address`, and the log line holds it in `address`.
- Rows with a `subsystem` actor have a `null` `request_id`.

## Scrubbing

| Source | Handling |
|---|---|
| dockmin's own lines | Secrets are replaced with `[REDACTED]` before the line is written: values of fields with names such as password, token, secret or key, bearer tokens, passwords in URLs, webhook tokens, private keys and the encryption key |
| Activity rows | Secrets in `detail` are redacted before the row is stored. Health check output and Docker's start error are text of the workload and can hold a secret in a form dockmin does not recognise |
| Container and service lines | Not scrubbed. They are shipped as the container wrote them |

- A secret that a container prints is in the downloaded file and in the bucket.
- The access records never hold a query string.

## Bucket

| Subject | Guidance |
|---|---|
| Credential for the target | Write to the target's activity log folder only: `s3:PutObject` on that prefix ([Object storage](Administration-Object-Storage#credential)). The exporters list, read and delete nothing |
| Retention | Set on the bucket. dockmin deletes none of the exported log objects |
| Read access | Give it to the ingestion identity of the log platform only. Exported objects can hold anything the containers printed |
| Prefix | The activity log exporter, `container-logs/` and `service-logs/` share the activity log folder. Select the platform's inputs by the folder names |
| Compression | Every object is gzip-compressed, content type `application/gzip`: NDJSON, or CSV for an activity export saved with `File format` CSV |

## See also

- [Administration-Activity](Administration-Activity)
- [Administration-Activity-Retention-and-Export](Administration-Activity-Retention-and-Export)
- [Administration-Object-Storage](Administration-Object-Storage)
- [Reference-Log-Format](Reference-Log-Format)
- [Operations-Automation-Log-Exporter](Operations-Automation-Log-Exporter)
