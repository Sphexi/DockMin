Messages shown by the container create form, the create job, recreate and the joiners of a recreated container, with their causes and fixes.

## Pull

| Message | Cause | Fix |
|---|---|---|
| `Choose which credential set to pull with.` | Several credential sets fit the image's registry and none was chosen | See [Image pull](Usage-Containers-Create-Jobs#image-pull) |
| `That credential set is for a different registry.` | The chosen set is for another registry | See [Image pull](Usage-Containers-Create-Jobs#image-pull) |
| `Choose one of the listed credential sets.` | The submitted value is neither `anonymous` nor a set id | See [Image pull](Usage-Containers-Create-Jobs#image-pull) |
| `Only an administrator can change which credential set this image uses.` | A standard user would change an existing binding | See [Credential bindings](Usage-Images-Credential-Bindings) |
| `That registry credential set is not available here.` | The chosen set is not available | See [Image pull](Usage-Containers-Create-Jobs#image-pull) |
| `The image is not on this host.` | Pull policy `Never pull` and the image is absent | See [Image pull](Usage-Containers-Create-Jobs#image-pull) |
| `The image could not be pulled.` | The pull failed. The registry's text is never shown | See [Pull and push](Troubleshooting-Images-and-Registries#pull-and-push) |

## Create results

| Message | Cause | Fix |
|---|---|---|
| `Only administrators may use {option}.` | A standard user used a restricted option | See [Options restricted to administrators](Usage-Containers-Create#options-restricted-to-administrators) |
| `A container with this name already exists.` | The name is taken | See [Create a container](Usage-Containers-Create#form-fields) |
| `{Who} started a {action} on the image or volume this container uses {N} seconds ago and it has not finished. Wait for it to complete, then try again.` | Another action holds the image or a volume | Wait for it to complete, then try again |
| `A volume changed while the container was being created. The container was not kept.` | A standard user's volume changed between the check and the start | See [Volumes and networks](Usage-Containers-Create#volumes-and-networks) |
| `You have 2 transfers running. Wait for one to finish.` | The user's running job limit is reached | See [Limits](Reference-Limits-Automation-and-Jobs#transfer-jobs) |
| `This server is running as many transfers as it allows. Try again shortly.` | The instance's running job limit is reached | See [Limits](Reference-Limits-Automation-and-Jobs#transfer-jobs) |
| `Docker refused this configuration.` | The Engine refused the configuration. Administrators see Docker's text under `Docker said` | See [Create results](Usage-Containers-Create-Jobs#create-results) |
| `The Docker host did not answer in time. The action may still complete.` | The host did not answer; the container may still be created | Check the container list before submitting again |
| `No volume with this name is available to you.` | A standard user has no access to the named volume | See [Volumes and networks](Usage-Containers-Create#volumes-and-networks) |
| `No network with this name is available to you.` | A standard user has no access to the network, or it does not exist | See [Volumes and networks](Usage-Containers-Create#volumes-and-networks) |
| `No network with this name exists on this host.` | The network does not exist | See [Volumes and networks](Usage-Containers-Create#volumes-and-networks) |
| `Too many live views are open` | No slot is free for the job page's live view | See [Job page](Usage-Containers-Create-Jobs#job-page) |

## Recreate blockers

| Message | Cause | Fix |
|---|---|---|
| `This container has more label data than can be preserved.` | The container's labels exceeded the label budget | See [Blockers](Usage-Containers-Recreate-and-Duplicate#blockers) |
| `This container is managed by a Swarm service.` | The container carries the label `com.docker.swarm.service.id` | See [Blockers](Usage-Containers-Recreate-and-Duplicate#blockers) |
| `This container is removed when it stops, so there is nothing to roll back to.` | Auto-remove is set | See [Blockers](Usage-Containers-Recreate-and-Duplicate#blockers) |
| `This container was created from an image id, which cannot be pulled.` | Pull was requested and the image reference is a bare image id | See [Blockers](Usage-Containers-Recreate-and-Duplicate#blockers) |
| `This container's name is 64 hexadecimal digits, which Docker reads as an id.` | The name is 64 lower-case hexadecimal digits | See [Blockers](Usage-Containers-Recreate-and-Duplicate#blockers) |
| `This container changed since you reviewed it; nothing was recreated.` | The container's name differs from the one the confirmation bound | Review the container again |

## Recreate failures and rollback

| Message | Cause | Fix |
|---|---|---|
| `The image could not be pulled. The original container was not changed.` | The pull step of a recreate failed | See [Steps](Usage-Containers-Recreate-and-Duplicate#recreate) |
| `The container no longer exists.` | Nothing changed; the container is gone | See [Failures and rollback](Usage-Containers-Recreate-and-Duplicate#failures-and-rollback) |
| `The container cannot be recreated in its current state.` | Nothing changed; a state conflict while stopping | See [Failures and rollback](Usage-Containers-Recreate-and-Duplicate#failures-and-rollback) |
| `Docker refused to recreate the container; nothing was changed.` | The Engine refused the stop | See [Failures and rollback](Usage-Containers-Recreate-and-Duplicate#failures-and-rollback) |
| `The Docker host could not be reached.` | The host was unreachable; rolled back if a change had begun | See [Troubleshooting environments](Troubleshooting-Environments) |
| `Docker could not recreate the container. The original container was restored.` | Rename, create or start failed; rolled back | See [Failures and rollback](Usage-Containers-Recreate-and-Duplicate#failures-and-rollback) |
| `The image is no longer on this host. The original container was restored.` | Create failed because the image is missing; rolled back | See [Failures and rollback](Usage-Containers-Recreate-and-Duplicate#failures-and-rollback) |
| `Something the container's configuration refers to is no longer on this host. The original container was restored.` | Create failed because another referenced object is missing; rolled back | See [Failures and rollback](Usage-Containers-Recreate-and-Duplicate#failures-and-rollback) |
| `Docker could not recreate the container and the original could not be restored. The original is kept as {name}.` | Rollback failed; the original stays under its renamed name | See [Failures and rollback](Usage-Containers-Recreate-and-Duplicate#failures-and-rollback) |
| `The Docker host did not answer in time. The original container was restored.` | A step timed out; rolled back after reading the host | Check the host, then recreate again |
| `The Docker host did not answer in time, so the state of {name} is unknown.` | A step timed out and the state stayed uncertain. `Left on the host:` names the original and the new container, with id and state | Remove a container that should not be there, rename the original back and start it ([Interrupted recreates](Usage-Containers-Recreate-and-Duplicate#interrupted-recreates)) |
| `The original container was not removed. It is still on the host under a name containing -recreating-. Remove it when it is no longer needed.` | The last step failed; the recreate stands | Remove the original when it is no longer needed |
| `Docker did not confirm whether the original container was removed. Check the container list.` | The removal timed out | Check the container list |
| `Recreated, but its access settings could not be moved. An administrator can review them on its Access tab.` | Moving or copying the access control failed | An administrator reviews the container's `Access` tab |

## Joiners of a recreated container

| Message | Cause | Fix |
|---|---|---|
| `Compose manages this container; update its stack to recreate it.` | A joiner is managed by Compose | Update its stack |
| `The container it shares a network with is not running.` | A joiner's owner is not running | See [Joiners](Usage-Containers-Recreate-and-Duplicate#joiners-of-a-recreated-container) |
| `The time allowed for waiting on the container it follows ran out.` | The wait for the owner ran out | See [Joiners](Usage-Containers-Recreate-and-Duplicate#joiners-of-a-recreated-container) |
| `It joined this network after the confirmation was shown.` | The joiner was not in the confirmation | See [Joiners](Usage-Containers-Recreate-and-Duplicate#joiners-of-a-recreated-container) |
| `Changing it is not permitted.` | The actor may read the joiner and not change it | See [Joiners](Usage-Containers-Recreate-and-Duplicate#joiners-of-a-recreated-container) |
| `The host could not be reached to wait for the container it follows.` | The host could not be reached while waiting | See [Troubleshooting environments](Troubleshooting-Environments) |

## See also

- [Troubleshooting containers](Troubleshooting-Containers)
- [Create a container](Usage-Containers-Create)
- [Recreate and duplicate](Usage-Containers-Recreate-and-Duplicate)
- [Troubleshooting environments](Troubleshooting-Environments)
