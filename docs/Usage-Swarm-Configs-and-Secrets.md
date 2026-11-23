Configs and secrets are named pieces of content that services read as files in their containers. A config is not secret and its content is shown. A secret's value is write-only.

## Configs

| Item | Value |
|---|---|
| List columns | Name (with short id), Stack, Created, Actions (`Details`; `Remove` for users with write access) |
| List filters | `Name contains` (at most 128 characters, case-insensitive), `Stack` (at most 128 characters, case-insensitive exact) |
| Config page | Name, id, created, updated, stack, the services that use it (`Used by`), content, labels. Tab `Access` for administrators |
| Content shown | The first 64 KiB, when the content is UTF-8 without control characters other than tab, line feed and carriage return (`Only the start is shown.` beyond that). Otherwise `Binary content, {size}. It is not shown.` and nothing is shown |
| Immutable | A config cannot be changed after it is created; create a new one to replace it. Labels cannot be edited |
| Templating | Not offered. A config templated by Docker shows its stored text |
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
| Immutable | A secret cannot be changed after it is created. Labels cannot be edited |
| Drivers, templating | Not offered |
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
| Labels | As for a config |

- A refused create shows the form with the value field empty and no hidden field carrying it. Messages never quote the input.
- The value is held in memory from the form to the request to Docker and dropped. It is never in a log line, a database row, an exception message or a page.
- The activity row holds the name and the number of labels. It records no size, hash or prefix of the value.

## Remove a secret

Removing a secret works as [removing a config](#remove-a-config), with the button `Remove secret`. The value is removed from the cluster: `Its value is gone with it.`

## See also

- [Swarm](Usage-Swarm)
- [Swarm services](Usage-Swarm-Services)
- [Standard user restrictions](Usage-Swarm-Services-Create#standard-user-restrictions)
- [Swarm messages](Troubleshooting-Swarm)
