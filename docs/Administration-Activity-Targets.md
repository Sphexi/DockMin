How the target of an event is shown on the log and on the event page of [Activity](Administration-Activity): the page it links to, and the check for targets that no longer exist.

## Target links

The target id links to the page of the target when its target type has a page and its id has the form that page takes. Any other event shows the id as text.

| Target type | Page | Id | Needs a recorded environment |
|---|---|---|---|
| `automation_rule` | Automation | A whole number from 1 to 9223372036854775807 | No |
| `user` | User | The same | No |
| `team` | Team | The same | No |
| `registry_credential` | Registry credential set | The same | No |
| `object_storage_target` | Object storage target | The same | No |
| `container` | Container | 64 lower-case hexadecimal characters | Yes |
| `network` | Network | The same | Yes |
| `image` | Image | 64 lower-case hexadecimal characters, with or without a leading `sha256:` | Yes |
| `volume` | Volume | The volume name: letters, digits, underscore, period and hyphen, starting with a letter or digit, up to 255 characters | Yes |
| `service` | Swarm service | 25 lower-case letters and digits | Yes |
| `node` | Swarm node | The same | Yes |
| `config` | Swarm config | The same | Yes |
| `secret` | Swarm secret | The same | Yes |
| `notification_channel` | Notification channel | A whole number from 1 to 9223372036854775807 | No |
| `stack` | Compose stack, or Swarm stack when the managed stack of that name is a Swarm stack | A stack name: letters, digits, underscore, period and hyphen, up to 63 characters, starting with a letter or digit | Yes |

- The page opened is in the event's environment.
- A stack name is compared ignoring case with the managed stacks of the environment. A name that matches none opens the Compose stack page.
- A target found missing is shown without a link ([Deleted targets](#deleted-targets)). A target that cannot be checked keeps its link; if the object has been removed, the page gives its usual not-found answer.
- The log page links these target types as the event page does, without checking whether the target exists.
- Other target types, such as `environment`, `backup` and `activity_log`, show the id as text.
- Text taken from stored values is shown with control characters visible ([Text display](Administration-Activity#text-display)).

## Deleted targets

The event page checks whether the target it links to still exists. A target found missing is shown as text with a `Deleted` badge and no link. The check runs as an administrator, and the page is for administrators only.

| Target type | Check | Deleted when |
|---|---|---|
| `automation_rule`, `user`, `team`, `object_storage_target` | The row, read by id | There is no row, or the row was created after the event. These ids are reused after a delete |
| `registry_credential` | The row, read by id | There is no row |
| `container`, `network` | Engine inspect by id | The host answers not found |
| `image` | Engine inspect by id | The host answers not found, or the image it returns has another id |
| `volume` | Engine inspect by name | The host answers not found |
| `service`, `node`, `config`, `secret` | Engine inspect by id | The host answers not found. In an environment that is not Swarm the result is unknown |
| `notification_channel` | The row, read by id | There is no row. Ids are never reused |
| `backup` | The backup record, read by id | There is no record, or the record was created after the event. Only the newest 500 records are kept ([Backups](Administration-Backups)) |
| `stack` | The managed stack of that name, compared ignoring case, then the Compose projects of the host's containers and, in a Swarm environment, the stack namespaces of its services | None of them has the name |

The result is unknown, and the link is kept unmarked, when:

- The event has no target id, or a host target has no recorded environment.
- A `backup` event is stored without a target id, so it is never marked.
- The id is not in the form the target's page takes ([Target links](#target-links)).
- The environment is stored with any status other than `reachable`. No host is read.
- The host reads for the page take more than 3 seconds together.
- A host read fails for any reason other than not found.

`backup_downloaded` rows, success and failure, carry the id of the backup record as the target id. A `Deleted` badge on one means the record has left the Backups list. A failure row has a target id only when its failed record was written. `backup_uploaded` and `backup_remote_pruned` rows keep the target type `object_storage_target` and are checked as such; the `backup_uploaded` row names its backup record in `detail.backup_record_id`.

Other target types are not checked. A volume or a stack that was removed and created again under the same name reads as existing.

## See also

- [Activity](Administration-Activity)
- [Activity events](Reference-Activity-Events)
