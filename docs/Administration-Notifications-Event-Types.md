The 32 event types a [channel](Administration-Notifications) can subscribe to, the activity actions each matches, and what raises it.

An event type names the activity actions it matches, and optionally a result, an actor type, reasons and an actor subsystem the event must have. A channel subscribes to event types, at most 64 per channel.

## Event types

These 19 types are sent as soon as they are recorded and have no limit. The other 13 are under [Limited event types](#limited-event-types).

| Key | Label | Actions matched | Result | Actor subsystem | Raised when |
|---|---|---|---|---|---|
| `automation_run_failed` | Automation run failed | `automation_run_failed`, `automation_run_partial` | `failure` | Any | A run of an automation ends `failure` or `partial`. Not for a dry run ([Automation](Operations-Automation#notifications-for-automation-events)) |
| `automation_disabled` | Automation disabled after repeated failures | `scheduled_job_disabled` | Any | Any | A job is disabled after its failure threshold ([Failures](Administration-Jobs-Runs#failures)) |
| `update_applied` | Update applied | `container_recreated`, `stack_redeployed`, `service_updated` | `success` | `container-updater` | The updater recreates a container, redeploys a stack or updates a Swarm service |
| `update_rolled_back` | Update rolled back | `container_update_rolled_back`, `service_rolled_back` | Any | `container-updater` | The updater restores a container or rolls a Swarm service back, or fails to |
| `webhook_deployed` | Webhook deployment applied | `container_recreated`, `stack_redeployed`, `service_updated`, `service_force_updated` | `success` | `webhook-receiver` | A webhook automation recreates a container, redeploys a stack or updates or force-updates a Swarm service ([Webhooks](Operations-Webhooks)) |
| `webhook_rolled_back` | Webhook deployment rolled back | `container_update_rolled_back`, `service_rolled_back` | Any | `webhook-receiver` | A webhook automation restores a container or rolls a Swarm service back, or fails to |
| `restart_hold_placed` | Restart hold placed | `container_restart_budget_exhausted` | Any | `container-health-checker` | A container used its restart budget and is held |
| `restart_hold_released` | Restart hold released | `container_restart_budget_released` | `success` | Any | A hold ends: released by a user, automatically after the container stayed healthy, or because the held container is no longer on the host |
| `container_restarted_by_automation` | Container restarted by an automation | `container_restarted` | `success` | Any. Not a restart by a user | An automation restarts a container, or restarts one that shares the network of a container it acted on |
| `container_restart_failed` | Container restart by an automation failed | `container_restarted` | `failure` | Any. Not a restart by a user | An automation could not restart a container, or one that shares the network of a container it acted on |
| `backup_sync_failed` | Backup or object storage sync failed | `backup_uploaded`, `backup_remote_pruned` | `failure` | `backup-syncer` | A backup upload or a remote retention pass failed |
| `log_export_failed` | Activity or container log export failed | `activity_log_exported`, `container_log_exported` | `failure` | Any | An export to a bucket failed |
| `environment_unreachable` | Environment unreachable | `environment_unreachable` | Any | `environment-snapshot-refresher` | An environment's status moved from `reachable` to `unreachable` |
| `environment_reachable` | Environment reachable again | `environment_reachable` | Any | `environment-snapshot-refresher` | An environment's status moved from `unreachable` to `reachable` |
| `stack_variable_revealed` | Stack variable revealed | `stack_variable_revealed` | `success` | Any | An administrator revealed a secret stack variable ([Revealing stack variables](Reference-Security-Stacks#revealing-stack-variables)). The message names the stack and the variable, not the value |
| `dockmin_updated` | dockmin updated | `instance_updated` | `success` | Any | An update of dockmin ended with the new container healthy ([Instance](Administration-Instance)) |
| `dockmin_update_rolled_back` | dockmin update rolled back | `instance_update_rolled_back` | Any | Any | An update of dockmin ended rolled back, or with the rollback failed |
| `dockmin_update_lost` | dockmin update ended without a result | `instance_update_lost` | Any | Any | The update helper stopped before it reported a result, or its result could not be read ([After a lost helper](Administration-Instance#after-a-lost-helper)) |
| `job_unscheduled` | Job no longer scheduled | `scheduled_job_unscheduled` | Any | Any | The scheduler left a job with no next run ([States](Administration-Jobs#states)) |

## Limited event types

Types raised by user actions and sign-ins, by successful automation runs, and by container changes on a host. Each is [limited](Administration-Notifications#noise-limit).

| Key | Label | Actions matched | Result | Actor type | Reasons | Raised when |
|---|---|---|---|---|---|---|
| `container_removed` | Container removed | `container_removed` | `success` | `user` | Any | A user removed a container |
| `volume_removed` | Volume removed | `volume_removed` | `success` | `user` | Any | A user removed a volume |
| `image_removed` | Image removed | `image_removed` | `success` | `user` | Any | A user removed an image. Not for an image removed by an automation |
| `stack_removed` | Stack removed | `stack_removed` | `success` | `user` | Any | A user removed a stack |
| `network_removed` | Network removed | `network_removed` | `success` | `user` | Any | A user removed a network |
| `service_removed` | Swarm service removed | `service_removed` | `success` | `user` | Any | A user removed a Swarm service |
| `sign_in_refused` | Sign-in refused or locked out | `login` | `failure` | Any | `locked_out`, `account_disabled`, `password_sign_in_disabled`, `jwt_unlinked`, `jwt_account_disabled`, `jwt_username_invalid`, `jwt_username_taken` | A sign-in is refused for one of the reasons, or the failed attempt places a lockout ([Sign-in events](Reference-Activity-Events-Usage)). A wrong password or unknown username raises it only when the attempt places the lockout |
| `user_changed` | User or role changed | `user_created`, `user_updated`, `user_enabled`, `user_disabled`, `user_deleted`, `password_reset`, `lockout_cleared`, `sessions_revoked` | `success` | Any | Any | An account is created, changed, enabled, disabled or deleted, its password is reset, its lockout is cleared or its sessions are revoked |
| `registry_credential_changed` | Registry credential set added, changed or deleted | `registry_credential_created`, `registry_credential_updated`, `registry_credential_deleted` | `success` | Any | Any | A registry credential set is added, changed or deleted |
| `automation_run_succeeded` | Automation run succeeded | `automation_run_succeeded` | `success` | Any | Any | A run of an automation ends `success` after attempting at least one action. Not for a dry run ([Automation](Operations-Automation#notifications-for-automation-events)) |
| `container_exited` | Container exited unexpectedly | `container_exited` | `success` | `subsystem` | Any | A container exited with a non-zero code, or was killed for memory, without a requested stop ([Host-side container changes](Reference-Activity-Events-Host-Changes#host-side-container-changes)) |
| `container_unhealthy` | Container turned unhealthy | `container_unhealthy` | `success` | `subsystem` | Any | A container's health check turned `unhealthy` |
| `container_health_recovered` | Container recovered | `container_health_recovered` | `success` | `subsystem` | Any | A container recorded unhealthy since dockmin started reports `healthy` |

- A removal type is raised for a user's action only. A removal by `container-updater` or another subsystem raises none.
- The three container types match only rows written by `container-state-recorder`. The [recording limit](Reference-Activity-Events-Host-Changes#recording-limit) sits in front of the channel limit under [Noise limit](Administration-Notifications#noise-limit).
- A refused sign-in sends no username ([Values never sent](Administration-Notifications-Messages#values-never-sent)).
- `sign_in_refused`, `user_changed` and `registry_credential_changed` events have no environment and reach every subscribed channel whatever its scope.
- A `sign_in_refused` or `user_changed` message sends client IP addresses to the receiver, and a `user_changed` message account names.

## Matching

- A key is stored in subscriptions and is never renamed. A stored key that is no longer in the tables matches nothing.
- An event that matches more than one type is queued once for a channel, under the first matching type the channel subscribes to.
- A failed delivery never raises a notification.
- A disabled channel is queued nothing.
- A failed rollback has result `failure` and, in the webhook body, the label `Update rollback failed` or `Webhook deployment rollback failed`.
- `job_unscheduled` for the job of `notification-sender` itself is delivered once that job runs again, after the next hourly [housekeeping](Administration-Jobs-Runs#housekeeping) or a restart.

## Containers restarted by an automation

One incident gives up to three messages. Each names the event before it as `Earlier`.

| Order | Type | Message says |
|---|---|---|
| 1 | `container_unhealthy` | Which check failed, its exit code and how many times in a row |
| 2 | `container_restarted_by_automation` | Which automation restarted the container, and how much of its restart limit is used |
| 3 | `container_health_recovered` | How long the container was unhealthy, and whether a restart came before the recovery |

`automation_run_succeeded` reports the same restart as part of the run, with the names of the containers.

## Subscriptions after an upgrade

| Type | On channels that exist at the upgrade |
|---|---|
| `container_restarted_by_automation` | Subscribed when the channel has `automation_run_succeeded` |
| `container_restart_failed`, `job_unscheduled`, `dockmin_update_lost` | Not subscribed |

## See also

- [Notifications](Administration-Notifications)
- [Message bodies by kind](Administration-Notifications-Messages)
- [Activity events](Reference-Activity-Events)
