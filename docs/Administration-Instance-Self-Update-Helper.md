The helper container that replaces dockmin during an [update](Administration-Instance-Self-Update): its settings, the steps it runs, the rollback, and the files in the update directory.

## Update helper

| Item | Value |
|---|---|
| Image | `<image>-updater` at the target tag, such as `ghcr.io/sphexi/dockmin-updater:1.2.0` for `ghcr.io/sphexi/dockmin:1.2.0`. Published with the same tags (`X.Y.Z` and `latest`) as the dockmin image, for `linux/amd64` and `linux/arm64` |
| Created from | The id of the pulled image, whose digest was shown on the review |
| Contents | A Python program that uses the standard library only. `pip` is removed |
| Name | `<name>-updater-<first 8 characters of the update id>`, where `<name>` is dockmin's container name |
| Labels | `dockmin.role=updater`, `dockmin.update.id=<update id>` |
| User | uid and gid 10001, with the supplementary groups of dockmin's own container, which give access to the Docker socket |
| Mounts | The Docker socket of dockmin's local environment at `/var/run/docker.sock`; the data volume or directory at `/data` |
| Network | None |
| Privileges | `no-new-privileges`, all capabilities dropped |
| Restart policy, `--rm` | None. The helper stays after it exits until dockmin removes it |
| Environment | `DOCKMIN_UPDATE_ID`, the update id |

## Sequence

The helper reads `update/<update id>/plan.json`, takes an exclusive lock in the update directory and runs these steps. Each step prints one line of the form `step=<name> status=<status>` to the helper's output.

| Step | Action | On failure |
|---|---|---|
| 1 | Check that the old container still has the planned name, that no container is named `<name>-previous`, and that the planned image is on the host with the planned id | Nothing is touched. Outcome `not_started` |
| 2 | Stop the old container, waiting up to its stop timeout | Rollback |
| 3 | Copy `dockmin.db`, `dockmin.db-wal` and `dockmin.db-shm`, as far as they exist, to `update/<update id>/db-before/` | Rollback |
| 4 | Rename the old container to `<name>-previous` | Rollback |
| 5 | Create the new container as `<name>` from the plan, and check that it uses the planned image id | Rollback |
| 6 | Start the new container | Rollback |
| 7 | Poll the new container every 2 s until it is `healthy`, for up to `DOCKMIN_UPDATE_HEALTH_TIMEOUT_SECONDS` | Rollback |
| 8 | Remove `<name>-previous`, without force and without its volumes. Write the result, outcome `succeeded` | A container that cannot be removed is reported and the outcome stays `succeeded` |

| Health | Result |
|---|---|
| The container reports `healthy` | Success |
| It reports `unhealthy` | Rollback, reason `unhealthy` |
| It exits, or restarts without a health check | Rollback, reason `exited` |
| The time passes without `healthy` | Rollback, reason `health_timeout` |
| The image has no health check | The container must be running when the time ends. The helper waits the whole time |

Rollback:

1. Read the last 200 log lines of the new container.
2. Stop the new container, then remove it with force.
3. Delete the live database files and copy `db-before/` back.
4. Rename `<name>-previous` back to `<name>`.
5. Start it.
6. Write the result, outcome `rolled_back`, with the reason and the log lines.

- A rollback step that fails does not stop the others. When the new container could not be removed, or the database could not be restored, the old container is not started, so two instances never run on one data directory and a half-restored database is never served. The outcome is `rollback_failed`.
- An exception at any step after the stop runs the rollback. So does a SIGTERM or SIGINT received during the sequence, reason `engine_error`.

| Reason | Outcome | Meaning |
|---|---|---|
| `unhealthy`, `health_timeout`, `exited` | `rolled_back`, `rollback_failed` | The new container's health |
| `create_failed`, `start_failed`, `copy_failed` | `rolled_back`, `rollback_failed` | The step that failed |
| `image_changed` | `rolled_back`, `rollback_failed`, `not_started` | The created container, or the image before the stop, was not the planned image |
| `engine_error` | `rolled_back`, `rollback_failed`, `not_started` | The Docker host returned an error |
| `previous_exists` | `not_started` | A container named `<name>-previous` exists |
| `plan_invalid` | `not_started` | The plan could not be read or does not validate |
| `locked` | `not_started` | Another update holds the lock |

Helper exit status: `0` for `succeeded`, `rolled_back` or `not_started`; `1` for `rollback_failed` or an unwritable result; `2` when the update id is missing or malformed, the update directory is missing, or a result already exists.

## Files

The update directory is `update/<update id>/` in the data directory, mode `0700`.

| File | Content | Removed |
|---|---|---|
| `plan.json` | The plan the helper reads: the old and new container, the health timeout and the database file names. Mode `0600` | When the outcome is recorded |
| `db-before/` | The copy of the database files | With the directory |
| `result.json` | The helper's result: outcome, reason, finish time, new container id and up to 200 log lines. Mode `0600` | With the directory |
| `recorded` | Marks that the outcome row exists | With the directory |

`update/.lock` is held by the helper while it runs. The plan holds the replacement's create body, which includes its environment variables, and is deleted as soon as the outcome is recorded.

## See also

- [Self-update](Administration-Instance-Self-Update)
- [Manual recovery](Administration-Instance#manual-recovery)
- [Configuration](Reference-Configuration#updating-dockmin)
