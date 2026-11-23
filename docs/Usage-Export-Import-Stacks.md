Compose stack export downloads one managed Compose stack as a gzip archive. Compose stack import creates a managed Compose stack, its volumes and their data from such an archive and starts its first deployment. Administrators only. Facts common to every export and import: [Export and import](Usage-Export-Import).

## Export a Compose stack

The archive holds the stack file, the variables, the companion files, the build contexts and the data of the volumes chosen. Secret values are sealed under a passphrase or left out. Everything else in the archive is plain text.

1. Open `Export` on the stack page.
2. Read the confirmation.
3. Choose to seal the secret values or leave them out, enter the passphrase twice when sealing, and tick the volumes whose data goes into the archive.
4. Choose `Download archive`. The browser saves `stack-{name}-{YYYYMMDDTHHMMSSZ}.tar.gz`.

| Item | Value |
|---|---|
| Who | Administrators |
| Stack | A managed Compose stack. A project that is not managed must be [adopted](Usage-Stacks-Adopt) first. dockmin's own stack cannot be exported |
| Read | The stored file, variables, files and build contexts. The host's containers, images and volumes are listed |
| Compose CLI | Not run |
| Secret values | Sealed or left out: [Sealing](Usage-Export-Import#sealing), [Secret values](Usage-Export-Import#secret-values) |
| Volumes | Chosen one by one on the confirmation. Driver `local` only |
| Host paths | Bind sources in the file are listed and written as they are. Their contents are not read |
| Running containers, writes, lock, concurrency | [Comparison of object kinds](Usage-Export-Import#comparison-of-object-kinds). The stack is locked as well as each chosen volume |
| Not exported | [Comparison of object kinds](Usage-Export-Import#comparison-of-object-kinds) |
| Swarm stacks | [Swarm stack export and import](Usage-Export-Import-Stacks-Swarm) |
| Recorded | `stack_export_started` and `stack_exported`: [Stack export events](Reference-Activity-Events-Export-and-Import#stack-export) |

- Member layout, manifest fields and the volumes offered: [Compose stack export archive](Reference-Archive-Formats#compose-stack-export-archive).
- A volume that is not chosen is not read and is not named in the archive.
- Archive size is not known until a volume is read. The archive is as large as the chosen volumes.
- Another passphrase opens nothing. A sealed value that was altered, or moved to another name or archive, is refused.
- Export limits for the stack file, companion files, build contexts and volumes: [Export and import limits](Reference-Limits-Export-and-Import#export-limits).

## Export confirmation

The confirmation creates, locks and records nothing. Heading: `Export compose stack {name} on {environment}?`. Subtitle: `Review the archive below. Nothing is read until you confirm.`

| Element | Text |
|---|---|
| `What the archive holds` | `manifest.json: the stack's name and kind, this version of dockmin, the file's digest, and every name listed below.` `stack/compose.yaml: the stack file, {N} bytes.` |
| `Variables` | `Name` and `In the archive`: `The value, as it is` for a plain variable, `Secret: the value is sealed or left out, as you choose below` for a secret one. `The stack has no variables.` when there are none |
| `Files` | `Name`, `Size` and `In the archive`: the member path for a plain file, `Secret: the content is sealed or left out, as you choose below` for a secret one. `The stack has no companion files.` when there are none |
| `Build contexts` | `Name`, `Size` and `In the archive`, with the member `stack/contexts/{index}`. `The stack has no build contexts.` when there are none |
| `Images` | Table of `Reference`, `Used by` and `Digest on this host` (`none` when the host holds no image for the reference). `The stack file names no image.` when it names none |
| Note under `Images` | `The archive records each reference and digest. Images are not included, and nothing is pulled.` |
| `Host paths` | `The stack file binds these host paths. They are exported as written, and each has to exist on the host the stack is imported into.` `The stack file binds no host path.` when there is none |
| Host path list | At most 200 paths, then a count of the rest |
| `Left out` | What the archive does not carry: [Comparison of object kinds](Usage-Export-Import#comparison-of-object-kinds). The five entries of `not_exported`, then the line `Images, container state and the data of every volume you do not choose below` |
| `Volumes` | One checkbox for each volume the stack offers. Texts: [Volume texts](#volume-texts) |
| Line when none runs | `No running container of this stack is visible.` |
| Line when no secret | `The stack has no secret variables or files.` |
| Buttons | `Download archive`, `Cancel` |

Alerts:

| Alert | Text |
|---|---|
| `Plain values are written as they are` | `Plain variable values, plain files and the stack file go into the archive in clear text, and so does the data of each volume you choose. Anyone who holds the file can read them.` |
| `The stack is running` | `{N} running containers belong to this stack. If they write to a volume while the archive is read, the volume data can be inconsistent. A database's files are the usual case. Nothing is stopped.` |

One running container reads `1 running container belongs to this stack. If it writes ...`. The containers are named, up to 25, and the rest counted.

Secret values fieldset, `The {N} secret values`, shown when the stack has a secret variable or file:

| Field | Text |
|---|---|
| Radio `Seal them under a passphrase` (selected) | `The archive holds each value encrypted. The passphrase is not stored anywhere; without it those values cannot be recovered, and the rest of the archive still imports.` |
| Radio `Leave them out` | `The archive lists each secret by name only. The values are entered again when the archive is imported.` |
| `Passphrase` | Help: `Needed only when sealing. 12 to 1024 characters.` |
| `Confirm the passphrase` | Entered a second time |

- A running container is one in state `running`, `paused` or `restarting`.
- A host path is the source of a bind in a service's `volumes`, in short or long syntax, that is an absolute path, starts with `./`, `../` or `~`, or is `.`, `..` or `~`.
- An image's digest is the `sha256:` digest of the local image whose tag matches the reference, or the digest the reference pins. A reference that contains `$` has no tag and no digest.
- The passphrase is never put back into a page.

## Volume texts

- Text under `Volumes`: `Choose the volumes whose data goes into the archive. A volume that is not chosen is not read and is not named in the archive. The size of each is not known until it is read, and the archive is as large as the chosen volumes.`
- Helper text: `For each chosen volume dockmin creates a container named dockmin-read- followed by twelve characters from the image {first 12 digits of the image id}, which is already on the host. The container is never started. It mounts the volume read-only, has no network and no capabilities, and appears in the container list until that volume has been read. It is removed when the export ends, however it ends.`
- No image on the host: Alert `The host has no image to use`: `The helper container is created from an image that is already on the host, and nothing is pulled. Pull or load an image on the host, then review the export again to include volumes.` No volume can be ticked

## Export refusals

A refusal before the download starts shows a page with the message and, for a conflict or an unreachable host, a `Review again` link. Nothing is read from a volume and no helper container exists, except where the message says otherwise. Messages, causes and fixes: [Stack export refusals](Troubleshooting-Export-Import-Stacks#stack-export-refusals).

- A user who is not an administrator, or a stack that does not exist, is not managed or is a Swarm stack.
- dockmin's own stack, or dockmin's own mounts on the host being unknown.
- No secret choice, passphrases that differ, or a passphrase outside 12 to 1024 characters.
- A chosen volume the stack does not offer, or more than 64 volumes chosen.
- An export running on the environment, or two running in the instance.
- The stack or a chosen volume held by another action.
- A stack file, variable, file or build context that differs from the confirmation.
- A chosen volume that was removed, has a driver other than `local`, or is mounted in the container dockmin runs in.
- No image on the host for the helper container.
- A stored secret that cannot be decrypted with the server's key, when sealing is chosen.
- A host that is unreachable, answers unexpectedly or reports more data than dockmin reads.

- The confirmation applies the checks for dockmin's own stack and mounts, and for the host. It does not check the review digest, the lock or the limits.
- A request refused by the page's own checks, before it reaches the service, writes no activity row.
- An export that fails after the download started ends the response without the gzip trailer. `stack_exported` records that it did not complete, with the reason.

## Import a Compose stack

Import creates one managed Compose stack from a Compose stack export archive, creates and fills its volumes, and starts its first deployment.

1. Open `Import stack` on the stack list.
2. Choose the archive and `Upload and check`. The archive is read in full. Nothing is created.
3. Open the sealed values with the passphrase, or enter each secret value, when the archive holds secrets.
4. Read the review. Change the name if a name is in use, decide each host path, and choose a credential set for each image, then choose `Check the choices`.
5. Choose `Import stack`. The stack, its volumes and their data are created, and the progress page of the first deployment opens.

| Item | Value |
|---|---|
| Who | Administrators |
| Accepts | An archive whose manifest `kind` is `compose_stack`. A Swarm stack archive and a container archive are refused at upload, naming where each belongs. A stack imports only as the kind it was exported as |
| Upload | At most 7 GiB as uploaded, within 3,600 seconds, held 30 minutes ([Limits](Reference-Limits-Export-and-Import#import-limits)). Details: [Upload and archive checks](Usage-Export-Import-Stacks-Import#upload-and-archive-checks) |
| Validation | Every member of the archive is checked before anything is created |
| Secret values | Opened with the passphrase on the review, or entered one by one: [Secret values](Usage-Export-Import-Stacks-Import#secret-values) |
| Name | Defaults to the archived stack's name. A new name renames the project and every name derived from it: [Import review](Usage-Export-Import-Stacks-Import#import-review) |
| Collisions | Every name the import would create is checked on the host. Nothing is overwritten. A collision removes `Import stack` until a new name resolves it |
| Host paths | Every bind source and every volume `device` of the resolved stack is listed. Each is kept or replaced with a new named volume: [Host paths](Usage-Export-Import-Stacks-Import-Resources#host-paths) |
| Images | Nothing is pulled by the import. The deployment pulls each image through the credential set chosen on the review: [Images and credentials](Usage-Export-Import-Stacks-Import-Resources#images-and-credentials) |
| Volumes | Created and filled before the stack is stored. A volume bound to a host path or share needs its own confirmation and must be empty: [Volumes](Usage-Export-Import-Stacks-Import-Resources#volumes) |
| Stack record | Stored with the archived file, variables, companion files and build contexts, by the checks of a [create](Usage-Stacks-Compose-File#create-a-stack) |
| Deploy | Starts as a job when the import completes: [Deploy](Usage-Export-Import-Stacks-Import-Resources#deploy) |
| Owner | The importing administrator. No team or other grant is carried ([Ownership](Usage-Stacks#access-and-ownership)) |
| Not carried | What every export leaves out: [Comparison of object kinds](Usage-Export-Import#comparison-of-object-kinds) |
| Lock | The stack name, and each volume that is written, while the import runs ([Locks and busy](Usage-Stacks-Deploy#locks-and-busy)) |
| Swarm stacks | [Import a Swarm stack](Usage-Export-Import-Stacks-Swarm#import-a-swarm-stack) |
| Recorded | `stack_imported`, then `stack_deployed`: [Stack import events](Reference-Activity-Events-Export-and-Import#stack-import) |

- `Import stack` sits beside `Create stack` on the stack list, for administrators.
- Refusals and failure behaviour: [Confirmation](Usage-Export-Import-Stacks-Import-Resources#confirmation), [Failure behaviour](Usage-Export-Import-Stacks-Import-Resources#failure-behaviour).

## Subpages

| Page | Content |
|---|---|
| [Compose stack import](Usage-Export-Import-Stacks-Import) | Upload and archive checks, review, secret values |
| [Compose stack import resources](Usage-Export-Import-Stacks-Import-Resources) | Host paths, volumes, images, confirmation, deploy, failure, refusals |
| [Swarm stacks](Usage-Export-Import-Stacks-Swarm) | Export and import of Swarm stacks |

## See also

- [Export and import](Usage-Export-Import)
- [Compose stack export archive](Reference-Archive-Formats#compose-stack-export-archive)
- [Stack export and import limits](Reference-Limits-Export-and-Import)
- [Archive security notes](Reference-Security-Archives)
- [Stack import and export messages](Troubleshooting-Export-Import-Stacks-Import#stack-import-confirmation)
- [Stacks](Usage-Stacks)
