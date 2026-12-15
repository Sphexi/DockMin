The subsystems that act on containers, stacks and services: `container-updater`, `webhook-receiver`, `container-health-checker`, `stack-restarter` and `stack-git-syncer`. Every one takes rules, runs one job per rule and needs an environment. Shared properties are on [Subsystems](Reference-Subsystems#properties).

## `container-updater`

| Item | Value |
|---|---|
| Job | One per rule |
| Targets | A container, a Compose stack, a Swarm stack, a Swarm service, containers with labels, and name patterns for containers, stacks and Swarm services |
| Schedule | Interval of 900 s or more, or cron |
| Settings | `action` (`report` or `update`, default `report`); `verify_seconds` 0 to 300 (default 30); `require_healthy` (default on; not used for Swarm services); `prune_replaced` (default off); `prune_after_hours` 1 to 720 (default 24) |
| Joiners | Recreates the containers that join a recreated container's network, or restarts them ([Containers](Usage-Containers)) |
| Also writes | The update status of each container and Compose reference it checks ([Images](Usage-Images)). Nothing for Swarm services and stacks |
| Where to see it | `Automation`, and `Jobs` under the subsystem name |

- Work:
  - Checks the image references of its target against their registries, with the bound credential set or, for an unbound reference, anonymously. A check that reaches no verdict fails the object.
  - In update mode, pulls newer images with the credential set each reference is bound to (anonymously when unbound), recreates containers with verification and rollback, and redeploys a Compose stack ([Container updater](Operations-Automation-Container-Updater)).
  - For a Swarm service, sends the new digest with the bound set's credential, watches the rollout and rolls the service back when the update pauses or leaves fewer tasks running ([Swarm](Operations-Automation-Container-Updater-Swarm)).
  - For a Swarm stack, redeploys it when an image changed and nothing would be removed, created or overwritten, with no verification and no rollback ([Swarm](Operations-Automation-Container-Updater-Swarm)).
  - Renews the stored registry credential of services bound to an Amazon ECR set every 6 hours ([Swarm](Operations-Automation-Container-Updater-Swarm)).
- `prune_replaced` applies to administrator-owned rules in `update` mode and not to a Swarm service target.
- Per run: at most 100 references checked, 200 containers or Swarm services examined, 25 recreates, redeploys and service updates, 25 pulls, 25 credential renewals. None begins after 30 minutes of the run. With `prune_replaced`, 20 replaced-image records are examined and 10 images removed.
- Replaced images:
  - With `prune_replaced`, the updater records the image each container recreate or Compose stack redeploy replaced, and removes it after the grace period unless it carries a tag, a container uses it, an image depends on it or a Swarm service names it.
  - A Swarm stack redeploy records nothing.
  - Turning the setting off deletes the waiting records ([Holds and cleanup](Operations-Automation-Container-Updater-Holds-and-Cleanup)).
- Swarm: the nodes pull; dockmin pulls nothing and writes no `image_pulled` row. Credentials are the reference's bound set, never another. A reference with no binding or a `credential_missing` binding uses none.
- Activity rows:
  - `image_pulled`, `container_recreated`, `container_update_rolled_back`, `image_removed`, `stack_redeployed`, `service_updated`, `service_rolled_back`, `service_credentials_refreshed` and `image_update_refused`, with the rule and the run.
  - Report mode writes none.
  - A run cancelled during verification that ends rolled back writes `container_update_rolled_back` with `interrupted` ([Verification](Operations-Automation-Container-Updater#verification-and-rollback)).
- Access checks: the owner's access to the matched containers is decided in one pass. At most 25 containers whose listed labels were cut get a check of their own per run, and later runs reach the rest ([Caps](Operations-Automation-Container-Updater#caps-and-start-budget)).

## `webhook-receiver`

| Item | Value |
|---|---|
| Job | One per rule, with the schedule kind `webhook`: no fire times, armed by a call |
| Targets | Named containers, Compose stacks, Swarm stacks and Swarm services, 1 to 20 names. No labels, no patterns, no whole environment. `sync` takes Compose stack names only |
| Settings | `action` (`update`, `redeploy` or `sync`, default `update`); `verify_seconds` 0 to 300 (default 30); `require_healthy` (default on; not used for Swarm services) |
| Schedule | None. A call to the rule's URL arms one run at once, or 60 s after the start of the job's previous run |
| Runs at once | 3 across all webhook rules |
| Per run | The caps of `container-updater` for recreates, redeploys, service updates and pulls. No credential renewal, no removal of replaced images |
| Run detail | `calls` and `caller_address` for a run a call started ([Run history](Operations-Webhooks#run-history)) |
| Where to see it | `Automation` for the rule, `Jobs` under the subsystem name |

- Work: applies the rule's `action` to its named targets in one pass of the `container-updater` code ([Webhook actions](Operations-Webhooks#webhook-actions)).
  - `update` pulls newer images with the bound credential set and recreates, redeploys or updates.
  - `redeploy` recreates, redeploys or force-updates without a registry request.
  - `sync` runs the per-stack work of [stack-git-syncer](#stack-git-syncer) on each named Git-backed Compose stack, one at a time, and ignores `verify_seconds` and `require_healthy`.
- Activity rows: `container_recreated`, `container_update_rolled_back`, `stack_redeployed`, `service_updated`, `service_rolled_back`, `service_force_updated`, `image_pulled` and `image_update_refused`, with the rule and the run, `trigger` `webhook` and `webhook_action`. A `sync` writes `stack_redeployed` with `trigger` `git`, as the syncer does.

## `container-health-checker`

| Item | Value |
|---|---|
| Job | One per rule |
| Targets | A container, a Compose stack, containers with labels, every container in the environment, and name patterns for containers and stacks |
| Settings | `max_restarts` 1 to 20 (default 3); `window_seconds` 300 to 86400 (default 3600); `auto_release` (default off); `grace_seconds` 0 to 3600 (default 120) |
| Schedule | Interval of 60 s or more. A health event on the host brings the next run forward ([Early runs](Operations-Automation-Health-Checker#early-runs)) |
| Per run | At most 25 restarts, 200 containers examined |
| Where to see it | `Jobs` under the subsystem name, and `Automation` |

- Work:
  - Restarts a running container that reports `unhealthy`, or joins the network of a container that started after it ([stale network](Operations-Automation-Health-Checker#stale-network)), at most `max_restarts` times in `window_seconds`.
  - A container that has used its budget is held and reported ([Budget and hold](Operations-Automation-Health-Checker#budget-and-hold)).
  - A user can release a hold. With `auto_release`, a held container that stays healthy long enough is released ([Release](Operations-Automation-Health-Checker#release)).
  - A held container the host no longer has is released by the run, with `auto_release` on or off.
- Activity rows: `container_restarted`, `container_restart_budget_exhausted` and, for an automatic release or a held container that is gone, `container_restart_budget_released`, with the automation and the run.
- Access checks: as for `container-updater`. One pass over the matched containers, at most 25 own checks per run for containers whose listed labels were cut.
- Stands back for a user's action on the object, and for a restart, start, stop, redeploy, recreate or update of the container or its stack by another automation ([Standing back](Operations-Automation-Health-Checker#standing-back)).

## `stack-restarter`

| Item | Value |
|---|---|
| Job | One per rule |
| Work | Restarts a running container with the running containers that share its network, or stops and starts the running services of a Compose stack in dependency order ([Stack restarter](Operations-Automation-Health-Checker#stack-restarter)) |
| Work on Swarm | Force-updates a Swarm service, or the running services of a Swarm stack in name order. Job services and services scaled to zero are left alone ([Swarm](Operations-Automation-Health-Checker#stack-restarter-on-swarm)) |
| Targets | A container, a Compose stack, a Swarm stack, a Swarm service, and name patterns for containers, stacks and Swarm services. Not `Services with labels` |
| Settings | None of its own |
| Schedule | Interval of 3600 s or more, or cron |
| Activity rows | `container_restarted`, `stack_restarted` (`kind` `swarm` for a Swarm stack) or `service_force_updated`, with the rule and the run |
| Where to see it | `Automation`; `Jobs`, under the subsystem name |

## `stack-git-syncer`

| Item | Value |
|---|---|
| Job | One per rule |
| Targets | 1 to 20 Compose stack names, or Compose stack name patterns. Not a container, a Swarm stack or a service |
| Settings | None of its own |
| Schedule | Interval of 300 s or more, or cron. Overrun policy `skip` only. A missed run is skipped |
| Time limit of a run, lock wait, suppression window | 30 minutes, 60 s, 5 minutes |
| Runs at once | 2 across all syncer rules |
| Per run | Stacks fetched one at a time. At most 200 stacks examined for a pattern, in an order that rotates with each run; the rest are `deferred` |
| Dry run | Supported. It looks up each reference, fetches no file and reports `would_sync` and `would_sync_count` |
| Run detail | `synced`, `matched`, `unchanged`, `failed`, a count for each skip reason, and for named targets `targets`, `target_outcomes` and `not_found` ([Names](Operations-Automation-Targets#names)) |
| Where to see it | `Automation`; `Jobs`, under the subsystem name |

- Work, for each Git-backed Compose stack the target names or matches ([Automatic sync](Usage-Stacks-Git#automatic-sync)):
  - Looks up the commit its branch or tag names at the repository, as the rule's owner, and records it as the source's last check. A pinned stack is skipped before any fetch.
  - When that commit differs from the stored or the deployed commit, reads the file and plain companion files at it, checks them, and redeploys the stack from them. The files are stored only when the redeploy succeeds.
  - Leaves a stack alone that has edits not yet deployed, is not running or is only partly running.
- Skip reasons: `not_git_backed`, `commit_pinned`, `unchanged`, `pending_changes`, `not_running`, `partly_stopped`, `self_protected`, `suppressed`, `changed_since_review`. A source edited, pinned or detached during the run is skipped, not failed.
- Failure reasons: the `git_*` codes ([Git sources](Troubleshooting-Stacks-Git)), `secret_unreadable`, and the reasons a pasted file is refused with.
- Fetches: 2 at once for the owner and 4 across the instance, shared with users' creates and pulls and with webhook `sync` ([Git fetches](Reference-Limits-Stacks#git-fetches)).
- Activity rows: `stack_redeployed` with the rule and the run, `trigger` `git`, `commit_before` and `commit_after`. A skip and a failed fetch write no stack row.
- Access checks: the owner needs write access to each stack and to the containers of its project, as for `stack-restarter`. The user who last set the stack's Git source is checked too ([Whose rights a sync has](Usage-Stacks-Git#whose-rights-a-sync-has)).

## See also

- [Subsystems](Reference-Subsystems)
- [Exporters and housekeeping subsystems](Reference-Subsystems-Exports-and-Housekeeping)
- [Automation](Operations-Automation)
- [Jobs](Administration-Jobs)
