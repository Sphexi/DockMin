A run acts for the automation's owner, checks each object before it acts, and ends with an outcome and, where it did not succeed, a reason.

## Owner authority

| Item | Behaviour |
|---|---|
| Acts as | The type's subsystem, with the automation and the run. The owner is not the actor |
| Owner check | At the start of every run and before each object is acted on. Scheduled, manual and dry runs alike |
| An object the owner may read but not change | Counted `not_permitted` for a label or environment target. For a named target, that name fails with `permission_denied` ([Names](Operations-Automation-Targets#names)) |
| An object the owner cannot read | Not matched and not counted. A named target the owner cannot read is reported as not found |
| Owner deleted, disabled or without access | `failure`, reason `owner_access_lost`. Nothing is written to the host |

- A standard user cannot own an automation on the local socket environment, which is read-only for them. Such an automation stops at every run with `owner_access_lost`.
- A run of `container-log-exporter` whose owner is no longer an administrator fails with `owner_access_lost`.
- Roles and ownership: [Access control](Usage-Access-Control).

## Per-object checks

A run checks each object before and while it acts. An object that fails a check is not acted on.

| Check | Result when it fails |
|---|---|
| The owner may change the object, checked when the object is matched and again when the run acts | `not_permitted`, or `permission_denied` for a named target |
| No user acted on the object inside the suppression window, checked again once the object's lock is held ([Suppression window](#suppression-window)) | `suppressed` |
| The object's lock is free within the lock wait | `busy` |
| The health checker reads the container again just before restarting it | `recovered`, `gone` or `not_matched` |

- Locks are the ones user actions take ([Object locks](Administration-Jobs-Runs#object-locks)).
- A container restart by an automation on a container of a stack waits up to the lock wait for a running stack operation to end. If the stack is still locked the container is `busy`.
- A run that acts on one named object only (one container, one Swarm service, or one stack for `stack-restarter` and `container-updater`) is recorded `skipped` instead: reason `suppressed` with `acted_at`, or reason `object_busy` with the holder.
- A refusal because of a lock or suppression writes no activity event. The run record is the record.

### Access checks for standard-user owners

`container-health-checker` and `container-updater` decide the owner's access to the matched containers together.

| Owner | Behaviour |
|---|---|
| Administrator | Every matched container may be changed. No per-container check is made |
| Standard user | One check over the whole listing decides, from each container's labels, whether the owner may change it, may only read it, or cannot see it |
| Container whose listed labels were cut | The listing cannot decide it. It needs a check of its own |

| Own check | Behaviour |
|---|---|
| Allowance | 25 per run, shared by every listing the run reads |
| Order | By container id, starting after the last container the automation's previous run checked, and wrapping |
| Over the allowance | The container is neither matched nor counted in that run. Later runs reach it because the starting point moves. The starting point is kept in memory, so a restart begins at the lowest id |
| Reported | `not_checked` in the run detail, for an automation owned by an administrator only |

## Self-protection

A run does not act on the container dockmin runs in, on its Compose project, on its Swarm service or on the Swarm stack that service belongs to ([Containers](Usage-Containers#dockmins-own-container)). The object is skipped before anything is sent and counted `self_protected`. The skip is not a failure.

| Type | Skipped for `self_protected` |
|---|---|
| `container-health-checker` | The container, under any target |
| `stack-restarter` | The container under a container target; a Compose stack that is dockmin's project or holds the container; a Swarm service target that is dockmin's service; a Swarm stack target that is dockmin's stack or holds that service (all skipped) |
| `container-updater` | The container under a container or labels target; a Compose stack that is dockmin's project or holds it; a Swarm service target that runs it; a Swarm stack target containing that service (the whole stack is skipped) |

While dockmin runs in a container and cannot tell which Swarm service of an environment is its own, `stack-restarter`, `container-updater` and `webhook-receiver` skip every Swarm service and Swarm stack there, counted `self_identity_incomplete` ([Unknown service](Usage-Swarm-Services#while-dockmins-own-service-is-unknown)). Compose stacks and containers are not affected.

The restart, update and recreate of dockmin's own container are done from the instance page ([Instance](Administration-Instance)).

## Outcomes

| Condition | Outcome |
|---|---|
| No object failed | `success` |
| At least one object succeeded and at least one failed | `partial`. Reason: the failed object's reason when one object failed, otherwise `some_objects_failed` |
| At least one object failed and none succeeded | `failure`. Reason: the failed object's reason when one object failed, otherwise `all_objects_failed` |
| A dry run | `success` |

- An automation acting on ten objects where three fail records seven successes and three failures, with the run `partial`.
- A `partial` run notifies like a `failure`. It leaves the consecutive failure count as it is: it neither raises nor clears it. Only `success` clears the count.
- A container that has used its restart budget is a failed object in the run that records the exhaustion ([Budget and hold](Operations-Automation-Health-Checker#budget-and-hold)).
- A host that fails mid-run makes the remaining objects fail.

## Reasons

The run page shows the outcome and, where there is one, the reason.

| Outcome | Reason | Meaning |
|---|---|---|
| `skipped` | `environment_unreachable` | The host could not be used when the run began. Detail `kind`: `unreachable`, `not_swarm_manager` (not an active Swarm manager, or its swarm is locked) or `outcome_unknown` (no answer in time). Not counted toward the failure threshold |
| `skipped` | `suppressed` | A user acted on the single object inside the window; for `container-health-checker`, also another automation. Detail `acted_at` |
| `skipped` | `object_busy` | The single object stayed locked for the lock wait. Detail: `holder_type`, `holder_label`, `holder_action`, `holder_age_seconds` |
| `skipped` | `token_revoked` | `webhook-receiver`: the URL was revoked after the call armed the run ([Rotate, revoke and delete](Operations-Webhooks#rotate-revoke-and-delete)) |
| `skipped` | `no_match` | A name pattern target matched nothing the owner can read. Detail `matched` `0`. Not a failure ([Name patterns](Operations-Automation-Targets#name-patterns)) |
| `failure` | `owner_access_lost` | See [Owner authority](#owner-authority) |
| `failure` | `target_missing` | No named target exists or is visible to the owner. `stack-git-syncer`: a named stack that is not a Compose stack. Also a service, `Services with labels` or Swarm stack target in an environment that is not Swarm |
| `failure` | `target_invalid`, `selector_invalid` | The stored target cannot be read |
| `failure` | `permission_denied` | The owner may not change the one named target. With several names the run fails that name and carries on |
| `failure` | `restart_budget_exhausted` | The one failed object used its restart budget |
| `failure` | `all_objects_failed` | Several objects failed and none succeeded |
| `partial` | `some_objects_failed` | Several objects failed and at least one succeeded |
| `failure` | `compose_unavailable`, `compose_version_unsupported`, `compose_busy` | A stack target and the server has no Compose, has one below the required version, or has no Compose process slot free ([Stacks](Usage-Stacks)) |
| `failure` | `engine_error` | The host answered with an unexpected response |
| `failure` | `environment_credentials` | The connection details stored for the environment cannot be used |
| `failure` | `environment_unsupported` | The host runs an Engine API version this product does not support |
| `failure` | `no_activity_event` | A run attempted an action and wrote no activity event |
| `failure` | `dry_run_took_lock`, `dry_run_wrote_event` | A dry run took a lock or wrote an event |
| `failure` | `environment_missing`, `parameters_invalid`, `rule_missing` | [Jobs](Administration-Jobs-Runs#outcomes-and-reasons) |

Reasons of `container-updater` runs: [Refusals and holds](Operations-Automation-Container-Updater-Holds-and-Cleanup#refusals-and-holds), [Detection](Operations-Automation-Container-Updater#detection) and [Swarm services](Operations-Automation-Container-Updater-Swarm#swarm-services).

## Suppression window

Setting `suppression_seconds` on the automation: default 300; 0 for `webhook-receiver`; 0 turns it off. When a window starts and what it remembers: [Suppression after a user acts](Administration-Jobs-Runs#suppression-after-a-user-acts).

| Item | Behaviour |
|---|---|
| Effect on a run over several objects | The object is skipped and counted `suppressed` in the run detail |
| Effect on a run of one object | The run is `skipped`, reason `suppressed`, detail `acted_at` |
| Written | No activity event. The run record is the record |
| Not offered | Automations of `activity-log-exporter` and `backup-syncer` |

## See also

- [Automation](Operations-Automation)
- [Targets](Operations-Automation-Targets)
- [Jobs](Administration-Jobs)
- [Troubleshooting automation](Troubleshooting-Automation)
