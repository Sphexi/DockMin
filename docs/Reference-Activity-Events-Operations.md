Activity actions of automations, container updater, health checker, host-side container changes, webhooks, templates, jobs and the scheduler. Conventions, common detail keys and common failure reasons: [Activity events](Reference-Activity-Events).

## Automation

Events written by a run have the type's subsystem as actor, category `automation`, and carry `rule_id` and `rule_name` in their detail. The run is linked on the event. The scheduler is never the actor. Events stay readable after the automation is deleted; they no longer match the `rule_id` filter, and their `rule_id` and `rule_name` stay in `detail`. Parameters are never recorded: an automation update records `parameters_changed` `true`.

| Action | Actor | Target | Written when | Detail keys |
|---|---|---|---|---|
| `automation_rule_created` | User | `automation_rule` | An automation is created | `subsystem`, `name`, `schedule_kind`, `schedule_expression`, `time_zone`, `overrun_policy`; for `webhook-receiver`, `prefix`: the token prefix |
| `automation_rule_updated` | User | `automation_rule` | A save that changes something; an object added from its page | `name_changed`, `target_changed`, `parameters_changed`, `schedule_changed`, `overrun_changed`; `rule_disabled` `true` when the save disabled an enabled automation; `target_added` for an add from an object's page |
| `automation_rule_enabled` | User | `automation_rule` | Enable | `job_reenabled` `true` when a job disabled after failures was enabled again |
| `automation_rule_disabled` | User | `automation_rule` | Disable | None |
| `automation_rule_paused` | User | `automation_rule` | Pause | `duration` (`1h`, `4h`, `24h`, `7d`), `paused_until` |
| `automation_rule_resumed` | User | `automation_rule` | Resume of a paused automation | None |
| `automation_rule_deleted` | User | `automation_rule` | Delete | `subsystem`, `name`, `job_id`, `runs_deleted` |
| `job_run_requested` | User: an administrator, or the automation's owner | `scheduled_job` | `Run now` or `Dry run` | `job_run_id`, `dry_run` |
| `container_log_exported` | `container-log-exporter`, with the automation and the run | See below | A failed export. Result `failure` only | See below |

- An object added to an enabled automation from its page records `target_changed` `true`, `target_added` (the object's name) and the other four `*_changed` keys `false`, with no `rule_disabled`. A refused add is a failure row that also carries `target_added`, with the reason `changed_since_review` or the reason the object no longer qualifies.
- Failure reasons: `changed_since_review` when the automation was written to after the confirmation page opened (enable, disable, update, delete, run); `rule_running` when a delete is refused because a run is in progress.
- A dry run writes no event; only the request is recorded as `job_run_requested`.
- Automation parameters are never recorded. An update that changes them records `parameters_changed` `true`.
- Resuming an automation that is not paused, enabling an enabled automation and any change that alters nothing record nothing.
- A run that attempts an action and writes no event fails with `no_activity_event`. Contention writes no event: a lock held by another action, or a user's action noticed while waiting for a lock.
- An automation or job event carries the automation's environment.
- Automation events of the webhook receiver: [Webhooks](#webhooks).

### Log exporter failures

`container_log_exported` is written for failures only, with category `automation`, result `failure`.

| Target | Used for |
|---|---|
| `container` and its full id | A container's own failure |
| `service` and its id | A service's own failure |
| `object_storage_target` and the target's id | A stop on the target, and a run that ended before examining anything |

| Detail key | Present on |
|---|---|
| `reason`, `message`, `rule_id`, `rule_name` | Every row |
| `container_name` | A container's own failure |
| `service_name`, `task_id` | A service's own failure; `task_id` when one task failed |
| `object_path`, `lines`, `storage_status`, `storage_code` | A failed upload; `storage_code` when present |
| `target_name`, `storage_status`, `storage_code` | A stop on the target; `target_name` when read, `storage_code` when present |

## Container updater

Rows written by `container-updater` have actor the subsystem, category `automation`, `rule_id`, `rule_name` and the run. `webhook-receiver` writes the same rows ([Webhooks](#webhooks)). Rows for Compose and standalone objects:

| Action | Target | Written when |
|---|---|---|
| `image_pulled` | `image`, image id | A reference was pulled. A failed pull has no target |
| `container_recreated` | `container`, id of the original | A recreate, with its verification. Result `failure` when verification failed or a step failed |
| `container_update_rolled_back` | `container`, id of the restored original | A recreate failed and the original was restored. Result `success`. No row is written when the original could not be restored |
| `stack_redeployed` | `stack`, name | A redeploy of a Compose stack or a Swarm stack. Result `failure` for a refusal of a Swarm redeploy |
| `image_removed` | `image`, image id | A replaced image removed after its grace period |
| `image_update_refused` | `container`, full id, `service`, id, or `stack`, name | The bound credentials cannot be used to pull the image. Result `failure` |

| Detail key | On | Content |
|---|---|---|
| `trigger`, `remote_digest` | `image_pulled` | `update`; the digest the registry reported |
| `trigger`, `update_reason`, `reference` | `container_recreated` | `update`; `update_available` or `local_newer`; the canonical reference |
| `image_before`, `image_after`, `digest_after` | `container_recreated` | The image id before and after the recreate; the digest of the new image. Each is written when known, including on a redeploy |
| `verify_seconds`, `healthcheck`, `verified` | `container_recreated` | The automation's window; whether the container has a health check; whether verification passed |
| `verify_failure`, `exit_code` | `container_recreated` failure rows | The verification failure; the exit code for `exited` |
| `trigger`, `references_updated` | `stack_redeployed` | `update`; the number of references that changed. For a Swarm stack, the number of distinct references with a newer image |
| `kind`, `remove_orphans` | `stack_redeployed` on a Swarm stack | `swarm`; always `false` |
| `remove_services`, `remove_networks`, `remove_configs`, `remove_secrets`, `create_services`, `create_networks`, `create_configs`, `create_secrets`, `drifted_services`, `unresolved_references` | `stack_redeployed` failure rows on a Swarm stack | The counts behind a refusal, when above zero |
| `trigger`, `replaced_at`, `replaced_target_type`, `replaced_target` | `image_removed` | `update_prune`; when the update was recorded; `container` or `stack`; the id of the new container or the name of the stack |
| `interrupted`, `settled_late` | `container_update_rolled_back` | `true`; `true` when the failure was settled after the cancelled request stopped waiting |
| `name`, `reference`, `image_before`, `image_after` | `container_update_rolled_back` | Container name and reference; the image ids before and after |
| `digest_after`, `failed_container_id`, `stage`, `verify_failure` | `container_update_rolled_back` | The digest deployed when known; the id of the removed new container; the step that failed (`verify`, `rename`, `create` or `start`); the verification failure |
| `name`, `reference`, `refused` | `image_update_refused` | Container or stack name; the reference, or the references joined by commas; `reference=reason` pairs, comma-separated, cut to 400 characters |

- A refusal of a Swarm stack redeploy records a failure with the reason and the counts: [Stack events](Reference-Activity-Events-Stacks#swarm-deployment-outcomes).
- Contention writes no event.

## Container updater services

Rows `container-updater` writes for Swarm services.

| Action | Target | Written when |
|---|---|---|
| `service_updated` | `service`, id | A service moved to a newer digest, with its verification. Result `failure` when the rollout failed |
| `service_rolled_back` | `service`, id | A service whose update paused, or left fewer tasks running, returned to its previous configuration. Result `success` |
| `service_credentials_refreshed` | `service`, id | The registry credential stored with a service was renewed |

| Detail key | On | Content |
|---|---|---|
| `trigger`, `reference` | `service_updated` | `update`; the reference as written in the service, cut to 400 characters |
| `image_before`, `image_after`, `digest_before`, `digest_after` | `service_updated` | The service's image text before and after, cut to 512 characters; the digest in it before, and the registry's digest that was sent |
| `credential_set_id`, `anonymous`, `credential_source`, `digest_pinned`, `changed`, `image_changed` | `service_updated` | The set sent, whether the pull was anonymous, `binding`, `true`, `image`, `true` |
| `failure_action`, `verify_seconds` | `service_updated` | The service's failure action (`pause` when unset) and the automation's window |
| `tasks_running_before`, `tasks_running_after` | `service_updated` | Running tasks before the update, and at the last count |
| `update_state` | `service_updated` | The last state read: `updating`, `paused`, `completed`, `rollback_started`, `rollback_paused`, `rollback_completed` or `other` |
| `verified`, `verify_failure` | `service_updated` | Whether the watch passed; the reason it did not. A successful row can carry `still_updating` or `not_observed` with `verified` false |
| `binding` | `service_updated` | `kept`, or `not_recorded` when it could not be written. Absent on a failed rollout |
| `name`, `version_before` | `service_updated`, `service_rolled_back`, `service_credentials_refreshed` | The service's name; the service's version before the action |
| `interrupted` | `service_updated` | `true` on the failure row of a run cancelled during the watch |
| `trigger`, `rollback_reason`, `reference`, `failed_digest` | `service_rolled_back` | `update`; `update_paused` or `tasks_not_running`; the reference; the digest that failed |
| `image_before`, `image_after`, `changed` | `service_rolled_back` | The image that failed and the image restored, cut to 512 characters; the categories the rollback changed |
| `trigger`, `provider`, `reference`, `credential_set_id`, `stack` | `service_credentials_refreshed` | `refresh`; `ecr`; the reference; the set sent; the stack's namespace when the service belongs to one |

## Health checker and stack restarter

| Action | Actor | Target | Written when |
|---|---|---|---|
| `container_restart_budget_exhausted` | `container-health-checker` | `container`, full id | A container used its budget. Result `failure`, reason `restart_budget_exhausted` |
| `container_restart_budget_released` | `container-health-checker` (automatic release, or a held container that is gone), or a user (manual release) | `container`, full id | A hold ended by release. Result `success`; `failure`, reason `not_held`, for a manual release of a container that is not held |

| Detail key | On | Content |
|---|---|---|
| `name`, `restarts`, `max_restarts`, `window_seconds` | `container_restart_budget_exhausted` | Container name, restarts counted, and the automation's budget |
| `name`, `released` | `container_restart_budget_released` | Container name; `automatic`, `manual` or `gone` |
| `rule_id`, `rule_name` | `container_restart_budget_released` | Also on a manual release |

- Restarts by `container-health-checker` and `stack-restarter` write `container_restarted` and `stack_restarted`. Keys: [Container events](Reference-Activity-Events-Containers#lifecycle), [Stack events](Reference-Activity-Events-Stacks#compose-stacks). `trigger` is `unhealthy` from the health checker and `schedule` from the stack restarter. `failing_streak` and `restarts_in_window` are written by the health checker.

## Host-side container changes

Rows written by `container-state-recorder` from an environment's Engine events stream, with category `automation`, actor type `subsystem`, no automation and no run. Target type `container`, target id the container's full 64-character id, result `success`. Nothing is recorded for an environment that is not watched, or in mode `health` of `DOCKMIN_ENGINE_EVENTS` ([Engine events](Reference-Limits-Environments#engine-events)).

| Action | Written when |
|---|---|
| `container_exited` | A container exits with a non-zero code, or is killed for lack of memory, and nothing asked it to stop |
| `container_unhealthy` | A container's health check turns `unhealthy` |
| `container_health_recovered` | A container this process recorded as `container_unhealthy` reports `healthy` |

| Detail key | On | Content |
|---|---|---|
| `name` | All | The container name, cut to 256 characters |
| `reference` | All | The image reference the Engine reports, cut to 512 characters |
| `exit_code` | `container_exited` | Integer 1 to 255. Left out when the Engine reports no code, a code above 255, or one that is not a number of at most three digits |
| `oom_killed` | `container_exited` | `true`, only when the Engine reported an out-of-memory kill within 60 s before the exit |
| `engine_time_nano` | All | The Engine's time of the event in nanoseconds. Left out when the event carries none |
| `suppressed` | All | Events of the same container and action held back by the [recording limit](#recording-limit) since the previous row. Present only when above zero |

### What is recorded

| Case | Recorded |
|---|---|
| A stop, restart, kill or forced removal through the Engine API, from dockmin, the Docker CLI or Swarm | No. The Engine sends `kill` before the exit, and a `kill` in the last 15 minutes marks the exit as requested |
| A process exit or an out-of-memory kill with no `kill` before it | `container_exited`, when the exit code is above `0`, or when no usable code is reported and an out-of-memory kill came first |
| An exit with code `0`, including one after an out-of-memory event | No |
| `health_status: unhealthy` | `container_unhealthy` |
| `health_status: healthy` for a container recorded unhealthy in this process | `container_health_recovered` |
| `health_status: healthy` for any other container, including every start | No |
| A recorded `container_exited`, or a `destroy` | Clears the container's unhealthy record, so no recovery follows |

### Recording limit

| Item | Behaviour |
|---|---|
| Window | One row for each container and action in 10 minutes. A Swarm task container counts under its service when the environment lists that service |
| Inside the window | The event writes no row and adds one to `suppressed`, which the next row after the window carries |
| Rate | At most 30 rows per environment per minute, and 64 waiting to be written |
| Over the rate or queue | The row is not written. `host_change_recording_capped` is logged with the count, at most once a minute |
| A crash-looping container | At most six rows an hour for each action |
| Suppressed or dropped unhealthy row | The container still counts as unhealthy, so its recovery is recorded |

### Limits of recording

- The unhealthy record is held in memory: 4,096 containers, oldest dropped first. A recovery across a dockmin restart, or for a dropped container, is not recorded.
- On connecting, the stream replays the last 60 s. Rows recorded in the last 180 s are not written again, but a replay overlapping a restart can add one row or count an event twice in `suppressed`.
- A `kill` with a signal that does not stop the container, followed by a crash within 15 minutes, is read as requested and not recorded.
- A `kill` older than the replay window when dockmin connects is not seen.
- Recording continues while automation is held after a restore.
- A row is notified as the types `container_exited`, `container_unhealthy` and `container_health_recovered` ([Event types](Administration-Notifications#further-event-types)).

## Webhooks

| Action | Actor | Target | Written | Detail keys |
|---|---|---|---|---|
| `webhook_token_rotated` | User, category `authentication` | `automation_rule`, the rule's id | `Rotate URL` is confirmed | `name`, `prefix` (new), `previous_prefix`. Failure reason `changed_since_review` |
| `webhook_token_revoked` | User, category `authentication` | `automation_rule`, the rule's id | `Revoke URL` is confirmed | `name`, `prefix`, `reason` (`manual`). Failure reason `changed_since_review` |

- `automation_rule_created` of a webhook automation adds `prefix`, the token prefix ([Automation](#automation)).
- A revoke that changes nothing records nothing.
- `webhook-receiver` writes `container_recreated`, `container_update_rolled_back`, `stack_redeployed`, `service_updated`, `service_rolled_back`, `service_force_updated`, `image_pulled` and `image_update_refused`, with actor the subsystem, the automation and the run, category `automation`. The keys are those of [Container updater](#container-updater), with `trigger` `webhook` and `webhook_action` `update` or `redeploy`.
- No row holds a token. A row names a token by its prefix.

## Templates

| Action | Detail key |
|---|---|
| `container_created` | `template`: `{catalogue id}:{template key}`, when the form was filled from a template the user could still use |
| `stack_created` | The same `template` key |

Opening, listing and searching templates writes no row. Rows for catalogue changes and fetches: [Administration events](Reference-Activity-Events-Administration#template-catalogues).

## Jobs and scheduler

Actions a run takes are attributed to the subsystem that owns the job. The scheduler is never recorded as an actor.

| Action | Actor | Target | Trigger | Detail keys |
|---|---|---|---|---|
| `scheduled_job_paused` | User | `scheduled_job` | A job without an automation is paused | `duration`, `paused_until` |
| `scheduled_job_resumed` | User | `scheduled_job` | A job without an automation is resumed | None |
| `scheduled_job_enabled` | User | `scheduled_job` | A job disabled after failures is enabled | None |
| `scheduled_job_disabled` | The owning subsystem, its automation and the run | `scheduled_job` | Automatic disable | `consecutive_failures`, `threshold`, `last_reason` |
| `subsystem_enabled` | User | `subsystem`, the name | The subsystem switch | `jobs`: the number of jobs |
| `subsystem_disabled` | User | `subsystem`, the name | The subsystem switch | `jobs` |
| `job_run_interrupted` | The owning subsystem, its automation and the run | `scheduled_job` | A run is interrupted. Result `failure` | `reason`, `trigger` |
| `automation_run_failed` | The owning subsystem, its automation and the run | `scheduled_job` | A run of an automation ended `failure`. Not written for a dry run | `reason`, `rule_id`, `rule_name` |
| `automation_run_partial` | The owning subsystem, its automation and the run | `scheduled_job` | A run of an automation ended `partial`. Not written for a dry run. Result `failure` | `reason`, `rule_id`, `rule_name` |
| `automation_run_succeeded` | The owning subsystem, its automation and the run | `scheduled_job` | A run of an automation ended `success` after attempting at least one action. Not written for a dry run. Raises the notification event of the same name | `attempted`: the number of actions attempted, `rule_id`, `rule_name` |
| `environment_unreachable` | `environment-snapshot-refresher`; no automation, no run | `environment` | An environment's status moved to `unreachable` | `previous_status`, `failed_stage` when one was recorded |
| `environment_reachable` | `environment-snapshot-refresher`; no automation, no run | `environment` | An environment's status moved to `reachable` | `previous_status`, `failed_stage` when one was recorded |

- Skipped runs, dry runs and successful runs that attempted nothing write no scheduler-level event. Their run record is the record. A successful run that attempted at least one action writes `automation_run_succeeded`.
- `job_run_interrupted` is written for subsystems that record events, and for a job whose subsystem is not available.
- The snapshot refresher writes an event only when an environment's status moves between `reachable` and `unreachable`. `notification-sender` writes one only for a message it could not deliver.
- A change that alters nothing, such as pausing a paused job again, records nothing.
- Rows written by other subsystems: `backup_uploaded` and `backup_remote_pruned` by `backup-syncer`, `activity_log_pruned` by `activity-log-pruner`, `activity_log_exported` by `activity-log-exporter`, `notification_delivery_failed` by `notification-sender` ([Administration events](Reference-Activity-Events-Administration)).

### Required events

Each subsystem declares when a run must have written at least one activity event for its own actions.

| Event policy | An event is required when |
|---|---|
| `per_action` (default) | The run attempted at least one action |
| `failures_only` | The outcome is `failure` or `partial` |
| `none` | Never. The snapshot refresher and `notification-sender` |

- A run that falls short fails with reason `no_activity_event`. The check applies in every configuration.
- Under `per_action`, a run that attempted nothing needs no event.

## See also

- [Activity events](Reference-Activity-Events)
- [Swarm events](Reference-Activity-Events-Swarm)
- [Automation](Operations-Automation)
- [Webhooks](Operations-Webhooks)
- [Jobs](Administration-Jobs)
- [Subsystems](Reference-Subsystems)
- [Troubleshooting automation](Troubleshooting-Automation)
