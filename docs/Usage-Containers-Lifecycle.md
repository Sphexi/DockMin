Start, stop, restart, kill, pause, unpause and remove a container from the list or the container page, singly or in a batch. Every action is confirmed before it runs.

## Lifecycle actions

1. Open the container list or the container page.
2. Choose the action button. Only the actions the state allows are offered.
3. Read the confirmation. It names the container, its short id, image, state and environment, and states the effect. Nothing has changed yet.
4. Confirm. The row or summary updates with a notice: `Done.` or `No change`.
5. If a failure message appears, match it in [Troubleshooting](Troubleshooting-Containers#lifecycle-action-failures).

| Action | Effect | Offered in states | Unchanged result |
|---|---|---|---|
| `start` | Starts the container with its saved configuration | `created`, `exited` | Already running |
| `stop` | Sends the stop signal, then kills the process if it has not exited when the container's stop timeout ends. The Engine's default applies when the container sets none | `running`, `restarting`, `paused` | Already stopped |
| `restart` | Stops the container, starts it, then restarts the running containers that share its network ([Containers that share a network](#containers-that-share-a-network)) | `running`, `exited`, `paused` | None |
| `kill` | Sends `SIGKILL` at once. The process cannot shut down | `running`, `paused`, `restarting` | None |
| `pause` | Freezes every process | `running` | None |
| `unpause` | Resumes the processes | `paused` | None |
| `remove` | Deletes the container and its writable layer. Irreversible | Any state | None |

- `kill` and `remove` are styled as dangerous.
- A batch and the JSON API do not check the state; the Engine decides and a refusal is reported as a conflict.
- An unchanged result is a success, reported as `No change`.
- Write access to the container is required ([Access control](Usage-Access-Control#roles)). dockmin's own container is refused ([dockmin's own container](Usage-Containers#dockmins-own-container)).

## Confirmation

The confirmation changes nothing.

| Item | Content |
|---|---|
| Names | Container name, short id, image, state, environment (with the local socket badge) |
| Effect | The text in the Effect column above |
| State not offered | The confirmation is replaced by the conflict message for that state |

Reloading the result runs nothing again.

## Remove

`Remove` and `Force remove` are two confirmations. The ordinary one has no options.

| Confirmation | Reached from | Effect |
|---|---|---|
| `Remove container` | The `Remove` action | Deletes the container and its writable layer. Anonymous volumes are kept. A container that is `running`, `paused` or `restarting` cannot be removed |
| `Force remove container` | The link `Force remove this container instead` on the ordinary confirmation | Optionally kills the container first, optionally deletes its anonymous volumes, then deletes the container |

| Force option | Default | Effect |
|---|---|---|
| Kill it first if it is running | Ticked | Offered only when the container is `running`, `paused` or `restarting`. Without it, such a container cannot be removed |
| Also remove this container's anonymous volumes | Ticked | Removes the container's anonymous volumes. Irrecoverable |

- The force confirmation is headed `Force remove container`, names the container and lists what forcing does.
- A force removal needs the force confirmation itself; a request that carries the force options without it is refused and nothing is removed. The same holds for a batch.
- Named volumes are kept whatever the options say.
- Both confirmations list the volumes mounted in the container (first 20, then `and N more not listed`), each marked `anonymous`, `named, always kept` or `kind not known`.
- The confirmation binds the container's name. If the name differs when the action runs, nothing is removed.
- Removing deletes the container's resource control in the same operation. If the control cannot be deleted, the removal stands.

## Containers that share a network

A container whose network mode is `container:<id or name>` joins the network of that container, its owner. Compose's `network_mode: service:<name>` becomes that mode. A restart of the owner gives it a new network, and each container that joined the old one has no network until it is restarted. A restart of the owner therefore restarts its joiners.

| Item | Behaviour |
|---|---|
| Applies to | `restart` from the container page, a batch, the JSON API route, `stack-restarter` with a container target, and `container-health-checker` |
| Joiners | The running containers on the same host whose network mode names the owner by full id, by name, or by an id prefix of at least 12 characters that no other listed container shares. Stopped containers are not restarted |
| Chain | The joiners of a joiner are restarted too, after it. A container is restarted once. Up to 50 joiners and 8 levels; the rest are counted as omitted and not restarted |
| Order | The owner is restarted first. Each joiner is restarted after the container it follows is running, and healthy when it has a healthcheck |
| Wait | Per container, up to 90 seconds. All waits of one request, batch or restart share 90 seconds; an automation run shares 600 seconds |
| Wait ends | The container runs but is not healthy: its joiners are restarted. The container is not running, exits during the wait or no longer exists: its joiners are not restarted |
| Access | Each joiner is checked as the owner is: write access for a user, the automation owner's access for an automation |
| Confirmation | Names the whole chain under `Restarted with it`, with short ids. The confirmation of a batch names those outside the selection |
| Confirmed set | Only the joiners the confirmation named are restarted; one that joined after the confirmation is not. The JSON API has no confirmation and restarts every joiner it finds |
| Listing fails | The owner restarts alone and the notice reads `The containers sharing its network could not be listed, so none were restarted.` |

The notice after a restart adds `Also restarted, as they share its network: <names>.` and, for the rest, `Not restarted: <names>.`. The result page lists `Containers sharing its network`, each `Restarted` or `Not restarted` with its message. The messages are in [Troubleshooting](Troubleshooting-Containers#network-problems).

- The confirmation reads `This container shares its network, or the network of one that does, so it is also restarted, once the container it follows is running. Only this container will be restarted.` (`These containers share ...` for more than one).
- A joiner the actor cannot see is not named. The confirmation counts them: `<N> more containers share its network and are not shown to you and will not be restarted.`
- Joiners the chain limit leaves out are counted in the confirmation: `<N> more containers share its network and are not listed here, because the list is limited. They are not restarted.`
- A joiner that is refused or fails does not undo the owner's restart, and its own joiners are not restarted.
- A batch holding an owner and its joiners restarts the owners first, and each container once. A joiner in the selection reads `Restarted with <owner name>.`
- Joiners in a different Compose stack than the owner are restarted the same way.
- A stack restart, start or redeploy does not run this step; Compose orders the services of the stack ([Stacks](Usage-Stacks-Deploy#restart)).
- A recreate brings joiners onto the new container ([Joiners of a recreated container](Usage-Containers-Recreate-and-Duplicate#joiners-of-a-recreated-container)).

## Stale network

A running container has a stale network when its network mode is `container:<id or name>` and the container it joins is not running, started after it did, or no longer exists.

| Condition | Note on the container page |
|---|---|
| The owner is not running | `Its network belongs to <owner>, which is not running, so this container has no network. Restart <owner> to restore it; this container is restarted with it.` |
| The owner is running or paused and started after this container | `<Owner> was restarted after this container started, so this container is attached to a network that no longer exists. Restart this container, or restart <owner>, which restarts this container with it.` |
| The owner does not exist | `The container whose network this one shares (<owner>) no longer exists. Recreate this container so it joins a current one.` |

- The container page shows the note `Stale network.` with the text above, in the summary above the tabs. The stack page marks the container ([Stacks](Usage-Stacks)).
- A paused owner counts as running.
- A viewer who may not read the owner sees `the container it shares a network with` in place of its name.
- A start time that cannot be read never marks a container stale. A host that cannot be read shows no note.
- `container-health-checker` restarts a container whose owner started after it ([Health checker](Operations-Automation-Health-Checker#stale-network)).

## Busy containers

One action runs on a container at a time. A second action on the same container is refused at once; it does not wait.

| Rule | Value |
|---|---|
| Scope | One container in one environment |
| Held during | The whole Engine call, including the grace period of a stop or restart |
| Message | `{holder} started a {action} on this container {N} seconds ago and it has not finished. Wait for it to complete, then try again.` |

| Holder | Shown to administrators | Shown to standard users |
|---|---|---|
| The viewer | `You` | `You` |
| Another user | That user's username | `Another user` |
| Automation | The subsystem name | The subsystem name |

An administrator's `kill` runs while a `stop` or `restart` holds the container, so it can cut short a grace period. It does not take the hold. A `kill` by a standard user, and an administrator's `kill` while any other action holds the container, is refused as busy.

### Containers of a stack

| Situation | Result |
|---|---|
| A stack operation is running and the container carries the stack's `com.docker.compose.project` or `com.docker.stack.namespace` label | Every lifecycle action on the container is refused as busy, an administrator's `kill` included. The holder and action named are those of the stack operation: `create`, `update`, `deploy`, `redeploy`, `start`, `stop`, `remove`, `forget`, `adopt` or `read` |
| A container action is running on a container of a stack | A redeploy, start, stop or remove of that stack is refused as busy ([Stacks](Usage-Stacks-Deploy#locks-and-busy)) |

An action taken by an automation waits instead of being refused. It waits up to the automation's lock wait (10 seconds for `container-health-checker`, 60 seconds for `stack-restarter`) for the container's lock and for the lock of its stack. If the lock is still held the run is recorded `skipped` and no activity row is written ([Automation](Operations-Automation)).

## Batch actions

1. Tick the checkbox of each container on the list (1 to 25).
2. Choose an action under `With the selected containers` and select `Review selection`.
3. Read the review. Containers left out are counted: `{N} of the selected containers are left out: they do not exist or you may not change them.`
4. Confirm. The result page gives the count done out of the count submitted and one row per container.
5. A row other than `Done.` names its cause; see [Troubleshooting](Troubleshooting-Containers#lifecycle-action-failures).

Nothing changes until the review is confirmed.

| Rule | Value |
|---|---|
| Limit | 1 to 25 distinct containers. Duplicates are collapsed |
| Actions | The seven actions |
| Order | Submitted order, one after another. A restart puts every container after the container whose network it joins |
| Isolation | Each container is its own operation and its own recorded action. All waits of the batch share 90 seconds |
| Failure | Never stops the batch. Nothing is rolled back |
| State | Not checked. An action the state does not allow reports `Conflict` |
| Left out | Containers that do not exist or that the user may not change are left out of the review and counted |

Each result row names the container: the name the action read when it ran, else the name the review showed, else the short id. The short id is listed under the name.

### Batch remove

`Remove` and `Force remove` are two reviews, as for [one container](#remove). The review of `Remove` has a link `Force remove these containers instead`.

| Item | Behaviour |
|---|---|
| Review | A `Volumes` table lists, for each container, the volumes it mounts (first 20, then `and N more not listed`), each marked `anonymous`, `named, always kept` or `kind not known` |
| `Remove` | Deletes each container and its writable layer. Anonymous volumes are kept. A container that is running, paused or restarting is reported `Conflict` |
| `Force remove` | Headed `Force remove containers`. Offers `Kill any that are running first` (ticked; shown when any selected container is running, paused or restarting) and `Also remove the anonymous volumes of every container above` (ticked) |
| Unreadable or no volumes | `could not be read` or `none` in place of the list |
| Binding | Each container's name. With the anonymous-volume option ticked, also the volumes the review showed for it |
| Volumes changed | If the volumes of a selected container differ from the review, nothing is removed |
| Incomplete form | If a name, or with volumes the volume list, is missing for any container, nothing is removed |
| Named volumes | Kept whatever the options say |

## See also

- [Containers](Usage-Containers)
- [Troubleshooting containers](Troubleshooting-Containers)
- [Networks](Usage-Networks)
- [Stacks](Usage-Stacks-Deploy)
- [Health checker](Operations-Automation-Health-Checker)
- [Access control](Usage-Access-Control)
