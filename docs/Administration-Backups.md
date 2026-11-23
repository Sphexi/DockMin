A backup archive holds the database and the Compose file of each stack. It is downloaded from the browser or sent on a schedule to an S3-compatible bucket, and it is the input of a restore. Administrators only: `Administration > Backups`. No API token reaches backups, restore or object storage targets.

## The key is not in the archive

A backup archive never holds the encryption key. Store the key separately from every archive and from the bucket that receives them.

| Question | Answer |
|---|---|
| Where is the key | In `DOCKMIN_SECRET_KEY`, in the file named by `DOCKMIN_SECRET_KEY_FILE`, or, when neither is set, in `secret.key` in the key volume, generated at the first start ([Key sources](Administration-Encryption#key-sources)) |
| Is it needed to restore | Yes. The restore asks for it and accepts no other source. The running instance's key is never offered |
| What identifies the right key | The key fingerprint: 16 hexadecimal digits shown in the `Key` column of the `Archives produced` table and in the archive's manifest. It reveals no part of the key |
| What is lost without it | The archive cannot be restored. Every stored secret in it cannot be decrypted by any means: registry credentials, environment TLS client keys, object storage secret access keys, secret stack variables and files, notification channel secrets |
| What stays readable | Users, environments, stacks, grants and the activity log, with SQLite tools. They are not restorable through dockmin |
| What a copy of the key allows | Anyone holding both the key and an archive reads every stored secret in it |
| Is the key volume in an archive | No. An archive is built from the database. The key volume and the data volume are separate |

1. Copy the generated key off the host and outside the backup bucket ([Copy the key](Getting-Started-Quick-Start#copy-the-key)). A key supplied through `DOCKMIN_SECRET_KEY` or `DOCKMIN_SECRET_KEY_FILE` is stored wherever it was created, such as a password manager.
2. Store the key's fingerprint beside it. The Backups page shows it ([Encryption key block](#encryption-key-block)).
3. After a [re-key](Administration-Encryption-Re-key), store the new key. Archives made before the re-key need the key they were made with.

## Restoring the key volume

Use it when the key volume is lost and the data volume remains, and before the first start of a replacement instance. A start that finds data and no key file is refused. dockmin never generates a key over existing data.

1. Place the copy of the key on the host as `<key-copy>`. The file must belong to the current user, because the shell reads it with `<` ([Copy the key](Getting-Started-Quick-Start#copy-the-key) for a copy made with `sudo`).
2. Create the key volume.

```bash
docker volume create dockmin-key
```

Success: Docker prints `dockmin-key`.

3. Write the key into the volume.

```bash
docker run --rm -i -v dockmin-key:/key --entrypoint sh ghcr.io/sphexi/dockmin:latest -c 'umask 077 && cat > /key/secret.key' < <key-copy>
```

Success: no output and exit status `0`. The command runs as uid 10001, the image user, and writes mode `0600`. Failure: `Permission denied` means the volume already holds a read-only `secret.key` or the copy is not readable by the current user. `No such file or directory` means `<key-copy>` is misspelled.

4. Start the instance with the same volume mounted at `/key`, as in the [Quick start](Getting-Started-Quick-Start#start-dockmin). The start reads the file and never replaces it.

Success: the fingerprint on the Backups page is the copy's. Failure: a container that exits names the problem and the remedy in its log ([Troubleshooting encryption](Troubleshooting-Encryption#startup-failures)).

## Download

1. Open `Administration > Backups` and choose `Download a backup`.
2. Wait. The browser receives nothing while the archive is produced.

Success: the browser saves `dockmin-backup-<UTC YYYYMMDDTHHMMSSZ>.tar.gz`, and a `Succeeded` row with source `Download` appears under `Archives produced`. Failure: the page `Download a backup` shows `The backup could not be made` or `The backup was not started` with the reason ([Download failures](Troubleshooting-Backups-and-Restore#download-failures)).

| Item | Value |
|---|---|
| File | `application/gzip` attachment named `dockmin-backup-<UTC YYYYMMDDTHHMMSSZ>.tar.gz` |
| First byte | Sent after the archive is complete |
| Idle bound | A client that does not accept data within 60 s is disconnected and the work files are removed |
| Concurrency | One production at a time per process, downloads and scheduled backups together |
| During a re-encryption or a restore | Refused |
| Reverse proxy | The response is a stream. A proxy must not buffer it or time it out before production ends ([Request and upload limits](Getting-Started-Installation-Reverse-Proxy#request-and-upload-limits)) |

- The work files exist only while the archive is produced and are removed when the response ends.
- Every stored secret in the snapshot is sealed at the current key version. Restoring needs only the key that was current when the archive was made.
- Every download writes an activity event: [Backups and restore events](Reference-Activity-Events-Administration#backups-and-restore).
- Build context content in the backup is the archive's bytes as uploaded. It is not encrypted.
- A plain companion file has its content in plain text in the database snapshot. A secret companion file has its content as ciphertext, sealed by the same rule as a secret stack variable, and re-sealed with the other secrets when a backup is produced and when a restore changes the key.
- The archive is built from the database, not from the stack directories of the data directory. A restore writes `compose.yaml` into each project directory and nothing else; a Compose invocation writes the companion files it reads.

## Backups page

![Backups page](images/Administration-Backups-1.webp)

| Section | Content |
|---|---|
| Download a backup | The button and what the archive holds |
| Encryption key | The current key's fingerprint and where the key is held, and a link `Encryption: key versions, check and re-encrypt stored secrets` ([Encryption](Administration-Encryption)) |
| Scheduled backups | `Add a scheduled backup` opens the `New automation` form for `backup-syncer`. `Scheduled backup rules` lists those automations |
| Archives produced | The backup records, newest first |
| Header buttons | `Object storage`, `Restore from a backup` |

| Column | Content |
|---|---|
| Created | Time of the attempt |
| Source | `Download`, or the target's name with the object key beneath. `Target deleted` when the target was removed |
| Outcome | `Succeeded`, or `Failed` with the message |
| Size | Archive size. `—` for a failure before the archive existed |
| Archive SHA-256 | Digest of the archive. `—` for a failure before it existed |
| Key | `Version <n>`, with the key fingerprint beneath |
| Schema | Schema version. `—` when unknown |

- The empty list reads `No backups yet`, with the action `Download a backup`.
- The newest 500 records are kept. Older records are deleted when a new one is written.
- A record is not an audit entry. The [activity log](Administration-Activity) is the audit trail.
- A scheduled attempt that fails before its target is read writes an activity event and no record.

### Encryption key block

| Row | Content |
|---|---|
| Fingerprint | The current key's fingerprint: 16 hexadecimal digits |
| Held in | `<file> in the key volume` for a generated key. `The file <path>, named by DOCKMIN_SECRET_KEY_FILE`. `The DOCKMIN_SECRET_KEY environment variable` |

- For a generated key a notice reads `Copy the key file somewhere apart from the data volume.` and `No archive contains the key. Without a copy, the stored credentials cannot be read after the volume is lost.`
- For a supplied key the block reads `No archive contains the key. Keep a copy apart from the archives.`
- The block shows the fingerprint and the location, never the key.

## Send backups to a bucket

Prerequisites: a bucket on an S3-compatible server, and an access key for it.

1. On the server, create the bucket and a credential scoped to it. The credential writes to the backup folder. For [remote retention](#remote-retention) it also lists the bucket and deletes the archives ([Permissions the credential needs](#permissions-the-credential-needs)).
2. Open `Backups`, choose `Object storage`, then `Add target`.
3. Enter `Name`, `Endpoint address` (an `http` or `https` address such as `https://s3.example.com`), `Region`, `Bucket`, `Access key ID` and `Secret access key`. Most servers accept the default region `us-east-1`.
4. Choose the addressing style ([Addressing](Administration-Object-Storage#addressing)):

| Server requirement | `Use path-style addressing` | Endpoint address |
|---|---|---|
| None stated, or the bucket name goes in the request path | Ticked (default) | A host name or an IP address |
| The bucket name goes in the host name | Unticked | A host name only. The server's domain setting and, for `https`, a certificate covering `*.<endpoint host>` |

5. Leave `Verify the server's TLS certificate` ticked. For a server whose certificate comes from a private CA, paste the CA certificate into `Additional CA certificates` ([TLS](Administration-Object-Storage#tls)).
6. Set `Backup folder` (default `backups`). To delete older archives automatically, set `Archives to keep` and tick `Delete older backup archives in this bucket` ([Retention](Administration-Object-Storage#retention)).
7. Choose `Add target`. Success: the target page opens with `The target is saved. Test the connection to check it.`
8. On the target page, choose `Test connection`. A pass shows that the credentials and the bucket are accepted and that the backup folder can be listed. It does not test write, delete or multipart abort permission ([Connection test](Administration-Object-Storage#connection-test)).
9. Open `Backups` and choose `Add a scheduled backup`. Enter `Name`, choose the `Object storage target`, a `Schedule type` and `Schedule` (an interval of 3600 s or more, or a cron expression) and a `Time zone`, then choose `Create automation`. The automation is created disabled ([Create an automation](Operations-Automation#create-an-automation)).
10. On the automation page, choose `Dry run`. Success: the run detail shows `next_object_path`, the key the next archive will have ([Dry run](#dry-run)).
11. Choose `Enable`, then `Enable automation`.
12. To check the whole path now, choose `Run now`, then `Run automation now`. Success: the run ends `success`, a `Succeeded` row appears under `Archives produced`, and the object exists at the key in the row ([Object key](#object-key)). Failure: the run's reason is listed under [Backup syncer failures](Troubleshooting-Backups-and-Restore-Object-Storage#backup-syncer-failures).
13. Store the encryption key separately ([The key is not in the archive](#the-key-is-not-in-the-archive)).

## backup-syncer

Produces an archive on a schedule, uploads it to an [object storage target](Administration-Object-Storage) and applies the target's remote retention. Generic subsystem properties: [Registered subsystems](Reference-Subsystems#registered-subsystems).

| Item | Value |
|---|---|
| Rules | Administrators only. No environment. One object storage target per rule |
| Create | `Add a scheduled backup`, or `Automation`, `New automation`, `backup-syncer` |
| Schedule | Interval of 3600 s or more, or cron. Overrun policy `skip` only |
| Missed runs | One catch-up run at start after a stop that skipped a fire |
| Time limit of a run | 180 minutes |
| Failures before a job is disabled | 5. The rule's `max_consecutive_failures` overrides it (1 to 100) |
| Event policy | One activity event for every stored archive |
| Dry run | Supported ([Dry run](#dry-run)) |
| Owner | A run whose owner is no longer an administrator fails |

### Run

| Step | Behaviour |
|---|---|
| 1 | Read the target and check its backup folder |
| 2 | Open the target's stored secret |
| 3 | Build the S3 client |
| 4 | Produce the archive. The wait for the production lock counts against the run's time limit |
| 5 | Upload the archive: one `PUT` up to 64 MiB, otherwise a multipart upload of 64 MiB parts ([Multipart upload](Administration-Object-Storage#multipart-upload)). A multipart upload that fails is aborted |
| 6 | Write the backup record (source: the target) and the activity event |
| 7 | When the target has a retention count, apply [remote retention](#remote-retention) |
| 8 | Remove the work files, however the run ended |

- The lock is held while the archive is produced and not while it is uploaded.
- An unreachable server or a 5xx answer repeats a `PUT`, or one part, once after 2 s.
- A run that stored its archive and failed during retention ends `partial`.
- A run that stopped at an earlier step ends `failure`. Reasons: [Backup syncer failures](Troubleshooting-Backups-and-Restore-Object-Storage#backup-syncer-failures).
- Activity events: [Backups and restore events](Reference-Activity-Events-Administration#backups-and-restore).

### Object key

```text
<backup prefix>/rule-<rule id>-<rule created, UTC YYYYMMDDTHHMMSS>/dockmin-backup-<UTC YYYYMMDDTHHMMSSZ>.tar.gz
```

| Part | Value |
|---|---|
| `<backup prefix>` | The target's backup prefix without a trailing slash. An empty prefix starts the key at `rule-` |
| `rule-<id>-<created>` | The rule's id and creation time. A later rule that reuses the id writes to a different folder |
| Archive name | The UTC time in the archive's manifest `created_at` |

- Key alphabet: letters, digits, dot, underscore, hyphen, and a slash between segments. At most 1024 bytes.
- Each rule has its own folder. Two rules on one target keep `retention_count` archives each.

### Run detail

| Key | Content |
|---|---|
| `target_id` | The target |
| `object_path` | The key stored. Absent before the upload |
| `size_bytes` | Archive size |
| `retention_deleted` | Deletions accepted. Present when retention ran |
| `retention_kept` | Archives kept, the one just stored included |
| `retention_skipped` | `uploaded_not_listed` when the pass was skipped |

### Dry run

`Dry run` takes no snapshot, decrypts nothing, opens no connection and writes no event or record.

| Key | Content |
|---|---|
| `target_id` | The target |
| `next_object_path` | The key an archive made now would have |
| `retention_count` | The target's count, or empty |
| `database_bytes` | Size of the database and its write-ahead log |
| `stack_files` | Number of stacks |

- A dry run ends `failure` when the target is gone or the backup prefix does not form a valid key.

## Remote retention

Off unless the target has a retention count. A run that stores an archive then prunes the rule's folder.

| Item | Behaviour |
|---|---|
| Folder | The rule's folder in the bucket: all pages, at most 20 pages of 1,000 keys |
| Archives | Keys in the folder named exactly `dockmin-backup-<YYYYMMDDTHHMMSSZ>.tar.gz`. Duplicate keys in the listing count once |
| Order | By the stamp in the name |
| Skipped | When the key just stored is not in the listing. The run's detail has `retention_skipped` = `uploaded_not_listed` and nothing is deleted |
| Kept | The key just stored, and the newest older archives up to the count in total |
| Deleted | The remaining older archives, oldest first, at most 100 per run. One `DELETE` each. The first failure stops the pass |
| Later stamps | An archive stamped after the one just stored is never counted, kept as a backup or deleted. It counts as another object |
| Other objects | Any other key in the folder is never touched. They are counted in `other_objects` |

- `deleted` counts deletions the server accepted. A server may accept a delete of a key that no longer exists.
- Setting or lowering the count on a target needs a confirmation ([Retention](Administration-Object-Storage#retention)).

## Permissions the credential needs

| Operation | Permission |
|---|---|
| Upload of an archive up to 64 MiB | Write on the bucket's backup prefix |
| Upload of a larger archive | Write on the bucket's backup prefix, and abort of a multipart upload. On AWS S3: `s3:PutObject` and `s3:AbortMultipartUpload` |
| Remote retention, listing | List on the bucket |
| Remote retention, deleting | Delete on the archives. On some servers delete is part of write |
| Restore from the bucket | List on the bucket and read on the archives |

- `Test connection` checks neither write, delete nor abort. A credential that can list and read passes the test and fails at the first upload.
- Incomplete multipart uploads: add a lifecycle rule that aborts them ([Multipart upload](Administration-Object-Storage#multipart-upload)).
- The full table with AWS S3 actions: [Credential](Administration-Object-Storage#credential).

## Related settings

| Setting | Effect on this page |
|---|---|
| `DOCKMIN_SECRET_KEY`, `DOCKMIN_SECRET_KEY_FILE`, `DOCKMIN_SECRET_KEY_DIR` | Where the key is held, shown in `Held in` ([Encryption key](Reference-Configuration#encryption-key)) |
| `DOCKMIN_PREVIOUS_SECRET_KEY`, `DOCKMIN_PREVIOUS_SECRET_KEY_FILE`, `DOCKMIN_ALLOW_KEY_ROTATION` | Key changes. Archives made before a re-key need the key they were made with ([Re-key](Administration-Encryption-Re-key)) |
| `DOCKMIN_DATA_DIR` | Holds the work files, the restore directories, the database and the stack files ([Storage](Reference-Configuration#storage)) |
| `DOCKMIN_PERMITTED_INTERNAL_NETWORKS` | Permits an object storage endpoint on this server or a link-local network ([Address policy](Reference-Security#address-policy)) |

## Subpages

| Page | Content |
|---|---|
| [Restore](Administration-Backups-Restore) | Replace this instance's data with an archive from the browser |
| [Restore from the command line](Administration-Backups-Restore-Command-Line) | `python -m app restore` for an instance that cannot start |

## See also

- [Object storage](Administration-Object-Storage)
- [Encryption](Administration-Encryption)
- [Automation](Operations-Automation)
- [Backup archive format](Reference-Archive-Formats#backup-archive)
- [Backup and restore messages](Troubleshooting-Backups-and-Restore)
- [Limits](Reference-Limits-Administration#backups-and-restore)
