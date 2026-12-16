The Compose stack import reads a stack export archive, shows every object it will create, and takes the secret values, name, host paths and credentials from the administrator. Administrators only. Overview: [Compose stacks](Usage-Export-Import-Stacks#import-a-compose-stack).

## Upload and archive checks

Choose `Import stack` beside `Create stack` on the stack list, then the archive.

| Item | Value |
|---|---|
| Field `Archive` | Required file, `.gz`, `.tgz` or `application/gzip`. A `.tar.gz` file written by a stack export, up to 7 GiB as uploaded |
| Member rules | The same as a volume import: devices, FIFOs, sockets, absolute names, names containing `..` and entries below a symbolic link are refused ([Accepted and refused entries](Usage-Export-Import-Volumes-Import#accepted-and-refused-entries)) |
| Result | A valid archive opens the review. A refused archive shows the message beside `Archive` and is removed from disk at once |
| Buttons | `Upload and check`, `Cancel` |

Panel `Upload an archive`: `The archive must hold a Compose stack written by a stack export. It is checked in full before anything is created, and you review every object it will create, choose the credentials for each image and decide what happens to host paths before the stack is created.`

The whole archive is read once before the review is shown. The checks:

| Check | Rule |
|---|---|
| Compression | gzip only |
| First member | `manifest.json`, at most 16 MiB, a valid manifest |
| Kind | `compose_stack` |
| Version | A `format_version` newer than this build reads is refused, with the version named ([Format versions](Reference-Archive-Formats#format-versions)) |
| Documents | Every document the manifest declares (`stack/compose.yaml`, each plain `stack/files/{name}`, each `stack/contexts/{index}`) is present once, with its declared size and SHA-256. A member the manifest does not declare is refused |
| Text | The stack file and every plain companion file are UTF-8 text |
| Volumes | Each `volumes/{index}/` comes in the manifest's order. It holds `manifest.json`, equal to the same volume's section of the top-level manifest, then its entries, then `skipped.json` when present |
| Volume entries | The rules of [Accepted and refused entries](Usage-Export-Import-Volumes-Import#accepted-and-refused-entries). Each volume's entries sit below its own prefix |
| Empty volume | A volume with no entries is accepted |
| Shared limits | 2,000,000 entries and 64 GiB of file data across every volume together ([Limits](Reference-Limits-Export-and-Import#import-limits)) |
| Stack file | The checks of a [create](Usage-Stacks-Compose-File-Checks#checks) run when the review is made, not at upload |
| Build contexts | Verified against their digests at upload |
| Integrity record | Format version 2: each volume's data matches its digest in `integrity.json`, the last member ([Integrity record](Reference-Archive-Formats#integrity-record)) |
| Free space | At least 256 MiB must remain free on the data volume after the upload |

- The entry named in a message is shown with unprintable characters replaced by `?`, cut to 80 characters.
- Messages: [Stack import archive](Troubleshooting-Export-Import-Stacks#stack-import-archive).
- Member layout and manifest: [Compose stack export archive](Reference-Archive-Formats#compose-stack-export-archive).
- An archive that holds a Swarm stack or a container is refused, naming the list to import it from.
- A user holds one upload at a time for each kind. The upload stays on the server until the import ends, expires or is discarded. `Discard the upload` removes it and changes nothing else.

## Import review

The review creates and records nothing. It reads the held upload and the host.

| Section | Content |
|---|---|
| Heading | `Review the import`. Subtitle: `Nothing has been created yet. Check everything the archive will create, then confirm.` |
| `The archive` | Environment; Kind (`Compose stack`); Format version (`{N}, written by dockmin {version}`); Exported (time); Source stack (the name in the manifest); Size as uploaded; Volume data in the archive (`{size} in {N} volumes`); Integrity; SHA-256 of the uploaded file |
| Alert `This archive has no integrity protection` | Shown when secrets were left out, or none were marked. Nothing in the archive can be verified as unmodified |
| Alert `This archive has not been verified` | Shown when the archive is sealed and the passphrase has not opened it, also when the secrets are entered by hand |
| Alert `The passphrase does not cover the volume data` | Shown for a sealed archive of format version 1 with a volume. Export it again to cover the data |
| `The stack file` | The stack file as it will be stored. Always shown |
| `Sealed values` | Shown when the archive's secrets are sealed: [Secret values](#secret-values) |
| `The stack this creates` | Field `Name`, the collisions, and the warnings of the checks |
| `Objects it creates` | `Kind`, `Name` and `Note` for each container, network and volume |
| `Volumes and their data` | [Volumes](Usage-Export-Import-Stacks-Import-Resources#volumes) |
| `Host paths` | Shown when the file binds a host path: [Host paths](Usage-Export-Import-Stacks-Import-Resources#host-paths) |
| `Secret values` | Shown when the archive holds a secret variable or file: [Secret values](#secret-values) |
| `Variables, files and build contexts` | The count and names of each. A secret variable is marked `(secret)`; a file shows its size in bytes and `secret` when it is |
| `Images` | [Images and credentials](Usage-Export-Import-Stacks-Import-Resources#images-and-credentials) |
| `What happens` | Three statements, below |

- `Integrity` reads `Verified with the passphrase`, `Verified with the passphrase, except the volume data`, `Not verified: the passphrase has not opened the archive` or `None: the archive has no passphrase`.
- `Import stack` is absent while a name collides, while the file is not checked, or when volume data is to be written and the host has no image. `Check the choices`, `Back to stacks` and `Discard the upload` are always present.

| Element | Text |
|---|---|
| `Name` help | `Every project-derived name is built from this one: its containers, networks and volumes. Change it and choose Check to see the names it gives. The stack is created under this name only.` |
| Name that breaks the grammar | The message of [Stack names](Usage-Stacks-Compose-File#stack-names) beside `Name`. The typed text is kept and the review is made for the archived name |
| Alert `Names already in use` | `Nothing existing is overwritten. Change the name above and choose Check, or discard the upload.` A table of `Kind`, `Name` and `Why it cannot be used` |
| Objects while the name is taken | `The objects are listed once the names above are free.` |
| Under the alert | `Further collisions are checked once the stack name is free.` |
| Volume plan | `The volume plan is shown once the stack name is free.` |
| Host paths | `The host paths are listed once the stack name above is free.` |
| No object | `The stack file declares no object that is created on the host.` |
| Objects note | `The stack record, with its stored file, variables, companion files and build contexts, is created first. Containers and networks are created when the stack is deployed, which starts as soon as the import completes.` |
| Stored file note | `The stored stack file is the archive's own` and, when a host path is replaced, `, with the host paths you replace rewritten to named volumes` |

What the import does:

| Statement |
|---|
| `The stack and the volumes it creates become yours; no team or other access is carried from the archive.` |
| `Resource controls, automation rules, webhooks and image bindings are not in the archive. Each image is bound to the credential set you choose when it is pulled.` |
| `The stack is deployed as soon as the import completes. If it is refused or fails, the stack stays and can be deployed from its page.` |

## Rename and collisions

### Rename

| Item | Value |
|---|---|
| Field | `Name`, with the grammar of [Stack names](Usage-Stacks-Compose-File#stack-names) |
| Effect | The project name is the stack name. Containers, networks and volumes that Compose names from the project take the new name. A name the file writes out (`container_name`, a `name:` on a network or volume) is not changed |
| Check | `Check the choices` posts the name and shows the names it gives and the collisions. A rename changes the plan, so `Import stack` after it without a check answers `The plan changed since you reviewed it; nothing was changed.` |
| Volume data | An archived volume named `{archived stack}_{key}` fills the declared volume `{new name}_{key}` |
| Nothing overwritten | An object that holds a name stays as it is. The collision stays listed until the name changes |

### Collisions

Each name the import would create is compared with the host.

| Kind | Meaning | Text |
|---|---|---|
| `stack` | A stack of either kind, a Compose project, or a Swarm namespace has the name in any case, or leftovers of a dismissed project remain | `A stack, Compose project or Swarm namespace with this name already exists.` |
| `volume` | A volume with the name exists and is not this stack's | `A volume with this name already exists and does not belong to this stack.` |
| `network` | A network with the name exists and is not this stack's | `A network with this name already exists and does not belong to this stack.` |
| `container` | A container with the name exists, in any state, or a running container holds the explicit `container_name` | `A container with this name already exists.` or the text of [Name and port collisions](Usage-Stacks-Compose-File-Checks#name-and-port-collisions) |
| `port` | A running container publishes a port the file publishes | The text of [Name and port collisions](Usage-Stacks-Compose-File-Checks#name-and-port-collisions) |

- A stack name collision is found first. It hides the other collisions and the object list until the name is free.
- A volume or network collision is listed on its own and leaves the object list to the next check.
- The existing-object rules are those of [Objects that already exist](Usage-Stacks-Compose-File-Checks#objects-that-already-exist).
- A dismissed project whose leftovers remain is a stack name collision. A dismissed project with no leftovers is cleared by the import.

## Secret values

| Archive | What the review shows |
|---|---|
| `secrets` `none` | No `Sealed values` panel and no `Secret values` section |
| `secrets` `sealed` | The `Sealed values` panel offers `Passphrase` and `Open the sealed values`. A value can instead be entered in `Secret values` |
| `secrets` `omitted` | No `Sealed values` panel. `Secret values` asks for each value |

| Item | Value |
|---|---|
| Panel text, not opened | `The archive's secret values are sealed under a passphrase. Enter it to open them, or enter each value by hand in the form below.` |
| Panel text, continued | `The passphrase is used once and is not stored or shown again. {N} attempts left in this session.` |
| Panel text, one attempt | `1 attempt left in this session.` replaces the count |
| Panel text, opened | `The sealed values were opened with the passphrase. They are held until you confirm, discard the upload or it expires, and are never shown.` |
| Field | `Passphrase`, a password field. Never put back into a page |
| Open | The passphrase is used once. The opened values are held in memory with the upload. The review shows the notice `The sealed values were opened.` |
| Wrong passphrase | A wrong passphrase, a sealed value that was altered and a modified manifest all read as a wrong passphrase. The sealed values stay unopened |
| Changed volume data | With the right passphrase, the page `The archive was changed` is shown and the upload is discarded. The attempt is returned |
| Wrong passphrase text | `The passphrase did not open the archive. {N} attempts left in this session.` beside `Passphrase`. One attempt reads `The passphrase did not open the archive. 1 attempt left in this session.` |
| Attempt limit | 5 attempts for each sign-in, counted for the life of the process, whatever the upload, and shared with container import. A failure keeps the attempt; a success returns it. Signing in again starts a new count: [Limits](Reference-Limits-Export-and-Import#held-uploads) |
| Limit reached | `Too many wrong passphrases in this session. Sign in again to try more, or enter the secret values by hand.` |
| Empty passphrase | `Enter the passphrase.` Not counted |
| No sealed values | `This archive holds no sealed values.` |
| Entry | `Secret values` lists each secret variable and file by name with a password field `Value of {kind} {name}` for each value that is not opened |
| Entry help | `Not opened. Open the archive above, or enter the value.` for a sealed archive. `The archive carries only the name. Enter the value.` for one that left them out. Opened values show `Opened from the archive` |
| Entered values | Posted with `Check the choices` and `Import stack`, held for that request only, and never put back into a page. They are entered again after a check |
| Precedence | An opened value is used in place of an entered one |
| Required | `Import stack` is refused while a secret is neither opened nor entered |
| Secret file | The value is UTF-8 text |
| Storage | Values are stored encrypted by the create, as a [secret variable](Usage-Stacks-Variables-and-Files#secret-variables) or [secret file](Usage-Stacks-Variables-and-Files#secret-files) is |
| Logged, recorded | No passphrase and no value is logged or recorded. A failed attempt logs `stack_import_unlock_failed` with the environment id |

- Algorithm: [Export sealing](Reference-Security-Archives#export-sealing).
- Messages: [Secret value messages](Troubleshooting-Export-Import#secret-value-messages).

## Subpages

| Page | Content |
|---|---|
| [Compose stack import resources](Usage-Export-Import-Stacks-Import-Resources) | Host paths, volumes, images, confirmation, deploy, failure behaviour, refusals |

## See also

- [Compose stack export and import](Usage-Export-Import-Stacks)
- [Export and import](Usage-Export-Import)
- [Compose stack export archive](Reference-Archive-Formats#compose-stack-export-archive)
- [Stack import security notes](Reference-Security-Archives-Import#stack-import)
- [Stack import messages](Troubleshooting-Export-Import-Stacks-Import#stack-import-confirmation)
