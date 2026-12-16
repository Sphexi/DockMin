One dockmin process per data directory, the order in which it starts and stops, and the checks that stop a start. The surrounding reference is [Deployment](Reference-Deployment).

## Single instance

One dockmin process runs against a data directory. A second process on the same directory refuses to start.

| Item | Value |
|---|---|
| Lock file | `/data/dockmin.lock` in the image (`<DOCKMIN_DATA_DIR>/dockmin.lock`) |
| Mechanism | An exclusive, non-blocking `flock` held from start until shutdown or process exit |
| Contents | Empty |
| Created with | Mode `0600`. A file with another mode is reset to `0600`. A symbolic link is not followed |
| Required of the file | A regular file, owned by the user dockmin runs as, with one hard link |
| Taken | Before the database is opened. Released last at shutdown |
| Taken by | `python -m app restore`, which exits `3` while another process holds the lock ([Restore from the command line](Administration-Backups-Restore-Command-Line)) |
| Not taken by | `python -m app clear-lockout` ([Teams and users](Usage-Teams-and-Users#sign-in-lock)) |

| Situation | Result |
|---|---|
| Another process holds the lock | The new process exits with status `3`. Logged as `instance_already_running` with the path, then `startup_check_failed` (check `data_directory`). The running process is unaffected |
| The path is a symbolic link, is not a regular file, or cannot be opened | The process does not start (status `3`). Logged as `instance_lock_failed` with the path and errno, then `startup_check_failed` |
| The file has more than one hard link, or another user owns it | The process does not start (status `3`). Logged as `instance_lock_unsafe` with the path, then `startup_check_failed` |
| The data directory is writable by its group or by others | The process starts. Logged as `data_dir_writable_by_others` at warning level, with the path |
| The platform has no `fcntl` | The process starts without the lock. Logged as `instance_lock_unavailable`. The image runs on Linux and is not affected |

- Do not mount one data volume into two dockmin containers.
- The lock is released when the process exits, however it exits. A stale `dockmin.lock` file left on disk does not block a start.

To clear the `data_dir_writable_by_others` warning for a data directory on the host:

1. Remove the write permission of the group and of others:

   ```bash
   chmod go-w <data-directory>
   ```

2. Restart the container.

   Result: the log no longer holds `data_dir_writable_by_others` after the next start. When it still does, check the mode with `stat -c %a <data-directory>`: the last two digits must not include `2`, `3`, `6` or `7`.

## Startup and shutdown order

| Start | Step |
|---|---|
| 0a | The launcher loads the settings (exit `2` on failure) and configures logging |
| 0b | With a self-signed certificate: the data directory is checked and the pair in `server-tls/` is created or reused (exit `3` on failure) |
| 0c | The TLS files are loaded (exit `3` on failure) and the application is built |
| 1 | Data directory check, then the instance lock. Then the warnings `data_directory_not_mounted` (generated key, data directory not a mount point), `rate_limit_not_enforced` and `cookie_secure_disabled`, when they apply |
| 2 | Leftovers of a restore are swept: `backup-work/` is deleted, and each `restore/<restore-id>/` without `previous/` or `rejected/` is deleted |
| 3 | The address policy is set. The SQLite temporary directory is created. The database is opened and migrated |
| 4a | The Docker connection work directory is prepared |
| 4b | The master keys are resolved: read from the variable or the file, or, with a generated key, read from the key directory or created there for a new database ([Key directory](Administration-Encryption#key-directory)) |
| 4c | Encryption key check. The password hasher is prepared. With no administrator, the one-time setup value is written to the log |
| 5a | Compose work directory and `stacks/` are prepared, and the Compose and buildx binaries are located. Stack directories with no stack are removed |
| 5b | Docker Engine access, then the Compose version is read, then registries |
| 5c | The container dockmin runs in is identified ([Instance](Administration-Instance)). Updates that finished while dockmin was stopped are recorded |
| 5d | The containers of every [recreate left open](Usage-Containers-Recreate-and-Duplicate#interrupted-recreates) are locked, then settled in the background. Also while a restore holds automation paused |
| 6 | `development_checks_enabled` when set. Scheduler: subsystems registered, the snapshot refresher's job created or updated, recent user actions reloaded, runs left in progress recorded `interrupted`, due jobs served, loop started |

`application_started` is logged when step 6 has finished. The way down is under [Shutdown order](#shutdown-order).

## Shutdown order

| Shutdown | Step |
|---|---|
| 0a | With two listeners, the primary listener closes its listening sockets and accepts no new connection. Connections it already holds stay open |
| 0b | The secondary listener stops: the plain listener when TLS is on and `DOCKMIN_HTTP_MODE` is `serve` or `redirect`. Open connections are given 10 s |
| 0c | The primary listener drains: the HTTPS listener when TLS is on, else the plain listener. Open connections are given 10 s. It owns the application lifespan, so steps 1 to 6 follow its stop |
| 1 | A running encryption check or re-encryption is stopped. A restore in progress is stopped and ended with reason `shutdown` ([Ending a restore](Administration-Backups-Restore#ending-a-restore)) |
| 2a | New runs, jobs, creates and recreates are refused. An image pull of a create or recreate is stopped |
| 2b | The update dispatcher, the health event watchers, the container identification watch and the notification poker are stopped |
| 2c | Scheduler runs, image jobs and stack jobs are cancelled together. Every running run is recorded `interrupted`, reason `shutdown`. Each group waits up to 10 s |
| 2d | Work that must not be cut short is waited for, up to the [time allowed](#time-allowed-for-a-stop): creates, recreates, stack jobs and runs still ending, and the current batch of a [deletion](Usage-Environments#long-activity-history) |
| 2e | What is still open is written down: an open create as `container_created`. A recreate has been recorded since before its first change |
| 3 | Compose |
| 4 | Registries, Docker Engine access |
| 5 | Database |
| 6 | Instance lock. `application_stopped` is logged afterwards |

- A request on the plain listener finishes or is cancelled before the primary listener is told to stop.
- The secondary listener runs no application lifespan. `DOCKMIN_HTTP_MODE` `off`, and a deployment with TLS off, have no secondary listener.
- The order is the same when a listener ends by itself: the secondary stops first, then the primary.
- Steps 0c to 6 run even when stopping the secondary listener failed. The original error is still raised after they have run.
- A second `SIGTERM` or `SIGINT` ends the waits of steps 2c and 2d at once. The steps after them run. A process that has not ended 15 s later ends itself, logged as `shutdown_forced`, with exit status `1`.
- A second `SIGINT` sets both listeners to exit at once. A primary listener forced out before its lifespan shutdown starts does not run steps 1 to 6: the database is not closed in order and the scheduler does not record its runs. Those runs are recorded `interrupted` at the next start.
- A step that fails is logged as `shutdown_step_failed` with `step` and `error`. The steps after it still run. A step of 2b that takes longer than 10 s is given up and logged as `shutdown_step_timed_out`. Steps 3 and 4 share 10 s, and step 5 has 5 s. During a restore the database has no such limit.
- Closing the database rolls back and closes every transaction still open, so a start inside the same process finds it free. Logged as `database_sessions_abandoned`.
- A run not recorded before the database closes, or lost to a crash, is recorded `interrupted` with reason `process_stopped` at the next start ([Jobs](Administration-Jobs)).
- A stack operation still running at the end of the wait is not recorded. It is named in the log line `shutdown_work_abandoned`.
- The order is the same when a restore stops and starts the runtime inside the process.

## Time allowed for a stop

| Stop timeout of the container | Wait for work in progress (from step 2a) |
|---|---|
| 150 s, as in the shipped `compose.yaml` | 115 s |
| 45 s | 10 s |
| Not set, unlimited, or not readable | 10 s |
| Any other | The timeout less 35 s, at least 10 s and at most 600 s |

- The 35 s cover both listeners (20 s) and closing connections and the database (15 s).
- dockmin reads the timeout of its own container at the start, through an environment that reaches its host.
- Docker kills a container 10 s after the stop when no timeout is set. Set `stop_grace_period: 150s` or `--stop-timeout 150` so that a recreate can be put back first.
- A recreate that is cut off is [settled at the next start](Usage-Containers-Recreate-and-Duplicate#interrupted-recreates).

## Startup self-check

A failed precondition is one log line, `startup_check_failed`, and no traceback. Fields:

| Field | Value |
|---|---|
| `check` | `encryption_key`, `database`, `data_directory`, `compose_cli`, `buildx`, `tls_material` or `jwt_settings` |
| `problem` | What is wrong |
| `remedy` | What to change |
| `fatal` | `true` when the process does not start |
| `during` | `startup`, or `restore` when a restore restarts the runtime |

The line is logged at error level when fatal and at warning level otherwise. A check that fails while a restore restarts the runtime is logged with `fatal: false`, and the process keeps running ([After a restore](Administration-Backups-Restore#after-a-restore)). A start that fails a check also logs uvicorn's `Application startup failed. Exiting.` Any other startup exception keeps its traceback.

| Check | Fails when | Exit |
|---|---|---|
| `database` | The schema is newer than this build. `problem`: `The database schema check failed: This database was written by a newer dockmin (schema N; this build supports M). Run that version or restore a backup.` The database is not modified | `3` |
| `database` | The schema ledger has a gap, an applied migration file is missing or has another name, or a migration file name does not match `NNNN_name.sql` | `3` |
| `database` | The database cannot be opened, is damaged, cannot be created or read, or cannot be read while the encryption key is checked | `3` |
| `data_directory` | The directory is missing, is not a directory, is a symbolic link, or is not writable by the process user | `3` |
| `data_directory` | Another process holds the instance lock, or the lock file is unusable | `3` |
| `data_directory` | `SQLITE_TMPDIR` cannot be created, or the Docker connection work directory, the Compose work directory or `stacks/` cannot be prepared | `3` |
| `compose_cli` | `DOCKMIN_COMPOSE_BINARY` fails the [binary requirements](Reference-Deployment#compose-binary-location) | `3` |
| `compose_cli` | No binary found, the version cannot be read, or the version is below v2.32.0. Not fatal: the process starts and every Compose operation is refused | — |
| `buildx` | No trusted buildx binary found ([Buildx binary](Reference-Deployment#buildx-binary)). Not fatal: the process starts, and a deploy that would build an image is refused (`buildx_unavailable`) | — |
| `tls_material` | A TLS file is unreadable, holds no PEM certificate, is not an unencrypted PEM key, or the key does not match the first certificate | `3` |
| `tls_material` | Only one of the two TLS variables is set | `2` |
| `tls_material` | The self-signed pair cannot be stored: `server-tls` is a symbolic link or not a directory, or the directory or its files cannot be created or written | `3` |
| `jwt_settings` | An access platform setting is set without `DOCKMIN_JWT_HEADER`; the header is set without an issuer, an audience or exactly one key source; a value is malformed; the key file is unreadable, empty or holds no usable key ([Configuration](Reference-Configuration#access-platform)) | `2` |

The `remedy` field of each line names the change to make. The `problem` and `remedy` texts, with causes and actions for each check: [Startup troubleshooting](Troubleshooting-Startup).

A configuration error that is none of these is logged as `configuration_invalid` with `problem`, and exits `2`. That includes `DOCKMIN_HTTPS_PORT` equal to `DOCKMIN_PORT`, `DOCKMIN_HTTP_MODE` set to `redirect` or `off` with TLS off, and a `DOCKMIN_TLS_SELF_SIGNED` value that is not a boolean.

## Encryption key checks

The `encryption_key` check fails in these cases ([Encryption](Administration-Encryption)):

| Fails when | Exit |
|---|---|
| Both `DOCKMIN_SECRET_KEY` and `DOCKMIN_SECRET_KEY_FILE` are set; the value is not base64 of 32 bytes; the file named by `DOCKMIN_SECRET_KEY_FILE` is unreadable | `2` |
| Both `DOCKMIN_PREVIOUS_SECRET_KEY` and `DOCKMIN_PREVIOUS_SECRET_KEY_FILE` are set; the previous value is not base64 of 32 bytes; the file named by `DOCKMIN_PREVIOUS_SECRET_KEY_FILE` is unreadable; the previous key equals a supplied current key | `2` |
| Neither variable is set and `DOCKMIN_SECRET_KEY_DIR` is relative, or equals, contains or lies inside `DOCKMIN_DATA_DIR` | `2` |
| The configured key does not open the database | `3` |
| Neither variable is set, `secret.key` does not exist, and the database holds encrypted data or a `crypto.*` setting row, data kept by an earlier restore exists under `restore/`, or a previous-key variable is set. No key is generated | `3` |
| Neither variable is set, `secret.key` does not exist, and the key directory fails a requirement (list below). No key is generated | `3` |
| `secret.key` exists and is a symbolic link, is not a regular file, cannot be read, or does not hold base64 of 32 bytes. The file is not replaced | `3` |
| With a generated key, the previous key equals the key in `secret.key` | `3` |

The key directory fails when it is missing, is not a directory, is a symbolic link, is the data directory or inside it, is not a mount point, is a `tmpfs` or `ramfs` mount, is not owned by the process user, is writable by its group or others, or is not writable.

## See also

- [Deployment](Reference-Deployment)
- [Startup troubleshooting](Troubleshooting-Startup)
- [Encryption](Administration-Encryption)
- [Instance](Administration-Instance)
- [Backups](Administration-Backups)
