A channel is a place dockmin sends a message when a subscribed event is recorded in the activity log. Administrators create channels, choose the event types and environments each one reports, and test it. Channels are global and administrator-only ([Access control](Usage-Access-Control)).

## Channels

`Notifications`, under `Administration` in the sidebar, lists the channels and holds the link base URL ([Link base URL](Administration-Notifications-Messages#link-base-url)).

![Channel list and the link base URL field](images/Administration-Notifications-1.webp)

| List column | Content |
|---|---|
| Name | Linked to the channel |
| Kind | The kind |
| State | `Enabled` or `Disabled` |
| Event types | How many are subscribed |
| Last success | The time of the last message the receiver accepted, or `Never` |
| Last error | The text of the last message that failed every attempt, with its time, or `None` |

| Field | Rule |
|---|---|
| Name | 1 to 100 characters, no control characters. Unique ignoring case |
| Send notifications through this channel | On by default. Off keeps the settings and stops sending |
| Include command output | On for a new channel. Off for a channel carried over from a release without the switch ([Command output](#command-output)) |
| Channels | At most 200 |

- The introduction reads `Channels that receive a message when a subscribed event is recorded.` An empty list reads `No channels yet` with `Add a channel, then subscribe it to the events it should report.` `Add channel` opens the kind chooser.
- A new channel is enabled, subscribes to nothing and reports every environment. The channel page notes `No event types are subscribed, so this channel receives nothing.` with a link to the subscriptions page.
- `Last success` and `Last error` are independent. A later success does not clear the last error.
- The channel page lists `State`, `Destination`, each field, `Command output` (`Included` or `Not included`), `Event types`, `Environments` (`All` or `<n> listed`), `Added` and `Last changed`, then `Delivery` (`Last success`, `Last error`) and `Test`.
- A save that finds the channel changed since the form was loaded is refused. Messages: [Notification delivery](Troubleshooting-Automation-Notifications#notification-delivery).

## Channel types

| Kind | Delivers by |
|---|---|
| Webhook | `POST` of a JSON document ([Webhook body](Administration-Notifications-Messages#webhook-body)) |
| ntfy | `POST` to a topic |
| Gotify | `POST` to a Gotify server |
| Discord | `POST` to a Discord webhook |
| Slack | `POST` to a Slack incoming webhook |
| Microsoft Teams | `POST` to a Teams incoming webhook |
| Email | A plain-text message over SMTP |

### Webhook

| Field | Rule | Secret |
|---|---|---|
| Address | Required. `http` or `https`, a host name or IP address, an optional port and query. No user name, no fragment. ASCII, at most 2048 characters | No |
| Secret header name | Optional. 1 to 64 letters, digits and hyphens. Not `Host`, `Content-Length`, `Content-Type`, `Transfer-Encoding`, `Connection` or `X-Dockmin-Signature` | No |
| Secret header value | Required with a header name, refused without one. 1 to 1024 visible characters | Yes |
| Signing key | Optional. 1 to 256 visible characters. When set, each request carries a [signature](Administration-Notifications-Messages#signature) | Yes |

### ntfy

| Field | Rule | Secret |
|---|---|---|
| Server address | Required. `http` or `https`, no user name, query or fragment | No |
| Topic | Required. 1 to 64 letters, digits, underscores and hyphens | No |
| Access token | Optional. 1 to 512 visible characters without spaces. Sent as `Authorization: Bearer` | Yes |

### Gotify

| Field | Rule | Secret |
|---|---|---|
| Server address | Required. The Gotify server. `http` or `https`, no user name, query or fragment | No |
| Application token | Required. 1 to 512 visible characters without spaces. Sent as `X-Gotify-Key` | Yes |

### Discord, Slack and Microsoft Teams

| Field | Rule | Secret |
|---|---|---|
| Webhook address | Required. The incoming-webhook address of the channel. `http` or `https`, no user name or fragment | Yes |

### Email

| Field | Rule | Secret |
|---|---|---|
| Mail server | Required. A host name or IP address | No |
| Connection security | `STARTTLS` (default) or `TLS` ([SMTP](Administration-Notifications-Messages#smtp)) | No |
| Port | 1 to 65535. Blank: 587 for STARTTLS, 465 for TLS | No |
| From address | Required. A plain mailbox address: a local part, `@`, a domain, at most 254 characters | No |
| Recipients | Required. 1 to 10 plain mailbox addresses separated by commas, semicolons or new lines. Each once | No |
| User name | Optional. 1 to 256 printable ASCII characters | No |
| Password | Required with a user name, refused without one. 1 to 256 printable ASCII characters | Yes |

## Add a channel

![Add Webhook channel form](images/Administration-Notifications-2.webp)

1. Open `Notifications` and select `Add channel`.
2. Choose a kind. The form for that kind opens.
3. Enter the `Name` and the fields of the kind ([Channel types](#channel-types)). Leave `Send notifications through this channel` ticked. Untick `Include command output` when the receiver must not get it.
4. Select `Add channel`. A refused field re-renders the form with the message beside the field. Secrets are not sent back; enter them again.
5. The channel page opens with `The channel is saved. Send a test message to check it.`
6. Select `Send a test message`. The result reads `Accepted` with `The test message was accepted by the receiver.` When it reads `Failed`, use the error texts under [Notification delivery](Troubleshooting-Automation-Notifications#notification-delivery).
7. Select `Subscriptions` and choose event types ([Subscribe a channel](#subscribe-a-channel)). A channel with no event type receives nothing.

## Edit a channel

1. Open the channel and select `Edit`.
2. Change fields. A secret field reads `Set. Leave blank to keep it.` or `Not set. It is stored encrypted and never shown again.` Blank keeps the stored value.
3. Tick `Remove the stored signing key` or `Remove the stored access token` to remove an optional secret.
4. Select `Save changes`. The channel page opens with `Changes saved.` A save that changes nothing records nothing.

## Secrets

| Item | Behaviour |
|---|---|
| Storage | Every secret field of a channel is stored encrypted with the instance key, with the other stored secrets ([Encryption at rest](Administration-Encryption#encryption-at-rest)) |
| Shown | Masked only. The channel page shows a set secret as its [mask](#secret-masks) with `Set. Shown masked only.`, or `Not set.` |
| Key cannot open them | The channel page reads `Set. It is never shown.` under the notice `Stored secrets of this channel cannot be opened with the current key, so their masks are not shown.`, with an `Open encryption` link |
| Blank on save | Keeps the stored value |
| Remove | The edit form offers `Remove the stored <field>` for the optional secrets: the signing key and the ntfy access token |
| Destination changed | Changing the Address or the secret header name of a webhook, the server address of ntfy or Gotify, or the mail server of an email channel clears every stored secret of the channel unless it is entered again |
| Save when the key cannot open them | The save is refused until each stored secret is entered again or removed |
| Logs, errors, rows | No secret appears in a log line, a delivery error, an activity row or a page |

- A required secret left blank after the destination changed is refused: `The destination changed, so enter this again.`
- A Discord, Slack or Teams address is a credential, so it is a secret. The page shows only its mask, and the `Destination` row reads `Webhook address stored`.
- A webhook, ntfy, Gotify or email address that is not a secret is shown on the channel page. A notice appears there for an `http` address (`This address uses plain http, so notifications cross the network unencrypted.`) and for an address on this server or a link-local network that a permit allows (`This address is on this server or a link-local network. It is accepted as configured.`) ([Address policy](Reference-Security#address-policy)).

### Secret masks

| Value | Mask |
|---|---|
| A single line of at least 24 printable characters with no leading or trailing whitespace | The first 4 characters, 16 `•` characters, the last 4 characters |
| Any other value | 16 `•` characters |

- The stored secrets are decrypted in memory to build the masks, and only the masks leave the process.
- A 24-character mask discloses that the value has at least 24 printable characters, and its first and last four.

## Command output

Health check output and Docker error text are written by the container or the host. They can hold addresses, paths or tokens that dockmin does not recognise as secrets.

| `Include command output` | Messages carry |
|---|---|
| On | The last 512 characters of the output, with known secrets redacted, in a block named `Output` |
| Off | `Output recorded; open the event to read it` in place of the output |

- The output is health check output, Docker's start error, the progress of a Compose run or the last log lines of a failed dockmin update.
- Administrators read the output on the [event page](Administration-Activity#event-page) whatever the switch.
- To switch it on for an existing channel: open the channel, select `Edit`, tick `Include command output`, select `Save changes`.

## Test

`Send a test message` on the channel page sends one message through the saved settings and waits for the receiver. `Message` chooses what is sent. Before a test the page reads `Not tested since this page was opened.`

| Item | Behaviour |
|---|---|
| `Plain test message` | One event: type `test`, label `Test notification`, result `success`, the administrator as actor, target type `notification_channel` and the channel's name |
| An event type | An invented event of that type, such as `Container turned unhealthy`, with the layout of a real one. Its title starts with `Test:`. The channel need not subscribe to the type. `Include command output` applies |
| Settings used | The saved ones. An edit that was not saved is not used, so no secret goes to an address that was not saved |
| Accepted | Badge `Accepted`, `The test message was accepted by the receiver.` |
| Failed | Badge `Failed` and the fixed text of the error ([Notification delivery](Troubleshooting-Automation-Notifications#notification-delivery)). When the stored secrets cannot be read: `The stored secrets cannot be read with the current encryption key. Enter them again.` |
| Recorded | A test records an activity row, result `success` or `failure` ([Notifications](Reference-Activity-Events-Administration#notifications)) |

## Delete a channel

1. Open the channel and select `Delete`.
2. Read the confirmation page `Delete notification channel`. It names the channel and its kind and lists the effects: its subscriptions and stored secrets are deleted, messages waiting for it are discarded, messages already delivered are not affected.
3. Select `Delete channel`. The list opens with `The channel is deleted. Messages waiting for it are discarded.`

A channel changed since the confirmation page opened is not deleted: `Changed since it was reviewed; nothing was deleted.`

## Subscribe a channel

1. Open the channel and select `Subscriptions`.
2. Under `Event types`, tick the types the channel reports. With none ticked it receives nothing.
3. Under `Environments`, choose `Every environment` or `Only the environments ticked below`. In the second case tick the environments under `Environments to include`.
4. Select `Save subscriptions`. The channel page opens with `Subscriptions saved.`

A refused save asks for event types from the list, for all environments or the listed ones, or for a review of the list when an environment was deleted.

## Environment scope

| Scope | Behaviour |
|---|---|
| `Every environment` | Events of any environment |
| `Only the environments ticked below` | Events of the listed environments only. A channel that lists none receives no event that has an environment |

- An event that belongs to no environment reaches every subscribed channel whatever its scope: backup and activity export failures, updates of dockmin, and the `sign_in_refused`, `user_changed` and `registry_credential_changed` types.
- An activity row written after its environment was deleted keeps the environment id in its detail ([Stored fields](Reference-Activity-Events#stored-fields)). A channel limited to environments applies its list to that id.
- A channel can list up to 10,000 environments. Deleting a listed environment removes it from the list; a channel limited to environments never becomes a channel for all of them.

## Delivery

When an activity event that matches an enabled channel's subscription is committed, one queue entry per channel is written in the same transaction. A rolled-back transaction leaves no entry. `notification-sender` sends the entries ([Subsystems](Reference-Subsystems#registered-subsystems)).

| Item | Behaviour |
|---|---|
| Wake | A queued entry brings the next sender run forward to now. The sender also runs every 60 s |
| Grouping | The oldest entries of a channel, at most 20 (10 for Discord), go in one message. A burst of 25 events to one channel arrives as two messages. Entries a message cannot hold stay queued ([Fitting](Administration-Notifications-Messages#fitting-a-message)) |
| Retried entries | Entries that have failed before are not grouped with new ones |
| Independent channels | Each channel sends at its own pace. One that is slow or down does not delay the others. A channel has one message in flight at a time, so its messages arrive in order |
| After a failure | The channel sends nothing, new events included, for 120 s after a first failure and 480 s after a later one |
| Wait ended early | By saving a change to the channel, or by a restart of dockmin |
| Limited types | Never wake the sender. They wait for the 60 s run, and a channel gets one message of limited types only per 60 s. A message never mixes limited and other events; the others go first |
| Checked again | Before sending, each entry is checked against the channel's current state: enabled, subscribed to the type, in scope. An entry that fails the check is dropped |
| Success | Any `2xx` answer. The entries are removed and the channel's `Last success` is set |
| Redirects, proxies | Not followed. Proxy environment variables are not read |
| Response | At most 64 KiB is read and discarded |
| Timeouts | HTTP: 10 s to connect, 10 s per request, 30 s in all. SMTP: 10 s to connect, 20 s per read, 60 s in all |
| Concurrency | At most 8 messages are sent at once |
| Per run | At most 5 messages to one channel. An event queued while the run is sending is picked up by the same run |

| Attempt | When |
|---|---|
| 1 | When the entry is queued |
| 2 | 120 s after attempt 1 failed |
| 3 | 480 s after attempt 2 failed |

- A retry is sent by the first sender run at or after its time, which is within 60 s of it.
- A saved change ends the channel's wait, so events not tried yet are sent by the next run. Events that failed keep their own retry time.
- After a third failure the entries are removed, the channel's `Last error` and its time are set, and `notification_delivery_failed` is recorded ([Notifications](Reference-Activity-Events-Administration#notifications)).
- The sender can repeat a message when the process stops while a message is being sent.
- A sender run that is paused, disabled or switched off leaves entries queued ([Pause, resume and switches](Administration-Jobs#pause-resume-and-switches)).
- The channel page and the activity row show a fixed error text for each failure; no text from the receiver is kept. The codes and texts: [Notification delivery](Troubleshooting-Automation-Notifications#notification-delivery).
- Every connection to a receiver goes through the outbound address policy. A refused receiver fails the test and the delivery with `address_refused` ([Address policy](Reference-Security#address-policy)).

## Noise limit

| Item | Behaviour |
|---|---|
| Applies to | The 13 types under [Limited event types](Administration-Notifications-Event-Types#limited-event-types). The other 19 types are not limited |
| Limit | At most 20 queued, unsent entries for each channel and each limited type |
| Over the limit | The event is not queued for that channel and is added to the channel's count for its type. The activity row is written as usual. Other types are not affected |
| Reported | The next message to the channel carries one line `<n> more <label> events not sent` for each counted type. In a webhook body the lines are `not_sent` |
| Count cleared | When the receiver accepts a message that reported it. A message dropped after its last attempt keeps the count for the next message |
| Channel deleted | Its counts are deleted |
| Type unsubscribed | Removing the type from the channel's subscriptions deletes the channel's count for it |

## Related settings

| Setting | Effect here |
|---|---|
| `DOCKMIN_PERMITTED_INTERNAL_NETWORKS` | Permits a receiver on an internal address ([Address policy](Reference-Security#address-policy)) |
| `DOCKMIN_SECRET_KEY`, `DOCKMIN_SECRET_KEY_FILE`, `DOCKMIN_SECRET_KEY_DIR` | The key that seals the channel secrets ([Encryption](Administration-Encryption)) |

Defaults and ranges: [Configuration](Reference-Configuration).

## Subpages

- [Event types](Administration-Notifications-Event-Types): every event type, what raises it, and subscriptions after an upgrade.
- [Message bodies](Administration-Notifications-Messages): message layout, values sent and never sent, the webhook body and size limits.

## See also

- [Jobs](Administration-Jobs)
- [Automation](Operations-Automation#notifications-for-automation-events)
- [Webhooks](Operations-Webhooks)
- [Troubleshooting automation](Troubleshooting-Automation-Notifications#notification-delivery)
- [Notification activity events](Reference-Activity-Events-Administration#notifications)
- [Limits](Reference-Limits-Administration#activity)
