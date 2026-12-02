The restrictions on standard users that apply to stored values, named volumes and references to networks, configs and secrets when a service is created, edited or rolled back. The rule set is on [Create and edit a service](Usage-Swarm-Services-Create#standard-user-restrictions).

## Stored values a standard user cannot edit

| Field | Standard user's form | Stored value |
|---|---|---|
| Added capabilities, Kernel parameters | Not offered, on create or edit. A posted value is refused as `cap_add` or `sysctls` | Shown read-only beneath the Security section, with `Set by an administrator`, and sent back unchanged |
| Log driver and log options | A choice of `json-file`, `local` and `none`, and the option names of [Options refused](Usage-Swarm-Services-Create#standard-user-restrictions). A value outside them is refused as `log_driver` | When the stored driver or an option is outside the allowed set, shown read-only in the Logging section with `Set by an administrator`, and sent back unchanged |

- A standard user cannot edit a service whose stored specification carries added capabilities, kernel parameters, or a log driver or option outside the allowed set. The edit is refused with the option ids `cap_add`, `sysctls` or `log_driver`, and nothing is sent to Docker. The read-only display does not exempt the stored value.
- An administrator edits such a service without refusal. The activity row records the option ids.
- Scale and force update run no restriction check and work on such a service.

## Named volumes

A named volume resolves on the node that runs the task. dockmin inspects it on the connected manager, or on the environment registered for the node the service is pinned to.

| Rule | Value |
|---|---|
| Pin | A standard user's service may mount a named volume only when its placement constraints equate `node.id` to one node that dockmin can reach: the connected manager, or a node registered as an environment the user can reach ([Node environment](#node-environment)) |
| Pin to the manager | `node.id==<manager-node-id>`. The form's `Run on this manager node` adds it |
| Pin to another node | `node.id==<node-id>`. The form's `Run on node` adds it |
| Pin spelling | A constraint is accepted with spaces around the operator and any case in the attribute |
| Without a usable pin | Each named mount is refused as `swarm_volume_placement`, beside its source field |
| With the pin | Each named volume gets the container rules of [Volumes and networks](Usage-Containers-Create#volumes-and-networks), on the environment of the pinned node |
| With the pin, new name | A name that does not exist is accepted and Docker creates a `local` volume |
| With the pin, existing volume | Needs write access to the volume on that environment (read access when the mount is read-only). Refused as `host_backed_volume` when its driver is not `local` or it has options |
| Not needing the pin | Anonymous volumes (blank source) and tmpfs mounts |
| No access | `This volume is not available.` |
| Unchanged service | An edit that changes neither the named mounts nor the placement constraints needs no pin. Volumes already mounted are not checked for access again |
| Moved pin | An edit, roll back or redeploy that changes the placement constraints checks every named volume again on the new placement, including volumes already mounted |
| Automation | An automation run has no user to reach a node with. A pin to a node other than the connected manager is refused as `swarm_volume_placement` unless the named mounts and the constraints are unchanged |
| Swarm stack | The same pin and rules apply to each service of a stack's file, for project volumes and external volumes ([Swarm stack restrictions for standard users](Usage-Stacks-Swarm-Compose-File#standard-user-restrictions)) |

### Node environment

A node is matched to an environment by reading each candidate environment live. Nothing is stored.

| Rule | Value |
|---|---|
| Candidates | Other environments whose recorded Swarm state is `active` and that the user can see. At most 16; with more, no node resolves |
| Probe | One Engine info read per candidate, in parallel, 4 seconds each |
| A candidate verifies when | Its Swarm state is `active`, its node id is the pinned id, the connected manager's node id is among its remote managers, and the connected manager lists that node |
| Verified once | The volume is inspected and authorised on that environment |
| Verified twice | Refused: `More than one environment is registered for this node.` Activity reason `node_environment_ambiguous` |
| Not verified | Refused on `node`: `No environment you can reach is registered for this node.` The row is `restricted` with `refused` `swarm_volume_placement` |
| Pin to the connected manager | The connected environment; no probe |

- Administrators are not subject to the volume rules; a pin that does not resolve is not refused for them.
- In a Swarm stack the same refusals attach to the service's `deploy.placement.constraints` path.

## Networks, configs and secrets

For a standard user, on create, edit and roll back:

| Reference | Rule | Message when not available |
|---|---|---|
| Network | Found by id (25 or 64 characters) and then by name. Needs write access. A network with the `host` driver is refused as `network_host`. Listed once | `This network is not available.` `This network is listed more than once.` |
| Config | Found by id and then by exact name. Needs read access | `This config is not available.` |
| Secret | Found by id and then by exact name. Needs write access | `This secret is not available.` |

- A missing object and an object the user may not see give the same message.
- The specification carries the ids that the check resolved, and for a config or secret its name as well. A reference cannot be re-pointed after the check.
- References the service already holds are not checked for access again. They are checked for the `host` driver.
- The networks offered by the form are the Swarm-scoped networks except `ingress`; for standard users, those they may write to, without the `host` driver. Configs: those they may read. Secrets: those they may write. Volumes: those they may read that use the `local` driver without options.

## See also

- [Create and edit a service](Usage-Swarm-Services-Create)
- [Swarm services](Usage-Swarm-Services)
- [Access control](Usage-Access-Control)
- [Swarm messages](Troubleshooting-Swarm)
