A service is a replicated, global or job workload of a Swarm, run as tasks on the nodes. This page covers the service list, the service page, the actions on a service, tasks and service logs.

## Service list

| Item | Value |
|---|---|
| Title | `Services` |
| Columns | Name (with short id), Mode, Replicas, Image, Stack, Ports, Updated, Actions |
| Mode | `Replicated`, `Global`, `Job` |
| Replicas | A badge (`Running`, `Partly running`, `Not running`, `Stopped`, `Unknown`) and `{running} of {desired} running` |
| Image | The image with a pinned digest shortened to 12 digits |
| Ports | One outlined chip per port: `{published}→{target}/{protocol}`, with `(host)` for host mode |
| Updated | Age, and the update state while it is not `completed` |
| Actions | `Details` for everyone; `Remove` for users with write access |
| Count | `N services`, or `N services match these filters, of M you can see` |
| Buttons | `Create service` for users who may create ([Create a service](Usage-Swarm-Services-Create#create-a-service)) |

| Filter | Accepted values | Match |
|---|---|---|
| Name contains | At most 128 characters | Case-insensitive substring of the name |
| Mode | `replicated`, `global` or `job` | Exact |
| Stack | At most 128 characters | Case-insensitive exact match on the stack name |

- An invalid filter replaces the table with the message. Filters survive paging.
- A host that cannot be read replaces the table with an error ([Troubleshooting](Troubleshooting-Swarm#node-and-task-errors)).
- The list shows only the services the user may see ([Access and ownership](Usage-Swarm#access-and-ownership)).

## Service page

| Tab | Content | Shown to |
|---|---|---|
| Overview | Name, id, mode, tasks (`{running} of {desired} running`), image with `Pinned to a digest` when it names a digest, command, stack, created, updated, published ports and endpoint mode, rollback target image, the last update state with its message | Everyone who can read |
| Configuration | Environment variables, labels, placement, resources, restart policy, update configuration, rollback configuration, networks, mounts, configs, secrets | Everyone who can read |
| Tasks | [Tasks](#tasks) | Everyone who can read |
| Logs | [Service logs](#service-logs) | Everyone who can read |
| Automation | The rules that act on the service | Everyone who can read |
| Access | Resource control | Administrators |

Summary buttons and the scale form need write access; `Roll back` also needs a previous configuration, and the scale form a replicated service.

| Withheld from standard users | Shown to administrators |
|---|---|
| Environment variable values (`Hidden`) | Yes, except names that look like secrets (`Redacted`) |
| Values of label keys that look like secrets (`Redacted`) | Yes |
| Source of a bind mount (`Hidden`) | Yes |
| Name of a network they may not see: its id is shown with `Not available to you` | Yes |

- Secret-named keys follow the rule in [Visibility](Usage-Containers#visibility). Update and task messages are shown after the cleaning described in [Tasks](#tasks).
- A job's tasks read `{completed} of {desired} completed`, or `{completed} completed` when Docker reports no desired tasks, as for a completed global job.
- The Configuration tab lists mounts with the columns `Type`, `Source`, `Target`, `Access` (`Read-only` or `Read and write`), and configs and secrets with `Name`, `File`, `Owner` (`uid:gid`) and `Mode`.

### Automation

The `Automation` tab lists the rules that act on the service by name or through its Swarm stack, with `Pause`, `Resume`, `Add to new automation` and `Add this service to an existing automation` where allowed ([Per-object panel](Operations-Automation-Per-Object-Panel#per-object-panel)).

- `Add this service to an existing automation` lists the enabled automations of the service's environment that the viewer may edit and that name services. Confirming adds the service's name and leaves the automation enabled ([Add to an automation](Operations-Automation-Per-Object-Panel#add-to-an-automation)). No other tab shows it.
- `Pause` and `Resume` return to the tab.

### Activity

Administrators see an activity panel on three tabs: `Recent activity` on Overview, `Automated actions` (events whose actor is a subsystem) on Automation, and `Access changes` on Access ([Panels](Administration-Activity#panels)). A tab swap carries the panel of the tab it opens.

## Scale

| Item | Value |
|---|---|
| Needs | Write access to the service. The service is replicated: `Only a service in replicated mode can be scaled.` |
| Form | The Overview tab: `Replicas` and `Scale` |
| Range | 0 to 1000 for administrators, 0 to 100 for standard users: `Replicas must be between 0 and {maximum}.` |
| Scale up | Applies at once, with no confirmation page. Notice: `Replica count changed. Tasks start or stop as the manager schedules them.` |
| Scale down, including to 0 | A confirmation names the number of tasks that stop (the current count minus the requested one). `Swarm chooses which tasks to stop. Their containers are removed.` Button: `Scale down service` |
| Scale to 0 | The configuration is kept and the service can be scaled up again |
| Review binding | The scale applies only if the service's version and replica count are those the confirmation showed |
| Same count | The confirmation reads `The service already has this many replicas. Nothing changes.` Nothing is sent to Docker and no activity row is recorded |
| Registry credentials | Not sent. Swarm reuses the ones stored with the service |

## Force update

| Item | Value |
|---|---|
| Needs | Write access to the service |
| Effect | Swarm replaces every running task, following the update configuration. The configuration is not changed |
| Confirmation | The number of running tasks that will be replaced, and the running tasks by node (at most 50 nodes, then `and N more nodes`; `node` for one). Button: `Force update service` |
| Review binding | The update applies only if the service's version is the one the confirmation showed |
| Registry credentials | None are sent; Swarm reuses the stored ones |
| Job service | The confirmation is titled `Run the job {name} again?` and reads `The job runs again.` A new run of the job starts. Tasks of earlier runs stay listed until Swarm removes them |
| Webhooks | A webhook's `redeploy` action runs this operation as `webhook-receiver` ([Webhooks](Operations-Webhooks#webhook-actions)) |
| Automation | `stack-restarter` runs this operation on a service on a schedule. A job service is skipped there ([Swarm](Operations-Automation-Health-Checker#stack-restarter-on-swarm)) |

## Roll back

| Item | Value |
|---|---|
| Needs | Write access to the service. The service has a previous configuration: `This service has no previous configuration to roll back to.` |
| Effect | The service returns to its previous configuration. The configuration that is running now becomes the previous one |
| Confirmation | The settings that differ (names only), the image now and after, and the number of running tasks that are replaced following the rollback configuration. Button: `Roll back service` |
| Standard users | The restore is checked against the [restrictions](Usage-Swarm-Services-Create#standard-user-restrictions) before the confirmation is shown, and again when it is applied. A refusal lists the messages |
| Review binding | The rollback applies only if the service's version is the one the confirmation showed |
| Registry credentials | The ones stored with the previous configuration |

- A [credential renewal](#credential-renewal-by-container-updater) and a Swarm stack redeploy replace the previous configuration of the services they send with the configuration the service holds at that moment. After either, `Roll back` restores the same configuration, not the image before the last update.
- `container-updater` rolls a service back through the same operation when its update pauses or leaves fewer tasks running ([Rollback of a service](Operations-Automation-Container-Updater-Swarm#rollback-of-a-service)).

## Remove a service

| Item | Value |
|---|---|
| Needs | Write access to the service |
| Confirmation | The service, its environment, mode and replicas, stack, published ports, and the tasks whose desired state is `running`, by state and by node. Button: `Remove service` |
| Effect | Every task stops and its container is removed, on every node. Volumes the tasks used are kept. The access control is deleted. This cannot be undone |
| Review binding | The removal applies only if the service's name and version are those the confirmation showed |
| Result | The list opens with `Service removed.` |

## Tasks

A task is one scheduled instance of a service. Tasks are not controlled objects: a task is visible exactly when its service is.

| Item | Value |
|---|---|
| Tab | `Tasks` of the service page. Replicated services group tasks by slot (`Slot N`, `No slot`); global services group them by node host name (`Unassigned` before placement) |
| Summary line | `{shown} of {total} tasks, newest first` and a `Refresh` link. `This service has no tasks.` when there are none |
| Summary note | `Some are still changing state; this list updates itself` while a task is settling. `Not changing` when no task is settling and some have not reached their desired state |
| Columns | Task (short id, `Container` link), State, Desired, Node, Updated |
| History | What Docker keeps, at most 500 tasks shown: `Only the newest N tasks are shown.` |
| Refresh | The tab refreshes itself every 5 seconds while a task is settling. The `Refresh` link reloads the tab |
| Task page | Id, service, slot (`None (global service)` for a global service), state and desired state, message, error, exit code, node, container, created, updated |
| Node | The host name. A link to the node for administrators. `Not placed` on the tab and `Not placed on a node yet` on the task page before scheduling |
| Container link | Only when the task ran on the manager dockmin is connected to and the user may see the container. Otherwise the task page shows the 12-character container id with `on another node or not visible to you` |
| Exit code | Set for a task in a final state. The Tasks tab shows a non-zero code (`Exit code N`); the task page shows the code |

A task is settling while its state is not final and differs from its desired state, except in these cases:

| Case | Settling ends |
|---|---|
| Unchanged task | 5 minutes after Docker last updated it |
| Restarting task | At once, when the kept tasks of its slot or node show restarts for 5 minutes or more: each ended by itself within 5 minutes of creation |
| Task whose history does not show how long this has gone on | 5 minutes after the tab was opened |

- The last case covers a task that replaces one that ended by itself, a task with no earlier one kept in its slot or node, and a task without a readable time. It does not apply during an update or rollback, in the 5 minutes after the service changed, or to new tasks of a job that completed a task in the last 5 minutes.
- The `Refresh` link and opening the tab again start the 5 minutes again.
- A manager clock 5 minutes or more behind dockmin's makes every task look unchanged, so the tab does not refresh itself. With one that far ahead, the last case applies. A smaller difference shortens or lengthens the first case by as much.

| State | Badge |
|---|---|
| `running` | ok |
| `complete`, `shutdown`, `remove` | neutral |
| `failed`, `rejected` | danger |
| `orphaned` | warning |
| `new`, `pending`, `allocated`, `assigned`, `accepted`, `preparing`, `ready`, `starting` | info |

Final states are `complete`, `shutdown`, `failed`, `rejected`, `remove` and `orphaned`.

Task and update messages are the only Docker text shown. They explain a task that cannot be scheduled (`no suitable node`) or started (a failed pull). Control characters are removed and text that looks like a secret is scrubbed. A message is cut at 512 characters with `…`. It is shown on the Tasks tab (`message`, `error`), the task page and the service's last update message, and is never written to a row or a log line.

## Service logs

The Logs tab shows the output of every task of a service, merged. It needs read access to the service. Reading logs records no activity row. Selection, time values, line handling, live output and download follow [Logs](Usage-Containers-Logs-and-Stats#logs) of containers, with the differences below.

| Item | Service logs |
|---|---|
| Line prefix | The task that wrote the line: `{service}.{slot}.{task}` for a replicated service, `{service}.{node host name}.{task}` for a global one. `{task}` is the first 12 characters of the task id |
| Prefix characters | Characters outside letters, digits, `_`, `.` and `-` in a name become `_`. A task that is not known by id shows its 12-character id; a line with no task shows `-` |
| Source of the task | Docker's own attributes on the line. Attributes set by the service's log options are ignored |
| Newest lines (`tail`) | 0 to 5000. Default 200. The download also accepts `all`: `Choose a number of lines from 0 to 5000.` for a larger value |
| Message when the service stops while following | `The service stopped.` |
| Follow | Off and disabled when the service has no desired tasks |

| Mode | Lines read | Order |
|---|---|---|
| Live stream | Up to `tail` lines from every task | As the lines arrive; not ordered across tasks |
| Recent lines | The newest `tail` lines across all tasks, at most 1 MiB; older lines are left out and the page says so | By timestamp |
| Download with a tail | The newest `tail` lines across all tasks, at most 32 MiB | By timestamp |
| Download without a tail | Every line, one task after another | Per task |

- Docker returns the lines of tasks that have ended as well as running ones, so the number of lines read can be larger than `tail` before the newest are chosen.
- The download is capped at 100,000 lines, 32 MiB and 120 seconds. A file that ends with `[output stopped at the …]` is incomplete.
- The download filename is `{name}-{12-character id}-{UTC time}.log`. Each line is `[stdout|stderr ][timestamp ]{task} text`.
- `Download NDJSON` carries the current selection with all lines. Its records are described in [Container log record](Reference-Log-Format#container-log-record).
- The services of a Swarm stack are read together on the stack's Logs tab ([Logs](Usage-Stacks-Swarm#logs)).
- Live views share the pools of [live output](Usage-Containers-Logs-and-Stats#live-output): 4 per user, 64 per process.
- A log driver Docker cannot read back gives `Logs are not available`.

## Updates by container-updater

`container-updater` moves a service to a newer digest of the image it runs ([Swarm services](Operations-Automation-Container-Updater-Swarm#swarm-services)). No page sends this operation.

| Item | Value |
|---|---|
| Changes | Only the image: `reference:tag@sha256:…`, with the reference as the service has it and the digest the registry reported. Every other setting and the force-update counter are sent as read |
| Needs | The rule owner's write access to the service. The owner's grant on the bound credential set, for a standard user |
| Standard-user owner | The whole specification is checked against the [restrictions](Usage-Swarm-Services-Create#standard-user-restrictions). A refusal sends nothing |
| Lock | The service, held while the rollout is watched |
| Review binding | The update applies only if the service's version and image reference are those planned. Otherwise nothing is sent |
| Already at the digest | Not sent. No row |
| Watched | For `verify_seconds` and while the rollout runs, to 300 s ([Verification of a service update](Operations-Automation-Container-Updater-Swarm#verification-of-a-service-update)). A failure raises the reason on the row; the service is rolled back only after the update pauses or tasks stop running |
| Binding | Kept. Written after the watch; a failed rollout writes none |

### Credential renewal by container-updater

`container-updater` sends a service's own specification again with a fresh registry credential, for services whose image is bound to an Amazon ECR set ([Credential renewal for Swarm services](Operations-Automation-Container-Updater-Swarm#credential-renewal-for-swarm-services)). No page sends this operation.

| Item | Value |
|---|---|
| Sends | The service's specification unchanged, with its version and the bound set's credential in an explicit header |
| Effect | Docker stores the credential with the service. No running task is replaced. The next task placed on a node without the image pulls with the new credential |
| Previous configuration | Replaced by the current one |
| Lock | The service |
| Refused | A rollout running or paused; the image reference changed since planned; a legacy top-level `Networks` setting that cannot be sent unchanged |
| Binding | Not written |

## dockmin's own service

When dockmin runs as a Swarm service, the service that runs its container, the Swarm stack that service belongs to, and the node its task runs on are protected ([dockmin's own container](Usage-Containers#dockmins-own-container)). dockmin matches its container to a task of the manager it is connected to, so the protection holds on a manager that does not run the container itself.

| Operation | Result |
|---|---|
| Edit (apply), scale, force update, roll back, remove, image update and credential renewal of the service | Refused for every role at the action. The page `Protected` reads `This service runs the container dockmin runs in. It cannot be changed or removed from dockmin; restart dockmin from Administration > Instance.` The confirmations open |
| Swarm stack remove, deploy, redeploy that would change the service | Refused at the action for every role: `The stack {name} contains the container dockmin runs in. It cannot be stopped, removed or redeployed from dockmin; restart dockmin from Administration > Instance.` |
| Swarm stack line that keeps the service as it is | Not refused |
| Swarm stack export | Refused for every role, on the confirmation and on the download, when a service of the namespace is the one that runs the container: `The stack {name} contains the container dockmin runs in. It cannot be exported from dockmin.` |
| Availability change to `drain` on the node that runs the container | Refused: `This node runs the container dockmin runs in. It cannot be drained from dockmin, because the container would be stopped; restart dockmin from Administration > Instance after moving it.` `pause` and `active` are allowed |
| Role or label change of that node | Refused when it breaks a placement constraint of the service ([Nodes](Usage-Swarm-Nodes#changes-that-would-move-dockmin)) |
| Automations | Skipped ([Self-protection](Operations-Automation-Runs#self-protection)) |

Restart dockmin from [Instance](Administration-Instance#restart-dockmin).

### While dockmin's own service is unknown

dockmin runs in a container and one of these applies ([how the container is identified](Administration-Instance#how-the-container-is-identified)):

- The environment has not been read as a Swarm manager since dockmin started, such as one just added.
- Its connection was changed, and the new address has not been read.
- Its host became a Swarm manager, and has not been read as one.
- dockmin's task was found without its service or its node.
- The manager did not answer for its running tasks, or one of them has started and has not reported its container yet. Such a task is waited for at most 120 s ([Task search](Administration-Instance#task-search)).

Every service, Swarm stack and node of the environment then counts as protected. A manager read once stays known when it stops answering. A process outside a container is not affected.

| Operation | Result |
|---|---|
| The service operations above, on any service | `dockmin cannot yet tell whether this is the service it runs as, so the service cannot be changed or removed. If this lasts, add the local Docker socket as an environment.` |
| Deploy, redeploy, remove or export of any Swarm stack. A deploy that changes no existing service is allowed | `dockmin cannot yet tell whether the stack {name} contains the service it runs as, so the stack cannot be changed, removed or exported. If this lasts, add the local Docker socket as an environment.` |
| Drain, removal, role change or label change of any node | `dockmin cannot yet tell whether it runs on this node, so the node cannot be drained or removed, and its role and labels cannot be changed. If this lasts, add the local Docker socket as an environment.` |
| Automations | Skipped, `self_identity_incomplete` |
| Create a service; containers and Compose stacks | Not affected |

A refusal is recorded with the reason `self_identity_incomplete`.

| To end it | Effect |
|---|---|
| Wait | dockmin looks again after 5 s, doubling the wait up to 5 minutes |
| Test the environment's connection, or restore a host that did not answer | A new look at once, or when a status refresh finds that the host answers again |
| Add the [local Docker socket](Usage-Environments-Local-Socket) as an environment | The host says which Swarm task the container is, or that it is none. A manager whose tasks cannot be searched is then asked about that one task, or not asked. A host over TLS is not believed on this |
| Make the change with the Docker command line | Works in every case |

The manager must still answer for dockmin's container id. While it is unreachable, [fix the connection](Troubleshooting-Environments).

## Subpages

- [Create and edit a service](Usage-Swarm-Services-Create): form fields, container settings, review, version binding, registry credentials, standard user restrictions.

## See also

- [Swarm](Usage-Swarm)
- [Configs and secrets](Usage-Swarm-Configs-and-Secrets)
- [Swarm stacks](Usage-Stacks-Swarm)
- [Container updater for Swarm](Operations-Automation-Container-Updater-Swarm)
- [Swarm messages](Troubleshooting-Swarm)
