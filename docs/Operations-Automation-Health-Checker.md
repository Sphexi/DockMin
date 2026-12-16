`container-health-checker` restarts a running container that reports unhealthy or whose network is stale. `stack-restarter` restarts containers or Compose stacks on a schedule, and force-updates Swarm services and Swarm stacks.

## What it restarts

Targets: container, Compose stack, labels, environment, name patterns of containers and Compose stacks. Schedule: fixed interval only.

| Setting | Accepted values | Default |
|---|---|---|
| `max_restarts` (`Restarts allowed per container`) | 1 to 20 | 3 |
| `window_seconds` (`Window in seconds`) | 300 to 86400 | 3600 |
| `auto_release` (`Release a held container when it recovers`) | on, off | off |
| `grace_seconds` (`Start-up grace in seconds`) | 0 to 3600. 0 turns the grace off | 120 |

| Container state | Result |
|---|---|
| Running and `unhealthy` | Restarted, within the budget. Trigger `unhealthy` |
| Running, joins a container that is running and started after it | Restarted, within the budget. Trigger `stale_network` ([Stale network](#stale-network)) |
| Running, joins a container that is not running | Not touched, `owner_not_running`. The checker never starts it |
| Running, joins a container that no longer exists | Not touched, `owner_missing` |
| Running, started less than `grace_seconds` ago, and unhealthy or stale | Not touched, `start_grace` |
| `starting`, `healthy`, or no healthcheck, and no stale network | Not touched. A named container is counted `recovered` |
| Stopped, paused, restarting | Not touched. A named container is counted `not_running` |
| Carries `com.docker.swarm.service.id` | Not touched, `swarm_managed` |

- A container that joins another and has a current network is not counted in `matched` and is not examined further.
- Every container is read again immediately before it is restarted. One that is no longer running and unhealthy is not restarted (`recovered`). One that no longer matches the target is `not_matched`. One that no longer exists is `gone`.
- The restart is the container's own restart action: stop with the container's stop timeout, then start. The running containers that share its network are restarted with it ([Containers that share a network](Usage-Containers-Lifecycle#containers-that-share-a-network)).
- Containers are handled one after another in name order.
- The grace compares the container's start time with the daemon's time, falling back to this server's clock when the host gives none. It applies to both triggers and not to a container held by an exhausted budget.
- The restart event holds the failed check: exit code, output and how long it ran ([Health evidence](Reference-Activity-Events-Host-Changes#health-evidence)). Run detail, which the automation's owner reads, holds no output.

## Stale network

A running container whose network mode is `container:<id or name>` has a stale network when the container it joins:

| Reason | Condition | Health checker |
|---|---|---|
| `owner_not_running` | Is not running | Skips it. It never starts a container |
| `owner_restarted` | Is running or paused and started after the joining container did | Restarts it, trigger `stale_network` |
| `owner_missing` | No longer exists | Skips it |

- The condition is read from the host at each run and each time the container page or stack page is built. A start time that cannot be read never makes a network stale. A paused owner counts as running.
- A restart for a stale network is under the same budget and hold as `unhealthy`.
- A container with a stale network that has used its budget is held. The exhaustion event reads `The container's network is still stale and its restart budget is used up.`
- A joiner whose owner is not running is restarted when the owner is restarted by a user or another automation ([Containers that share a network](Usage-Containers-Lifecycle#containers-that-share-a-network)).
- Display: [Stale network on containers](Usage-Containers-Lifecycle#stale-network).

## Standing back

| Item | Behaviour |
|---|---|
| Stands back for | A restart, start, stop, redeploy, recreate or update of the container, or of its Compose stack, by a user or by any automation other than this subsystem. Also a user's other action ([Suppression after a user acts](Administration-Jobs-Runs#suppression-after-a-user-acts)) |
| Does not stand back for | Its own restarts |
| Window | `suppression_seconds`, 300 by default |
| Recorded | Only when the action completed. A refused or failed attempt records nothing. After a recreate the new container stands back as well |
| Result | `suppressed`. A run on one named container is `skipped`, reason `suppressed`, message `The object was acted on recently.`, detail `acted_at` |
| Checked | Against the container and against its stack, before the restart and again once the lock is held |

## Budget and hold

| Item | Behaviour |
|---|---|
| Budget | `max_restarts` restarts of one container by this automation inside `window_seconds`. The window is not sliding: see Hold |
| Counted from | Restart events of this automation, environment and container id, newer than the window. Any result counts. Events removed from the activity log stop counting |
| A recreated container | Has a new id, so a new budget |
| Exhausted | The container is unhealthy and the count has reached `max_restarts`. The run writes one budget-exhausted event, restarts nothing, and counts the container as a failed object |
| Hold | Starts with that event. In later runs the container is counted `held`: nothing is written or restarted, and it is not a failure, so a crash-looping container does not disable the automation |

A hold ends when any of these happens:

| Release | Detail |
|---|---|
| A user acts on the container | Any user action recorded for the container after the exhaustion event, a manual release included. An action in the same second does not release |
| The automation is written to | An edit that changes something, disable then enable, pause then resume, after the exhaustion event |
| A manual release | `Release` on the automation page ([Release](#release)) |
| An automatic release | The `auto_release` setting ([Automatic release](#automatic-release)) |

- After a release, restarts made before the exhaustion event no longer count. After an automatic release, restarts made before the release do not count either. The budget starts again.
- Without `auto_release`, an automation never releases its own holds.
- A held container is read at every run. A held container that is running is counted `held`; one that is not running is skipped, `not_running`.
- A held container that the host no longer has is released by the run ([A container that is gone](#a-container-that-is-gone)).

## Release

The `Held containers` section of the automation page lists what the automation holds.

| Item | Behaviour |
|---|---|
| Rows | The held containers the viewer may read, newest hold first: `Container`, `Held since`, `Last seen unhealthy`, `Release`. At most 50, then `and N more not listed here.` |
| Held since | The time of the exhaustion event |
| Last seen unhealthy | The later of that time and the last real run that found the container unhealthy while held |
| None held | `No container is held.` |
| Host unreachable | `Held containers cannot be listed while the environment is unreachable.` |
| Badges | The automation list shows `Held N` beside the state, from the last real run. The run history shows `Held N` and `Released N` beside the reason |

A held container the host no longer has is not listed.

### Manual release

| Item | Behaviour |
|---|---|
| Who | The automation's owner or an administrator, with write access to the container |
| Effect | The hold ends and the budget starts again. The page reads `The container is released. Its restart budget starts again.` |
| Not held | `This container is not held by this automation.` |
| Without write access | Refused. A container the viewer cannot see is not found |

### Automatic release

| Item | Behaviour |
|---|---|
| Setting | `auto_release`, default off |
| Released when | A run finds the held container running and `healthy`, and at least the longer of `window_seconds` and the automation's interval has passed since the later of the exhaustion event and the last run that found it `unhealthy` while held |
| Not released | A container that is `unhealthy` or `starting`, or has no healthcheck |
| Run detail | `released` in place of `held`. Not a failure |
| Checks | As for a restart: the owner's write access and the suppression window apply |
| Dry run | Counts `released`; writes nothing |
| After | The container is restarted again, up to `max_restarts` times, when it turns unhealthy. A container that uses its budget again is held again |

Each real run that finds a held container unhealthy restarts the wait. A dry run does not.

### A container that is gone

A held container that no longer exists on the host is released by the next run, whatever the `auto_release` setting.

| Item | Behaviour |
|---|---|
| Examined | Every held container the run's listing did not return, after the listed containers. They count toward the 200 containers examined per run; beyond that they are `deferred` |
| Gone | The host has no such container: the hold is released |
| Not gone | The container is read and judged as a listed one: `held`, or released under `auto_release`. One the owner cannot see is left alone |
| Checks | None. No owner access check, suppression window or lock applies |
| Run detail | `released_gone`. A dry run has `would_release_gone` and writes nothing |
| Outcome | The release is an action the run took. It is not a failure |

When the target is one name, or all names fail to resolve, the releases are written before the run ends `target_missing`. The run still fails.

## Caps

| Cap | Value |
|---|---|
| Restarts per run | 25 |
| Containers examined per run | 200 |
| Beyond a cap | Counted `deferred` and left for the next run |
| Starting point | Moves between runs, so containers late in the order are reached |

## Run detail

Keys appear when above zero, except `matched`, `unhealthy` and `restarted`.

| Key | Counts |
|---|---|
| `matched` | Containers of the target that the owner can read |
| `unhealthy` | Of those, containers found unhealthy and running, held ones included |
| `restarted` | Restarts that succeeded. A dry run has `would_restart` and `would_restart_count` |
| `failed` | Restarts that failed, containers the owner may not change under a named target, and joiners not restarted with their owner |
| `exhausted` | Containers whose exhaustion event this run wrote |
| `held` | Containers held by an earlier exhaustion |
| `released`, `released_gone` | Containers released automatically; held containers the host no longer has |
| `not_checked` | Containers left unchecked because the allowance for own checks ended. Administrator-owned automations only |
| `suppressed`, `busy` | Containers skipped for those reasons |
| `start_grace` | Containers skipped because they started less than `grace_seconds` ago |
| `owner_not_running`, `owner_missing` | Running containers skipped because the container whose network they join is not running or no longer exists |
| `joiners_restarted` | Containers restarted with a restarted container because they share its network |
| `joiners_omitted` | Joiners the chain limit left out of a restart |
| `joiners_unlisted` | Restarts whose joiners could not be listed, so none were restarted |
| `not_permitted` | Containers the owner can read but not change, under a label or environment target |
| `deferred` | Containers left for the next run |
| `swarm_managed`, `not_running`, `unaddressable`, `gone`, `not_matched`, `recovered`, `self_protected` | Containers skipped for those reasons |
| `targets`, `target_outcomes`, `not_found`, `not_found_names` | How each name fared ([Names](Operations-Automation-Targets#names)) |

## Early runs

Each automation runs on its own interval. A watcher can start a run sooner when a container turns unhealthy.

| Item | Behaviour |
|---|---|
| Watcher | The environment's Engine events stream, shared with the snapshot refresh and the host-change rows ([Engine events](Reference-Limits-Environments#engine-events)). The health checker reads the container health events from it; on connecting it replays the last 60 s |
| Trigger | A `health_status: unhealthy` event for a container the automation's target names |
| Effect | The automation's next run moves to the time of the event. The run is an ordinary scheduled run |
| Not moved | A disabled, paused or switched-off automation; one whose job has failed runs in a row; one that is running; one that started a run in the last 60 s; one moved in the last 15 s |
| Environments watched | At most 128, those with such an automation first. Mode `health` of `DOCKMIN_ENGINE_EVENTS` watches only those ([Configuration](Reference-Configuration)); mode `all` adds the rest by id. Environments over the cap are polled only |
| Missed events | A lost stream, a daemon restart, an unwatched environment and more than 64 events queued at once for one environment are caught by the next polled run |

The health checker's part of the stream writes nothing. The activity rows written from the same stream are listed under [Host-side container changes](Reference-Activity-Events-Host-Changes#host-side-container-changes).

## stack-restarter

Restarts containers or Compose stacks on a schedule, and force-updates Swarm services and Swarm stacks ([Swarm](#stack-restarter-on-swarm)). It takes no settings beyond the common ones ([Fields](Operations-Automation#fields)). Targets: container, stack (Compose or Swarm), Swarm service, and name patterns of the three kinds ([Name patterns](Operations-Automation-Targets#name-patterns)). Each name is one target, handled in name order.

| Target | Result of a run |
|---|---|
| Container, running | Restarted, with the running containers that share its network |
| Container, not running | `success`, nothing written, counted `not_running`. A stopped container is not started |
| Compose stack, with a running container | Restarted as below |
| Compose stack, nothing running and nothing carried over | `success`, nothing written, counted `not_running` |
| Swarm-managed container | Counted `swarm_managed` |
| Swarm service, Swarm stack | Force-updated ([Swarm](#stack-restarter-on-swarm)) |

### Stack restart

| Step | Behaviour |
|---|---|
| 1 | The services with at least one running container are listed |
| 2 | Compose stops those services. Dependents stop first, in reverse dependency order |
| 3 | Compose starts them in dependency order and waits for `depends_on` conditions, `service_healthy` among them |
| 4 | The stack's status and member objects are refreshed |

- The stack is down between step 2 and step 3 on every run.
- A service that was not running is not named. If a restarted service depends on a stopped service, step 3 starts that dependency too, as Compose does.
- Order comes from `depends_on` and `network_mode: service:<name>` in the stack's file. A container in another stack that joins a container's network is neither ordered nor restarted by Compose. It is handled by a single-container restart ([Containers that share a network](Usage-Containers-Lifecycle#containers-that-share-a-network)) or, once its network is stale, by `container-health-checker`.
- Order after a Docker daemon or host restart follows the containers' restart policies. dockmin takes no part in it.
- It needs the Compose binary ([Stacks](Usage-Stacks)); without it a stack target fails with `compose_unavailable`.
- The time limit is `DOCKMIN_COMPOSE_TIMEOUT_SECONDS` ([Configuration](Reference-Configuration)), inside the run's 30 minutes.
- A user restart from the stack page runs the same stop-then-start sequence and suppresses this automation for the stack.

| Check | Behaviour |
|---|---|
| Owner access | For a standard-user owner, write access to the stack and to every container of the project. Otherwise `failure`, reason `permission_denied`, nothing changed |
| Suppression | A user's recent action on the stack, or on any container of the project, skips the run: `skipped`, reason `suppressed` |
| Locks | Waits up to 60 s for the stack's lock. `skipped`, reason `object_busy`, if it stays held or a container action is running on any container of the project |

### A failed start

| Item | Behaviour |
|---|---|
| Failed stop or start | `failure`. The event records the phase (`stop` or `start`) and `unstarted`, the services the restart named |
| After a failed start | Services started before the failure keep running; the rest stay stopped or created |
| Next run | Names the `unstarted` services in its start as well, even when none is running. This ends when a user acts on the stack after the failed run, or when a later run records none |
| Unknown service name | Compose refuses before anything changes. `failure` |

### Stack restarter run detail

| Key | Content |
|---|---|
| `target_kind` | `container`, `stack` or `service` |
| `restarted` | Targets restarted. A dry run has `would_restart` and `would_restart_count` |
| `services` | Stack target: the number of services stopped and started, or force-updated for a Swarm stack, over all the stacks. Service target: 1 when force-updated |
| `not_running`, `swarm_managed`, `unaddressable`, `self_protected`, `self_identity_incomplete`, `job_mode`, `update_in_progress`, `update_paused` | Targets skipped for that reason. The last four apply to Swarm targets |
| `jobs_left`, `scaled_to_zero_left` | Swarm stack target: member services left alone, over all the stacks |
| `deferred` | Swarm stack target: stacks of more than 200 services, left for no run |
| `suppressed`, `busy` | With several names, targets skipped for that reason |
| `joiners_restarted`, `joiners_omitted`, `joiners_unlisted` | Container target: as for the health checker |
| `failed` | Targets whose restart failed or that the owner may not change, and joiners not restarted with their owner |
| `targets`, `target_outcomes`, `not_found`, `not_found_names` | How each name fared |

## stack-restarter on Swarm

The environment must be a Swarm manager. A target that is not found or not visible to the owner is `target_missing`, as for other targets. The owner needs write access to it.

| Target | Result of a run |
|---|---|
| Swarm service | Force-updated: Swarm replaces every running task, by the service's own update settings. One `service_force_updated` row with `trigger` `schedule` |
| Swarm stack | Every running member service is force-updated in name order. One `stack_restarted` row with `kind` `swarm` |

| Verdict of a Swarm service | Counted | Row |
|---|---|---|
| The owner may not write it | `failed`, reason `permission_denied` | None |
| A job service | `job_mode` | None |
| No replicas, or no running task | `not_running` | None |
| An update in progress | `update_in_progress` | None |
| An update paused | `update_paused` | None |
| dockmin's own service | `self_protected` | None |
| dockmin cannot tell which service is its own ([Unknown service](Usage-Swarm-Services#while-dockmins-own-service-is-unknown)) | `self_identity_incomplete` | None |
| Labels cut when read | `unaddressable` | None |
| A user acted on it inside the suppression window | `suppressed` | None |

| Verdict of a Swarm stack | Counted |
|---|---|
| More than 200 services | `deferred` |
| The owner may not write the stack or a member | `failed`, reason `permission_denied` |
| dockmin cannot tell which service is its own | `self_identity_incomplete` |
| The stack or a member is dockmin's own | `self_protected` |
| The stack or a member was acted on by a user inside the suppression window | `suppressed` |
| No running member that is not a job and not scaled to zero | `not_running` |

### Swarm stack restart

| Step | Behaviour |
|---|---|
| 1 | The stack lock, then the lock of each member to be force-updated, are taken. Waits up to 60 s. If one stays held: `skipped`, reason `object_busy`, no row |
| 2 | The stack is read again. Its running members and their versions must equal those planned, else `changed_since_review` before anything is sent |
| 3 | Each member in name order: its specification is sent with the force-update counter raised once. The next is sent when the previous is accepted. Nothing waits for convergence; each service's own update settings govern its rollout |
| 4 | One row records the stack |

- Job services and services scaled to zero are left alone and counted `jobs_left` and `scaled_to_zero_left`.
- A send that Docker refuses stops the sequence. Services already sent stay updated. The row is a failure naming `failed_object` as `service/<name>`.
- No registry credential is sent. Swarm reuses the one stored with each service.
- Nothing is removed or created, and the stack's file is not read.
- A dry run reports `would_restart`, takes no lock and writes nothing.
- A user's action on the stack or on a member suppresses the automation for the window ([Suppression window](Operations-Automation-Runs#suppression-window)).

| Row key | Content |
|---|---|
| `trigger` | `schedule` |
| `kind`, `stack_id` | `swarm` and the stored stack's id |
| `services`, `force_updated_count` | The members sent |
| `force_updated` | `service/<name>`, comma-joined and cut to 512 characters |
| `jobs_left`, `scaled_to_zero_left` | The members left alone |
| `failed_object` | The member that failed |
| `interrupted` | A run cancelled while a send was in flight |

## Restart budget

| Type | Budget |
|---|---|
| `container-health-checker` | `max_restarts` restarts of one container inside `window_seconds`, then a hold ([Budget and hold](#budget-and-hold)) |
| `stack-restarter` | None. It restarts on every scheduled run |
| `container-updater` | No restart budget. A run begins no new pull, recreate, redeploy, service update or credential renewal after 30 minutes ([Caps and start budget](Operations-Automation-Container-Updater#caps-and-start-budget)) |

## See also

- [Automation](Operations-Automation)
- [Runs](Operations-Automation-Runs)
- [Containers](Usage-Containers-Lifecycle)
- [Stacks](Usage-Stacks)
- [Troubleshooting automation](Troubleshooting-Automation#updater-and-health-checker)
