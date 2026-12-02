Containers are listed and managed per environment. The list, the container page and the stats are read from the Docker host when the page loads; nothing is cached.

![Container list filtered by name](images/Usage-Containers-1.webp)

## Visibility

Administrators see every container on every environment. A standard user needs a grant on the environment ([Environments](Usage-Environments#access)); without one, no container of that environment is visible.

With a grant, each container is decided in this order:

| Order | Source | Result |
|---|---|---|
| 1 | The container's own resource control | Its grants decide |
| 2 | For a Swarm task container: the own control of its service, named by the label `com.docker.swarm.service.id`. Never for a container that carries `com.docker.compose.project` | Inherited, at read access at most |
| 3 | The control of its stack, named by the label `com.docker.compose.project` or `com.docker.stack.namespace` | Inherited |
| 4 | None of these | The default access policy for uncontrolled objects |

- A stack is put under its creator's control when it is created. A redeploy recreates the stack's containers with the same project label, so the users who see the stack keep seeing them.
- A control on a container overrides its service's and its stack's.
- A task container reached through its service holds read access even when the service's control grants write. A service with no control of its own passes the decision to the stack control and the default. A service restricted to administrators hides its task containers from standard users.
- A standard user can redeploy, start, stop or remove a stack only when every container of its project is visible and writable to them ([Stacks](Usage-Stacks#access-and-ownership)).
- A container the user may not see is indistinguishable from one that does not exist. The list omits it and the total counts only visible containers.
- A container the user may read but not change shows no action controls.

### Local socket environments

A standard user has read access at most in a local socket environment ([Access control](Usage-Access-Control#local-socket-read-ceiling)).

| Operation | Standard user |
|---|---|
| List, container page, stats, logs | Allowed |
| Terminal, attach | Refused |
| Any action, single or batch | Refused; batch rows read `Read only` |
| Create, duplicate, recreate | Refused |

### Withheld from standard users

| Item | Administrators | Standard users |
|---|---|---|
| Environment variables (the `Environment` tab) | Shown; values of secret-named variables redacted | Tab not available |
| Command and entrypoint | Shown (first 2048 characters) | `Not shown for your role` |
| Bind mount source paths | Shown | `Not shown for your role` |
| Isolation facts: privileged, added capabilities, network mode, PID mode | Shown | Not shown |
| Label values for secret-named keys | Shown | `Redacted` |
| Other label values | Shown | Shown, with embedded secrets redacted |
| Resource control editing and effective access | Yes | No |

- A name is secret-named when, after upper-casing and replacing `-` and `.` with `_`, it equals or ends with a secret marker.
- Markers: `PASSWORD`, `PASSWD`, `PWD`, `PASS`, `PASSPHRASE`, `SECRET`, `TOKEN`, `APIKEY`, `AUTH`, `CREDENTIALS`, `AUTHORIZATION`, `COOKIE`, and the suffixes `_KEY`, `_SECRET`, `_PASSWORD`, `_TOKEN`, `_CREDENTIALS`, `_AUTH`, `_PEM`, `_AUTHORIZATION`.
- A label key is also secret-named when any dot-separated segment is a marker, or when a segment is `basicauth` or `digestauth`.
- Embedded secrets are URL credentials, bearer tokens, private key blocks and `name=value` pairs with secret-named names.

## Container list

The list is paged; the summary line gives the number of matching containers across all pages. `Create container` above the list is shown to every user who may create in the environment ([Create](Usage-Containers-Create)). A host failure replaces the list with an error and a retry link: [Troubleshooting](Troubleshooting-Containers#lifecycle-action-failures).

### Columns

| Column | Shown to | Content |
|---|---|---|
| Select | Users holding write access to a container on the page | Checkbox for batch actions, on rows the user may change |
| Container | All | Name (link to the container) and short id |
| State | All | State badge; `Unhealthy` or `Health starting` beside it when the health check reports it. A running container whose health check passes shows `Healthy` in place of `Running` |
| Image | All | Image reference |
| Stack | All | Stack name (link to the list filtered by it); `Labels truncated` where a container's labels were cut |
| Created | All | Age |
| Ports | All | Published ports as `80->8080/tcp` (`ip:80->8080/tcp` when bound to one address), unpublished as `8080/tcp`; first 20, then `and N more` |
| Actions | Users with write access, and users who may create in the environment | Actions offered for the state; `Recreate` on rows the user may change; `Duplicate` for users who may create |

- The Container, State, Image, Stack and Created headers sort the list. The default order is name, then id.
- Image, Stack, Created and Ports are hidden on narrow screens.
- Shift-click on a Select box ticks or clears every enabled box between it and the last box clicked, in the same list.

### Filters

All filters combine; a container must match every one.

| Filter | Accepted values |
|---|---|
| Name contains | Up to 64 characters. Case-insensitive substring of any of the container's names; a leading slash is ignored |
| State | `created`, `running`, `paused`, `restarting`, `removing`, `exited`, `dead` or `stopped` |
| Health | `unhealthy` or `starting` |
| Image contains | Up to 128 characters. Case-insensitive substring of the image reference |
| Stack | Up to 128 characters. Case-insensitive exact match on the stack name |
| Label | Up to 5 labels, each up to 256 characters. `key` matches containers with the label; `key=value` matches the exact value. Every label must match |

- `stopped` matches the states `created`, `exited` and `dead`.
- The stack name is the value of `com.docker.compose.project`, or of `com.docker.stack.namespace` when the first is absent.
- An invalid filter replaces the table with the message for the field.
- A container keeps up to 65,536 characters of label keys and values. `com.docker.compose.project` and `com.docker.stack.namespace` are always kept; other labels are kept in document order until the budget is used. A label filter cannot match a dropped label.

### Health

The list reads health from three extra requests, one each for `unhealthy`, `starting` and `healthy`. The health filter offers `unhealthy` and `starting`; `Running` on a row means the container has no health check or its health could not be read. When those requests fail and the listing succeeds, the list shows the notice `Health could not be read from this host. Health badges and the health filter are incomplete.`

## Container page

The summary above the tabs shows the state, image, short id, environment and the action buttons the user may use. The buttons follow the role rule in [Access control](Usage-Access-Control#roles).

![Overview tab of a running container](images/Usage-Containers-2.webp)

| Summary button | Shown when |
|---|---|
| `Open terminal` | The container is running and the user may [open a terminal](Usage-Containers-Terminal#who-may-open-a-terminal) |
| `Attach` | As `Open terminal`, and the container [can be attached to](Usage-Containers-Terminal#attach) |
| `Export` | The user is an administrator and the container is not the one dockmin runs in ([Export](Usage-Export-Import-Containers#export-a-container)) |
| `Files` | As `Export`. Browse and download the container's files ([Files](Usage-Containers-Files)) |

When a standard user is refused a terminal because the container uses administrator-only options, the summary shows the reason in place of the buttons.

| Tab | Content | Shown to |
|---|---|---|
| Overview | Identity, state, timing, restart policy, ports, command, stack, last exit, health | All |
| Labels | Key and value of every label, sorted by key | All |
| Mounts | Type, source, destination and access of each mount | All |
| Networks | Name, IP address (IPv6 below it), gateway, MAC address and aliases of each attachment; attach and detach | All |
| Environment | Environment variables | Administrators |
| Stats | CPU, memory, network, block I/O and process readings and four charts ([Stats](Usage-Containers-Logs-and-Stats#stats)) | All |
| Logs | Output of the container ([Logs](Usage-Containers-Logs-and-Stats#logs)) | All |
| Automation | The automations that act on the container, `Add this container to an existing automation` and `Add to new automation` ([Per-object panel](Operations-Automation-Per-Object-Panel#per-object-panel)) | All |
| Access | Resource control for the container and an effective access search ([Access control](Usage-Access-Control#access-panel)) | Administrators |

Administrators see an activity panel below the content of the Overview, Networks, Automation and Access tabs ([Panels](Administration-Activity#panels)).

## Tab details

### Overview

| Field | Content |
|---|---|
| Name, ID, Image | Full 64-character id |
| State | State badge |
| Created, Started | Timestamps; Started reads `Never` for a container that never ran |
| Restart count, Restart policy | `no`, `always`, `unless-stopped`, `on-failure`, or `on-failure:N` |
| Ports | One chip per port, as in the list |
| Entrypoint, Command | Administrators only |
| Stack | Link to the list filtered by the stack |
| Last exit | Below the facts, when the state is `exited`, `created` or `dead` |
| Health | Below the facts, in every state |
| Isolation | Privileged, added capabilities, network mode, PID mode. Administrators only |

A container that shares another container's network and has lost it shows a `Stale network.` note above the tabs ([Stale network](Usage-Containers-Lifecycle#stale-network)).

### Last exit

Shown when the state is `exited`, `created` or `dead`. A paused or restarting container has none.

| Item | Content |
|---|---|
| Finished | Time the container stopped. Omitted for a container that never started |
| Exit code | The code. `Never started` for a container that was created and never ran |
| Cause | `Killed: out of memory` when the Engine reports the kernel killed the container for memory |
| Engine error | The error the Engine recorded when the start failed. Administrators see its text, scrubbed of secrets, reduced to one line and cut to 300 characters. Other users see `The Engine recorded an error. Its text is shown to administrators.` |
| Last output | For a container that ran: its newest 20 log lines, scrubbed of secrets, and a link to the Logs tab. A failed read shows the reason in place of the lines |

- `The container printed no output.` is shown when there are none; `Only the newest lines are shown.` when the lines were cut.

### Health section

| Field | With a health check | Without |
|---|---|---|
| Status | `Healthy`, `Unhealthy` or `Starting`; `—` when the Engine reports none | `No health check` |
| Failing streak | Consecutive failed checks | `—` |
| Last check | Time the newest check ended | `—` |
| Last exit code | Exit code of the newest check | `—` |
| Last output | Administrators: the newest check's output, scrubbed of secrets, cut to 1,000 characters; `Nothing printed` when empty. Other users: `Visible to administrators` | Not shown |

### Mounts

| Mount type | Source column |
|---|---|
| `volume` | Volume name |
| `bind` | Host path (administrators); `Not shown for your role` (standard users) |
| Other | `—` |

### Networks tab

| Item | Value |
|---|---|
| Table | Network, IP address, gateway, MAC address, aliases. The IPv6 address is shown below the IPv4 address |
| `Detach` | A button on each row. It opens a confirmation naming the network, the addresses and the aliases ([Detach](Usage-Networks#detach)) |
| `Attach to a network` | A form below the table: network, aliases, IPv4 address, IPv6 address ([Attach](Usage-Networks#attach)) |
| Shown to | Users with write access to the container, when its network mode is not `host`, `none` or `container:`. Other users see the table only |
| Permission | Detach needs write access to the container. Attach also needs write access to the network |
| Works on | Running and stopped containers |

## dockmin's own container

dockmin finds the container it runs in at start ([Instance](Administration-Instance#how-the-container-is-identified)). That container stays in every list and its page opens. Actions that would stop it, or take away what it runs on, are refused for every role, administrators included.

| Surface | Behaviour |
|---|---|
| List | Badge `This dockmin instance` beside the name. The row's checkbox is disabled and the buttons of the refused actions are not offered. A note below the table says what the badge means |
| Container page | The same badge on the summary. The action bar is replaced by `This is the container dockmin runs in. It cannot be stopped, restarted, killed, paused, removed or recreated from here.` |
| Link to Instance | Administrators see `Restart it from Administration > Instance` in the note. Other users see no link |

| Operation | Result |
|---|---|
| `start`, `unpause` | Allowed |
| `stop`, `restart`, `kill`, `pause`, `remove` | Refused, on the confirmation page too, before it names anything |
| Recreate | Refused from the confirmation onward |
| Batch | The container is listed as `protected: this dockmin instance, not changed`, left out of the posted selection, and reported `Protected` if a batch reaches it. `Protected` counts as failed |
| Detach from a network | Refused ([Networks](Usage-Networks#detach)) |
| Terminal, attach | Refused ([Terminal](Usage-Containers-Terminal#who-may-open-a-terminal)) |
| Export | Refused for every role. The `Export` button is not shown ([Export refusals](Usage-Export-Import-Containers#export-refusals)) |
| Create or recreate a container that joins its process, IPC or network namespace, takes its volumes, or mounts a named volume it has mounted | Refused for every role. The message names the volume when a volume is the cause |

- Its volumes, its Compose project and its Swarm service are protected as well: [Volumes](Usage-Volumes#dockmins-volumes), [Stacks](Usage-Stacks-Deploy#dockmins-own-stack), [Swarm](Usage-Swarm-Services#dockmins-own-service).
- When an environment cannot be read as dockmin looks for its container, the volume, Compose project and Swarm service protection stays incomplete there until a later look succeeds.
- Automations skip the container ([Automation](Operations-Automation)).
- The refusal text is in [Troubleshooting](Troubleshooting-Containers#lifecycle-action-failures). Exec and attach: [Security](Reference-Security#dockmins-own-container).

## Ownership

A container created or duplicated is owned by its creator. [Access control](Usage-Access-Control#authorisation-model) holds the rules; administrators see every container whatever its control.

| Event | Access control |
|---|---|
| Create, duplicate | The new container is put under a resource control owned by its creator, in the same operation. The access level is `write`. No other user or team is granted anything |
| Saving the control fails | The container is kept. The page shows `Created, but its access settings could not be saved.` The default access policy for uncontrolled objects applies |
| Create, duplicate: volumes Docker makes for the container | Anonymous volumes, and named volumes that did not exist, each get their own control owned by the creator. It is not a copy of the container's control ([Volumes](Usage-Volumes#access)) |
| Recreate | The control moves to the new container. No volume is claimed ([Recreate](Usage-Containers-Recreate-and-Duplicate#recreate)) |

## Subpages

| Page | Content |
|---|---|
| [Lifecycle](Usage-Containers-Lifecycle) | Start, stop, restart, kill, pause, unpause, remove, batch actions, busy containers |
| [Logs and stats](Usage-Containers-Logs-and-Stats) | Readings, charts, log selection, live output, download |
| [Terminal](Usage-Containers-Terminal) | Terminal and attach |
| [Files](Usage-Containers-Files) | Browse and download container files |
| [Create](Usage-Containers-Create) | Create a container |
| [Recreate and duplicate](Usage-Containers-Recreate-and-Duplicate) | Duplicate and recreate |
| [Troubleshooting](Troubleshooting-Containers) | Messages and fixes |

## See also

- [Environments](Usage-Environments)
- [Access control](Usage-Access-Control)
- [Networks](Usage-Networks)
- [Stacks](Usage-Stacks)
- [Export and import of containers](Usage-Export-Import-Containers)
- [Automation](Operations-Automation)
