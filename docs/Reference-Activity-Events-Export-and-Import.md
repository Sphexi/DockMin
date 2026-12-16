Activity actions of exporting and importing containers, volumes and stacks. Actor: a user, always an administrator. Category `user_action`. Conventions, common detail keys and common failure reasons: [Activity events](Reference-Activity-Events).

## Common keys

An export writes two rows: `*_export_started` and `*_exported`. An import writes one row.

| Key | Content |
|---|---|
| `format_version` | The archive's format version. `2` on the export row of a container or stack, `1` on that of a volume |
| `bytes` | `*_exported`: bytes of the archive handed to the response. A volume import row uses it for the bytes of file data in the archive |
| `skipped` | Entries left out of the chosen volumes and listed in their `skipped.json` |
| `completed` | `true` when the whole archive was produced and handed to the response. It does not report that the client received it |
| `volumes_archived` | Container and stack import: the number of volumes in the archive |
| `host_paths_kept`, `host_paths_replaced` | Container and stack import: the number of host paths kept, and replaced with a named volume |
| `volumes_skipped` | Container and stack import: the number of archived volumes that are not written |
| `bytes_written` | Import: bytes of tar sent to the host for all volumes |
| `helpers_created` | Container and stack import: the number of helper containers created |
| `helper_container` | Import: the full id of the helper container of the last volume written |
| `holder_action` | Failure row for a busy volume, container or stack: the action that holds it |
| `interrupted` | Import: `true` when the request ended before the import finished |
| `reason`, `message` | Failure rows |

- `*_exported` is written for every export that wrote `*_export_started` with success, when the download ends by completion, failure or client disconnect. It is a failure, with `completed` `false`, when the archive was not fully produced.
- `*_export_started` is also written as a failure when the export is refused after the request reached the service.
- A row that cannot be written logs `activity_event_write_failed` with the `action`.
- A request from a user who is not an administrator writes no row. The upload, the review, the passphrase and the discard of an import write no row.
- A request cancelled while an import runs removes the objects the import created and writes a failure row with `interrupted` `true` and reason `interrupted`, on a session of its own.
- A key is present once its value is known. A failure row holds the keys known when the operation stopped.
- No row holds a passphrase, a secret value, a variable name or value, a label, a path or file content.
- An unexpected error records the name of its class as the reason.
- The reasons `unreachable`, `unsupported`, `credentials`, `engine`, `outcome_unknown`, `too_large` and the others common to all actions are in [Activity events](Reference-Activity-Events#common-failure-reasons).

## Container export

Target type `container`, the full container id as the target id, in the container's environment.

| Action | Written |
|---|---|
| `container_export_started` | After every check that can refuse the export has passed and the archive's manifest is sealed, before any volume is read |
| `container_exported` | When the download ends. Keys: those of `container_export_started`, and `bytes`, `skipped`, `volumes_copied`, `completed` |

| Detail key | Value |
|---|---|
| `name` | The container's name |
| `environment` | The number of environment variables |
| `secret_values` | The number of environment variables marked secret, counting every row of a repeated name |
| `secrets` | `sealed`, `omitted`, or `none` when no variable was marked |
| `networks` | The number of user-defined networks |
| `bind_mounts` | The number of bind mounts |
| `volumes` | The number of volumes chosen |
| `not_exported_groups` | The number of groups in `not_exported_fields` of the manifest |
| `running` | `true` when the container is running, paused or restarting |
| `volumes_copied` | The number of volumes whose data was written completely |

- On a failed `container_export_started`, the name and the counts are present once the container, its networks and its volumes were checked. A failure row before that holds `format_version`.
- `container_export_started` reasons: `self_protected`, `export_busy`, `object_busy`, `changed_since_review`, `plugin_driver`, `volume_gone`, `container_gone`, `helper_image_missing`, `network_unreadable`, `not_representable`, `too_large`. A refused passphrase, a marked name that is not a variable and a chosen volume that is not mounted record `ValidationFailed`.
- `container_exported` reasons: `interrupted` (the client left or the request was cancelled), `malformed_stream`, `unreadable`, `helper_refused`, `helper_image_missing`, `unreachable`, `not_found`, `conflict`, `outcome_unknown`, `engine_error`.
- No row is written for a container that does not exist or is not visible, an id that is not a full container id, a host failure met on the first read of the container, or a request refused by the page's own checks (the secret choice, the two passphrases).

## Container import

Target type `container`, the archived container's name (from the archive's manifest, cut to 255 characters) as the target id, in the environment the import runs in. The target id is empty until the held archive is found.

| Action | Written |
|---|---|
| `container_imported` | Once for each confirmation that reaches the service, when it ends: success, or failure. It covers the networks and volumes step |

The container is created by the create form, which writes `container_created` ([Container events](Reference-Activity-Events-Containers#create-and-duplicate)).

| Detail key | Value |
|---|---|
| `environment` | The number of environment variables |
| `secret_values` | The number of environment variables marked secret |
| `integrity` | `verified` when the passphrase opened the archive, `not_verified` when a sealed archive was imported without it, `unprotected` for an archive that is not sealed |
| `volume_data_covered` | `false` when the archive holds volume data that its version does not protect |
| `networks` | The number of user-defined networks the archive names, created or existing |
| `volumes` | The number of volumes the import creates |
| `secrets_opened`, `secrets_entered` | The number of secret values opened with the passphrase, and entered by hand |
| `networks_created`, `volumes_created` | The number created. `0` until the first is created |
| `controls_created` | The number of access controls saved for the networks and volumes created. Present once the objects were created |
| `objects_removed` | Failure after an object was created: the objects removed, as `network {name}` and `volume {name}`, comma-separated |
| `objects_kept` | The objects that could not be removed, in the same form, when any |
| `problems` | Reason `collision`: the number of problems in the plan |

- A failure row holds `format_version` to `secret_values`, `integrity` and `volume_data_covered` once the held archive was found, and `networks` to `helpers_created` once the plan was made.
- Failure reasons: `upload_gone`, `changed_since_review`, `collision`, `secrets_needed`, `paths_undecided`, `helper_image_missing`, `name_in_use`, `engine_rejected`, `engine_error`, `helper_refused`, `archive_invalid`, `archive_rejected`, `object_busy`, `interrupted`.
- A row names the networks and volumes it removed or could not remove.
- A request with an environment or upload identifier of the wrong form writes no row.

## Volume export

Target type `volume`, the volume's name as the target id (cut to 255 characters), in the volume's environment.

| Action | Written |
|---|---|
| `volume_export_started` | After every refusal check has passed and the helper container exists, before any data is read |
| `volume_exported` | When the download ends, by completion, failure or client disconnect |

| Detail key | On | Value |
|---|---|---|
| `driver` | Both | The volume's driver |
| `format_version` | Both | `1` |
| `containers` | `volume_export_started` | The number of containers that mount the volume, in any state |
| `running_containers` | `volume_export_started` | Those in state `running`, `paused` or `restarting` |
| `helper_container` | `volume_export_started` | The full id of the helper container |
| `name` | `volume_exported` | The volume's name |
| `source_bytes` | `volume_exported` | Bytes read from the Docker host |
| `helper_removed` | `volume_exported` | Whether the helper container was removed |

- On a failed `volume_export_started`, the keys known when the export was refused are present: `driver` and `format_version` after the volume was read, `containers` and `running_containers` after the host's containers were listed.
- `volume_export_started` reasons: `self_protected`, `export_busy`, `object_busy`, `changed_since_review`, `plugin_driver`, `helper_image_missing`, `helper_image_unusable`, `helper_refused`, `unreadable`, `volume_gone`, `too_large`.
- `volume_exported` reasons: `interrupted` (the client left or the request was cancelled), `malformed_stream`, `unreadable`, `unreachable`, `outcome_unknown`, `engine_error`.
- No row is written for a name that is not a volume name, or a volume that does not exist or is not visible. A row holds no option value, no label value, no path and no file content.

## Volume import

Target type `volume`, the volume's name as the target id (cut to 255 characters), in the volume's environment. The target id is the name from the form until the fields are validated, then the validated name.

| Action | Written |
|---|---|
| `volume_imported` | Once for each import request that reached the import, when it ends: success, or failure |

| Detail key | Value |
|---|---|
| `name`, `driver` | The volume's name, and the driver it was created with |
| `members` | Entries below `data/` that the archive holds: files, directories, symbolic links and hard links |
| `bytes` | Bytes of file data in the archive |
| `option_keys` | The driver option keys, comma-separated. Never a value |
| `labels`, `labels_dropped` | The number of labels applied, and not applied |
| `helper_container` | The full id of the helper container, once it exists |
| `helper_removed` | Whether the helper container was removed. `null` on a failure when no helper was created |
| `bytes_written` | Bytes of tar sent to the Engine, after a successful write |
| `control_created` | Whether the access control was saved |
| `stale_control_replaced` | Whether a control left on the name was replaced. Present once the owner step has run, `false` when it failed or replaced nothing |
| `host_mount` | `true` when the options bind a host path or share, so the confirmation was required. Absent otherwise |
| `volume_removed` | Failure after the volume was created: whether the volume this import created was removed |
| `fields` | Reason `invalid`: the names of the refused fields |

- A failure row holds `format_version`, `members` and `bytes` after the held archive was found, `name` to `labels_dropped` after the fields were validated, `host_mount` once the options were found to bind a host path or share, and `helper_container` after the helper was created.
- Failure reasons: `upload_gone`, `invalid`, `changed_since_review`, `import_running`, `self_protected`, `mount_not_confirmed`, `name_in_use`, `object_busy`, `helper_image_missing`, `helper_image_unusable`, `volume_not_empty`, `too_large`, `engine_rejected`, `helper_refused`, `archive_invalid`, `archive_rejected`, `unreachable`, `outcome_unknown`, `conflict`, `not_found`, `engine_error`, `interrupted`.
- A request cancelled during the create or the write removes the helper and then the volume. A request cancelled while the owner is saved writes a success row with `interrupted` `true` and `control_created` `false`.
- A row holds no option value, no label key or value, no path and no file content.

## Stack export

Target type `stack`, the stack's name as stored as the target id (cut to 255 characters), in the stack's environment. A Swarm stack's rows carry `stack_kind` `swarm` and no `kind` key.

| Action | Written |
|---|---|
| `stack_export_started` | After every check that can refuse the export has passed and the archive's manifest is built, before any volume is read |
| `stack_exported` | When the download ends. Keys: those of `stack_export_started`, and `bytes`, `volumes_done`, `skipped`, `completed`, `helpers_removed` |

| Detail key | Value |
|---|---|
| `name` | The stack's name |
| `stack_kind` | `compose` or `swarm` |
| `variables` | The number of variables, plain and secret |
| `secret_values` | The number of secret variables and secret companion files |
| `files` | The number of companion files, plain and secret |
| `contexts` | The number of build contexts |
| `volumes` | The number of volumes chosen |
| `secrets` | `sealed`, `omitted`, or `none` when the stack has no secret variable or file |
| `volumes_done` | The number of volumes whose data was written completely |
| `helpers_removed` | `true` when every helper container created was removed, and when none was created |

- On a failed `stack_export_started`, `stack_kind` and `format_version` are present once the stack was found, and the counts once the archive's manifest was built.
- `stack_export_started` reasons: `self_protected`, `self_identity_incomplete` (Swarm stacks), `invalid_passphrase`, `export_busy`, `object_busy`, `changed_since_review`, `volume_not_offered`, `too_many_volumes`, `plugin_driver`, `helper_image_missing`, `volume_gone`, `secrets_unreadable`, `too_large`.
- `stack_exported` reasons: `interrupted` (the client left or the request was cancelled), `malformed_stream`, `unreadable`, `helper_refused`, `unreachable`, `not_found`, `conflict`, `outcome_unknown`, `engine_error`.
- No row is written for a name that is not a stack name, or for a stack that does not exist, is not managed or is of the other kind. A request refused by the page's own checks writes no row.
- A row holds no variable name or value, no file name or content, no volume name, no path and no passphrase.

## Stack import

Target type `stack`, the stack's name from the form (trimmed, cut to 255 characters) as the target id, in the environment the stack is imported into. The target id is empty when no name was typed, until the name is validated. A Swarm row carries `kind` `swarm` once the import reaches the creation of the stack.

| Action | Written |
|---|---|
| `stack_imported` | Once for each confirmation that reaches the service, when it ends: success, or failure. The deployment that follows is a separate `stack_deployed` row |

| Detail key | Value |
|---|---|
| `stack_kind` | `compose` or `swarm` |
| `integrity`, `volume_data_covered` | As for a container import |
| `renamed` | `true` when the stack was given a name other than the archived one |
| `volumes_filled` | The number of volumes the import creates and writes |
| `images` | The number of images the stack file names |
| `secrets` | The number of secret variables and secret companion files |
| `volumes_created` | The number of volumes created. `0` until the first is created |
| `volumes_removed` | Failure after a volume was created: the names of the volumes removed, comma-separated |
| `volumes_kept` | The names of the volumes that could not be removed, comma-separated, when any |
| `collisions` | Reason `collision`: the number of names in use |

- On success the row also carries the keys of `stack_created` ([Stack events](Reference-Activity-Events-Stacks#compose-stacks)): `stack_id`, `variables`, `secret_variables`, `files`, `secret_files`, `contexts`, `control_created`, `origin`, `compose_digest`, `services`, `restricted`, `compose_version`. `variables`, `secret_variables`, `files` and `contexts` are counts; `secret_files` is the names of the secret files.
- A failure row holds `stack_kind`, `format_version`, `volumes_archived`, `integrity` and `volume_data_covered` once the held archive was found; `renamed` to `secrets` once the plan was made; `volumes_created`, `bytes_written` and `helpers_created` once the checks have passed.
- Failure reasons: `upload_gone`, `import_running`, `changed_since_review`, `collision`, `secrets_needed`, `paths_undecided`, `self_protected`, `mounts_unconfirmed`, `credential_choice_required`, `helper_image_missing`, `archive_invalid`, `name_in_use`, `mount_not_empty`, `engine_error`, `helper_refused`, `archive_rejected`, `interrupted`. The reasons of the create also apply: `invalid`, `invalid_compose`, `refused_construct`, `restricted`, `preexisting_objects`, `object_busy`, `compose_unavailable` ([Troubleshooting stacks](Troubleshooting-Stacks)).
- A request cancelled during the create of a volume or the write removes the volumes this import created.
- A row names the volumes it removed or could not remove.

## See also

- [Activity events](Reference-Activity-Events)
- [Stack events](Reference-Activity-Events-Stacks)
- [Container events](Reference-Activity-Events-Containers)
- [Export and import](Usage-Export-Import)
- [Archive formats](Reference-Archive-Formats)
- [Troubleshooting export and import](Troubleshooting-Export-Import)
