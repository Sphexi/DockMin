Activity actions of container lifecycle, create, duplicate, recreate, terminal and attach. Conventions, common detail keys and common failure reasons: [Activity events](Reference-Activity-Events). Export and import rows: [Export and import events](Reference-Activity-Events-Export-and-Import). Rows written by automation: [Operations events](Reference-Activity-Events-Operations).

## Lifecycle

Every action writes one row for success and for failure. The target is the full container id, in the container's environment. A refusal on access leaves no row; a standard user's request whose access could not be decided because the host could not be read leaves none either.

| Action | Written by |
|---|---|
| `container_started` | Start |
| `container_stopped` | Stop |
| `container_restarted` | Restart by a user; restart by `container-health-checker` or `stack-restarter` (actor the subsystem, category `automation`, with the rule and the run) |
| `container_killed` | Kill |
| `container_paused` | Pause |
| `container_unpaused` | Unpause |
| `container_removed` | Remove; each container removed by a forced volume removal writes its own row |

| Detail key | Present when |
|---|---|
| `name` | The container was found |
| `reference` | `container_restarted`: the image reference the container was created from |
| `changed` | `container_started`, `container_stopped`: `false` for an unchanged result |
| `force`, `volumes` | `container_removed` |
| `batch` | The action ran inside a batch |
| `control_released` | `container_removed`: `false` only, when the resource control could not be deleted |
| `trigger` | `container_restarted` written by an automation: `unhealthy` or `stale_network` (`container-health-checker`), or `schedule` (`stack-restarter`) |
| `restarts_in_window`, `max_restarts`, `window_seconds` | `container_restarted` by `container-health-checker`: restarts in the budget window including this one, and the budget they count against |
| [Health evidence](Reference-Activity-Events-Host-Changes#health-evidence) | `container_restarted` by `container-health-checker` with trigger `unhealthy`: the failed check, read just before the restart |
| `cause_event_id` | The same: the `container_unhealthy` event of the container's current run, when one was recorded |
| `joiners` | `container_restarted` of an owner: the names of the containers planned to restart with it, comma-separated, at most 25 and then `and N more` |
| `joiners_refused` | `container_restarted` of an owner: the names of the joiners the actor may not restart, in the same form |
| `joiners_hidden` | `container_restarted` of an owner: the number of joiners the actor cannot see |
| `joiners_omitted` | `container_restarted` of an owner: the number of joiners the chain limit left out |
| `joiners_unlisted` | `container_restarted` of an owner: `true` when the containers on the host could not be listed |
| `joined` | `container_restarted` or `container_recreated` of a joiner, success or failure: the name of the owner it follows. A joiner's row also carries the `trigger` and the budget of the owner's row, without its check result, when an automation wrote it |
| `joined_recreated` | `container_restarted` of a joiner: `true` when its owner was recreated, not restarted |

A row written by an automation has the subsystem as its actor, category `automation`, and the run. Contention with another action writes no row.

Failure reasons: those of [Activity events](Reference-Activity-Events#common-failure-reasons), `object_busy` with `holder_action`, and `self_protected` for an action on the container dockmin runs in.

- An unchanged result is a success and the row records `changed` as `false`.
- Reasons a container action records: `self_protected`, `object_busy`, `conflict`, `not_found`, `unreachable`, `outcome_unknown`, `engine_error`, `name_changed` (remove only) and `too_large`.
- A batch records each container as its own action with `batch` set. A joiner restarted with its owner is recorded without `batch`.
- A joiner restarted with its owner is its own restart by the same actor, recorded as `container_restarted` with `joined`.
- A joiner that is not restarted has a failure row. Reasons: `permission_denied`, `self_protected`, `owner_not_running`, `wait_expired`, `owner_not_restarted`, `not_confirmed`.
- Attach and detach on the Networks tab record `network_connected` and `network_disconnected` with the container as the target ([Network events](Reference-Activity-Events-Usage#networks)).
- The container page's `Recent activity` lists every event on the container. `Network changes` lists `network_connected` and `network_disconnected`, `Automated actions` lists events whose actor is a subsystem, and `Access changes` lists `resource_control_created`, `resource_control_updated` and `resource_control_deleted`.

## Create and duplicate

`container_created` is written for a create and for a duplicate. The target is the new container; a failure before the container exists has no target. A create in an environment the user may not create in, and an id that is not a full container id, leave no row.

| Detail key | Present when |
|---|---|
| `name` | A name was requested |
| `image` | The submission was valid: the resolved image reference |
| `pull` | The submission was valid: the pull policy |
| `pulled` | The submission was valid: `true` once the image was pulled |
| `credential_set_id` | The submission was valid: the registry credential set used for the pull, `null` for an anonymous pull |
| `anonymous`, `credential_source` | A pull was needed: whether it was anonymous, and how the set was decided |
| `binding` | The image was pulled: the binding result |
| `started` | The submission was valid: `true` once the container started |
| `start_failed`, `start_failure` | The container was created and could not be started; why: `unknown` (no answer in time), `unreachable`, `not_found`, `conflict` or `rejected` |
| `duplicate_of` | The create came from a duplicate and the user may read the source |
| `template` | The form was filled from a template the user could still use: `{catalogue id}:{template key}` |
| `restricted` | An administrator used restricted options: their ids, comma-separated |
| `control_created` | `false` only: the access control could not be saved |
| `volumes_claimed` | The number of volumes Docker made for the container that were put under the creator's control. Each claimed volume also writes its own `volume_created` row |
| `volumes_preexisting` | Named volumes that were absent at the check and were not claimed because they changed before the create ended |
| `volume_scan` | `failed`: the new container could not be read to find its anonymous volumes, so none were claimed |
| `rolled_back`, `restricted_to_administrators` | Reason `volume_changed`: whether the container just created was removed, and, when it was not, whether it was made visible to administrators only |
| `interrupted`, `settled_late` | The request ended before the operation finished. `settled_late` marks a success row written after a failure row with reason `outcome_unknown` |
| `fields` | Reason `invalid`: the names of the invalid fields |
| `refused` | Reason `restricted_option`: the option ids, comma-separated |

| Failure reason | Cause |
|---|---|
| `restricted_option` | A standard user used a restricted option |
| `image_missing` | Pull policy `never` and the image is absent |
| `pull_failed` | The pull failed |
| `credential_choice_required` | Several sets fit and none was chosen, or the chosen set is for another registry |
| `credential_unavailable` | The set is not available to the user or the environment, or its secret cannot be read |
| `volume_changed` | A standard user's volume changed while the container was being created |
| `cancelled` | The starter cancelled the pull of a job |
| `shutting_down` | dockmin was closing; nothing was created |
| `interrupted` | The request ended after the pull and before the container was created, or the server shut down during a job's pull |

Host failures and the other common reasons: [Activity events](Reference-Activity-Events#common-failure-reasons).

## Recreate

`container_recreated` is written for a recreate. The target is the original container; the new id is in `new_container_id`. Written by a user, or by `container-updater` ([Operations events](Reference-Activity-Events-Operations#container-updater)).

| Detail key | Present when |
|---|---|
| `name` | The container was found |
| `image` | The configuration was derived: the image reference |
| `image_defaults_kept` | `true` when the original image is not on the host |
| `restricted` | An administrator recreated a container that uses restricted options: their ids |
| `pulled`, `credential_set_id`, `started` | The recreate passed its checks; as for create. `started` is `true` once the new container ran |
| `anonymous`, `credential_source`, `binding` | `pull` was requested; as for create |
| `new_container_id` | The new container was created |
| `old_removed` | The recreate passed its checks: whether the original was removed |
| `kept_as` | The original was not removed, or a failure could not put it back: the name it carries |
| `remove_outcome_unknown` | `true` when the removal of the original timed out |
| `changed` | Category names, comma-separated |
| `image_changed`, `old_image_id`, `new_image_id` | The new container could be read. `old_image_id` is also set when it could not |
| `rolled_back` | `true` when a failed recreate, or a failed verification, restored the original |
| `rollback_failed` | `true` when the original could not be restored. For an automation, a `container_update_rolled_back` row with result `failure` is written then |
| `rollback_step` | `rollback_failed` is `true` and a step of the rollback did not work: `remove_new`, `rename_original` or `start_original` |
| `containers_left` | What a failed rollback left: each container's name, full id and state |
| `recovery` | Why nothing more was changed ([Values](#recreate-recovery)) |
| `control_moved` | `false` only: the access control could not be moved or copied |
| `control_restricted` | After `control_moved` is `false`: whether the new container was restricted to administrators |
| `old_control_kept` | `true` when the original was kept and its control copied |
| `blockers` | Reason `not_recreatable`: the blocker codes, comma-separated |
| `joiners_recreate`, `joiners_restart` | Of an owner: the names of the joiners to be recreated on the new container and to be restarted, in the form of `joiners` |
| `joiners_refused`, `joiners_hidden` | Of an owner: as for a restart |
| `trigger`, `update_reason`, `reference` | Written by `container-updater` |
| `verify_seconds`, `healthcheck`, `verified` | Written by `container-updater` once the new container started |
| `verify_failure` | Reason `verification_failed`: `gone`, `exited`, `restarting`, `restarted`, `not_running`, `unhealthy`, `not_healthy`, `unverifiable` or `interrupted` (the run was cancelled during verification before any failure was seen) |
| `exit_code` | `verify_failure` is `exited`: the exit code, an integer |
| `stage` | The step that failed, when it was not verification: `stop`, `rename`, `create` or `start` |
| [Health evidence](Reference-Activity-Events-Host-Changes#health-evidence) | `verify_failure` is `unhealthy` or `not_healthy`: the new container's failed check |
| `restart_count`, `start_error` | `verify_failure` is `exited`: as for [`container_exited`](Reference-Activity-Events-Host-Changes#host-side-container-changes) |
| `interrupted`, `settled_late` | As for create. Both are `true` on the row of a recreate [settled later](Usage-Containers-Recreate-and-Duplicate#later) |
| `joiners_left` | The containers that still join the network of an original that was replaced |
| `fields`, `refused` | Failure rows, as for create |

Failure reasons: `verification_failed` (written by `container-updater`), `outcome_unknown` (a step was not answered, with `rolled_back` when the original was restored), `shutting_down` (dockmin was closing; nothing was changed), `cancelled`, `not_recreatable`, `name_changed`, `credential_missing`, `reference_missing` (another referenced object is absent), and the reasons of create. Host failures and the other common reasons: [Activity events](Reference-Activity-Events#common-failure-reasons).

## Recreate recovery

Values of `recovery` on a failed `container_recreated` row ([Interrupted recreates](Usage-Containers-Recreate-and-Duplicate#interrupted-recreates)):

| `recovery` | Meaning |
|---|---|
| `host_unanswered` | The host did not answer, or a step never took effect |
| `stop_pending` | The original runs, and the stop sent to it may still arrive |
| `original_gone`, `original_renamed`, `original_unusable` | The original is not on the host, carries another name, or is dead or being removed |
| `original_stopped_again` | The original was started after the recreate stopped it, and is stopped again |
| `replacement_changed` | The new container is not where the recreate left it |
| `name_taken` | A container the recreate did not record holds the original name |
| `step_refused` | Docker refused the step in `rollback_step` |
| `replacement_runs`, `replacement_used` | The new container runs, or ran at another time than right after the recreate started it |
| `original_runs` | The original runs under another name, or beside the new container |
| `original_stopped_by_other` | The times do not show that the recreate stopped the original |
| `acted_on` | A user or another automation acted on a container or its stack since |
| `access_changed` | An access control changed since |
| `not_permitted` | The user, or the automation and its owner, may no longer do it |
| `too_old` | The recreate began more than 6 days ago |

## Terminal and attach

A session writes two rows: one when it starts and one when it ends. The target is the full container id, in the environment. The `session` value in both rows is the same 16-character hexadecimal id.

| Action | Written |
|---|---|
| `container_exec_started` | When the Engine has started the process. A failed open writes a failure row instead |
| `container_exec_ended` | When the session ends, for every end reason |
| `container_attach_started` | When the attach stream has opened. A failed open writes a failure row instead |
| `container_attach_ended` | When the session ends |

| Detail key | Action | Present when |
|---|---|---|
| `session` | All four | The session id |
| `name` | All four | The container was found |
| `command` | `container_exec_started` | The program name, the first word of the command, at most 256 characters |
| `argument_count` | `container_exec_started` | The number of words after the program |
| `working_dir_set` | `container_exec_started` | `true` when a working directory was given. The path is not recorded |
| `user` | `container_exec_started` | An administrator chose a user |
| `duration_seconds` | Both ended actions | Whole seconds from open to end |
| `end_reason` | Both ended actions | The reason the session ended: `process_exited`, `detached`, `container_stopped`, `client_closed`, `idle_timeout`, `max_duration`, `access_revoked`, `access_unverified`, `session_expired`, `environment_closed`, `engine_error`, `protocol_error` or `interrupted` |
| `exit_code` | Both ended actions | `end_reason` is `process_exited` and the Engine reported the code |
| `hangup_ready` | `container_exec_started` | `true` only: the program is `sh`, `bash`, `ash` or `dash` and the command was wrapped to report its process id |
| `hangup_sent` | Both ended actions | A hang-up was attempted at the end of the session. `true`: the signal exec exited with code 0. `false`: it did not |
| `process_running` | Both ended actions | `true` only: the exec process was still running when the session closed |
| `interrupted` | Both started actions | The request ended while the session was opening |
| `holder_action` | Both started actions | Failure row for a busy container |
| `reason`, `message` | Both started actions | Failure rows |

| Failure reason | Cause |
|---|---|
| `self_protected` | The container is the one dockmin runs in |
| `not_running` | The container was not running, or the Engine refused because it stopped |
| `object_busy` | An action held the container |
| `attach_busy` | Another session was attached |
| `not_found` | The container no longer existed |
| `unreachable`, `outcome_unknown` | The host could not be reached, or did not answer in time. `outcome_unknown` also when the request ended while a call to the host was in flight |
| `engine_error` | The Engine refused to create or start the session |
| `too_large` | The container's inspect reply exceeded the read limit |
| `interrupted` | The request ended after the Engine created the exec and the session did not start |

- A refusal on access leaves no row: no access, read access only, a standard user in a container with administrator-only options, an attach that is not available, no terminal free, a standard user who chose a user, an invalid or expired ticket, and an access check the host could not answer or that read a container too large to inspect.
- Arguments, the working directory path, input and output are never recorded.
- `interrupted` is recorded only and is not shown on the page.
- A refused open reports one of `self_protected`, `restricted_container`, `access_denied`, `invalid`, `not_running`, `object_busy`, `attach_busy`, `attach_unavailable`, `unreachable`, `outcome_unknown`, `slots_user` or `slots_process`. An invalid or expired ticket (`bad_ticket`) closes the connection without a reason. Which of them also leave a row is as listed above.
- Reading logs and stats records no row.
- The server log carries one line for each ended session with the session id, environment, container, mode, end reason, exit code and `process_running`. It carries no input or output.

## File downloads

A download writes two rows: one when it is ready to send and one when it ends. The target is the full container id, in the environment. The `download` value in both rows is the same 16-character hexadecimal id. Listing a directory writes no row. A request by a standard user and an access that cannot be decided leave no row.

| Action | Written |
|---|---|
| `container_file_download_started` | After every check that can refuse the download has passed, before the first byte is sent. A refusal after authorisation writes a failure row instead |
| `container_file_downloaded` | When the download ends. A download that did not complete writes a failure row |

| Detail key | Action | Present when |
|---|---|---|
| `name` | Both | The caller was authorised: the container's name |
| `download` | Both | The caller was authorised |
| `path` | Both | The caller was authorised: the requested path, at most 500 characters |
| `kind` | Both | The path was opened: `file` or `directory` |
| `size` | Both | `kind` is `file`: the size in bytes |
| `bytes` | `container_file_downloaded` | Always: bytes sent. A directory counts the compressed bytes |
| `completed` | `container_file_downloaded` | Always: `false` when the client left or the stream failed |

- `container_file_download_started` reasons: `self_protected` (the container dockmin runs in, a container that mounts a volume or path dockmin's container mounts, or any container while dockmin's own mounts are unknown), `download_busy`, `missing`, `not_regular_file`, `symlink`, `invalid_path`, `malformed`, `not_found`, `unreachable`, `engine_error`.
- `container_file_downloaded` reasons: `interrupted` (the client left or the request was cancelled), `unreachable` (no byte arrived for 60 seconds, or the host closed the connection), `malformed`, `not_found`, `conflict`, `engine_error`.

## See also

- [Activity events](Reference-Activity-Events)
- [Usage events](Reference-Activity-Events-Usage)
- [Containers](Usage-Containers)
- [Terminal](Usage-Containers-Terminal)
- [Troubleshooting containers](Troubleshooting-Containers)
