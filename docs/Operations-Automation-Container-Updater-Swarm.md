`container-updater` updates Swarm services in place and redeploys Swarm stacks. The nodes pull the image: dockmin pulls nothing for Swarm and writes no `image_pulled` row. Settings, modes and caps: [Container updater](Operations-Automation-Container-Updater).

## Swarm detection

A Swarm service target, or each service of a Swarm stack target.

| Image in the service's specification | Result |
|---|---|
| `reference:tag@sha256:…` | Checked |
| `repository@sha256:…`, no tag | Skipped, `pinned` |
| `reference:tag` or `reference`, no digest | Skipped, `unpinned`. The digest the nodes run is not known |
| An image id | Skipped, `image_id_reference` |
| Text that is not an image reference | Skipped, `unpinned` |

- A service created or edited by dockmin runs `reference:tag@sha256:…` when the registry answered the digest lookup then ([Swarm](Usage-Swarm-Services)). A service created by the Docker command line with `--no-resolve-image`, or while the lookup failed, runs an unpinned reference.
- A job-mode service, and a replicated service scaled to 0, are skipped before any check.

| Item | Behaviour |
|---|---|
| Compared | The digest after `@` in the service's image with the digest the registry reports for `reference:tag`, from the [update check](Usage-Images-Update-Checks). A multi-platform image is compared by its index digest |
| Host images | Not read |
| Credentials | The reference's binding; anonymous for a reference with no binding or a `credential_missing` binding |
| Stored | No. The result is not written to the update status, which describes one host's image |
| Several services, one reference | Checked once per distinct digest |

| Update check result | Report mode | Update mode |
|---|---|---|
| `Update available` | Counted `update_available`; listed in `update_available_refs` | Update ([Swarm services](#swarm-services), [Swarm stacks](#swarm-stacks)) |
| `Up to date` | Counted `up_to_date` | Counted `up_to_date` |
| `Pinned` | Skipped, `pinned` | Skipped, `pinned` |
| `Unknown` with a credential or address reason | Failed object, reason `credential_mismatch`, `credential_unavailable`, `authentication_required` or `private_address` | [Refused](Operations-Automation-Container-Updater-Holds-and-Cleanup#refusals-and-holds) |
| `Unknown` with `no_local_digest` or `busy` | Counted `unknown` | Counted `unknown` |
| Any other `Unknown` | Failed object, reason the check's | Failed object, reason the check's. Nothing is written |

`local_newer` does not occur for Swarm.

## Swarm services

A Swarm service target. The first condition that applies decides.

| Order | Condition | Result |
|---|---|---|
| 1 | The environment is not a Swarm manager, the service does not exist, or the owner cannot read it | `failure`, reason `target_missing` |
| 2 | The service's labels could not be read | Skipped, `unaddressable` |
| 3 | The owner may read but not change it | `failure`, reason `permission_denied` |
| 4 | dockmin runs in a container and cannot tell which service here is its own | Skipped, `self_identity_incomplete` ([Unknown service](Usage-Swarm-Services#while-dockmins-own-service-is-unknown)) |
| 5 | It is dockmin's own service | Skipped, `self_protected` |
| 6 | A user acted on it inside the [suppression window](Operations-Automation-Runs#suppression-window) | Run `skipped`, reason `suppressed` |
| 7 | Job mode | Skipped, `job_mode`. A job runs again when its image changes |
| 8 | Replicated with 0 replicas | Skipped, `not_running` |
| 9 | A rolling update is running | Skipped, `update_in_progress` |
| 10 | An update is paused | Skipped, `update_paused` |
| 11 | The image is pinned, unpinned or an image id | Skipped for that reason ([Swarm detection](#swarm-detection)) |
| 12 | The update check | [Swarm detection](#swarm-detection) |

A service that belongs to a Swarm stack is a valid target. Authorisation follows the service, which inherits the stack's access control.

Update mode, for a service with `Update available`:

1. The credential set bound to the reference is resolved once per run, with no user and no choice. A standard-user owner needs a grant on it. Failing that, the service is [refused](Operations-Automation-Container-Updater-Holds-and-Cleanup#refusals-and-holds) and no other set is tried. A reference with no binding, or a `credential_missing` binding, has no set to resolve.
2. The start budget is checked.
3. The service is locked. Still held by another action after the lock wait: run `skipped`, reason `object_busy`.
4. The service is read again. Its version and its image reference must be the ones planned, else `changed_since_review`.
5. A standard-user owner is held to the restrictions on the whole specification ([Swarm](Usage-Swarm-Services)), else `restricted`.
6. Only the image changes, to `reference:tag@sha256:…` with the registry's new digest. Every other setting is sent as read.
7. The update is sent with the bound set's credential. A reference with no binding, or a `credential_missing` binding, sends the empty credential. The credential stored with the service is never reused for the new image.
8. The rollout is watched with the service still locked ([Verification](#verification-of-a-service-update)).
9. The reference's binding is kept as it is. A rollout that failed writes no binding.
10. `service_updated` is written.

| Item | Behaviour |
|---|---|
| Rollout | Swarm replaces the service's tasks across the nodes by the service's own update settings: parallelism, delay, monitor, order and failure action. dockmin changes none of them |
| Already at the digest | Not sent. No row |
| Owner | Write access to the service |
| Counted | `updated` for a service whose update was sent and did not fail. A failed service is `failed` |

## Verification of a service update

The window is `verify_seconds`; `0` reads once.

| State read | Result |
|---|---|
| Updating or rolling back | Keep reading, beyond `verify_seconds` if need be, up to the bound below |
| Completed by this update, or no update status | The running tasks are counted until `verify_seconds` after the send. A count below the smaller of the desired tasks and the tasks running before the update fails: `tasks_not_running` |
| Paused | Fails: `update_paused` |
| Rollback paused | Fails: `rollback_paused` |
| Rollback completed | Fails: `rolled_back_by_swarm` |
| A state Swarm does not define, or a read that fails or answers for another service | Fails: `unverifiable` |
| The service is gone | Fails: `service_gone` |

| Item | Behaviour |
|---|---|
| Bound | The larger of `verify_seconds` and the smaller of 300 s and `batches × (Monitor + Delay + 30 s)`. Unset values count as `Parallelism` 1, `Monitor` 5 s, `Delay` 0 s |
| Still rolling back at the bound | Fails: `rolled_back_by_swarm` |
| Still updating at the bound | Succeeds with `verified: false` and `verify_failure: still_updating`. The service is not rolled back |
| Only a completed update from before the send was seen | Succeeds with `verified: false` and `verify_failure: not_observed` |
| Cancelled run | A failure row with reason `interrupted`, `interrupted: true`. No rollback, no binding |
| Update status absent | Swarm removes it after a later change that does not touch the task template, such as a scale, and does not set it for a service with 0 replicas. Absent is not updating |
| Text | Swarm update messages and task errors are Engine text and are never stored |

`batches` is the replicas, or for a global service the tasks running before, divided by `Parallelism`, rounded up.

| Failure action of the service | What the watch reports |
|---|---|
| `pause` (the default when unset) | `update_paused` after Swarm pauses. The service is rolled back by dockmin |
| `rollback` | `rolled_back_by_swarm` after Swarm rolls back. dockmin does not roll back again |
| `continue` | Completed. A crashing image is caught by the running-task count: `tasks_not_running`, and the service is rolled back by dockmin |

## Rollback of a service

| Item | Behaviour |
|---|---|
| When | After `update_paused` or `tasks_not_running`. No other failure is rolled back: a read that failed is not followed by a blind write |
| Sent | The service's previous configuration, as the `Roll back` action of the [service page](Usage-Swarm-Services#roll-back) |
| Checked first | The service's lock, the version read, and the images: the current one is the image just sent and the previous configuration's is the image before the update. Otherwise `changed_since_review` |
| Owner | A standard-user owner is held to the restrictions on the restored configuration |
| Credential | The one stored with the previous configuration |
| A user acted on the service meanwhile | The rollback is skipped. The paused service is reported, and a later run counts it `update_paused` |
| Watched | No |
| Written | `service_rolled_back`, result `success`. Result `failure` with the reason when the rollback was refused, skipped or failed |
| Counted | `rolled_back`. A rollback that was refused or failed is counted `rollback_failed`. The update itself stays failed, so the service is counted `failed` and its reason is the update's |
| Hold | The [rollback hold](Operations-Automation-Container-Updater-Holds-and-Cleanup#refusals-and-holds) for the digest that failed |

## Swarm stacks

A stack target naming a Swarm stack. The stack is one object. The first condition that applies decides.

| Order | Condition | Result |
|---|---|---|
| 1 | The stack's services cannot be read in full | `failure` for the stack |
| 2 | More than 200 services | Counted `deferred` |
| 3 | The owner may not change the stack or one of its services | `failure`, reason `permission_denied` |
| 4 | dockmin runs in a container and cannot tell which service here is its own | Skipped, `self_identity_incomplete` ([Unknown service](Usage-Swarm-Services#while-dockmins-own-service-is-unknown)) |
| 5 | One of its services is dockmin's own | Skipped, `self_protected` |
| 6 | A user acted on the stack or one of its services inside the suppression window | Run `skipped`, reason `suppressed` |
| 7 | The stored file or variables differ from the last deploy | Skipped, `pending_changes` |
| 8 | A service is in job mode | Skipped, `job_mode`. A redeploy would run it again |
| 9 | A service has a rolling update running or paused | Skipped, `update_in_progress` or `update_paused` |
| 10 | No service has a running task | Skipped, `not_running` |
| 11 | More than 100 distinct references | Counted `deferred` |
| 12 | Each service's image is checked ([Swarm detection](#swarm-detection)) | `unpinned`, `pinned` and `image_id_reference` services are counted and do not trigger a redeploy |

| Result of the checks | Update mode |
|---|---|
| Some reference is refused | `image_update_refused` is written for the stack, naming every refused reference. The stack is not redeployed and fails with the first reason. The refusal is held |
| No reference is refused and at least one is `update_available` | The stack is redeployed |
| Otherwise | Nothing |

Redeploy:

1. The start budget is checked. Suppression of the stack and of every service is checked again once the locks are held.
2. The stack and every service the plan names are locked. Still held by another action after the lock wait: run `skipped`, reason `object_busy`.
3. The stored file is planned against the cluster. The refusals below are decided here, before anything is sent.
4. Each service whose image changed is updated with the file's definition and the bound set's credential. A service whose specification already matches is not sent, and keeps its previous configuration.
5. The stack's state, deployed file digest and member objects are recorded, with the `stack_redeployed` row.

| Item | Behaviour |
|---|---|
| Digests | Looked up again by the manager when the redeploy is planned; the run's registry check decides only whether to redeploy. No layers are fetched and nothing is pulled |
| Never | Removes orphans, uses a new file, new variables, a credential choice or the confirmation's digests |
| Rollout | Each service rolls by its own update settings. Convergence continues after the run ends |
| Verification, rollback | None. The stack is not watched and is not rolled back |
| Row | `stack_redeployed`, `kind: swarm`, `trigger: update`, `references_updated` |
| Owner | Write access to the stack and every service. A standard-user owner is held to the restrictions for Swarm stacks ([Swarm stack file](Usage-Stacks-Swarm-Compose-File#standard-user-restrictions)), and needs a grant on each credential set a reference is bound to |
| Compose | Needed for the plan. Without it: `failure`, reason `compose_unavailable` |

## Refusals of a stack redeploy

Decided at the run, inside the stack's lock and before any change to the cluster, except `changed_since_review`. A dry run does not decide them: it reports the stack as one that would be redeployed.

| Reason | Cause | Counts in the row | Held |
|---|---|---|---|
| `pending_changes` | The stored file or variables differ from the last deploy | None | No; counted as a skip |
| `would_remove` | The plan has a `remove` line: a replaced config or secret, or an undeclared network no service uses | `remove_services`, `remove_networks`, `remove_configs`, `remove_secrets` | Yes |
| `would_create` | The plan has a `create` line: an object of the file is missing on the host | `create_services`, `create_networks`, `create_configs`, `create_secrets` | Yes |
| `drifted` | A service to update differs from the file ([Drift](#drift)) | `drifted_services` | Yes |
| `unresolved` | The digest of a reference in the file could not be looked up, so the redeploy would send a bare tag | `unresolved_references` | No; tried again at the next run |
| `restricted` | A standard-user owner could not change every service, or a service uses options only administrators may set | None | Yes |
| `changed_since_review` | A service changed between the plan and its update. The sequence stops; services already updated stay | None | No |

- Counts appear when above zero.
- A reference whose bound credentials cannot be used is a [refusal](Operations-Automation-Container-Updater-Holds-and-Cleanup#refusals-and-holds), not one of these.

## Drift

| Item | Behaviour |
|---|---|
| Compared | The running specification of each service the redeploy would update, against the specification the stored file would send |
| Set aside | The image digest, when the running image is the digest-pinned form of the file's own reference; the force-update counter; `Isolation: default` and `Runtime: container`, which the Engine adds; a network named in one and identified by id in the other |
| Drift | Every other difference: a scale made on the service page, a setting edited there, a different image reference, a running image that is unpinned, an image id or not an image reference. A specification that could not be read |

A scale or edit made on a service page leaves every automated redeploy of its stack refused `drifted` until the stack is redeployed by hand or the file is edited.

## Credential renewal for Swarm services

Update mode, real runs. A dry run lists what would be renewed.

| Item | Behaviour |
|---|---|
| Why | Swarm keeps the registry credential given at create or at the last image-changing update. An Amazon ECR token lasts 12 hours at most ([Registries](Administration-Registries-Providers#amazon-ecr-tokens)). A task placed on a node without the image then fails to pull |
| Applies to | The service target, or each service of a Swarm stack target, whose image reference is bound to an Amazon ECR credential set. An unpinned reference or a digest without a tag counts. No other registry provider |
| Due | The newest `service_updated` or `service_credentials_refreshed` row that `container-updater` wrote for the service, whichever automation wrote it, is a failure or older than 6 hours, or there is none |
| Not due | Counted `refresh_not_due` |
| Not renewed in this run | A service updated or refused in the run. The services of a stack that was redeployed. A service with a rolling update running or paused |
| Sent | The service's own specification, unchanged, with the bound set's credential. Swarm replaces no running task. The next task placed on a node without the image uses the new credential |
| Credential | The bound set, as for an update. A refusal writes `image_update_refused` and is held |
| Token life | The stored token must last at least the longer of the automation's period between runs and 6 hours, never more than its lifetime less 1 hour. A cached token with less is replaced by a new exchange |
| Fails | `update_in_progress` when a rollout started meanwhile; `changed_since_review` when the image reference changed; `legacy_networks` when the service uses the legacy top-level `Networks` setting in a way that cannot be sent unchanged. `legacy_networks` is held |
| Lock | The service. For a stack's service, suppression of the stack is checked too |
| Limit | 25 per run, within the start budget |
| Counted | `refreshed`, never `updated` |
| Written | `service_credentials_refreshed`. No binding is written |

- A stack's services are renewed only when the stack passes the checks that precede the image checks (orders 1 to 9 of [Swarm stacks](#swarm-stacks); a stack deferred for more than 100 references is not renewed in that run).
- A renewal replaces the service's previous configuration with its current one ([Limits](Reference-Limits-Automation-Known-Limits#known-limits-of-automation)).

## See also

- [Container updater](Operations-Automation-Container-Updater)
- [Holds and cleanup](Operations-Automation-Container-Updater-Holds-and-Cleanup)
- [Swarm stack redeploy](Usage-Stacks-Swarm-Lifecycle#redeploy-by-container-updater)
- [Credential bindings](Usage-Images-Credential-Bindings#swarm-services)
- [Swarm services](Usage-Swarm-Services)
