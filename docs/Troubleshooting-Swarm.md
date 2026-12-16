Messages of the Swarm pages, grouped by object. Each message is shown as dockmin words it.

Docker's own error text is shown to administrators only, under the message, in a block headed `Docker said`. The text is scrubbed, reduced to one line and cut to 300 characters. It appears only when Docker refused the request with a message, and is never written to a log line or activity row. The block appears on the service create and edit forms and on the problem page `Docker refused the action`. Task and update messages ([Tasks](Usage-Swarm-Services#tasks)) are shown to everyone who may read them.

## Service errors

| Message | Cause | Fix |
|---|---|---|
| `{Who} started a {action} on it {N} seconds ago and it has not finished. Wait for it to complete, then try again.` (title `This object is busy`) | Another action holds the service, config, secret or node. `{Who}` is `You`, `Another user` or, to administrators, the holder's name. `{action}` is `update`, `scale`, `force_update`, `rollback`, `remove`, `availability`, `role`, `labels`, or for `container-updater` `update_image` or `refresh_credentials` | Wait for the action to complete, then try again. See [Locks and busy](Usage-Swarm#locks-and-busy) |
| `This service changed since you reviewed it; nothing was changed.` (title `It changed since you reviewed it`) | The service's version differs from the one reviewed. Also shown when a refused update leaves a different version | Choose `Review again`. See [Version binding](Usage-Swarm-Services-Create#version-binding) |
| `A service with this name already exists.` (title `The name is already used`) | Create used a name a service already has | See [Form fields](Usage-Swarm-Services-Create-Fields#form-fields) |
| `Only a service in replicated mode can be scaled.` (title `This service cannot be scaled`) | Scale on a global or job service | See [Scale](Usage-Swarm-Services#scale) |
| `Replicas must be between 0 and {maximum}.` | The count is above 1000 for an administrator or 100 for a standard user | See [Scale](Usage-Swarm-Services#scale) |
| `Replicas apply only to replicated mode.` | Replicas given in global mode | See [Form fields](Usage-Swarm-Services-Create-Fields#form-fields) |
| `This service has no previous configuration to roll back to.` (title `There is nothing to roll back to`) | The service has no previous configuration | See [Roll back](Usage-Swarm-Services#roll-back) |
| `A service cannot change between replicated and global mode. Create a new one.` | An edit changed the mode | See [Edit and review](Usage-Swarm-Services-Create#edit-and-review) |
| `Docker refused this service configuration.` (title `Docker refused the action`) | Docker refused the specification, with the same version as reviewed | Choose `Review again`. The `Docker said` block, shown to administrators, gives Docker's reason |
| `Created. The image could not be pinned to a digest, so nodes may run different images of this tag.` | The digest lookup failed; the service was created or updated with the image as typed | See [Images and registry credentials](Usage-Swarm-Services-Create#images-and-registry-credentials) |
| `Created, but its ownership could not be recorded. An administrator can assign access to it.` | The object was created and saving its access control failed. The default access policy applies | An administrator assigns access on the object's Access tab. See [Ownership](Usage-Swarm#access-and-ownership) |
| `This service runs the container dockmin runs in. It cannot be changed or removed from dockmin; restart dockmin from Administration > Instance.` (title `Protected`) | Edit, scale, force update, roll back, remove, image update or credential renewal on the service that runs dockmin | Restart dockmin from [Instance](Administration-Instance#restart-dockmin) |
| `The stack {name} contains the container dockmin runs in. It cannot be stopped, removed or redeployed from dockmin; restart dockmin from Administration > Instance.` | A Swarm stack remove, deploy or redeploy would change the service that runs dockmin | Restart dockmin from [Instance](Administration-Instance#restart-dockmin) |
| `The stack {name} contains the container dockmin runs in. It cannot be exported from dockmin.` | A Swarm stack export names the service that runs dockmin | See [dockmin's own service](Usage-Swarm-Services#dockmins-own-service) |
| `dockmin cannot yet tell whether this is the service it runs as, so the service cannot be changed or removed. If this lasts, add the Docker host dockmin runs on as an environment.` (title `Protected`) | Activity reason `self_identity_incomplete` | [Unknown service](Usage-Swarm-Services#while-dockmins-own-service-is-unknown) |
| `dockmin cannot yet tell whether the stack {name} contains the service it runs as, …` | As above, for a Swarm stack | As above |
| `The confirmation was incomplete. Review it again.` (title `Check the request`) | A confirmation was submitted without its review values | Choose `Review again` |
| `The manager node of this environment could not be determined.` | `Run on this manager node` could not read the connected manager's id | See [Form fields](Usage-Swarm-Services-Create-Fields#form-fields) |
| `This label is set by the product and cannot be supplied.` | A label is `com.docker.compose.project`, `com.docker.stack.namespace` or `com.docker.swarm.service.id` | See [Form fields](Usage-Swarm-Services-Create-Fields#form-fields) |
| `A command is required.` | Health check mode `CMD` or `CMD-SHELL` without a command | See [Container settings](Usage-Swarm-Services-Create#container-settings) |
| `Choose CMD or CMD-SHELL to give a command.` | A health check command with another mode | See [Container settings](Usage-Swarm-Services-Create#container-settings) |
| `A capability cannot be both added and dropped.` | The same capability in both lists | See [Host, security and logging settings](Usage-Swarm-Services-Create-Fields#host-security-and-logging-settings) |
| `A log driver is required when log options are set.` | Log options without a driver | See [Host, security and logging settings](Usage-Swarm-Services-Create-Fields#host-security-and-logging-settings) |

## Restrictions and credentials

| Message | Cause | Fix |
|---|---|---|
| `Only administrators may use {restricted use}.` | A standard user's specification uses an option reserved to administrators. The message names the form field or specification path | See [Options refused](Usage-Swarm-Services-Create#standard-user-restrictions) |
| `This Docker option is not recognised, so only administrators may use it.` | The specification has a key outside the known set | See [Standard user restrictions](Usage-Swarm-Services-Create#standard-user-restrictions) |
| `Only an administrator can change which credential set this image uses.` | A standard user chose a set that differs from the image's binding | See [Which set a pull uses](Usage-Images-Credential-Bindings#which-set-a-pull-uses) |
| Page `Choose a credential set` | The image fits several credential sets and none was chosen. The form shows the picker | Choose a set in the [credential picker](Administration-Registries-Access#the-credential-picker) |
| Page `The credential set cannot be used` | The chosen set is not usable by the user or the environment | See [Grants](Administration-Registries-Access) |
| `This volume is not available.` | The volume does not exist for the user, or the user lacks access to it | See [Named volumes](Usage-Swarm-Services-Create-Restrictions#named-volumes) |
| `This network is not available.` | The network does not exist for the user, or the user lacks write access | See [Networks, configs and secrets](Usage-Swarm-Services-Create-Restrictions#networks-configs-and-secrets) |
| `This network is listed more than once.` | A network appears twice in the form | See [Networks, configs and secrets](Usage-Swarm-Services-Create-Restrictions#networks-configs-and-secrets) |
| `This config is not available.` | The config does not exist for the user, or the user lacks read access | See [Networks, configs and secrets](Usage-Swarm-Services-Create-Restrictions#networks-configs-and-secrets) |
| `This secret is not available.` | The secret does not exist for the user, or the user lacks write access | See [Networks, configs and secrets](Usage-Swarm-Services-Create-Restrictions#networks-configs-and-secrets) |

## Service logs

| Message | Cause | Fix |
|---|---|---|
| `Choose a number of lines from 0 to 5000.` | The newest-lines value is above the maximum | See [Service logs](Usage-Swarm-Services#service-logs) |
| `Choose text or ndjson.` | The download format is neither `text` nor `ndjson` | See [Service logs](Usage-Swarm-Services#service-logs) |
| `Too many live views are open` | The per-user pool of 4 or the process pool of 64 is in use | See [Live output](Usage-Containers-Logs-and-Stats#live-output) |
| `Logs are not available` | The service's log driver cannot be read back | See [Service logs](Usage-Swarm-Services#service-logs) |
| `The service stopped.` | The service stopped while the live view followed it | None |
| A download ending `[output stopped at the …]` | The download reached 100,000 lines, 32 MiB or 120 seconds | See [Service logs](Usage-Swarm-Services#service-logs) |

## Config and secret errors

| Message | Cause | Fix |
|---|---|---|
| `A config with this name already exists.` (title `The name is already used`) | Create used a name a config already has | See [Create a config](Usage-Swarm-Configs-and-Secrets#create-a-config) |
| `A secret with this name already exists.` (title `The name is already used`) | Create used a name a secret already has | See [Create a secret](Usage-Swarm-Configs-and-Secrets#create-a-secret) |
| `Enter the content or choose a file, not both.` | Both typed content and a file were given | See [Create a config](Usage-Swarm-Configs-and-Secrets#create-a-config) |
| `Content must be at most 128 KiB.` | The config content is over the limit | See [Create a config](Usage-Swarm-Configs-and-Secrets#create-a-config) |
| `The value must be at most 64 KiB.` | The secret value is over the limit | See [Create a secret](Usage-Swarm-Configs-and-Secrets#create-a-secret) |
| `Enter the value again.` | A refused secret create returns the form without the value | Type the value again |
| `Choose no templating or Go template.` | The `templating` field has another value | [Templating](Usage-Swarm-Configs-and-Secrets#templating) |
| `Choose an entered value or a driver.` | The `source` field has another value | [Secret drivers](Usage-Swarm-Configs-and-Secrets#secret-drivers) |
| `Enter a value or choose a driver, not both.` | A secret has a driver and an entered value or a file | [Secret drivers](Usage-Swarm-Configs-and-Secrets#secret-drivers) |
| `Choose a driver.` | `Value from` is `Driver` and no driver is chosen | [Secret drivers](Usage-Swarm-Configs-and-Secrets#secret-drivers) |
| `Secret drivers are available to administrators.` | A standard user chose a driver. Activity reason `restricted`, `refused` `secret_driver` | [Secret drivers](Usage-Swarm-Configs-and-Secrets#secret-drivers) |
| `Only a secret can take its value from a driver.` | A config create with `Driver` | None |
| `This config changed since you reviewed it; nothing was changed.` (`secret` for a secret) | The object's version differs from the one the label editor showed | Open `Edit labels` again |
| `The stored labels are too large to edit.` / `The labels cannot be edited here` | The object's stored labels exceed what the editor shows whole. Activity reason `labels_truncated` | Change them with the Docker command line |
| `Nothing changed: the config already has these labels.` (`secret` for a secret) | The submitted labels equal the stored ones | None |
| Page `It is in use` | The config or secret is used by a service. The removal is refused with no call to Docker | See [Remove a config](Usage-Swarm-Configs-and-Secrets#remove-a-config) |
| `A config this service uses no longer exists.` | A config was removed while a service create referenced it | [Configs and secrets](Usage-Swarm-Configs-and-Secrets) |
| `A secret this service uses no longer exists.` | A secret was removed while a service create referenced it | [Configs and secrets](Usage-Swarm-Configs-and-Secrets) |
| `Docker refused this config.` (title `Docker refused the action`) | Docker refused the config create or remove | Choose `Review again`. Administrators see Docker's reason |
| `Docker refused this secret.` (title `Docker refused the action`) | Docker refused the secret create or remove | Choose `Review again`. Administrators see Docker's reason |

## Node and task errors

| Message | Cause | Fix |
|---|---|---|
| `This node changed since you reviewed it; nothing was changed.` | The node's version, availability, role, labels or hostname differs from the one reviewed | Choose `Review again` |
| `Docker refused the change to this node.` (title `Docker refused the action`) | Docker refused the availability, role or label change, or the removal | Choose `Review again`. Administrators see Docker's reason |
| `This node runs the container dockmin runs in. It cannot be drained from dockmin, because the container would be stopped; restart dockmin from Administration > Instance after moving it.` | `Drain` on the node that runs dockmin. `pause` and `active` are allowed | Restart dockmin from [Instance](Administration-Instance#restart-dockmin) after moving it |
| `No other node is active, so the replacements stay pending until one is.` | The drain confirmation, when no other node is `active` | See [Availability](Usage-Swarm-Nodes#availability) |
| `The node already had this availability.` | The availability was already the one requested. Nothing changed | None |
| `The node already had this role.` | The role was already the one requested. Nothing changed | None |
| `Nothing changed: the node already has these labels.` | The submitted labels equal the stored ones | None |
| `This is the only manager; the swarm cannot lose it.` | Demotion of the only manager. Activity reason `last_manager` | [Role](Usage-Swarm-Nodes#role) |
| `This environment connects through this manager. Demoting it would make the environment a worker; connect through another manager first.` | Demotion of the manager the environment connects through. Activity reason `connected_manager` | Register an environment on another manager, then demote |
| `Fewer managers would be reachable than the new quorum needs, so the swarm would stop accepting changes.` | A demotion that leaves fewer reachable managers than the new quorum. Activity reason `quorum_lost` | Restore the unreachable managers first |
| `Only a node whose status is ready can be promoted.` | Promotion of a node that is `down` or `unknown`. Activity reason `node_not_ready` | Promote it when its status is `ready` |
| `This node is a manager. Demote it first.` | Removal of a manager. Activity reason `node_is_manager` | [Removal](Usage-Swarm-Nodes#removal) |
| `Only a node whose status is down can be removed.` | Removal of a node that is not `down`. Activity reason `node_not_down` | Remove it when its status is `down` |
| `This node runs the container dockmin runs in. It cannot be removed from dockmin.` | Removal of the node that runs dockmin | Restart dockmin from [Instance](Administration-Instance#restart-dockmin) after moving it |
| `dockmin cannot yet tell whether it runs on this node, so the node cannot be drained or removed, and its role and labels cannot be changed. If this lasts, add the Docker host dockmin runs on as an environment.` | Drain, removal, role or label change of any node while dockmin cannot tell which node runs it. Activity reason `self_identity_incomplete` | [Unknown service](Usage-Swarm-Services#while-dockmins-own-service-is-unknown) |
| `This node runs the container dockmin runs in. The change would break a placement constraint of its service and stop the container. Change the constraint with the Docker command line first.` | A role or label change that breaks a constraint of dockmin's service. Activity reason `self_protected` | Change the constraint first. See [Nodes](Usage-Swarm-Nodes#changes-that-would-move-dockmin) |
| `dockmin runs on this node and could not read its own service, so it cannot tell whether the change would stop its container. Nothing was changed. Try again shortly.` | The manager did not return dockmin's service | Choose `Review again` |
| `This node's labels are too large to show in full, so they cannot be edited here.` | The node's stored labels exceed the form's limits. Activity reason `labels_truncated` | Change them with the Docker command line |
| `The node no longer exists.` | The node was removed between the page and the action. Activity reason `node_gone` | None |
| `Only the newest N tasks are shown.` | The service has more than 500 tasks | See [Tasks](Usage-Swarm-Services#tasks) |
| `no suitable node` (task message) | Docker could not schedule the task | See [Placement constraints](Usage-Swarm-Services-Create-Fields#form-fields) |
| A failed pull (task message) | The node could not pull the image | See [Images and registry credentials](Usage-Swarm-Services-Create#images-and-registry-credentials) |

## Host messages

| Message | Cause | Fix |
|---|---|---|
| `This environment is not an active Swarm manager, or its swarm is locked.` (title `The environment is not reachable`) | The host answered a Swarm call as a non-manager, or its swarm is locked. A refresh of the environment's status is requested | See [Swarm environments](Usage-Swarm#swarm-environments) |
| `Check that the Docker host is running and reachable, then try again.` | Follows `The environment is not reachable` | Check the host, then try again |
| Page `Not available right now` | Any other failure to read the host | See [Troubleshooting environments](Troubleshooting-Environments) |
| `The Docker host could not be reached.` | The connection failed or timed out | See [Troubleshooting environments](Troubleshooting-Environments) |
| `This host reports more Swarm data than can be listed here.` | The task list exceeds 16 MiB or the node list exceeds 4 MiB | See [Limits](Reference-Limits-Swarm#swarm-stacks) |
| `This host reports more service data than can be listed here (limit 16 MiB).` | The service list exceeds 16 MiB | See [Limits](Reference-Limits-Swarm#swarm-stacks) |
| `This host reports more config data than can be listed here (limit 32 MiB).` | The config list exceeds 32 MiB | See [Limits](Reference-Limits-Swarm#swarm-stacks) |
| `This host reports more secret data than can be listed here (limit 16 MiB).` | The secret list exceeds 16 MiB | See [Limits](Reference-Limits-Swarm#swarm-stacks) |
| `The Docker host did not answer in time. The action may still complete.` | The result of a create, edit, scale or removal is not known | Check the object before submitting again |
| Page `It no longer exists` | The object was removed, hidden from the user, or never existed | See [Access and ownership](Usage-Swarm#access-and-ownership) |

- An object that cannot be read in full is never shown in part.

## See also

- [Swarm](Usage-Swarm)
- [Swarm services](Usage-Swarm-Services)
- [Troubleshooting stacks](Troubleshooting-Stacks)
- [Troubleshooting environments](Troubleshooting-Environments)
- [Troubleshooting](Troubleshooting)
