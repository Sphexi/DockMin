A restore replaces the database and the stack files in the data directory with an archive's, then restarts the application's services on the new data without ending the process. The restore page is `/restore`, reached from `Administration > Backups` with `Restore from a backup`. Without the web interface: [Restore from the command line](Administration-Backups-Restore-Command-Line).

Administrators only, in a browser session. A restore belongs to the administrator and browser session that began it. Another administrator sees that a restore is in progress and may cancel it before the key is confirmed. No API token reaches it.

## Requirements

| Requirement | Detail |
|---|---|
| Account | An enabled administrator. The username must match, ignoring ASCII case, an enabled administrator listed in the archive |
| Archive | A genuine dockmin backup archive of a schema version this build supports |
| Key | The key the archive was made with ([The key](#the-key)) |
| Jobs | No image job and no stack job running. Refused: `<n> jobs are running; wait for them to finish.` |
| Backups | No backup in production. Beginning waits up to 30 s for one to finish |
| Encryption | No check or re-encryption of stored secrets running |
| Update | No update in progress and no `update/` directory left in the data volume |
| Disk | Free space on the data volume: for an upload or a fetch, the archive's size and 256 MiB left at every write. For staging, twice the total size of the archive's members plus 64 MiB |

Refusal messages: [Before the key](Troubleshooting-Backups-and-Restore#restore-before-the-key). Limits: [Backups and restore](Reference-Limits-Administration#backups-and-restore).

## Restore from object storage

A restore fetches an archive from the bucket of an object storage target, through that target's stored credential. The credential must list the backup folder and read the archives ([Permissions the credential needs](Administration-Backups#permissions-the-credential-needs)). No other credential is used.

1. Add the target before the instance goes offline. Every request that changes something is refused while the gate is engaged, adding a target included. On a fresh instance, add a target for the bucket that holds the archives ([Restoring into a fresh instance](#restoring-into-a-fresh-instance)).
2. Take the instance offline ([Steps](#steps), step 1).
3. On `/restore`, under `From object storage`, choose the `Object storage target` and `List archives`. With no target the section reads `No object storage target is configured.` with a link `Add an object storage target`.
4. Choose `Use this archive` on a row. The page `Fetching the archive` shows the bytes received, with `Refresh status` and `Cancel the restore`.
5. The review opens when the archive has arrived. Continue at [Steps](#steps), step 3.

Success: the page `Review the archive` opens with `Fetched from` set to the object key. Failure: `/restore` shows `The archive could not be fetched` with the message ([Before the key](Troubleshooting-Backups-and-Restore#restore-before-the-key)).

| Listing | Content |
|---|---|
| Page | `Archives in object storage`, titled `Target: <name>`, with `Refresh list` and `Back to the restore` |
| Objects | Keys under the target's backup folder, at any depth, whose file name is `dockmin-backup-<YYYYMMDDTHHMMSSZ>.tar.gz`. Every rule's folder is included ([backup-syncer](Administration-Backups#backup-syncer)). An empty backup folder lists the whole bucket |
| Order | Newest first by the stamp in the file name |
| Columns | `Archive`, `Folder`, `Size`, `Last modified`, `Pushed by this instance` |
| `Pushed by this instance` | `Yes` when this instance holds a successful backup record for the key on this target, else `No record` |
| Truncated | When the folder holds more objects than were read: `The folder holds more objects than were read. Only the first part of the listing is shown.` |
| Empty | `No backup archives were found under this target's backup folder.` |
| Kept | The listing stays with the restore until `Refresh list` is chosen. Only a key in the held listing can be fetched |

| Fetch rule | Value |
|---|---|
| Size | At most 7 GiB |
| Space | The archive's size plus 256 MiB free on the data volume |
| Changed object | The object's size must equal the listed size |
| One at a time | An upload and a fetch exclude each other |
| Stalled read | No byte for 120 s fails the fetch |
| After the bytes arrive | The archive is hashed while received and its manifest is read, as for an [upload](#upload). The same refusals apply |
| Failure | The restore stays engaged. Choose the archive again, upload another, or cancel |

The review page adds two rows for a fetched archive:

| Row | Content |
|---|---|
| `Fetched from` | The object key |
| `This instance's record` | `Matches the archive this instance pushed on <time>.`, or `Differs from the archive this instance pushed on <time>. The object changed after it was pushed.`, or `No record of this archive on this instance.` |

- A record is not a check of the archive. The key step and the verification decide.
- Without access to a target, download the object with any S3 client and upload it. The object key is in the `Archives produced` table on the Backups page, under the target's name, and as `object_path` in the run's activity event. Without the instance, list the bucket under `<backup prefix>/rule-<rule id>-<created>/`. The `archive_sha256` of the event is the digest to compare.

## Steps

1. **Take the instance offline.** On `/restore`, tick `Take this instance offline for a restore` and choose `Take the instance offline`. The [gate](#the-offline-gate) engages. Without the tick the page shows `Confirm that this instance goes offline.`
2. **Upload and review.** Choose the file under `Backup archive`, then `Upload and inspect`. To fetch the archive from a bucket instead, follow [Restore from object storage](#restore-from-object-storage). The archive is stored under `<data-dir>/restore/<restore-id>/`. Nothing else changes.
3. **Check the key.** On the review page, enter `Encryption key of the archive`, tick `Replace this instance's data with this archive` and choose `Restore this archive`. Nothing changes until the key is accepted.
4. **Verify the archive.** Background. Nothing changes.
5. **Stage the data.** Background. Files appear under `restore/<restore-id>/staging/`.
6. **Migrate and check the database.** Background. The staged database changes.
7. **Check the secrets and re-seal them.** Background. The staged database changes.
8. **Replace the data.** Background. The live data moves aside and the staged data moves in.
9. **Restart on the restored data.** Background. The application's services start on the new data.

- Steps 4 to 9 run after the key is confirmed. The browser moves to the [progress page](#progress).
- One restore at a time.
- `Cancel the restore` is open to any administrator until the key is confirmed. It shows `The restore is cancelled. This instance accepts changes again.` Afterwards it is refused: `The restore is running and can no longer be cancelled.`
- `/restore` shows `A restore is in progress` with `Started by`, `Started` and `Step` (`Waiting for the archive`, `Fetching the archive from object storage`, `Archive uploaded, waiting for the key`, `Running`). An administrator other than the owner reads `Another session began this restore, so only that session can continue it.` and may cancel it.

## Upload

| Rule | Value |
|---|---|
| Size | The file at most 7 GiB |
| Idle time | A body that sends no data for 120 s is refused and no archive is kept |
| Replacing | A new upload replaces the earlier archive. An upload that fails leaves no archive |
| Digest | SHA-256, computed while receiving. The review page shows it and the confirmation must present it |
| Refused | A file that is not a backup archive, a damaged or incomplete archive, an unsupported format, an archive over the size limit, too little free space ([Before the key](Troubleshooting-Backups-and-Restore#restore-before-the-key)) |
| Proxy | The reverse proxy must allow a request body of the archive's size on `/restore/archive` ([Request and upload limits](Getting-Started-Installation-Reverse-Proxy#request-and-upload-limits)) |

- The archive is read, never extracted. The members accepted are listed in [Backup archive](Reference-Archive-Formats#backup-archive).

## Review

The review page, `Review the archive`, shows before the key is asked for:

| Section | Content |
|---|---|
| Refusals | `This archive cannot be restored here`, with the message below. While one applies, no confirm form is offered |
| The archive | Created, product version, schema version, source instance id, key version, key fingerprint, member count and uncompressed size, archive SHA-256, administrators, and whether the signed-in username matches one |
| What it replaces | This instance's counts at the time of review: users, environments, stacks, registry credentials, object storage targets, automation rules |
| Where the data goes | `Moved aside` (the live paths), `Kept at`, `Staged at`, `Put in place under` |
| Restore this archive | The key field, the replace confirmation and `Restore this archive` |
| Other choices | `Upload a different archive`, `Cancel the restore` |

- Refusal messages: `The archive's schema version is 16; this build supports up to 15.` for a schema version newer than this build supports. `The archive has no enabled administrator with your user name.` when no enabled administrator in the archive has the signed-in username.
- Created, product version, schema version, key version and administrators are labelled `Unverified until the key is checked`.
- The review reads the manifest only. The staged database is checked at step 6.

## The key

| Item | Rule |
|---|---|
| Field | A password field, `Encryption key of the archive` |
| Value | The key exactly as configured: the base64 text of 32 bytes, as set in `DOCKMIN_SECRET_KEY`, held in the file named by `DOCKMIN_SECRET_KEY_FILE`, or in `secret.key` of a generated key |
| Other sources | None. The running instance's key is never offered, even when it matches |
| Not stored | The key is held by the background run and overwritten when the run ends. Copies of the typed text may remain in process memory until the process ends |

| Check, in order | Message |
|---|---|
| Replace confirmation missing | `Confirm that this instance's data will be replaced.` |
| Key empty | `Enter the encryption key to continue.` |
| Not base64 of exactly 32 bytes | `The key must be the base64 text of exactly 32 bytes, as configured.` |
| Fingerprint differs from the manifest's | `This key does not match the archive. It was made with key version N, fingerprint F.` |
| Manifest signature invalid under the key | `The archive manifest does not carry a valid signature for this key.` |

- A rejected key leaves the instance offline and the archive in place. Retry, upload another archive or cancel.
- The digest the form presents must equal the stored archive's: `The uploaded archive changed since the review.`
- Causes and fixes: [The key step](Troubleshooting-Backups-and-Restore#the-key-step).

## Checks after the key

Any failure ends the restore, releases the gate and leaves the live data untouched, except at steps 8 and 9.

| Step | Checks |
|---|---|
| 4 Verify | Every member is present, in order, and matches the manifest's size and SHA-256. The manifest equals the reviewed one. The archive follows the format |
| 5 Stage | Free space is at least twice the members' total size plus 64 MiB. Each member's digest matches on the second read |
| 6 Migrate and check | The staged database is a dockmin database that passes the integrity and foreign key checks. An older schema is migrated, a newer one is refused. After migration the schema equals a fresh database's |
| 6 Users and stacks | The `user` table holds an enabled administrator with the operator's username. Each staged stack file matches its stack row. A stack row without a file has its file written from the row |
| 7 Secrets | The key opens the encrypted check value. The staged key version and instance id equal the manifest's. A sampled value of each secret column decrypts. The secrets are [re-sealed](#re-seal) when the key differs |
| 8 Replace | The live data moves aside and the staged data moves in. A failed move is reversed and the old data starts again. Running services must stop within 15 s |
| 9 Restart | The services start on the restored data. When they do not, the restored files move to `restore/<restore-id>/rejected/`, the previous data returns and starts again |

- Applied migrations are not checksummed. The schema comparison at step 6 replaces that check.
- A startup check that fails at step 9 is logged as `startup_check_failed` with `during: restore` and `fatal: false`. The process keeps running and the restore ends failed.
- The progress page shows the failing step as `failed` with the reason. The staging directory and the uploaded archive are deleted.
- Log lines name findings and objects, never values.
- Reasons, causes and fixes: [After the key](Troubleshooting-Backups-and-Restore#after-the-key).

## Re-seal

| Item | Behaviour |
|---|---|
| When | The supplied key's fingerprint differs from the running instance's current key |
| What | Every stored secret in the staged database is opened with the archive's key and sealed again with the running instance's current key, one key version above the archive's. The encrypted check value is rewritten |
| Same key | Nothing is rewritten |
| After the restore | Only the running instance's key is needed. With a generated key that is the instance's `secret.key`. The archive's key can be discarded when no other archive needs it |

## Changes the restore makes

| Item | Result |
|---|---|
| Users, passwords, API tokens, grants, environments, stacks, credentials, rules, activity log | Replaced by the archive's. Changes made after the backup are lost. Accounts and tokens revoked after the backup return |
| Browser sessions | All ended, the operator's included. Sign-in throttle rows are cleared |
| Activity log | Gains `instance_restored`, and `encryption_key_changed` when re-sealed. The live log is moved aside with the previous data |
| Automation | Paused until an administrator resumes it, across restarts ([After a restore](#after-a-restore)) |
| Encryption key (including `secret.key` in the key volume), `DOCKMIN_*` settings, lock file, `server-tls/`, `compose-work/`, `backup-work/`, `restore/` | Unchanged |

Activity events: [Backups and restore events](Reference-Activity-Events-Administration#backups-and-restore).

## Paths and previous data

All moves are renames inside the data directory.

| Path | Content |
|---|---|
| `<data-dir>/dockmin.db`, `dockmin.db-wal`, `dockmin.db-shm` (those present), `<data-dir>/stacks/` | Live data. Replaced |
| `<data-dir>/restore/<restore-id>/previous/` | The replaced live data |
| `<data-dir>/restore/<restore-id>/staging/` | The staged database and stack files, before they move into place |
| `<data-dir>/restore/<restore-id>/rejected/` | Restored files that did not start |
| `<data-dir>/restore/<restore-id>/upload.tar.gz` | The uploaded or fetched archive, until the restore ends |
| `<data-dir>/restore/<restore-id>/archive.tar.gz` | The copy a command-line restore makes of its archive, removed before the data is replaced and on every refusal |

- The review page names these paths before the key is asked for. The progress page shows them from the swap on, and the log line `restore_swap_paths` records them before the first move.
- The product never deletes `previous/` or `rejected/`. Remove them by hand when they are no longer needed. For a container named `dockmin`, started with `docker run`:

```bash
docker exec dockmin rm -r /data/restore/<restore-id>
```

With Compose:

```bash
docker compose exec dockmin rm -r /data/restore/<restore-id>
```

- At every start, `backup-work/` is deleted, and each `restore/<restore-id>/` without `previous/` or `rejected/` is deleted. A directory with either is kept.

## The offline gate

From step 1 until the restore ends, a gate refuses requests.

| Phase | Admitted | Refused |
|---|---|---|
| Engaged (steps 1 to 7) | Reading pages, sign-in and sign-out, every `/restore` request | Every other request that changes something, with `Retry-After: 30`. New WebSocket handshakes |
| Swapping (steps 8 and 9) | Reading `/restore` progress, static files and `/api/health` | Everything else, with `Retry-After: 5` |
| Failed | Nothing, `/api/health` included | Everything, with `Retry-After: 30` |
| Open | Everything | None |

- A browser receives the page `Offline for a restore`. A path under `/api` receives a JSON error.
- Message while engaged: `This instance is offline for a restore. Changes are refused until the restore finishes or is cancelled.`
- Message while swapping: `This instance is replacing its data from a backup. Requests are refused until the restore finishes.`
- A banner with the message is shown on every page while the gate is not open. Administrators get `Open the restore`, or `Follow the restore` while swapping.
- A re-encryption of stored secrets engages the same gate with its own message, and `/restore` is refused ([Offline gate](Administration-Encryption-Re-key#offline-gate)).
- Engaging suspends the scheduler: scheduled jobs stop, and runs in progress end `interrupted` ([Restore and the scheduler](Administration-Jobs-Runs#restore-and-the-scheduler)).
- Engaging holds the production lock: downloads and scheduled backups wait or are refused.
- Swapping waits up to 15 s for admitted requests to finish. Requests still running after that fail the swap.
- A reverse proxy health check on a path other than `/api/health` fails while the gate is swapping.
- A failed gate stays until the process restarts. Recovery: [Failed gate](Troubleshooting-Backups-and-Restore#failed-gate).

## Ending a restore

| End | When |
|---|---|
| Cancelled | An administrator cancelled before the key was confirmed |
| Timed out | 15 minutes passed without a restore request before the key was confirmed |
| Shut down | The application stopped |

- Ending without success releases the suspension and the production lock, reopens the gate, and deletes the restore directory unless it holds `previous/` or `rejected/`.
- Every path to the end of a restore releases the gate, except a failed gate.

## Progress

| Item | Value |
|---|---|
| Page | `Restore progress`: the steps, the paths and the outcome (`Running`, `Restored` or `Failed`) |
| Steps | `Take the instance offline`, `Receive the archive`, `Check the key`, `Verify the archive`, `Stage the data`, `Migrate and check the database`, `Check the secrets and re-seal them`, `Replace the data`, `Restart on the restored data` |
| Step state | `pending`, `running`, `done` or `failed` |
| Update | Refreshed every 2 s while the restore runs, with a `Refresh status` link |
| Access before the swap | The session that began the restore |
| Access from the swap on | Anyone with the restore id, because every session is gone with the old data |
| Kept | 30 minutes after the outcome. A process restart loses it |

- On success the page reads `The restore finished and this instance runs on the restored data. Every session ended.` with a link `Sign in`.
- On failure the page shows the message and `Reason: <reason>`, and a link `Back to the restore`.

## After a restore

| Item | Behaviour |
|---|---|
| Sign-in | With an administrator account from the archive |
| Automation | The scheduler stays suspended. No scheduled job runs, and `Run now` and `Dry run` are refused with `The scheduler is not accepting runs right now.` |
| Banner | Every page shows `Automation is paused after a restore. Scheduled jobs do not run until an administrator resumes it.` |
| Resume | `Resume automation` on the completion page and in the banner, for administrators. It shows `Automation is resumed. Scheduled jobs run again.` Repeating it changes nothing |
| Process restart | The pause is stored in the restored database. Every start keeps the scheduler suspended and the banner shown until an administrator resumes automation |
| Command-line restore | The pause is stored the same way and takes effect at the next start |
| Previous data | Kept ([Paths and previous data](#paths-and-previous-data)) |

## Restoring into a fresh instance

1. Start the instance with an empty data directory and an encryption key: supplied, or generated in a new key volume ([Start dockmin](Getting-Started-Quick-Start#start-dockmin)).
2. Create the first administrator on the setup page with the username of an enabled administrator in the archive.
3. Sign in. When the archive is in a bucket, add an object storage target for it first, with `Backup folder` set to the folder that holds the archives and a credential that can list and read ([Send backups to a bucket](Administration-Backups#send-backups-to-a-bucket), steps 2 to 7). Open `Backups`, choose `Restore from a backup`, and follow [Steps](#steps) with the archive's key. For a bucket, [Restore from object storage](#restore-from-object-storage).
4. Sign in again with an account from the archive.

Success: the progress page reads `Restored` and step 4 signs in. Failure: the progress page names the step and the reason ([After the key](Troubleshooting-Backups-and-Restore#after-the-key)).

- The instance's own key may differ from the archive's. The restored secrets are [re-sealed](#re-seal) to the instance's key.
- With a generated key, the instance's key is the `secret.key` of its own key volume. From the restore on it is the key to keep: copy it ([Copy the key](Getting-Started-Quick-Start#copy-the-key)). Archives made afterwards carry its fingerprint.
- The environments' addresses, registry endpoints and object storage targets are those of the archive. The instance must reach them.

## Subpages

| Page | Content |
|---|---|
| [Restore from the command line](Administration-Backups-Restore-Command-Line) | Review and replace with `python -m app restore` while the instance is stopped |

## See also

- [Backups](Administration-Backups)
- [Encryption](Administration-Encryption)
- [Jobs and restore](Administration-Jobs-Runs#restore-and-the-scheduler)
- [Backup archive format](Reference-Archive-Formats#backup-archive)
- [Backup and restore messages](Troubleshooting-Backups-and-Restore)
- [Limits](Reference-Limits-Administration#backups-and-restore)
