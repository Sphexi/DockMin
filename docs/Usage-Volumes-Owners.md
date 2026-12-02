Assign owners puts volumes that have no access control under a control owned by the user their containers point to. This page also states who owns a volume after each way of creating or removing one. Volume list, create and remove are on [Volumes](Usage-Volumes).

## Assign owners

Assign owners is for administrators only.

1. Open `Assign owners` on the volume list.
2. Read the review page. `N volumes to assign` lists each volume with its owner and the containers mounting it. The `left alone` sections list the rest.
3. Choose `Assign N volumes`. The result page shows the count assigned out of the count reviewed and one row per volume.

| Item | Value |
|---|---|
| Entry | `Assign owners` on the volume list. Shown when the host has a volume with no control of its own and none inherited from a stack. Not shown when the host cannot be read |
| Reads | The volume list and the container list of the host, at the time of the review. A host that cannot be read shows the host message ([Environment problems](Troubleshooting-Environments)) |
| Standard users | Not offered |

## Candidate volumes

| Item | Value |
|---|---|
| Listed | Every volume with no control of its own whose stack has no control. The stack is found by the label `com.docker.compose.project` or `com.docker.stack.namespace`. A volume that inherits a stack's control is not listed |
| Order and limit | By name, ignoring case, at most 500. A longer host shows `Showing the first N of M volumes without access settings, by name. Run the assignment again for the rest.` |
| Mounting containers | Containers in any state with a mount of type `volume` and the volume's name |

## Candidate owner

Each mounting container points to at most one user.

| Container | Points to |
|---|---|
| Has a control with an owner | The owner of the control |
| Has a control with no owner | No user. The control states that the container has no owner |
| Has no control | The user of the newest successful container creation recorded for it, unless a successful removal of its control is newer. Failed and automated creations do not count |

A recreate is recorded against the replaced container, so it never names a creator. A recreated container is found through the control the recreate carried over. A control an administrator removed from a container is not undone by this fallback.

| Outcome | Condition | Action |
|---|---|---|
| `assign` | At least one container mounts the volume, every mounting container points to a user, and they are all the same user | Assigned to that user |
| `ambiguous` | Mounting containers point to two or more distinct users, whatever the others show | Left alone. The page names the candidates |
| `no candidate` | No container mounts the volume, or no mounting container points to a user, or some point to one user and others to none | Left alone |
| `unreadable` | The name cannot hold a control, or the volume's labels were cut short, which could hide a stack label | Left alone |

## Review page

| Section | Content |
|---|---|
| `N volumes to assign` | Each volume with its owner, the containers mounting it, and where the owner came from: `container ownership`, or `creation record` when any mounting container's owner came from the activity log. Names every target, and carries the confirmation to assign |
| `left alone: more than one candidate` | Each volume with its candidates and containers |
| `left alone: no candidate` | Each volume with its containers, or `no container mounts it` |
| `left alone: unreadable` | Each volume's name |

## Run

| Step | Behaviour |
|---|---|
| Recompute | The plan is read again. A plan that differs from the reviewed one refuses the whole request before anything is written: `The volumes or their owners changed since you reviewed them; nothing was changed.` The page offers `Review again` |
| Each volume | In name order, one at a time, under the volume's lock. The volume must still exist, carry the creation time it had in the recomputed plan, and have no control |
| Write | A control owned by the user, access level `write`, granting nothing to anyone else and not public. The volume is then visible to its owner and to administrators |
| Result | The count assigned out of the count reviewed, and one row per volume |

| Result per volume | Meaning |
|---|---|
| `Assigned` | `Assigned to {owner}.` |
| `Skipped: has access settings now` | The volume has an owner or access settings now |
| `Skipped: gone` | The volume no longer exists |
| `Skipped: changed since you reviewed it` | The volume was replaced since the review |
| `Skipped: busy` | Another action on the volume is in progress |
| `Skipped: host unreachable` | The host could not be read |
| `Failed` | The owner could not be recorded: `Not assigned: the owner could not be recorded.` |

A skipped volume does not stop the others. Nothing is rolled back.

## Ownership

| Event | Access control |
|---|---|
| Create | The volume is put under a resource control owned by its creator, administrators included, in the same operation. The access level is `write`, and the owner holds the control's level ([Ownership](Usage-Stacks#access-and-ownership)). No other user or team is granted anything |
| Saving the control fails | The volume is kept. The page shows `Volume created, but its ownership could not be recorded. An administrator can assign access to it.` The default access policy for uncontrolled objects applies |
| Import | The new volume is put under a control owned by the importing administrator, after the data is written. When saving fails the volume is kept and the result page shows `Owner: Not recorded.` |
| Remove | The control is deleted |
| Volume made by a stack | Carries the stack's label and is visible to whoever may see the stack. A control on the volume itself overrides the stack's ([Volumes of a stack](#volumes-of-a-stack)) |
| Volume with no control | The default access policy for uncontrolled objects applies. Administrators assign a control on the Access tab, or to many volumes at once with [Assign owners](#assign-owners) |

Administrators see every volume whatever its control.

### Volumes made by a container create

A create or duplicate of a container can make volumes: anonymous volumes for mounts with no source, and named volumes that did not exist. Each such volume gets its own control, owned by the user who created the container. The control is not a copy of the container's. A later grant on the container does not extend to the volume.

| Volume | Claimed when |
|---|---|
| Anonymous (mount with no source) | Always, unless the container takes volumes from another container |
| Named, absent when the form was checked | It now exists, uses the `local` driver, has no driver options and no labels, and has no control or still has the control it had when it was shown absent. A stale control is replaced |
| Any other volume that appeared in that interval | Never. It is left as it is |

- Claims are saved in the same operation as the container's control. Each claimed volume is recorded as its own creation, linked to the container.
- A recreate claims nothing. Its volumes are the original container's.
- A standard user's create is undone when a volume it mounts changed while the container was being created ([Volumes and networks](Usage-Containers-Create#volumes-and-networks)).
- Volumes created before they were controlled follow the row `Volume with no control`.

## Volumes of a stack

A [stack](Usage-Stacks) names the volumes it creates in its Compose file. Compose reuses a volume whose name matches.

| Event | Behaviour |
|---|---|
| A deployment declares a volume that already exists | Refused unless the volume carries the label `com.docker.compose.project` with the stack's name (any case) and has no control of its own. Refusal: `Volume {name} already exists and does not belong to this stack.` |
| A volume made on the volume pages under a name a stack declares | The deployment is refused until the volume is removed |
| A deployment declares a volume that does not exist | Compose creates it with the project label. It has no control of its own and is visible to whoever may see the stack |
| A control is left on a name whose volume no longer exists | The deployment that creates the volume releases it |
| The create form is used for a name a deployment is checking | The name is busy until the deployment's `up` returns |
| Stack removed without volumes | The volumes stay with their data. Each volume that carries the project label and has no control of its own gets a copy of the stack's control: the same owner, visibility, access level and grants |
| Stack removed with volumes | Deletes only volumes that the stack's file creates, that carry the project label and that have no control of their own ([Remove a stack](Usage-Stacks#remove-a-stack)) |
| Removal with volumes: checks | A standard user needs write access to each volume. Every volume is read again just before removal. A volume that a container outside the stack mounts is kept. External volumes are never deleted |
| Anonymous volumes of a stack's containers | Anonymous volumes that an image declares are not listed or removed by a stack removal, with or without volumes. Remove them from the volume list or by [prune](Usage-Volumes#prune) |
| External volume in a stack file | Not created or removed by the stack. A standard user needs write access to it, or read access when every mount of it is read-only, and it must use the `local` driver with no driver options |

## Volumes of a Swarm stack

A [Swarm stack](Usage-Stacks-Swarm) names the volumes its services mount. dockmin never creates or removes them.

| Event | Behaviour |
|---|---|
| A service mounts a project volume | The first task that runs on a node creates `{stack}_{key}` there, labelled `com.docker.stack.namespace`. A volume that already exists on the node keeps its own labels |
| Control of that volume | None of its own. It is visible to whoever may see the stack, on the manager dockmin is connected to |
| A deployment names a volume that exists on the connected manager | Refused unless it carries the stack's label (any case) and has no control of its own: `Volume {name} already exists and does not belong to this stack.` Other nodes are not checked |
| Stack removed or redeployed | No volume is removed, on any node. The remove confirmation lists the stack's volumes visible on the manager and states that volumes on other nodes stay |
| Stack removed | Each volume of the namespace visible on the manager that has no control of its own gets a copy of the stack's control, when the stack has one |
| Anonymous volumes of a stack's tasks | Created by the nodes, without the stack's label. Not listed or removed by a stack operation. Remove them from the volume list where visible, or by [prune](Usage-Volumes#prune) |
| Standard user | A named volume, project or external, is mounted only by a service pinned to the connected manager or to a node registered as an environment the user can reach ([Named volumes](Usage-Swarm-Services-Create-Restrictions#named-volumes)) |
| Standard user, external volume | Needs write access, or read access for a read-only mount, and the `local` driver with no driver options |

## See also

- [Volumes](Usage-Volumes)
- [Access control](Usage-Access-Control)
- [Containers](Usage-Containers#ownership)
- [Stacks](Usage-Stacks)
- [Swarm stacks](Usage-Stacks-Swarm)
- [Volume events](Reference-Activity-Events-Usage#volumes)
