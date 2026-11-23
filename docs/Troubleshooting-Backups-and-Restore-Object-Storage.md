Failures of the backup syncer and of a restore fetched from object storage, with the cause and what to do.

## Backup syncer failures

A failed run writes a failed backup record when the target was read. The run's stage is `produce` or `upload`.

| Reason | Stage | Cause | Fix |
|---|---|---|---|
| `target_missing` | produce, upload | The target no longer exists, including when it is deleted while the archive is stored | Create the target again and select it in the rule |
| `prefix_invalid` | produce | The backup prefix does not form a valid key | Correct the prefix on the target |
| `backup_unavailable` | produce | Backups are not available in this process | The syncer is described on [backup-syncer](Administration-Backups#backup-syncer) |
| `insufficient_space`, `secret_unreadable`, `key_material_found`, `production_failed` | produce | [Backup refused](Troubleshooting-Backups-and-Restore#backup-refused) | As there |
| `credential_unreadable` | upload | The target's stored secret cannot be decrypted with the current key | Enter the secret access key again on the target |
| `endpoint_invalid`, `unreachable`, `address_refused`, `tls_failed`, `refused`, `bucket_missing`, `digest_mismatch`, `clock_skew`, `storage_error` | upload | Client reasons of the object storage target | [Object storage client reasons](#object-storage-client-reasons) |
| `archive_unreadable` | upload | The finished archive could not be read for the upload | The upload is described on [backup-syncer](Administration-Backups#backup-syncer) |
| `rule_missing` | upload | The rule was deleted during the run | None |
| `owner_access_lost` | | The rule's owner is deleted, disabled or no longer an administrator | [Owner authority](Operations-Automation-Runs#owner-authority) |

- A retention failure carries the client reason of the listing or deletion that failed. The run ends `partial` because the archive was stored.
- A job is disabled after 5 consecutive failures, or the rule's `max_consecutive_failures`.

### Object storage client reasons

The target's client reports one of these reasons on a backup run, an activity-log export and a restore fetch.

| Message | Cause | Fix |
|---|---|---|
| `endpoint_invalid` | The endpoint, region or bucket is not usable, including virtual-host style with an IP address | Addressing is described on [Object storage](Administration-Object-Storage#addressing) |
| `key_invalid` | The object key is not allowed | Prefix rules are on [Object storage](Administration-Object-Storage#prefixes) |
| `unreachable` | No connection, or a transport error or timeout that is not a TLS failure | The target and its settings are on [Object storage](Administration-Object-Storage#fields) |
| `address_refused` | The endpoint is on this server or a link-local network and no permit covers it | Set `DOCKMIN_PERMITTED_INTERNAL_NETWORKS` to allow it. The message reads `This address is on this server or a link-local network. Set DOCKMIN_PERMITTED_INTERNAL_NETWORKS to allow it.` |
| `tls_failed` | A TLS error, or a CA bundle that cannot be loaded | The CA bundle rules are on [Object storage](Administration-Object-Storage#tls) |
| `refused` | Status 401 or 403, or code `AccessDenied`, `SignatureDoesNotMatch` or `InvalidAccessKeyId`. Also a missing bucket on servers that answer 403 | The permissions the credential needs are on [Object storage](Administration-Object-Storage#credential) |
| `bucket_missing` | Code `NoSuchBucket`, or a `404` to a bucket check | The bucket field is described on [Object storage](Administration-Object-Storage#fields) |
| `digest_mismatch` | Code `BadDigest` or `InvalidDigest` | The client's integrity headers are on [Object storage](Administration-Object-Storage#client) |
| `clock_skew` | Code `RequestTimeTooSkewed` | Correct this server's clock |
| `object_missing` | Code `NoSuchKey` on a read: `The archive is no longer in the bucket.` | [Restore from object storage](Administration-Backups-Restore#restore-from-object-storage) |
| `storage_error` | Any other non-2xx answer | The client is described on [Object storage](Administration-Object-Storage#client) |

### Connection test messages

| Message | Cause | Fix |
|---|---|---|
| `The stored secret cannot be read with the current encryption key. Enter it again.` | The connection test cannot open the stored secret with the current key | Enter the secret again on the target ([Re-entering the secret](Administration-Object-Storage#re-entering-the-secret)) |
| `refused` at the bucket stage | `A refusal to a HEAD request cannot tell a missing bucket from a credential without access.` | The permissions the credential needs are on [Object storage](Administration-Object-Storage#credential) |
| `refused` at a backup prefix stage | `The credential cannot list this prefix, so remote retention cannot run. Uploads do not need listing.` | List access to the backup prefix and delete access to the archives are needed for remote retention ([Object storage](Administration-Object-Storage#credential)) |

## Restore from object storage

Fetch and listing messages ([Restore from object storage](Administration-Backups-Restore#restore-from-object-storage)).

| Symptom | Cause | Fix |
|---|---|---|
| `From object storage` is empty and reads `No object storage target is configured.` | The restore lists archives through an existing target. Targets cannot be added while the instance is offline | Cancel the restore, add the target, and begin again ([Restore from object storage](Administration-Backups-Restore#restore-from-object-storage)) |
| `The archives could not be listed` | The listing was refused or failed. The page shows the reason's message. A refused credential adds `The credential must be able to list the target's backup folder.` | Check the target ([Connection test](Administration-Object-Storage#connection-test)). `refused` means the credential cannot list the backup folder |
| `The target's credential cannot be read; enter it again.` | The target's stored secret does not open with the running key | Cancel the restore and enter the secret again on the target's page |
| `The object storage target no longer exists.` | The target was deleted | Cancel, add the target again, and begin again |
| `Choose an archive from the list.` | The key is not in the listing the page holds | List the archives again, then choose |
| `The archive is larger than the size limit.` on a fetch | The object is over 7 GiB | Use another archive |
| `There is not enough free space on the data volume.` | Free space is below the archive's size plus 256 MiB | Free space on the volume |
| `The archive changed in the bucket since it was listed.` | The object's size differs from the listing | Refresh the list and choose again |
| `The archive could not be fetched.` or a reason's message, shown on the restore page | The fetch failed: the server answered with an error, the connection ended, no byte arrived for 120 s, or the archive failed the checks an upload also meets | Read the message, correct the cause and choose the archive again |
| `That archive cannot be fetched` on the listing page | The page refused the fetch before it started | Correct the cause the message names |
| `An upload is already in progress.` | An upload or a fetch is running | Wait for it to end, or cancel the restore |

## See also

- [Object storage](Administration-Object-Storage)
- [Backups](Administration-Backups)
- [Restore](Administration-Backups-Restore)
- [Troubleshooting backups and restore](Troubleshooting-Backups-and-Restore)
