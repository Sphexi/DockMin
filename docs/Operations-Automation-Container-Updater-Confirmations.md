What the automation list and the enable and Run now confirmations show for a [`container-updater`](Operations-Automation-Container-Updater) automation.

## Updates column

| Automation | Cell |
|---|---|
| Not an updater automation | `—` |
| No real run yet | `Not run yet` |
| Last run in update mode | `N updated`, a badge `N rolled back` when above zero, `N credentials renewed` when above zero, a badge `N unknown` when above zero |
| Last run in report mode | `N updates available`, or `None available`; a badge `N unknown` when above zero |
| Last run recorded no mode | `No result` |

## Confirmations for update mode

The enable and Run now confirmations of a `container-updater` automation list what the target matches at that time. They change nothing.

| Item | Content |
|---|---|
| `Matches now` | The containers the viewer can read, by name, at most 20, then `and N more.` Under a container or labels target, only running containers that are neither Swarm-managed nor part of a Compose project |
| Stack and service targets | A Compose stack: its name and container count, such as `3 containers`. A Swarm stack: its name and the number of services the viewer can read, such as `3 services`. A Swarm service: its name and `N replicas` or `global` |
| Hidden objects | Not listed and not counted. A stack or service the viewer cannot read, or that does not exist, lists nothing |
| Compose-managed container | A container target that names one adds `Not acted on: <name> is managed by the Compose project <project>`, one entry per container, separated by `; ` |
| Nothing matches | `Nothing matches the target now. Anything that matches later is included.` |
| Host unreachable | `The matching targets could not be listed.` and the host failure message. Enabling and running stay available |

Report mode reads: `Each run compares the images of the target with their registries and reports the ones that have a newer version. It pulls nothing and changes no container.`

Update mode adds to `What changes`:

| Target | Line |
|---|---|
| Container, labels | Matching containers are recreated from their own configuration with the newer image; containers that match later are included. |
| Container, labels | A container that fails verification is restored to its previous image. |
| Compose stack | The stack is redeployed from its deployed file; only containers whose image changed are recreated; a failed redeploy is not rolled back. |
| Container, Compose stack | Nothing is removed except the container each update replaces. Old images are kept. |
| Swarm service | The service is updated in place by the rolling update its own update settings define. Swarm replaces its tasks across the nodes. |
| Swarm service | An update that pauses or leaves fewer tasks running is rolled back to the service's previous configuration. |
| Swarm service | A service bound to an Amazon ECR credential set has its stored registry credential renewed every 6 hours without replacing tasks. |
| Swarm stack | The stack is redeployed from its deployed file; only services whose image changed are updated. A redeploy that would create or remove anything, or overwrite an edit made on a service page, is refused. A redeploy is not rolled back. |
| Swarm service, Swarm stack | Nothing is removed. Images stay on the nodes. |

- With `prune_replaced` on, the line `Nothing is removed except the container each update replaces. Old images are kept.` is replaced by `Each image an update replaces is removed N hours after the update, and only if no container uses it, it carries no tag, no other image depends on it and no Swarm service names it. A removal is never forced.` followed by `Nothing else is removed except the container each update replaces.`
- A stack target whose kind is not known, such as a name that does not exist yet, shows the Compose lines, then: `If the name is a Swarm stack instead, it is redeployed from its deployed file; only services whose image changed are updated. A redeploy that would create or remove anything, or overwrite an edit made on a service page, is refused. A redeploy is not rolled back. Nothing is removed and images stay on the nodes.`
- The kind of a stack is read from the stored stack, behind the viewer's read access.
- The Run now confirmation of an automation in update mode offers `Dry run instead`. The enable confirmation offers `Dry run first`. The help beside `Dry run instead` names the target: a service lists which services would be updated and which credentials renewed; a Swarm stack reports whether it would be redeployed.

## See also

- [Container updater](Operations-Automation-Container-Updater)
- [Automation](Operations-Automation)
- [Removal of replaced images](Operations-Automation-Container-Updater-Holds-and-Cleanup#removal-of-replaced-images)
