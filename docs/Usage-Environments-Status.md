Each environment carries a status, the latest values observed on its host, and a snapshot of object counts. The environment page reads the host when it opens.

## Status

| Status | Label | Meaning |
|---|---|---|
| `unknown` | Unknown | No test has recorded a result |
| `reachable` | Reachable | The last test or refresh reached the Engine |
| `unreachable` | Unreachable | A stage failed. The failed stage is recorded |
| `version_unsupported` | Version unsupported | The Engine answered but its API version is outside the supported range |

### Recorded values

| Value | Behaviour |
|---|---|
| Status, failed stage, message | Replaced by every test or refresh. The message is cut to 256 characters and is cleared when the host is reachable |
| Last check | Time of the latest test or refresh, whatever the result |
| Last contact | Time of the latest success. Kept when later checks fail |
| Engine version, API version, architecture, type, Swarm state | Latest observed values. The architecture is the name the Engine reports, cut to 64 characters, and is used by the [template page](Operations-Templates#template-page). Kept when a later check fails. Replaced when the connection is changed |
| Type | `swarm` for a Swarm manager that can control the cluster. `standalone` otherwise, including Swarm workers and nodes with Swarm inactive |
| Swarm state | `inactive`, `pending`, `active`, `error`, `locked` |
| Swarm control available | Whether the node is a manager that can control the cluster |
| Compose CLI version | The version of the Docker Compose binary on the dockmin server. Written by each status refresh and by each successful stack operation. `Not checked` while none has been read |

- A Compose CLI version older than the required v2.32.0 is shown with `Below the required v2.32.0` ([Compose requirement](Usage-Stacks-Compose-File#compose-requirement)).
- Values reported by a host (versions, host name) are cut to 64 characters with control characters removed.
- Status changes are recorded as `environment_unreachable` and `environment_reachable` in the activity log ([Reference-Subsystems](Reference-Subsystems#registered-subsystems)).

## Supported Engine API versions

| Condition | Value |
|---|---|
| Daemon API version | 1.44 or later |
| Daemon minimum API version | 1.51 or lower |
| Version used for requests | The lower of the daemon's API version and 1.51 |

## Swarm

The Swarm pages exist only for an environment of type `swarm` ([Swarm environments](Usage-Swarm#swarm-environments)).

- A manager shows a `Swarm` section in the sidebar, for every role. Administrators see the Services and Swarm nodes counts there, linked to the Swarm lists.
- A worker's containers, task containers included, are listed like any host's.
- The note `Swarm worker: Swarm objects are managed through a manager of this cluster.` appears on a worker's environment page.

## Snapshot cache

The environment list reads stored results. Its page load never contacts a host.

| Count | Source | Condition |
|---|---|---|
| Containers: total, running, paused, stopped | Daemon info | Always |
| Containers: unhealthy | Container listing filtered by health | Always. Unknown when the read fails or takes over 4 s. The other counts are kept |
| Images | Daemon info | Always |
| Volumes | Volume listing | Always |
| Networks | Network listing | Always |
| Services | Service listing | Swarm manager only |
| Swarm nodes | Node listing | Swarm manager only |
| Stacks | Distinct stack names, compared case-insensitively | Always. Unknown when a read fails, takes over 4 s, or a reply is larger than 4 MiB. The other counts are kept |

- The stack count takes the `com.docker.compose.project` label on containers in any state (managed stacks and unmanaged projects both count) and, on a Swarm manager, the `com.docker.stack.namespace` label on services. A name found in both counts once.
- Counts are totals for the whole host, including objects outside a user's own grants. Standard users never see counts.

| Setting | Value |
|---|---|
| Variable | `DOCKMIN_SNAPSHOT_INTERVAL_SECONDS` ([Configuration](Reference-Configuration)) |
| Default | `60` |
| Range | 15 to 3600 |
| Job | The scheduled job of `environment-snapshot-refresher`, shown on the [Jobs page](Administration-Jobs#jobs-page) |
| Pass | Every environment is refreshed. A pass starts when Unix time is a whole multiple of the interval |
| Time limit of a pass | 10 minutes |
| Concurrency | 8 hosts at once, at most 4 of them remote |
| Per-host time limit | 20 s. Reading takes at most 8 s. A failed read is followed by a connection test of at most 10 s to classify the failure |
| Stored times | [Environment status and check times](Administration-Jobs-Runs#environment-status-and-check-times) |

Schedule, first run, catch-up and overrun: [Reference-Subsystems](Reference-Subsystems#registered-subsystems).

### Refresh on demand

An administrator refreshes counts with `Refresh counts`. A refresh also runs after create, after a connection change, and after every audited change to one of the environment's objects, except a secret variable reveal, a dismissal and a restore of a dismissal. A request made while a refresh runs queues exactly one more, which starts when the running one ends. `Refresh counts` answers `Refresh requested. The counts update shortly.`

### Refresh on host changes

A watched environment is refreshed when its Engine reports a change to its objects, including a change made outside dockmin. The interval refresh still runs for every environment and covers a lost event.

| Item | Behaviour |
|---|---|
| Watched | Environments with an Engine events stream: up to 128, in mode `all` of `DOCKMIN_ENGINE_EVENTS` ([Configuration](Reference-Configuration)). In mode `health` no refresh follows events |
| Events that count | Container `create`, `destroy`, `start`, `die`, `pause`, `unpause` and health status changes. Image `pull`, `delete`, `tag`, `untag`, `load` and `import`. Network and volume `create` and `destroy`. Swarm service and node `create` and `remove` |
| Timing | 2 s after the last event of a burst, at most 15 s after its first event, and at least 15 s after the previous event refresh |
| Skipped | A refresh that began reading after the burst's last event |
| Cost | An unchanged host writes nothing. Limits: [Engine events](Reference-Limits-Environments#engine-events) |

### Results

| Situation | Result |
|---|---|
| Host reachable | Counts and status stored |
| Host unreachable | Status updated. Counts become unknown, shown as `—` and never zero. The failure message is stored (256 characters at most) |
| Host over the per-host time limit | Recorded as unreachable at the Engine stage. Counts become unknown |
| A listing reply larger than 4 MiB | Status stays reachable. All counts unknown |
| Host answers but counts cannot be read | Counts unknown |
| Connection changed during a refresh | The result is discarded and the refresh runs again |
| Connection changed | The stored snapshot is deleted. Counts show as not yet collected until the next refresh |

Messages for these results: [Troubleshooting](Troubleshooting-Environments).

The environment list shows under each name `Counts updated <age>`, `Counts not yet refreshed` or `Counts unavailable: the last refresh failed`. The `Stale` badge appears when the latest check is more than three times the interval before the page is rendered. The default interval gives 180 s.

## Environment page

The page reads the host when it opens, for the cards, grid and table. Status, last check and last contact come from the stored result. Everything below shows only what the viewer may see.

| Part | Content | Shown to |
|---|---|---|
| Header | `Back to environments`; `Edit` and `Delete` | Everyone; administrators |
| Connection | `Test connection` and `Refresh counts` | Administrators |
| Existing workloads | `Adopt everything on this host` ([Adopt everything](Usage-Environments-Adopt-Everything)) when the stored status is `reachable`, and the registry addresses an image check contacts | Administrators |
| Host, Status, Engine | Three boxes | Everyone |
| Cards | Five cards | Everyone |
| Stacks | A grid of the managed stacks | Everyone, when the host was read |
| Containers | A table of containers | Everyone, when the host was read |
| Client certificate | Subject, issuer, expiry, key type and fingerprint (remote TLS) | Administrators |
| Access | A disclosure, closed on load ([Access](Usage-Environments#access)) | Administrators |
| Recent activity | The newest events in the environment ([Panels](Administration-Activity#panels)) | Administrators |

![Environment page of a local socket environment](images/Usage-Environments-2.webp)

| Host | Page |
|---|---|
| Read: status `reachable` and the host answered | Cards, stack grid, container table |
| Not reachable: any other stored status. The host is not called | The cards show `—` where they need the host. The grid and table are replaced by `The host is not reachable, so its stacks and containers are not read. The figures dockmin keeps itself are shown above.` |
| Not read: status `reachable`, container read failed or too large | The cards show `—` where they need the host. An error panel `Stacks and containers cannot be read` reads `The host could not be read just now.` and offers `Try again` |

The `Status` box lists the state, failed stage and message when recorded, `Last contact` (`Never` until a check reaches the host) and `Last check` (`Not checked yet`). The `Engine` box lists the Engine and API versions, the Swarm state (with `manager node` or `worker node` while active) and `Compose CLI`. Below the required Compose version it adds `Stack operations are refused until Docker Compose is upgraded on the dockmin server.`

### Cards

Each figure is one link holding its label and its value. A value that cannot be shown reads `—`.

| Card | Figure | Value |
|---|---|---|
| Stacks | `running` | Managed Compose stacks that are running, out of those whose state is known. `(N unreadable)` and `(first 500 stacks only)` mark unread or cut lists |
| Stacks | `swarm running` | The same for managed Swarm stacks, shown when the viewer can see one |
| Containers | `running` | Running containers, out of all containers the viewer may see |
| Unhealthy and held | `unhealthy` | Containers that report `unhealthy`. `—` when health could not be read |
| Unhealthy and held | `held` | Containers held by `container-health-checker` automations of the environment, each counted once ([Budget and hold](Operations-Automation-Health-Checker#budget-and-hold)). Counted as for `failed in 24 hours` |
| Updates available | `images` | Images with a reference whose stored status is `Update available` |
| Automation | `failed in 24 hours` | Runs with outcome `failure` that finished in the last 24 hours. Dry runs are not counted. An administrator counts every owner's automations, a standard user their own |
| Automation | `last backup` | The time of the newest successful backup, or `Never`. Administrators only |

Each figure links to the matching filtered list. `last backup` links to [Backups](Administration-Backups).

Stack states:

- `running`: a Compose stack has containers and all run. A Swarm stack has every service with desired tasks and at least that many running.
- `partly running`: some containers of a Compose stack run, or some task of a Swarm stack runs.
- `stopped`: none runs, or a Compose stack has no containers.
- `Unknown`: a Swarm stack whose services could not be read.

### Stack grid and container table

- The stack grid shows the managed stacks the viewer may see. Each tile holds the name, a state badge and `Compose` or `Swarm`, linked to the stack page. `and N more.` with an `All stacks` link follows when more exist. With none: `No stack is managed here that you can see.`
- The container table has the columns `Name`, `Stack`, `Image`, `State` (with the health; `Healthy` replaces `Running`) and `Status`. `All N containers` opens the [container list](Usage-Containers#container-list). With none: `No container is running or stopped here that you can see.`
- The sidebar links the environment's `Containers`, `Images`, `Volumes`, `Networks` and `Stacks` for every role, and its `Swarm` section on a Swarm manager.

## See also

- [Usage-Environments](Usage-Environments)
- [Usage-Swarm](Usage-Swarm)
- [Administration-Jobs](Administration-Jobs)
- [Reference-Subsystems](Reference-Subsystems)
- [Troubleshooting-Environments](Troubleshooting-Environments)
