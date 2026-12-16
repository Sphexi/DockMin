The fields an event carries and the body of a message for each channel kind, with the limits each kind imposes.

## Content

Every kind reports the same parts of an event, in this order. A part with no value is left out.

| Part | Content |
|---|---|
| Title | What happened, such as `web was restarted by Restart unhealthy`. At most 120 characters |
| Reason line | Why, such as `It was unhealthy: 3 checks failed in a row, last exit code 1 (restart 1 of 3 in 1 hour)`. At most 300 characters |
| Fields | The table below |
| `Output` | Command output, as a block of text ([Command output](Administration-Notifications#command-output)). At most the last 512 characters, line breaks kept |
| Time | When the event was recorded, ISO 8601 UTC |
| Link | `<link base URL>/activity/<event id>`, when a link base URL is set |

| Order | Field | Content |
|---|---|---|
| 1 | The type of the object, such as `Container`, `Stack`, `Environment`, `Automation`, `Registry` or `Storage target` | Its name ([Target names](#target-names)) |
| 2 | Environment | The name, when the event has an environment |
| 3 | Image | The `reference` detail |
| 4 | Check | The failed health check: exit code or `ran out of time`, how long it ran, when it ended. Or why there is no result |
| 5 | Automation | The automation's name, when the event has one |
| 6 | Actor | The username, `user <id>` for a user that no longer exists, or `anonymous`. Left out when a subsystem acted |
| 7 | Exit code | The `exit_code` detail, with `, out of memory` added for an out-of-memory kill: `137, out of memory` |
| 8 | Image id | The `image_before` and `image_after` details, as `<before> → <after>`, or `before: <value>` or `after: <value>` |
| 9 | Digest | The `digest_before` and `digest_after` details, in the same form |
| 10 | Role | The `old_role` and `new_role` details, in the same form |
| 11 | Address | The `address` detail. Shown for sign-in and user events only |
| 12 | Other details | Each further value the event holds and a message may carry, under its label, sorted by key ([Values sent](#values-sent)). A value the title or the reason line gives is not repeated |
| 13 | Run | The id of the automation run that wrote the event |
| 14 | Event | The activity event id. Left out in a test message |
| 15 | Earlier | The event that led to this one, as `<event id>: <what happened>` |

- Each field has control characters removed, runs of white space collapsed to one space, and is cut to 160 characters ending in `…`.
- A name typed by a user, and command output, are data in every format. They are escaped for the receiver's markup and never interpreted as markup.
- `://` in Slack, Teams, ntfy, Gotify and email values is broken with an invisible word joiner; the dockmin link is the only live link.
- A link over 600 characters, or not `http` or `https`, is left out.
- A message over its kind's budget drops fields, then events from its end ([Fitting a message](#fitting-a-message)).

## Target names

| Target type | Name |
|---|---|
| `user` | The username. A deleted account: the recorded `name` detail, else `deleted user`. `no such account`: a failed sign-in that matched no account. `operator command`: a lockout cleared by the `clear-lockout` command |
| `automation_rule` | The `name` detail, else the automation's current name |
| `scheduled_job` | The automation's name, else the subsystem that runs the job |
| `environment` | The environment's current name, else the `name` detail |
| Any other | The `name` detail, else the target id |

## Values sent

A message carries the values an activity event recorded, except the ones under [Values never sent](#values-never-sent). The keys are the detail keys of [Activity events](Reference-Activity-Events).

| Value | Sent |
|---|---|
| Names, counts, durations, reasons, images, digests, commits and settings of the event | Yes. Text is cut to 512 characters |
| `health_output`, `start_error`, `progress`, `log_excerpt` | Only by a channel with `Include command output` on |
| A value that is `false`, `0` or empty | No |

Named fields accept only a value of the right form. Any other value is left out of the field.

| Detail key | Accepted value |
|---|---|
| `reason` | Lower-case letters, digits and underscores, at most 64 characters |
| `exit_code` | An integer from 0 to 255 |
| `digest_before`, `digest_after` | `sha256:` and 64 lower-case hexadecimal digits |
| `old_role`, `new_role` | `administrator` or `standard` |
| `address` | An IPv4 or IPv6 address |

## Values never sent

These values stay on the event page, whatever the channel's settings.

| Reason | Detail keys |
|---|---|
| Close to a secret, an account or a private path | `username`, `identity`, `subject`, `external_identity_set`, `external_identity_cleared`, `previous_external_identity`, `endpoint`, `endpoint_host`, `previous_endpoint`, `path`, `previous_path`, `health_command`, `object_path`, `folder_path`, `deleted_paths`, `prefix`, `previous_prefix`, `secret_files`, `value_version`, `key_fingerprint`, `key_fingerprint_before`, `key_fingerprint_after` |
| An internal id that names nothing to a reader | Ids of rows, jobs, images, networks, tasks and sessions, such as `rule_id`, `job_id`, `credential_set_id`, `old_image_id`, `new_container_id`, `failed_container_id`, `update_id` |
| The message says it another way | `anonymous`, `completed`, `environment_name`, `force_updated_count`, `image_changed`, `old_control_kept`, `rule_name`, `verified` |
| A technical value of no use in a message | Such as `engine_time_nano`, `batch`, `binding`, `compose_digest`, `compose_version`, `duration_ms`, `method`, `origin`, `parts`, `schema_version`, `version_before` |
| Recorded only on events no channel can subscribe to | Such as `command`, `bucket`, `repository`, `labels`, `mounts`, `ports`, `host_paths_kept` |

- The name typed at a refused sign-in is `username`, so no message holds it.

## Webhook body

A webhook channel sends `POST` with `Content-Type: application/json`, compact UTF-8 JSON, and the headers `User-Agent: dockmin` and `Accept-Encoding: identity`. A secret header and a signature are added when set. The schema is [`schemas/notification-webhook-v1.schema.json`](https://github.com/Sphexi/DockMin/blob/main/schemas/notification-webhook-v1.schema.json).

```json
{"schema_version":1,"sent_at":"2026-10-19T14:30:05Z","channel":"Operations","events":[{"id":4821,"type":"container_restarted_by_automation","label":"Container restarted by an automation","result":"success","actor":{"type":"subsystem","name":"container-health-checker","rule":"Restart unhealthy"},"target":{"type":"container","name":"web","id":"3f9c2a1b7d10"},"environment":{"id":2,"name":"production"},"time":"2026-10-19T14:30:02Z","link":"https://dockmin.example.com/activity/4821","run_id":311,"reason":null,"details":{"reference":"nginx:1.27"},"summary":"web was restarted by Restart unhealthy because it was unhealthy (restart 1 of 3 in 1 hour)","facts":{"cause_event_id":4820,"failing_streak":3,"health_exit_code":1,"max_restarts":3,"name":"web","reference":"nginx:1.27","restarts_in_window":1,"trigger":"unhealthy","window_seconds":3600},"output":null,"earlier_event_id":4820}],"not_sent":[{"type":"container_removed","label":"Container removed","count":7}]}
```

| Key | Type | Meaning |
|---|---|---|
| `schema_version` | integer | Always `1` |
| `sent_at` | string | When the message was built, ISO 8601 UTC |
| `channel` | string | The channel's name |
| `events` | array | 1 to 20 events, oldest first |
| `events[].id` | integer | The activity event id. `0` in a test message |
| `events[].type` | string | The event type key. `test` in a test message |
| `events[].label` | string | The event type label, or the failure title of a [rollback type](Administration-Notifications-Event-Types#event-types) when `result` is `failure` |
| `events[].result` | string | `success` or `failure` |
| `events[].actor.type` | string | `user`, `subsystem` or `anonymous` |
| `events[].actor.name` | string | The username, the subsystem name, or `anonymous` |
| `events[].actor.rule` | string or `null` | The automation's name, when the row has one |
| `events[].target.type` | string | The target type |
| `events[].target.name` | string | The target's name, or its id when it has no name |
| `events[].target.id` | string or `null` | The target id as recorded. `null` when the row has none |
| `events[].environment` | object or `null` | `{"id": integer, "name": string or null}`. `null` when the event has no environment |
| `events[].time` | string | When the event was recorded, ISO 8601 UTC |
| `events[].link` | string or `null` | The link to the event, when a link base URL is set |
| `events[].run_id` | integer or `null` | The id of the automation run that wrote the event. `null` when none did |
| `events[].reason` | string or `null` | The `reason` detail of the event, when it carries a valid one |
| `events[].details` | object | The other [named values](#values-sent) present on the event, each a string, under the keys below. `{}` when none |
| `events[].summary` | string | The event in one sentence, at most 400 characters. For people: the wording may change |
| `events[].facts` | object | Every value the message may carry ([Values sent](#values-sent)), by detail key, as a string, number or `true`. `{}` when none |
| `events[].output` | string or `null` | Command output, at most the last 512 characters. `null` when there is none or the channel does not include it |
| `events[].earlier_event_id` | integer or `null` | The event that led to this one. `null` when none is recorded |
| `not_sent` | array | `{"type": string, "label": string, "count": integer}` for each event type with events [held back](Administration-Notifications#noise-limit) since the last message. `[]` when none |

| `details` key | Content |
|---|---|
| `exit_code` | The exit code as text, such as `3`, or `137, out of memory` |
| `reference` | An image reference |
| `image_before`, `image_after` | Image ids before and after a change |
| `digest_before`, `digest_after` | Image digests before and after a change |
| `role_before`, `role_after` | The role of a user before and after a change |
| `address` | A client IP address |

- The keys `target.id`, `run_id`, `reason`, `details`, `summary`, `facts`, `output`, `earlier_event_id` and `not_sent` are additions to version 1. A receiver ignores keys it does not know.
- `reason` is not repeated in `details`. `facts` repeats the values of `reason` and `details` under their detail keys.
- Act on `type`, `result`, `reason` and `facts`, not on the text of `summary`.
- With `Include command output` on, `facts` and `summary` can also hold command output.
- A test message carries `null` for `target.id`, `run_id`, `reason`, `output` and `earlier_event_id`, `{}` for `details` and `facts`, and `[]` for `not_sent`.
- A webhook message has no size budget. It carries up to 20 events.

### Signature

| Item | Value |
|---|---|
| Header | `X-Dockmin-Signature: sha256=<hex>` |
| Computed over | The exact bytes of the request body |
| Algorithm | HMAC-SHA256 with the signing key as UTF-8, written as lower-case hexadecimal |
| Sent when | A signing key is set |
| Replay | Not prevented by dockmin. A receiver that wants protection compares `sent_at` with its clock |
| Secret header | The configured name and value, sent on every request, independent of the signature |

## Link base URL

| Item | Value |
|---|---|
| Where | The `Link base URL` section of the channel list, field `Address of this dockmin`, button `Save link base URL` |
| Value | An absolute `http` or `https` address with no query or fragment, up to 512 characters, such as `https://dockmin.example.com`. A trailing slash is dropped |
| Blank | Messages carry no link |
| Refused | `Enter an absolute http or https address with no query or fragment, up to 512 characters.` |
| Applies to | Every channel. It is also the base of the webhook URL shown for a `webhook-receiver` automation ([Create a webhook](Operations-Webhooks#create-a-webhook)) |

A save reads `Settings saved.` A save that changes nothing records nothing.

## Other kinds

| Kind | Request | Content |
|---|---|---|
| ntfy | `POST <server>/<topic>`, `Content-Type: text/plain; charset=utf-8` | Headers `Title` and `Tags`. The body is the [plain-text rendering](#plain-text-rendering). `Tags` follows the [state](#colour-and-tag). A non-ASCII title is sent MIME-encoded |
| Gotify | `POST <server>/message`, `X-Gotify-Key`, JSON | `title`, `message` (the plain-text rendering) and `priority` `5` |
| Discord | `POST <webhook address>`, JSON | `content`, `embeds` and `allowed_mentions` `{"parse": []}`. Markdown, mention and emoji syntax in values is escaped. Limits are counted in UTF-16 units |
| Slack | `POST <webhook address>`, JSON | `text` and `blocks`. `&`, `<` and `>` in values are escaped, and `://` is broken with an invisible word joiner. The only live link is `Open in dockmin` |
| Microsoft Teams | `POST <webhook address>`, JSON | A `message` with one Adaptive Card (version 1.4) attachment. Markdown in values is escaped, and `://` is broken with an invisible word joiner. The only live link is `Open in dockmin` |
| Email | SMTP, plain text | Subject, From, To, Date and Message-ID headers. The body is the plain-text rendering. Carriage returns and line feeds are removed from every value placed in a header |

The title and email subject read `dockmin: <what happened>` for one event and `dockmin: <n> events` for several.

### Colour and tag

| State | Events | Discord colour | ntfy tag |
|---|---|---|---|
| Failure | Result `failure` | Red | `x` |
| Warning | `container_unhealthy`, `container_exited`, `environment_unreachable` | Orange | `warning` |
| Good | Every other event | Green | `white_check_mark` |

An ntfy message with several events takes the worst state among them.

### Plain-text rendering

Used by ntfy, Gotify and email. Each event is a block, and blocks are separated by a blank line. A field with no value is left out.

```text
web was restarted by Restart unhealthy
It was unhealthy: 3 checks failed in a row, last exit code 1 (restart 1 of 3 in 1 hour)
  Container: web
  Environment: production
  Image: nginx:1.27
  Check: exit code 1, ran 10.0 s, 2026-10-19 14:29:58 UTC
  Automation: Restart unhealthy
  Run: 311
  Event: 4821
  Earlier: 4820: web is unhealthy
  Output:
    | curl: (28) Operation timed out after 10001 milliseconds
  Time: 2026-10-19T14:30:02Z
  Link: https://dockmin.example.com/activity/4821
```

- The first line is the title and the second the reason line.
- `Link` is left out when the event has none.
- `://` in a value is broken with an invisible word joiner so the text is not auto-linked. `Link` is unchanged.
- Each line of the output starts with `|`.
- After the last event, one line `<n> more <label> events not sent` for each event type with held-back events.

### Structure by kind

| Kind | Part | Content |
|---|---|---|
| Discord | `content` | The title, then the not-sent lines |
| Discord | `embeds` | One embed per event, at most 10 |
| Discord | Embed | `title`, `description` (the reason line), `color` ([Colour and tag](#colour-and-tag)), `timestamp`, `url` (the link, when set) and `fields` |
| Discord | Field | One per event field. Inline when its value has at most 32 characters. The output is a code block |
| Slack | `text` | The title |
| Slack | `blocks` | A `header` with the title, then a `section` for each event, with a `divider` between events, and a last `section` with the not-sent lines |
| Slack | Event section | The title in bold, the reason line and the time, then the link as `Open in dockmin` when it fits, and one field `<name>: <value>` for each event field |
| Slack | Output section | A code block in a section of its own, after the event section |
| Microsoft Teams | Card | A bold title block, a `Container` for each event, separated from the one before, and a last text block with the not-sent lines |
| Microsoft Teams | Event container | A bold title, the reason line, a `FactSet` of the event fields and the time, the output in a monospace text block, and an `Action.OpenUrl` button `Open in dockmin` when the event has a link |
| ntfy, Gotify, email | Body | The plain-text rendering |

## Fitting a message

A message over a kind's budget loses optional fields first, then events from its end.

| Kind | Events per message | Budget |
|---|---|---|
| Webhook, Gotify, email | 20 | None |
| ntfy | 20 | Body of 4096 UTF-8 bytes |
| Discord | 10 | 6000 UTF-16 units in all of the embed titles, descriptions, field names and field values. `content` of 2000 UTF-16 units, with the not-sent lines that fit |
| Slack | 20 | Header of 150 characters, `dockmin: ` included. Section text of 3000 characters. 10 fields in a section |
| Microsoft Teams | 20 | 28,000 bytes of the card as JSON, counted as UTF-16 |

| Step | Behaviour |
|---|---|
| 1 | A section with more than 10 fields, the output not counted, loses fields in drop order until it has 10 (Slack) |
| 2 | While over budget, one field is dropped at a time in the [order below](#order-of-dropped-fields). A field goes from the last event first, then earlier events, before the next field is taken |
| 3 | When no droppable field is left, events are removed from the end until the message fits. One event always stays |
| 4 | When one event still does not fit, the not-sent lines are dropped from the end |

### Order of dropped fields

1. Other details
2. `Address`
3. `Role`
4. `Digest`
5. `Image id`
6. `Run`
7. `Earlier`
8. `Exit code`
9. `Image`
10. `Check`
11. `Output`

- The title, the reason line, the object, `Environment`, `Automation`, `Actor` and `Event` are never dropped.
- The events a message does not carry stay queued and go in the next message. A failed delivery counts as an attempt only against the events the message carried.
- A Slack link too long for its section is left out of that section.

### SMTP

| Item | Behaviour |
|---|---|
| `STARTTLS` | Connects without encryption, then requires STARTTLS. A server that does not offer it fails the delivery with `tls`, before sign-in or any mail |
| `TLS` | The connection is encrypted from the start |
| Plain text | Never. There is no fallback to an unencrypted connection |
| Certificate | Verified against the system roots, for the configured mail server name |
| Sign-in | With the user name and password, when both are set |
| Server address | Resolved and checked by the address policy first. The connection goes to the checked address ([Address policy](Reference-Security#address-policy)) |
| Greeting name | `localhost` |
| Recipients | A message accepted for at least one recipient counts as sent |
| Replies | A reply line over 8192 bytes, a reply of more than 100 lines or more than 64 KiB fails the delivery with `protocol` |

## See also

- [Notifications](Administration-Notifications)
- [Limits](Reference-Limits-Administration#notifications)
- [Troubleshooting automation](Troubleshooting-Automation-Notifications#notification-delivery)
