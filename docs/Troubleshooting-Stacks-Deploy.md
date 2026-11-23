Messages and reasons of deploy, redeploy, save, start, stop, restart, remove and log operations on a Compose stack.

## Deploy errors

| Message | Cause | Fix |
|---|---|---|
| `This stack changed since you reviewed it; nothing was changed.` (reason `changed_since_review`) | The stack, its variables, its files or its containers or networks differ from the confirmation, or its inputs differ from those a file form or a JSON write named | Reopen the confirmation. See [Deploy and redeploy](Usage-Stacks-Deploy#deploy-and-redeploy) |
| `{Who} started a {action} on this stack {N} seconds ago and it has not finished. Wait for it to complete, then try again.` (reason `object_busy`) | Another operation holds the stack, or an action is running on a project container | Wait for the operation to complete, then try again. See [Locks and busy](Usage-Stacks-Deploy#locks-and-busy) |
| `The stack {name} contains the container dockmin runs in. It cannot be stopped, removed or redeployed from dockmin; restart dockmin from Administration > Instance.` (title `Protected`, reason `self_protected`) | Deploy, redeploy, stop, restart or remove of the stack that holds dockmin's own container | Restart dockmin from [Restart dockmin](Administration-Instance#restart-dockmin) |
| `The stack {name} contains the container dockmin runs in. It cannot be exported from dockmin.` (reason `self_protected`) | Export of that stack | See [dockmin's own stack](Usage-Stacks-Deploy#dockmins-own-stack) |
| `Deploy the stack first.` (reason `not_deployed`) | Start, stop or restart on a stack with no containers | Deploy the stack ([Deploy and redeploy](Usage-Stacks-Deploy#deploy-and-redeploy)) |
| `No container of this stack is running.` (reason `not_running`) | A restart by a user found no running container | Start the stack first ([Start and stop](Usage-Stacks-Deploy#start-and-stop)) |
| `You cannot change every container in this stack.` (reason `restricted`) | A standard user does not have write access to every container of the project | See [Access and ownership](Usage-Stacks#access-and-ownership) |
| `You have 2 stack operations running. Wait for one to finish.` | The user has 2 stack operations running | Wait for one to finish |
| `This server is running as many stack operations as it allows. Try again shortly.` | 4 stack operations are running on the instance | Try again shortly |

## Logs and reads

| Message | Cause | Fix |
|---|---|---|
| `Too many live views are open` | The stack log views of the environment or the user's views are at their limit | See [Limits](Reference-Limits-Stacks#compose-stack-limits) |
| `You already have a stack log view open in this environment. Close it, then try again.` | A standard user holds a stack log view already | Close it, then try again |
| `Logs are not available` | The host cannot be read, or every container failed in a log download | See [Stack logs](Usage-Stacks-Deploy#stack-logs) |
| `Choose text or ndjson.` | A log download named a format other than `text` or `ndjson` | Choose `text` or `ndjson` |
| `The read has expired` with `The files read from the host are no longer held. Read them again.` | The held result of a read from the host is gone | Read the files again. See [Result](Usage-Stacks-Adopt#result) |

## Compose operation failures

| Message | Cause | Fix |
|---|---|---|
| `This stack changed since you reviewed it; nothing was changed.` (reason `changed_since_review`) | The stack, its variables, its files or its containers differ from the confirmation, or its inputs differ from those a file form or a JSON write named | Reopen the confirmation. See [Deploy and redeploy](Usage-Stacks-Deploy#deploy-and-redeploy) |
| `Docker Compose exited with status {N}.` (reason `compose_failed`) | A Compose command failed. The output is shown, and for a failed start, stop, restart or remove to administrators only | Read the `Docker Compose output` block on the progress page ([Operation progress](Usage-Stacks-Deploy#operation-progress)) |
| `Pulling an image failed.` (reason `pull_failed`) | An image pull failed | See [Image troubleshooting](Troubleshooting-Images-and-Registries) |
| `Docker Compose did not finish in time. What it did on the host is not known.` or `The operation ran, but dockmin could not record the result.` (reason `outcome_unknown`) | The time limit passed, or the result could not be recorded | Check the stack's containers before trying again. The host may have changed |
| `The environment's host name could not be resolved from this server.` (reason `host_unresolved`) | The environment's host name cannot be resolved from the dockmin server. Nothing was started | See [Environment troubleshooting](Troubleshooting-Environments) |
| Reason `address_refused` | The environment's TCP host is on this server or a link-local network and no permit covers it. Nothing was started | See [Address policy](Reference-Security#address-policy) |
| Reasons `unreachable`, `unsupported`, `credentials`, `engine` | The host failed | See [Container troubleshooting](Troubleshooting-Containers) |

- A failed or timed-out operation that began to change the host sets the stack's status to `error` and records the outcome.
- A container, network or volume list from the host that is larger than dockmin reads is refused as a host failure ([Limits](Reference-Limits-Requests-and-Engine-Replies#engine-replies)).
- A request that ended before its operation did is recorded with reason `interrupted`. No response carries it.
- `pending_changes`, `partly_stopped` and `not_running` can refuse a redeploy by `container-updater` only. They are skips of the automation ([Compose stacks](Operations-Automation-Container-Updater#compose-stacks)).

## Remove and dismiss

### Remove

| Message | Cause | Fix |
|---|---|---|
| `You cannot change {N} of these volumes.` | A standard user posts remove with volumes without write access to each | Use `Remove stack without volumes` |

### Dismiss an entry under Projects not managed here

| Message | Cause | Fix |
|---|---|---|
| `The entry still has containers or services`: `Only an entry that holds nothing but leftover objects can be dismissed.` | The project has a container | Dismiss only leftovers-only entries |
| `The entry changed`: `Its objects are not the ones you reviewed. Review the entry again.` | The project's objects differ from the page | Reload the list |
| `The entry holds too many objects`: `An entry that holds more than 500 objects cannot be dismissed.` | Over 500 objects | See [Dismiss](Usage-Stacks#projects-not-managed-here) and [Limits](Reference-Limits-Stacks#remove-and-projects-not-managed-here) |
| `The Compose projects on the host could not be read.` | The host cannot be read | See [Environment troubleshooting](Troubleshooting-Environments) |

## See also

- [Stack troubleshooting](Troubleshooting-Stacks)
- [Deploy](Usage-Stacks-Deploy)
- [Adopt](Usage-Stacks-Adopt)
- [Compose binary and process messages](Troubleshooting-Stacks-Compose-CLI)
