`container-updater` compares the images its target runs with their registries. In update mode it pulls a newer image and recreates the containers that run it, redeploys a stack, or updates a Swarm service.

## Settings and modes

| Setting | Accepted values | Default |
|---|---|---|
| `action` (`Action`) | `report`, `update` | `report` |
| `verify_seconds` (`Watch each recreated container, in seconds`) | 0 to 300 | 30 |
| `require_healthy` (`Require a healthy container`) | on, off | on |
| `prune_replaced` (`Remove replaced images`) | on, off | off |
| `prune_after_hours` (`Grace period before removing a replaced image, in hours`) | 1 to 720 | 24 |

- Targets: container, Compose stack, Swarm stack, Swarm service, labels, name patterns. Every container in the environment is not offered. Each name of a container, stack or service target is handled as its own object ([Names](Operations-Automation-Targets#names)).
- A container that Compose manages cannot be named as a container target: saving, enabling and resuming are refused.
- `verify_seconds`, `require_healthy`, `prune_replaced` and `prune_after_hours` apply to update mode. `prune_replaced` and `prune_after_hours` are offered to administrators only ([Removal of replaced images](Operations-Automation-Container-Updater-Holds-and-Cleanup#removal-of-replaced-images)).
- `verify_seconds` is also how long a Swarm service is watched after its update. `require_healthy` does not apply to Swarm services.
- The new-automation form selects `Report`.

| Mode | Does | Writes |
|---|---|---|
| `report` | Checks the references of the target and lists the ones with a newer image in the run detail. Pulls nothing, changes no container, service or stack | No activity event. For containers and Compose stacks, the update status of each reference ([Images](Usage-Images-Update-Checks)) |
| `update` | Pulls newer images, recreates containers, redeploys a Compose stack or a Swarm stack, updates a Swarm service, and renews stored registry credentials of Swarm services | Activity events ([Activity events](Reference-Activity-Events-Operations#container-updater)). For containers and Compose stacks, the update status |

## Detection

| Item | Behaviour |
|---|---|
| Reference checked | The image reference the container was created from, in canonical form. For a stack, that of each project container |
| Check | The [update check](Usage-Images-Update-Checks), from the dockmin server, 25 references at a time. A bound reference is checked with its set; a reference with no binding, or a `credential_missing` binding, is checked anonymously at the registry in the reference |
| Registry entry | None needed when the registry and its token service resolve to globally routable addresses. For a registry on a private network an entry for its address must be granted to the environment, else the check fails with `private_address` |
| Image id as reference | 12 to 64 hexadecimal digits, optionally `sha256:`. Skipped, `image_id_reference` |
| Digest reference | Skipped, `pinned` |
| Invalid reference | Counted `unknown` |

| Update check result | Report mode | Update mode |
|---|---|---|
| `Update available` | Counted `update_available`; the reference is listed in `update_available_refs` | Pull, then recreate |
| `Up to date`, and the container runs an image other than the one the reference names on the host | Counted `local_newer` | Recreate without a pull |
| `Up to date`, same image | Counted `up_to_date` | Counted `up_to_date` |
| `Pinned` | Skipped, `pinned` | Skipped, `pinned` |
| `Unknown` with a credential or address reason | Failed object, reason `credential_mismatch`, `credential_unavailable`, `authentication_required` or `private_address` | [Refused](Operations-Automation-Container-Updater-Holds-and-Cleanup#refusals-and-holds) |
| `Unknown` with `no_local_digest` or `busy` | Counted `unknown` | Counted `unknown` |
| Any other `Unknown`: the registry failures of [Images](Usage-Images-Update-Checks#results) | Failed object, reason the check's | Failed object, reason the check's. Nothing is written |

- A result that could not be decided is never treated as up to date. Except for `no_local_digest` and `busy` (no check slot came free), it fails the object, so the run is `partial` or `failure` and notifies ([Outcomes](Operations-Automation-Runs#outcomes)).
- A reference with no binding is checked and pulled anonymously. A registry that refuses it gives `authentication_required`, which update mode refuses once and then holds until the image is bound to a credential set ([Credential bindings](Usage-Images-Credential-Bindings#bindings)) or the reason changes.
- A binding whose set was deleted, or whose registry address changed, behaves as no binding. Each such reference is counted `anonymous_fallback` in the run detail.
- Entries with authentication off, among them those a new instance starts with ([Registries](Administration-Registries#entries-a-new-instance-starts-with)), are required only for a registry on a private network. With an entry granted at the registry address the [address policy](Reference-Security#address-policy) applies; without one every address that is not globally routable is refused as `private_address`.
- A Compose stack with a reference whose check failed is a failed object. The stack's other references still update.
- The tables describe containers and Compose stacks. Swarm services and stacks are compared with the digest in the service's own image ([Swarm detection](Operations-Automation-Container-Updater-Swarm#swarm-detection)).

## Standalone containers

A container or labels target. Containers are handled in name order. The first condition that applies decides.

| Order | Condition | Result |
|---|---|---|
| 1 | Carries a Swarm service label | Skipped, `swarm_managed` |
| 2 | Carries a Compose project label | Skipped, `compose_managed` |
| 3 | Full id or labels could not be read | Skipped, `unaddressable` |
| 4 | The owner may read but not change it | `not_permitted` under labels; `permission_denied` for a named container |
| 5 | A user acted on it inside the [suppression window](Operations-Automation-Runs#suppression-window) | `suppressed` |
| 6 | Not `running` | Skipped, `not_running`. A stopped container is not started |
| 7 | Gone, changed so that condition 1, 2 or 3 applies, no longer matching the target, or no longer running when read again before use | Skipped: `gone`, the reason of condition 1, 2 or 3, `not_matched`, `not_running` |

- Containers the owner cannot read are not matched and not counted. A named container the owner cannot read is not found.
- At most 200 containers are examined per run, from a starting point that moves between runs.

| Step | Behaviour | Activity row |
|---|---|---|
| 1 | Pull the reference, once per run however many containers use it | `image_pulled` |
| 2 | Recreate the container from its own configuration with the image on the host | `container_recreated` |
| 3 | Watch the new container ([Verification and rollback](#verification-and-rollback)). It passes: the original is removed. It fails: the original is restored | `container_update_rolled_back` |

### Pull

| Item | Behaviour |
|---|---|
| Credential | The set the reference is bound to, resolved with no user and no choice. No other set is tried. A reference with no binding, or a `credential_missing` binding, is pulled anonymously |
| Owner's grant | A standard-user owner needs a grant on the bound set. Administrators do not |
| Refused | The bound set belongs to another registry address, or cannot be used in the environment |
| Binding | Unchanged |
| Lock | The reference. Still held by another action after the lock wait: the container is `busy` |
| Time limit | 900 s. A pull that does not finish records `outcome_unknown` |
| A failed pull | Every later container with the same reference fails with the same reason in the same run, with no second row |

### Recreate

| Item | Behaviour |
|---|---|
| Image | The image carrying the reference on the host at that time. The recreate never pulls |
| Configuration | As a user's recreate: the same preserved and dropped settings, volumes, networks and access control ([Recreate](Usage-Containers-Recreate-and-Duplicate#recreate-by-container-updater)) |
| Restrictions | By the owner's role. A standard-user owner is refused a container that uses administrator-only options, and is checked for access to its volumes and networks as a user is |
| Name | A different name at the recreate than when the container was examined fails with `name_changed` |
| Not running | Skipped, `not_running`. Nothing changes |
| Left by an earlier run | In update mode, a run first settles the recreates this automation left open on the host ([Interrupted recreates](Usage-Containers-Recreate-and-Duplicate#interrupted-recreates)), then lists its containers. One that cannot be settled does not stop the run |
| Locks | The container, and for a container of a stack also the stack. Held by another action after the lock wait: `busy` |
| Old container | Removed after verification passes. If it cannot be removed, the original is kept |
| Failure reasons | `verification_failed`, `not_recreatable`, `restricted_option`, `name_changed`, `object_busy` and the other [recreate reasons](Usage-Containers-Recreate-and-Duplicate#failures-and-rollback) |
| Containers that join its network | Recreated pointing at the new container, or restarted. A joiner that cannot be changed fails the object, and the run reports it. The joiners' waits share 600 s per run ([Joiners](Usage-Containers-Recreate-and-Duplicate#joiners-of-a-recreated-container)) |

## Verification and rollback

The new container is watched from the start until the end of the window. It is read every 2 seconds.

| Window | Behaviour |
|---|---|
| `verify_seconds` | The container must keep running for this long. `0` reads it once, right after the start |
| Health, with `require_healthy` and a health check | Judged when `verify_seconds` has elapsed. While the status is still `starting`, the watch continues. It ends at once on `healthy` (passed) or `unhealthy` (failed) |
| Bound of the extension | The container's own health check start period, interval and timeout plus 5 s, capped at 300 s. Unset or zero values count as: start period 0 s, interval 30 s, timeout 30 s. Still `starting` at the bound: failed, `not_healthy` |
| Without a health check, or without `require_healthy` | `verify_seconds` alone |

| Failure | Cause |
|---|---|
| `gone` | The new container no longer exists |
| `exited` | Status `exited` or `dead`. The row carries `exit_code` |
| `restarting` | The container is restarting |
| `restarted` | The restart count is above the count read right after the start |
| `not_running` | Paused, created, or otherwise not running |
| `unverifiable` | The container could not be read |
| `unhealthy` | The health check reports `unhealthy` |
| `not_healthy` | The health check still reports `starting` after the bound |

A crash is checked at every read. The failure row and the rollback row hold what the new container reported before it was removed: the failed health check with its output, or the start error ([Health evidence](Reference-Activity-Events-Host-Changes#health-evidence)). Run detail holds neither.

A failed verification restores the original:

1. The new container is removed, forced.
2. The original is renamed back to its name.
3. The original is started.
4. `container_recreated` is written as a failure: reason `verification_failed`, `rolled_back: true`, `verified: false`, `verify_failure`.
5. `container_update_rolled_back` is written.

Result: the container is counted `rolled_back` and `failed`. The original keeps its id and image.

A rollback that fails is recorded with result `failure` and starts the same hold ([Failed rollback](Operations-Automation-Container-Updater-Holds-and-Cleanup#failed-rollback)).

A run cancelled while a container is verified stops the watch at once and rolls the container back, which takes seconds whatever `verify_seconds` is. A run cancelled before verification starts finishes the recreate, and the watch then runs in full. The `container_recreated` row carries `interrupted: true`, and when the recreate ends rolled back, or the rollback fails, it precedes `container_update_rolled_back`; the failure the watch had seen is in `verify_failure`, or `interrupted` when it had seen none. `settled_late: true` marks a failure settled after the request stopped waiting. A rollback with `verify_failure` `interrupted` does not start a rollback hold: the next run deploys the same digest again. Any other starts the [hold](Operations-Automation-Container-Updater-Holds-and-Cleanup#refusals-and-holds).

## Compose stacks

A stack target naming a Compose stack. The stack is one object. A stack target naming a Swarm stack follows [Swarm stacks](Operations-Automation-Container-Updater-Swarm#swarm-stacks).

| Order | Condition | Result |
|---|---|---|
| 1 | The stack does not exist | `failure`, reason `target_missing` |
| 2 | The owner may not change the stack or a project container | `failure`, reason `permission_denied` |
| 3 | A user acted on the stack or a project container inside the suppression window | Run `skipped`, reason `suppressed` |
| 4 | The stack has a `build` | Skipped, `built_image`. Update mode pulls images and never builds |
| 5 | The stored file or variables differ from the last deploy | Skipped, `pending_changes` |
| 6 | No project container is running | Skipped, `not_running` |
| 7 | Some project container is not running | Skipped, `partly_stopped` |

When no condition skips the stack:

1. The image reference of each project container is checked as in [Detection](#detection).
2. The stack is redeployed when at least one reference is `update_available` or `local_newer`.
3. Each `update_available` reference is pulled. Suppression is checked again once the pulls end.
4. The stack is redeployed on the stored file and variables without pulling or building. Compose recreates the containers whose image changed and leaves the others.

| Item | Behaviour |
|---|---|
| Never | Removes orphans, uses a new file, uses new variables |
| Locks | The stack. An action running on a project container makes the stack `busy` |
| Row | `stack_redeployed`, with `trigger: update`, `references_updated` and `updated_references` |
| A refused reference | `image_update_refused` is written for the stack. The other references are still pulled and the stack is redeployed. The stack fails when the refusal is all there is |
| A redeploy refused for its credentials | A reference the redeploy has to pull has a bound set that cannot be used (`credential_unavailable`). `image_update_refused` is written, the run fails with that reason, and the refusal is held |
| A failed redeploy | The stack's status is `error` and the row records the failure. The stack is not rolled back. It is not held, except when the reason is `restricted`, `refused_construct` or `invalid` |
| Compose missing | `failure`, reason `compose_unavailable`, when a redeploy is needed |
| Owner | A standard-user owner is held to the restrictions for standard users ([Deploy](Usage-Stacks-Deploy#deploy-and-redeploy)) |

Five failed runs in a row disable the automation.

## Caps and start budget

| Cap | Value |
|---|---|
| Distinct references checked per run | 100 |
| Containers examined per run | 200 |
| Services examined per run | 200: the services of a Swarm stack. A service target is one |
| Recreates, stack redeploys and service updates per run | 25 |
| Credential renewals per run | 25 |
| Pulls per run | 25 |
| Replaced images per run | 20 records examined, 10 images removed |
| Start budget | No pull, recreate, redeploy, service update or credential renewal begins once 30 minutes of the run have passed |
| Registry checks at once | 4 per server, shared with the checks users start |
| Beyond a cap or the budget | Counted `deferred` and left for the next run |
| Order | Name order |

- A dry run has no start budget.
- A service update is watched for at most 300 s after it is sent.

Limits in one table: [Limits](Reference-Limits-Automation-and-Jobs#transfer-jobs).

## Run detail

Keys appear when above zero, except `mode`. At most 24 keys are kept; skip reasons are dropped first.

| Key | Counts |
|---|---|
| `mode` | `report` or `update` |
| `matched` | Containers of the target the owner can read; 1 for a stack or a Swarm service |
| `references` | Distinct references checked |
| `update_available`, `local_newer`, `up_to_date` | Objects by the result of the check. For a Swarm stack, its services |
| `unknown` | Objects with no local digest to compare, and references that are not valid |
| `anonymous_fallback` | References whose bound set was deleted or re-addressed and that were checked anonymously |
| `not_checked` | Containers left unchecked because the allowance for own checks ended ([Per-object checks](Operations-Automation-Runs#per-object-checks)). Administrator-owned automations only |
| `pulled` | References pulled |
| `updated` | Objects recreated or redeployed, and Swarm services updated. A dry run has `would_update` and `would_update_count` instead |
| `rolled_back` | Containers restored after a failed verification, and Swarm services rolled back |
| `joiners_recreated`, `joiners_restarted` | Containers that joined a recreated container and were recreated on the new one or restarted |
| `joiners_omitted` | Joiners the chain limit left out |
| `rollback_failed` | Containers whose original could not be restored, and Swarm services whose rollback was refused or failed |
| `refused` | Refusal rows written |
| `refreshed` | Swarm services whose stored registry credential was renewed. A dry run has `would_refresh` and `would_refresh_count` instead |
| `pruned` | Replaced images removed. Present only when `prune_replaced` is on |
| `prune_waiting`, `prune_kept`, `prune_failed` | Replaced images left for the next run, kept, and not removed because a step failed |
| `would_prune`, `would_prune_images` | Dry run: the replaced images a real run would remove at that time, at most 10, and their 12-character ids, cut to 256 characters ending `and N more` |
| `failed` | Objects that failed, among them objects whose registry check reached no verdict, and joiners not changed with a recreated container |
| `held` | Objects held |
| `update_available_refs` | Report mode: the references with a newer image, sorted, cut to 256 characters ending `and N more` |
| `targets`, `target_outcomes`, `not_found`, `not_found_names` | Container, stack and service targets: how each name fared ([Names](Operations-Automation-Targets#names)) |
| `acts_on_nothing` | Container target: the named containers that Compose manages |

Skip counts:

| Keys | Objects skipped for that reason |
|---|---|
| `suppressed`, `busy`, `not_permitted`, `deferred` | Any object |
| `swarm_managed`, `compose_managed`, `unaddressable`, `not_running`, `partly_stopped`, `pending_changes`, `built_image`, `not_deployed`, `image_id_reference`, `pinned`, `gone`, `not_matched`, `self_protected` | Any object |
| `self_identity_incomplete` | Swarm services and stacks, while dockmin cannot tell which service is its own ([Unknown service](Usage-Swarm-Services#while-dockmins-own-service-is-unknown)) |
| `unpinned`, `job_mode`, `update_in_progress`, `update_paused`, `refresh_not_due` | Swarm services. A stack's services are counted individually for `unpinned`, `pinned` and `image_id_reference`, and as one object for `job_mode`, `update_in_progress`, `update_paused` and `not_running` |

- Container names appear in a dry run's `would_update`. References appear in `would_pull` and `update_available_refs`.
- A Swarm service or stack appears in `would_update` and `would_refresh` as `service <name>` or `stack <name>`.

## Dry run

| Item | Behaviour |
|---|---|
| Plans | Update mode, whatever the automation's `action` |
| Reads and stores | The host, registries, holds and suppression. The update status of the container and Compose references checked is stored |
| Does not | Pull, recreate, redeploy, remove an image, take a lock, write an activity event |
| `would_update_count`, `would_update` | Containers by name, `service <name>` or `stack <name>`, that a real run would update |
| `would_pull_count`, `would_pull` | References a real run would pull |
| `would_refresh_count`, `would_refresh` | Swarm services, as `service <name>`, whose stored credential a real run would renew |
| `refused` | Refusals a real run would write. None is written |
| `would_prune`, `would_prune_images` | Replaced images a real run would remove at that time, from the records already stored. Images this run would replace are not included. No record is changed or deleted. Only when `prune_replaced` is on |
| `busy` | Objects locked at that time |
| Swarm | The registry checks are made; nothing is stored. A Swarm stack is reported as one that would be redeployed whenever a service has `Update available`. The [refusals of a redeploy](Operations-Automation-Container-Updater-Swarm#swarm-stacks) are decided only by a real run |

A dry run applies holds. A report run ignores them.

## Subpages

| Page | Content |
|---|---|
| [Swarm services and stacks](Operations-Automation-Container-Updater-Swarm) | Swarm detection, service updates, stack redeploys, credential renewal |
| [Confirmations](Operations-Automation-Container-Updater-Confirmations) | The `Updates` column and the confirmations of update mode |
| [Holds and cleanup](Operations-Automation-Container-Updater-Holds-and-Cleanup) | Refusals, holds, removal of replaced images |

## See also

- [Automation](Operations-Automation)
- [Runs](Operations-Automation-Runs)
- [Targets](Operations-Automation-Targets)
- [Update checks](Usage-Images-Update-Checks)
- [Recreate](Usage-Containers-Recreate-and-Duplicate)
- [Troubleshooting automation](Troubleshooting-Automation)
