Messages shown when a container export or import is refused or fails, with the cause and what to do. Secret value messages apply to container and stack imports. Volume and stack messages are on the subpages.

## Export refusals

A refusal before the download starts shows a page with the message. Nothing is read from a volume and no helper container exists unless the cause says otherwise.

| Message | Cause | Fix |
|---|---|---|
| Not found | The user is not an administrator, the container id is not a full container id, the container does not exist or is not visible, or it was removed after the review | Export is for administrators: [Access control](Usage-Access-Control#roles) |
| `This is the container dockmin runs in. It cannot be exported from dockmin.` | The container is the one dockmin runs in | None. dockmin's own container cannot be exported ([Containers](Usage-Containers#dockmins-own-container)) |
| `dockmin cannot establish which volumes its own container mounts on this host, so no container here can be exported until it can.` | dockmin's own mounts on the host are not known | [Containers](Usage-Containers#dockmins-own-container) |
| `The two passphrases do not match.` | `Seal under a passphrase` is chosen and the passphrases differ | Enter the same passphrase twice |
| `Choose how secret values are handled.` | The secret choice is neither `Seal under a passphrase` nor `Leave the values out` | Choose one of the two |
| `The passphrase must be 12 to 1024 characters.` | Values are marked, sealing is chosen and the passphrase is shorter than 12 or longer than 1024 characters | Enter a passphrase of 12 to 1024 characters |
| `A variable marked secret is not one of the container's variables.` | A marked name is not one of the container's variables | [Export confirmation](Usage-Export-Import-Containers#export-confirmation) |
| `A chosen volume is not one this container mounts.` | A chosen volume is not mounted by the container | [Export confirmation](Usage-Export-Import-Containers#export-confirmation) |
| `Another export is running, or the instance is at its export limit. Try again when one has finished.` | An export runs on the environment, or two run in the instance | Try again when one has finished ([Limits](Reference-Limits-Export-and-Import#export-limits)) |
| `{Who} started a {action} on it {N} seconds ago and it has not finished. Wait for it to complete, then try again.` | Another action holds a chosen volume. The action is `export`. `{Who}` is `You`, `Another user` or, for administrators, the holder's name | Wait for the action to complete, then try again |
| `This container changed since you reviewed it; nothing was exported.` | The form, environment, networks, image or volumes differ from the confirmation, or dockmin restarted since it | Review the export again |
| `Only volumes of the local driver can be exported. A plugin driver can run code on the host when its volume is mounted.` | A chosen volume's driver is not `local` | [Export confirmation](Usage-Export-Import-Containers#export-confirmation) |
| `The volume no longer exists.` | A chosen volume was removed | [Export confirmation](Usage-Export-Import-Containers#export-confirmation) |
| `The volume {name} is mounted in the container dockmin runs in. It cannot be exported from dockmin.` | A chosen volume is mounted in dockmin's container | [Export confirmation](Usage-Export-Import-Containers#export-confirmation) |
| `The host has no image to create the helper container from. Pull or load an image on the host, then try again.` | Volumes are chosen and the host has no image | Pull or load an image on the host, then try again |
| `A network the container is attached to could not be read.` | A user-defined network of the container cannot be read | [Troubleshooting environments](Troubleshooting-Environments) |
| `This container's configuration cannot be written to an export archive.` | The configuration exceeds a manifest limit: 16 user-defined networks, 65,536 characters in one environment value | [Limits](Reference-Limits-Export-and-Import#export-limits) |

- A host that is unreachable, answers unexpectedly or reports more data than dockmin reads shows the host message: [Troubleshooting environments](Troubleshooting-Environments).

## Import refusals

Container import archive messages. A refused upload shows the message beside `Archive` with ` Entry: {name}.` appended when one entry is at fault. The name is shown with unprintable characters replaced by `?`, cut to 80 characters. A refused upload is removed from disk at once.

| Message | Cause | Fix |
|---|---|---|
| `The archive holds a stack, not a container.` | A Compose or Swarm stack archive was uploaded | Import it as a stack: [Stack export and import](Usage-Export-Import-Stacks) |
| `The archive's members do not match its manifest.` | A member before `volumes/` other than `manifest.json`, a volume out of order, or a member the manifest does not declare | [Container export archive](Reference-Archive-Formats#container-export-archive) |
| `The archive's format version is {N}; this build reads up to 2.` | The archive has a newer `format_version` | [Format versions](Reference-Archive-Formats#format-versions) |
| `A volume's format version in the archive is {N}; this build reads up to 1.` | The `format_version` of a volume manifest inside the archive is newer | [Format versions](Reference-Archive-Formats#format-versions) |
| `The archive is larger than the upload limit.` | More than 7 GiB uploaded | [Limits](Reference-Limits-Export-and-Import#import-limits) |
| `There is not enough free space on the data volume for this upload.` | Less than 256 MiB free on the data volume after the upload's size | [Free space](Reference-Deployment#free-space) |

The messages about the integrity record and a volume's digest are those of the [stack import archive table](Troubleshooting-Export-Import-Stacks#stack-import-archive). The other archive messages (not gzip, unreadable, too large when extracted, no `manifest.json`, an invalid manifest, a missing or differing volume manifest, an entry that breaks a tar rule) are those of the [volume import archive table](Troubleshooting-Export-Import-Volumes#volume-import-archive).

## Container import confirmation

A refusal at the confirmation shows the review again with the error at the top, unless the table names another page. A refusal that created nothing keeps the upload held.

| Message | Cause | Fix |
|---|---|---|
| Not found | The user is not an administrator, or an environment or upload id has the wrong form | [Access control](Usage-Access-Control#roles) |
| `This upload is no longer held. Upload the archive again; nothing was changed.` | The upload is not held for this user and environment, was discarded, or is a stack archive | Choose `Upload the archive again` |
| `The plan changed since you reviewed it; nothing was changed.` | The plan differs from the review's, including after a rename without `Check the choices` | Choose `Check the choices`, then confirm |
| `Network {name}: {problem}; Volume {name}: {problem}; Host path {path}: {problem}; ...` | A network cannot be created, or a volume name is in use, invalid or repeated. Up to ten problems are listed | Rename the volume. For a name in use the message reads `Volume {name}: a volume with this name already exists.` Problems of a network and a repeated volume name are listed below the table |
| `The values of some secrets are neither opened nor entered.` | A secret is neither opened nor entered | Open the sealed values or enter each value ([Secret values](Usage-Export-Import-Containers-Import#secret-values)) |
| `Choose what to do with each host path the container binds.` | A host path has no choice | Choose `Keep the path` or `Replace it with a new named volume` for each |
| `This upload is already being imported.` | The upload is being imported | [Refusals](Usage-Export-Import-Containers-Import#refusals) |
| `The host has no image to create the helper container from. Pull or load an image on the host, then try again.` | The host has no image for the helper | Pull or load an image on the host, then try again |
| `A secret value is not UTF-8 text.` | An opened value is not UTF-8 | [Secret values](Usage-Export-Import-Containers-Import#secret-values) |
| `A volume with this name already exists.` or `A network with this name already exists.` | A volume or network of the name exists when its turn comes | Use another name. Shown on the review when nothing had been created, else `The upload is gone` |
| `An object is busy` page | Another action holds an archived or replacing volume. The action is `import` | [Busy volumes](Usage-Volumes#busy-volumes) |
| `Docker refused this network configuration.` or `Docker refused this volume configuration.` | Docker refused a network or volume create. An administrator sees the Engine's text under the message | Objects created before it are removed ([Networks](Usage-Export-Import-Containers-Import#networks), [Volumes and data](Usage-Export-Import-Containers-Import#volumes-and-data)) |
A `{problem}` of a network is one of:

- `Only the default address management driver is created.`
- `More than one address pool per family.`
- `its subnet overlaps the existing network {name}.`
- A message of the network form ([Networks](Usage-Export-Import-Containers-Import#networks)).

A volume name that two volumes of the import share reads `another volume of this import uses this name.`

## Secret value messages

| Message | Cause | Fix |
|---|---|---|
| `The passphrase did not open the archive. {N} attempts left in this session.` One attempt reads `The passphrase did not open the archive. 1 attempt left in this session.` | A wrong passphrase, a sealed value that was altered, or a modified manifest. A failed attempt counts | Enter the passphrase again, or enter each value by hand. A lost passphrase cannot be recovered: the rest of the archive is readable and importable without it ([Archive security](Reference-Security-Archives#export-sealing)) |
| Page `The archive was changed`: `The passphrase is right, but the archive's volume data or its integrity record was changed after the export. The upload was discarded; nothing was created.` | The archive is not the one that was exported. The attempt is not counted | Use another copy of the archive, or export again |
| `Too many wrong passphrases in this session. Sign in again to try more, or enter the secret values by hand.` | 5 attempts used in the sign-in, shared by container import and stack import | Sign in again, or enter the secret values by hand ([Limits](Reference-Limits-Export-and-Import#held-uploads)) |
| `Enter the passphrase.` | The passphrase field is empty. The attempt is not counted | Enter the passphrase |
| `This archive holds no sealed values.` | `Open the sealed values` was used, or a passphrase was sent, for an archive with no sealed values | Enter any secret values by hand |

## Import failure

A failed container import removes what it created.

| Message | Cause | Fix |
|---|---|---|
| `The archive's networks and volumes could not be created. Every object this import created was removed.` | A network or volume could not be created, or a volume could not be written | [Refusals](Usage-Export-Import-Containers-Import#refusals) |
| `The archive's networks and volumes could not be created. These could not be removed; remove them from the networks and volumes lists: {kind name, ...}.` | Objects were created, the import failed and some could not be removed | Remove the named objects from the lists ([Networks](Usage-Networks#remove), [Volumes](Usage-Volumes#remove)) |
| `The upload is gone` | A name was in use when its turn came after objects were created. The upload has been removed | [Refusals](Usage-Export-Import-Containers-Import#refusals) |

| Stage | Result |
|---|---|
| Before the first object is created | Nothing is changed. The upload stays held |
| A create or write fails | Every network and volume this import created is removed, in reverse order. A volume is removed without force. Only an object this import created is removed. The upload is removed |
| Docker refuses a create | Objects created before it are removed |
| The request is cancelled or the client leaves | The objects created are removed |
| The helper container | Removed when its volume has been written, however that ends |
| The form's values | Held only after every object was created and every access control claimed |

### Log entries

| Log entry | Cause | Fix |
|---|---|---|
| `container_import_unlock_failed` | An attempt to open sealed values failed. The entry carries the environment id. No passphrase, name or value is logged or recorded | [Secret value messages](#secret-value-messages) |
| `container_import_archive_altered` | The passphrase was right and the integrity record did not match. The upload was discarded. The entry carries the environment id | [Secret value messages](#secret-value-messages) |
| `container_import_control_claim_failed` | A claim for an object's access control could not be saved. The import continues. The object has no control and the activity row records `controls_created` `0` | [Access control](Usage-Access-Control) |

## Subpages

| Page | Content |
|---|---|
| [Volume messages](Troubleshooting-Export-Import-Volumes) | Volume export refusals, volume import archive, confirmation and failure |
| [Stack export and archive messages](Troubleshooting-Export-Import-Stacks) | Compose and Swarm stack export refusals, stack import archive checks |
| [Stack import messages](Troubleshooting-Export-Import-Stacks-Import) | Stack import confirmation, names and checks, failure |

## See also

- [Export and import](Usage-Export-Import)
- [Container export and import](Usage-Export-Import-Containers)
- [Volume export and import](Usage-Export-Import-Volumes)
- [Volume import](Usage-Export-Import-Volumes-Import)
- [Export and import limits](Reference-Limits-Export-and-Import)
- [Troubleshooting environments](Troubleshooting-Environments)
