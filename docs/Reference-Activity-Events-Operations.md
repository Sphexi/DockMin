Activity actions of automations, container updater, health checker, webhooks, templates, jobs and the scheduler. Conventions, common detail keys and common failure reasons: [Activity events](Reference-Activity-Events).

## Automation

Events written by a run have the type's subsystem as actor, category `automation`, and carry `rule_id` and `rule_name` in their detail. The run is linked on the event. The scheduler is never the actor. Events stay readable after the automation is deleted; they no longer match the `rule_id` filter, and their `rule_id` and `rule_name` stay in `detail`. Parameters are never recorded: an automation update records `parameters_changed` `true`.

| Action | Actor | Target | Written when | Detail keys |
|---|---|---|---|---|
| `automation_rule_created` | User | `automation_rule` | An automation is created | `subsystem`, `name`, `schedule_kind`, `schedule_expression`, `time_zone`, `overrun_policy`; for `webhook-receiver`, `prefix`: the token prefix |
| `automation_rule_updated` | User | `automation_rule` | A save that changes something; an object added from its page | `name`, `old_name` after a rename, `name_changed`, `target_changed`, `parameters_changed`, `schedule_changed`, `overrun_changed`; `rule_disabled` `true` when the save disabled an enabled automation; `target_added` for an add from an object's page |
| `automation_rule_enabled` | User | `automation_rule` | Enable | `name`; `job_reenabled` `true` when a job disabled after failures was enabled again |
| `automation_rule_disabled` | User | `automation_rule` | Disable | `name` |
| `automation_rule_paused` | User | `automation_rule` | Pause | `name`, `duration` (`1h`, `4h`, `24h`, `7d`), `paused_until` |
| `automation_rule_resumed` | User | `automation_rule` | Resume of a paused automation | `name` |
| `automation_rule_deleted` | User | `automation_rule` | Delete | `subsystem`, `name`, `job_id`, `runs_deleted` |
| `job_run_requested` | User: an administrator, or the automation's owner | `scheduled_job` | `Run now` or `Dry run` | `subsystem`, `rule_name` for the job of an automation, `job_run_id`, `dry_run` |
| `container_log_exported` | `container-log-exporter`, with the automation and the run | See below | A failed export. Result `failure` only | See below |

- An object added to an enabled automation from its page records `target_changed` `true`, `target_added` (the object's name) and the other four `*_changed` keys `false`, with no `rule_disabled`. A refused add is a failure row that also carries `target_added`, with the reason `changed_since_review` or the reason the object no longer qualifies.
- Failure reasons: `changed_since_review` when the automation was written to after the confirmation page opened (enable, disable, update, delete, run); `rule_running` when a delete is refused because a run is in progress; `already_deleting`, `not_permitted` and `shutdown` as for [environments](Reference-Activity-Events-Usage#environments).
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
| `target_name`, `storage_status`, `storage_code` | A stop on the target, or a run that ended before examining anything. `target_name` when the target could be read, the others when the server answered |

## Container updater

Rows written by `container-updater` have actor the subsystem, category `automation`, `rule_id`, `rule_name` and the run. `webhook-receiver` writes the same rows ([Webhooks](#webhooks)). Rows for Compose and standalone objects:

| Action | Target | Written when |
|---|---|---|
| `image_pulled` | `image`, image id | A reference was pulled. A failed pull has no target |
| `container_recreated` | `container`, id of the original | A recreate, with its verification. Result `failure` when verification failed or a step failed |
| `container_update_rolled_back` | `container`, id of the original | A recreate failed. Result `success` when the original was restored, `failure` when it could not be |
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
| `stage` | `container_recreated` failure rows | The step that failed when it was not verification: `stop`, `rename`, `create` or `start` |
| `trigger`, `references_updated`, `updated_references` | `stack_redeployed` | `update`; the number of references that changed; the references, comma-separated, cut to 512 characters ending `and N more`. For a Swarm stack, distinct references with a newer image |
| `kind`, `remove_orphans` | `stack_redeployed` on a Swarm stack | `swarm`; always `false` |
| `remove_services`, `remove_networks`, `remove_configs`, `remove_secrets`, `create_services`, `create_networks`, `create_configs`, `create_secrets`, `drifted_services`, `unresolved_references` | `stack_redeployed` failure rows on a Swarm stack | The counts behind a refusal, when above zero |
| `trigger`, `replaced_at`, `replaced_target_type`, `replaced_target` | `image_removed` | `update_prune`; when the update was recorded; `container` or `stack`; the id of the new container or the name of the stack |
| `interrupted`, `settled_late` | `container_update_rolled_back` | `true`; `true` when the failure was settled after the cancelled request stopped waiting |
| `name`, `reference`, `image_before`, `image_after` | `container_update_rolled_back` | Container name and reference; the image ids before and after |
| `digest_after`, `failed_container_id`, `stage`, `verify_failure` | `container_update_rolled_back` | The digest deployed when known; the id of the removed new container; the step that failed (`verify`, `rename`, `create` or `start`); the verification failure |
| `reason`, `exit_code` | `container_update_rolled_back` | Why the update failed, such as `engine_rejected`, when the failed step was not verification; the exit code of the new container when it exited |
| `reason`, `message`, `kept_as`, `rollback_step` | `container_update_rolled_back` failure rows | `rollback_failed`; its text; the name the original was left under; the part of the rollback that failed (`remove_new`, `rename_original` or `start_original`) |
| `name`, `reference`, `refused` | `image_update_refused` | Container or stack name; the reference, or the references joined by commas; `reference=reason` pairs, comma-separated, cut to 400 characters |

- A refusal of a Swarm stack redeploy records a failure with the reason and the counts: [Stack events](Reference-Activity-Events-Stacks#swarm-deployment-outcomes).
- `container_recreated` failure rows and `container_update_rolled_back` also carry what the new container reported before it was removed: its [health evidence](Reference-Activity-Events-Host-Changes#health-evidence) when the health check failed, `restart_count` and `start_error` when it exited.
- Contention writes no event.

## Container updater services

Rows `container-updater` writes for Swarm services.

| Action | Target | Written when |
|---|---|---|
| `service_updated` | `service`, id | A service moved to a newer digest, with its verification. Result `failure` when the rollout failed |
| `service_rolled_back` | `service`, id | A service whose update paused, or left fewer tasks running, returned to its previous configuration. Result `failure` when the rollback was refused, skipped or failed |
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
| `reason`, `message` | `service_rolled_back` failure rows | Why the rollback did not run or failed, such as `no_previous_spec`, `changed_since_review`, `object_busy` or `suppressed`; its text |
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
| [Health evidence](Reference-Activity-Events-Host-Changes#health-evidence), `cause_event_id` | `container_restart_budget_exhausted` of an unhealthy container | The failed check; the event of the unhealthy turn, when it was recorded |
| `name`, `released` | `container_restart_budget_released` | Container name; `automatic`, `manual` or `gone` |
| `rule_id`, `rule_name` | `container_restart_budget_released` | Also on a manual release |

- Restarts by `container-health-checker` and `stack-restarter` write `container_restarted` and `stack_restarted`. Keys: [Container events](Reference-Activity-Events-Containers#lifecycle), [Stack events](Reference-Activity-Events-Stacks#compose-stacks). `trigger` is `unhealthy` from the health checker and `schedule` from the stack restarter. The other keys of a restart by the health checker are with them.

## Webhooks

| Action | Actor | Target | Written | Detail keys |
|---|---|---|---|---|
| `webhook_token_rotated` | User, category `authentication` | `automation_rule`, the rule's id | `Rotate URL` is confirmed | `name`, `prefix` (new), `previous_prefix`. Failure reason `changed_since_review` |
| `webhook_token_revoked` | User, category `authentication` | `automation_rule`, the rule's id | `Revoke URL` is confirmed | `name`, `prefix`, `reason` (`manual`). Failure reason `changed_since_review` |

- `automation_rule_created` of a webhook automation adds `prefix`, the token prefix ([Automation](#automation)).
- A revoke that changes nothing records nothing.
- `webhook-receiver` writes `container_recreated`, `container_update_rolled_back`, `stack_redeployed`, `service_updated`, `service_rolled_back`, `service_force_updated`, `image_pulled` and `image_update_refused`, with actor the subsystem, the automation and the run, category `automation`. The keys are those of [Container updater](#container-updater), with `trigger` `webhook` and `webhook_action` `update` or `redeploy`. `container_update_rolled_back` carries neither of the two.
- A webhook with action `sync` writes `stack_redeployed` with `trigger` `git` and no `webhook_action` ([Git-backed stacks](Reference-Activity-Events-Stacks#git-backed-stacks)).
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
| `scheduled_job_paused` | User | `scheduled_job` | A job without an automation is paused | `subsystem`, `duration`, `paused_until` |
| `scheduled_job_resumed` | User | `scheduled_job` | A job without an automation is resumed | `subsystem` |
| `scheduled_job_enabled` | User | `scheduled_job` | A job disabled after failures is enabled | `subsystem`, and `rule_name` for the job of an automation |
| `scheduled_job_disabled` | The owning subsystem, its automation and the run | `scheduled_job` | Automatic disable | `consecutive_failures`, `threshold`, `last_reason` |
| `scheduled_job_unscheduled` | The owning subsystem and its automation; no run | `scheduled_job` | The scheduler left an enabled job with no next run. Result `failure` | `reason` (`serve_failed`, `schedule_invalid`, `schedule_exhausted`), `message`, `due_at`, `error` (class name, for `serve_failed`), `rule_id`, `rule_name` |
| `subsystem_enabled` | User | `subsystem`, the name | The subsystem switch | `jobs`: the number of jobs |
| `subsystem_disabled` | User | `subsystem`, the name | The subsystem switch | `jobs` |
| `job_run_interrupted` | The owning subsystem, its automation and the run | `scheduled_job` | A run is interrupted. Result `failure` | `reason`, `message` (with the last heartbeat when the process stopped), `trigger` |
| `automation_run_failed` | The owning subsystem, its automation and the run | `scheduled_job` | A run of an automation ended `failure`. Not written for a dry run | `reason`, `message`, `rule_id`, `rule_name` and the [run keys](#run-keys) |
| `automation_run_partial` | The owning subsystem, its automation and the run | `scheduled_job` | A run of an automation ended `partial`. Not written for a dry run. Result `failure` | `reason`, `message`, `rule_id`, `rule_name` and the [run keys](#run-keys) |
| `automation_run_succeeded` | The owning subsystem, its automation and the run | `scheduled_job` | A run of an automation ended `success` after attempting at least one action. Not written for a dry run. Raises the notification event of the same name | `attempted`: the number of actions attempted, `rule_id`, `rule_name` and the [run keys](#run-keys) |
| `environment_unreachable` | `environment-snapshot-refresher`; no automation, no run | `environment` | An environment's status moved to `unreachable` | `previous_status`, `failed_stage` and `message` when recorded |
| `environment_reachable` | `environment-snapshot-refresher`; no automation, no run | `environment` | An environment's status moved to `reachable` | `previous_status`, `unreachable_seconds`: the time since the host last answered |

- Skipped runs, dry runs and successful runs that attempted nothing write no scheduler-level event. Their run record is the record. A successful run that attempted at least one action writes `automation_run_succeeded`.
- `job_run_interrupted` is written for subsystems that record events, and for a job whose subsystem is not available.
- The snapshot refresher writes an event only when an environment's status moves between `reachable` and `unreachable`. `notification-sender` writes one only for a message it could not deliver.
- A change that alters nothing, such as pausing a paused job again, records nothing.
- Rows written by other subsystems: `backup_uploaded` and `backup_remote_pruned` by `backup-syncer`, `activity_log_pruned` by `activity-log-pruner`, `activity_log_exported` by `activity-log-exporter`, `notification_delivery_failed` by `notification-sender` ([Administration events](Reference-Activity-Events-Administration)).

### Run keys

| Detail key | Content |
|---|---|
| `trigger` | What started the run: `schedule`, `catch_up`, `queued`, `manual` or `webhook` |
| `done`, `done_names` | How many objects the run acted on, and their names |
| `failed`, `failed_names` | How many objects failed, and their names, each with its reason: `web (unreachable)` |
| `matched` | How many objects the target matched, for types that count them |
| `unhealthy` | `container-health-checker`: how many of those were unhealthy |

- Names are comma-separated, sorted and cut to 512 characters ending `and N more`.
- A count or list of nothing is left out.
- `done` and `failed` are on runs of the types that act on several objects. A run that failed before it examined an object has `reason` and `message` only.
- The names are on the event, which administrators read. The run's own detail, which the automation's owner reads, holds counts ([Visibility](Operations-Automation-Per-Object-Panel#visibility)).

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

- [Host-side container changes](Reference-Activity-Events-Host-Changes)
- [Activity events](Reference-Activity-Events)
- [Swarm events](Reference-Activity-Events-Swarm)
- [Automation](Operations-Automation)
- [Webhooks](Operations-Webhooks)
- [Jobs](Administration-Jobs)
- [Subsystems](Reference-Subsystems)
- [Troubleshooting automation](Troubleshooting-Automation)
