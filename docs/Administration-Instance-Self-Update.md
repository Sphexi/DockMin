An administrator updates a dockmin started with `docker run` from the Instance page. The page replaces dockmin's own container through a helper container, checks that the new container is healthy, and goes back to the old one when it is not.

## Update dockmin

| Deployment | How to update |
|---|---|
| Container started with `docker run` ([Quick start](Getting-Started-Quick-Start#start-dockmin)) | The Instance page (this page), or [Upgrade a docker run installation](Getting-Started-Upgrading-and-Removing#upgrade-a-docker-run-installation) |
| Docker Compose | `docker compose pull`, then `docker compose up -d` ([Upgrade a Compose installation](Getting-Started-Upgrading-and-Removing#upgrade-a-compose-installation)). The Instance page shows these two commands and offers no update |
| Swarm service | Update the service. The Instance page offers no update |
| Image built on the host | Build the new image and run it. The Instance page offers no update |

| Item | Value |
|---|---|
| Who | Administrators |
| Where | `Administration > Instance`, section `Update dockmin` ([Instance](Administration-Instance)) |
| Registry contact | None until `Check for updates` is pressed. Opening the Instance page reads the container and its image from the Docker host and contacts no registry. `Review update` and `Update dockmin` read the registry again |
| Automatic updates | None. dockmin never checks or updates by itself |
| Setting | `DOCKMIN_UPDATE_HEALTH_TIMEOUT_SECONDS` ([Configuration](Reference-Configuration#updating-dockmin)) |

1. Open `Administration > Instance`. In the section `Update dockmin`, read `Image`, `Digest` and `Version`.

   Result: the section shows a credential picker and `Check for updates`. A message in place of the button means no update is offered ([When no update is offered](#when-no-update-is-offered)).

2. Choose the credential set in the picker and select `Check for updates`.

   Result: the page `Check for updates` lists `Running now` (image, digest, version, registry) and `Update to` with up to 10 targets. When it lists none, it reads `No update is available. dockmin runs the current image of its tag, and the registry lists no newer release.`

   ![Check for updates page with no update available](images/Administration-Instance-2.webp)

3. Choose a target and select `Review update`.

   Result: the page `Update dockmin` names the container, the current and new image and digest, the update helper and its digest, the outage and the rollback ([Review](#review)).

4. Select `Update dockmin`.

   Result: the page `Updating dockmin` opens with `Availability` and `Progress`. The progress list moves through `Pull the new image`, `Pull the update helper`, `Prepare the replacement`, `Start the update helper` and `Replace the container`.

5. Wait until the page reads `dockmin is running again. The result of the update is under Progress.`, then open `Administration > Instance`.

   Result: `Latest update` shows the badge `Updated` and `dockmin was updated.` Any other badge: [Outcomes](#outcomes) and [Manual recovery](Administration-Instance#manual-recovery).

## When no update is offered

The Instance page shows the message and no button. The checks run again at the check, the review and the request.

| Message | Cause |
|---|---|
| `dockmin could not identify a container of its own, so it cannot update itself.` | dockmin does not run in a container |
| `Some environments could not be read, so dockmin cannot yet be sure which container it runs in. Try again shortly.` | The search for dockmin's container is not finished ([How the container is identified](Administration-Instance#how-the-container-is-identified)) |
| `dockmin runs in a Compose project, which owns its container. Update it with the Compose commands below, run in the project's directory.` | The container carries a Compose project label. `docker compose pull` and `docker compose up -d` are shown |
| `dockmin runs as a Swarm service task, which cannot be replaced from here. Update the service instead.` | The container is a Swarm task |
| `dockmin could not confirm its container through an environment on the local Docker socket, so it cannot update itself.` | No environment reached over the local socket reports the container |
| `A restore is in progress. Updating is unavailable until it finishes.` | A [restore](Administration-Backups-Restore) is running |
| `Stored secrets are being re-encrypted. Updating is unavailable until it finishes.` | A re-encryption holds the offline gate ([Re-key](Administration-Encryption-Re-key#offline-gate)) |
| `An update is in progress, or an earlier one left files in the data directory. Updating is unavailable until they are gone.` | An update is running in this process, or the update directory holds a subdirectory ([Manual recovery](Administration-Instance#manual-recovery)) |
| `dockmin's container is no longer on the host that was used to find it.` | The container is gone |
| `dockmin's container could not be read from the host.` | The container or its image could not be read |
| `The image dockmin runs from does not name a registry repository, so there is nothing to update from.` | The container was created from an image id or a reference without a repository |
| `The image dockmin runs from carries no registry digest, as with an image built on this host, so it cannot be compared with a registry.` | The image has no repository digest for its repository |
| `dockmin's container does not mount the Docker socket its local environment uses, which the update helper needs.` | No bind mount of the socket path at the same path in the container |
| `dockmin's data directory is not on a volume or a bind mount, so its database cannot be carried over.` | The data directory is not a writable volume or bind mount |
| `A container named {name}-previous already exists. Remove it to allow an update.` | A container left by an earlier update, or any container with that name |
| `That registry credential set is not available here.` | The credential picker could not be built for the registry |

A container that cannot be recreated shows the text of its blocker instead: `This container has more label data than can be preserved.`, `This container is managed by a Swarm service.`, `This container is removed when it stops, so there is nothing to roll back to.`, `This container was created from an image id, which cannot be pulled.`, `This container's name is 64 hexadecimal digits, which Docker reads as an id.` ([Blockers](Usage-Containers-Recreate-and-Duplicate#blockers)).

## Check

`Check for updates` uses the registry credential set chosen in the picker beside it ([Credential bindings](Usage-Images-Credential-Bindings#bindings)). The administrator picks the target afterwards.

| Item | Behaviour |
|---|---|
| Credential set | The picker preselects the set the image is bound to, else the default set for the registry, else `Anonymous (no credentials)`. Choosing a different option changes the binding for every user of the image |
| Registry | The registry of dockmin's own image reference |
| Credentials | A credential set the administrator may use at that address, or none. With none, the check is anonymous and needs no registry entry. A registry that refuses it shows the failure of the check |
| Same tag | When the digest of the running tag differs from the digest of the running image, the tag is offered as `The running tag at a new digest` |
| Pinned reference | A reference that names a digest is not compared: `The image is pinned to a digest, so only newer release tags are offered.` |
| Tags offered | Tags of the form `X.Y.Z` (decimal numbers, no leading zeros) newer than the running version, as `A newer release`. The newest 10, newest first. When the running version is not a release number, every such tag counts |
| Incomplete tag list | A list the check cannot read in full is reported as unreadable (`Newer tags could not be listed:`). A partial list is never shown |
| Tag list cap | 200 tags for each page, at most 10 pages, each page at most 256 KiB. A list past the cap is unreadable ([Update checks](Reference-Limits-Images-and-Registries#update-checks)) |
| Paging | Paging follows the registry's `Link` header on the same host only. A link to another host, a changed path or an address already requested is unreadable ([Address policy](Reference-Security#address-policy)) |
| Registry requests | Manifest `HEAD` requests and tag-list `GET` requests only |

| Result | Page shows |
|---|---|
| Same tag unchanged | `The running tag still points at the digest dockmin runs from.` |
| Same tag moved | `The running tag now points at a different digest:` and the digest |
| Same tag unreadable | `The running tag could not be read:` and the reason |
| Tag list unreadable | `Newer tags could not be listed:` and the reason |
| Nothing to offer | `No update is available. dockmin runs the current image of its tag, and the registry lists no newer release.` |
| A read failed | `The registry could not be read in full, so no target is offered.` and a form `Check again` to check with another credential set |

- Without a choice in the picker the check is refused: `Choose which credential set to check with.`
- A check that cannot start shows the message of [When no update is offered](#when-no-update-is-offered).
- Two checks per user run at once. Another is refused: `You have update checks running. Wait for them to finish.`
- The address policy applies to the registry ([Address policy](Reference-Security#address-policy)).

## Review

`Review update` reads the registry again and shows:

| Item | Content |
|---|---|
| Container | Its name and short id |
| Current image and digest | The reference and digest dockmin runs from |
| New image and digest | `<repository>:<tag>` and the digest the registry holds for it |
| Registry | The registry address |
| Update helper and its digest | `<repository>-updater:<tag>` and its digest |
| Outage | dockmin is unavailable from the moment the container stops until the new one is healthy. Stopping takes up to the container's stop timeout (45 s when it sets none). The new container has up to `DOCKMIN_UPDATE_HEALTH_TIMEOUT_SECONDS` to become healthy |
| Database copy | The database files are copied inside the data directory after the container stops and before the replacement is created |
| Automatic rollback | If the new container exits, cannot be created, or is not healthy in time, it is removed, the database copy is restored and the previous container is started again. Anything written to the database since the copy is lost |
| What happens | Five numbered items, as in [Sequence](#sequence) |
| Recovery | The names of the containers if the helper stops partway ([Manual recovery](Administration-Instance#manual-recovery)) |

- The five items: the update is recorded; the images are pulled; the helper stops the container and copies the database; the helper renames, creates and starts; the previous container is removed when the new one is healthy, otherwise the rollback runs.
- The tag must be the running tag or a release newer than the running version, else `Choose one of the offered tags.`
- A registry read that fails shows `The new image could not be read: <reason>` or `The update helper image could not be read: <reason>`.

## Request

`Update dockmin` posts the review. The request is refused, and nothing changes, when any of these fails:

| Check | Refusal |
|---|---|
| The update is confirmed | `Confirm the update to continue.` |
| A credential choice is posted | `Choose which credential set to check with.` |
| Every row of [When no update is offered](#when-no-update-is-offered) | Its message |
| The run identifier, container id and current digest equal the reviewed ones | `dockmin changed since you reviewed it. Review the update again.` |
| The tag is the running tag or a newer release | `Choose one of the offered tags.` |
| The digests of the image and of the helper equal the reviewed ones | `The registry's image changed since you reviewed it. Check again.` |
| The request row can be written, and the update directory created | `The update could not be recorded, so it was not started. Try again.` |

After the checks:

1. The update directory `update/<update id>/` is created in the data directory, and the update is claimed. A second request is refused from here on. An update id is 32 random hexadecimal digits.
2. `instance_update_requested` is written. Nothing is pulled or replaced before this row exists.
3. The updating page opens. dockmin keeps serving while the images are pulled.
4. The new image is pulled through the chosen credential set. The pulled digest must equal the reviewed digest, else the update is abandoned.
5. The update helper image is pulled the same way and checked against its reviewed digest.
6. The container is read again and the refusals are applied again. The replacement keeps the same volumes, networks, ports, environment, mounts, restart policy and labels, with the image `<repository>:<tag>`.
7. The plan is written, and the helper is created and started.

A failure before step 7 completes leaves dockmin running and unchanged. It records `instance_update_abandoned` with the reason `pull_failed`, `digest_changed`, `plan_failed` or `helper_failed`, and removes the update directory. Each pull records `image_pulled` and the image binding, like any pull ([Pull](Usage-Images#pull)).

| Updating page | Behaviour |
|---|---|
| Availability | Says dockmin stays available while the images are pulled, and unavailable from the moment the helper stops the container until the new one is healthy (stop and health times shown). Full text below the table |
| Back | `dockmin is running again. The result of the update is under Progress.` |
| Progress | The steps below. After a failure before the helper takes over: the badge `Not started` and the reason. After a lost helper: the badge `Helper stopped` and the recovery text |
| Steps | `Pull the new image`, `Pull the update helper`, `Prepare the replacement`, `Start the update helper`, `Replace the container` |
| Not started | The reason ends `dockmin was not changed.` |
| Give up | The health timeout plus the container's stop timeout plus 600 s after the helper took over. The page then shows the names of the containers to start by hand |
| Unknown update | `No status is available for this update. The Instance page shows the latest result.` |

The availability text reads: `dockmin stays available while the images are pulled. From the moment the update helper stops the container until the new one is healthy, it is unavailable: stopping takes up to N seconds and the new container has up to M seconds to become healthy.`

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

## Outage

| Period | dockmin |
|---|---|
| Pulling the images, preparing the replacement | Available |
| From the stop of the container until the new container is healthy | Unavailable. Work in progress is interrupted, and runs in progress are recorded `interrupted` ([Jobs](Administration-Jobs)) |
| After a rollback | Available again as the previous container, with the database as it was copied |

## One update at a time

| Item | Behaviour |
|---|---|
| Requests | A second request while an update is claimed or its directory exists is refused: `An update is in progress, or an earlier one left files in the data directory. Updating is unavailable until they are gone.` |
| Helpers | A helper that finds the lock held writes `not_started`, reason `locked` |
| Restart | `Restart dockmin` is refused while an update is in progress ([Restart dockmin](Administration-Instance#restart-dockmin)) |
| Restore and re-encryption | Both are refused while an update is in progress: `An update is in progress. Restore is unavailable until it finishes.` |

## Outcomes

At start, dockmin looks for update directories. The process that requested the update also watches for the result while it runs. For each update with a result, dockmin writes one activity row with the requesting user as actor ([Administration events](Reference-Activity-Events-Administration)), stores the outcome for the Instance page with up to 200 scrubbed log lines, deletes the plan, removes the helper and deletes the update directory. If the helper cannot be removed, nothing more is deleted and the next start tries again.

| Outcome | Activity row | Instance page |
|---|---|---|
| `succeeded` | `instance_updated` | `Updated`: `dockmin was updated.` When `<name>-previous` could not be removed, the page names it |
| `rolled_back` | `instance_update_rolled_back` | `Rolled back` with the reason and `The previous container was started again.` The last log lines of the new container |
| `rollback_failed` | `instance_update_rolled_back`, with `cause` | `Rollback failed` with the recovery steps. The helper and the update directory are kept |
| Result unreadable | `instance_update_abandoned`, reason `result_unreadable` | `Not started` with the reason. The update directory is kept |
| `not_started` | `instance_update_abandoned` | `Not started` with the reason |

| Reason | Message |
|---|---|
| `unhealthy` | `The new container reported unhealthy.` |
| `health_timeout` | `The new container did not become healthy in time.` |
| `exited` | `The new container exited.` |
| `create_failed` | `The new container could not be created.` |
| `start_failed` | `The new container could not be started.` |
| `copy_failed` | `The database could not be copied.` |
| `engine_error` | `The Docker host returned an error.` |
| `image_changed` | `The pulled image was no longer the planned one.` |
| `previous_exists` | `A container for the previous version already existed.` |
| `plan_invalid` | `The update plan could not be read.` |
| `locked` | `Another update already holds the update lock.` |
| `helper_lost` | `The update helper stopped before it reported a result.` |
| `result_unreadable` | `The update helper's result could not be read.` |
| `rollback_failed` | `The new container failed and the previous one could not be restored.` |
| `pull_failed` | `An image could not be pulled. dockmin was not changed.` |
| `digest_changed` | `The pulled image is not the one that was reviewed. dockmin was not changed.` |
| `plan_failed` | `The replacement could not be prepared. dockmin was not changed.` |
| `helper_failed` | `The update helper could not be started. dockmin was not changed.` |

- An update directory with no result whose helper is stopped or gone is recorded as `instance_update_abandoned`, reason `helper_lost`.
- An update directory with a plan, no result and a running helper is watched for the health timeout plus 600 s.
- `Latest update` shows the badge, the message, the finish time, `Last log lines of the new container`, and the links `Update request` and `Update outcome` to the two activity rows.
- `instance_updated` and `instance_update_rolled_back` can be reported through a channel ([Notifications](Administration-Notifications)).

Failure states of update refusals, rollbacks and unfinished updates: [Failure states](Administration-Instance#failure-states).

## Files

The update directory is `update/<update id>/` in the data directory, mode `0700`.

| File | Content | Removed |
|---|---|---|
| `plan.json` | The plan the helper reads: the old and new container, the health timeout and the database file names. Mode `0600` | When the outcome is recorded |
| `db-before/` | The copy of the database files | With the directory |
| `result.json` | The helper's result: outcome, reason, finish time, new container id and up to 200 log lines. Mode `0600` | With the directory |
| `recorded` | The marker that the outcome row exists | With the directory |

`update/.lock` is held by the helper while it runs. The plan holds the replacement's create body, which includes its environment variables, and is deleted as soon as the outcome is recorded.

## See also

- [Instance](Administration-Instance)
- [Upgrading and removing](Getting-Started-Upgrading-and-Removing)
- [Credential bindings](Usage-Images-Credential-Bindings)
- [Recreate and duplicate](Usage-Containers-Recreate-and-Duplicate)
- [Restore](Administration-Backups-Restore)
- [Administration events](Reference-Activity-Events-Administration)
