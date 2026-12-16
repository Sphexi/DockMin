Swarm stack export downloads one managed Swarm stack as a gzip archive. Swarm stack import creates a managed Swarm stack, its volumes on the manager and their data from such an archive and starts its first deployment. Administrators only. The Compose stack pages describe the shared parts: [Compose stacks](Usage-Export-Import-Stacks).

## Export a Swarm stack

The archive holds the stack file, variables, companion files, build contexts and the data of the volumes chosen on the manager. Secret values are sealed under a passphrase or left out. Everything else in the archive is plain text.

1. Open `Export` on the stack page.
2. Read the confirmation.
3. Choose to seal the secret values or leave them out, enter the passphrase twice when sealing, and tick the volumes whose data goes into the archive.
4. Choose `Download archive`. The browser saves `stack-{namespace}-{YYYYMMDDTHHMMSSZ}.tar.gz`.

| Item | Value |
|---|---|
| Who | Administrators |
| Environment | A Swarm manager ([Swarm environments](Usage-Swarm#swarm-environments)) |
| Stack | A managed Swarm stack. A namespace that is not managed must be [adopted](Usage-Stacks-Swarm-Lifecycle#adopt) first. dockmin's own stack cannot be exported |
| Archive | The layout, manifest, limits and format version of the [Compose stack export](Usage-Export-Import-Stacks#export-a-compose-stack), with `kind` `swarm_stack`, `stack.stack_kind` `swarm` and `description` `Swarm stack {name}` |
| Secret values | The secret variables and secret companion files that dockmin stores, sealed or left out ([Sealing](Usage-Export-Import#sealing)). The cluster's configs and secrets are not read, and Swarm secret values that exist only in the cluster are not exported |
| Build contexts | Included when the stack's record holds any |
| Volumes | Chosen one by one. Only volumes visible on the manager are offered |
| Running tasks | Nothing is stopped. The confirmation names the running containers visible on the manager and states that volume data can be inconsistent |
| Writes | Nothing on the cluster. One helper container on the manager for each chosen volume, created and removed. Nothing on dockmin's disk |
| Lock | The stack by its folded name and each chosen volume, from the confirmed download until it ends |
| Concurrency | One export at a time on an environment, two in all, shared with volume, Compose stack and container exports |
| Import | [Import a Swarm stack](#import-a-swarm-stack) |
| Recorded | `stack_export_started` and `stack_exported`, with `stack_kind` `swarm`: [Stack export events](Reference-Activity-Events-Export-and-Import#stack-export) |

- A name that folds to the stack's name reaches it.
- What every export leaves out: [Comparison of object kinds](Usage-Export-Import#comparison-of-object-kinds).
- Member layout: [Swarm stack export archive](Reference-Archive-Formats#swarm-stack-export-archive).

## Export confirmation

The confirmation creates, locks and records nothing. Its elements are those of the [Compose confirmation](Usage-Export-Import-Stacks#export-confirmation), with these differences:

| Element | Text |
|---|---|
| Heading | `Export swarm stack {name} on {environment}?` |
| `Left out` | The Compose list, and `The values of Swarm secrets that exist only in the cluster: Docker does not return them, so only secret variables and secret files that dockmin stores can travel` |
| Alert `The stack is running` | The Compose text, ending `Nothing is stopped. Only the tasks on this manager node are visible here.` |
| Line when none runs | `No running container of this stack is visible. Tasks on other nodes cannot be seen from the manager.` |
| No volume | `No volume of this stack is visible on the host. A Swarm stack's volumes are created on the nodes that run its tasks; only the manager's are visible here.` |

### Volumes offered

| Item | Value |
|---|---|
| Offered | Volumes on the manager that carry the stack's namespace label, and named volumes mounted by the stack's task containers that are visible on the manager |
| Count | At most 64. More are counted and cannot be chosen ([Limits](Reference-Limits-Export-and-Import#export-limits)) |
| Other nodes | A volume that exists only on another node is not offered and is not exported |
| Not selectable, helper, size, consistency | As for a [Compose stack export](Usage-Export-Import-Stacks#export-confirmation) |
| Running containers | The stack's containers visible on the manager, in state `running`, `paused` or `restarting` |

## Export refusals

The refusals are those of a [Compose stack export](Usage-Export-Import-Stacks#export-refusals), with these differences. Messages: [Swarm stack export refusals](Troubleshooting-Export-Import-Stacks#swarm-stack-export-refusals).

- An environment that is not a Swarm manager the user can see.
- A service of the namespace that is the one that runs the container dockmin runs in, or any Swarm stack [while that service is unknown](Usage-Swarm-Services#while-dockmins-own-service-is-unknown).
- Another action holding the stack, by its folded name, or a chosen volume. The action in the busy message is `export`.
- A manager that is no longer an active Swarm manager, or whose swarm is locked.

## Import a Swarm stack

Import creates one managed Swarm stack from a stack export archive, creates and fills its volumes on the manager, and starts its first deployment. The upload, validation, passphrase, host paths, credential choices, confirmation, failure behaviour and limits are those of the [Compose stack import](Usage-Export-Import-Stacks-Import), with the differences on this page.

1. Open `Import stack` on the Swarm stack list.
2. Choose the archive and `Upload and check`. Nothing is created.
3. Open the sealed values with the passphrase, or enter each secret value, when the archive holds secrets.
4. Read the review. Change the name if a name is in use, decide each host path, and choose a credential set for each image, then choose `Check the choices`.
5. Choose `Import stack`. The stack, its volumes and their data are created, and the progress page of the first deployment opens.

| Item | Value |
|---|---|
| Who | Administrators |
| Environment | A Swarm manager. A Swarm stack imports only into a Swarm environment |
| Accepts | An archive whose manifest `kind` is `swarm_stack`. A Compose stack archive and a container archive are refused at upload |
| Upload page | `The archive must hold a Swarm stack written by a stack export.` |
| Compose stack archive refusal | `The archive holds a Compose stack. Import it from the Compose stacks list.` |
| Container archive refusal | `The archive holds a container. Import it from the Containers list.` |
| Objects | Services, networks, configs and secrets of the stack, and its volumes |
| Secret values | The secret variables and secret companion files that were exported. Swarm secrets that existed only in the cluster are not in the archive |
| Volumes | Created and filled on the manager the environment connects to |
| Deploy | Starts as a stack job through the Engine ([Swarm stack deployment](Usage-Stacks-Swarm-Lifecycle#deploy-and-redeploy)) |
| Owner | The importing administrator. No team or other grant is carried |
| Upload, validation, hold, limits | As the Compose import: 7 GiB as uploaded, 3,600 seconds, held 30 minutes ([Limits](Reference-Limits-Export-and-Import#import-limits)) |
| Recorded | `stack_imported` with `stack_kind` `swarm`, then `stack_deployed`: [Stack import events](Reference-Activity-Events-Export-and-Import#stack-import) |

- `Import stack` sits beside `Create stack` on the Swarm stack list, for administrators.
- The texts of the [Compose import](Usage-Export-Import-Stacks-Import) apply, with `Swarm stack` for `Compose stack`.

## Import review

| Section | Difference from the Compose review |
|---|---|
| `The archive` | Kind `Swarm stack` |
| `Objects it creates` | `service`, `network`, `config`, `secret`. A config or secret reads `named when it is deployed` in `Note`. A network that is `external` is not listed |
| `Name` | Checked against the [Compose stack name](Usage-Stacks-Compose-File#stack-names) grammar, lower case only. A name that breaks it, including an archived name with upper case letters, is shown with the message beside `Name`, and `Import stack` is refused until the name follows it |
| Collisions | `stack`, `volume`, `network`, `service`, `config`, `secret`. A Swarm namespace, a Compose project and a stack of either kind with the name in any case is a `stack` collision |
| Images | One picker for each image the file names ([Swarm images and credentials](Usage-Stacks-Swarm-Compose-File#images-and-credentials)) |
| Host paths | The same choices, with the text of the Compose review, for every bind source and every volume `device` of the translated services ([Host paths](Usage-Export-Import-Stacks-Import-Resources#host-paths)). The import creates no directory |
| Digest | `On this host` reports the digest the manager holds for the reference |

Collision texts for the added kinds: `A service with this name already exists and does not belong to this stack.` The same sentence with `config` or `secret` for `service`.

## Volumes

| Item | Value |
|---|---|
| Where | On the manager the environment connects to. A Swarm service whose task runs on another node does not see the volume |
| Created with | Driver `local`, the label `com.docker.stack.namespace` set to the stack name and the label `dockmin.import`, with a value unique to the import. Archived labels and driver options are not applied |
| Volume without the import label | A volume Docker answers the create with that lacks the label is refused as a name in use and left untouched |
| Written | Before the stack record is stored, through a helper container on the manager ([Volumes](Usage-Export-Import-Stacks-Import-Resources#volumes)) |
| Matching, data rules, helper | As for a [Compose stack import](Usage-Export-Import-Stacks-Import-Resources#volumes) |
| First deployment | The [existing-object check of a Swarm stack](Usage-Stacks-Swarm-Compose-File-Resources#objects-that-already-exist) accepts a volume this import created only with the creation time the manager reported then |
| A project volume the import did not create | Such as one a failed first deployment made. It is judged by the namespace label, so a failed first deployment can be retried |
| Binding ends | When the first deployment succeeds, when the stack is removed or forgotten, and when the import fails |
| After a restart before the first deployment | The binding is gone. A volume is accepted when its `com.docker.stack.namespace` label equals the stack name in any case and it has no access control of its own |

## Import refusals

The refusals, pages, messages and fixes are those of the [Compose import refusals](Usage-Export-Import-Stacks-Import-Resources#refusals), with these differences. Messages: [Stack import messages](Troubleshooting-Export-Import-Stacks-Import#stack-import-confirmation).

- Import into an environment that is not a Swarm manager the user can see, or whose manager is no longer active or has a locked swarm.

## See also

- [Compose stack export and import](Usage-Export-Import-Stacks)
- [Compose stack import](Usage-Export-Import-Stacks-Import)
- [Export and import](Usage-Export-Import)
- [Swarm stacks](Usage-Stacks-Swarm)
- [Swarm stack export archive](Reference-Archive-Formats#swarm-stack-export-archive)
- [Stack import and export messages](Troubleshooting-Export-Import-Stacks-Import#stack-import-confirmation)
