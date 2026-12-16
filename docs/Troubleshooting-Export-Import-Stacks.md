Messages shown when a Compose or Swarm stack export is refused, and when a stack archive upload is refused. Messages of the import review and of a failed import are on [Troubleshooting stack import](Troubleshooting-Export-Import-Stacks-Import).

## Stack export refusals

A refusal before a stack export download starts shows a page with the message and, for a conflict or an unreachable host, a `Review again` link. Nothing is read from a volume and no helper container exists unless the cause says otherwise.

| Message | Cause | Fix |
|---|---|---|
| Not found | The user is not an administrator, the name is not a stack name, or the stack does not exist, is not managed or is a Swarm stack | [Access control](Usage-Access-Control#roles). An unmanaged project is [adopted](Usage-Stacks-Adopt) first |
| `The stack {name} contains the container dockmin runs in. It cannot be exported from dockmin.` | The stack is dockmin's own, or a container of the project is the one dockmin runs in | None. dockmin's own stack cannot be exported |
| `dockmin cannot establish which volumes its own container mounts on this host, so no volume here can be exported until it can.` | dockmin's own mounts on the host are not known | [Containers](Usage-Containers#dockmins-own-container) |
| `Choose to seal the secrets or to leave them out.` | The secret choice is neither sealing nor leaving the values out | Choose one of the two |
| `The two passphrases do not match.` | The passphrases differ | Enter the same passphrase twice |
| `The passphrase must be 12 to 1024 characters.` | The passphrase is shorter than 12 or longer than 1024 characters | Enter a passphrase of 12 to 1024 characters |
| `A chosen volume is no longer one of this stack's volumes.` | A chosen volume is not one the stack offers | [Export confirmation](Usage-Export-Import-Stacks#export-confirmation) |
| `Choose at most 64 volumes.` | More than 64 volumes are chosen | [Limits](Reference-Limits-Export-and-Import#export-limits) |
| `An export is already running on this environment, or too many are running on this instance. Try again when one has finished.` | An export runs on the environment, or two run in the instance. Volume, stack and container exports share the limit | Try again when one has finished ([Limits](Reference-Limits-Export-and-Import#export-limits)) |
| `{Who} started a {action} on it {N} seconds ago and it has not finished. Wait for it to complete, then try again.` | Another action holds the stack or a chosen volume. The action is `export`. `{Who}` is `You`, `Another user` or, for administrators, the holder's name | Wait for it to complete, then try again |
| `The stack changed after you reviewed it. Review it again.` | The stack's file, variables, files or build contexts differ from the confirmation | Review the export again |
| `The volume {name} no longer exists.` | A chosen volume was removed after the review | [Export confirmation](Usage-Export-Import-Stacks#export-confirmation) |
| `Only volumes of the local driver can be exported. A plugin driver can run code on the host when its volume is mounted.` | A chosen volume's driver is not `local` | [Export confirmation](Usage-Export-Import-Stacks#export-confirmation) |
| `The volume {name} is mounted in the container dockmin runs in. It cannot be exported from dockmin.` | A chosen volume is mounted in dockmin's container | [Export confirmation](Usage-Export-Import-Stacks#export-confirmation) |
| `The host has no image to create the helper container from. Pull or load an image on the host, then try again.` | Volumes are chosen and the host has no image | Pull or load an image on the host, then try again |
| `A stored secret cannot be read with this server's key.` | Sealing is chosen and a stored secret cannot be decrypted | [Encryption](Administration-Encryption) |

- A host that is unreachable, answers unexpectedly or reports more data than dockmin reads shows the host message: [Troubleshooting environments](Troubleshooting-Environments).
- An export that fails after the download started ends without the gzip trailer, so the file does not decompress cleanly.

## Swarm stack export refusals

Swarm stack export has the refusals above, with these differences.

| Message | Cause | Fix |
|---|---|---|
| Not found | The environment is not a Swarm manager the user can see | [Swarm environments](Usage-Swarm#swarm-environments) |
| `The stack {name} contains the container dockmin runs in. It cannot be exported from dockmin.` | A service of the namespace is the one that runs the container dockmin runs in | None. dockmin's own stack cannot be exported |
| `{Who} started a {action} on it {N} seconds ago and it has not finished. Wait for it to complete, then try again.` | Another action holds the stack, by its folded name, or a chosen volume | Wait for it to complete, then try again |
| `This environment is not an active Swarm manager, or its swarm is locked.` | The manager is no longer an active Swarm manager, or its swarm is locked | [Troubleshooting environments](Troubleshooting-Environments) |

## Stack import archive

Stack import archive messages. A refused upload shows the message beside `Archive` and is removed from disk at once. The entry named is shown with unprintable characters replaced by `?`, cut to 80 characters.

| Message | Cause | Fix |
|---|---|---|
| `The file is not a gzip archive.` | The file is not gzip | [Upload and archive checks](Usage-Export-Import-Stacks-Import#upload-and-archive-checks) |
| `The file is not a readable export archive.` | A truncated or corrupt stream, or an unreadable tar | [Compose stack export archive](Reference-Archive-Formats#compose-stack-export-archive) |
| `The archive extracts to more than the limit.` | More decompressed bytes than the ceiling | [Limits](Reference-Limits-Export-and-Import#import-limits) |
| `The archive does not start with manifest.json.` | The first member is not `manifest.json` | [Compose stack export archive](Reference-Archive-Formats#compose-stack-export-archive) |
| `The archive's manifest.json is too large.` | `manifest.json` is over 16 MiB | [Limits](Reference-Limits-Export-and-Import#import-limits) |
| `The archive's manifest.json is not a valid export manifest.` | The manifest is not valid, is nested deeper than the JSON reader allows, or its `volumes` is not a list | [Compose stack export archive](Reference-Archive-Formats#compose-stack-export-archive), [Format versions](Reference-Archive-Formats#format-versions) |
| `The archive's format version is {N}; this build reads up to {M}.` | The manifest's `format_version` is above the version this release reads | [Format versions](Reference-Archive-Formats#format-versions) |
| `A volume's format version in the archive is {N}; this build reads up to {M}.` | The `format_version` of a volume manifest inside the archive is above the version this release reads | [Format versions](Reference-Archive-Formats#format-versions) |
| `The archive's members do not match its manifest.` With ` Entry: {name}.` when one entry is at fault | A member the manifest does not declare, a missing or repeated document, a wrong size or digest, or volumes out of order | [Compose stack export archive](Reference-Archive-Formats#compose-stack-export-archive) |
| `The archive holds a document that is not usable.` | A declared document that is not a regular file or is over its limit | [Limits](Reference-Limits-Export-and-Import#import-limits) |
| `A document of the archive is not UTF-8 text.` | A stack file or companion file that is not UTF-8 | [Compose stack export archive](Reference-Archive-Formats#compose-stack-export-archive) |
| `The archive does not hold a stack.` | The manifest holds no stack | [Compose stack export archive](Reference-Archive-Formats#compose-stack-export-archive) |
| `A volume manifest of the archive is not valid.` | A volume manifest is not valid | [Compose stack export archive](Reference-Archive-Formats#compose-stack-export-archive) |
| `A volume manifest of the archive differs from the archive's manifest.` | A volume manifest differs from the top-level one | [Compose stack export archive](Reference-Archive-Formats#compose-stack-export-archive) |
| `A volume of the archive has no manifest.` | A volume of the archive has no manifest | [Compose stack export archive](Reference-Archive-Formats#compose-stack-export-archive) |
| `Volume {index}: ` followed by the message of a volume archive refusal | An entry of a volume breaks a rule | [Volume import archive](Troubleshooting-Export-Import-Volumes#volume-import-archive) |
| `Volume {index}: the data does not match the digest taken of it. The archive is damaged or was changed.` | A volume's data is not what the integrity record describes, or the held file changed after the review | Use another copy of the archive. [Integrity record](Reference-Archive-Formats#integrity-record) |
| `The archive ends without its integrity record. It is incomplete or was changed.` | A format version 2 archive without `integrity.json` | Use another copy of the archive. [Integrity record](Reference-Archive-Formats#integrity-record) |
| `The archive's integrity record is not valid.` | `integrity.json` is not JSON or breaks its schema | [Integrity record](Reference-Archive-Formats#integrity-record) |
| `The archive's integrity record does not match its manifest.` | The record names another archive, manifest, version or list of volumes, or has a MAC only one of the two expects | [Integrity record](Reference-Archive-Formats#integrity-record) |
| `The archive has a member after its integrity record.` | A member follows `integrity.json` | [Integrity record](Reference-Archive-Formats#integrity-record) |
| `The archive holds a Swarm stack. Import it from the Swarm stacks list.` | A Swarm stack archive was uploaded to a Compose import | Import it from the Swarm stacks list |
| `The archive holds a Compose stack. Import it from the Compose stacks list.` | A Compose stack archive was uploaded to a Swarm import | Import it from the Compose stacks list |
| `The archive holds a container. Import it from the Containers list.` | A container archive was uploaded to a stack import | Import it from the Containers list |
| `The archive is larger than the upload limit.` | More than 7 GiB uploaded | [Limits](Reference-Limits-Export-and-Import#import-limits) |
| `There is not enough free space on the data volume for this upload.` | Less than 256 MiB free on the data volume after the upload's size | [Free space](Reference-Deployment#free-space) |

## See also

- [Compose stack export and import](Usage-Export-Import-Stacks)
- [Swarm stack export and import](Usage-Export-Import-Stacks-Swarm)
- [Compose stack export archive](Reference-Archive-Formats#compose-stack-export-archive)
- [Export and import limits](Reference-Limits-Export-and-Import)
- [Troubleshooting export and import](Troubleshooting-Export-Import)
