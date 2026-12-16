`container-updater` refuses an update whose credentials cannot be used, holds an object after a refusal or a rollback, and in update mode can remove the images it replaced. Settings and modes: [Container updater](Operations-Automation-Container-Updater).

## Refusals and holds

A refusal is written in update mode only. Report mode counts these objects as failed objects with the same reason and writes nothing.

| Refusal reason | Cause |
|---|---|
| `credential_mismatch` | The bound set belongs to another registry address |
| `credential_unavailable` | The bound set is not granted to the environment, the owner holds no grant on it, or its secret cannot be used. A set that still exists at the same address is never replaced by anonymous access |
| `authentication_required` | The registry refused the anonymous check of a reference with no usable binding |
| `private_address` | The registry or its token service is on a private network and no registry entry is granted to the environment at the registry address |

- A refusal fails the object in the run that writes it: `image_update_refused`, result `failure`, reason as above.
- A reference with no binding, and a `credential_missing` binding, are checked and pulled anonymously. They are refused only with `authentication_required` and `private_address`.
- The registry failures (`dns`, `tcp`, `tls`, `certificate`, `authentication`, `address_refused`, `not_found`, `rate_limited`, `no_digest`, `protocol`, `timeout`) are not refusals. They fail the object with the check's reason in every mode and write nothing.

A hold stops an object from being tried again. A held object is counted `held`. Nothing is written and it is not a failure, so it does not disable the automation. Holds are stored per automation, environment and object, apart from the activity log, and apply to `webhook-receiver` as well.

| Hold | Starts with | Held while | Applies to |
|---|---|---|---|
| Refusal | `image_update_refused` row of the automation | The object would be refused for the same references and reasons | Containers, Compose stacks, Swarm services, Swarm stacks |
| Rollback | `container_update_rolled_back` row of the automation, except one with `verify_failure` `interrupted`, and one that restored the original because the host did not answer (`outcome_unknown`) | The automation would deploy the same thing again: for `update_available`, the registry's digest equals the digest that failed; for `local_newer`, the local image id equals the image that failed | Containers |
| Permanent recreate refusal | A `container_recreated` failure row of the automation with reason `restricted_option`, `not_recreatable` or `invalid` | That row is the newest recreate row of the automation on the container | Containers |
| Service rolled back | The newest `service_updated` or `service_rolled_back` row of the automation on the service is one of the rows listed below the table | The registry's digest equals the digest that failed. A new digest is a new attempt | Swarm services |
| Stack rolled back by Swarm | A member service shows a Swarm rollback that completed or paused after the automation's newest `stack_redeployed` row | A member would be sent the digest that failed. A failed digest that cannot be read holds the stack | Swarm stacks |
| Permanent service refusal | A `service_updated` failure row of the automation with reason `restricted` | That row is the newest `service_updated` row of the automation on the service | Swarm services |
| Permanent stack refusal | A `stack_redeployed` failure row of the automation with reason `would_remove`, `would_create`, `drifted` or `restricted` | That row is the newest `stack_redeployed` row of the automation on the stack | Swarm stacks |
| Permanent Compose stack refusal | A `stack_redeployed` failure row of the automation with reason `restricted`, `refused_construct` or `invalid` | That row is the newest `stack_redeployed` row of the automation on the stack. A user action on the stack or on one of its project containers releases it | Compose stacks |
| Credential renewal refusal | A `service_credentials_refreshed` failure row of the automation with reason `legacy_networks` | That row is the newest renewal row of the automation on the service | Swarm services |

The rows that start a service rolled back hold: a `service_rolled_back` row; a failed `service_updated` row with `verify_failure` `rolled_back_by_swarm` or `rollback_paused`; a successful `service_updated` row with `verify_failure` `still_updating` while the service shows a Swarm rollback that completed or paused.

For a stack rolled back by Swarm, the failed digest is the digest in the member's previous configuration when Swarm kept one, else the digest dockmin last sent.

## Failed rollback

The update failed and the original container could not be restored.

| Item | Value |
|---|---|
| Counted | `rollback_failed` and `failed` |
| `container_recreated` row | `rollback_failed: true` and `kept_as` |
| `container_update_rolled_back` row | Result `failure`, reason `rollback_failed`, with `kept_as` (the name the original was left under), `stage` (the update step that failed) and `rollback_step` (the rollback step that failed) |
| Notification | `update_rolled_back` or `webhook_rolled_back`, titled as a failed rollback ([Event types](Administration-Notifications-Event-Types#event-types)) |
| Action | Remove a replacement that is left, rename the container in `kept_as` back and start it |

An update step that timed out is recorded with the reason `outcome_unknown`. The host is read again, and the original is restored when the state is certain: counted `rolled_back`. Otherwise it is counted `rollback_failed`. No hold starts in either case, so a later run tries again once the original is back ([Interrupted recreates](Usage-Containers-Recreate-and-Duplicate#interrupted-recreates)).

An update that failed its verification keeps its hold, also when its rollback is finished later. The hold of a container that is no longer on the host is deleted at the next run.

A container that shares the network of the updated one and cannot be put back writes the same `container_update_rolled_back` row, with the updated container in `joined`.

## Releasing a hold

A hold ends when any of these happens:

| Release | Detail |
|---|---|
| A user acts on the object | Any user action recorded for it after the row. For a Swarm stack, an action on any of its services releases as well. An action in the same second as the row does not release |
| The verification settings change | An edit of `verify_seconds` ends the rollback holds on containers and Swarm services; an edit of `require_healthy` ends those on containers |
| A newer row of the automation | A later `container_recreated` (container), `stack_redeployed` (stack) or, for a Swarm service, `service_updated` or `service_credentials_refreshed` row of the automation on the object |
| The cause changes | A different refusal reason or reference; causes by hold are listed below the table |

- The cause changes: for `authentication_required`, the image is bound to a credential set; for `private_address`, a registry entry is granted to the environment at the registry address; for the rollback holds, the registry has a new digest or the local image differs.
- A hold on a Compose stack with a refusal does not stop the stack's other references from being updated. A Swarm stack with a refused reference is not redeployed ([Swarm stacks](Operations-Automation-Container-Updater-Swarm#swarm-stacks)).
- A report run ignores holds. A dry run applies them.
- No other edit of the automation ends a hold: not its name, target, schedule, action or image removal, nor a pause, resume, disable or enable. Deleting the automation deletes its holds.
- Activity retention does not end a hold.
- A hold whose content could not be read when dockmin was upgraded holds the object until a user acts on it or a newer row of the automation replaces it.
- A refusal that depends on a reference the update check does not look at holds a Swarm stack while that reference's binding would still be refused. The redeploy resolves every reference of the stack's file; the hold is judged again from the bindings without reading any secret.

## Removal of replaced images

With `prune_replaced` on, an update records the image it replaced. A later run removes that image once the grace period has passed and nothing needs it. Off by default.

| Item | Behaviour |
|---|---|
| Offered to | Administrators. The fields are not shown to a standard user |
| Refused on save | `action` `report`; a Swarm service target; an automation whose owner is not an administrator, whoever saves |
| Removes as | The automation's owner, who must still be an administrator when the run removes. The removal is never forced |
| Grace period | `prune_after_hours`, counted from the time the update was recorded |
| Order in a run | After the updates. Not begun once the start budget has ended ([Caps and start budget](Operations-Automation-Container-Updater#caps-and-start-budget)) |

The three refusals shown on save, beside `prune_replaced`: [Troubleshooting](Troubleshooting-Automation-Forms#messages-when-saving-a-form).

### What is recorded

| Update | Recorded |
|---|---|
| A container recreated onto a different image | The image the container ran before. Target: the new container |
| A Compose stack redeployed | Each image a container of the stack ran before and none runs afterwards. Target: the stack |
| A Swarm stack redeployed | Nothing |
| A Swarm service updated | Not applicable: `prune_replaced` is refused for a service target |
| A failed or rolled-back update, a recreate onto the same image, a report run, a dry run | Nothing |

- A record is written after the update succeeded. One record exists per automation, environment and image; a later update of the same image replaces its time and target.
- A record that cannot be written is logged as `replaced_image_record_failed`. The update stands and the image is kept. A stack whose containers could not be read before the redeploy records nothing (`stack_images_unreadable`).
- Records are deleted with the automation and with the environment.

## Checks in a run

A run examines the 20 oldest records whose grace period has passed and removes at most 10 images. It reads every container on the host, and the images of every Swarm service when the host is an active Swarm manager, in the service's current and previous specification. The first check that applies to a record decides.

| Order | Condition | Counted | Record |
|---|---|---|---|
| 1 | A user acted on the image inside the suppression window | `prune_waiting` | Stays |
| 2 | The host no longer has the image | Not counted | Deleted |
| 2 | The image's configuration is too large to read | `prune_failed` | Stays |
| 3 | The image carries a tag | `prune_kept` | Deleted |
| 4 | The update has not settled: the new container is not running or reports unhealthy, or a container of the stack is not running. A new container that no longer exists counts as settled | `prune_waiting` | Stays |
| 5 | The record is older than the longer of 30 days and the grace period plus one day | `prune_kept` | Deleted |
| 6 | A container, running or not, uses the image | `prune_kept` | Stays |
| 7 | A Swarm service names one of the image's digests, in its current or previous specification | `prune_kept` | Stays |
| 8 | The host reports images that depend on it | `prune_kept` | Deleted |
| 8 | The image became in use, its references changed since it was read, its lock is held, or a user acted on it while the run waited | `prune_waiting` | Stays |
| 8 | The image is gone when removed | Not counted | Deleted |
| 8 | The removal failed for another reason, or the host could not be reached | `prune_failed` | Stays |
| 8 | Removed | `pruned` | Deleted |

| Phase ends early | Logged as |
|---|---|
| The automation was saved, replaced or deleted after the run began | `image_prune_stopped`, `rule` |
| The owner is not an administrator, or lost access | `image_prune_stopped`, `owner` |
| The host could not be read | `image_prune_host_unreadable`, `image_prune_stopped`, `unavailable` |
| An unexpected error | `image_prune_phase_failed`. Counted `prune_failed` as 1 |

- Counts of the prune phase never change the run's outcome.
- A record that stays is examined again by the next run. The 20 oldest due records are examined first, so records that stay can delay newer ones until they are removed or age out.
- Turning `prune_replaced` off by editing the automation deletes its waiting records. Nothing is removed. Disabling, pausing or changing `prune_after_hours` keeps them.
- Each removal is an `image_removed` activity row by `container-updater`, with the automation and the run ([Activity events](Reference-Activity-Events-Operations#container-updater)).

### Where it is shown

| Place | Content |
|---|---|
| Automation page | `Replaced images waiting`, when the automation holds records: the count and, when known, `the oldest due {time}` |
| Enable and Run now confirmations | The removal rule and `Nothing else is removed except the container each update replaces.` ([Confirmations](Operations-Automation-Container-Updater-Confirmations#confirmations-for-update-mode)) |
| Delete confirmation | The count of waiting images, which stay on the host ([Delete an automation](Operations-Automation#delete-an-automation)) |
| Run detail | `pruned`, `prune_waiting`, `prune_kept`, `prune_failed`; in a dry run `would_prune`, `would_prune_images` ([Run detail](Operations-Automation-Container-Updater#run-detail)) |

## See also

- [Container updater](Operations-Automation-Container-Updater)
- [Swarm services and stacks](Operations-Automation-Container-Updater-Swarm)
- [Credential bindings](Usage-Images-Credential-Bindings)
- [Remove and prune images](Usage-Images-Remove-and-Prune)
- [Troubleshooting automation](Troubleshooting-Automation)
