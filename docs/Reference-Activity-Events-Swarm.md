Activity actions of Swarm services, nodes, configs and secrets. Swarm stack rows: [Stack events](Reference-Activity-Events-Stacks#swarm-stacks). Conventions, common detail keys and common failure reasons: [Activity events](Reference-Activity-Events).

## Services

Every Swarm mutation writes one row for success and for failure, with the object as the target, in the environment. Category `user_action`, except the rows `container-updater` writes, which are `automation` with the subsystem as actor, `rule_id`, `rule_name` and the run. The keys of the rows `container-updater` writes: [Container updater](Reference-Activity-Events-Operations#container-updater).

| Action | Target | Written by |
|---|---|---|
| `service_created` | The service id; none for a failure | Create |
| `service_updated` | The service id | Apply an edit. None when nothing changed. `container-updater`: an image update |
| `service_scaled` | The service id | Scale. None when the count did not change |
| `service_force_updated` | The service id | Force update; `webhook-receiver`; `stack-restarter` for a service target (`automation`, with the rule and the run) |
| `service_rolled_back` | The service id | Roll back; `container-updater`, after a paused update |
| `service_credentials_refreshed` | The service id | `container-updater`: a renewal of the credential stored with the service |
| `service_removed` | The service id | Remove |

| Detail key | Present on |
|---|---|
| `name` | Every service action |
| `mode`, `replicas` | `service_created`, `service_removed` |
| `image`, `digest_pinned` | `service_created`. `digest_pinned` also on `service_updated` |
| `networks`, `ports`, `mounts`, `configs`, `secrets`, `constraints`, `labels` | `service_created`: counts |
| `pinned_to_manager` | `service_created`: whether the constraints pin every task to the connected manager |
| `credential_set_id`, `anonymous`, `credential_source` | `service_created`, `service_updated`. Absent for an image id. `service_credentials_refreshed` carries `credential_set_id` |
| `binding` | `service_created`, `service_updated` that changed the image |
| `version_before` | `service_updated`, `service_rolled_back`, `service_credentials_refreshed` |
| `changed` | `service_updated`, `service_rolled_back`: the changed categories, comma-separated. Values are never recorded |
| `image_changed` | `service_updated` |
| `image_before`, `image_after` | `service_rolled_back`: the image text before and after, cut to 512 characters |
| `replicas_before`, `replicas_after` | `service_scaled`: the replica counts before and after |
| `force_update_before`, `force_update_after`, `tasks_running` | `service_force_updated`: the counter before and after, and the running tasks at the time |
| `tasks` | `service_removed`: the running tasks at the time |
| `restricted` | `service_created`, `service_updated`, `service_rolled_back` by an administrator: option ids the configuration uses |
| `refused` | Failure rows with reason `restricted`: the option ids refused |
| `control_created` | `service_created`: `false` when the control could not be saved. The service is kept and the default access policy for uncontrolled objects applies |
| `control_released` | `service_removed`: `false` when the control could not be deleted. When the service is already gone at remove, the control is released and the row records `control_released` |
| `fields` | Failure rows for an invalid request: the names of the refused fields |

`changed` categories: `image`, `mode`, `command`, `environment`, `labels`, `placement`, `resources`, `restart_policy`, `update_config`, `rollback_config`, `networks`, `ports`, `mounts`, `configs`, `secrets`, `healthcheck`, `process`, `host`, `security`, `ulimits`, `logging`, `other`.

| Failure reason | Cause |
|---|---|
| `changed_since_review` | The version, name, replica count, availability or use differs from the confirmation |
| `service_gone`, `node_gone`, `config_gone`, `secret_gone` | The object no longer exists |
| `config_in_use`, `secret_in_use` | Services reference the object |
| `not_replicated` | Scale of a service that is not replicated |
| `no_previous_spec` | Roll back of a service with no previous configuration |
| `credential_choice_required`, `credential_unavailable` | The credential errors of a pull |
| `update_paused`, `tasks_not_running`, `rolled_back_by_swarm`, `rollback_paused`, `unverifiable`, `interrupted` | `service_updated` by `container-updater`: how the watched rollout ended |
| `update_in_progress`, `legacy_networks` | `service_credentials_refreshed`: a rollout is running or paused; the legacy `Networks` setting cannot be sent unchanged |
| `self_protected` | The service, Swarm stack or node runs the container dockmin runs in |
| `self_identity_incomplete` | dockmin cannot yet tell whether the Swarm service, stack or node is its own ([Unknown service](Usage-Swarm-Services#while-dockmins-own-service-is-unknown)) |
| `node_environment_ambiguous` | `service_created`, `service_updated`, `service_rolled_back` of a standard user: two environments verify as the node the service is pinned to |
| `not_swarm_manager` | A Swarm call answered service unavailable (503) |

## Nodes, configs and secrets

| Action | Target | Written by |
|---|---|---|
| `node_availability_changed` | The node id | Availability change. None when the availability did not change |
| `node_role_changed` | The node id | Promotion or demotion. None when the role did not change |
| `node_labels_changed` | The node id | Label edit. None when the labels did not change |
| `node_removed` | The node id | Removal of a down worker |
| `config_created` | The config id; none for a failed create | Create |
| `config_removed` | The config id | Remove |
| `config_labels_changed` | The config id | Label edit. None when the labels did not change |
| `secret_created` | The secret id; none for a failed create | Create |
| `secret_removed` | The secret id | Remove |
| `secret_labels_changed` | The secret id | Label edit. None when the labels did not change |

| Detail key | Present on |
|---|---|
| `name` | `config_created`, `config_removed`, `config_labels_changed`, `secret_created`, `secret_removed`, `secret_labels_changed` |
| `hostname` | Every node action |
| `role`, `availability_before`, `availability_after`, `tasks_running` | `node_availability_changed`. `role` is also on `node_removed` |
| `role_before`, `role_after` | `node_role_changed` |
| `managers_before`, `managers_after`, `reachable_before`, `reachable_after` | `node_role_changed`: managers, and managers whose reachability is `reachable`, before and after |
| `quorum_after`, `fault_tolerance_before`, `fault_tolerance_after` | `node_role_changed`: the quorum after, and the managers that can fail while a quorum remains |
| `labels_before`, `labels_after` | `node_labels_changed`, `config_labels_changed`, `secret_labels_changed`: label counts |
| `labels_added`, `labels_changed`, `labels_removed` | The same actions: keys added, changed and removed |
| `keys` | The same actions: the changed keys, sorted, comma-joined and cut to 512 characters. Never values |
| `services_affected` | `node_labels_changed`: services whose placement reads a changed key |
| `state`, `availability`, `tasks` | `node_removed`: the node's status and availability, and the tasks Docker lists on it |
| `size` | `config_created`: the content size in bytes. Never on `secret_created` |
| `labels` | `config_created`, `secret_created`: the number of labels |
| `templating` | `config_created`, `secret_created`: `golang` when templating was chosen |
| `driver`, `driver_options` | `secret_created` with a driver: the driver's name and the number of options. Option values are never recorded |
| `restricted` | `secret_created` by an administrator with a driver: `secret_driver` |
| `refused` | Failure rows of `secret_created` with reason `restricted`: `secret_driver` |
| `fields` | Failure rows for an invalid request: the names of the refused fields |
| `control_created` | `config_created`, `secret_created`: `false` when the control could not be saved. The object is kept and the default access policy for uncontrolled objects applies |
| `control_released` | `config_removed`, `secret_removed`: `false` when the control could not be deleted. When the object is already gone at remove, the control is released and the row records `control_released` |
| `settled_late` | A create that ended after its row was written as `outcome_unknown`; a second row follows |

- Access tab changes and image bindings are recorded as for other objects ([Usage events](Reference-Activity-Events-Usage)). Swarm stack operations record the `stack_*` actions with `kind` `swarm`.
- A refusal on access leaves no row: an environment that is not a Swarm manager, an object the user may not see, a user who lacks the access level, a malformed id, and a request whose access could not be decided because the host could not be read.
- A row never holds a secret's value or size, config content, template text, an environment variable value, a label value, a driver option value, a registry credential, or Docker's own text.
- A role, label or removal change that finds the node already as requested writes no row.

## See also

- [Activity events](Reference-Activity-Events)
- [Stack events](Reference-Activity-Events-Stacks)
- [Operations events](Reference-Activity-Events-Operations)
- [Swarm](Usage-Swarm)
- [Troubleshooting Swarm](Troubleshooting-Swarm)
