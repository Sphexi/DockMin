Volumes are listed and managed per environment. The list and the volume page are read from the host when the page opens. Nothing is cached, and volume contents are not browsable. Export and import are on [Export and import of volumes](Usage-Export-Import-Volumes).

## Access

Viewing needs sight of the environment ([Access](Usage-Environments#access)). A standard user without it sees nothing of the environment's volumes.

A volume is identified by its name. Visibility follows the order in [Visibility](Usage-Containers#visibility): the volume's own resource control, then the control of its stack, then the default access policy for uncontrolled objects. A volume belongs to a stack when it carries the label `com.docker.compose.project` or `com.docker.stack.namespace`.

| Action | Administrators | Standard users |
|---|---|---|
| List, volume page | All volumes | Volumes they may see. Any other name is reported as not found, as is a name that does not exist |
| Create | Any driver and driver options | Remote environments they hold a grant on; driver `local` and no driver options |
| Remove | Yes | Write access to the volume |
| Bulk remove | Yes | Volumes they hold write access to. The others are counted and left out |
| Remove with its containers | Yes | Write access to the volume and to every container that uses it |
| Prune | Yes | No |
| Export, import | Yes. A volume that dockmin's own container mounts cannot be exported | No |
| Assign owners | Yes | No |
| Access tab | Yes | No |

- A volume the user may read but not change shows no `Remove` button.
- On a local socket environment a standard user has read access at most ([Local socket read ceiling](Usage-Access-Control#local-socket-read-ceiling)). Create, remove and bulk remove are refused, and no volume qualifies for a bulk removal.

| Withheld from standard users | Shown to administrators |
|---|---|
| Mount point (`Not shown for your role`) | Yes |
| Driver options (`Not shown for your role`) | Yes. Values are scrubbed of embedded secrets, including `user%password` and `user:password@host` forms. A secret-named key shows `Redacted` |
| Values of secret-named label keys (`Redacted`) | Yes |
| Names of containers they may not see | Yes. The `Used by` count includes every container on the host |

## Volume list

| Item | Value |
|---|---|
| Columns | Select, Name, Driver, Created, Stack, Used by, Actions |
| Name | An anonymous volume shows its first 12 characters, with the full name as the cell's title |
| Badges | `Anonymous` for an anonymous volume. `In use by dockmin` for a volume the container dockmin runs in has mounted ([dockmin's volumes](#dockmins-volumes)) |
| Select | A checkbox on each volume the user may remove, for [bulk removal](#bulk-removal). Disabled on a volume marked `In use by dockmin`. Shift-click ticks a range of enabled boxes |
| Actions | `Details` for everyone. `Remove` for users with write access, except on a volume marked `In use by dockmin` |
| Count | `N volumes`, or `N volumes match these filters, of M you can see` |
| Used by | Names of up to 10 containers the viewer may see, linked. The rest, and containers the viewer may not see, are counted and not named |
| Buttons | `Create volume` for users who may create. `Assign owners` for administrators when a volume is uncontrolled. `Import volume` and `Prune volumes` for administrators. `Remove selected...` for users who may remove |

Every volume the viewer may see is listed. A container uses a volume when it has a mount of type `volume` with the volume's name, in any state. Bind mounts and tmpfs mounts do not count.

A volume is anonymous when it carries the label `com.docker.volume.anonymous` or its name is 64 hexadecimal digits. Every other volume is named.

| Filter | Match |
|---|---|
| Name contains | Case-insensitive substring of the name, at most 128 characters |
| Driver | `local`, or `other` for any other driver |
| Use | `used` or `unused` |
| Kind | `named` or `anonymous` |
| Stack | Case-insensitive exact match on the stack name, at most 128 characters |

An invalid filter value replaces the table with the message for the field.

When the host cannot be read, an error replaces the list. Messages: [Lifecycle action failures](Troubleshooting-Containers#lifecycle-action-failures).

## Volume page

| Tab | Content | Shown to |
|---|---|---|
| Overview | Name, driver, scope, kind (`Named`, or `Anonymous: created by a container without a name`), created, stack, `Used by` count, mount point, driver options, labels | Everyone. Mount point and driver options: administrators |
| Containers | Name, short id and state of the containers using the volume: up to 10 the viewer may see, then counts of the rest and of those the viewer may not see | Everyone |
| Access | Resource control | Administrators |

- A volume whose labels were cut while reading shows `Only the first labels are shown.`
- Values of driver options that look like secrets are redacted.
- `Remove` is offered to users with write access. A volume dockmin's own container mounts shows the badge `In use by dockmin` instead.
- `Export` is offered to administrators, except on a volume marked `In use by dockmin`.
- A raw inspect document is never shown.

## Create

1. Open `Create volume` on the volume list.
2. Fill `Name`. Administrators may fill `Driver` and driver options. Any user may add labels.
3. Choose `Create volume`. The volume page opens. When a field is refused, the form returns with the message beside the field.

| Field | Accepted values | Default | Effect | Who may set it |
|---|---|---|---|---|
| Name | 2 to 255 characters: letters, digits, `_`, `.`, `-`; the first is a letter or digit. Not 64 hexadecimal digits | None, required | Volume name | Everyone |
| Driver | `[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}`, such as `local` or `vieux/sshfs:latest` | `local` | Volume driver | Administrators |
| Driver options | Up to 32 key and value rows. Key: 1 to 128 characters of letters, digits, `.`, `_`, `-`; the first is a letter or digit. Value: at most 1024 characters, no control characters. A repeated key is refused | None | Driver-specific options | Administrators |
| Labels | Up to 64 key and value rows, 64 KiB in all. Key at most 255 characters. No NUL in a value | None | Labels on the volume | Everyone |

- The `local` options `type`, `device` and `o` bind a host path or mount a remote filesystem. A standard user may set no option.
- Labels with the keys `com.docker.compose.project`, `com.docker.stack.namespace` and `com.docker.swarm.service.id` are refused, whatever their case and surrounding whitespace. `com.docker.volume.anonymous` is refused as set by Docker.
- A name that exists is never adopted. dockmin checks first and refuses.
- If a volume of the name appears between that check and the create, and differs from the request in driver, options or labels, no ownership is recorded for it. The result page says so. A plain volume with identical settings that another client creates in that interval is claimed by the creator.
- A resource control left on the name by a volume that was removed outside dockmin is replaced by the new owner's.
- The new volume is put under a resource control owned by its creator ([Ownership](Usage-Volumes-Owners#ownership)).
- When the host does not answer in time the action may still complete. Check the volume list before submitting again.
- Docker's own error text is shown only to administrators, in a block headed `Docker said`. It is scrubbed, reduced to one line and cut to 300 characters, and is not written to any log line or activity row. A standard user sees only dockmin's message.

Messages: [Lifecycle action failures](Troubleshooting-Containers#lifecycle-action-failures).

## Remove

Removal deletes a volume and all of the data in it. It needs write access to the volume.

1. Open `Remove` on the volume list or the volume page.
2. Read the confirmation. When it reads `This volume is in use`, stop the containers it names and remove them, or choose `Continue to force removal`.
3. Choose `Remove volume`. The list opens with `Volume removed.`

| Item | Value |
|---|---|
| Confirmation | The environment, the volume, its driver, kind, stack, and the containers that use it |
| In use | A container in any state that mounts the volume, stopped containers included |
| In use: the confirmation | Reads `This volume is in use`. Names the containers the viewer may see, counts the rest, and offers only `Continue to force removal` |
| Changed since review | A different creation time or use count at removal refuses the removal and changes nothing |
| Lock | The volume is held for the removal ([Busy volumes](#busy-volumes)). The use is counted again before the volume is removed |
| Access control | Deleted with the volume |

### Remove with its containers

`Continue to force removal` opens a separate confirmation titled `Force remove volume`. Docker does not remove a volume that any container mounts. The force path removes those containers first, then the volume.

| Item | Value |
|---|---|
| Needs | Write access to the volume and to every container that uses it |
| Page | Lists under `Containers that would be removed first` every container that uses the volume (name, short id, state), and under `What forcing does` states what happens |
| Order | The containers in name order, one at a time, then the volume. Button: `Force remove N containers and the volume` (`container` for one) |
| Each container | Removed through the container remove action: without force and without its anonymous volumes. Each writes its own `container_removed` row |
| Stops at | The first container that is not removed. The volume is kept. Containers already removed stay removed |
| Reviewed state | The volume's creation time, the ids of all containers that use it and each container's name. Any difference refuses the whole run |
| Limit | 25 containers. A volume with no users opens the plain confirmation |

The force path does not:

- stop, kill or pause a container. A container in state `running`, `paused` or `restarting` refuses the run until it is stopped
- remove a container the user cannot change. The page counts such containers and names none
- remove the anonymous volumes of the containers it removes
- send Docker's `force` flag to the volume removal. For a volume plugin that flag makes the daemon drop the volume's record when the plugin fails to remove it, which can leave data on the host that is no longer listed
- undo a container removal when a later step fails

A refused run removes nothing. The page titled `This removal cannot go ahead` shows the reason with a `Review again` link.

The result page lists each container with its outcome, then the volume.

| Outcome per container | Meaning |
|---|---|
| `Removed` | Gone |
| `Already gone` | It was removed before the step |
| `Not found` | The container is not visible any more |
| `Not permitted` | The user's access to it ended |
| `Busy` | Another action holds the container |
| `Refused: the container is not in a state that allows it` | The container's state changed |
| `The host could not be reached` | The host did not answer |
| `Failed` | Docker refused the removal |

The page states whether the volume was removed and, for a run that ended early, why.

## Bulk removal

Bulk removal deletes several volumes in one reviewed step. It needs write access to each volume.

1. On the volume list, tick the `Select` checkbox of each volume to remove. Select 1 to 25 volumes.
2. Choose `Remove selected...`. The confirmation lists each volume and whether it is removed or kept. Nothing changes yet.
3. Choose `Remove N volumes`. The result page shows the count removed out of the count submitted and one row per volume.

| Item | Value |
|---|---|
| Confirmation | Each volume: name, driver, kind, stack, and whether it is removed or kept |
| Left out | A selected volume that does not exist, that the user may not see, or that the user may read but not change is counted and reported as left out. Its name is not given |
| In use | A volume that any container mounts is named and kept, under `Volumes in use are kept`. The confirmation names the containers the viewer may see and counts the rest. `Remove with its containers...` opens the forced confirmation of that volume |
| Force | Not available in bulk |
| dockmin's volumes | Listed under `Left out` as kept, never removed ([dockmin's volumes](#dockmins-volumes)) |
| Run | Each volume is removed on its own, in the order submitted, as [Remove](#remove) does, with its creation time and use count checked again. A refusal or failure on one volume does not stop the others |
| Rollback | None |

| Result per volume | Meaning |
|---|---|
| `Removed` | Gone |
| `Kept: in use` | A container mounts it. Stop and remove the container first |
| `Skipped: changed since you reviewed it` | The creation time or use count differs from the confirmation |
| `Skipped: busy` | Another action on the volume is in progress |
| `Already gone` | Not found, or already removed |
| `Read only` | The user can read the volume but not change it |
| `Protected` | The volume is mounted in the container dockmin runs in |
| `Unreachable` | The host did not answer |
| `Failed` | Docker refused the action, or the volume could not be removed |

The access control of a removed volume is deleted with it, as for a single removal.

## dockmin's volumes

A volume mounted in the container dockmin runs in ([dockmin's own container](Usage-Containers#dockmins-own-container)) is listed and its page opens. It is never removed from dockmin.

| Where | Behaviour |
|---|---|
| List | Badge `In use by dockmin`. No `Remove` link. The checkbox is disabled |
| Remove, remove with containers | Refused with the page `Protected`: `The volume {name} is mounted in the container dockmin runs in. It cannot be removed from dockmin.` |
| Bulk removal | Listed under `Left out` on the confirmation. Reported `Protected` if a run reaches it |
| Prune | Listed under `Kept` on the confirmation and not removed |
| Stack removal with volumes | Kept. The stack's remove-volumes page gives an administrator the reason `The container dockmin runs in has it mounted.` |
| Mounting it in another container | Refused when a container is created or recreated |
| Export | No `Export` button. The confirmation and the download are refused with the page `Protected` |

## Prune

Pruning removes unused volumes in bulk. Administrators only.

1. Open `Prune volumes` on the volume list.
2. Under `What to prune`, choose `Anonymous volumes` or `All unused volumes`, then `List the volumes`.
3. Read the list `N volumes would be removed`. For `All unused volumes`, the page states that named volumes hold data no container mounts now and that removing one deletes the data.
4. Choose `Remove N volumes`. The result page lists each volume and its outcome.

| Mode | Selects |
|---|---|
| `Anonymous volumes` | Unused volumes with the label `com.docker.volume.anonymous` and a 64-digit hexadecimal name. The default |
| `All unused volumes` | Every unused volume, named volumes included |

| Item | Value |
|---|---|
| Listing | Exactly the volumes the prune removes: name, driver, stack, created, and the anonymous badge |
| Unused | No container in any state mounts the volume |
| Limit | 100 volumes, by name. The list, its count and the button name only those. A notice gives the rest |
| Run | The candidates are read again for the chosen mode. A volume that is no longer a candidate, or whose creation time changed, is skipped |
| Removal | Each volume is removed on its own, without force. A failure does not stop the others |
| Docker prune | Docker's prune endpoint is never called |

The notice reads `N more volumes are not in this prune. Run it again afterwards for the rest.` For one volume: `1 more volume is not in this prune.`

An anonymous volume made by a daemon that does not label them is treated as named, and is selected only by `All unused volumes`.

| Result per volume | Meaning |
|---|---|
| `Removed` | Gone |
| `Skipped: changed since you reviewed it` | No longer a candidate, or recreated |
| `Skipped: a container mounts it now` | A container started using it after the review |
| `Skipped: another operation is running on it` | The volume is busy |
| `Already gone` | Removed before the step |
| `Failed` | Docker refused or the host failed |

## Busy volumes

One action runs on a volume at a time. A second is refused at once and does not wait.

| Action | Holds |
|---|---|
| Create | The volume name |
| Remove | The volume |
| Remove with containers | Each container in turn, then the volume |
| Export | The volume, from the start of the download until it ends |
| Stack export, container export | Each volume chosen, from the start of the download until it ends |
| Import | The new volume's name, from the absence check until the owner is saved |
| Stack deploy, redeploy | The name of each volume the stack's file creates |
| Stack remove with volumes | Each volume the remove deletes |

Message: `{Who} started a {action} on it {N} seconds ago and it has not finished. Wait for it to complete, then try again.` `{Who}` is `You`, `Another user` or, for administrators, the holder's name. The holders of the other object kinds follow the container busy rules on [Containers](Usage-Containers).

## Subpages

| Page | Content |
|---|---|
| [Owners and ownership](Usage-Volumes-Owners) | Assign owners to uncontrolled volumes, volume ownership, volumes of stacks |
| [Export and import of volumes](Usage-Export-Import-Volumes) | Export and import of a volume archive |

## See also

- [Containers](Usage-Containers)
- [Networks](Usage-Networks)
- [Stacks](Usage-Stacks)
- [Access control](Usage-Access-Control)
- [Limits](Reference-Limits-Networks-and-Volumes#volumes)
- [Volume events](Reference-Activity-Events-Usage#volumes)
