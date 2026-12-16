Events dockmin writes to its own log, by area, with its level and fields. The `message` key of the line is the event name. The key layout of a line is on [Log format](Reference-Log-Format#application-log-lines).

## Startup and configuration

| Event | Level | Fields |
|---|---|---|
| `startup_check_failed` | error, warning | `check`, `problem`, `remedy`, `fatal`, `during` |
| `configuration_invalid` | error | `problem` |
| `tls_certificate_expiring` | warning | `days_left`, `subject`, `not_before`, `not_after` |
| `tls_certificate_invalid_now` | warning | `state`, `subject`, `not_before`, `not_after` |
| `tls_certificate_self_signed` | info | `sha256_fingerprint`, `not_after`, `generated`, `reason` |
| `encryption_key_generated` | warning | `key_file`, `key_fingerprint`, `note` |
| `encryption_key_loaded` | info | `key_version`, `key_fingerprint` |
| `encryption_key_file_permissions` | warning | `key_file`, `mode` |
| `data_directory_not_mounted` | warning | `path`, `note` |
| `data_dir_writable_by_others` | warning | `path` |
| `instance_already_running` | error | `path` |
| `instance_lock_failed` | error | `path`, `errno` |
| `instance_lock_unsafe` | error | `path` |
| `instance_lock_unavailable` | warning | none |
| `migration_applied` | info | `migration` |
| `compose_detected` | info | `version` |
| `compose_binary_not_found`, `compose_binary_untrusted` | warning | `path` on the untrusted line |
| `compose_below_floor` | warning | `installed`, `required` |
| `compose_version_unreadable` | warning | `error` |
| `buildx_binary_untrusted`, `buildx_binary_unusable` | warning | `path` |
| `cookie_secure_disabled` | warning | none |
| `application_started` | info | `version`, `revision`, `instance_name`, `http_mode`, `https_port`, `http_port`, `access_log` |
| `application_stopped` | info | none |
| `shutdown_step_failed` | error | `step`, `error` |
| `shutdown_step_timed_out` | error | `step`, `seconds` |
| `shutdown_work_abandoned` | warning | `sections`, `count` |
| `shutdown_work_unrecorded` | error | `section`, `error` |
| `shutdown_forced` | error | `seconds` |
| `database_sessions_abandoned` | warning | `count` |
| `open_recreates_found` | warning | `count` |
| `open_recreates_pass_failed` | error | `error` |
| `updater_holds_not_checked` | warning | `environment_id`, `error` |
| `open_recreate_not_settled`, `open_recreate_host_unavailable` | error, warning | `environment_id`, `container_id`, `error` |

## Application started

`application_started` is written once, when the application has finished starting.

| Field | Type | Content |
|---|---|---|
| `version` | string | The product version |
| `revision` | string or `null` | The 40-character commit the image was built from, read from the revision file in the image. `null` when the file is absent, unreadable, or not 40 lowercase hexadecimal characters |
| `instance_name` | string | `DOCKMIN_INSTANCE_NAME` |
| `http_mode` | string | The plain listener's effective mode: `serve`, `redirect` or `off` ([HTTP modes](Reference-Deployment#http-modes)) |
| `https_port` | integer or `null` | The HTTPS listener's port. `null` when TLS is off |
| `http_port` | integer or `null` | The plain listener's port. `null` when `http_mode` is `off` |
| `access_log` | boolean | The value of `DOCKMIN_ACCESS_LOG` |

## Requests and limits

| Event | Level | Fields |
|---|---|---|
| `concurrency_limit_reached` | warning | `limit` |
| `rate_limit_exceeded` | warning | `enforced` |
| `rate_limit_not_enforced` | warning | `listener`: `http`, `https` or `both`. Written at the start when neither `DOCKMIN_TRUSTED_PROXIES` nor `DOCKMIN_DIRECT_CLIENTS` turns per-address limits on |
| `webhook_refused` | warning | `counts`: the refused calls by answer since the last line. At most one line a minute |
| `response_send_stalled` | warning | `path`, `bytes_sent` |
| `response_cleanup_failed` | warning | `error` |
| `limit_response_render_failed` | error | `error` |
| `readiness_check_failed` | error | `check`, `exception` |
| `unhandled_exception` | error | `exception`. The request id is on the line |
| `outbound_address_refused` | warning | `address` |
| `plain_listener_sign_in_refused` | warning | `path`, `method`. A guarded sign-in or setup path reached the plain listener ([HTTP modes](Reference-Deployment#http-modes)). Written only when `DOCKMIN_ACCESS_LOG` is `false` |
| `terminal_hangup_failed` | warning | `error`: the exception class of the failed hang-up at the end of a terminal session |
| `network_plugins_unread` | warning | `error`: the exception class of a failed or oversized read of a host's network plugins |
| `git_fetch_failed` | warning | `code`: the `git_*` code of a failed fetch of a Git repository ([Git sources](Troubleshooting-Stacks-Git)). Never the repository's text or the token |
| `access_refused` | info | A request answered `403` or `404`, which writes no activity row |
| `http_request`, `websocket_connection` | info | Written only when `DOCKMIN_ACCESS_LOG` is `true`: [Access log lines](Reference-Log-Format#access-log-lines) |

## Sign-in and access platform

| Event | Level | Condition | Fields |
|---|---|---|---|
| `login_succeeded` | info | A sign-in succeeded | `user_id`, `username`, `address`, `method` |
| `login_failed` | warning | A sign-in was judged and failed | `user_id`, `reason`, `address`, `method`. A password sign-in adds `username` when `user_id` is set |
| `login_refused` | warning | A sign-in was refused before the password was judged | `reason`, `address`, `method`. `user_id` and `username` are added when the submitted name belongs to an account |
| `logout_succeeded` | info | A user signed out, or an access platform sign-in ended | `user_id`, `username`, `address`, `method`. An ended access platform sign-in adds `reason` |
| `jwt_refused` | warning | An access platform token was refused | `reason`. At most one line a minute for each reason |
| `jwt_verifier_failed` | error | The token verifier failed | `reason`: `verifier_error_` and the exception class. At most one line a minute for each reason |
| `jwks_fetch_failed` | warning | The signing keys could not be fetched | `reason` |

| Field | Values |
|---|---|
| `method` | `password` or `jwt` |
| `login_failed` `reason`, password sign-in | `unknown_user`, `bad_password`, `account_disabled` or `password_sign_in_disabled`. `user_id` is `null` for `unknown_user` |
| `login_failed` `reason`, access platform sign-in | `jwt_unlinked`, `jwt_account_disabled`, `jwt_username_invalid` or `jwt_username_taken`. `user_id` is set when the account is known. The line carries no `username` |
| `login_refused` `reason` | `locked_out` or `server_busy`. One line a minute for each address and reason |
| `logout_succeeded` `reason`, ended access platform sign-in | `platform_assertion_ended` or `platform_identity_changed` |

- `username` is the account's stored name, read by `user_id`. The name typed on the sign-in form is never logged.
- An attempt on a name that belongs to no account logs `reason`, `address` and `method` only, and for `login_failed` a `null` `user_id`.
- `address` is the client address after the trusted proxy headers are applied ([Reverse proxy](Getting-Started-Installation-Reverse-Proxy)).
- The `request_id` of the request is on each line. The activity rows of the same request carry the same id.
- A token value is never logged ([Security](Reference-Security#access-platform-tokens)). The reasons of `jwt_refused` are in [Teams and users](Usage-Teams-and-Users).

## Instance identity and restart

| Event | Level | Fields |
|---|---|---|
| `self_identity_resolved` | info | `source`, `verified_environments`, `restartable`, `unreadable_environments` |
| `self_identity_resolution_failed`, `self_identity_probe_failed` | warning | `error` |
| `instance_restart_failed` | error | `environment_id`, `error` |
| `instance_restart_sent` | info | `environment_id`, `error` |
| `instance_restart_unconfirmed` | warning | `environment_id`, `error` |

## Backups and restore

| Event | Level | Fields |
|---|---|---|
| `backup_archive_produced` | info | `size_bytes`, `schema_version`, `key_version`, `members` |
| `backup_archive_stored` | info | `object_path`, `size_bytes` |
| `backup_multipart_abort_failed` | warning | `kind` |
| `backup_secret_unreadable` | error | `locations` |
| `backup_key_material_found` | error | `member` |
| `backup_production_failed` | error | `error` |
| `backup_administrators_truncated` | warning | `limit` |
| `backup_record_write_failed` | error | `error` |
| `product_version_unknown` | warning | none |
| `restore_swap_paths` | info | `live_paths`, `previous_path`, `staged_path` |
| `restore_step_failed` | error | `step`, `error` |
| `restore_fetch_failed` | error | `error` |
| `restore_database_findings` | error | `findings` |
| `restore_schema_mismatch` | error | `objects` |
| `restore_swap_interrupted`, `restore_stop_failed`, `restore_restart_failed`, `restore_row_write_failed`, `restore_cleanup_failed`, `restore_sweep_failed` | error | `error` |
| `restore_requests_not_drained` | warning | `requests` |
| `restore_failed_unrecoverable` | error | `locations`, `reason`, `error` |
| `restore_previous_data_present` | warning | `path` |
| `offline_page_render_failed` | error | `error` |

## Jobs and scheduler

| Event | Level | Trigger | Fields |
|---|---|---|---|
| `scheduler_recovered` | info | The start-up sweep finished | `interrupted`, `gated`, `revived` |
| `scheduler_subsystem_unavailable` | warning | A job's subsystem has no implementation in this build | `subsystem` |
| `scheduled_job_disabled` | warning | A job was disabled after repeated failures | none |
| `job_run_failed` | error | A run raised an error | `run_id`, `job_id`, `error` (class name), `exception` |
| `subsystem_event_missing` | error | A run acted and recorded no required event | none |
| `scheduler_tick_failed` | error | A scheduling pass failed. The loop pauses 5 seconds and continues | none |
| `scheduler_job_failed`, `scheduler_job_unscheduled` | error | A job could not be served. After three failures in a row it is left without a next run | none |
| `scheduler_job_busy` | warning | The database stayed busy while a job was served. The job stays due | `job_id` |
| `scheduler_job_rearmed` | info | The hourly pass gave a job without a next run one | `job_id` |
| `scheduler_job_rearm_failed`, `job_rearm_failed` | error | The hourly pass could not schedule one job, or any job, again | `job_id` for one job, `error` (class name) |
| `updater_hold_write_failed` | error | A hold of an updating automation could not be stored, so its next run may try the object again | `rule_id`, `environment_id`, `target_type`, `target_id`, `kind`, `error` (class name) |
| `scheduler_job_unscheduled_unrecorded` | error | A job was left without a next run and its activity row could not be written | `job_id`, `error` (class name) |
| `scheduler_housekeeping` | info | The hourly pass removed runs or activity events, or scheduled jobs again | `runs_pruned`, `events_removed`, `jobs_rearmed` |
| `run_pruning_failed` | error | A step of the hourly pass failed | none |

## Engine events

| Event | Level | Written when | Fields |
|---|---|---|---|
| `engine_events_started` | info | A watcher opened an environment's Engine events stream | `environment_id` |
| `engine_events_stopped` | info | A watcher's stream ended | `environment_id` |
| `engine_events_failed` | warning | A watcher failed. It restarts after 60 s, doubling to 15 minutes | `environment_id`, `error` (class name) |
| `engine_events_capacity` | warning | More environments are wanted than the 128 watched. Once until the count falls within the cap | `max_watched` |
| `engine_events_reconcile_failed` | error | Reading the set of environments to watch failed. The pass repeats after 60 s | `error` |
| `engine_event_consumer_failed` | warning | A consumer of the events raised. The stream continues. At most one line a minute for each consumer and environment | `consumer`, `error`, `suppressed`: the failures since the last line |
| `engine_events_health_queue_full` | warning | The health checker's queue of 64 events for an environment was full and an event was dropped. At most one line a minute | `environment_id` |
| `engine_events_health_expedite_failed` | warning | Moving a health automation's next run forward failed | `environment_id`, `error` |
| `snapshot_poke_failed` | warning | Requesting a snapshot refresh after events failed | `environment_id`, `exception` |
| `host_change_recording_capped` | warning | Host-change rows were dropped over the rate or queue limit. At most one line a minute | `environment_id`, `dropped` |
| `host_change_record_failed` | warning | A host-change row could not be written | `environment_id`, `action`, `error` |
| `host_change_replay_read_failed` | warning | The rows recorded in the last 180 s could not be read on connecting, so a replay may record a row twice | `environment_id`, `error` |
| `host_change_inspect_failed` | warning | A container could not be read for an unexpected reason after it turned unhealthy or exited. The row is written with `health_unavailable` `read_failed` | `environment_id`, `error` |
| `host_change_cause_read_failed` | warning | The event that led to a recovery could not be read. The row is written without `cause_event_id` | `environment_id`, `error` |
| `host_change_services_read_failed` | warning | The environment's Swarm services could not be listed, so task containers are limited by container instead of service | `environment_id`, `error` |

- Event stream losses of a host are logged as `events stream lost` and `events stream refused` with `environment_id` and `reason`. The stream reconnects from 1 s doubling to 60 s.
- Renamed health checker events, which now cover the environment's stream whether or not a health automation uses it:

| Old name | New name |
|---|---|
| `health_watch_started` | `engine_events_started` |
| `health_watch_stopped` | `engine_events_stopped` |
| `health_watch_capacity` | `engine_events_capacity` |
| `health_watch_failed` | `engine_events_failed` |
| `health_watch_reconcile_failed` | `engine_events_reconcile_failed` |
| `health_watch_expedite_failed` | `engine_events_health_expedite_failed` |
| `health_watch_unavailable` | `engine_events_failed` with `error` `EnvironmentUnavailable` |
- Limits and behaviour: [Engine events](Reference-Limits-Environments#engine-events), [Host-side container changes](Reference-Activity-Events-Host-Changes#host-side-container-changes).

## Activity and object storage

| Event | Level | Written when | Fields |
|---|---|---|---|
| `activity_recorded` | info | A subsystem wrote an activity row | `event_id`, `action`, `result`, `subsystem`, `target_type`, `target_name` (`null` when the row has no name), `environment_id`, `summary` |
| `activity_exported` | info | A download started | `user_id`, `filter_names`, `export_format` (`csv` or `ndjson`) |
| `activity_retention_pass` | info | A pass removed events | `removed`, `batches` |
| `retention_held_by_export` | info | The first unexported event by id is older than the cutoff | `watermark`, `oldest_unexported_at` (the time of that event) |
| `retention_scan_exhausted` | warning | A pass ended at 20 batches having removed nothing | `batches`, `scan_rows`, `cutoff` |
| `retention_anchor_limit` | warning | More than 50,000 anchors. Nothing was removed | `limit` |
| `retention_clock_jump` | warning | The cutoff moved more than 2 hours past the last accepted one | `accepted_cutoff`, `cutoff`, `limit_seconds` |
| `retention_failed` | error | A pass raised an error | none |
| `activity_log_object_exported` | info | An object was stored | `rule_id`, `rows`, `object_path` |
| `notification_delivery_error` | error | A delivery failed in an unexpected way. It counts as an attempt with the code `protocol` | `error` |
| `activity_event_write_failed` | error | An activity row could not be written | none |
| `object_storage_plaintext` | warning | A client was built for an `http` endpoint | `host` |
| `object_storage_tls_unverified` | warning | A client was built with `verify_tls` off | `host` |
| `object_storage_request_failed` | info | A request answered a non-2xx status or failed | `kind`, and `status`, `code` or `cause` |

- `activity_recorded` is written once the row is committed. Its `summary` holds no command output. Rows of users and sign-ins write none.
- A line about an unexpected error also carries `exception` ([Unexpected errors](Reference-Log-Format#unexpected-errors)).

## See also

- [Log format](Reference-Log-Format)
- [Configuration](Reference-Configuration)
- [Jobs](Administration-Jobs)
- [Activity](Administration-Activity)
- [Backups](Administration-Backups)
- [Object storage](Administration-Object-Storage)
