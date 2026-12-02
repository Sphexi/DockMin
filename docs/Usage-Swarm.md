dockmin manages the services, tasks, nodes, configs and secrets of a Docker Swarm through an environment of type `swarm`: a Docker host that is an active Swarm manager.
This page covers Swarm environments, the overview, nodes, access and busy objects. Services, configs and secrets have their own pages.

## Swarm environments

| Item | Value |
|---|---|
| Environment type | `swarm`, recorded by the connection test and the status refresh ([Status](Usage-Environments-Status#status)) |
| Objects | Services, tasks, nodes, configs, secrets, and the stack namespaces that group them |
| Managed here | Create, edit, scale, force update, roll back and remove services; change node availability; create and remove configs and secrets |
| Managed on the stack pages | Create, deploy, redeploy, remove, forget and adopt Swarm stacks ([Swarm stacks](Usage-Stacks-Swarm)). Export and import: [Export and import of a Swarm stack](Usage-Export-Import-Stacks-Swarm) |
| Read only | Tasks, stack namespaces that are not managed, cluster facts |
| Not managed | Creating, joining, leaving or unlocking a swarm; promoting, demoting, labelling or removing nodes; secret drivers; config templating; label edits on configs and secrets; removal of volumes |
| JSON API | None. Swarm pages are HTML only, Swarm stacks included |

| Environment | Sidebar |
|---|---|
| Swarm manager (`swarm`) | `Swarm` section |
| Standalone host | None. Swarm pages are not found |
| Swarm worker (`standalone`, Swarm state `active`, control unavailable) | None. The page reads `Swarm worker: Swarm objects are managed through a manager of this cluster.` Swarm pages are not found |
| Never contacted (type unrecorded) | None. Swarm pages are not found |
| Environment the user cannot see | None. Swarm pages are not found |

- The sidebar `Swarm` section lists Overview, Services, Nodes (administrators), Configs, Secrets and Swarm stacks.
- A worker is listed as any host is. Its containers, task containers included, are visible under [Visibility and inheritance](#visibility-and-inheritance).
- The check that the environment is a manager runs before any call to the host and applies to every role, administrators included. A page for an object that does not exist is not found in the same way.
- The recorded type can differ from the host. A host that is no longer an active Swarm manager, or whose swarm is locked, answers every Swarm call with `This environment is not an active Swarm manager, or its swarm is locked.` The page is titled `The environment is not reachable`. A refresh of the environment's status is requested, and its result replaces the recorded type.
- On a manager, the sidebar `Swarm` section shows Services and Nodes counts to administrators ([Snapshot cache](Usage-Environments-Status#snapshot-cache)). The [environment page](Usage-Environments-Status#environment-page) adds a `swarm running` figure to its `Stacks` card and lists managed Swarm stacks in its stack grid.
- A manager that is the local socket host is a Swarm environment like any other. Standard users hold read access there at most ([Visibility](Usage-Containers#visibility)).
- Every confirmation lists its targets by name with a count: service remove, scale, roll back and force update; config and secret remove; node availability; Swarm stack forget, remove and redeploy.

## Overview

The page is titled `Swarm`. Its tiles and cluster facts:

| Item | Administrators | Standard users |
|---|---|---|
| `Services` tile | Count on the cluster | Count of the services they may see (`Services you can see`) |
| `Tasks running` tile | `{running} of {desired}`, summed over the services counted | Same |
| `Configs`, `Secrets` tiles | Count; `Unknown` when the list cannot be read | Count they may see (`Configs you can see`, `Secrets you can see`); `Unknown` when the list cannot be read |
| `Nodes`, `Managers` tiles | Count | Not shown |
| `Cluster` facts: `Cluster ID`, `Created`, `This manager`, `Nodes ready`, `Availability` (`{N} active, {N} paused, {N} drained`) | Shown | Not shown. The page reads `Cluster and node details are shown to administrators only. The counts above cover the services, configs and secrets you can see.` |
| `Create service` button | Shown | When they may create in the environment |

## Nodes

Nodes are cluster infrastructure. The node list and the node page are for administrators; standard users are refused.

| Item | Value |
|---|---|
| List columns | Node (short id, `This manager` badge), Role, Availability, State, Engine, Address |
| Role | `Manager` or `Worker`, with `Leader` or the manager's reachability |
| Node page | Id, role, state, availability, address, engine version, platform, CPUs, memory, node labels, engine labels, the tasks placed on the node (service, slot, task, state, desired; newest first) |
| Tasks listed | At most 500, then `and N older tasks not listed.` |
| Not managed | Promotion, demotion, labels, removal. Join tokens and the unlock key are never shown, stored or logged |

### Availability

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
| Review binding | The change applies only if the node's version and availability are those the confirmation showed. Otherwise: `This node changed since you reviewed it; nothing was changed.` |
| Same availability | `The node already had this availability.` Nothing is changed and no activity row is recorded |
| Effect on tasks | Swarm reschedules; dockmin removes nothing |
| The node that runs dockmin | Draining it is refused ([dockmin's own service](Usage-Swarm-Services#dockmins-own-service)) |

## Access and ownership

Viewing needs sight of the environment ([Access](Usage-Environments#access)). A standard user without it finds no Swarm page. An object that does not exist and an object the user may not see look the same. A user who may read an object and needs write access is refused. A list omits what the user may not see and counts only what they may see.

| Operation | Administrators | Standard users, remote environment | Standard users, local socket |
|---|---|---|---|
| Overview | Cluster facts and counts | Counts of visible services, configs and secrets | Same |
| Service list, service page, tasks, task, logs | Every service | Read access to the service | Same |
| Service create | Yes | Create access in the environment; [restrictions](Usage-Swarm-Services-Create#standard-user-restrictions) apply | Refused |
| Service edit, scale, force update, roll back, remove | Yes | Write access to the service. Edit and roll back also pass the [restrictions](Usage-Swarm-Services-Create#standard-user-restrictions) | Refused |
| Node list, node, availability | Yes | Refused | Refused |
| Config list and page (content shown) | Every config | Read access to the config | Same |
| Secret list and page (value never shown) | Every secret | Read access to the secret | Same |
| Config or secret create | Yes | Create access in the environment | Refused |
| Config or secret remove | Yes | Write access to it | Refused |
| Attach a config to a service | Yes | Read access to the config | Refused |
| Attach a secret to a service | Yes | Write access to the secret | Refused |
| Stack list and stack page | Every namespace and managed stack | Read access to the stack's control, or the default policy when it has none; members by their own visibility | Same |
| Swarm stack create, check, save, redeploy, remove | Yes | [Swarm stack access](Usage-Stacks-Swarm#access-and-ownership) | Refused |
| Swarm stack forget, adopt | Yes | Refused | Refused |
| Swarm stack reconstruct from the cluster, adopt as is | Yes | Not found | Not found |
| Access tab (service, config, secret, stack) | Yes | Refused | Refused |

- A standard user sees the host name of the node each visible task runs on, and nothing else about nodes.
- Attaching a secret needs write access to it. An attached secret is a file in the service's containers.
- A user with write access to a service can read secrets already attached to it, for example by changing the service's command to print the file. References already attached to a service are not checked again on edit or roll back, so removing a user's access to a secret does not remove it from services that hold it.
- Roles and ownership across dockmin: [Access control](Usage-Access-Control).

### Ownership

| Event | Access control |
|---|---|
| Create (service, config, secret) | The object is put under a resource control owned by its creator, administrators included, in the same operation. The control's access level is `write`, and the owner holds the control's level ([Ownership](Usage-Stacks-Swarm#access-and-ownership)). No other user or team is granted anything |
| Saving fails | The object is kept. The page shows `Created, but its ownership could not be recorded. An administrator can assign access to it.` The default access policy for uncontrolled objects applies |
| Remove | The control is deleted |
| Object already gone at remove | The control is released |
| Access tab | Administrators create, change and delete the control of a service, a config, a secret or a stack |

## Visibility and inheritance

Services, configs, secrets and networks are decided in this order, as containers are ([Visibility](Usage-Containers#visibility)):

| Order | Source | Result |
|---|---|---|
| 1 | The object's own resource control | Its grants decide |
| 2 | The control of its stack, named by the label `com.docker.stack.namespace` (a service: its `Spec.Labels`). The label `com.docker.compose.project` is read first when an object has both | Inherited |
| 3 | Neither | The default access policy for uncontrolled objects |

- Stack names are compared case-insensitively. A Compose project and a Swarm namespace created outside dockmin whose names fold to the same key share one control: changing the control on either changes it for both ([Stack names](Usage-Stacks-Swarm#stack-names)).
- A task container follows container visibility: its own control, then its service's own control, then the stack control named by its labels, then the default policy ([Visibility](Usage-Containers#visibility)).
- A task container inherits only the control of its service, at read access at most. The effective-access page gives the reason `A task container is read-only for anyone who reaches it through its service.` and names the service.
- A container that carries a `com.docker.compose.project` label never inherits from a service. A service with no control of its own passes the decision to the stack control and the default.
- A task is visible exactly when its service is.
- A standard user sees the container link of a task only when the task ran on the manager dockmin is connected to and the user may see that container.
- A container managed by a service cannot be recreated ([Recreate and duplicate](Usage-Containers-Recreate-and-Duplicate)).

## Locks and busy

One action runs on an object at a time. A second is refused at once; it does not wait. The refusal names who started the first action and how long ago ([busy message](Troubleshooting-Swarm#service-errors)).

| Action | Held |
|---|---|
| Edit (apply), scale, force update, roll back, remove of a service. Also the image update and credential renewal of `container-updater` | The service |
| Remove of a config or secret | That config or secret |
| Availability change | The node |
| Create | Nothing. Docker refuses a duplicate name |
| Create, save, deploy, redeploy, remove, forget, adopt and reconstruct of a Swarm stack | The stack, and for deploy, redeploy and remove each existing service, config and secret they touch ([Progress and locks](Usage-Stacks-Swarm-Lifecycle#progress-and-locks)) |
| Export of a Swarm stack | The stack, and each volume chosen ([Progress and locks](Usage-Stacks-Swarm-Lifecycle#progress-and-locks)) |
| Review, confirmations, reads | Nothing |

- The holder is shown as `You`, `Another user` or, to administrators, the holder's name. The holders follow the table in [Busy containers](Usage-Containers-Lifecycle#busy-containers).
- A service, config or secret held by a stack operation is busy on its own page for the operation's length.
- A config or secret removed while a service create references it is refused by Docker: [Config and secret errors](Troubleshooting-Swarm#config-and-secret-errors).

## Subpages

- [Services](Usage-Swarm-Services): service list, service page, scale, force update, roll back, remove, tasks, logs, updates by `container-updater`, dockmin's own service.
- [Create and edit a service](Usage-Swarm-Services-Create): form fields, container settings, review, version binding, registry credentials, standard user restrictions.
- [Configs and secrets](Usage-Swarm-Configs-and-Secrets): list, create, remove.
- [Swarm messages](Troubleshooting-Swarm): service, config, secret, node and task errors.

## See also

- [Swarm stacks](Usage-Stacks-Swarm)
- [Environments](Usage-Environments)
- [Access control](Usage-Access-Control)
- [Containers](Usage-Containers)
- [Credential bindings](Usage-Images-Credential-Bindings)
