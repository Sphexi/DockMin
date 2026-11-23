Messages and failures of backup downloads, `backup-syncer` and restore, as `Message | Cause | Fix`. The progress page of a restore shows the failing step and its reason.

## Backup refused

A download or a scheduled backup can fail while the archive is produced. The reason is shown with the message.

| Reason | Cause | Fix |
|---|---|---|
| `insufficient_space` | Free space is below the snapshot threshold | Free space on the data volume |
| `secret_unreadable` | A stored secret does not open ([below](#a-stored-secret-cannot-be-read)) | Check stored secrets, then enter the listed values again |
| `key_material_found` | The scanner matched key material | No archive is made. The server log line `backup_key_material_found` carries `member`, the file that matched ([The key is not in the archive](Administration-Backups#the-key-is-not-in-the-archive)) |
| `production_failed` | The database and the loaded key disagree on the key version, the snapshot kept journal files, a manifest or archive limit was exceeded, the inventory did not match the files, the snapshot changed while written, or an unexpected error occurred | Retry. When it recurs, read the server log line `backup_production_failed`, which names the error class |

### A stored secret cannot be read

| Symptom | Cause | Fix |
|---|---|---|
| A download answers `503` with `A stored secret could not be read with the loaded key, so no backup was made. Affected values: <table>.<column> row <id>, ...`. A `backup-syncer` run ends `failure` with reason `secret_unreadable` | A stored secret fails to open: no loaded key opens a value below the current key version, a value at the current version does not open, or a value is not shaped like ciphertext | Choose `Check stored secrets` on `Administration > Encryption`. Enter each listed secret again on the page that owns it, then produce the backup ([Failed values](Troubleshooting-Encryption#failed-values)) |
| The same message without `Affected values:` | After the secrets were re-sealed in the copy, a value remained at another key version | Retry. If it recurs, run `Check stored secrets` and correct the values it lists |
| `Check stored secrets` lists a value under `No page of its own` | The value belongs to a stack variable or a stack file, which have no page of their own | Edit the stack and enter the variable or the file's content again |

- The message names at most 10 locations. `Check stored secrets` lists up to 100, each with a link to the page that owns the value.
- The log line `backup_secret_unreadable` carries `locations`, the same locations as the message.

## Download failures

| Message | Cause | Fix |
|---|---|---|
| `The backup was not started`, or `A backup or a restore is in progress. Try again when it has finished.` | One production runs at a time per process. A download, a scheduled backup or a restore holds it. The answer carries `Retry-After: 30` | Wait and retry |
| `Stored secrets are being re-encrypted. Try again when it has finished.` | A re-encryption of stored secrets is running | Wait for it to end ([Re-encryption failures](Troubleshooting-Encryption#re-encryption-failures)) |
| `The backup could not be made`, with a `503` and the reason's message | Production failed | See [Backup refused](#backup-refused) |
| A request refused with `503` while a restore or a re-encryption holds the gate | The offline gate refuses every request that changes something | Wait for the restore or re-encryption to end |
| The download stops, or the browser receives nothing | A reverse proxy buffers the stream or times it out before production ends. A client that does not accept data within 60 s is disconnected | Raise the proxy timeout and disable buffering ([Request and upload limits](Getting-Started-Installation-Reverse-Proxy#request-and-upload-limits)) |

A request refused as busy writes no activity event and no backup record.

## Restore before the key

Every restore step and reason: [Restore](Administration-Backups-Restore). Messages of the command-line restore: [Command-line exit statuses](#command-line-exit-statuses).

| Symptom | Cause | Fix |
|---|---|---|
| A restore page refused | The request used an API token or had no browser session | Sign in with a browser |
| `A restore is already in progress.` | Another restore is engaged | Open `/restore`. Its owner, or another administrator before the key is confirmed, cancels it |
| `N jobs are running; wait for them to finish.` | Image or stack jobs are running | Wait for them to end, then begin again |
| `A backup is still being produced. Try again shortly.` | A download or scheduled backup held the production lock for more than 30 s | Retry |
| `Stored secrets are being re-encrypted. Try again when it has finished.` | A re-encryption on the Encryption page holds the instance offline | Wait for it to end ([Re-encryption failures](Troubleshooting-Encryption#re-encryption-failures)) |
| `A stored-secret check is running. Try again when it has finished.` | A check on the Encryption page is running | Wait for it to end |
| `An update is in progress. Restore is unavailable until it finishes.` | An update helper is running, or an earlier update left files under `update/` in the data volume | Wait, or follow [Manual recovery](Administration-Instance#manual-recovery) |
| `Confirm that this instance goes offline.` | The offline box is unticked | Tick it |
| Upload refused, `archive_invalid` | The file is not a dockmin archive, or is damaged or malformed. Messages: `This file is not a backup archive.`, `The archive does not begin with a manifest.`, `The archive is damaged or incomplete.` | Download the archive again and compare its SHA-256 with the value on the Backups page |
| Upload refused, `format_unsupported` | The manifest's `format_version` is not `1` | Use an archive made by dockmin |
| Upload refused, `insufficient_space` | The data volume has less than 256 MiB free | Free space on the volume |
| Upload refused: `The archive is larger than the size limit.` | The file is over 7 GiB | Use another archive |
| Upload ends `408` | The body sent no data for 120 s | Retry on a stable connection |
| Upload fails with `413` or a reset connection | A reverse proxy limits the request body | Raise the proxy's body limit above the archive's size ([Request and upload limits](Getting-Started-Installation-Reverse-Proxy#request-and-upload-limits)) |
| The upload is refused as malformed | The body holds a part other than the token and one file, a second file, or is malformed | Upload again from the restore page |
| The review reads `The archive's schema version is N; this build supports up to M.` | The archive was made by a newer version | Run a version that supports schema N |
| The review reads `The archive has no enabled administrator with your user name.` | The signed-in username is not among the archive's administrators | Cancel, sign in as an administrator listed in the archive, and begin again |
| The restore was cancelled, or ends `timed_out` or `shutdown` | An administrator cancelled, 15 minutes passed before the key was confirmed, or the application stopped | Begin again |

## The key step

| Reason | Message | Cause | Fix |
|---|---|---|---|
| (none) | `Confirm that this instance's data will be replaced.` | The confirmation box is unticked | Tick it |
| `key_missing` | `Enter the encryption key to continue.` | The field is empty | Enter the key |
| `key_invalid` | `The key must be the base64 text of exactly 32 bytes, as configured.` | The text is not a key | Enter the key exactly as configured |
| `fingerprint_mismatch` | `This key does not match the archive. It was made with key version N, fingerprint F.` | A different key | Find the key whose fingerprint is `F`. Without it the archive cannot be restored ([Key loss](Administration-Encryption#key-loss)) |
| `manifest_tampered` | `The archive manifest does not carry a valid signature for this key.` | The manifest was altered or damaged after the archive was made | Use an unaltered copy |
| (none) | `The uploaded archive changed since the review.` | Another upload replaced the archive | Review the archive again |

A rejected key leaves the instance offline with the archive in place. Retry, upload another archive or cancel.

## After the key

The live data is untouched unless the failure is at step 8 or 9.

| Reason | Step | Cause | Fix |
|---|---|---|---|
| `digest_mismatch` | 4, 5 | A truncated or damaged stream, a member shorter than the manifest declares, out of order, missing or with a different SHA-256, or a manifest that differs from the reviewed one | Download the archive again |
| `archive_invalid` | 4 | A structural violation of the format, a member larger than the manifest declares, or members the manifest does not list | Use another archive |
| `insufficient_space` | 5 | Free space is below twice the members' size plus 64 MiB | Free space on the data volume |
| `database_invalid` | 6 | The staged database is not a dockmin database, cannot be read, fails the integrity or foreign key check (at most 10 findings each), or kept journal files. The log line `restore_database_findings` lists findings | Use another archive |
| `schema_newer` | 6 | The staged database's schema is newer than this build's. The message names both versions | Run a newer version |
| `migration_failed` | 6 | A migration of the older schema failed: a migration file is missing or named differently from the archive's record, or a statement failed (`The staged database could not be migrated.`) | Restore the archive with the version that made it, then upgrade that instance |
| `schema_mismatch` | 6 | After migration the schema differs from a fresh database's: an extra or missing table, index, trigger or view, or one whose SQL differs. Message: `The archive's database does not have the expected schema.` The log line `restore_schema_mismatch` names the objects | Use another archive |
| `operator_not_in_archive` | 6 | The restored `user` table has no enabled administrator with your username | Sign in as an administrator that exists in the archive |
| `stack_files_inconsistent` | 6 | A staged stack file has no stack row, differs from its row's Compose file, or has extra entries | Use another archive |
| `decrypt_failed` | 7 | The key does not open the encrypted check value, the staged key version or instance id differs from the manifest, secrets exist at another key version, or a sampled value does not decrypt. The message names a column and row | Use the key the archive was made with. If that key was entered, the archive is damaged |
| `reseal_failed` | 7 | The key version cannot advance, a value could not be re-encrypted, or some secrets remain at the old version | Use another archive |
| `swap_failed` | 8 | A move failed, or the running services did not stop cleanly within 15 s. Completed moves are reversed and the old data starts again. The log has `restore_swap_interrupted`, `restore_stop_failed` or `restore_requests_not_drained` | Retry when no request is in flight |
| `restart_failed` | 9 | The services did not start on the restored data. The restored files move to `restore/<restore-id>/rejected/` and the previous data returns. The log has `startup_check_failed` with `during` `restore` | Read that line ([Startup failures](Troubleshooting-Encryption#startup-failures), [Troubleshooting startup](Troubleshooting-Startup#self-check-failures)), correct the cause and restore again |

- `database_invalid` runs `PRAGMA integrity_check` and `PRAGMA foreign_key_check`.
- `schema_mismatch` compares the staged `sqlite_master` with a fresh database's. SQL comments and whitespace outside quoting are ignored. A schema entry whose SQL is not text or holds a NUL character is refused. `sqlite_sequence`, `sqlite_stat1` and `sqlite_stat4` as SQLite creates them, and automatic indexes, are exempt.
- `decrypt_failed` also covers a value that is not ciphertext. No message holds a value.
- An unexpected error ends the restore with the message `The restore stopped unexpectedly at the <step> step.` and the reason of the step: `archive_invalid` at steps 4 and 5, `migration_failed` at 6, `decrypt_failed` at 7, `swap_failed` at 8, `restart_failed` at 9.
- A startup check that fails at step 9 is logged with `fatal: false`. The process keeps running.

## Failed gate

| Symptom | Cause | Fix |
|---|---|---|
| Every page and `/api/health` answer `503`. The message reads `A restore failed and the data could not be put back. Restore the files by hand from the paths below, then restart the container.` | A swap or restart could not be reversed | Follow the recovery below |

The log line `restore_failed_unrecoverable` carries `locations`, `reason` and `error`. The page and the banner name two paths: `previous/` and `staging/` for a reversed swap that could not be undone, `previous/` and `rejected/` for a restart that could not be undone. The gate stays failed until the process restarts.

Recovery:

1. Stop the container. For a container named `dockmin`, started with `docker run`:

```bash
docker stop --time 45 dockmin
```

With Compose:

```bash
docker compose stop dockmin
```

Success: the command prints the container name or service name. Failure: `No such container` means the name differs from `dockmin`. List names with `docker ps --all`.

2. Find the data volume's name: the volume mounted at `/data` in the stopped container. For a container named `dockmin`, started with `docker run`:

```bash
docker inspect --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}' dockmin
```

With Compose, run this in the directory that holds `compose.yaml`, with the same `-f` options as the deployment:

```bash
docker inspect --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}' "$(docker compose ps --all --quiet dockmin)"
```

Success: the command prints the volume name. The quick-start command names it `dockmin-data`, and Docker names a Compose volume `<project>_dockmin-data`, which is `dockmin_dockmin-data` for a `dockmin` directory. A bind mount at `/data` prints nothing: use its host path in place of `<volume-name>`.

3. Read the image the stopped container runs. This is `<dockmin-image>` in the next two commands. For a container named `dockmin`, started with `docker run`:

```bash
docker inspect --format '{{.Config.Image}}' dockmin
```

With Compose:

```bash
docker inspect --format '{{.Config.Image}}' "$(docker compose ps --all --quiet dockmin)"
```

Success: the command prints an image reference such as `ghcr.io/sphexi/dockmin:latest`.

4. List the kept directories of the restore. A directory that holds `dockmin.db` and `stacks/` is a complete set: `previous/` is the data before the restore, `staging/` or `rejected/` is the restored data.

```bash
docker run --rm --user 0 --entrypoint find -v <volume-name>:/data <dockmin-image> /data/restore/<restore-id> -maxdepth 2
```

Success: the output lists `previous`, and `staging` or `rejected`, each with `dockmin.db` and `stacks`. Failure: `No such file or directory` means `<restore-id>` is wrong. The failed gate's paths name it.

5. Replace the live set with the set to run. The command stops unless the chosen set holds `dockmin.db`. Otherwise it removes `dockmin.db`, `dockmin.db-wal`, `dockmin.db-shm` (those present) and `stacks/` from `/data`, then moves the chosen set into place. Replace `<kept-set>` with `previous`, `staging` or `rejected`.

```bash
docker run --rm --user 0 --entrypoint sh -v <volume-name>:/data <dockmin-image> -c 'cd /data && test -f restore/<restore-id>/<kept-set>/dockmin.db && rm -rf dockmin.db dockmin.db-wal dockmin.db-shm stacks && mv restore/<restore-id>/<kept-set>/* .'
```

Success: exit status `0`. Failure: a non-zero status with no output means the chosen set holds no `dockmin.db`. Nothing was removed.

6. Start the container. For a container named `dockmin`, started with `docker run`:

```bash
docker start dockmin
```

With Compose:

```bash
docker compose start dockmin
```

Success: the container reports `healthy` and the sign-in page opens. Failure: [Troubleshooting startup](Troubleshooting-Startup).

- `<dockmin-image>` is the image reference the stopped container runs, as printed by step 3. `--entrypoint` replaces its default command.
- Moving the set keeps the files' owner, which is the account dockmin runs as.

## Command-line exit statuses

| Status | Meaning |
|---|---|
| `0` | The review was printed, or the data was replaced and the restored data starts |
| `1` | Refused. The message names the reason. Before the data is replaced nothing is changed. When the restored data did not start, the previous data was put back and the restored files are in `restore/<restore-id>/rejected/` |
| `2` | Usage or configuration: an invalid setting, a missing data directory or one the user does not own, an unusable lock file, no instance key, an unreadable key or archive, a key over 1024 bytes, or a key not piped in |
| `3` | Another process holds the instance lock, or an update is in progress |
| `4` | The restore stopped while moving the data, or after moving it. The message says where the previous data and the restored data are, and whether the previous data was put back |

| Message | Status |
|---|---|
| `Another dockmin process is using the data directory; stop it first.` | `3` |
| `An update is in progress; restore is unavailable until it finishes.` | `3` |
| `The data directory <dir> does not exist or cannot be read.`, `<dir> is not a directory.` | `2` |
| `The data directory's lock file cannot be used.` | `2` |
| `Run as the user that owns <dir> (uid 10001 in the image).` | `2` |
| `No encryption key is configured and <file> does not exist, and this command never creates one. Restore the key volume from a copy first (Restoring the key volume, on the Backups documentation page), then run this command again.` | `2` |
| `The key file cannot be read: <reason>.`, `The key is longer than 1024 bytes.` | `2` |
| `Pipe or redirect the key into the command; it is not read from a terminal.` | `2` |
| `The archive cannot be read: <reason>.`, `The archive cannot be copied: <reason>.` | `2` |
| The archive or the key fails a check: the reasons and messages of [The key step](#the-key-step) and [After the key](#after-the-key) | `1` |
| `The archive has no enabled administrator with the user name given to --operator.` | `1` |
| `The --replace value is not the archive's SHA-256, which is <sha256>. Nothing was changed.` | `1` |
| `The restore directory could not be created. Nothing was changed.` | `1` |
| `The restore stopped while <step> (<error class>). Nothing was changed.` | `1` |
| `The restored instance did not start: <problem>. <remedy>. The previous data was put back; the restored files are in <path>.` | `1` |
| A swap that failed, or a restored instance that could not be undone: the message names `previous/`, `staging/` or `rejected/` and the kept restore directory | `4` |

The status `2` message about a missing instance key is fixed by [Restoring the key volume](Administration-Backups#restoring-the-key-volume).

## Subpages

| Page | Content |
|---|---|
| [Object storage failures](Troubleshooting-Backups-and-Restore-Object-Storage) | Backup syncer failures, object storage client reasons, connection test messages, restore from object storage |

## See also

- [Backups](Administration-Backups)
- [Restore](Administration-Backups-Restore)
- [Restore from the command line](Administration-Backups-Restore-Command-Line)
- [Encryption messages](Troubleshooting-Encryption)
- [Object storage failure reasons](Administration-Object-Storage#failure-reasons)
