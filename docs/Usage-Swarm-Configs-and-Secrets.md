Configs and secrets are named pieces of content that services read as files in their containers. A config is not secret and its content is shown. A secret's value is write-only.

## Configs

| Item | Value |
|---|---|
| List columns | Name (with short id), Stack, Created, Actions (`Details`; `Remove` for users with write access) |
| List filters | `Name contains` (at most 128 characters, case-insensitive), `Stack` (at most 128 characters, case-insensitive exact) |
| Config page | Name, id, created, updated, stack, the services that use it (`Used by`), content, labels. Tab `Access` for administrators |
| Content shown | The first 64 KiB, when the content is UTF-8 without control characters other than tab, line feed and carriage return (`Only the start is shown.` beyond that). Otherwise `Binary content, {size}. It is not shown.` and nothing is shown |
| Immutable | The content cannot be changed after the config is created; create a new config to replace it. Labels can be edited ([Edit labels](#edit-labels)) |
| Templating | Chosen at create ([Templating](#templating)). A templated config shows its stored template text |
| Visible to | Administrators: every config. Standard users: the configs they may read ([Access and ownership](Usage-Swarm#access-and-ownership)) |

## Create a config

1. Open `Create config` on the config list.
2. Fill `Name`. Type or paste the content, or choose a file under `Or choose a file`, not both. Add labels as needed.
3. Choose `Create config`. The config page opens.

| Field | Rule |
|---|---|
| Name | 1 to 64 letters, digits, `-`, `_` and `.`, starting and ending with a letter or digit. Not 25 lower-case letters and digits. Unique: `A config with this name already exists.` |
| Content | Typed text or one uploaded file, not both: `Enter the content or choose a file, not both.` At least 1 byte and at most 128 KiB: `Content must be at most 128 KiB.` |
| Line endings | Typed text has `CRLF` turned into `LF`; an uploaded file is kept byte for byte |
| Templating | `None` or `Go template` ([Templating](#templating)) |
| Labels | At most 64 rows; keys at most 255 characters without control characters and unique; values without NUL; the stack labels are refused; together at most 64 KiB |

- The creator owns the new config ([Ownership](Usage-Swarm#access-and-ownership)).
- Messages never quote the input. A refused create shows the form with the content kept.

## Remove a config

| Item | Value |
|---|---|
| Needs | Write access to the config |
| Confirmation | The config, and the services that use it: the ones the user may see (at most 10, then a count) and a count of the others. Button: `Remove config` |
| In use | Refused, with no call to Docker. The confirmation has no button. There is no force |
| Review binding | The removal applies only if the config's name and the number of services using it are those the confirmation showed |
| Lock | The config is held for the removal ([Locks and busy](Usage-Swarm#locks-and-busy)). The use is counted again under the lock |
| Access control | Deleted with the config |

## Secrets

| Item | Value |
|---|---|
| Value | Never stored, logged, echoed or rendered by dockmin, administrators included. No page returns it. Docker does not return it either |
| Stored by | Swarm, in its encrypted cluster store |
| List and page | Name, id, created, updated, stack, the services that use it, labels. No value, size or hash. The list has the filters and columns of the config list |
| Immutable | The value cannot be changed after the secret is created. Labels can be edited ([Edit labels](#edit-labels)) |
| Templating, drivers | Chosen at create ([Templating](#templating), [Secret drivers](#secret-drivers)) |
| Used in a service | As a file in the service's containers. Attaching one needs write access to it. A user with write access to a service can read the secrets already attached to it ([Access and ownership](Usage-Swarm#access-and-ownership)) |

## Create a secret

1. Open `Create secret` on the secret list.
2. Fill `Name`. Type or paste the value in the masked text area, or choose a file, not both. Add labels as needed.
3. Choose `Create secret`. The secret page opens.
4. When the create is refused, the form returns with the value field empty and the line `Enter the value again.` Type the value again.

| Field | Rule |
|---|---|
| Name | The rule of [config names](#create-a-config). Unique: `A secret with this name already exists.` |
| Value | Typed in a masked text area, or one uploaded file, not both. At least 1 byte and at most 64 KiB: `The value must be at most 64 KiB.` Typed text has `CRLF` turned into `LF` |
| Value from | `Entered value`, or for administrators `Driver` ([Secret drivers](#secret-drivers)) |
| Templating, labels | As for a config |

- A refused create shows the form with the value field empty and no hidden field carrying it. Messages never quote the input.
- The value is held in memory from the form to the request to Docker and dropped. It is never in a log line, a database row, an exception message or a page.
- The activity row holds the name and the number of labels, and `templating` when chosen. It records no size, hash or prefix of the value.

## Remove a secret

Removing a secret works as [removing a config](#remove-a-config), with the button `Remove secret`. The value is removed from the cluster: `Its value is gone with it.`

## Edit labels

1. Open the config or secret page and choose `Edit labels`. Edit the key and value rows. Rows with an empty key and value are dropped.
2. Choose `Review changes`. The confirmation lists each key with its value now and after (`not set` or `removed`).
3. Choose `Change labels`. The page opens with the notice `Labels change in place. Services using it keep running; no task is replaced.`

| Item | Value |
|---|---|
| Needs | Write access to the object |
| Changed | `Labels` only. The name, content or value, templating and driver are sent as they are |
| Confirmation | `Labels change in place. Services using it keep running; no task is replaced.` |
| Review binding | The change applies only if the object's version is the one the edit page showed: `This config changed since you reviewed it; nothing was changed.` (`secret` for a secret) |
| Lock | The object is held for the edit ([Locks and busy](Usage-Swarm#locks-and-busy)) |
| No label changed | `Nothing changed: the config already has these labels.` No activity row |
| Label rules | As [Create a config](#create-a-config) |
| Stored labels too large to show whole | `The labels cannot be edited here`. Change them with the Docker command line |

| Labels dockmin and Docker own | Behaviour |
|---|---|
| `com.docker.stack.namespace`, `com.docker.compose.project`, `com.docker.swarm.service.id` stored on the object | Listed under `Labels dockmin and Docker own`. Kept as they are; they cannot be added, changed or removed |
| Stack-owned object | Adds `The stack's namespace label cannot change. A redeploy that replaces this object gives the new one the stack file's labels.` |

- A standard user sees a label value withheld as `[REDACTED]` when the key or value looks secret. Resubmitting the shown value keeps the stored value. Any other value for that key replaces it, whatever the stored value was.

## Templating

| Item | Value |
|---|---|
| Offered to | Everyone who can create |
| Choice | `Templating`: `None` or `Go template` |
| Stored | The content or value as written, with `Templating` `golang` |
| Expanded | On each node when a task starts, from the references its own task carries and the fields of its own service, node and task |
| Config page | `Templated: each task's file is this text expanded on its node. The expanded text is not shown.` The stored template text is shown |
| Secret page | The stored value is never shown |
| Changed after create | No. Create a new object |
| Activity | `templating` `golang` on `config_created` and `secret_created` |

## Secret drivers

| Item | Value |
|---|---|
| Offered to | Administrators |
| Driver list | The secret-provider plugins enabled on the manager, at most 100. When none is enabled: `No secret-provider plugin is enabled on this environment's manager, so a value cannot come from a driver.` |
| Fields | `Value from` set to `Driver`, `Driver`, and driver options |
| Options | At most 16. Key 1 to 64 lower-case letters, digits, periods, hyphens and underscores, unique. Value at most 1,024 characters, no NUL. Values are not put back in the form when a create is refused |
| Value | Entered value and file are refused with a driver: `Enter a value or choose a driver, not both.` No value is sent to Docker |
| Secret page | `Value supplied by a driver when a task starts; the product never holds it. It is not shown here or anywhere else, to anyone.` |
| Standard user | Refused on `source`: `Secret drivers are available to administrators.` Activity reason `restricted`, `refused` `secret_driver` |
| Activity | `restricted` `secret_driver`, `driver` (the name) and `driver_options` (the count) on `secret_created`. Option values are never recorded or logged |

## See also

- [Swarm](Usage-Swarm)
- [Swarm services](Usage-Swarm-Services)
- [Standard user restrictions](Usage-Swarm-Services-Create#standard-user-restrictions)
- [Swarm messages](Troubleshooting-Swarm)
