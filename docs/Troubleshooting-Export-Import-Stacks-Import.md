Messages shown when a stack import review is confirmed, and when a confirmed import fails. A Swarm stack import has the same messages.

## Stack import confirmation

A refusal at the confirmation shows the review again with the error summarised at the top, unless the cause names another page. A refusal that created nothing keeps the upload held. Swarm stack import has the same refusals.

| Message | Cause | Fix |
|---|---|---|
| Not found | The user is not an administrator, or the environment or upload id is wrong | [Access control](Usage-Access-Control#roles) |
| `This upload is no longer held. Upload the archive again; nothing was changed.` (page `The upload is gone`) | The upload is not held for this user, sign-in and environment, or was discarded | Choose `Upload the archive again` |
| `The plan changed since you reviewed it; nothing was changed.` | The plan differs from the review's: a rename without a check, a change on the host, or a restart of dockmin | Choose `Check the choices`, then `Import stack` |
| `Names this import would create are already in use: {kind} {name}; ...` for up to ten, with the table of collisions | A name collides | Change the name and choose `Check the choices`, or discard the upload ([Import review](Usage-Export-Import-Stacks-Import#rename-and-collisions)) |
| `The values of some secrets are neither opened nor entered.` | A secret is neither opened nor entered | Open the sealed values or enter each value ([Secret values](Usage-Export-Import-Stacks-Import#secret-values)) |
| `Choose what to do with each host path the stack uses.` | A host path has no choice | Choose `Keep the path` or `Replace it with a new named volume` for each ([Host paths](Usage-Export-Import-Stacks-Import-Resources#host-paths)) |
| `This upload is already being imported.` | The upload is being imported | [Compose stack import](Usage-Export-Import-Stacks-Import) |
| `The volume's device option names a path that the container dockmin runs in has mounted, or dockmin cannot establish which paths it mounts. Data cannot be imported into it from dockmin.` | A volume's `device` is a path dockmin's own container mounts, or dockmin's mounts are not known | [Host-backed volumes](Usage-Export-Import-Stacks-Import-Resources#host-backed-volumes-and-helper-image) |
| `Confirm writing onto each host path or share a volume mounts: {paths}.` | A volume bound to a host path or share is not confirmed | Tick `Write the archive's data onto {path or type}` for each |
| `The directory or share {target} already holds files or could not be read as empty. Nothing is written onto existing files.` and the removal sentence | A volume bound to a host path or share holds a file or cannot be read as empty | [Failure behaviour](Usage-Export-Import-Stacks-Import-Resources#failure-behaviour) |
| `Choose how to pull this image.` beside the image | An image has no credential choice | Choose `Anonymous (no credentials)` or a credential set ([Images and credentials](Usage-Export-Import-Stacks-Import-Resources#images-and-credentials)) |
| `The host has no image to create the helper container from. Pull or load an image on the host, then try again.` | The host has no image for the helper | Pull or load an image on the host, then check the import again |
| `The stack file cannot be rewritten to replace host paths; keep the paths a file it extends or includes binds.` | The stack file cannot be rewritten to replace host paths | Choose `Keep the path` |
| `The bind mount of service {service} at {target} has no source path that can be resolved.` | A bind mount of the resolved stack has no source | [Host paths](Usage-Export-Import-Stacks-Import-Resources#host-paths) |

## Names, checks and busy objects

A name that is in use, a refused stack file, a busy object, a full job queue and an unreachable host stop the import after the review is confirmed.

| Message | Cause | Fix |
|---|---|---|
| `A stack, Compose project or Swarm namespace with this name already exists.` | The stack name is in use | [Collisions](Usage-Export-Import-Stacks-Import#rename-and-collisions) |
| `A volume with this name already exists and does not belong to this stack.` | A volume with the name exists | [Collisions](Usage-Export-Import-Stacks-Import#rename-and-collisions) |
| `A network with this name already exists and does not belong to this stack.` | A network with the name exists | [Collisions](Usage-Export-Import-Stacks-Import#rename-and-collisions) |
| `A container with this name already exists.` | A container with the name exists, in any state | [Collisions](Usage-Export-Import-Stacks-Import#rename-and-collisions) |
| `A service with this name already exists and does not belong to this stack.` | A Swarm service with the name exists. `config` and `secret` read the same | [Collisions](Usage-Export-Import-Stacks-Import#rename-and-collisions) |
| The check's messages | The stack file is refused by the checks of a create | [Checks](Usage-Stacks-Compose-File-Checks#checks) |
| The busy message | Another action holds the stack or a volume | [Locks and busy](Usage-Stacks-Deploy#locks-and-busy) |
| `Too many operations are running` | No job slot is free. Nothing is created | [Operation progress](Usage-Stacks-Deploy#operation-progress) |
| The host message | The host is unreachable or did not answer in time | [Troubleshooting environments](Troubleshooting-Environments) |
| `This environment is not an active Swarm manager, or its swarm is locked.` | A Swarm import, and the manager is no longer an active Swarm manager or its swarm is locked | [Troubleshooting environments](Troubleshooting-Environments) |

## Stack import failure

| Message | Cause | Fix |
|---|---|---|
| `The archive's data could not be written to the host. Every volume this import created was removed.` (page `The import failed`) | A volume could not be written, or a later check refused the stack | [Failure behaviour](Usage-Export-Import-Stacks-Import-Resources#failure-behaviour) |
| `The archive's data could not be written to the host. These volumes could not be removed; remove them from the volumes list: {names}.` | The import failed and some volumes it created could not be removed | Remove the named volumes from the volumes list |

| Stage | Result |
|---|---|
| Before the first volume is created | Nothing is changed. The upload stays held |
| A volume cannot be written, or a later check refuses the stack | Every volume the import created is removed, in reverse order, without force. No stack record is written. The upload is removed |
| A volume bound to a host path or share holds a file | The volumes the import created are removed. Files already written to a host path or share by an earlier volume stay there |
| The request is cancelled or the client leaves | The volumes are removed |
| The stack record | Written last, in one transaction with the success row. A failed import leaves none |

| Message | Cause | Fix |
|---|---|---|
| `The compose stack {name} exists with its files, variables and volume data. Deploy it from its page.` (alert `The stack was not deployed`) | The import completed and the deployment job could not start | Deploy the stack from its page ([Deploy](Usage-Stacks-Deploy#deploy-and-redeploy)) |

## See also

- [Compose stack import](Usage-Export-Import-Stacks-Import)
- [Host paths, volumes and deploy](Usage-Export-Import-Stacks-Import-Resources)
- [Swarm stack export and import](Usage-Export-Import-Stacks-Swarm)
- [Troubleshooting stack export and archive checks](Troubleshooting-Export-Import-Stacks)
- [Troubleshooting export and import](Troubleshooting-Export-Import)
