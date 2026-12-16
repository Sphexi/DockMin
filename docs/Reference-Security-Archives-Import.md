Security properties of volume import, stack import and container import. Export and sealing: [Archive security](Reference-Security-Archives). Procedures: [Export and import](Usage-Export-Import).

## Who may import

| Item | Value |
|---|---|
| Who | Administrators only |
| Other users | Answered as for a page that does not exist, on every import route, before a request body is read. Nothing is recorded |
| Volume import accepts | Only archives written by a volume export. The first entry must be `manifest.json` with a valid manifest. A plain tar file is refused |
| Stack import accepts | Only archives written by a stack export of the route's kind |
| Container import accepts | Only archives written by a container export. A stack archive is refused at upload |
| Authenticity | Any archive in the format is accepted |

- A volume archive is not signed or authenticated.
- A sealed stack or container archive is verified when the passphrase is entered: the manifest, then the integrity record, which covers every volume. Until then, also when the secret values are entered by hand, the review states that the archive has not been verified.
- A stack or container archive without a MAC (secret mode `omitted` or `none`) is not authenticated. Its digests detect damage and do not detect tampering. The review states when an archive has no integrity protection.
- Swarm stack import follows the rules of stack import, on the route for Swarm stacks.
- The importing administrator owns what an import creates. No team or other grant is carried.
- An archive's contents are not scanned. A container that mounts an imported volume runs with whatever the files contain, including executables.

## Upload and held upload

| Item | Volume import | Stack and container import |
|---|---|---|
| Request | A multipart `POST` whose first part is the CSRF token, verified before any byte of the file is read | The same |
| Size and time | At most 7 GiB and 64 KiB, within 3,600 seconds | The same |
| Stored in | `{data directory}/volume-import/`, a `0600` file in a `0700` directory | `{data directory}/stack-import/`, a `0600` file |
| Free space | At least 256 MiB left at every write | The same |
| Held for | The user, the session and the environment that made it, under a random 128-bit identifier | The same |
| Count | One for each user, four in all | One for each user and kind, four in all |
| Duration | 30 minutes | 30 minutes |

- A stack upload and a container upload by one user are held together, and the four holds are shared between stack and container import.
- A new volume upload is refused while the holds of other users fill the four. No hold is evicted.
- A held upload is deleted on every way out, and the whole directory is emptied at start.

## Archive validation

The whole archive is read and checked before anything is created. A volume archive is checked again while it is sent, and a refusal names the first entry at fault. Stack and container archives apply the rules below to each volume under its own prefix, through one shared implementation.

| Check | Rule |
|---|---|
| Declared documents | Stack and container import: each declared document has its size and SHA-256 checked, and a member the manifest does not declare is refused |
| Entry types | Devices, FIFOs, sockets, sparse files (including PAX sparse records) and every other type that is not a file, directory or link are refused |
| Hard links | Written only when the target is a regular file that comes earlier in the archive under `data/` |
| Symbolic links | Written as links, never followed. An entry below a symbolic link of the archive is refused |
| Link targets | A relative target that resolves outside the volume's root is refused. An absolute target is written as stored and resolves in the root of whatever container mounts the volume |
| Modes | The setuid and setgid bits are cleared. The sticky bit is kept |
| Owners | Numeric uid and gid are kept as archived, within 0 to 4294967295, including `0:0`. Owner names are emptied |
| Negative values | A negative size, uid or gid is refused. A negative time is read as 0 |
| Extended attributes | Only `user.` attributes are applied |

Refused names:

- Absolute names, `..` components, and empty or `.` components.
- Control characters, and names that are not UTF-8.
- Paths over 4,096 bytes, components over 255 bytes, and more than 128 components below `data/`.
- Names that together take more than 64 MiB.
- Repeated names, and a name used as both a file and a directory.
- Anything outside `data/`.

Resource limits:

- 2,000,000 entries and 64 GiB of file data, across every volume of a stack or container archive.
- Decompressed bytes are capped at the file data limit plus 8 KiB for each allowed entry plus 2 MiB, so a compression bomb is refused.
- Extension headers: at most 16 and 1 MiB for one entry, each counting toward the entry limit.
- At most 2 archives are validated at once.

## Volume import

An administrator can create a volume from an export archive ([Volume import](Usage-Export-Import-Volumes#import-a-volume)).

| Item | Value |
|---|---|
| Driver | Only `local`. A plugin driver is refused at upload and on confirmation |
| Labels never applied | `com.docker.compose.*`, `com.docker.stack.namespace`, `dockmin.*` and `com.docker.volume.anonymous`, so an import cannot place a volume under a stack's access |
| Label added | `dockmin.import`, with a value unique to the import, on the volume it creates |
| Driver options | Shown and editable on the review |
| `device` refused | One that is, holds or lies inside a source of a mount of dockmin's own container, and every `device` while dockmin's mounts on the host are unknown |
| Path comparison | Repeated slashes and `.` components collapsed. A path with `..` or a control character is treated as protected, and `/` is above every source |
| Other `device` paths | Receive the archive's files when the volume is mounted by the helper |
| Host path or share | A `device` option, or a `type` other than empty or `tmpfs`, needs a confirmation naming the type and device, bound to the archive's digest, type and device |
| Without confirmation | The import is refused before anything is created |

| Step | Behaviour |
|---|---|
| Empty target | The new volume is read through the helper before any write. A volume that holds any file is refused, the volume the import created is removed and no file is written |
| Host path or share leftovers | Files already written to a host path or share stay there when the import fails or the volume is removed |
| Review | Credentials are never shown. The keys the export removed are listed, never a value |
| Name | An existing volume is never written to, replaced or adopted. The name is checked under the volume lock |
| Create answer | The volume the host answers the create with must carry this import's `dockmin.import` label. A volume that does not is refused as a name in use and left as it is |
| Helper | Created from an image already on the host, never started, with the volume mounted read-write, no network, a read-only root file system and all capabilities dropped |
| Helper image | An image that declares a volume at or below the helper's mount point is never used. The image the review showed is the one used and is checked again |
| Cleanup | The helper is removed with its anonymous volumes when the import ends |
| Failure | The volume the import created is removed. A volume that existed before is never removed |

Recorded: `volume_imported`, naming the volume and the option keys, and never an option value, a label value, a path or file content ([Activity events](Reference-Activity-Events-Usage#volumes)).

## Passphrase and attempt limit

Stack and container import with a sealed archive ([Export sealing](Reference-Security-Archives#export-sealing)).

| Item | Value |
|---|---|
| Entered | On the review page |
| Use | Once, in a worker thread. Never stored, logged, recorded or put back into a page |
| Altered or moved values | A sealed value that was altered or moved is refused |
| Attempts | 5 for each sign-in session, shared between stack import and container import, counted for the life of the process |
| When an attempt is taken | Before the key derivation starts. A success returns it. A failure or a cancelled request keeps it |
| Concurrency | One key derivation runs at a time in the instance |
| After the limit | Further attempts are refused as too many requests until the administrator signs in again. The secret values can then be entered by hand |
| Opened values | Held in memory with the upload until the import, the discard or the expiry. Stored encrypted by the create. Never in a log line, an activity row or a response |

## Stack import

An administrator can create a managed stack from a stack export archive ([Compose stacks](Usage-Export-Import-Stacks#import-a-compose-stack)).

| Item | Value |
|---|---|
| Plan binding | The confirmation carries a keyed SHA-256 over what the review showed of the archive and of the host. The key is random for each process and never stored |
| Changed plan | A plan that differs, including after a restart, is refused as changed since the review. Nothing is changed |
| Credential choice | Registry credentials are not in an archive. Each image the deployment pulls needs a credential set, or anonymous, chosen on the review |
| No preselection | Nothing is preselected, and a matching registry address does not select a set. Without a choice the import is refused |
| Binding | The image is bound to the set that pulled it, by the deployment ([Credential bindings](Usage-Images-Credential-Bindings)) |
| Labels | `com.docker.compose.project` and `com.docker.compose.volume`, or `com.docker.stack.namespace`, are set on each volume from the stack name |
| Declared labels | For a Compose stack, the labels and driver options the stack file declares for the volume are applied |
| Archived labels | No label and no driver option recorded in the archive is applied |
| Names | An existing stack, project, namespace, container, volume, network, service, config or secret is never overwritten, adopted or written to. A collision refuses the import until the stack is given another name |

Integrity:

- An archive whose secrets were left out, or that holds none, carries no MAC. Nothing in it can be verified as unmodified: not the stack file, not the volume data, not the variables. The review shows an alert and the stack file as it will be stored.
- Validation of the stored upload compares every volume with its digest in the [integrity record](Reference-Archive-Formats#integrity-record), so damage is refused before the review.
- Opening the sealed values verifies the MACs of the manifest and of the integrity record. Both end before a volume can be created.
- A modified manifest reads as a wrong passphrase. With the right passphrase, a record that does not match refuses the archive, discards the upload and logs `stack_import_archive_altered` or `container_import_archive_altered` with the environment id.
- Each volume is digested again as it is written. A file changed on disk since the validation fails the import, and everything it created is removed.
- Secret values entered by hand check no MAC. The review shows `This archive has not been verified`.
- A sealed archive of format version 1 is verified except for its volume data. The review shows `The passphrase does not cover the volume data`.
- A plan that changed between the review and the confirmation refuses the import.

Volumes:

- Created and written before the stack is stored.
- Each carries the label `dockmin.import`, with a value unique to the import. A volume the host answers the create with that lacks it is refused as a name in use and left untouched.
- The first deployment accepts a volume the import created only by name and creation time.
- A project volume the import did not create is judged by the project label, so a failed first deployment can be retried.
- After a restart, and before the first deployment, a volume carrying the project label and no access control of its own is accepted.

Host paths:

- Every bind source and every volume `device` of the resolved stack is listed with a required choice for each. The import creates no directory on a host.
- A kept path is stored as archived. A replaced path becomes a new named volume, and a replaced volume device becomes a plain named volume.
- The stack file is rewritten only at the nodes that change.
- A volume the import writes into whose options carry a `device`, or a `type` other than empty or `tmpfs`, needs a confirmation bound to the archive's digest, the volume's name, the type and the device.
- That volume must read empty through the helper before the write, and is refused when its `device` is a path dockmin's own container mounts.

| Step | Behaviour |
|---|---|
| Helper | Created from an image already on the host, never started, with the volume mounted read-write, no network, a read-only root file system and all capabilities dropped. Removed when its volume has been written |
| Failure | Every volume the import created is removed, without force, and no stack record is written. A volume that existed before is never removed |
| Stack file | Passes the checks of a create |

Recorded: `stack_imported`, with counts and never a value, a passphrase, a variable or file name, or a path ([Activity events](Reference-Activity-Events-Stacks#compose-stacks)).

## Container import

An administrator can prepare a container from a container export archive: the import creates its networks and volumes and opens the create form filled from the archive ([Containers](Usage-Export-Import-Containers#import-a-container)). Upload, validation, passphrase and plan binding follow [Upload and held upload](#upload-and-held-upload), [Archive validation](#archive-validation), [Passphrase and attempt limit](#passphrase-and-attempt-limit) and [Stack import](#stack-import).

| Item | Value |
|---|---|
| Plan binding | A keyed SHA-256 over the review, random for each process. A plan that differs, including after a restart, is refused and nothing is changed |
| Values in a URL | None. The create form opens at `?imported={id}`, where `{id}` is a random 128-bit identifier |
| Kept out of a URL | No environment value, secret value, passphrase, name or path is in the URL, a redirect or a notice |
| Held form values | The form's field values, with the opened and entered secret values, held in memory only |
| Held for | The user, the session and the environment that made them. 30 minutes, one for each user and environment, eight in all |
| Release | When the create starts. Never in a log line, an activity row or a URL. They appear in the response only as the value of the form's own fields |
| Container creation | By the create form, never by the import |

Integrity and secrets:

- An archive whose secrets were left out, or that had none marked, carries no MAC. The review shows `This archive has no integrity protection` and states that nothing in it can be verified as unmodified: not the form's values, not the networks, not the volume data.
- Verification, the integrity record and archives of format version 1 follow [Stack import](#stack-import).
- A failed unlock attempt logs the event with the environment id and no value.

Volumes and networks:

- Volumes are created with the `local` driver, without the archive's driver options and labels, so an archive cannot create a volume backed by a path on the host.
- Each volume carries one label, `dockmin.import`, with a value unique to the import. An archived volume with another driver is not written.
- A volume that exists is never written to: the import refuses until another name is chosen. Each name is checked absent under the volume's lock, and a volume the host answers the create with that lacks the label is refused as a name in use and left untouched.
- A network is created only when the environment has none of that name, with the default address management driver. The checks are those of the network create form, the check for labels dockmin reserves and a comparison with the address pools of every network on the host.
- An invalid, overlapping or unsupported network refuses the whole import. A network that exists is used as it is and never changed.
- A volume's helper is created from an image already on the host, never started, with the volume mounted read-write, no network, a read-only root file system and all capabilities dropped. It is removed when its volume has been written.

Host paths and creation:

- Host paths are listed with a required choice for each, none preselected. The import creates no directory and reads no content.
- A kept bind mount stays a [restricted option](Usage-Containers-Create#options-restricted-to-administrators), checked on the final request of the create form. A replaced path becomes a named volume that the create form creates.
- The restriction set runs on the final request of every submission. An administrator sees the restricted options in use under `Administrator options in use`, and a label dockmin sets is refused for every role.
- The checks against reaching dockmin's own container run for every role.
- The credential set for the pull is chosen on the form and binds the image ([Credential bindings](Usage-Images-Credential-Bindings)).
- The import neither pre-checks nor bypasses any of these checks.

On failure, every network and volume the import created is removed, in reverse order, volumes without force. An object that existed before is never removed. The failure row names the objects removed and any that could not be removed.

Recorded: `container_imported`, with counts and never a value, a passphrase, a variable name or a path ([Activity events](Reference-Activity-Events)).

## See also

- [Archive security](Reference-Security-Archives)
- [Security](Reference-Security)
- [Export and import](Usage-Export-Import)
- [Limits](Reference-Limits)
