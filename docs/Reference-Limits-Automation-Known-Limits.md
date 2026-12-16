Cases in which automation or a Swarm update skips, refuses or leaves an object unchanged, and what a person then sees. Numeric limits are on [Automation and jobs](Reference-Limits-Automation-and-Jobs).

## Known limits of automation

| Limit | Behaviour |
|---|---|
| Stopped dependency | A stack restart starts a stopped service that a restarted service depends on |
| Panel and hidden labels | An automation that matches by a label the viewer cannot see is not listed on the panel |
| Event history | The budget is counted from the activity log. Events removed by retention stop counting |
| Stack rollback | A Compose stack that fails to redeploy is not rolled back. Its status is `error` |
| One listing for several stacks | Kept for at most 30 seconds. A stack the run changed, and one connected to it, is listed again. Each stack is read again under its lock before it is changed |
| Event history and retention | With retention set, events younger than the retention age (at least 7 days) are never removed, and the newest event of each automation's action on each target is kept for the holds and carried state |
| Stopped containers | Not updated and not started. A container that is not `running` is skipped, `not_running` |
| Stack that builds | A Compose stack whose file has a `build` section is skipped in update mode, `built_image`. Redeploy it by hand to build again |
| Stack with an exited container | A Compose stack with any container that is not running, a finished one-shot or init service included, is skipped, `partly_stopped`. Update it by hand with a redeploy |
| Local retag | In update mode the registry is the source of a tag. A registry image retagged on the host, or a tag the registry moved back, is replaced by the registry's image when the digests differ |
| Old images | Kept after an update unless `prune_replaced` is on. The old image stays on the host, untagged, until it is removed or pruned ([Images](Usage-Images)) |
| Replaced images and dry runs | A dry run lists only records already stored |
| `verify_seconds` of 0 | The new container is read once, right after the start. A container that has not crashed yet passes, and a restart loop is not seen |
| Cancelled run | A run cancelled while a container is being verified writes `container_recreated` with `interrupted: true`. A rollback that follows writes `container_update_rolled_back` as well |
| Recreate not settled | A recreate that has not settled when the request stops waiting is recorded `outcome_unknown`, and its later outcome is written with `settled_late`. One cut off with dockmin is [settled later](Usage-Containers-Recreate-and-Duplicate#interrupted-recreates) |
| Host lost during a recreate step | A step that fails because the host became unreachable and is then rolled back writes no `container_update_rolled_back` row. The `container_recreated` row records `rolled_back` |

## Known limits of the restarter on Swarm

| Limit | Behaviour |
|---|---|
| No wait | Each service of a stack is force-updated once the previous is accepted. The run does not wait for a rollout to converge |
| Partial restart | A refused send stops the stack. Services already sent keep their new tasks |
| No verification | A force update is not watched and not rolled back |
| Services left alone | Job services and services scaled to zero. A service whose update is in progress or paused is skipped under a service target |
| Large stacks | A stack of more than 200 services is counted `deferred` |
| Unmanaged namespace | A Swarm stack that dockmin does not manage is not a target |
| Not offered | `Services with labels` as a target |

## Known limits of Swarm updates

| Limit | Behaviour |
|---|---|
| Replaced images of a Swarm stack | A Swarm stack redeploy records nothing, so its replaced images are not removed. The nodes hold them |
| Swarm stack rollback and verification | A Swarm stack is not watched after a redeploy and is not rolled back |
| Failed service rollout | A service that fails to roll out is seen by its own update settings or by the next run, which skips the stack as `update_in_progress` or `update_paused` while it lasts |
| Services not updated | Services whose image is unpinned, a bare digest or an image id; services in job mode; replicated services scaled to 0 |
| Paused service | A service left `paused` because its rollback was refused or failed is not rolled back by a later run. It is counted `update_paused` and left alone |
| Stack refusals | A Swarm stack redeploy is refused for `would_remove`, `would_create`, `drifted` and `unresolved` only when a real run plans it. A dry run reports the stack as one that would be redeployed |
| Rollback target | A credential renewal, and a Swarm stack redeploy for each service it sends, replace the service's previous configuration with its current one |
| `Roll back` after a renewal | The service page's `Roll back` then restores the same configuration, not the image before the last update. The updater's own rollback after a failed update is not affected |
| `pause` failure action | An image that starts and then crashes can have replaced every task before Swarm pauses the update. The service runs nothing useful until dockmin's rollback |
| Edits on a service page | A scale or an edit of a member service of a Swarm stack leaves its stack's automated redeploys refused `drifted` until the stack is redeployed by hand or the file is edited |
| Service of a stack | An update through a service target changes only the image. Until the stack is redeployed, the stack's file and the service differ in the digest only |
| Registry request count | The digest lookup of a Swarm stack redeploy is a manifest and config fetch by the manager for each reference, each time the redeploy is planned. Registries that count manifest requests count them |

See [Container updater for Swarm](Operations-Automation-Container-Updater-Swarm) for the updater's Swarm behaviour.

## See also

- [Limits](Reference-Limits)
- [Automation and jobs](Reference-Limits-Automation-and-Jobs)
- [Automation](Operations-Automation)
