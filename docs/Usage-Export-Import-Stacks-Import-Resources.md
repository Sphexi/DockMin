The review of a Compose stack import decides host paths, volumes and images. The confirmation creates the volumes and the stack, and the first deployment starts. Administrators only. Overview: [Compose stacks](Usage-Export-Import-Stacks#import-a-compose-stack). Review and secret values: [Compose stack import](Usage-Export-Import-Stacks-Import).

## Host paths

A host path is a path the resolved stack uses on the host: the source of every bind mount, in short or long syntax, and the `device` of every volume that declares a `device` option and is not external. The stack file is resolved first, so variables are interpolated and `extends` and `include` are applied. A `./{name}` that names a companion file of the stack is not listed.

| Item | Value |
|---|---|
| Listed | `Host paths`: for each path, `Used by {services}`, with `volume {key}` for each volume that has the path as its `device`, and a choice |
| Choices | `Keep the path` and `Replace it with a new named volume`, followed by the volume's name once chosen and checked. None is selected. Each is required |
| Keep | The stored file is the archived file. The import creates no directory. A deployment may create the directory of a short-syntax bind that is missing, as Compose does |
| Replace, bind mount | The source becomes `hostpath-{N}`, the `bind` options of a long-syntax entry are dropped, and the volume `hostpath-{N}` is declared at the top level. The deployment creates the volume empty |
| `{N}` | Counts from 1 in the order of the paths that have a bind mount |
| Replace, volume device | The volume keeps its key. Its `driver_opts`, and a `driver` of `local`, are dropped, so it becomes a plain named volume |
| Rewrite | The change is made on the YAML nodes that change. Comments, formatting and every other value are kept as written |
| Path bound only in an extended or included file | Cannot be replaced. `Keep the path` works |
| Not decided | `Import stack` is refused until each path has a choice |
| Contents | The directory's contents are not in the archive and are not read |

Text on the review: `The stack, once its variables and any extended files are resolved, uses these paths on the host as bind mounts or volume devices. Choose what happens to each. Keeping a path leaves the file as it is, and the deployment can create the directory on the host if it is missing. Replacing it rewrites the file: a bind mount uses a new, empty named volume, and a volume's driver options are dropped. No directory is created.`

- A file that cannot be rewritten is refused as an invalid stack file.
- A bind mount of the resolved stack with no source is refused as an invalid stack file, naming the service and target.
- Messages: [Host path messages](Troubleshooting-Export-Import-Stacks-Import#stack-import-confirmation).

## Volumes

`Volumes and their data` lists each volume the import creates or fills.

| Column | Content |
|---|---|
| `Volume` | The volume's name |
| `Filled from` | The archived volume's name; `A new empty volume replacing a host path`; or `Created empty when the stack is deployed` |
| `Entries`, `Size` | Of the archived volume |
| `Declared options` | `key=value`, or `—` |

| Item | Value |
|---|---|
| Matching | An archived volume fills a declared volume when its name is the declared name, or, when the declared name is `{stack}_{key}`, when its name is `{archived stack}_{key}` |
| Not written | `Archived volumes that are not written:` lists an archived volume that no declaration claims or whose declaration names a driver other than `local` |
| No declaration | `The stack file declares no volume that this one fills.` |
| Driver other than `local` | `The stack file gives the volume a driver other than local, so its data is not written.` |
| No data in the archive | The deployment creates the declared volume |
| External volumes | Not created and not filled |
| Created with | Driver `local`, the file's own `driver_opts` and labels, and the labels `com.docker.compose.project` (the stack name) and `com.docker.compose.volume` (the volume's key in the file). Archived labels and driver options are not applied |
| Import label | Every created volume also carries the label `dockmin.import`, with a value unique to the import |
| Volume without the label | A volume Docker answers the create with that lacks the label is not the import's. It is refused as a name in use, not written to and left untouched |
| Name check | Each volume to create is checked absent on the host under its volume lock. One that exists refuses the import |
| Written | Before the stack record is stored. A helper container, created from an image already on the host and never started, mounts the volume read-write and receives the files ([Import helper](Usage-Export-Import-Volumes-Import#import-helper)) |
| Files | Written as archived: numeric owner ids and modes are kept, setuid and setgid bits are cleared, owner names are emptied. The volume's root owner and mode are not applied. Only `user.` extended attributes are applied |
| Re-validation | Each volume is read from the held file again as it is sent, under the same rules |
| Owner | No access control is written for a volume. After the first deployment the stack's volumes are member objects of the stack ([Ownership](Usage-Stacks#access-and-ownership)) |
| No data | A stack with no volume to write creates nothing before the deployment and needs no helper image |

Statements on the review:

- `Each volume with data is created before the stack is deployed, labelled as the stack's own, and written as archived: numeric owner ids and modes are kept, except that setuid and setgid bits are cleared. A container that mounts the volume runs with whatever the files contain.`
- `The volume's own root owner and mode are not applied, and extended attributes other than user. ones are not written.`
- `If a volume cannot be written, every volume this import created is removed and nothing else changes.`

## Host-backed volumes and helper image

### Host path or share

A volume the import writes into whose options carry a `device`, or a `type` other than empty or `tmpfs`, needs its own confirmation.

| Item | Value |
|---|---|
| Alert | `Volume {name} is backed by {path or type}` |
| Checkbox | `Write the archive's data onto {path or type}`, bound to the archive's digest, the volume's name, the type and the device |
| Not ticked | `Import stack` is refused with `Confirm writing onto each host path or share a volume mounts: {paths}.` |
| Empty target | The volume is read through the helper before any write. One that holds any file, or cannot be read as empty, fails the import: the volumes this import created are removed and nothing is written onto the existing files |
| Earlier volumes | Files already written to a host path or share by an earlier volume stay there |
| dockmin's own paths | A `device` that is, holds or lies inside a source of a mount of dockmin's own container is refused, and so is any `device` while dockmin's mounts on the host are unknown. `Import stack` is absent |
| Path comparison | Repeated slashes and `.` components collapse. A path with `..` or a control character is treated as protected. The root path is above every source |

### Helper image

| Item | Value |
|---|---|
| Text | `dockmin creates a helper container from the image {first 12 digits of the image id}, which is already on the host, once for each volume.` |
| Text, continued | `It is never started, has no network and no capabilities, and is removed when its volume has been written.` |
| No image on the host | Alert `The host has no image to use`. `Import stack` is absent |
| Alert text | `The helper container is created from an image that is already on the host, and nothing is pulled. Pull or load an image on the host, then check the import again.` |

## First deployment of imported volumes

The first deployment accepts the volumes the import created.

| Situation | Behaviour |
|---|---|
| First deployment after the import | The [pre-existing object check](Usage-Stacks-Compose-File-Checks#objects-that-already-exist) accepts a volume this import created only with the creation time the host reported then |
| A project volume the import did not create | Such as one a failed first deployment made. It is judged by the project label as for any deployment, so a failed first deployment can be retried |
| A volume of the stack with an access control of its own | Refused |
| A created volume recreated or replaced before the deployment | Its creation time differs. The deployment refuses it |
| Ends | When the stack's first deployment succeeds, when the stack is removed or forgotten, and when the import fails |
| Failed deployment | The binding stays until a deployment succeeds |
| Restart of dockmin before the first deployment | The binding is held in memory and is gone. A project volume is accepted when its `com.docker.compose.project` label equals the stack name and it has no access control of its own |
| After the first deployment | The existing rule applies to every later deployment |

## Images and credentials

`Images` lists each image the stack names.

| Item | Value |
|---|---|
| Table | `Reference`, `Used by`, `Archive digest` and `On this host`. `not recorded` when the archive holds no digest |
| `On this host`, same | `The same digest` |
| `On this host`, different | `A different digest: {digest}. The stored file keeps the tag, so a pull resolves whatever the tag names.` |
| `On this host`, absent | `Not on this host. A pull resolves the tag when it runs, and can return a different digest.` |
| `On this host`, no digest | `The archive recorded no digest.` |
| Note | `Images are not in the archive. The stored file keeps each tag as exported; nothing is pinned by digest.` With no image: `The stack file names no image outright.` |
| Pickers | One under each image the deployment would pull, as in [Images and credentials](Usage-Stacks-Variables-and-Files#images-and-credentials): a radio for `Anonymous (no credentials)` and one for each usable credential set, each required, with the binding of the image stated |
| Preselected | Nothing. A set that matches the registry's address, a default set and the only fitting set are all unselected. Anonymous is a choice like any other |
| No usable set | `Anonymous (no credentials)` is shown as text and posted |
| Not chosen | `Import stack` is refused with `Choose how to pull this image.` beside the image. Nothing is created |
| Pull | The deployment pulls each image through the chosen set and binds the image to it. The import itself pulls nothing |
| Binding | Resource controls and image bindings of the source are not in the archive. A binding is made only by the deployment |

## Confirmation

The form carries the name, one choice for each host path, one choice for each image, a confirmation for each volume bound to a host path or share, and a value for each secret that is not opened.

| Step | Detail |
|---|---|
| 1 | The user is an administrator. The upload is held for this user, sign-in and environment, else `The upload is gone` |
| 2 | The plan is made again from the held archive and the host and compared with the review's |
| 3 | No collision, every secret opened or entered, every host path decided, no volume bound to dockmin's own paths, every host path or share confirmed |
| 4 | A credential choice for each image the deployment pulls |
| 5 | The helper image, when volume data is to be written. The build contexts are read from the held file |
| 6 | The stack name is locked, and the checks of a [create](Usage-Stacks-Compose-File-Checks#checks) run on the stored file: the pre-check, the restrictions, the existing objects, the container name and port collisions, and the credential resolution |
| 7 | Each volume to fill is locked, checked absent, created, labelled and written, one at a time. A volume with a host path or share must read empty through the helper before its write |
| 8 | In one transaction: the stack row, the variables, the companion files, the build contexts, the stack's access control and the success row. A dismissal of the same name is cleared |
| 9 | The held upload is removed. The deployment starts as a job |

| Item | Value |
|---|---|
| Plan | Covers the archive's digest, the name, the objects and volumes with their declared options, the skipped volumes, the host path sources, each image's status, the collisions and the variable, file and context lists |
| Change before confirming | A change to the host, or a restart of dockmin, between the review and the confirmation refuses the import |
| Not in the plan | The choice for each host path, the confirmation of each host path or share, the credential choices and the secret values. Deciding them does not change the plan |
| Admission | The stored file passes the checks of a create |
| Stack state | Stored as a created stack with origin `Created here` and status `Not deployed` |
| Held upload | Removed once any volume has been created, whether the import then succeeds or fails. Kept after a refusal that created nothing |

## Deploy

| Item | Value |
|---|---|
| Starts | When the import completes. The progress page of the first deployment opens ([Operation progress](Usage-Stacks-Deploy#operation-progress)) |
| Notice | `Imported compose stack {name}: {N} volumes written, {N} variables.` (`volume` and `variable` when the count is 1), and up to three warnings of the checks |
| Operation | The first deployment, as after a [create](Usage-Stacks-Compose-File#create-a-stack): the credential choices of the review, the container name and port check on, the pulls, `up`, and the bindings ([Deploy and redeploy](Usage-Stacks-Deploy#deploy-and-redeploy)) |
| Recorded | `stack_deployed`, with the image bindings |
| Job limit | The import reserves a job slot first. With none free it creates nothing and shows `Too many operations are running` |
| Deployment refused or failed | The stack, its volumes and their data stay. The progress page shows the outcome. Deploy the stack from its page |
| Job cannot start after the import | Page `Stack imported`, alert `The stack was not deployed` with the reason |
| Page text | `The compose stack {name} exists with its files, variables and volume data. Deploy it from its page.` |
| Page facts | Stack, Variables, Files, Build contexts, Volumes written, Volume data, Owner. Buttons `Open the stack`, `Back to stacks` |
| Owner | `You`, or `Not recorded. An administrator can assign access to the stack.` |

## Failure behaviour

Messages: [Stack import failure](Troubleshooting-Export-Import-Stacks-Import#stack-import-failure).

| Stage | Result |
|---|---|
| Before the first volume is created | Nothing is changed. The upload stays held |
| A volume cannot be written, or a later check refuses the stack | Every volume this import created is removed, in reverse order, without force, and no stack record is written. Only a volume this import created is removed. The upload is removed |
| Page for that failure | `The import failed`: `The archive's data could not be written to the host. Every volume this import created was removed.` |
| A volume with a host path or share holds a file, or cannot be read as empty | The volumes this import created are removed, in reverse order. The upload is removed |
| Page for that failure | `The import failed`, with the message that the directory or share already holds files and the removal sentence. Files already written to a host path or share by an earlier volume stay there |
| A volume cannot be removed | `The archive's data could not be written to the host. These volumes could not be removed; remove them from the volumes list: {names}.` The activity row records the names |
| A refusal of the stack after a volume was created (a name in use, a refused file) | The volumes are removed and the refusal is shown as for any refusal |
| The request is cancelled or the client leaves | The volumes are removed. A failure row with reason `interrupted` is written |
| The helper container | Removed when its volume has been written, however that ends |
| The stack record | Written last, in one transaction with the success row. A failed import leaves none |

Messages: [Stack import messages](Troubleshooting-Export-Import-Stacks-Import#stack-import-confirmation).

## Refusals

A refusal at the confirmation shows the review again with the error summarised at the top, unless the condition names another page. A refusal that created nothing keeps the upload held. Messages, causes and fixes: [Stack import messages](Troubleshooting-Export-Import-Stacks-Import#stack-import-confirmation).

- A user who is not an administrator, or an environment or upload that does not exist.
- An upload that is not held for this user, sign-in and environment, or was discarded: `The upload is gone`.
- A plan that differs from the review's.
- A name that collides, listed for up to ten objects with the table of collisions.
- A secret that is neither opened nor entered.
- A host path with no choice.
- An upload that is already being imported.
- A volume's `device` that is a path dockmin's own container mounts, or dockmin's mounts being unknown.
- A volume bound to a host path or share that is not confirmed.
- A volume bound to a host path or share that holds a file or cannot be read as empty.
- An image with no credential choice.
- No image on the host for the helper.
- A stack file refused by the checks of a create: [Checks](Usage-Stacks-Compose-File-Checks#checks).
- A stack name in use, or project objects that exist.
- Another action holding the stack or a volume: [Locks and busy](Usage-Stacks-Deploy#locks-and-busy).
- Too many operations running: `Too many operations are running`.
- A host that is unreachable or did not answer in time.
- Data that could not be written: [Failure behaviour](#failure-behaviour).

## See also

- [Compose stack export and import](Usage-Export-Import-Stacks)
- [Compose stack import](Usage-Export-Import-Stacks-Import)
- [Volume import](Usage-Export-Import-Volumes-Import)
- [Compose stack export archive](Reference-Archive-Formats#compose-stack-export-archive)
- [Stack import security notes](Reference-Security-Archives-Import#stack-import)
- [Stack import messages](Troubleshooting-Export-Import-Stacks-Import#stack-import-confirmation)
- [Stack import events](Reference-Activity-Events-Export-and-Import#stack-import)
