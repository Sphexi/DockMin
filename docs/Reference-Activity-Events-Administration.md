Activity actions of registries, template catalogues, object storage, backups, restore, encryption, the instance, the activity log and notifications. Conventions, common detail keys and common failure reasons: [Activity events](Reference-Activity-Events).

## Registries

Actor type `user`, category `user_action`. Target type `registry_credential`, the set's id as target id.

| Action | Written when | Detail keys |
|---|---|---|
| `registry_credential_created` | A credential set is added | `name`, `provider`, `address`, `authentication_enabled`, `verify_tls`, `ca_bundle` (whether a bundle is stored), `duplicates` |
| `registry_credential_updated` | A set is saved with a change | `name`, `changed`, `secret_replaced`, `duplicates`, `seeded_default_cleared`; when the address changed: `address`, `bindings_marked_missing`, and `default_cleared` if the set was the default |
| `registry_credential_deleted` | A set's deletion is confirmed | `name`, `provider`, `address`, `bindings_marked_missing` |
| `registry_credential_default_set` | `Make the default` is chosen | `name`, `address` |
| `registry_credential_default_cleared` | `Clear the default` is chosen | `name`, `address` |
| `registry_credential_tested` | `Test connection` is chosen | `address`, `passed`, `failed_stage`, `duration_ms` |
| `registry_credential_environment_granted` | `Grant to environment` is chosen | `environment_name`; the entry is scoped to the environment |
| `registry_credential_environment_revoked` | `Remove environment` is confirmed | `environment_name`; the entry is scoped to the environment |
| `registry_credential_access_granted` | `Grant to user or team` is chosen | `grantee_kind` (`user` or `team`), `grantee_name` |
| `registry_credential_access_revoked` | `Remove access` is confirmed | `grantee_kind`, `grantee_name` |

- `changed` lists the fields that differ from `name`, `provider`, `address`, `authentication`, `username`, `extras`, `verify_tls`, `ca_bundle`.
- `seeded_default_cleared` is `true` only when the edit removed the `Added with this instance` mark. An edit that turns authentication on or changes the provider or the address of such an entry removes the mark; a name or TLS edit keeps it.
- `duplicates` is the number of duplicate sets.
- `failed_stage` is one of `credential_exchange`, `dns`, `tcp`, `tls_handshake`, `certificate`, `registry_api`, `authentication`, or null when the test passed.
- Each binding moved to `credential_missing` also gets an `image_binding_credential_missing` row ([Usage events](Reference-Activity-Events-Usage#images)).
- A deletion refused because the number of bound images changed since the confirmation is a failure with reason `bindings_changed`.
- A save with no change writes no row. A default flag set or cleared when it was already so writes no row.
- An environment created afterwards records `registry_grants` in its `environment_created` row: the entries granted at creation.
- The two entries a new instance starts with are created with the database and write no row.
- The registry user name, the secret, the registry token and the CA bundle are never recorded. An entry with authentication off stores none.

## Template catalogues

Actor type `user` (an administrator). Category `user_action`. Target type `template_catalogue`, the catalogue's id as the target id, shown as text. No environment.

| Action | Written by | Detail keys |
|---|---|---|
| `template_catalogue_created` | Add | `name`, `kind`, `url_host` |
| `template_catalogue_updated` | Edit that changed a field, and Disable | `name`, `kind`, `url_host`, `changed`; an edit adds `content_discarded` |
| `template_catalogue_refreshed` | Enable and fetch, and Refresh, for success and for failure | `name`, `kind`, `url_host`, `trigger`; success adds `entry_count`, `skipped`, `skipped_total`, `content_changed`; a failure row carries `reason` and `message` |
| `template_catalogue_deleted` | Delete | `name`, `kind`, `url_host`, `entry_count` |

- `changed` lists the changed fields, comma-separated: `name`, `kind`, `url`, or `is_enabled` for a disable.
- `content_discarded` is `true` when a new kind or address discarded the templates and disabled the catalogue.
- `trigger` is `enable` or `refresh`. `skipped` is `reason=count` pairs, comma-separated, cut to 500 characters. `reason` is a fetch failure code.
- Rows name the catalogue's host and port (`url_host`) and never hold its address. A failure row holds the product text of the failure code, never text from the remote server.
- An edit that changes nothing writes no row.
- `container_created` and `stack_created` carry `template` when the form was filled from a template ([Operations events](Reference-Activity-Events-Operations#templates)).

## Object storage

Category `user_action`, target type `object_storage_target`, target id the target's id.

| Action | Written |
|---|---|
| `object_storage_target_created` | A target is created |
| `object_storage_target_updated` | A save changed something |
| `object_storage_target_deleted` | A target is deleted |
| `object_storage_target_tested` | A connection test ran |

| Detail key | On | Content |
|---|---|---|
| `name`, `endpoint_host`, `bucket`, `use_path_style`, `verify_tls`, `ca_bundle_set`, `backup_prefix`, `activity_log_prefix`, `retention_count` | All but `_tested` | The target's fields. `endpoint_host` is the host and port |
| `changed` | `_updated` | Names of the fields that changed, comma-separated |
| `secret_replaced` | `_created`, `_updated` | `true` when a secret was entered |
| `passed`, `failed_stage`, `storage_status`, `storage_code`, `duration_ms` | `_tested` | The result; the first failed stage; the status and code of that failure |

- A save that changes nothing writes no row.
- A refused deletion of a referenced target is a failure row with reason `target_in_use`.
- No row holds the secret, the access key ID, certificate text or text from the server.
- Rows written by the rules that send to a target: [Backups and restore](#backups-and-restore) and [Activity log](#activity-log).

## Backups and restore

Backup rows: category `automation` for `backup-syncer`, with the rule and the run, target type `object_storage_target`, target id the target's id, no environment.

| Action | Result | Written | Detail keys |
|---|---|---|---|
| `backup_downloaded` | `success` | After production succeeds and before the first byte, with one backup record | `archive_sha256`, `size_bytes`, `schema_version`, `key_version`, `key_fingerprint`, `backup_record_id` |
| `backup_downloaded` | `failure` | When production fails, with one failed backup record | `reason`, `message` |
| `backup_uploaded` | `success` | An archive was stored | `object_path`, `size_bytes`, `archive_sha256`, `schema_version`, `key_version`, `key_fingerprint`, `target_name`, `backup_record_id`, `multipart`, `parts` |
| `backup_uploaded` | `failure` | The run stopped before or during the upload | `reason`, `message`, `stage` (`produce` or `upload`), `target_name`, `object_path` when known, `storage_status`, `storage_code` when the server answered |
| `backup_remote_pruned` | `success` | A retention pass deleted at least one archive | `target_name`, `folder_path` (with a trailing slash), `retention_count`, `deleted`, `deleted_paths`, `deleted_paths_truncated`, `kept`, `other_objects` |
| `backup_remote_pruned` | `failure` | The listing or a deletion failed | The keys above, `reason`, `message`, and `storage_status`, `storage_code` when the server answered |

- `backup_downloaded`: category `user_action`, actor the administrator, target type `backup`, target id the id of the backup record, no environment. A failure row has a target id only when its failed record was written. A request refused as busy writes no row and no record.
- `deleted_paths` holds names relative to the folder, comma-separated, at most 20 names and 480 characters; `deleted_paths_truncated` is `true` when more were deleted.
- A retention pass that deleted nothing and did not fail writes no row.
- A failed run writes a failed backup record when the target was read.
- `multipart` is `true` and `parts` is the part count for an archive over 64 MiB; otherwise `multipart` is `false` and `parts` is `1`.

Restore rows: target type `instance`, no target id, category `user_action`.

| Action | Result | Log | Detail keys |
|---|---|---|---|
| `instance_restore_started` | `success` | Live | `restore_id` |
| `instance_restore_key_rejected` | `failure` | Live | `reason`, `message`, `restore_id`, `stage`, `archive_created_at`, `archive_schema_version` |
| `instance_restore_failed` | `failure` | Live | The same keys, and `source` |
| `instance_restored` | `success` | Restored | `archive_sha256`, `archive_created_at`, `archive_product_version`, `archive_schema_version`, `schema_version`, `key_version`, `key_fingerprint`, `key_changed`, `previous_path`, `operator_username`, `source`; for `object_storage` also `object_storage_target_id` and `object_path` |
| `encryption_key_changed` | `success` | Restored | `key_version_before`, `key_version_after`, `key_fingerprint_before`, `key_fingerprint_after`, `values_resealed`. Written only when re-sealed |
| `instance_automation_resumed` | `success` | Restored | None |

| `source` value | Where the archive came from |
|---|---|
| `upload` | Uploaded in the web interface |
| `object_storage` | Fetched from a bucket. `instance_restore_failed` carries `source` only |
| `operator_command` | The command-line restore. The row is written in the restored database only |

- `stage` is the step the restore had reached: `gate`, `upload`, `key`, `verify`, `stage`, `migrate`, `decrypt`, `swap` or `restart`.
- The actor of `instance_restored` is the operator, who must exist in the restored database. The actor of `instance_restore_failed` is the administrator who began the restore, except for `cancelled`, where it is the administrator who cancelled. `reason` is a restore check or ending reason ([Troubleshooting backups and restore](Troubleshooting-Backups-and-Restore)).
- The live log is moved aside by a successful restore: the log that holds `instance_restore_started` is readable in the previous data only.
- After a restore the log's id counter continues 1,000,000,000 above the larger of the archive's and the replaced log's highest id.
- None of these rows holds a key, a secret, an access key id or text from a server.

## Encryption

Actor: the administrator. Target type `instance`, no target id. Category `user_action`.

| Action | Result | Written when | Detail keys |
|---|---|---|---|
| `encryption_values_checked` | `success`, `failure` | A check ended | `checked`, `corrupt`, `unparseable`; on failure `reason` |
| `encryption_rekey_requested` | `success`, `failure` | A re-encryption was admitted, before any value is rewritten; or was refused | `key_version`, `values_below_current`; on failure `reason`, `message` |
| `encryption_rekey_completed` | `success`, `failure` | A re-encryption ended | `key_version`, `rewritten`, `checked`, `unreadable`, `corrupt`, `unparseable`, `remaining_below_current`, `duration_ms`; on failure `reason` |

- `checked` counts the values at the current key version that opened. `corrupt` counts values that do not open with the current key, `unparseable` values that are not shaped like ciphertext, `unreadable` values below the current version that no loaded key opens.
- `encryption_rekey_completed` is a `success` when every stored secret is at the current version and every value opened. Otherwise it is a `failure` with `reason` `values_unreadable` or `interrupted`.
- A refused start of a re-encryption records `reason` `EncryptionConflict` (another operation holds the instance, nothing needs rewriting, or the counts changed) or `ValidationFailed` (the box was not ticked), and `message` as the text shown to the administrator.
- No row holds a key, a secret or a value's text. Locations of values that did not open are on the run page only.
- Key generation writes no row: `encryption_key_generated` is a log line.

| Log line | Level | When |
|---|---|---|
| `encryption_key_generated` | warning | A key file was created |
| `encryption_key_loaded` | info | Every start, once for each key version held |
| `encryption_key_file_permissions` | warning | The generated key file has group or other permission bits |
| `unreadable_secret_values` | error | A secret column holds a value that is not ciphertext |
| `data_directory_not_mounted` | warning | A generated key and a data directory that is not a mount point |
| `encryption_check_failed` | error | An error ended a check |
| `encryption_rekey_failed` | error | An error ended a re-encryption |
| `encryption_rekey_finished` | info | A re-encryption ended, with `outcome`, `rewritten`, `remaining` |

## Instance

Category `user_action`, no environment.

| Action | Actor | Target | Result | Written when | Detail keys |
|---|---|---|---|---|---|
| `instance_restart_requested` | The administrator | `instance`, the full id of the container | `success`, `failure` | A restart of dockmin is requested | `container_name`, `environment_id`, `stop_timeout`. On failure `reason`, `message` |
| `instance_update_requested` | The administrator | `instance`, the container id | `success`, `failure` | An update of dockmin is requested after its review | `update_id`, `container_name`, `environment_id`, `current_reference`, `current_digest`, `target_reference`, `target_digest`, `helper_digest`, `credential_set_id`, `stop_timeout`, `health_timeout`. On failure `reason` |
| `instance_updated` | The requesting user | `instance`, the new container id | `success` | The update's result is `succeeded` | `update_id`, `request_event_id`, `container_name`, and `previous_container_left` when `<name>-previous` could not be removed |
| `instance_update_rolled_back` | The requesting user | `instance`, the old container's id | `failure` | The update's result is `rolled_back` or `rollback_failed` | `update_id`, `request_event_id`, `container_name`, `reason`, `message`, `log_excerpt`, and `cause` when the rollback failed |
| `instance_update_lost` | The requesting user | `instance`, the old container's id | `failure` | The helper stopped or is gone and left no result, or its result could not be read | `update_id`, `request_event_id`, `container_name`, `reason` (`helper_lost` or `result_unreadable`), `message`, `database_copy_kept` (whether the update directory holds a database copy), and `previous_container_left` when `<name>-previous` is on the host |
| `instance_update_abandoned` | The requesting user | `instance`, the old container's id | `failure` | The update's result is `not_started`, or the helper was never started | `update_id`, `request_event_id`, `container_name`, `reason`, `message` |

- `image_pulled` rows of an update, one for the image and one for the helper, are written by the administrator ([Usage events](Reference-Activity-Events-Usage#images)).
- `instance_restart_requested`: the row is written, and committed, before the restart is sent. When it cannot be written, nothing is sent and the request is refused with the reason `record_failed`. `success` means the restart was requested; it does not report the Engine's answer, because the call runs after the response and the process ends with it. `environment_id` in `detail` is the environment the restart went through.
- Restart failure reasons: `not_containerised`, `not_restartable`, `restore_in_progress`, `rekey_in_progress`, `update_in_progress`, `container_missing`, `container_unreadable`, `record_failed`.
- `log_excerpt` is the newest lines that fit 512 characters, scrubbed. The `reason` of a rollback is the helper's reason, or `rollback_failed` with the helper's reason as `cause`.
- The `reason` of an abandoned update is `pull_failed`, `digest_changed`, `plan_failed` or `helper_failed` before the helper starts, and `previous_exists`, `image_changed`, `plan_invalid`, `locked`, `engine_error` or `helper_not_started` after.
- A failed update request is a `failure` row of `instance_update_requested` with the reason of the refusal, such as `record_failed`. A request refused because dockmin or the registry's image changed since the review writes no row.
- A refusal that the Instance page answers before the request reaches the service writes no row, for a restart and for an update. The Instance page writes no row when it is opened.
- `instance_updated`, `instance_update_rolled_back` and `instance_update_lost` can be reported through a notification channel.

| Log line | Level | When |
|---|---|---|
| `self_identity_resolved` | info | The start found a container of its own |
| `self_identity_resolution_failed` | warning | A resolution raised an error |
| `instance_restart_failed` | error | The Engine's restart call failed after the response |
| `instance_restart_sent` | info | The connection dropped while dockmin stopped |
| `instance_restart_unconfirmed` | warning | The outcome of the restart call is unknown |

## Activity log

Rows of the retention pruner and the exporter.

| Action | Actor | Target | Written when |
|---|---|---|---|
| `activity_log_pruned` | `activity-log-pruner`; no automation, no run | `activity_log` | One row for each batch that removes events. A batch that removes nothing writes none. One `failure` row when more than 50,000 anchors stop removal |
| `activity_log_exported` | `activity-log-exporter`, with the automation and the run | `object_storage_target`, the target's id | A failed export. Result `failure` only |

Pruning row: category `automation`, result `success`; `rule_id`, `job_run_id`, `request_id`, `environment_id` and `target_id` null.

| Pruning detail key | Content |
|---|---|
| `removed` | Events removed by the batch |
| `retention_days` | The configured days |
| `cutoff` | The cutoff, UTC |
| `first_removed_id`, `last_removed_id` | The lowest and highest id removed |
| `oldest_removed_at`, `newest_removed_at` | The times of the oldest and newest event removed |
| `kept_for_automation` | Candidates the batch read and kept as anchors or release evidence |
| `export_watermark` | The watermark, or null when no exporter automation exists |

- Failure row: reason `anchor_limit`, with `message`, `retention_days`, `cutoff` and `anchor_limit`. It is not repeated while it is the pruner's newest row.
- Pruning rows are never removed by retention. The row commits with the deletion; no removal commits without its row.

Export failure row: category `automation`, result `failure`, `environment_id` null.

| Export detail key | Content |
|---|---|
| `reason` | The failure reason |
| `message` | Product-written text for the reason. It holds no response body, header or secret |
| `rule_id`, `rule_name` | The automation |
| `objects_exported` | Objects stored by the run before the failure |
| `target_name` | The target's name, once it was read |
| `object_path` | The key of the object that failed |
| `first_id`, `last_id`, `rows` | The events of that object |
| `storage_status` | The HTTP status, when there was one |
| `storage_code` | The S3 error code, when there was one |

- A run records at most one failure row. Success writes none.
- Under event policy `failures_only`, a run that ends `failure` or `partial` must have written one ([Jobs](Administration-Jobs)).
- After 5 failed runs in a row the job is disabled. The export hold stays in place.

## Notifications

| Action | Actor | Target | Written when | Detail keys |
|---|---|---|---|---|
| `notification_channel_created` | User | `notification_channel`, the channel's id | A channel is added | `name`, `kind`, `is_enabled`, `secrets`: the names of the secret fields set |
| `notification_channel_updated` | User | `notification_channel`, the id | A channel is saved with a change | `name`, `kind`, `changed`: the names of the fields that changed, `secrets_replaced`: the names of the secret fields entered or removed |
| `notification_channel_deleted` | User | `notification_channel`, the id | A channel's deletion is confirmed | `name`, `kind` |
| `notification_channel_tested` | User | `notification_channel`, the id | `Send a test message` is chosen | `name`, `kind`, `duration_ms`, `sample`: the event type key when a sample was sent. On failure `reason`: an error code, `secrets_unreadable`, `invalid_target` or `unknown_sample` |
| `notification_subscriptions_changed` | User | `notification_channel`, the id | `Save subscriptions` is chosen | `name`, `scope`, `environments`: how many are listed, `added`, `removed`: event type keys |
| `notification_settings_updated` | User | `notification_settings` | `Save link base URL` is chosen | `link_base_url_set` |
| `notification_delivery_failed` | `notification-sender` | `notification_channel`, the id | A message failed every delivery attempt | `reason`: an error code, `message`, `name`, `kind`, `events`: how many events were in the message, `event_types`: their keys, comma-separated, cut to 512 characters |

- The rows by users have category `user_action`. `notification_delivery_failed` has category `automation`, result `failure` and no environment.
- A save that changes nothing records nothing.
- No row holds a secret, an address of a Discord, Slack or Teams channel, or text from a receiver.

## Self-protection refusals

An action refused because it would stop the container dockmin runs in, or take away what it runs on, records a failure with the reason `self_protected` and the usual `message`. The product-written message names the object. The rows are those of the refused action:

| Area | Actions |
|---|---|
| Containers | `container_stopped`, `container_restarted`, `container_killed`, `container_paused`, `container_removed`, `container_recreated`, `container_created`, `container_exec_started`, `container_attach_started` |
| Networks and volumes | `network_disconnected`, `volume_removed`, `volume_export_started`, `volume_imported` |
| Export | `stack_export_started`, `container_export_started` |
| Stacks | `stack_deployed`, `stack_redeployed`, `stack_stopped`, `stack_restarted`, `stack_removed` |
| Swarm | `service_updated`, `service_scaled`, `service_force_updated`, `service_rolled_back`, `service_removed`, `node_availability_changed`, `node_removed` |

A subsystem skips such a target before acting; the run counts the skip ([Automation](Operations-Automation)).

## See also

- [Activity events](Reference-Activity-Events)
- [Operations events](Reference-Activity-Events-Operations)
- [Usage events](Reference-Activity-Events-Usage)
- [Activity log](Administration-Activity)
- [Backups](Administration-Backups)
- [Notifications](Administration-Notifications)
