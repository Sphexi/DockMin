Activity actions of environments, images, networks, volumes, sign-in, users, teams and access controls. Conventions, common detail keys and common failure reasons: [Activity events](Reference-Activity-Events). Container actions: [Container events](Reference-Activity-Events-Containers).

## Environments

Category `user_action`. Every action is written for success and for failure.

| Action | Target | Written when | Detail keys |
|---|---|---|---|
| `environment_created` | `environment` | An environment is added | `name`, `endpoint`, `status`, `failed_stage`, `tls_warnings` (remote only), `registry_grants`: the ids of the registry entries granted at create, comma-separated, only when any were granted |
| `environment_updated` | `environment` | An edit changes the name or the connection | `previous_name`, `name`; `previous_endpoint`, `endpoint`, `status`, `failed_stage` when the connection changed; `tls` (`replaced` or `removed`) |
| `environment_connection_tested` | `environment` | `Test connection` is chosen on the environment page | `status`, `failed_stage`, `recorded` (`false` when the connection changed during the test) |
| `environment_deleted` | `environment` | An environment's deletion is confirmed | `name`, `kind`, `endpoint`, `rules`, `job_runs` |
| `environment_tags_set` | `environment` | An environment's tags change | `added`, `removed`: tag names |
| `environment_group_assigned` | `environment` | An environment's group changes | `group`, `previous_group` |
| `environment_access_granted`, `environment_access_revoked` | `environment` | A grant to a user or team is added or removed | `grantee_type` (`user` or `team`), `grantee` |
| `environment_group_created` | `environment_group` | A group is created | `name` |
| `environment_group_updated` | `environment_group` | `Save group` changes the name or description | `previous_name`, `name` when renamed |
| `environment_group_deleted` | `environment_group` | A group's deletion is confirmed | `name`, `ungrouped` |
| `environment_group_access_granted`, `environment_group_access_revoked` | `environment_group` | A grant on a group is added or removed | `grantee_type`, `grantee` |
| `tag_created` | `tag` | `Create a tag` is submitted | `name` |
| `tag_deleted` | `tag` | A tag's deletion is confirmed | `name`, `environments` |

- An edit that changes neither the name nor the connection records no `environment_updated` row. An assignment or tag change that changes nothing records no row.
- Failure reasons of `environment_deleted`: `automation_running`; `already_deleting` while another deletion of it runs; `not_permitted` when the account was disabled or lost the role meanwhile; `shutdown` when dockmin stopped during the deletion.
- `environment_reachable` and `environment_unreachable` are written by `environment-snapshot-refresher` ([Operations events](Reference-Activity-Events-Operations#jobs-and-scheduler)).

## Adopt everything

`Adopt everything on this host` ([Adopt everything](Usage-Environments-Adopt-Everything)) writes one row for each target it adopts, binds or assigns. Actor type `user` (an administrator), category `user_action`. Starting the review, the confirmation and a refused apply write no row.

| Target type | Action | Target id | Detail keys |
|---|---|---|---|
| `stack` | `stack_files_read` | The project or namespace name | The keys of [Compose stack events](Reference-Activity-Events-Stacks#compose-stacks). Written during the review, before the confirmation |
| `stack` | `stack_adopted` | The project or namespace name | `onboarding` `true`, `as_is` `true`, `file_source` (`read`, `merged`, `generated` or `reconstructed`), and the keys of [Compose stack events](Reference-Activity-Events-Stacks#compose-stacks). `control_created` is `true` when a control was claimed for the owner and team |
| `image_binding` | `image_bound` | The canonical reference | `verified` `true`, `pulled` `false`, `credential_set_id`, `anonymous` (`false`), `digest`: the registry digest that matched the local image |
| The object's type | `resource_control_created` | The object's id | `onboarding` `true`. `candidate_source` for a volume that took its owner from the ownership backfill. With an owner only: `owner_user_id` and `access_level` (`write`). With a team: `access_level`, `public` (`false`), `administrators_only` (`false`), `users` (`0`) and `teams` (`1`) |

- An image that has a binding by the time of the apply, and an image whose choice is anonymous, is skipped and writes no `image_bound` row. A refused bind is a failure row.
- An object that the apply finds already controlled is skipped before the write and writes no `resource_control_created` row.
- A stack adoption or a write that its own operation refused or that failed is a failure row with `reason` and `message`.
- Every skipped and failed target is reported on the result page.
- A row holds no file content, no variable value and no credential. `image_bound` names a credential set by id.

## Images

Every action is written for success and for failure. A tag that changes nothing writes no row.

| Action | Target | Written by |
|---|---|---|
| `image_pulled` | The image id once the pull ended. None for a failure | Pull; `container-updater` and `webhook-receiver` |
| `image_pushed` | The image id | Push |
| `image_tagged` | The image id | Tag |
| `image_untagged` | The image id | Untag |
| `image_removed` | The image id | Remove, bulk removal, prune; `container-updater` after a grace period |
| `image_bound` | `image_binding`, the canonical reference | A pull, push, create, recreate, Swarm service change or Swarm stack deployment that created the binding; `Adopt everything on this host`; `Bind unbound images` |
| `image_rebound` | `image_binding`, the canonical reference | An administrator's choice that changed a binding, on a pull, a push or the rebind page |
| `image_binding_removed` | `image_binding`, the canonical reference | A reap; an administrator's `Anonymous` choice on a pull or push |
| `image_binding_credential_missing` | `image_binding`, the canonical reference | Deleting a registry set or changing its address |
| `image_bindings_reaped` | `environment` | A reap. The count is in `count` |

Binding rows are written with the operation that caused them, scoped to the environment.

| Detail key | Present on |
|---|---|
| `reference` | `image_pulled`, `image_pushed`, `image_tagged`, `image_untagged`: the canonical reference |
| `credential_set_id`, `anonymous`, `credential_source` | Pull and push |
| `digest`, `binding` | Pull and push that ended cleanly: the digest observed, and the binding result ([`binding` values](#binding-values)) |
| `trigger`, `remote_digest` | `image_pulled` by `container-updater`: `update`, and the digest the registry reported at the check |
| `replaced_image_id` | Tag: the image the reference moved from |
| `references`, `force`, `in_use_containers`, `size` | Remove |
| `force`, `in_use_containers`, `untagged`, `deleted` | Untag |
| `untagged`, `deleted` | Remove |
| `unreviewed_untagged` | Remove, when the host untagged references that were not reviewed |
| `credential_set_id`, `anonymous` | `image_bound`, `image_rebound`. `anonymous` is `false` on `image_bound` |
| `digest`, `verified` (`true`), `pulled` (`false`) | `image_bound` from `Adopt everything on this host` and from `Bind unbound images` |
| `bulk` (`true`) | `image_bound` from `Bind unbound images`. One row for each binding; the rows of one apply share a request id |
| `previous_credential_set_id`, `previous_state` | `image_rebound` |
| `registry_digest`, `verified` (`true`), `removed` (`true`) | `image_rebound` from the rebind page. `removed` for an `Anonymous` choice, which deletes the binding and sends no request |
| `credential_set_name`, `missing_reason` | `image_binding_credential_missing`, with `credential_set_id`. `missing_reason` is `deleted` or `address_changed` |
| `state` | `image_binding_removed`, with `credential_set_id`. An `Anonymous` choice adds `reason` `anonymous_choice` |
| `replaced_at`, `replaced_target_type`, `replaced_target` | `image_removed` by `container-updater`: when the update was recorded, `container` or `stack`, and the id of the new container or the name of the stack |

Reasons specific to images:

| Reason | Cause |
|---|---|
| `credential_unavailable`, `credential_mismatch`, `credential_choice_required` | The credential errors of a pull or push |
| `not_found_or_denied`, `pull_failed`, `push_failed` | The registry's answer |
| `reference_changed`, `replaced_changed`, `references_changed`, `in_use_changed` | Something changed since the review |
| `pinned`, `not_bound`, `binding_changed` | Rebind: the reference is pinned by digest, has no binding, or the binding changed since the review |
| `anonymous_choice` | A binding without a pull was asked to bind anonymously. A failure of `image_bound` |
| `image_in_use`, `image_has_dependents` | Docker or the confirmation refused the removal |

A failed rebind also records the reason an unavailable set gives (`missing`, `not_granted_environment`, `not_granted_user`, `secret_unreadable`, `token_exchange_failed`, `credential_mismatch`) or the kind of a failed registry check (`dns`, `tcp`, `tls`, `certificate`, `authentication`, `not_found`, `rate_limited`, `no_digest`, `protocol`, `timeout`, `address_refused`).

## Binding values

A pull, push, container create or recreate, Swarm service change and Swarm stack deployment record what they did to the image binding as `binding`.

| Value | Meaning |
|---|---|
| `created` | The reference had no binding |
| `rebound` | An administrator's explicit choice changed the set, or a pull that named or was offered a set repaired a `credential_missing` binding |
| `removed` | An administrator chose `Anonymous` against a binding that names a set |
| `kept` | The binding already names the set used, or differs and was not changed because the caller did not choose against it |
| `skipped` | The set no longer exists, a `credential_missing` binding was not repaired, or an anonymous pull had no binding to remove |
| `not_recorded` | Swarm service create or edit, and Swarm stack deployment: no binding was recorded |

- A Swarm service create or edit also records `digest_pinned` as `false` when the registry did not answer and the service was stored with the image as typed.
- A Swarm stack deployment records `binding` for each reference sent to a service.
- A standard user's refused credential choice is recorded with the reason `restricted`. A Swarm stack that needs a choice between several sets answers `credential_choice_required`.

## Networks

Every action is written for success and for failure.

| Action | Target | Written by |
|---|---|---|
| `network_created` | The new network's id. None for a failure | Create |
| `network_removed` | The network's id | Remove, prune |
| `network_connected` | The container's id | Attach |
| `network_disconnected` | The container's id | Detach |

| Detail key | Present when |
|---|---|
| `name` | `network_created`, `network_removed`: the network's name. `network_connected`, `network_disconnected`: the container's name |
| `driver` | `network_created`, `network_removed` |
| `scope` | `network_created`: `local` or `swarm`. Absent for a plugin driver, whose scope the Engine decides |
| `internal`, `attachable`, `ipv6` | `network_created` |
| `subnets`, `gateways`, `ip_ranges` | `network_created`: comma-separated, empty when none |
| `option_keys` | `network_created`: the option keys, comma-separated. Values are never recorded |
| `ipam_option_keys` | `network_created`: the IPAM driver option keys, comma-separated, empty when none. Values are never recorded |
| `ipam_driver` | `network_created`: the IPAM driver, present when it is not `default` |
| `labels` | `network_created`: the number of labels. Keys and values are never recorded |
| `restricted` | `network_created` by an administrator: `driver` (macvlan, ipvlan or a plugin driver), `addressing`, `ipam_driver`, `ipam_options`, and the option keys outside the standard list |
| `network_id`, `network_name` | `network_connected`, `network_disconnected` |
| `aliases` | `network_connected`: the number of aliases |
| `ipv4_address`, `ipv6_address` | `network_connected`: the address typed, or `null` |

Reasons specific to networks:

| Reason | Cause |
|---|---|
| `network_predefined` | Removal of a predefined or system network |
| `network_in_use` | Removal of a network that containers or services use |
| `network_gone`, `container_gone` | The object no longer exists |
| `invalid` | Also an attach refused before Docker was asked, or a subnet that overlaps another network |
| `self_protected` | Detach of the container dockmin runs in |

## Volumes

Every action is written for success and for failure. Export and import: [Export and import events](Reference-Activity-Events-Export-and-Import).

| Action | Target | Written by |
|---|---|---|
| `volume_created` | The volume's name. None when the form was refused | Create; a container create or duplicate that makes volumes (one row for each volume claimed, linked to the container); a stack deployment |
| `volume_removed` | The volume's name | Remove, bulk removal, prune, removal with its containers |
| `resource_control_created` | The volume's name | An owner assignment, one row for each volume assigned; `Adopt everything on this host` |

| Detail key | Present when |
|---|---|
| `driver` | `volume_created`, `volume_removed` |
| `option_keys` | `volume_created`: the option keys, comma-separated. Values are never recorded |
| `labels` | `volume_created`: the number of labels. Keys and values are never recorded |
| `restricted` | `volume_created` by an administrator: `driver` for a driver other than `local`, `options` when options were set |
| `stale_control_replaced` | `volume_created`: a control left on the name by a volume removed outside dockmin was replaced by the new owner's |
| `preexisting` | `volume_created`: a volume of the name appeared before the create and differs from the request. No control was placed |
| `via_container`, `anonymous` | `volume_created` written by a container create: the container's id, and whether the volume is anonymous |
| `in_use_containers` | `volume_removed`: the number of containers using the volume when it was removed |
| `force` | `volume_removed`: `true` when it ended a removal with containers |
| `containers_removed` | `volume_removed`: the number of containers removed first. `0` otherwise |
| `batch` | `volume_removed`: `true` for a bulk removal |
| `backfill` | `resource_control_created` from an owner assignment: `true` |
| `candidate_source` | `resource_control_created` from an owner assignment: `container_control`, or `activity` when any mounting container's owner came from the activity log. From `Adopt everything on this host`, set for a volume that took its owner from the creation record |
| `containers` | `resource_control_created` from an owner assignment: the short ids of the mounting containers, comma-separated |
| `owner_user_id`, `access_level` | `resource_control_created` from an owner assignment: the owner, and `write` |

- `control_created` is `false` on `volume_created` when its ownership could not be saved. `control_released` is `false` on `volume_removed` when the control could not be deleted.
- A removal with containers writes a `container_removed` row for each container it removes and a `volume_removed` row for the volume. Its rows carry `force` and `containers_removed`.
- A container create that makes volumes records `volumes_claimed` and, when any were left alone, `volumes_preexisting` on its `container_created` row.
- A deployment that creates a volume releases a control left on a name whose volume no longer exists. The stack row records `stale_controls_released`. A stack removal that copies its control onto volumes records `controls_copied` on the stack row.
- A refused force run leaves no row. So does an owner assignment refused because its plan changed.
- The candidate owner of a container with no control is the actor of its newest successful `container_created` row whose actor is a user, unless a successful `resource_control_deleted` row for the container is newer. Failure rows and automation rows are not counted.
- A mountpoint, a driver option value and a label value are never recorded.

Reasons specific to volumes:

| Reason | Cause |
|---|---|
| `volume_in_use` | Removal of a volume that containers mount |
| `self_protected` | The container dockmin runs in has the volume mounted. |
| `self_protected`, export | Also while dockmin's own mounts on the host are unknown, and for a volume bound to a path dockmin's container mounts |
| `self_protected`, import | A `device` option names such a path |
| `volume_gone` | The volume no longer exists |
| `volume_changed` | `container_created`: a volume changed while a standard user's container was being created |
| `changed_since_review` | The creation time or the use differs from the confirmation |

## Users and access

Category `user_action` unless the table says otherwise.

| Action | Written by | Target | Detail keys |
|---|---|---|---|
| `login` | Sign-in | `user` | `address`, `method` (`password` or `jwt`). Failures: `reason`, `username` or `identity`, and `locked` `true` on the failed attempt that places a lockout |
| `logout` | Sign-out; an access platform session ended | `user` | `address`. Platform end also: `method` `jwt`, `reason` (`platform_assertion_ended`, `platform_identity_changed`, `session_replaced` or `password_sign_in_disabled`) |
| `bootstrap` | First-run setup. Category `authentication` | `user`, the new administrator | `address`. Failure by an anonymous actor: `address`, `reason` (`bad_setup_token` or `validation_failed`), for `validation_failed` also `fields`, and `suppressed` |
| `lockout_cleared` | `Lift the lock`; the `clear-lockout` command | `user` | `name`, `locks_lifted` (`0` when there was no lock), `address`; the command records `source`, `subject` and `locks_lifted` |
| `password_change` | Own password change | The actor | `tokens_revoked`, `webhook_tokens_revoked`, `address`. Failures: `reason` `bad_current_password` or `locked_out` |
| `password_reset` | Administrator reset | `user` | `name`, `tokens_revoked`, `webhook_tokens_revoked`, `address` |
| `sessions_revoked` | `End all sessions` | `user` | `name`, `sessions_ended`, `tokens_revoked`, `webhook_tokens_revoked`, `address` |
| `profile_updated` | Own username change | The actor | `name`, `old_username`, `address` |
| `token_created`, `token_revoked` | Create or revoke a token | The owner | `label`, `prefix`, `address` |
| `user_created` | Create a user; a just-in-time account from an access platform | `user` | `name`, `role`, `address`; from an access platform also `method` |
| `user_updated` | Username or role change; identity link | `user` | `name`, `old_username` after a rename, `old_role` and `new_role` after a role change, `address`; identity keys `external_identity_set`, `previous_external_identity`, `external_identity_cleared` |
| `user_enabled`, `user_disabled` | Enable, disable | `user` | `name`, `address` |
| `user_deleted` | Delete | `user` | `name`, `address` |
| `team_created`, `team_deleted` | Create, delete a team | `team` | `name` |
| `team_renamed` | Rename | `team` | `old_name`, `new_name` |
| `team_member_added` | Add a member | `team` | `user_id`, `leader` |
| `team_member_removed` | Remove a member | `team` | `user_id` |
| `team_leader_changed` | Appoint or dismiss a leader | `team` | `user_id`, `leader` |
| `resource_control_created` | `Create control`; adoption with ownership | The object's type and id (a stack's name), in its environment | `access_level`, `public`, `administrators_only`, `users`, `teams`: the counts; `onboarding` `true` from adoption |
| `resource_control_updated` | `Save control` | The same | The same keys |
| `resource_control_deleted` | `Remove control` | The same | None |

| `login` failure reason | Cause |
|---|---|
| `jwt_unlinked` | The identity is linked to no account and just-in-time accounts are off, or the instance is offline for a restore or re-key and no account is created |
| `jwt_account_disabled` | The linked account is disabled |
| `jwt_username_invalid` | A just-in-time account's name fails the username form, or the username claim is absent |
| `jwt_username_taken` | A just-in-time account's name belongs to another account |
| `unknown_user` | No account has the name |
| `bad_password` | The password is wrong |
| `account_disabled` | The account is disabled |
| `locked_out` | A lockout is in force. One row a minute for each address; the next row counts the others in `suppressed` |
| `server_busy` | Too many sign-ins were being checked. Recorded as `locked_out` is |
| `commit_failed` | The session could not be written |
| `password_sign_in_disabled` | Password sign-in of a standard user while `DOCKMIN_JWT_PASSWORD_SIGN_IN` is `administrators` |

- Every `login` row, success or failure, carries `method`.
- A refused identity is recorded once per distinct token, not once per request. The process remembers the last 1,000 tokens; a restart records a token's refusal once more. A refusal names the account as target when one is known. A token that does not verify writes no row.
- A save or removal of a control refused because the control changed since the page loaded is a failure with reason `changed_since_review`.
- The log line `access_refused` names the branch that refused: `no_environment_access`, `malformed_id`, `no_access`, `below_required`, `local_socket_read_only`.
- Environment and environment group grants: [Environments](#environments).

## Custom templates

Category `user_action`, actor type `user`, target type `custom_template`, the template's id as target id. No environment. Every action is written for success and for failure.

| Action | Written when | Detail keys |
|---|---|---|
| `custom_template_created` | A template is saved | `title`, `kind`, `compose_digest`, `variables`: the count, `source` (`local` or `git`); `from_stack` `true` when the form started from a stack; for `git`: `repository`, `ref_kind`, `ref`, `compose_path`, `commit` |
| `custom_template_updated` | An edit changes the title, description, Compose file or variables | `title`, `kind`, `compose_digest`, `variables` |
| `custom_template_deleted` | A deletion is confirmed | `title`, `kind`, `compose_digest`, `variables`, `source` (`local` or `git`) |
| `custom_template_shared` | An administrator shares a template with every user or stops sharing it | `title`, `kind`, `compose_digest`, `variables`, `shared` (`true` or `false`) |
| `custom_template_refreshed` | A Refresh replaces the stored Compose file of a template from a repository with the repository's current one | `title`, `repository`, `ref_kind`, `ref`, `commit_before`, `commit_after`, `compose_digest` |
| `custom_template_git_source_updated` | An edit of a template's repository, ref, path or credential changes something | `title`, `changed`: the changed field names (`repository`, `ref_kind`, `ref`, `compose_path`, `username`), comma-separated, `repository`, `ref_kind`, `ref`, `compose_path`, `credential_changed`, `credential_cleared`; `ref_kind_before` and `ref_before` when they changed |
| `custom_template_git_source_removed` | A template's repository source is detached; the template keeps its text | `title`, `repository`, `stored_commit` |

| Failure `reason` | Cause |
|---|---|
| `invalid` | A title, description, Compose file or variable is not acceptable |
| `refused_construct` | The Compose file holds a construct a stack cannot use |
| `too_many` | The owner holds 100 templates, or the instance holds 1,000 |
| `changed_since_review` | The template changed or was deleted after the form or confirmation was shown |
| `git_managed` | The Compose file of a template from a repository was edited |
| `credential_unreadable` | The stored token cannot be opened with the keys held |
| `git_not_https`, `git_userinfo_refused`, `git_address_refused`, `git_timeout`, `git_tls`, `git_network`, `git_status`, `git_auth_failed`, `git_repository_not_found`, `git_too_many_redirects`, `git_redirect_refused`, `git_protocol_unsupported`, `git_object_format_unsupported`, `git_ref_not_found`, `git_path_not_found`, `git_not_a_file`, `git_symlink_refused`, `git_submodule_refused`, `git_lfs_refused`, `git_file_too_large`, `git_too_large`, `git_invalid_response`, `git_remote_error`, `git_busy`, `git_commit_not_fetchable` | A create or Refresh could not read the Compose file from the repository |

- An edit or a sharing change that changes nothing writes no row.
- A Refresh that finds the same commit and text, and a source edit that changes nothing, write no row.
- A Refresh, source edit or Detach by a user who is not the owner or an administrator is refused as not found and writes no row.
- The token is in no detail key.
- A failed create or Refresh also carries the reasons a pasted file is refused with, and `credential_unreadable`.
- A request for a template the caller may not see is refused as not found and writes no row.

## See also

- [Activity events](Reference-Activity-Events)
- [Container events](Reference-Activity-Events-Containers)
- [Activity log](Administration-Activity)
- [Access control](Usage-Access-Control)
