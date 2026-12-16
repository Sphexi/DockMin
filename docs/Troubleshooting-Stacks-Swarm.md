Reasons and messages of Swarm stack operations: create, deploy, redeploy, save, adopt, remove and dismiss.

## Swarm stack errors

| Message | Cause | Fix |
|---|---|---|
| Reason `invalid` | A field, a value, a name or a limit broke its rule, or a service would change mode | See [Checks](Usage-Stacks-Swarm-Compose-File#checks) |
| Reason `invalid_compose` | The YAML broke a rule, Docker Compose rejected the file, or it did not finish in time | See [Checks](Usage-Stacks-Swarm-Compose-File#checks) |
| Reason `refused_construct` | The file holds a key refused for Swarm, or the Compose pre-check refused it | See [Refused keys](Usage-Stacks-Swarm-Compose-File#refused-keys) |
| Reason `restricted` | A standard-user restriction, a reserved label, a member the user cannot change, or a credential rebind | See [Standard user restrictions](Usage-Stacks-Swarm-Compose-File#standard-user-restrictions) |
| Reason `secret_in_config` | A config, a service string or a setting of a network, config or secret contains a secret value of 8 characters or more. An ordinary word, such as `postgres`, is found in an image name too | Make an ordinary word a plain variable. See [Configs and secrets](Usage-Stacks-Swarm-Compose-File-Resources#configs-and-secrets) |
| Reason `too_large` | The Compose file is over 128 KiB, a companion file is over 64 KiB, or the stack would hold more than 20 files or 128 KiB of files | See [Limits](Reference-Limits-Swarm#swarm-stacks) |
| Reason `file_missing` | A reference names a file that is not added to the stack | See [The reference rule](Usage-Stacks-Variables-and-Files#the-reference-rule) |
| Reason `file_in_use` | A file cannot be removed while a document names it | See [Add, edit and remove a file](Usage-Stacks-Variables-and-Files#add-edit-and-remove-a-file) |
| `A stack or Compose project with this name already exists on this environment.` (reason `name_in_use`) | A stack of either kind, a Compose project, a labelled service, config, secret or network, or a labelled container or volume has the name in any case | See [Stack names](Usage-Stacks-Swarm#stack-names) |
| Reason `preexisting_objects` | The deployment found objects that already exist on the cluster | See [Objects that already exist](Usage-Stacks-Swarm-Compose-File-Resources#objects-that-already-exist) |
| Reason `network_differs` | A network the file names differs from the existing one | See [Networks](Usage-Stacks-Swarm-Compose-File-Resources#networks) |
| Reason `port_in_use` | A published port collides with another service | See [Port collisions](Usage-Stacks-Swarm-Compose-File-Resources#port-collisions) |
| Reason `port_range_too_large` | The file publishes more than 1024 host ports | See [Port collisions](Usage-Stacks-Swarm-Compose-File-Resources#port-collisions) |
| `This stack changed since you reviewed it; nothing was changed.` (reason `changed_since_review`) | The file, the inputs (variables and files), the plan or the members differ from those the confirmation or form was opened with. For a redeploy by `container-updater`, a service changed after the plan was made | Reopen the form or confirmation; a progress page links to it. See [Refusals after the confirmation](Usage-Stacks-Swarm-Lifecycle#refusals-after-the-confirmation) |
| Reasons `pending_changes`, `would_remove`, `would_create`, `drifted`, `unresolved` | A redeploy by `container-updater` was refused. Reached only by the automation | See [Redeploy by container-updater](Usage-Stacks-Swarm-Lifecycle#redeploy-by-container-updater) |
| Reason `object_busy` | Another operation holds the stack or an object it touches | See [Progress and locks](Usage-Stacks-Swarm-Lifecycle#progress-and-locks) |
| Reasons `credential_choice_required`, `credential_unavailable` | A pulled image needs a credential choice, or the chosen set cannot be used | On a progress page, choose `Review the redeploy again` and choose the set there. See [Images and credentials](Usage-Stacks-Swarm-Compose-File#images-and-credentials) |
| Reason `secrets_unreadable` | A stored secret variable or secret file cannot be decrypted with the server's key | See [Encryption troubleshooting](Troubleshooting-Encryption) |
| `Docker refused to {create\|update\|remove} {kind} {name}.` (reason `engine_rejected`) | Docker refused to create, update or remove an object | See [Swarm stack lifecycle](Usage-Stacks-Swarm-Lifecycle). A redeploy continues from the cluster as it is. After a failed remove, remove the stack again |
| Reason `not_swarm_manager` | The host is no longer an active Swarm manager, or its swarm is locked | See [Swarm](Usage-Swarm) |
| Reasons `compose_unavailable`, `compose_version_unsupported`, `compose_busy` | No Compose binary, a version below the floor, or no Compose process slot free | See [Compose requirement](Troubleshooting-Stacks-Compose-CLI#compose-requirement) |
| `The operation did not finish in time. What it did on the host is not known.` or `The operation ran, but dockmin could not record the result.` (reason `outcome_unknown`) | The deadline (`DOCKMIN_COMPOSE_TIMEOUT_SECONDS`) passed, or the result could not be recorded | Check the stack's services before trying again. See [Operation progress](Usage-Stacks-Deploy#operation-progress). A redeploy continues from the cluster as it is |
| Reasons `unreachable`, `unsupported`, `credentials`, `engine` | The host of the environment failed, as for a Compose stack | See [Deploy errors](Troubleshooting-Stacks-Deploy#compose-operation-failures) |
| Reason `too_many_operations` | Too many stack operations are running | See [Operation progress](Usage-Stacks-Deploy#operation-progress) |

A request that ended before its operation did is recorded with reason `interrupted`. No response carries it.

## Names and adopt

### Stack names

| Message | Cause | Fix |
|---|---|---|
| `Use 1 to 63 letters, digits, '-' and '_', starting with a letter or digit.` | The name breaks the grammar. Other input is refused, never changed | [Stack names](Usage-Stacks-Swarm#stack-names) |
| `Enter a name for the stack.` | The name is empty | [Stack names](Usage-Stacks-Swarm#stack-names) |

### Adopt

| Message | Cause | Fix |
|---|---|---|
| `Use the name exactly as the stack's objects spell it.` | The adopted name differs in case from the namespace's objects | Type the name exactly as the objects spell it |
| `No Swarm stack has this name on this environment.` | The cluster holds no namespace of that name | [Adopt](Usage-Stacks-Swarm-Lifecycle#adopt) |

## Checks and standard user restrictions

### Checks

| Message | Cause | Fix |
|---|---|---|
| `Docker Compose rejected this file.` | Compose cannot resolve the file. Its scrubbed error text is in a collapsible block | [Checks](Usage-Stacks-Swarm-Compose-File#checks) |
| `Docker Compose did not finish checking this file in time.` | Compose ran out of time | [Checks](Usage-Stacks-Swarm-Compose-File#checks) |
| `Swarm cannot change a service between replicated and global mode.` | The file changes a service's mode | [Checks](Usage-Stacks-Swarm-Compose-File#checks) |

### Standard users, credentials and external objects

| Message | Cause | Fix |
|---|---|---|
| The credential picker is shown again for each reference | Several sets fit a reference and none was chosen | [Standard user restrictions](Usage-Stacks-Swarm-Compose-File#standard-user-restrictions) |
| A refusal that names the credential set as unusable | The chosen set cannot be used | [Standard user restrictions](Usage-Stacks-Swarm-Compose-File#standard-user-restrictions) |
| A refusal for a credential choice that differs from the binding | A standard user chose a set other than the bound one | [Standard user restrictions](Usage-Stacks-Swarm-Compose-File#standard-user-restrictions) |
| `Only administrators may use {restricted use}.` | A standard user's file uses an option reserved for administrators. The message names the Compose path and, when the specification check found it, the specification path in parentheses | [Standard user restrictions](Usage-Stacks-Swarm-Compose-File#standard-user-restrictions) |
| `This config is not available.` | An external config is missing or the user has no read access | [Standard user restrictions](Usage-Stacks-Swarm-Compose-File#standard-user-restrictions) |
| `This secret is not available.` | An external secret is missing or the user has no write access | [Standard user restrictions](Usage-Stacks-Swarm-Compose-File#standard-user-restrictions) |
| `This volume is not available.` | An existing named volume is not accessible | [Standard user restrictions](Usage-Stacks-Swarm-Compose-File#standard-user-restrictions) |
| `You cannot change every object in this stack.` | A standard user's check of a changed file, save, redeploy or remove while a member of the namespace is not visible and writable to them | [Standard user restrictions](Usage-Stacks-Swarm-Compose-File#standard-user-restrictions) |
| `Service {name} would use options your role cannot deploy; nothing was sent for it.` | The final specification check found an option reserved for administrators | [Standard user restrictions](Usage-Stacks-Swarm-Compose-File#standard-user-restrictions) |

## Create, deploy, remove and dismiss

| Message | Cause | Fix |
|---|---|---|
| `The stack exists but was not deployed; redeploy it from its page.` | No job slot was free after the create step | Redeploy it from its page |
| `The entry still has containers or services` | A namespace with a service cannot be dismissed | [Deploy and redeploy](Usage-Stacks-Swarm-Lifecycle#deploy-and-redeploy) |

## See also

- [Stack troubleshooting](Troubleshooting-Stacks)
- [Swarm stack lifecycle](Usage-Stacks-Swarm-Lifecycle)
- [Swarm stacks](Usage-Stacks-Swarm)
- [Swarm Compose file messages](Troubleshooting-Stacks-Swarm-File)
- [Compose binary and process messages](Troubleshooting-Stacks-Compose-CLI)
