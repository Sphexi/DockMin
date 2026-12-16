Activity actions of Compose stacks, Swarm stacks, secret variable reveals and dismissals. Conventions, common detail keys and common failure reasons: [Activity events](Reference-Activity-Events). Stack export and import rows: [Export and import events](Reference-Activity-Events-Export-and-Import). Swarm services, nodes, configs and secrets: [Swarm events](Reference-Activity-Events-Swarm).

## Compose stacks

Every operation writes one row for success and for failure, with the stack's name as the target, in the stack's environment. Category `user_action`, except a `stack_restarted` written by `stack-restarter` and a `stack_redeployed` written by `container-updater`, which are `automation` with the rule and the run. Rows of Compose stacks carry no `kind` key.

| Action | Written by |
|---|---|
| `stack_created` | Create, including from a template |
| `stack_updated` | Save, and adding, editing or removing a file, and adding, replacing or removing a build context. None when a save changed nothing |
| `stack_deployed` | The first deployment, including the one that follows create |
| `stack_redeployed` | Redeploy, including the one that follows adopt with `Deploy now`; `container-updater` |
| `stack_started` | Start |
| `stack_stopped` | Stop |
| `stack_restarted` | Restart by a user (actor the user, category `user_action`); restart by `stack-restarter`. For a Swarm stack only `stack-restarter` writes it, with `kind` `swarm` |
| `stack_removed` | Remove |
| `stack_forgotten` | Forget |
| `stack_adopted` | Adopt, from a pasted file or from a read |
| `stack_files_read` | Read from host: one row for each read, whatever its result |

| Detail key | Present on |
|---|---|
| `stack_id` | All except `stack_files_read`. `stack_imported` carries it on success |
| `origin` | `stack_created` (`created`) |
| `compose_digest` | `stack_created`, `stack_updated`, `stack_deployed`, `stack_redeployed`, `stack_adopted`: SHA-256 of the file |
| `resolved_digest` | `stack_deployed`, `stack_redeployed`: SHA-256 of the resolved configuration with secret values masked |
| `compose_version` | Create, update, deploy, redeploy, start, stop, restart, adopt |
| `services` | Create, deploy, redeploy, adopt: the number of services. `stack_restarted`: the names of the services stopped and started |
| `variables`, `secret_variables` | `stack_created`: counts |
| `template` | `stack_created`: `{catalogue id}:{template key}`, or `custom:{template id}` for a [custom template](Operations-Templates-Custom), when the form was filled from a template the user could still use |
| `restricted` | Create, deploy, redeploy, adopt by an administrator: the options the file uses that a standard user would be refused |
| `control_created` | `stack_created`, `stack_adopted`: `true` when the stack's access control was created. `false` on adopt when a control on the name was kept |
| `stale_control_replaced` | `stack_created`: `true` when a control left by a stack that no longer exists was replaced |
| `dismissal_cleared` | `stack_created`, `stack_adopted`: `true` when the name had a dismissal that the action removed |
| `images`, `pull_requested`, `orphans_removed` | `stack_deployed`, `stack_redeployed`: the number of images in the file, whether `Pull the images again` was ticked, the number of orphan containers removed |
| `remove_orphans` | `stack_deployed`, `stack_redeployed`, `stack_removed`: whether orphans were to be removed |
| `pulled` | Deploy, redeploy, start, stop, remove: images pulled |
| `binding` | `stack_deployed`, `stack_redeployed`: comma-separated image binding results after pulls: `created`, `rebound`, `kept`, `skipped`, `not_recorded` |
| `events`, `exit_code`, `progress` | Deploy, redeploy, start, stop, restart (the start phase), remove, and their failures: Compose events seen, the exit status, the latest status of up to 12 resources such as `Container shop-web-1 Done` |
| `services_running`, `sub_resources` | Deploy, redeploy, start, stop, restart: services running, and member objects refreshed |
| `stale_controls_released` | Deploy, redeploy: controls released from volumes the project created |
| `preexisting_after_deploy` | Deploy, redeploy: count of networks and volumes read after `up` that carry no project label or have a control of their own |
| `volumes` | `stack_removed`: whether the volumes path was chosen |
| `volumes_removed`, `volumes_kept`, `controls_copied` | `stack_removed`: counts. `controls_copied` is the number of kept volumes that received a copy of the stack's control |
| `volumes_in_use` | `stack_removed`: count of volumes kept because a container outside the stack mounts them, when above zero |
| `volumes_changed_since_review` | `stack_removed`: count of volumes kept because they lost their project label or gained a control after the confirmation, when above zero |
| `containers` | `stack_removed`, `stack_adopted`: containers found |
| `control_released` | `stack_removed`, `stack_forgotten` |
| `deploy_requested` | `stack_adopted` |
| `trigger`, `references_updated`, `updated_references` | `stack_redeployed` by `container-updater`: `update`, the number of image references that changed, and the references ([Operations events](Reference-Activity-Events-Operations#container-updater)) |

- `stack_variable_revealed`, `stack_dismissed` and `stack_dismissal_cleared` do not start a refresh of the environment's counts.
- A refusal on access leaves no row, and so does a non-administrator's forget, adopt or read. Every other failure leaves a row.
- A row never holds a variable value, the content of a file, Compose output, Docker's text, a path beneath the data directory or a certificate.
- Failure reasons: those of [Troubleshooting stacks](Troubleshooting-Stacks) and `interrupted`.

## Git-backed stacks

| Action | Written when |
|---|---|
| `stack_git_source_updated` | Edit source. None when nothing changed, unless an administrator saves a source another user set |
| `stack_git_source_removed` | Detach from the repository |

| Written by | When | Detail keys |
|---|---|---|
| `stack_created` | Create from a repository | `source` `git`, `repository`, `ref_kind`, `ref`, `compose_path`, `commit`: the commit read |
| `stack_updated` | Pull. None when the stored files and commit already match | `trigger` `git`, `ref_kind`, `ref`, `commit_before` (when a commit was stored), `commit_after`, `compose_digest`, `file_changed`, `files_written`, `files_removed`, `compose_version`, `stack_id` |
| `stack_redeployed` | A sync by `stack-git-syncer` or by `webhook-receiver` with action `sync` | `trigger` `git`, `commit_before` (when a commit was stored), `commit_after`, and the keys of a redeploy |

| Failure `reason` | Cause |
|---|---|
| The `git_*` codes of [Git sources](Troubleshooting-Stacks-Git) | A create or Pull could not read the repository. A sync records them on the run, not as a stack row |
| `not_git_backed` | A Pull, edit of the source or detach on a stack with no source |
| `changed_since_review` | A Pull, source edit or detach whose page was out of date: the stored commit or the source changed after it loaded |
| `git_managed` | A change to the Compose file or a plain file of a Git-backed stack |
| `git_file_conflict` | A file in the repository is named like a local secret file |

| Detail key | Present on |
|---|---|
| `changed` | `stack_git_source_updated`: the names of the changed fields (`repository`, `ref_kind`, `ref`, `compose_path`), comma-separated |
| `repository`, `ref_kind`, `ref`, `compose_path` | `stack_git_source_updated`: the values after the edit. `stack_git_source_removed`: `repository` |
| `source_confirmed` | `stack_git_source_updated`: `true` when an administrator saved an unchanged source that another user set |
| `source_set_by` | `stack_redeployed` by a sync: the role the source counts as set by, `administrator`, `standard` or `unknown` |
| `ref_kind_before`, `ref_before` | `stack_git_source_updated`: the previous values, when the ref kind or the ref changed |
| `credential_changed`, `credential_cleared` | `stack_git_source_updated`: whether a token or user name was set, and whether the stored token was dropped because the repository host changed. Never the token |
| `stored_commit` | `stack_git_source_removed`: the commit whose files the stack keeps |

## Files, contexts and builds

| Row | Actor | Detail keys |
|---|---|---|
| `stack_created`, `stack_adopted` | User | `files`: the number of companion files stored. `secret_files`: the names of the secret ones, sorted and comma-separated. Never content |
| `stack_adopted`, from a read | User | `file_source`: `read`, `merged`, `generated` or, for a Swarm stack, `reconstructed`. With adopt as is, `as_is` `true`. From `Adopt everything on this host`, `onboarding` `true` |
| `stack_files_read` | User (an administrator) | See the table below |
| `stack_updated`, for a save | User | `file_changed`, `variables_changed`, `variables_removed` |
| `stack_updated`, for a file change | User | `file_written` (the name of the file added or replaced) or `file_removed` (the name removed), and `file_kind` (`plain` or `secret`), with `stack_id` and `compose_version`. A Swarm stack's row adds `kind` `swarm` |
| `stack_updated`, for a build context | User (an administrator) | `context_written` (the stored name of the context added or replaced) or `context_removed` (the name removed), `context_size` (bytes) and `context_digest` (SHA-256 of the archive), with `stack_id` and `compose_version` |
| `stack_deployed`, `stack_redeployed`, for a stack that builds | User (an administrator) | `built`, as described below |
| `stack_restarted` | User, category `user_action`; or `stack-restarter`, category `automation` | `method` `stop_start`, `services`, `stop_exit_code` (the exit status of the stop phase), `compose_version`; on failure `phase` (`stop` or `start`) and `unstarted` (the services the restart named). By `stack-restarter` also `trigger` `schedule`, `rule_id` and `rule_name` |

| `stack_files_read` key | Content |
|---|---|
| `file_source` | `read`, `merged`, `generated` or `reconstructed`, or `none` when a file is needed |
| `files_read` | The number of host files read: Compose files, environment files and referenced files together. `0` for a Swarm stack |
| `helper_container` | The full id of the helper container, for a Compose project, when one was created |
| `refused` | The distinct reasons files were refused, sorted and comma-separated, when any was |
| `fallback_reason` | Why the project's own files were not used, when a file was generated or none could be |
| `needs_file` | Why no file was produced, when none was |
| `kind` | `swarm` on a Swarm row |

- `built` is `{service}:{image id}:{build digest}:{built or reused}` for each service, comma-separated, the id and the digest cut to 12 hexadecimal digits. The text is cut at 480 characters and ends `,+{N}` for the entries left out. It is also set on a failed or interrupted run that had listed an image.
- `stack_files_read` is written once for each read from a host, with target type `stack` and the project or namespace name as the target id. It is a `success` when a file was produced and when none could be; the outcome is in `file_source` and `needs_file`. A standard user's request writes no row. A row holds no file content and no variable value.
- Failure rows of these actions use `file_missing`, `file_in_use`, `context_in_use`, `changed_since_review`, `not_running`, `self_protected` and the build refusals ([Troubleshooting stacks](Troubleshooting-Stacks)). A removal refused as `context_in_use` records the removed name.
- A row names a file and never holds its content, a digest of a secret file, or a path beneath the data directory. A build context row holds the archive's name, size and digest, never its content or build output.
- `stack_updated` for a context sets the context keys once the archive has passed validation, so a later refusal (`too_large`, a busy stack) records them.

## Swarm stacks

Swarm stack operations use the `stack_*` actions with `kind` `swarm` on every row of a stack whose name passed the name grammar. The target is the stack name as stored, in the environment. Category `user_action`, except a `stack_redeployed` written by `container-updater` and a `stack_restarted` written by `stack-restarter`, which are `automation`.

| Action | Written when | Keys specific to Swarm |
|---|---|---|
| `stack_created` | Create, step 1, in the request: the name is reserved, the checks ran, the stack is stored and the creator's access control is claimed. Nothing changed on the cluster | `control_created`, `stale_control_replaced`, `restricted` |
| `stack_updated` | `Save changes` stored a new file or variables, or a file was added, edited or removed. None when nothing changed | The keys of [Files, contexts and builds](#files-contexts-and-builds) |
| `stack_deployed` | The first deployment, a job started by `Create and deploy` | Counts of created, updated, removed, kept and unchanged objects; `failed_object` on failure |
| `stack_redeployed` | Every later deployment; `container-updater` | As `stack_deployed` |
| `stack_restarted` | One run of `stack-restarter` on a Swarm stack. None when nothing runs or the run is skipped | `trigger` `schedule`, `stack_id`, `services`, `force_updated`, `force_updated_count`, `jobs_left`, `scaled_to_zero_left`; `failed_object` on failure; `interrupted` |
| `stack_removed` | Remove | Removed and kept objects. Volumes are never removed |
| `stack_forgotten` | Forget | The stack's record only; the cluster is untouched. `control_kept` |
| `stack_adopted` | Adopt, from a pasted file or from a reconstruction, including `Adopt as is` | `members`, `control_created` |
| `stack_files_read` | One row for each reconstruction from the cluster | `file_source` `reconstructed`, `files_read` `0` |

| Detail key | Present on |
|---|---|
| `images`, `unpinned`, `remove_orphans` | `stack_deployed`, `stack_redeployed`: references in the file, references deployed without a digest, whether services no longer in the file were to be removed |
| `created`, `updated`, `removed` | `stack_deployed`, `stack_redeployed`; `removed` also `stack_removed`. Objects as `kind/name` joined by commas, cut to 512 characters, each with `{key}_count` |
| `unchanged_count` | `stack_deployed`, `stack_redeployed` |
| `kept`, `kept_count` | `stack_deployed`, `stack_redeployed`: objects Docker refused to remove because they are in use |
| `services`, `networks`, `configs`, `secrets` | `stack_removed`: counts removed |
| `networks_kept`, `configs_kept`, `secrets_kept` | `stack_removed`: counts kept (`configs_kept` and `secrets_kept` when above 0) |
| `volumes_kept` | `stack_removed`: volumes of the namespace visible on the manager |
| `controls_copied`, `controls_released` | `stack_removed`: controls copied to kept objects; own controls of removed members deleted. `controls_released` also on deploy and redeploy when above 0 |
| `control_released` | `stack_removed` |
| `control_kept` | `stack_forgotten` |
| `members` | `stack_adopted`: objects of the namespace found |
| `force_updated`, `force_updated_count` | `stack_restarted`: the services force-updated, as `service/<name>` joined by commas and cut to 512 characters, and their number. `services` carries the same number |
| `jobs_left`, `scaled_to_zero_left` | `stack_restarted`: member services left alone because they are jobs or scaled to zero |
| `failed_object` | Failure rows: `kind/name` |
| `progress` | Deploy, redeploy, remove: the latest events, such as `Service Shop_web Updated` |

- The keys of the Compose table also apply where a Swarm stack has the same operation: `stack_id`, `origin`, `compose_digest`, `resolved_digest`, `compose_version`, `services`, `variables`, `secret_variables`, `files`, `secret_files`, `file_source`, `as_is`, `onboarding`, `restricted`, `binding` and `sub_resources`.
- `image_bound` and `image_rebound` rows accompany a deploy or redeploy that changed a binding ([Usage events](Reference-Activity-Events-Usage#images)).
- A refusal on access leaves no row, and neither does an environment that is not a Swarm manager. Failure reasons: [Troubleshooting stacks](Troubleshooting-Stacks).
- A row never holds a variable or secret value, the content of a file, config content, a label value, an environment value, a registry credential, Docker's or a task's text, or a path beneath the data directory.

## Swarm deployment outcomes

Failed and unsettled Swarm operations write these rows.

| Row state | Meaning |
|---|---|
| Failure row | Carries the counts so far and `failed_object` |
| `interrupted` | The request ended and the operation then finished |
| `outcome_unknown` | The deadline passed, the operation did not settle within 30 seconds of it, or its result could not be recorded |
| `settled_late` | A second row written when an operation recorded as `outcome_unknown` ends |

A redeploy of a Swarm stack by `container-updater` is a `stack_redeployed` row with actor the subsystem, the rule and the run, category `automation`, `trigger` `update`, `references_updated` (the number of distinct references with a newer image), `updated_references` (the references), `kind` `swarm` and `remove_orphans` `false`. A refusal records a failure with the reason and the counts that caused it. `object_busy` records no row.

| Reason | Counts recorded when above zero |
|---|---|
| `pending_changes`, `restricted`, `changed_since_review` | None |
| `would_remove` | `remove_services`, `remove_networks`, `remove_configs`, `remove_secrets` |
| `would_create` | `create_services`, `create_networks`, `create_configs`, `create_secrets` |
| `drifted` | `drifted_services` |
| `unresolved` | `unresolved_references` |
| `credential_mismatch`, `credential_unavailable` | None. `container-updater` writes `image_update_refused` for the stack |

## Reveal and dismissal

Actor: a user, always an administrator.

| Action | Category | Target | Written when |
|---|---|---|---|
| `reveal_window_opened` | `authentication` | Type `user`, the user's id. No environment | The password entered to reveal a secret variable is accepted (`success`), or refused as locked out or wrong (`failure`) |
| `stack_variable_revealed` | `user_action` | Type `stack`, the stack's name as stored, in the stack's environment | A secret variable's value is shown, or the reveal is refused for a reason below |
| `stack_dismissed` | `user_action` | Type `stack`, the folded name, in the environment | A project or namespace that is not managed is dismissed from the list, or the dismissal is refused for a reason below |
| `stack_dismissal_cleared` | `user_action` | Type `stack`, the folded name, in the environment | A dismissal is restored. A restore that finds no dismissal writes no row. Creating or adopting a stack of the name removes its dismissal and sets `dismissal_cleared` on the `stack_created` or `stack_adopted` row instead |

| Action | Detail keys |
|---|---|
| `reveal_window_opened` | `method`: how the session signed in, `password` or `jwt`. `expires_at`: when the window ends. A failure row carries `reason`: `locked_out` or `bad_current_password` |
| `stack_variable_revealed` | `name`, `stack_kind` (`compose` or `swarm`), `variable`: the stack, its kind and the variable's name. `value_version`, `window_expires_at`, `reveals_left`. A failure row carries the first three keys and `reason` |
| `stack_dismissed` | `name`: the folded name. `stack_kind`: `compose` or `swarm`. `objects`: how many objects the dismissal names. A failure row carries `reason`: `not_leftovers_only`, `changed_since_review`, `too_many_objects`, `too_large` or the reason the host could not be read (`unreachable`, `unsupported`, `credentials`, `engine`, `outcome_unknown`, `not_swarm_manager`) |
| `stack_dismissal_cleared` | `name`: the folded name. `stack_kind`: `compose` or `swarm` |

- `value_version`: the random token stored with the value. `window_expires_at`: when the window ends. `reveals_left`: the reveals the window has left. Failure reasons of a reveal: `changed_since_review`, `secrets_unreadable`.
- A row never holds a variable value or a password. `value_version` is replaced whenever the variable is rewritten and is not derived from the value.
- A reveal refused because the window had closed writes no row. A request by a standard user, for a variable that does not exist or is not secret, or for an entry that is managed or absent from the host writes no row.

## See also

- [Activity events](Reference-Activity-Events)
- [Swarm events](Reference-Activity-Events-Swarm)
- [Export and import events](Reference-Activity-Events-Export-and-Import)
- [Compose stacks](Usage-Stacks)
- [Troubleshooting stacks](Troubleshooting-Stacks)
