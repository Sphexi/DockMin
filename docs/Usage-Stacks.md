A stack is one Compose file, its variables and its companion files, stored by dockmin and deployed to one environment. This page covers the Compose stack list, statuses, access, removal and projects that are not managed here.

## Stack list

The list shows every Compose stack the viewer may see in the environment. Create, adopt and import start from it.

| Item | Value |
|---|---|
| Columns | Stack, Status, Last operation, Origin, Actions |
| Filter | `Name contains`. `Reset` clears it |
| Buttons | `Create stack` for users who may create a stack in the environment |
| Not listed | Swarm stacks ([Swarm stacks](Usage-Stacks-Swarm)) |

The Stacks count of the environment list counts a name once, whichever kind or kinds of object carry it ([Environments](Usage-Environments)). The `Stacks` card of the environment page counts managed stacks only, Compose and Swarm apart.

### Stack kinds

| | Compose stack | Swarm stack |
|---|---|---|
| Environment | Any | Swarm manager ([Swarm](Usage-Swarm)) |
| Deployed by | The Docker Compose v2 CLI, run against the environment's Docker host | Engine API calls made by dockmin. The Compose CLI only resolves the file |
| Creates | Containers, networks, volumes | Services, networks, configs, secrets |
| Name grammar | Lower case only ([Stack names](Usage-Stacks-Compose-File#stack-names)) | Case kept ([Swarm stacks](Usage-Stacks-Swarm#stack-names)) |
| JSON API | Yes ([JSON API](Reference-JSON-API)) | No |

| Item | Value |
|---|---|
| Identity | The environment and the stack name. The name is the key of the stack's access control |
| Content | One Compose file (at most 128 KiB), up to 100 variables, up to 20 [companion files](Usage-Stacks-Variables-and-Files#companion-files) and, for a Compose stack, up to 32 [build contexts](Usage-Stacks-Builds#build-contexts) |
| Origin | `Created here`, or `Adopted` from a project or namespace already on the host |
| Compose version | v2.32.0 or later ([Compose requirement](Usage-Stacks-Compose-File#compose-requirement)) |
| Source | Pasted or uploaded, or a commit of a Git repository ([Git](Usage-Stacks-Git)) |
| Not supported | Files outside the stack's companion files and build contexts |

One name space exists per environment. A Compose project, a Swarm stack and a Swarm namespace cannot share a name in any case.

### Stack page

The stack page has these tabs. The services table of the Overview tab has the columns `Service`, `Image` and `Containers`. Each container links to its page and shows its state and health badges as on the [container list](Usage-Containers#container-list), with a `Logs` link. `Not in the file` marks a service the file does not declare; `No container` and `{N} containers you cannot see` fill the rest.

| Tab | Content |
|---|---|
| Overview | Status, last operation, last deployed, origin, file digest, deployed file digest, resolved configuration digest, `Source` for a Git-backed stack ([Git](Usage-Stacks-Git#source-panel)), and a services table |
| Compose file | The stored file and its digest. `Edit the file` for users with write access, except for a Git-backed stack, whose file is read-only |
| Variables | Names and values of plain variables; secret variables as `Secret` with a [mask](Usage-Stacks-Variables-and-Files#secret-variables) |
| Files | The stack's [companion files](Usage-Stacks-Variables-and-Files#companion-files). Administrators also see the [build contexts](Usage-Stacks-Builds#build-contexts) |
| Logs | [Stack logs](Usage-Stacks-Deploy#stack-logs) |
| Automation | The stack's automation panel ([Deploy](Usage-Stacks-Deploy#automation-and-activity-panels)) |
| Access | The stack's access control. Administrators only ([Access control](Usage-Access-Control)) |

- Users with write access to the stack see `Edit`, `Redeploy`, `Remove`, `Start`, `Stop` and `Restart`. `Start` is hidden while the stack is running and `Stop` while it is stopped. `Restart` is hidden for [dockmin's own stack](Usage-Stacks-Deploy#dockmins-own-stack).
- Administrators also see `Forget` and `Export`.
- The status badge, `Changed since the last deploy` and the origin sit beside the buttons.

![Overview tab of an adopted Compose stack with two services](images/Usage-Stacks-1.webp)

## Statuses

The list and page show the state of the project's containers on the host when the page loads, read with one container list request:

- `Running`: every container runs.
- `Partly running`: some containers run.
- `Stopped`: none runs, or a stack recorded as running has no containers. A stack with no containers otherwise keeps its recorded `Error` or `Not deployed`.
- Host unreachable: the status recorded when the last operation ended.
- `Start`, `Stop` and `Restart` follow the status shown.
- The JSON API returns the recorded status.

| Status | Label | Recorded when |
|---|---|---|
| `active` | Running | After deploy, redeploy, start, stop or adopt: every container of the project runs |
| `partial` | Partly running | Some containers run |
| `inactive` | Stopped | None runs, or the project has no containers |
| `error` | Error | An operation failed, was interrupted or ended with an unknown result after it began to change the host |
| `unknown` | Not deployed | No operation has run. Also `Unknown` where an operation is recorded |

| Last operation | Values |
|---|---|
| Operation | `deploy`, `redeploy`, `start`, `stop`, `adopt`, `remove` |
| Outcome | `succeeded`, `failed`, `was interrupted`, `ended with an unknown result` |

The list shows the operation with the outcome and its age, and `None yet` before any operation.

### Changed since the last deploy

The list, the stack page and the redeploy confirmation show `Changed since the last deploy` when the stored inputs differ from the inputs last deployed.

| Compared | Differs when |
|---|---|
| The Compose file | The SHA-256 of the stored file differs from the deployed file's, or the stack has never been deployed |
| The inputs | The stack's inputs digest differs from the deployed inputs digest |

| Part of the inputs digest | Contributes |
|---|---|
| A plain variable | Its name and value |
| A secret variable | Its name and its token, which changes each time a value is saved for it. The value is not hashed |
| A plain file | Its name and the SHA-256 of its content |
| A secret file | Its name and its token, which changes with every write of content. The content is not hashed |
| A build context | Its name, ignoring case, and the SHA-256 of its stored archive. Added only when the stack has a context |

- A plain variable set back to its deployed value, or a plain file given back its deployed content, reads unchanged.
- A secret variable or file that is given a value reads changed, even when the value is the same.
- A create followed by its first deploy leaves the stack unchanged.
- The container updater skips a stack that has changes not yet deployed ([Automation](Operations-Automation-Container-Updater)).

## Access and ownership

Viewing a stack needs sight of the environment ([Environments](Usage-Environments)). A stack is a controlled object keyed by its name. Visibility follows [Containers](Usage-Containers#visibility). A stack that does not exist and a stack the user may not see look the same. Roles and the Access tab: [Access control](Usage-Access-Control).

| Operation | Administrators | Standard users, remote environment | Standard users, local socket |
|---|---|---|---|
| List | Every stack and every unmanaged project | Stacks they may see. No unmanaged projects | Same |
| Stack page, logs | Yes | Read access to the stack. Each container follows its own visibility. Logs come from the containers the user may read logs of | Same |
| Check a new file, create | Yes | Create access in the environment | Refused |
| Check a changed file | Yes | Write access to the stack | Refused |
| Save a changed file or variables | Yes | Write access to the stack and to every container of the project | Refused |
| Add, edit or remove a file | Yes | Write access to the stack and to every container of the project | Refused |
| Add, replace or remove a build context | Yes | Refused | Refused |
| Redeploy, start, stop, restart, remove | Yes | Write access to the stack and to every container of the project. A stack with a `build` section cannot be redeployed | Refused |
| Remove with volumes | Yes | As remove, and write access to each volume the removal deletes | Refused |
| Forget, adopt, Access tab, read from host | Yes | Refused | Refused |
| Reveal a secret variable | Yes, after re-entering their password | Refused | Refused |
| Dismiss or restore a project not managed here | Yes | Refused | Refused |
| Progress page | Every operation | Operations they started | Same |

- On a local socket environment the reach of a standard user is capped at read ([Local socket read ceiling](Usage-Access-Control#local-socket-read-ceiling)).
- The `stderr` of a failed start, stop, restart or remove is empty for a standard user.
- The file, the values of plain variables and the content of plain files are shown to everyone who can read the stack. Keep credentials in [secret variables](Usage-Stacks-Variables-and-Files#secret-variables) or secret files.

### Containers of the project

Compose acts on every container that carries the project label, whatever its own access control.

| Rule | Value |
|---|---|
| Standard user: save, pull, add, edit or remove a file, redeploy, start, stop, restart, remove | Refused unless every container of the project is visible and writable to the user: `You cannot change every container in this stack.`. The page reads `You cannot change every container of this stack` |
| Any user | Refused as busy while an action runs on any container of the project ([Locks and busy](Usage-Stacks-Deploy#locks-and-busy)) |
| Administrators | Not restricted |

### Ownership

| Event | Access control |
|---|---|
| Create | The stack is put under a resource control owned by its creator, administrators included, with access level `write`. Nothing is granted to anyone else |
| Create over a stale control | A control left by a stack that no longer exists, with no project or Swarm namespace of that name on the host, is replaced |
| Adopt | The administrator becomes the owner. An existing control on the name is kept |
| Redeploy, start, stop, restart | The control stays. Recreated containers carry the same project label, so users with access keep seeing them |
| Remove, forget | The control is deleted |
| Access tab | Administrators create, change and delete the control |

- A control has one access level. The owner, each granted user and team, and everyone when the control is public hold that level. Lowering the control to `read` lowers the owner to `read`.
- A control set to administrators only hides the stack from its owner.
- The owner of a stack in a local socket environment holds at most `read` unless the owner is an administrator.
- A Swarm namespace created outside dockmin whose name differs from a Compose stack's name only in case shares the stack's access control ([Swarm](Usage-Swarm#access-and-ownership)).

The containers, networks and volumes of a project are listed to whoever may see the stack, unless they have a control of their own. After each deploy, redeploy, start, stop, restart and adopt, the stack's member objects are refreshed from the host.

## Remove a stack

Remove takes the project's containers and networks down and deletes the stack. It needs write access.

1. Open the stack and choose `Remove`.
2. Read the confirmation `Remove stack {name} from {environment}?`. It lists `Containers that are deleted`, `Containers that are kept` (orphans) and `Networks that are deleted`.
3. Choose `Remove stack`. The progress page shows the Compose resources and the result.
4. For volumes or orphan containers use `Also delete its volumes...` or `Force remove stack...`.

| Item | Value |
|---|---|
| Command | `down`, with `--remove-orphans` when chosen. Never `--volumes`, never `--rmi` |
| Deleted | Containers and networks of the project |
| Never deleted | Images |
| Kept | Volumes, unless the volumes path is chosen |
| Confirmation | The project's containers the user may see (at most 200, then `and N more containers not listed` and a count of others) and its networks |
| Orphans | Containers that carry the project label but belong to no service in the file are kept. The confirmation lists them under `Containers that are kept` |
| Force remove | `Force remove stack...` also deletes the orphans, listed under `Also removed: containers no service in the file defines`. `Remove stack without forcing` returns to the plain confirmation |
| After the command | The stack row, its variables, files and access control are deleted; the working copy is removed |
| Failure | The stack stays with status `error` and last operation `remove`. Remove it again |
| Changed since the confirmation | Refused: `This stack changed since you reviewed it; nothing was changed.` Reopen the confirmation |

### Volumes that are kept

| Item | Value |
|---|---|
| Which | Every volume that carries the project's label and remains after the command |
| Data | Stays on the host |
| Access | Each such volume with no control of its own gets a copy of the stack's control: the same owner, visibility, access level and grants. A volume that already has a control keeps it. A stack with no control copies nothing |

### Remove with volumes

`Also delete its volumes...` opens the page `Remove stack and volumes`, a separate confirmation headed `The data in these volumes is deleted`. The button reads `Remove stack and delete N volumes`.

| Item | Value |
|---|---|
| Volumes listed | The volumes the project creates, by resolved name, read by resolving the stored file. External volumes are never listed |
| Anonymous volumes | Volumes that an image declares are not in the file. They are not listed or removed. Remove them from the volumes page or by prune ([Volumes](Usage-Volumes)) |
| Table | Volume, driver, result `Deleted` or `Kept` with the reason |
| Kept: `It does not belong to this stack.` | The volume has no `com.docker.compose.project` label equal to the stack name |
| Kept: `It has its own access control.` | The volume has a control of its own |
| In use | A volume that a container outside the stack mounts is kept when Docker refuses its removal |
| Deleted | After `down` finishes, each listed volume is removed through the Engine, without force. Each is read again immediately before removal; one that lost its label or gained a control is kept |
| Standard users | Need write access to each volume to be deleted. Otherwise the page reads `You cannot change {N} of the volumes marked Deleted, so volumes cannot be removed with this stack.` and offers `Remove stack without volumes` |
| Nothing to delete | When no listed volume is deleted, the page offers only `Remove stack without volumes` |

## Forget a stack

Forget deletes dockmin's record of a stack and leaves the host unchanged. Administrators only.

1. Open the stack and choose `Forget`.
2. Read the confirmation `Forget stack {name} on {environment}?`. It states the number of project containers found on the host.
3. Choose `Forget stack`. The list shows `Stack forgotten. Its containers are still on the host.`
4. The project appears under [Projects not managed here](#projects-not-managed-here).

| Item | Value |
|---|---|
| Deleted | The stack row, its variables and files, its access control, its working copy |
| Host | Containers, networks and volumes are untouched and appear as an unmanaged project |
| Use | A host that is gone or cannot be reached |

## Projects not managed here

The stack list of an administrator ends with the section `Compose projects not managed here`.

| Item | Value |
|---|---|
| Who | Administrators. A standard user's list has no such section |
| Shown on | The first page of the list, when no filter is set |
| Project | A `com.docker.compose.project` label on a container, network or volume of the host, with no managed stack of that name. Names are folded |
| Columns | Project, Containers, Services, Actions |
| Limit | 200 projects |
| Host not readable | `The Compose projects on the host could not be read.` |
| Empty | `Every Compose project on the host is managed here.`, with `or dismissed` while dismissed entries are hidden |

`Adopt` is offered where the name fits the stack grammar ([Adopt](Usage-Stacks-Adopt)).

### Leftovers only

A project with no container, and at least one volume or network that carries its label, is leftovers only.

| Item | Value |
|---|---|
| Shown | `No containers. Left behind: {N} volumes, {N} networks` |
| Listed | Volumes, with the time each was created, and networks, by name: at most 20 of each, then `and {N} more not listed`. Each links to its page |
| A project with containers | `{N} of {M} running`. It lists no leftovers and cannot be dismissed |
| Actions | `Adopt` where the name fits the stack grammar, `Dismiss`, and `Restore` on a dismissed entry |

### Dismiss

`Dismiss` takes a leftovers-only project out of the list. It changes nothing on the host. Administrators only.

1. Find the leftovers-only project under `Compose projects not managed here`.
2. Choose `Dismiss`. The list answers `Entry dismissed. It stays out of the list until dismissed entries are shown.`
3. To bring it back, choose `Show dismissed`, then `Restore`.

- The host is read again when the form is posted. The objects found must match the ones the page showed, all volumes and networks of the project, not only those listed.
- A refusal shows its message above the list: the project gained a container, its objects changed, or it holds more than 500 objects. The messages are in [Stack troubleshooting](Troubleshooting-Stacks#deploy-errors).

### Dismissed entries

| Item | Value |
|---|---|
| Hidden | A dismissed project is left out of the list while its dismissal applies |
| Count | `{N} dismissed entries are hidden.` with `Show dismissed`, for administrators |
| Show dismissed | The list holds only the dismissed projects, each with the chip `Dismissed`, the time and the username. The line reads `Showing {N} dismissed entries.` with `Hide dismissed` |
| Applies | The project has no container, and every volume and network that carries its label is one the dismissal named. Fewer objects than were named still apply |
| Stops applying | A container carries the label, or a volume or network the dismissal did not name does. A volume created again under the same name is a new object, and so is a network with a new id |
| After it stops | The project is in the ordinary list again with the note `Dismissed earlier; it has changed since`, and `Dismiss` is offered again |
| `Restore` | Shown on a dismissed entry and on one that has changed. The list answers `Entry restored. It is in the list again.` |
| Create, adopt | Creating or adopting a stack of the name removes its dismissal |
| Environment deleted | Its dismissals are deleted with it |
| Adopt everything | Dismissed entries are not reviewed or adopted ([Environments](Usage-Environments-Adopt-Everything)) |

## Subpages

| Page | Content |
|---|---|
| [Compose file](Usage-Stacks-Compose-File) | Compose requirement, stack names, create, editor, standard user restrictions |
| [Compose file checks](Usage-Stacks-Compose-File-Checks) | Checks, refused constructs, collisions |
| [Variables and files](Usage-Stacks-Variables-and-Files) | Variables, secret variables, companion files, image credentials |
| [Git](Usage-Stacks-Git) | Stacks from a Git repository: reference kinds, pull, source, detach, sync |
| [Builds](Usage-Stacks-Builds) | Image builds from build contexts |
| [Deploy](Usage-Stacks-Deploy) | Deploy, redeploy, save, start, stop, restart, logs, progress |
| [Adopt](Usage-Stacks-Adopt) | Adopt a project started outside dockmin |
| [Swarm stacks](Usage-Stacks-Swarm) | Stacks of a Swarm environment |
| [Export and import of stacks](Usage-Export-Import-Stacks) | Export and import archives |
| [Stack troubleshooting](Troubleshooting-Stacks) | Messages, causes and fixes |

## See also

- [Compose file](Usage-Stacks-Compose-File)
- [Stack troubleshooting](Troubleshooting-Stacks)
- [Templates](Operations-Templates#create-a-stack-from-a-template)
- [Access control](Usage-Access-Control)
- [Limits](Reference-Limits-Stacks#compose-stack-limits)
