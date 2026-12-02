The fields an event carries and the body of a message for each channel kind, with the limits each kind imposes.

## Content

Every kind reports the same fields of an event. Their order is the order below. A field with no value is left out. Message bodies by kind: [Webhook body](#webhook-body), [Other kinds](#other-kinds).

| Order | Field | Content |
|---|---|---|
| Heading | Event type | The key and label of the [event type](Administration-Notifications#event-types) |
| Heading | Result | `success` or `failure` |
| 1 | Target | The target type and the target's name ([Target names](#target-names)) |
| 2 | Environment | The name, when the event has an environment |
| 3 | Automation | The automation's name, when the event has one |
| 4 | Actor | The username for a user, `user <id>` for a user that no longer exists, `anonymous` when no user or subsystem acted, or the subsystem name |
| 5 | Reason | The `reason` detail |
| 6 | Exit code | The `exit_code` detail, with `, out of memory` added for an out-of-memory kill: `137, out of memory` |
| 7 | Reference | The `reference` detail |
| 8 | Image | The `image_before` and `image_after` details, as `<before> → <after>`, or `before: <value>` or `after: <value>` |
| 9 | Digest | The `digest_before` and `digest_after` details, as `<before> → <after>`, or `before: <value>` or `after: <value>` |
| 10 | Role | The `old_role` and `new_role` details, as `<before> → <after>`, or `before: <value>` or `after: <value>` |
| 11 | Address | The `address` detail. Sent for sign-in and user events only |
| 12 | Run | The id of the automation run that wrote the event |
| 13 | Event | The activity event id. Left out in a test message |
| After | Time | When the event was recorded, ISO 8601 UTC |
| After | Link | `<link base URL>/activity/<event id>`, when a link base URL is set |

- Each text field has control characters removed, runs of white space collapsed to one space, and is cut to 160 characters ending in `…`.
- A name typed by a user is data in every format. It is escaped for the receiver's markup and never interpreted as markup.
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

## Details sent

An activity row's detail is not sent as a whole. Only the keys below are read, and a value that fails its check is left out. No other key reaches a message, including the username typed at a refused sign-in and any key not listed.

| Detail key | Shown as | Accepted value |
|---|---|---|
| `reason` | Reason | Lower-case letters, digits and underscores, at most 64 characters |
| `reference` | Reference | Text of at most 512 characters |
| `exit_code`, `oom_killed` | Exit code | `exit_code`: an integer from 0 to 255, as text of at most three digits. `, out of memory` is added when `oom_killed` is `true` |
| `image_before`, `image_after` | Image | Text of at most 512 characters each |
| `digest_before`, `digest_after` | Digest | `sha256:` and 64 lower-case hexadecimal digits |
| `old_role`, `new_role` | Role | `administrator` or `standard` |
| `address` | Address | An IPv4 or IPv6 address of at most 64 characters. Read for `login` and the user events only |
| `name`, `rule_name` | Target name, Automation | Text of at most 256 characters |

## Webhook body

A webhook channel sends `POST` with `Content-Type: application/json`, compact UTF-8 JSON, and the headers `User-Agent: dockmin` and `Accept-Encoding: identity`. A secret header and a signature are added when set. The schema is [`schemas/notification-webhook-v1.schema.json`](https://github.com/Sphexi/DockMin/blob/main/schemas/notification-webhook-v1.schema.json).

```json
{"schema_version":1,"sent_at":"2026-10-19T14:30:05Z","channel":"Operations","events":[{"id":4821,"type":"update_applied","label":"Update applied","result":"success","actor":{"type":"subsystem","name":"container-updater","rule":"Nightly updates"},"target":{"type":"container","name":"web","id":"3f9c2a1b7d10"},"environment":{"id":2,"name":"production"},"time":"2026-10-19T14:30:02Z","link":"https://dockmin.example.com/activity/4821","run_id":311,"reason":null,"details":{"reference":"nginx:1.27"}}],"not_sent":[{"type":"container_removed","label":"Container removed","count":7}]}
```

| Key | Type | Meaning |
|---|---|---|
| `schema_version` | integer | Always `1` |
| `sent_at` | string | When the message was built, ISO 8601 UTC |
| `channel` | string | The channel's name |
| `events` | array | 1 to 20 events, oldest first |
| `events[].id` | integer | The activity event id. `0` in a test message |
| `events[].type` | string | The event type key. `test` in a test message |
| `events[].label` | string | The event type label |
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
| `events[].details` | object | The other [allow-listed details](#details-sent) present on the event, each a string, under the keys below. `{}` when none |
| `not_sent` | array | `{"type": string, "label": string, "count": integer}` for each event type with events [held back](Administration-Notifications#noise-limit) since the last message. `[]` when none |

| `details` key | Content |
|---|---|
| `exit_code` | The exit code as text, such as `3`, or `137, out of memory` |
| `reference` | An image reference |
| `image_before`, `image_after` | Image ids before and after a change |
| `digest_before`, `digest_after` | Image digests before and after a change |
| `role_before`, `role_after` | The role of a user before and after a change |
| `address` | A client IP address |

- The keys `target.id`, `run_id`, `reason`, `details` and `not_sent` are additions to version 1. A receiver ignores keys it does not know.
- `reason` is not repeated in `details`.
- A test message carries `null` for `target.id`, `run_id` and `reason`, `{}` for `details` and `[]` for `not_sent`.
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
| ntfy | `POST <server>/<topic>`, `Content-Type: text/plain; charset=utf-8` | Headers `Title` and `Tags`. The body is the [plain-text rendering](#plain-text-rendering). `Tags` is `x` when any event failed, `white_check_mark` when all succeeded, else `information_source`. A non-ASCII title is sent MIME-encoded |
| Gotify | `POST <server>/message`, `X-Gotify-Key`, JSON | `title`, `message` (the plain-text rendering) and `priority` `5` |
| Discord | `POST <webhook address>`, JSON | `content`, `embeds` and `allowed_mentions` `{"parse": []}`. Markdown, mention and emoji syntax in values is escaped. Limits are counted in UTF-16 units |
| Slack | `POST <webhook address>`, JSON | `text` and `blocks`. `&`, `<` and `>` in values are escaped, and `://` is broken with an invisible word joiner. The only live link is `Open in dockmin` |
| Microsoft Teams | `POST <webhook address>`, JSON | A `message` with one Adaptive Card (version 1.4) attachment. Markdown in values is escaped, and `://` is broken with an invisible word joiner. The only live link is `Open in dockmin` |
| Email | SMTP, plain text | Subject, From, To, Date and Message-ID headers. The body is the plain-text rendering. Carriage returns and line feeds are removed from every value placed in a header |

The title and email subject read `dockmin: <label>` for one event and `dockmin: <n> events` for several.

### Plain-text rendering

Used by ntfy, Gotify and email. Each event is a block, and blocks are separated by a blank line. A field with no value is left out.

```text
<label> (<result>)
  Target: <target type> <name>
  Environment: <name>
  Automation: <automation name>
  Actor: <actor>
  Reason: <reason>
  Exit code: <exit code>
  Reference: <reference>
  Image: <before> → <after>
  Digest: <before> → <after>
  Role: <before> → <after>
  Address: <address>
  Run: <run id>
  Event: <event id>
  Time: <ISO 8601 UTC>
  Link: <url>
```

- `Link` is left out when the event has none. A before and after pair with one side blank reads `before: <value>` or `after: <value>`.
- `://` in a value is broken with an invisible word joiner so the text is not auto-linked. `Link` is unchanged.
- `Actor` reads the username, `user <id>`, `anonymous` or the subsystem name. `Automation` carries the automation's name.
- After the last event, one line `<n> more <label> events not sent` for each event type with held-back events.

### Structure by kind

| Kind | Part | Content |
|---|---|---|
| Discord | `content` | The title, then the not-sent lines |
| Discord | `embeds` | One embed per event, at most 10 |
| Discord | Embed | `title` (`<label>: <target name>`), `color` (red for `failure`, green for `success`, blue otherwise), `timestamp`, `url` (the link, when set) and `fields` |
| Discord | Field | One per event field. Inline when its value has at most 32 characters |
| Slack | `text` | The title |
| Slack | `blocks` | A `header` with the title, then a `section` for each event, with a `divider` between events, and a last `section` with the not-sent lines |
| Slack | Event section | The label, the result and the time, then the link as `Open in dockmin` when it fits, and one field `<name>: <value>` for each event field |
| Microsoft Teams | Card | A bold title block, a `Container` for each event, separated from the one before, and a last text block with the not-sent lines |
| Microsoft Teams | Event container | A text block of the label and result, a `FactSet` of the event fields and the time, and an `Action.OpenUrl` button `Open in dockmin` when the event has a link |
| ntfy, Gotify, email | Body | The plain-text rendering |

## Fitting a message

A message over a kind's budget loses optional fields first, then events from its end.

| Kind | Events per message | Budget |
|---|---|---|
| Webhook, Gotify, email | 20 | None |
| ntfy | 20 | Body of 4096 UTF-8 bytes |
| Discord | 10 | 6000 UTF-16 units in all of the embed titles, field names and field values. `content` of 2000 UTF-16 units, with the not-sent lines that fit |
| Slack | 20 | Header of 150 characters, `dockmin: ` included. Section text of 3000 characters. 10 fields in a section |
| Microsoft Teams | 20 | 28,000 bytes of the card as JSON, counted as UTF-16 |

| Step | Behaviour |
|---|---|
| 1 | A section with more than 10 fields loses fields in drop order until it has 10 (Slack) |
| 2 | While over budget, one field is dropped at a time in the order `Address`, `Role`, `Digest`, `Image`, `Reference`, `Exit code`, `Run`. A field goes from the last event first, then earlier events, before the next field is taken |
| 3 | When no droppable field is left, events are removed from the end until the message fits. One event always stays |
| 4 | When one event still does not fit, the not-sent lines are dropped from the end |

- `Target`, `Environment`, `Automation`, `Actor`, `Reason` and `Event` are never dropped.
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
