Administrators list nodes and change a node's availability, role and labels, and remove a down worker. Standard users are refused every node page. Nodes are changed only through the connected manager; the Engine is called without `force`.

## Nodes

| Item | Value |
|---|---|
| List columns | Node (short id, `This manager` badge), Role, Availability, State, Engine, Address |
| Role | `Manager` or `Worker`, with `Leader` or the manager's reachability |
| Node page | Id, role, state, availability, address, engine version, platform, CPUs, memory, node labels, engine labels, the tasks placed on the node (service, slot, task, state, desired; newest first) |
| Tasks listed | At most 500, then `and N older tasks not listed.` |
| Changes | Availability, role, labels, removal of a down worker. Each has a confirmation |
| Never shown, stored or logged | Join tokens, the unlock key |
| Not managed | Creating, joining, leaving or unlocking a swarm |

| Change | Applies only when the node still has | Held |
|---|---|---|
| Availability | The reviewed version and availability | The node |
| Role | The reviewed version and role | The node |
| Labels | The reviewed version and the reviewed labels | The node |
| Removal | The reviewed version and hostname | The node |

- A node that changed since the review: `This node changed since you reviewed it; nothing was changed.` Choose `Review again`.
- A second action on a held node is refused at once ([Locks and busy](Usage-Swarm#locks-and-busy)).
- A change that leaves the node as it is writes no activity row and shows a notice.

## Availability

| Availability | Meaning |
|---|---|
| `active` | The node receives new tasks |
| `pause` | The node keeps its running tasks and receives no new ones |
| `drain` | The node's tasks are moved to other nodes |

1. Open the node page. Under `Availability`, choose `Set active`, `Pause…` or `Drain…`.
2. For `Pause…` and `Drain…`, read the confirmation. `Set active` applies at once.
3. Choose `Pause node` or `Drain node`. The node page opens with the notice `Availability changed.` Swarm reschedules; the Tasks tab of each service and the node page show the result.

| Change | Confirmation |
|---|---|
| To `active` | None. Running tasks are not moved back |
| To `pause` | The node, its role, the other active nodes, and the number of running tasks that keep running. Tasks that stop are replaced elsewhere |
| To `drain` | The same, with the running tasks by service (at most 50 services, then `and N more services`; `service` for one), and the number of tasks that are stopped and replaced elsewhere |
| To `drain`, no other node active | `No other node is active, so the replacements stay pending until one is.` |

| Rule | Value |
|---|---|
| Same availability | `The node already had this availability.` |
| Effect on tasks | Swarm reschedules; dockmin removes nothing |
| The node that runs dockmin | Draining it is refused ([dockmin's own service](Usage-Swarm-Services#dockmins-own-service)) |

## Role

1. Open the node page. Under `Role`, choose `Promote…` on a worker or `Demote…` on a manager.
2. Read the confirmation, then choose `Promote node` or `Demote node`. The node page opens with the notice `Role changed.`

| Confirmation line | Value |
|---|---|
| Role | The role now and after |
| Managers | The number now and after |
| Reachable managers | The number now and after |
| Quorum after | `managers after // 2 + 1` |
| Failures tolerated | Managers minus quorum, now and after |

- Demotion confirmation text: `Managers: N now, N−1 after. Reachable after: R. Quorum after: Q. Quorum survives.`
- Promotion confirmation text: `Managers: N now, N+1 after. Failures tolerated: F now, F′ after.` When the managers after are an even number, it adds `An even number of managers tolerates no more failures than one fewer.`
- A reachable manager is a manager whose reachability is `reachable`.
- Only `Role` changes. The node's other settings are sent back as they were.
- A refused change shows `This change is refused` with the reason and no button. Nothing is sent to Docker.

| Refused | Message | Activity reason |
|---|---|---|
| Demoting the only manager | `This is the only manager; the swarm cannot lose it.` | `last_manager` |
| Demoting the manager this environment connects through | `This environment connects through this manager. Demoting it would make the environment a worker; connect through another manager first.` | `connected_manager` |
| A demotion that leaves fewer reachable managers than the new quorum | `Fewer managers would be reachable than the new quorum needs, so the swarm would stop accepting changes.` | `quorum_lost` |
| Promoting a node whose status is not `ready` | `Only a node whose status is ready can be promoted.` | `node_not_ready` |

| Rule | Value |
|---|---|
| Same role | `The node already had this role.` |
| The node that runs dockmin | [Changes that would move dockmin](#changes-that-would-move-dockmin) |

## Labels

1. Open the node page and choose `Edit labels…`. Edit the key and value rows. Rows with an empty key and value are dropped.
2. Choose `Review changes`. The confirmation lists each changed key.
3. Choose `Change labels`. The node page opens with the notice `Labels changed. Swarm reschedules tasks whose placement reads them.`

| Confirmation line | Value |
|---|---|
| Each changed key | `key: old → new`. An added key reads `unset → value`; a removed key reads `value → removed` |
| Services whose placement reads these labels | Services whose placement constraints name `node.labels.<key>` or whose spread preference names it, for a changed key. At most 20 services are named, then `and N more` |
| Stated effect | `Swarm reschedules their tasks if this node starts or stops matching.` |

| Rule | Value |
|---|---|
| Labels per node | At most 64 |
| Key | At most 255 characters, unique, no control characters |
| Value | At most 4,096 characters, no NUL |
| Total | At most 64 KiB of keys and values |
| Reserved keys | `com.docker.stack.namespace`, `com.docker.compose.project`, `com.docker.swarm.service.id`. Refused |
| Stored labels larger than the form can show | `This node's labels are too large to show in full, so they cannot be edited here.` |
| No label changed | `Nothing changed: the node already has these labels.` |

- Only `Labels` changes. Engine labels are read only.
- The edit replaces the whole label set with the rows submitted.

## Changes that would move dockmin

Swarm stops a task whose placement constraints its node no longer matches. A role or label change is refused on the node that runs dockmin when a constraint of dockmin's service matches before the change and not after it.

| Constraint of dockmin's service | Refused change |
|---|---|
| `node.role==manager`, `node.role!=worker` | Demotion |
| `node.role==worker`, `node.role!=manager` | Promotion |
| `node.labels.<key>==<value>` | Changing or removing the label |
| `node.labels.<key>!=<value>` | Setting the label to that value |

| Case | Message |
|---|---|
| A constraint would break | `This node runs the container dockmin runs in. The change would break a placement constraint of its service and stop the container. Change the constraint with the Docker command line first.` |
| dockmin's service cannot be read | `dockmin runs on this node and could not read its own service, so it cannot tell whether the change would stop its container. Nothing was changed. Try again shortly.` |
| dockmin cannot tell which node runs it | Every role and label change is refused ([Unknown service](Usage-Swarm-Services#while-dockmins-own-service-is-unknown)) |

- The first two are recorded with the reason `self_protected`, the third with `self_identity_incomplete`.
- The confirmation page opens. The refusal comes when the change is confirmed.

## Removal

1. Open the node page. Under `Remove from the swarm`, choose `Remove…`. A node that cannot be removed shows the reason instead.
2. Read the confirmation, then choose `Remove node`. The list opens with the notice `Node removed from the swarm.`

| Confirmation line | Value |
|---|---|
| Role, status, availability | As stored |
| Tasks Docker still lists | The number of tasks Docker lists on the node |
| Text | `Removes <hostname> (<short id>) from the swarm. Its status is down. It can rejoin only with a join token from the Docker command line. Tasks Docker still lists on it: N.` |

| Refused | Message |
|---|---|
| A manager | `This node is a manager. Demote it first.` |
| A node whose status is not `down` | `Only a node whose status is down can be removed.` |
| The node that runs dockmin | `This node runs the container dockmin runs in. It cannot be removed from dockmin.` |
| Any node, while dockmin cannot tell which one runs it | `dockmin cannot yet tell whether it runs on this node, so the node cannot be drained or removed, and its role and labels cannot be changed. If this lasts, add the Docker host dockmin runs on as an environment.` |

- Removal is never forced.
- A node that is already gone: `The node no longer exists.`

## Activity

| Action | Written when |
|---|---|
| `node_availability_changed` | The availability changed |
| `node_role_changed` | The role changed |
| `node_labels_changed` | The labels changed |
| `node_removed` | The node was removed |

Keys: [Nodes, configs and secrets](Reference-Activity-Events-Swarm#nodes-configs-and-secrets). A row never holds a label value.

## See also

- [Swarm](Usage-Swarm)
- [Swarm messages](Troubleshooting-Swarm#node-and-task-errors)
- [Swarm limits](Reference-Limits-Swarm)
