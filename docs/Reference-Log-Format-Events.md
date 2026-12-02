Every event dockmin writes to its own log, by area, with its level and fields. The `message` key of the line is the event name. The key layout of a line is on [Log format](Reference-Log-Format#application-log-lines).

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
| `rate_limit_not_enforced` | warning | `listener` |
| `webhook_refused` | warning | `counts`: the refused calls by answer since the last line. At most one line a minute |
| `response_send_stalled` | warning | `path`, `bytes_sent` |
| `response_cleanup_failed` | warning | `error` |
| `limit_response_render_failed` | error | `error` |
| `readiness_check_failed` | error | `check`, with a traceback |
| `unhandled_exception` | error | A traceback. The request id is on the line |
| `outbound_address_refused` | warning | `address` |
| `plain_listener_sign_in_refused` | warning | `path`, `method`. A guarded sign-in or setup path reached the plain listener ([HTTP modes](Reference-Deployment#http-modes)). Written only when `DOCKMIN_ACCESS_LOG` is `false` |
| `terminal_hangup_failed` | warning | `error`: the exception class of the failed hang-up at the end of a terminal session |
| `network_plugins_unread` | warning | `error`: the exception class of a failed or oversized read of a host's network plugins |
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
| `login_refused` `reason` | `locked_out` or `server_busy` |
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
| `job_run_failed` | error | A run raised an error | `run_id`, `job_id`, `error` (class name) |
| `subsystem_event_missing` | error | A run acted and recorded no required event | none |
| `scheduler_tick_failed` | error | A scheduling pass failed. The loop pauses 5 seconds and continues | none |
| `scheduler_job_failed`, `scheduler_job_unscheduled` | error | A job could not be served. After three failures in a row it is left without a next run | none |
| `scheduler_housekeeping` | info | The hourly pass removed runs or activity events | `runs_pruned`, `events_removed` |
| `run_pruning_failed` | error | A step of the hourly pass failed | none |

## Activity and object storage

| Event | Level | Written when | Fields |
|---|---|---|---|
| `activity_exported` | info | A download started | `user_id`, `filter_names`, `export_format` (`csv` or `ndjson`) |
| `activity_retention_pass` | info | A pass removed events | `removed`, `batches` |
| `retention_held_by_export` | info | The first unexported event by id is older than the cutoff | `watermark`, `oldest_unexported_at` (the time of that event) |
| `retention_scan_exhausted` | warning | A pass ended at 20 batches having removed nothing | `batches`, `scan_rows`, `cutoff` |
| `retention_anchor_limit` | warning | More than 50,000 anchors. Nothing was removed | `limit` |
| `retention_clock_jump` | warning | The cutoff moved more than 2 hours past the last accepted one | `accepted_cutoff`, `cutoff`, `limit_seconds` |
| `retention_failed` | error | A pass raised an error | none |
| `activity_log_object_exported` | info | An object was stored | `rule_id`, `rows`, `object_path` |
| `activity_event_write_failed` | error | An activity row could not be written | none |
| `object_storage_plaintext` | warning | A client was built for an `http` endpoint | `host` |
| `object_storage_tls_unverified` | warning | A client was built with `verify_tls` off | `host` |
| `object_storage_request_failed` | info | A request answered a non-2xx status or failed | `kind`, and `status`, `code` or `cause` |

## See also

- [Log format](Reference-Log-Format)
- [Configuration](Reference-Configuration)
- [Jobs](Administration-Jobs)
- [Activity](Administration-Activity)
- [Backups](Administration-Backups)
- [Object storage](Administration-Object-Storage)
