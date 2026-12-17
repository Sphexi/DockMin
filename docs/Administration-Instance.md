`Administration > Instance` shows the dockmin process and the container it runs in, restarts that container, and replaces it from a newer image.

![Instance page](images/Administration-Instance-1.webp)

## Instance page

Administrators only. Every other role is refused on every instance page.

| Section | Content |
|---|---|
| Process | `Started`, `Run identifier` |
| Container | `Name`, `ID` (64 hexadecimal digits), `Found through`. With no container: `dockmin could not identify a container of its own.` and `Nothing is protected and dockmin cannot restart itself. This is expected when dockmin does not run in a container.` |
| Environments that report this container | `Environment` (a link), `Connection` (`Local socket` or `TLS`), `Container name`, `Restart` (`Used for restart` or `Not used`). With no row: `No environment reports this container.` followed by the protection note |
| Incomplete notice | `Some environments could not be read, so the protection of volumes, Compose projects and Swarm services may be incomplete there. dockmin keeps trying.` and the names of those environments |
| Update dockmin | `Image`, `Digest`, `Version`; then the reason no update is offered, or the credential picker and `Check for updates`; then `Latest update` ([Self-update](Administration-Instance-Self-Update)) |
| Restart dockmin | The button `Restart dockmin`, or the reason a restart is refused ([Restart dockmin](#restart-dockmin)) |

- The run identifier is 16 hexadecimal digits chosen when the process starts. It changes only when the process starts again. A restore does not change it.
- `Found through` reads `Mounts of /etc/hostname, /etc/hosts and /etc/resolv.conf` or `Control group path`.
- The container is listed with every other container but cannot be stopped, restarted, killed, paused, removed or recreated from dockmin. The same applies to its volumes, its Compose project and its Swarm service.
- With no environment row, the full notice reads: `No environment reports this container. Its id is protected on every environment; its volumes, Compose project and Swarm service are not.`
- Opening the page writes no activity row.

## How the container is identified

| Step | Behaviour |
|---|---|
| 1. Read `/proc` | `/proc/self/mountinfo` first: the container id that the mounts of `/etc/hostname`, `/etc/hosts` and `/etc/resolv.conf` agree on. Failing that, `/proc/self/cgroup`: the single 64-digit id its paths name |
| 2. No id | The process is not containerised. Nothing is protected and dockmin cannot restart itself |
| 3. Ask every environment | Each environment is asked about that id. An environment is a home of dockmin when its Engine reports a container with exactly that id and the container's host name is the process's host name |
| 4. Swarm environments | A Swarm environment whose Engine does not hold the container is asked for its running tasks. The task with exactly that container id supplies the Swarm service and node ([Task search](#task-search)) |
| 5. Record | For each home: the container's name, the named volumes it mounts, its Compose project, its Swarm service, its Swarm node and the host paths it mounts |

| When | Look |
|---|---|
| Start | Before the scheduler starts. Logged as `self_identity_resolved` with `source`, `verified_environments`, `restartable` and `unreadable_environments` |
| An environment is created, deleted or tested | A new look is requested |
| An environment's connection is changed | What was read of it is dropped at once, and a new look is requested |
| A status refresh finds that a host became, or is no longer, a Swarm manager | A new look is requested |
| A status refresh finds that a host answers again, and it has not been read | A new look is requested, at most once a minute for each environment |

- An environment that cannot be read while looking keeps its earlier result when there was one. With none, it is listed on the Instance page, and dockmin looks again after 5 s, doubling the wait up to 5 minutes, until every environment has answered.
- An environment never read at its present address counts every Swarm service, Swarm stack and node there as protected ([Unknown service](Usage-Swarm-Services#while-dockmins-own-service-is-unknown)), and the mounts of dockmin's container there as unknown. The protection of volumes and Compose projects may be incomplete. The protection of the container's id is not.
- A Swarm manager read once stays known while it does not answer at the same address, or while the environments cannot be listed. The mounts count as unknown until it answers.
- A Swarm environment whose manager does not answer for its tasks counts as not read, unless the local Docker socket says the container is no Swarm task.
- The restart is sent through the first home reached over the local Docker socket. A home over TLS is never used.

What is protected: [Containers](Usage-Containers#dockmins-own-container), [Volumes](Usage-Volumes#dockmins-volumes), [Stacks](Usage-Stacks), [Swarm](Usage-Swarm), [Security](Reference-Security#dockmins-own-container).

### Task search

| Case | Asked |
|---|---|
| Every look | The running tasks in one list. When it exceeds 16 MiB or takes over 20 s, one list for each node. When a node's list does, one for each service on that node |
| The search failed, and the local Docker socket says the container is no Swarm task | Nothing more. No manager runs it |
| The search failed, and the local Docker socket names the container's task | That one task. Unless it reports exactly this container, the search is repeated |

- Only an environment on the local Docker socket that reports dockmin's container is believed about its task. What a host over TLS says about it changes nothing for another manager. With no local socket environment, the search alone answers.
- The look at start takes at most 8 s for each environment. A search it cuts short is repeated in the background with up to 5 minutes. A requested look interrupts it.
- A task that is assigned, starting or running and has reported no container leaves the environment not read. Only such tasks of the first complete search count, for 120 s: dockmin's container already runs, so its task is among them and reports soon. A look the manager did not answer starts the 120 s again.
- When the 120 s end with such a task still unreported, the environment counts as read. dockmin looks again every 5 minutes, at most 5 times, until no such task is left or dockmin's own is found.

## Restart dockmin

| Item | Value |
|---|---|
| Needs | The container identified, and one environment reached over the local Docker socket that reports it. That environment sends the restart; the table on the page marks it `Used for restart` |
| Refused | The page shows the message in place of the button. The messages: [Restart did not happen](Troubleshooting-Startup#restart-did-not-happen) |
| Confirmation | Names the container and its short id. It changes nothing |
| Stale page | A restart confirmed from a page shown before dockmin started again is refused: `dockmin has restarted since this page was shown. Review the instance again.` Reloading the restarting page restarts nothing |
| Recorded first | `instance_restart_requested` is written before anything is sent. When it cannot be written, nothing is sent |
| Effect | The container stops and starts again. dockmin is unavailable meanwhile. Signed-in sessions are kept. Image transfers, stack operations and other work in progress are interrupted, and runs left in progress are recorded `interrupted` at the next start |
| Stop grace period | The container's configured stop timeout, 45 s when it sets none |
| Engine failure after the response | Not shown to the browser. Logged as `instance_restart_failed`. A connection that drops while dockmin stops is logged as `instance_restart_sent`; an unknown outcome as `instance_restart_unconfirmed` |

A restart is refused while a restore or a re-encryption holds the instance offline, while an update is in progress, and while an earlier update has left files in the data directory ([Manual recovery](#manual-recovery)).

### Restart the container

1. Open `Administration > Instance` and choose `Restart dockmin` in the section `Restart dockmin`.

   Result: the page `Restart dockmin` opens, headed `Restart <container name>?`, with the container name and short id.

   If the section shows a message instead of the button, see [Restart did not happen](Troubleshooting-Startup#restart-did-not-happen).

2. Choose `Restart dockmin`.

   Result: the page `Restarting dockmin` opens: `The container <name> is being restarted.`

3. Wait. When dockmin is back, the page reads `dockmin is running again.`

   If the stop timeout plus 60 s pass first, the page reads `dockmin did not restart within {N} seconds. Check the log of the container on the Docker host.` ([Restart did not happen](Troubleshooting-Startup#restart-did-not-happen)).

## Manual recovery

The containers of an update:

| Container | Name |
|---|---|
| The old dockmin | `<name>`, then `<name>-previous` after the rename step of the [sequence](Administration-Instance-Self-Update-Helper#sequence) |
| The new dockmin | `<name>` |
| The helper | `<name>-updater-<first 8 characters of the update id>` |

`<name>` is the name of dockmin's container, such as `dockmin`.

1. Read what happened:

   ```bash
   docker ps -a --filter name=<name>
   docker logs <name>-updater-<first-8-characters-of-update-id>
   ```

   Result: the list shows which containers exist and their state. The helper's log has one `step=` line for each step it ran.

2. If dockmin does not return and the helper has stopped without a result, start the old container. Two containers must not run on one data volume, so stop and remove a replacement named `<name>` first:

   ```bash
   docker rm -f <name>
   docker start <name>-previous
   ```

   Result: each command prints the name. dockmin answers on its port again.

3. If no `<name>-previous` exists, the old container was not renamed yet and still has the name `<name>`:

   ```bash
   docker start <name>
   ```

| Situation | Action |
|---|---|
| The database is refused: `This database was written by a newer dockmin` | The replacement started and migrated the database. Restore the backup taken before the update ([Restore](Administration-Backups-Restore)), or the copy in `update/<update id>/db-before/` of the data volume ([Database](Troubleshooting-Startup#database)) |
| `rollback_failed` | The previous container was not started. Start it as above, once the data volume holds the database as it was before the update. The helper and the update directory stay |
| `helper_lost` | The helper stopped without a result, so what it did is not known. The helper and the update directory stay ([After a lost helper](#after-a-lost-helper)) |
| `result_unreadable` | The helper's `result.json` could not be read, so what the helper did is not known. The helper and the update directory stay. Follow [After a lost helper](#after-a-lost-helper) |
| An update directory is left | While any directory exists under `update/` in the data volume, updates, restarts, restores and re-encryption are refused. Remove the directory after reading it |
| `<name>-previous` could not be removed after an update | Remove it with `docker rm <name>-previous` when it is no longer needed |

To clear a left update directory (`rollback_failed`, `helper_lost` and `result_unreadable` keep `update/<update id>/` with the database copy in `db-before/`):

1. Inspect the containers and the helper's output, as above.
2. If the database needs the pre-update copy, stop dockmin. Copy the files in `update/<update id>/db-before/` over `dockmin.db`, `dockmin.db-wal` and `dockmin.db-shm` in the data directory. Delete live files the copy lacks.
3. Start the container you want to keep.
4. Remove `update/<update id>/` from the data volume. Leave `update/.lock`.

   Result: updates, restarts, restores and re-encryption are accepted again. The next start of dockmin removes the exited helper whose directory is gone.

### After a lost helper

`Latest update` reads `Result unknown`, for the reasons `helper_lost` and `result_unreadable`.

| `docker ps -a` lists | Action |
|---|---|
| `<name>` running, no `<name>-previous` | Keep it. Do not restore the copy: it may be incomplete |
| `<name>` running and `<name>-previous` stopped | Keep `<name>`, or go back: stop and remove `<name>`, restore the copy (step 2 above), then `docker start <name>-previous` |
| `<name>` stopped, no `<name>-previous` | `docker start <name>`. Do not restore the copy |
| `<name>-previous` stopped, no `<name>` | Restore the copy, then `docker start <name>-previous` |

Then remove the update directory. With the default data directory:

```bash
docker exec <name> rm -r /data/update/<update-id>
```

Result: updates, restarts, restores and re-encryption are accepted again. The Instance page shows this command with the path in use until the directory is gone.

- The update directory of a succeeded, rolled back or otherwise abandoned update is removed by dockmin. It is left otherwise only when its helper could not be removed.
- The Instance page repeats these names and, for `rollback_failed`, `helper_lost` and `result_unreadable`, `docker start <name>-previous` and the path `update/<update id>/db-before`.

## Failure states

| Symptom | Cause | Action |
|---|---|---|
| The page is refused | The user is not an administrator | Sign in as an administrator |
| `dockmin could not identify a container of its own` | dockmin does not run in a container | [Container not identified](Troubleshooting-Startup#container-not-identified) |
| `Some environments could not be read` | An environment did not answer the search for dockmin's container | [Environments that could not be read](Troubleshooting-Environments#environments-that-could-not-be-read) |
| The restart did not happen | A refusal, or the Engine failed after the response | [Restart did not happen](Troubleshooting-Startup#restart-did-not-happen) |
| The check is refused with `You have update checks running. Wait for them to finish.` | Two checks of the user are running | Wait for them to end |
| The review or the request fails with `The new image could not be read` | The registry could not be read | Check again, with another credential set if the registry refused the first |
| `dockmin changed since you reviewed it.` or `The registry's image changed since you reviewed it.` | dockmin restarted, its container changed, or the registry's digest moved after the review | Review again |
| `The update could not be recorded, so it was not started. Try again.` | The activity row or the update directory could not be written | Retry |
| `Latest update` reads `Not started` | The update was abandoned or refused by the helper | Read the reason. dockmin was not changed |
| `Latest update` reads `Rolled back` | The new container failed | Read the reason and the log lines. The previous container runs again |
| `Latest update` reads `Result unknown` | The helper stopped before it reported a result, or its result could not be read | [After a lost helper](#after-a-lost-helper) |
| `Latest update` reads `Rollback failed`, or the updating page reports the update has not finished | The previous container could not be restored, or the helper has not reported within the give-up time | [Manual recovery](Administration-Instance#manual-recovery) |

## Related settings

| Variable | Use |
|---|---|
| `DOCKMIN_UPDATE_HEALTH_TIMEOUT_SECONDS` | Seconds the replacement may take to become healthy. Default 180 seconds, range 30 to 1800 ([Configuration](Reference-Configuration#updating-dockmin)) |
| `DOCKMIN_PERMITTED_INTERNAL_NETWORKS` | Permits a registry on an internal network ([Configuration](Reference-Configuration#listeners-and-network)) |
| `DOCKMIN_DATA_DIR` | Holds `update/`, the database copy and the plan |

## Subpages

- [Self-update](Administration-Instance-Self-Update): check, review, request and outcomes of an update of a `docker run` instance

## See also

- [Certificate](Administration-Certificate)
- [Deployment](Reference-Deployment)
- [Startup troubleshooting](Troubleshooting-Startup)
- [Backups](Administration-Backups)
- [Encryption re-key](Administration-Encryption-Re-key#offline-gate)
