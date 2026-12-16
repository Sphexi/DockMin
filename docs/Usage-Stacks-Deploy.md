Deploy, redeploy, save, start, stop and restart a Compose stack, read its logs and follow an operation's progress. Creating a stack is on [Compose file](Usage-Stacks-Compose-File), adopting one on [Adopt](Usage-Stacks-Adopt), removing and forgetting on [Stacks](Usage-Stacks). Swarm stacks are on [Swarm stack lifecycle](Usage-Stacks-Swarm-Lifecycle).

## Deploy and redeploy

Deploy is the first deployment of a stack. Redeploy applies the stored file, variables and files again. Both need write access to the stack.

To redeploy:

1. Open the stack and choose `Redeploy`. The confirmation `Redeploy stack {name} on {environment}?` lists `Containers that may be recreated`.
2. Tick `Pull the images again` to pull every image, and choose a credential set for each reference that asks ([Images and credentials](Usage-Stacks-Variables-and-Files#images-and-credentials)).
3. Choose `Redeploy stack`. The progress page shows the pulls, the Compose resources and the result `Redeployed {name}.`
4. When the confirmation shows `Resolve these before redeploying`, fix each listed item. The button stays disabled until none remain.
5. When the post answers `This stack changed since you reviewed it; nothing was changed.`, reopen the confirmation ([Deploy errors](Troubleshooting-Stacks#deploy-errors)).

| Step | What happens |
|---|---|
| 1 | The stack's lock is taken ([Locks and busy](#locks-and-busy)). A redeploy is refused when the stored file, variables or files differ from what the confirmation showed |
| 2 | A standard user needs every project container visible and writable, with no action running on any. A redeploy is refused when the project's containers differ from those the confirmation listed |
| 3 | The file and the files it reads are written to a working copy. All [checks](Usage-Stacks-Compose-File-Checks#checks) run |
| 4 | Images are pulled. A stack with `build` also builds each service that is not reused ([Deploy with a build](Usage-Stacks-Builds#deploy-with-a-build)) |
| 5 | `up --detach --pull never --no-build` runs, with `--remove-orphans` when chosen |
| 6 | `ps` and the host's containers, networks and volumes are read |
| 7 | The stack's state, image bindings, Compose version and member objects are recorded |

Compose chooses which containers to create, recreate or leave running.

| Redeploy confirmation | Content |
|---|---|
| Containers | Under `Containers that may be recreated`: the project's containers the user may see, and a count of the others (`{N} containers are hidden from you and not listed`). At most 200 are listed, then `and N more containers not listed` |
| Options | `Pull the images again`. A stack that builds adds `Rebuild the images` ([Redeploy confirmation](Usage-Stacks-Builds#redeploy-confirmation)) |
| Orphans | Containers that no service in the file defines are not removed. They are listed under `Containers no service in the file defines`, with `Also remove the containers listed above...` |
| Other buttons | `Edit the file first`, `Cancel` |
| Changed since review | A variable, file or build context changed after the confirmation was shown refuses the redeploy |
| Compose not ready | The button is disabled |

`Also remove the containers listed above...` opens the page `Redeploy stack and remove containers`, headed `What forcing does`: the containers are stopped and deleted, and the removal cannot be undone. It lists `Containers that are deleted` (each container whose service is not in the file, by name, at most 200, then `and N more containers not listed`, and a count of those the user may not see) and `Containers that may be recreated`. Its button reads `Redeploy stack and remove N containers`. `Redeploy without removing them` returns to the ordinary confirmation.

A success records the deployed digests, the status from the containers `ps` reports, the last operation (`deploy` or `redeploy`) with its outcome, and the environment's `Compose CLI` value ([Statuses](Usage-Stacks#statuses)).

### Redeploy by container-updater

`container-updater` redeploys a Compose stack through the same operation. The conditions that skip a stack are in [Compose stacks](Operations-Automation-Container-Updater#compose-stacks).

| Item | Rule |
|---|---|
| Not available | Removing orphans, a new file, new variables, a credential choice, `Pull the images again`, `Rebuild the images`, the [container name and port check](Usage-Stacks-Compose-File-Checks#name-and-port-collisions) |
| Access | The rule owner's write access to the stack and to every project container, checked at the run. A standard-user owner is held to the [restrictions](Usage-Stacks-Compose-File#standard-user-restrictions) and needs a grant on each credential set a pull uses |
| Credentials | The bound set of each reference, never another set. A reference with no binding, or a `credential_missing` binding, is pulled anonymously. A bound set that cannot be used refuses the redeploy |
| Builds | Automation never builds. A `webhook-receiver` redeploy reuses the image built from the stored inputs, or is refused (`built_image_missing`) ([Builds and automation](Usage-Stacks-Builds#builds-and-automation)) |

### Result

![Redeploy result](images/Usage-Stacks-5.webp)

![Overview tab after a redeploy](images/Usage-Stacks-6.webp)

| Item | Value |
|---|---|
| Message | `Deployed {name}.` or `Redeployed {name}.` |
| Pulled and built | The references pulled. For a stack that builds, each image tag with `built` or `reused` |
| Services | Per service: containers, running |
| Orphans removed | A count |
| Objects that already existed | Names ([Objects that already exist](Usage-Stacks-Compose-File-Checks#objects-that-already-exist)) |

## Save

Save stores a new file and variables without deploying. It runs the [checks](Usage-Stacks-Compose-File-Checks#checks), `config` included: a file that could not deploy cannot be saved. The stack's [files](Usage-Stacks-Variables-and-Files#companion-files) are not part of the form. They are kept as stored, and the new text is checked with them.

1. Open the stack and choose `Edit`.
2. Change `File contents` and the `Variables` rows.
3. Choose `Check the file` to run the checks without storing.
4. Choose `Save changes`, or `Save and review redeploy` to save and open the redeploy confirmation.
5. The stack page shows `Changes saved. Redeploy the stack to apply them.` or `Nothing changed.` The host is unchanged.

| Item | Value |
|---|---|
| Needs | Write access |
| Git-backed stack | The Compose file is read-only. Save stores variables only ([Read-only](Usage-Stacks-Git#read-only-while-git-backed)) |
| Changed since the form opened | A stored file, variables or companion files that differ from those the form opened with refuse the save, as does a form without those values: `This stack changed since you reviewed it; nothing was changed.` |
| Host | Unchanged |

## Start and stop

Start runs `start` on the project's existing containers: nothing is created, pulled or recreated. Stop runs `stop` on them: nothing is removed. Neither shows a confirmation.

| Item | Value |
|---|---|
| Needs | Write access to the stack and to the project's containers ([Access and ownership](Usage-Stacks#access-and-ownership)) |
| No containers | Refused: `Deploy the stack first.` |
| Afterwards | `ps` is read, and the status and the stack's member objects are updated |

## Restart

Restart stops the services of a stack that have a running container, then starts them again. A user restarts a stack from its page. `stack-restarter` restarts stacks on a schedule ([stack-restarter](Operations-Automation-Health-Checker#stack-restarter)).

1. Open the stack and choose `Restart`.
2. Read the confirmation. It lists `Services that are restarted` and `Containers that are stopped and started`.
3. Choose `Restart stack`. The progress page shows the stop and start and the result `Restarted {name}.`
4. When the page answers `No container of this stack is running, so there is nothing to restart.`, start the stack first.

| Item | Value |
|---|---|
| Needs | Write access to the stack and to every container of the project. A standard user who cannot change every container reads `You cannot change every container in this stack.` A local socket environment refuses the restart |
| Button | `Restart` on the stack page while the status is `Running` or `Partly running`. Not shown on [dockmin's own stack](#dockmins-own-stack). Disabled while Compose is not ready |
| Confirmation | Names the services to restart and the containers stopped and started: those the user may see by name, at most 200, and a count of the others |
| Confirmation text | `Restart stops these services and then starts them again. They are unavailable between the two steps. Compose stops services before the ones they depend on and starts them in dependency order. Services that are stopped now stay stopped.` |
| Changed since review | A different set of project containers than the confirmation showed refuses the restart, and nothing runs |
| Run | A job on the progress page ([Operation progress](#operation-progress)), counted against the job limits |
| Steps | `stop {services}`, then `start {services}`, with at most 256 service names |
| Services named | Those with at least one running container. A stopped service stays stopped. `stack-restarter` also names the services that a failed earlier restart of the same rule left unstarted |
| Order | Dependents stop first. Services start in dependency order, waiting for the `depends_on` conditions, `service_healthy` among them. The order comes from `depends_on` and `network_mode: service:<name>` in the stack's file |
| Stopped dependency | `start` also starts a stopped service that a named service depends on |
| Outage | Each named service is down between the end of `stop` and the start of `start` |
| Other stacks | A container in another stack that joins a container's network is not ordered or restarted by Compose. A single-container restart handles it ([Containers that share a network](Usage-Containers-Lifecycle#containers-that-share-a-network)). `container-health-checker` restarts it once its network is stale ([Stale network](Operations-Automation-Health-Checker#stale-network)) |
| After a Docker daemon or host restart | Restart policies start the containers. dockmin takes no part in the order |
| Refusals | `No container of this stack is running.` and `Deploy the stack first.` `stack-restarter` counts the first as `not_running` and writes no row |
| Locks | The stack's lock, action `restart`. A user is refused at once when it is held. `stack-restarter` waits up to the automation's lock wait. A project container locked by an action refuses the restart as busy |
| Afterwards | `ps` is read, and the status and the stack's member objects are updated. The last operation recorded is `start` |
| Failure | A failed stop or start sets the status `error`. A failed start leaves the services started before the failure running and the rest stopped or created |
| Automation | A restart by a user is an action on the stack: `stack-restarter` leaves the stack alone for its suppression window |

### Stale network

The Overview's services table marks a container with `Stale network` and one of these notes when its network mode is `container:<id or name>` and the container it joins is not running, started after it did, or no longer exists.

| Note | Reason |
|---|---|
| `Its network owner is not running.` | `owner_not_running` |
| `Its network owner restarted after it.` | `owner_restarted` |
| `Its network owner no longer exists.` | `owner_missing` |

- Only containers of the stack the viewer may see are marked. A host that cannot be read shows no mark.
- Definition and remedies: [Stale network](Usage-Containers-Lifecycle#stale-network).

## Stack logs

The Logs tab merges the output of the project's containers into one view. Each container's log is read from the Engine; no Compose process runs. Reading logs records no activity row.

| Item | Value |
|---|---|
| Needs | Read access to the stack. Every user who can read the stack sees the tab |
| Members | The containers that carry the project label, stopped ones included |
| Lines from | Only the containers the user may read the logs of ([Logs](Usage-Containers-Logs-and-Stats#logs)) |

| Case | The page shows |
|---|---|
| Containers the user may not read | `N containers not shown.` They are counted, never named, and add no line |
| A container whose configuration cannot be read | `N containers could not be read.` |
| More than 20 containers after the service filter | The first 20, and `N more containers are not shown; filter by service.` |
| The project has no container | `This stack has no container to read logs from.` |
| The user may read none | `You can read the logs of none of this stack's containers.` and the count not shown |
| The host cannot be read | `Logs are not available` |

Each line carries a prefix:

| Prefix | When |
|---|---|
| `<service>` | The value of `com.docker.compose.service` |
| `<service>.<n>` | The service has more than one container among those read. `<n>` is the value of `com.docker.compose.container-number`, or the first 12 characters of the container id when the label is missing |
| `(unknown)` | The container has no service label |

### Selection

The controls are those of the [container Logs tab](Usage-Containers-Logs-and-Stats#log-selection). The differences:

| Control | Difference |
|---|---|
| Newest lines | Applies to each container, not to the merged output. The form selects 200. A download accepts 0 to 10000 or `all` |
| Services | One checkbox per service that has a readable container, shown when there is more than one. With none ticked, every service is read. The filter applies before the limit of 20 containers |
| Since, Until, Filter, Streams, Show timestamps | Applied to every container |

Stack log views are limited per user and per environment ([Limits](Reference-Limits-Stacks#compose-stack-limits)).

### Initial tail and follow

| Phase | Behaviour |
|---|---|
| Initial tail | Every container is read once, at the same time: the newest lines of each, both selected streams, with timestamps. The lines of all containers are put in timestamp order |
| Follow | After the tail, each container whose state is `running`, `restarting` or `paused` is followed. A stopped container shows its history only |
| Order while following | Lines are shown as they arrive and are not sorted across containers |
| A container fails | Its output ends with a notice. The other containers continue |

| Notice | Meaning |
|---|---|
| `[older lines were left out of the merged output]` | The merged output exceeded its size budget and the oldest lines were dropped |
| `[older lines may be missing: reading stopped at the 30-second limit]` | The initial tail hit its time limit |
| `[output of <prefix> could not be read]` | That container's tail failed. It is not followed |
| `[N container(s) could not be read and are not shown]` | Containers whose configuration could not be read |
| `[output of <prefix> stopped: the Docker host stopped answering]` | A followed container's stream failed |

### Download

`Download text` and `Download NDJSON` on the tab download the current selection with the newest-lines setting treated as `all`.

| Item | Behaviour |
|---|---|
| Format | `text` (default) or `ndjson` |
| With a newest-lines count | The newest lines of each container are merged in timestamp order |
| With `all` | The containers are written one after another in member order, each oldest first. Lines are not merged |
| NDJSON | One container record per line ([Container log record](Reference-Log-Format#container-log-record)) |
| Filter | Applied on the server before a line is counted |
| File name | `{stack}-{UTC time}.log` or `.ndjson`, with the time as `YYYYMMDDTHHMMSSZ`. Characters of the name outside letters, digits, `_`, `.` and `-` become `_`. The name is cut at 64 characters. An empty name becomes `stack` |
| Every container failed | No file is served. The page reads `Logs are not available` |

A file stops at the first cap reached and ends with a line that says so. The caps and the closing lines are those of the [container log download](Usage-Containers-Logs-and-Stats#download). A file that ends with one of these lines is incomplete.

## Operation progress

The deployment that follows create, redeploy, start, stop, restart, remove and the redeployment that follows adopt run as a job on a progress page. Creating or adopting the stack record and reading from the host run in the request. JSON requests run every step in the request.

| Item | Value |
|---|---|
| Visible to | The user who started the job, and administrators |
| Retention | Finished jobs for 15 minutes, at most 64. Jobs are held in memory and are lost on restart; the job page is then not found |
| Running jobs | 2 per user and 4 per instance. JSON operations count against the same limits while they run. Compose and Swarm stack jobs share them |
| Refusal | `The operation was refused because of {n} problems.`, then each Compose path or image and its reason, at most 50. A refusal of the whole stack shows its reason alone |
| Cancel | None. The operation runs to its end if the page is closed |
| Shutdown | Running jobs are cancelled and record an interrupted result |

The limits are in [Limits](Reference-Limits-Stacks#compose-stack-limits). The refusal messages are in [Deploy errors](Troubleshooting-Stacks#deploy-errors).

| State | Meaning |
|---|---|
| `Running` | The operation is in progress |
| `Succeeded` | The operation ended cleanly |
| `Failed` | The operation was refused or failed. The message and, for a failed Compose command, the output are shown |
| `Cancelled` | The server shut down while it ran |

The page title names the operation: `Create and deploy`, `Redeploy`, `Start`, `Stop`, `Restart`, `Remove` or `Adopt`.

| Shown | Content |
|---|---|
| Images | Under `Images`, one entry per reference, at most 64: a progress bar, a status line (`N of M layers done`, with the bytes when known) and a layer table, as on the [image transfer page](Usage-Images#pull-and-push-jobs) |
| Image builds | A stack that builds: under `Image builds`, one entry per built service, at most 16, with the image tag |
| Build steps | Per built service: a table of the builder's steps with status `Waiting`, `Running`, `Done`, `Cached` or `Error`, at most 256, then `and N more steps not listed`. A collapsible `Build output of {service}` holds the last 200 lines |
| Resources | Under `Resources`, one entry per Compose resource (`Container`, `Network`, `Volume`, `Image`, `Service`, `Config`, `Secret`), at most 500, with its latest status (`Working`, `Done`, `Error`) and text, then `and N more resources not listed` |
| Result | The message, the services with containers and running counts, the images pulled and built, the orphan containers removed, the volumes deleted and kept |
| Build output | On a failed build, in a collapsible block `Build output`: the scrubbed output of the build, at most the last 1 MiB |
| Compose output | On failure, in a collapsible block `Docker Compose output`: Compose's error text as printed, at most the last 200 lines and 64 KiB. Secret values are scrubbed and the data directory path is replaced with `<data>` |
| Who sees it | The Compose output of a failed start, stop, restart or remove is shown to administrators only |

- Docker's own text is never shown. Compose's output is the one exception.
- After an unknown result the page reads `Check the stack's containers before trying again. The host may have changed.`

## Locks and busy

One operation runs on a stack at a time. A second is refused at once; it does not wait.

| Held by | Lock |
|---|---|
| Create, save, add, edit or remove a file, add, replace or remove a build context, deploy, redeploy, start, stop, restart, remove, forget, adopt, read from host, export | The stack in its environment |
| Deploy, redeploy | Also each project volume name |
| Remove with volumes | Also each volume to be deleted |
| Export | Also each chosen volume |

- Checking a file takes no lock.
- Swarm stacks hold the same stack lock and also the locks of the objects they touch ([Progress and locks](Usage-Stacks-Swarm-Lifecycle#progress-and-locks)).
- A restart or redeploy by an automation waits up to the automation's lock wait for the stack's lock.
- The lock is released when the operation has ended. When the request is abandoned, it is released when the Compose process has ended.

| Rule | Behaviour |
|---|---|
| Container actions | `start`, `stop`, `restart`, `kill`, `pause`, `unpause` and `remove` on a container that carries a stack's project label are busy while that stack's lock is held |
| Stack operations | Redeploy, start, stop, restart and remove are busy while an action runs on any container of the project |
| Volumes | Volume create and remove on a name held by a deploy or remove are busy |

The refused action shows the busy message ([Deploy errors](Troubleshooting-Stacks#deploy-errors)). `{Who}` in it is `You`, `Another user` or, for administrators, the holder's name. The action is `create`, `update`, `deploy`, `redeploy`, `start`, `stop`, `restart`, `remove`, `forget`, `adopt`, `read` or `export`. The holders of a container's lock are in [Busy containers](Usage-Containers-Lifecycle#busy-containers).

## Automation and activity panels

The `Automation` tab holds the automation panel. No other tab shows it. `Pause` and `Resume` return to the tab.

| Item | Content |
|---|---|
| Rules listed | Rules in the stack's environment whose target is the stack by name, or the whole environment. At most 10, then a count |
| Every viewer | Automation, schedule, state, next run, pause end, last outcome |
| The rule's owner and administrators | Rule name and target, linked; `Pause` or `Resume` |
| Another user's rule | `A rule of another user` |
| `Add this stack to a new automation` | For users with create access in the environment. Opens the `New automation` form with the stack's name filled in |
| `Add this stack to an existing automation` | For users with create access in the environment and write access to the stack. Lists the enabled automations of the environment that the viewer may edit and that name stacks. Confirming adds the stack's name and leaves the automation enabled |

Details: [Per-object panel](Operations-Automation-Per-Object-Panel#per-object-panel), [Add to an automation](Operations-Automation-Per-Object-Panel#add-to-an-automation).

Administrators see an activity panel below the content of three tabs. It lists the 10 newest matching events for the stack, matched by name ignoring case, each linked, and `All activity` for the filtered log ([Panels](Administration-Activity#panels)).

| Tab | Panel | Events listed |
|---|---|---|
| Overview | `Recent activity` | Every event on the stack |
| Automation | `Automated actions` | Events whose actor is a subsystem |
| Access | `Access changes` | `resource_control_created`, `resource_control_updated` and `resource_control_deleted` |

## dockmin's own stack

A Compose project that contains the container dockmin runs in ([dockmin's own container](Usage-Containers#dockmins-own-container)), or has the project name that container carries, cannot be taken down or redeployed from dockmin. The stack stays listed and readable. To restart dockmin itself, use [Restart dockmin](Administration-Instance#restart-dockmin).

| Operation | Result |
|---|---|
| Deploy, redeploy, stop, restart, remove | Refused for every role: `The stack {name} contains the container dockmin runs in. It cannot be stopped, removed or redeployed from dockmin; restart dockmin from Administration > Instance.` |
| Failure | Recorded with reason `self_protected`. A job ends `Failed` on its progress page with that text |
| Redeploy, restart and remove confirmations | Refused before they name anything, titled `Protected` |
| Export | Refused for every role, on the confirmation and on the download: `The stack {name} contains the container dockmin runs in. It cannot be exported from dockmin.` |
| Export button | Not shown when the stack's name is dockmin's own project name |
| Start | Allowed |
| Save, adding, editing or removing a file, forget | Allowed. None changes the host |
| Remove with volumes, a volume the container has mounted | Kept. An administrator reads `The container dockmin runs in has it mounted.` on the volumes confirmation. A standard user reads `A container outside this stack uses it.` |
| Automations | Skipped with the reason `self_protected` ([Automation](Operations-Automation)) |
| JSON API | The refusal carries reason `self_protected` ([JSON API](Reference-JSON-API)) |

## See also

- [Stacks](Usage-Stacks)
- [Compose file](Usage-Stacks-Compose-File)
- [Builds](Usage-Stacks-Builds)
- [Adopt](Usage-Stacks-Adopt)
- [Swarm stack lifecycle](Usage-Stacks-Swarm-Lifecycle)
- [Stack troubleshooting](Troubleshooting-Stacks)
- [Automation](Operations-Automation)
- [Limits](Reference-Limits)
