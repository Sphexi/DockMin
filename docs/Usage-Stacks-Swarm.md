Swarm stacks on a Swarm manager: names, the stack list and page, access and ownership, statuses, logs, dismissing namespaces and reconstructing a stack from the cluster.

## Swarm stacks

A Swarm stack is deployed to a Swarm manager as services, networks, configs and secrets. dockmin runs `config` through the Docker Compose CLI to resolve the file, then creates, updates and removes every object itself through the Docker Engine API. The Docker stack deploy command and Compose `up` are never run for a Swarm stack. Services, tasks, nodes, configs and secrets as objects: [Swarm](Usage-Swarm).

| Item | Value |
|---|---|
| Environment | A Swarm manager ([Swarm](Usage-Swarm)). A standalone host, a Swarm worker, an environment never contacted and an environment the user cannot see have no Swarm stack pages, for every role, and no call reaches the host |
| Identity | The environment and the stack name. The name keeps its case |
| Compose command | `config --format json --profile '*'`. No other Compose command runs |
| Operations | Create, save, deploy, redeploy, remove, forget, adopt. There is no start, stop or scale; scale a service from its page ([Swarm services](Usage-Swarm-Services#scale)) |
| Interface | Server-rendered pages. There are no JSON routes |
| Variables | As for Compose stacks: [Variables](Usage-Stacks-Variables-and-Files#variables) and [Secret variables](Usage-Stacks-Variables-and-Files#secret-variables) |
| Files | As for Compose stacks: [Companion files](Usage-Stacks-Variables-and-Files#companion-files), with the differences in [Stack files](Usage-Stacks-Swarm-Compose-File-Resources#stack-files) |
| Compose file | Pasted or uploaded, under the intake rules of [Editor](Usage-Stacks-Compose-File#editor) and the YAML rules of [Checks](Usage-Stacks-Compose-File-Checks#checks) |
| Deadline | `DOCKMIN_COMPOSE_TIMEOUT_SECONDS` covers every Engine call of one deploy, redeploy or remove, counted from the start of the sequence |
| Working copy | `stacks/{token}/compose.yaml` beneath the data directory, as for Compose stacks ([Files on the server](Troubleshooting-Stacks#files-on-the-server)), with the companion files `config` reads. Only `config` reads them |

## Stack names

| Rule | Value |
|---|---|
| Grammar | 1 to 63 characters from `A-Z`, `a-z`, `0-9`, `-`, `_`; the first is a letter or digit. Leading and trailing whitespace is trimmed first |
| Other input | Refused, never changed. The form keeps what was typed |
| Case | Kept. `Shop` is the name; every object is named from it as typed |
| Identity | Names compare case-insensitively. `Shop` and `shop` are the same stack, the same lock and the same access control. A name that folds to a managed stack's name reaches that stack, whatever its spelling |
| Unique | One name space per environment, shared with Compose stacks, Compose projects and Swarm namespaces |
| In use | A stack of either kind whose name folds to it; any Compose project on the host; any service, config, secret or network labelled with it as a namespace; any container or volume on the host carrying either label |
| Host unreadable | A name that cannot be checked in full is not free: the create is refused as a host failure |
| Existing control | A refused create changes no access control. A control on a name that no stack, project, namespace or labelled object uses is replaced by the creator's |
| Rename | Not possible |
| `name:` in the file | Ignored |
| Namespace with a `.` | Created outside dockmin. Listed and readable, cannot be adopted |

The refusal messages are in [Swarm stack errors](Troubleshooting-Stacks#swarm-stack-errors).

## Stack list and page

The list is titled `Swarm stacks`, under the environment.

| Item | Value |
|---|---|
| Rows | Every managed Swarm stack the user may see, merged by name with the namespaces the cluster reports |
| Columns | Namespace, State, Last operation, Services, Configs, Secrets, Networks, Actions |
| State | A managed stack shows its [status](#statuses). A namespace that is not managed shows `Not managed` and `Not managed here` |
| Managed with no objects | Listed from its record, with counts of 0 |
| Compose twin | A namespace whose name folds to a Compose stack's reads `Shares its access control with Compose stack {name}.` and cannot be adopted |
| Several spellings | `Also spelled {names}` |
| Name the page cannot open | The name is shown as text with `Its name is not one this page can open.` |
| Leftovers only | A namespace that is not managed and has no service, counting services the user may not see. The row reads `No services. Left behind: {N} configs, {N} secrets, {N} networks, {N} volumes visible on this manager`, naming the kinds present |
| Leftovers listed | Configs, secrets and networks the user may see, and the volumes visible on the manager that carry the namespace label. Each links to its page. `The volumes on this manager could not be read.` when the volumes cannot be listed |
| Dismissed | `{N} dismissed entries are hidden.` with `Show dismissed` above the table, shown to every user who sees the list |
| Show dismissed | The list holds only dismissed namespaces, each with the chip `Dismissed`, the time and the username. `Hide dismissed` returns |
| Actions | `Details`; `Adopt` for administrators where [offered](Usage-Stacks-Swarm-Lifecycle#adopt); `Dismiss` and `Restore` for administrators ([Dismiss a namespace](#dismiss-a-namespace)) |
| Create | `Create stack` for users who may create |
| Filter | `Name contains` |
| Order | By name, folded. The Namespace, State, Last operation and Services headers sort the list |
| Compose list | On a Swarm environment it reads `Swarm stacks are listed under Swarm stacks. This list shows Compose stacks only.` |

The list shows at most 500 rows; the notice names the count and says to narrow the filter. At most 20 of each leftover kind are listed, then `and {N} more not listed`.

## Stack page

| Tab of a managed stack | Content |
|---|---|
| Overview | Status, last operation, last deployed, origin, the file, deployed file and resolved configuration digests; services of the file (`Service`, `Mode`, `Tasks`, `State`, `Image`); `Services not in the file` |
| Overview, objects | Networks, configs and secrets the user may see, and a count of those hidden |
| Compose file | The stored file and its digest |
| Variables | Names and the values of plain variables. A secret variable reads `Secret`, shows its mask and offers `Reveal` to administrators ([Reveal a secret variable](Usage-Stacks-Variables-and-Files#reveal-a-secret-variable)) |
| Files | The stack's [companion files](Usage-Stacks-Variables-and-Files#companion-files), with `Add file`, `Edit` and `Remove` for users with write access. A secret file reads `Set` |
| Logs | The merged output of the stack's services ([Logs](#logs)). A namespace that is not managed has this tab too |
| Automation | The rules whose target is the stack ([Per-object panel](Operations-Automation-Per-Object-Panel)). A namespace that is not managed has no such tab |
| Access | Administrators: the stack's control ([Access and ownership](#access-and-ownership)) |

A namespace that is not managed shows the tabs `Overview`, `Logs` and `Access`. Its Overview lists `Stack name`, `Spellings`, and the `Services`, `Configs`, `Secrets` and `Networks` the user may see, and an administrator sees `Adopt stack` there when adoption is offered.

- A job service's `Tasks` reads `{completed} of {desired} completed`, or `{completed} completed` when Docker reports no desired tasks. Its `State` reads `Completed`, `Running` or `Not complete`.
- `Edit`, `Redeploy` and `Remove` are shown to users with write access to the stack. `Forget` is shown to administrators.
- The file, the values of plain variables and the content of plain files are shown to everyone who can read the stack. Keep credentials in [secret variables](Usage-Stacks-Variables-and-Files#secret-variables) or [secret files](Usage-Stacks-Variables-and-Files#secret-files).
- Until the first redeploy of an adopted stack, a notice reads `This stack was adopted from objects created outside dockmin, and nothing has been deployed from its file yet. The first redeploy replaces the running tasks of every service, replaces configs and secrets that the Docker command line named, and removes the old ones. The redeploy confirmation names each one.`
- When the cluster cannot be read, the page lists only the services the file declares.
- The Automation tab offers `Pause`, `Resume`, `Add to new automation` and `Add this stack to an existing automation` where allowed, for automations whose type acts on Swarm stacks ([Automation](Operations-Automation)).
- Administrators see an activity panel on the Overview, Automation and Access tabs: `Recent activity`, `Automated actions` and `Access changes` ([Panels](Usage-Stacks-Deploy#automation-and-activity-panels)).

## Access and ownership

Viewing needs sight of the environment ([Environments](Usage-Environments)). A stack that does not exist and a stack the user may not see look the same. Roles and rules in general: [Access control](Usage-Access-Control#roles).

| Operation | Administrators | Standard users, remote environment | Standard users, local socket |
|---|---|---|---|
| List, stack page | Every stack and namespace | Stacks they may read; members by their own visibility | Same |
| Logs tab, live stream, download | Yes | Stacks they may read; lines only from the services they may see | Same |
| Check a new file, create | Yes | Create access in the environment | Refused |
| Check a changed file, save, redeploy, remove | Yes | Write access to the stack and to every member | Refused |
| Add, edit or remove a file | Yes | Write access to the stack and to every member | Refused |
| Forget, adopt, Access tab | Yes | Refused | Refused |
| Read from the cluster, adopt as is | Yes | Not available | Not available |
| Reveal a secret variable | Yes, after re-entering their password | Not available | Not available |
| Dismiss or restore a namespace | Yes | Not available | Not available |
| Progress page and stream | Every operation | Operations they started | Same |

Ownership by event:

| Event | Access control |
|---|---|
| Create | The stack is put under a control owned by its creator, administrators included, at access level `write`. Nothing is granted to anyone else. A control on the name that nothing uses is replaced |
| Adopt | The administrator becomes the owner. An existing control is kept |
| Redeploy | The control stays |
| Remove | The control is deleted and copied to what stays ([Remove](Usage-Stacks-Swarm-Lifecycle#remove)) |
| Forget | The control stays |
| Access tab | Administrators create, change and delete the control |

- The services, configs, secrets and networks of a stack have no access control of their own. They inherit the stack's through the `com.docker.stack.namespace` label ([Swarm](Usage-Swarm#access-and-ownership)). Volumes the tasks create on the manager inherit it through the mount's label.
- A control set on a member from its own page wins over the stack's.
- A task's container inherits its service's own control, at read access at most ([Visibility and inheritance](Usage-Swarm#visibility-and-inheritance)).
- After each deploy, redeploy and adopt, the stack's list of member objects is refreshed from the cluster. It is used for display.

## Statuses

| Status | Label | Recorded when |
|---|---|---|
| `active` | Deployed | A deploy or redeploy finished: every specification was accepted |
| `partial` | Partly deployed | An operation was interrupted after it began to change the cluster |
| `error` | Error | An operation failed, or ended with an unknown result, after it began to change the cluster |
| `unknown` | Not deployed | No operation has run. `Unknown` after adopt, before the first deployment |

- A status says that Docker accepted the specifications. Swarm converges afterwards; read running and desired counts on the stack page.
- The status is not updated by changes made to the services elsewhere.
- Last operation: `deploy`, `redeploy`, `adopt`, `remove`. Outcome: `succeeded`, `failed`, `was interrupted`, `ended with an unknown result`.
- `Changed since the last deploy` is shown by the rule of [Statuses](Usage-Stacks#statuses).

## Logs

The Logs tab merges the logs of the stack's services. It follows the [Compose stack logs](Usage-Stacks-Deploy#stack-logs), with the differences below. The same tab is on a namespace that is not managed.

| Item | Swarm stack |
|---|---|
| Needs | Read access to the stack, and an environment that is an active Swarm manager |
| Members | The services of the namespace that the user may see, ordered by service name ignoring case |
| Not shown | `N services not shown.` for services the user may not see. `N more services are not shown; filter by service.` past 20 services |
| Empty | `This stack has no service to read logs from.` `You can read the logs of none of this stack's services.` |
| Reader | The service log reader ([Swarm services](Usage-Swarm-Services#service-logs)). Docker applies `tail` to each task, and the merged tail keeps at most services × `tail` lines |
| Prefix | `<service>.<slot>` for a replicated service, `<service>.<node host name>` for a global one, `<service>.-` when the slot or node is unknown. A line from an unlabelled task, or with no task, shows the service name |
| Follow | Every service is followed. A service with no tasks adds no lines |
| Failed read | A service whose read fails shows `[output of <service> could not be read]` |
| Services filter | The values are service names, such as `shop_web` |
| Download, NDJSON | The service record of the [log format](Reference-Log-Format) |
| Download, filename | `{namespace}-{UTC time}.log` or `.ndjson` |
| Reconnect | A line stamped at or before the resume point that reaches Docker after the reconnect is not delivered by the live view |

## Dismiss a namespace

`Dismiss` on the Swarm stack list takes a namespace that is not managed and holds no service out of the list. It changes nothing on the cluster. The rules of [Dismissed entries](Usage-Stacks#projects-not-managed-here) apply, with these differences.

| Item | Value |
|---|---|
| Who | Administrators for `Dismiss` and `Restore`. `Show dismissed` is shown to every user who sees the list |
| Leftover | A config, a secret or a network that carries the namespace label |
| Dismissal names | The configs, secrets and networks found when the form is submitted. Volumes are not named: the volumes visible on the manager are shown but never covered |
| Refused | A namespace with a service. The namespace of a managed Swarm stack, and one the cluster holds nothing under, are not found. An environment that is not a Swarm manager is not found |
| Host not readable | The page `Dismiss entry` with the reason, and `Back to Swarm stacks` |
| Stops applying | A service carries the namespace label, or a config, secret or network the dismissal did not name does |
| Detail page | A dismissed namespace shows `Dismissed` with the time and the username, and `Restore` for administrators. A namespace with no service shows `Volumes visible on this manager`, or `None.` |
| Create, adopt | Creating or adopting a Swarm stack of the name removes the dismissal |
| Recorded | `stack_dismissed`, `stack_dismissal_cleared` with `stack_kind` `swarm` |

## Reconstruct a stack from the cluster

`Reconstruct from the cluster` on the Adopt page of a namespace that is not managed writes the stack's file from the specifications of its services, networks, configs and secrets. Nothing is stored and nothing on the cluster changes. The adoption steps are in [Adopt](Usage-Stacks-Swarm-Lifecycle#adopt).

| Item | Value |
|---|---|
| Who | Administrators. For a standard user the reconstruct and adopt-as-is actions do not exist |
| Environment | A Swarm manager ([Swarm environments](Usage-Swarm#swarm-environments)) |
| Read | The specification of each service, config, secret and network carrying the namespace label (compared case-insensitively), the content of each config, and each network a service attaches to, whether or not it carries the label |
| Lock | The stack's lock, action `read` ([Progress and locks](Usage-Stacks-Swarm-Lifecycle#progress-and-locks)) |
| Recorded | One `stack_files_read` row for each reconstruction, with `kind` `swarm` and `file_source` `reconstructed` |
| Result | The page and the held result of [The result](Usage-Stacks-Adopt#result), with `Reconstruct from the cluster` and `Adopt as is` in place of `Read from host` |

| Object | Written as |
|---|---|
| Service | `services.{key}`. `{key}` is the service name without the `{namespace}_` prefix of its own label's spelling. Every field of the specification is written as the Compose key that the [translation of the Compose file](Usage-Stacks-Swarm-Compose-File#translation-of-the-compose-file) reads back |
| Network carrying the namespace label | `networks.{key}`, the name without the prefix. Driver options, labels and address pools are written as the cluster holds them |
| Any other network | `external: true`, with `name` where it differs from the key |
| Volume a service mounts with the namespace label in its options | `volumes.{key}`, the name without the prefix, with its labels and driver options |
| Any other volume | `external: true` |
| Config carrying the namespace label | `configs.{key}` with `file: ./config-{key}`. `{key}` drops the content digest suffix of the name. The content is stored as a plain companion file named `config-{key}` (`-{N}` on a collision) |
| Any other config | `external: true` |
| Secret | `secrets.{key}` with `external: true` and `name` set to the secret's full name. `{key}` drops a trailing 12-character token. A secret's value cannot be read and is not stored |
| Environment values | A value whose name matches the [secret names](Usage-Stacks-Variables-and-Files#environment-and-label-files) becomes a secret stack variable, written `${NAME}`, under the naming rules of the [generated file](Usage-Stacks-Adopt#generated-file) |
| Image references | Written without their digest pin |
| `$` | A literal `$` in any written value is written `$$` |

Left out because the Engine fills them in: default isolation, the container runtime, placement platforms and the force-update counter. A job service is written back as `replicated-job` or `global-job`, and a templated config as `template_driver: golang`. Losses listed on the result page:

- Comments, anchors and the original layout.
- Image digests.
- Fields the Engine fills in.
- Secret values; secrets are references to the existing objects.
- Network address pools, written as the cluster holds them.

On the first redeploy after `Adopt as is`, each config is created as `{stack}_{key}_{digest}`, the digest being the first 12 hexadecimal digits of the SHA-256 of its content. A namespace deployed by dockmin already holds these names and keeps them. A namespace deployed by the Docker command line holds names with no suffix: the services are pointed at the new names and the old configs are removed once no service uses them. Secrets are kept by name and their values stay in the cluster.

## When a file is needed

The result page shows the reason and the path. The paste form stays available.

| Reason | Cause |
|---|---|
| `no_translator_row` | A field of a service, network or config has a value and no Compose equivalent. The path names the Engine field, such as `services.web.TaskTemplate.Placement`. A zero or empty value is not a field |
| `no_services` | No service carries the namespace label |
| `name_without_namespace` | A service name does not start with the stack name |
| `network_unresolved` | A network a service attaches to cannot be found |
| `config_unreadable` | A config's content cannot be read or is empty |
| `image_missing` | A service has no image |
| `duration_out_of_range` | A duration the translation would refuse |
| `secret_value_unusable` | An environment value with a secret name holds several lines or is over 8 KiB. The value is never shown |
| `inspect_mismatch` | The cluster answered for another object |
| `invalid`, `too_large`, `refused_construct`, `invalid_compose` | The text, a config file or a variable fails the [Swarm stack checks](Usage-Stacks-Swarm-Compose-File#checks), for example a config that is not UTF-8 text |

- `no_translator_row` also covers plugin runtimes, a network driver other than `overlay`, an ingress network, a network's `ConfigFrom` and IPAM options, an environment entry with no value, and a name set twice.

## Subpages

| Page | Content |
|---|---|
| [Swarm stack lifecycle](Usage-Stacks-Swarm-Lifecycle) | Create, save, deploy, redeploy, remove, forget, adopt, progress and locks |
| [Swarm stack Compose file](Usage-Stacks-Swarm-Compose-File) | Names and labels, key translation, refused keys, images, standard-user restrictions, checks |
| [Swarm stack objects](Usage-Stacks-Swarm-Compose-File-Resources) | Networks, volumes, configs and secrets, stack files, existing objects, port collisions |

## See also

- [Stacks](Usage-Stacks)
- [Swarm](Usage-Swarm)
- [Swarm services](Usage-Swarm-Services)
- [Export and import of Swarm stacks](Usage-Export-Import-Stacks-Swarm)
- [Stack troubleshooting](Troubleshooting-Stacks#swarm-stack-errors)
