Rules for the content of a container or service log record: how a line is classified, how `level` is derived, the notice objects, and the line forms of the text downloads. The key sets and the file format are on [Log format](Reference-Log-Format#container-log-record).

## Payload and message

A line is classified after the line handling, so a record holds what the Logs tab shows.

| Line | Written as |
|---|---|
| A JSON object | `format` `json`, with `payload` and no `message` |
| Text | `format` `text`, with `message` |
| A JSON array, string, number, `true`, `false` or `null` | `format` `text`, with `message` |
| An object holding `NaN`, `Infinity` or `-Infinity` | `format` `text`, with `message` |
| An object holding a number that cannot be read back: a float that overflows, an integer with thousands of digits | `format` `text`, with `message` |
| An object nested more than 32 levels deep. The outermost is level 1; objects and arrays both count | `format` `text`, with `message` |
| A line cut at 16 KiB | `format` `text`, with `message` |
| An object whose decoded keys or strings hold a C0 control character other than tab, line feed and carriage return, DEL (U+007F) or a C1 control character (U+0080 to U+009F) | `format` `text`, with `message` |
| An object whose decoded keys and strings hold tab, line feed or carriage return | `format` `json`, with `payload` |
| Invalid JSON | `format` `text`, with `message` |

- A key repeated within an object keeps its last value. The earlier values are not in `payload`.
- `payload` is written again from the parsed object: whitespace between tokens is dropped, numbers take their canonical form, and the order of keys is kept.

## Level

`level` is present only when `format` is `json`. It is the first of the object's top-level keys `level`, `severity` and `lvl`, in that order, whose value is a string of 1 to 32 characters, lower-cased.

- A numeric value gives no `level`: numbers are not mapped to names. A key whose value is not a string of that length is passed over and the next key is tried.
- `level` is never taken from `stream`, and a text record has none.
- `payload` keeps the application's own value unchanged, such as `"level":"INFO"`.

## Notice objects

A notice object stands in for each line of the text format that is not a log line. It holds `schema_version` and `notice`, the text of that line, and none of the other keys. A reader checks for `notice` before it reads a record as a log line.

| Notice | When |
|---|---|
| `[output stopped at the 100000-line limit]` | The line cap |
| `[output stopped at the 32 MiB limit]` | The size cap |
| `[output stopped at the 120-second limit]` | The time cap |
| `[output stopped: the Docker host stopped answering]` | The host stopped answering after the file had started |
| `[N container(s) could not be read and are not shown]` | First line of a Compose stack download with unreadable containers |
| `[output of <prefix> could not be read]` | Last line of a Compose stack download for a container that could not be read |

- A stack download that ends with one of the last two is incomplete.

## Text download lines

| Download | Line |
|---|---|
| Container | `[stdout \|stderr ][timestamp ]text`. The stream label is written only when both streams are selected, and the timestamp only when timestamps are on and the line has one. There is no `<prefix>` |
| Compose stack | `[stdout \|stderr ][timestamp ]<prefix> <text>`. `<prefix>` is the service name, `<service>.<n>` when a service has more than one container, or `(unknown)` when the container has no service label |
| Swarm service | `[stdout \|stderr ][timestamp ]{task} text`. `{task}` is `{service}.{slot}.{task}` for a replicated service and `{service}.{node host name}.{task}` for a global one, the task being the first 12 characters of the task id. A line with no task shows `-` |

- A container text download is named `{name}-{12-character id}-{UTC YYYYMMDDTHHMMSSZ}.log` ([Download](Usage-Containers-Logs-and-Stats#download)).
- A Swarm service log download takes `format`: `text` (default) or `ndjson`. Any other value is refused with `Choose text or ndjson.`
- A Swarm service text download is named `{name}-{12-character id}-{UTC time}.log`. With `ndjson` the filename ends `.ndjson`.

## See also

- [Log format](Reference-Log-Format)
- [Logs](Usage-Containers-Logs-and-Stats)
- [Log exporter](Operations-Automation-Log-Exporter)
