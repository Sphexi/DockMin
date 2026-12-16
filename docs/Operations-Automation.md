An automation runs one type against a target, on a schedule or, for `webhook-receiver`, each time its URL is called. Automations are created from the `Automation` page or from the `Automation` tab of the object they act on.

## Automation list

`Automation` is in the navigation for every signed-in user. It lists the viewer's automations; administrators see every automation.

| Column | Content |
|---|---|
| Name | Name, with the type beneath |
| Owner | Administrators only |
| Environment | Name, or `All` for an automation without an environment |
| Target | The target in words, such as `Container web`, `Stack shop`, `Swarm service shop_web`, `Containers labelled app=web`, `Containers matching web-*`, `Every container in the environment`. `This instance` for an automation without an environment |
| Schedule | `Every 5 minutes`, or the cron expression. `When called` for `webhook-receiver` |
| State | State of the automation's job ([States](Administration-Jobs#states)). `Held N` beneath it when the last real run of a `container-health-checker` automation counted N held containers |
| Next run | UTC. `—` when nothing is scheduled. `Pending` while a webhook call is waiting, `When called` otherwise |
| Last run | Outcome of the newest run that was not a dry run, linked, with its start time. `Never run` |
| Updates | Update status for `container-updater` ([Updates column](Operations-Automation-Container-Updater-Confirmations#updates-column)) |
| Recent runs | Outcomes of the last five runs. A dry run reads `Dry run` |

- Filters: `Type` and `Environment`, with `Apply filter` and `Reset`.
- `New automation` sits beside the results line. An empty list reads `No automations`.
- An automation's page shows its settings, `Held containers` (health checker), `Webhook` (webhook receiver) and its run history. A run page shows `Outcome`, `Detail` and `Automation`, and refreshes itself while the run is in progress.
- For administrators, `Events of this automation` opens the activity log filtered to the automation ([Activity](Administration-Activity)).
- JSON routes read an automation and its runs and pause, resume, disable and run it ([JSON API](Reference-JSON-API)). Create, edit, enable, delete, release and webhook URL operations are available in the web interface only.

## Create an automation

An automation belongs to one environment, except `activity-log-exporter` and `backup-syncer`, and to the user who created it, its owner. Runs act with the owner's access.

| Type | Acts on | Does |
|---|---|---|
| `container-health-checker` | Containers | Restarts a running container that reports unhealthy or has a stale network, within a restart budget ([details](Operations-Automation-Health-Checker)) |
| `stack-restarter` | Containers, Compose stacks, Swarm services or Swarm stacks | Restarts containers and Compose stacks on a schedule. Force-updates Swarm services and the services of Swarm stacks ([details](Operations-Automation-Health-Checker#stack-restarter)) |
| `container-updater` | Containers, Compose stacks, Swarm services or Swarm stacks | Reports newer images at their registries. In update mode, pulls them and recreates the containers, redeploys the stack, or updates the Swarm service ([details](Operations-Automation-Container-Updater)) |
| `container-log-exporter` | Containers, Compose stacks, Swarm stacks or Swarm services | Copies new log lines to an object storage target as NDJSON. Administrators only ([details](Operations-Automation-Log-Exporter)) |
| `webhook-receiver` | Named containers, Compose stacks, Swarm stacks or Swarm services | Updates or redeploys them, or syncs named Git-backed Compose stacks, each time its URL is called ([details](Operations-Webhooks)) |
| `stack-git-syncer` | Compose stacks, named or by name pattern | Redeploys a stack deployed from a Git repository when its branch or tag has moved ([details](Usage-Stacks-Git#automatic-sync)) |
| `activity-log-exporter`, `backup-syncer` | This instance | Administrators only, no environment ([Activity](Administration-Activity), [Backups](Administration-Backups)) |

1. Open `Automation` and choose `New automation`. From an object's page, `Add to new automation` on the `Automation` tab fills in the environment and the object.
2. Choose the type and the environment, then `Continue`. A standard user is offered the environments they can see, without the local socket environment, and no administrator-only type.
3. Fill in `Name`, `Schedule`, `Target` and `Settings` ([Fields](#fields)). The form is headed `Step 2 of 2`.
4. Choose `Create automation`.

Result: the automation page with `The automation was created and is disabled. Run a dry run, then enable it.` and the state `Automation disabled`. For `webhook-receiver`, the `Webhook URL` page instead ([Create a webhook](Operations-Webhooks#create-a-webhook)).

![Step 2 of the new-automation form for stack-restarter](images/Operations-Automation-1.webp)

- A refused field re-renders the form with the message beside the field. Messages: [Troubleshooting](Troubleshooting-Automation#not-changed-when-expected).
- A container, stack or Swarm service that does not exist yet is accepted as a target.
- Creating, enabling and resuming need create access to the environment and write access to every object the target names that the user can see. Roles and ownership: [Access control](Usage-Access-Control).
- No automation removes an object, except `container-updater` in update mode, which removes the container each update replaces and, when `prune_replaced` is on, the image it replaced ([Removal of replaced images](Operations-Automation-Container-Updater-Holds-and-Cleanup#removal-of-replaced-images)).
- Each automation has one job. Jobs, run states, schedule syntax, overrun and history: [Jobs](Administration-Jobs).

`activity-log-exporter` and `backup-syncer` need no environment or target: [Automations without an environment](Operations-Automation-Targets#automations-without-an-environment).

## Fields

| Field | Accepted values | Default | Effect | Who may set it |
|---|---|---|---|---|
| Name | 1 to 64 printable characters, unique among the owner's automations of one type, ignoring case | None | Identifies the automation. Shown only to the owner and administrators | Owner, administrators |
| Type | One of the offered types | None | Fixed after create | At create |
| Environment | One of the listed environments | None | Fixed after create | At create |
| Target | `Acts on` and its fields: up to 20 names, up to 8 name patterns, or label terms ([Targets](Operations-Automation-Targets)) | None | What each run acts on. Not shown without an environment | Owner, administrators |
| Schedule type | `Fixed interval` or `Cron expression`, as the type allows | The type's | Not offered for `webhook-receiver`. Hidden when the type allows one kind | Owner, administrators |
| Schedule | Whole seconds for an interval; five fields for cron, such as `0 3 * * *` | The type's | When runs start ([Schedules](#schedules)) | Owner, administrators |
| Time zone | An IANA name | `UTC` | Cron expressions use it; an interval ignores it | Owner, administrators |
| Settings | The type's own fields, then the common settings below | The type's | Type-specific behaviour | Owner, administrators |

| Common setting | Accepted values | Default | Effect |
|---|---|---|---|
| `suppression_seconds` (`Leave an object alone after someone acts on it, in seconds`) | 0 to 3600. 0 turns it off | 300 (0 for `webhook-receiver`) | Window after a user's action during which runs skip the object ([Suppression window](Operations-Automation-Runs#suppression-window)) |
| `max_consecutive_failures` (`Disable the automation after failed runs in a row`) | 1 to 100 | 5 | Failed runs in a row before the job is disabled |

- An empty setting takes its default.
- An automation cannot hold a secret in its settings or target.
- Each owner can have at most 50 automations.

## Edit

| Item | Behaviour |
|---|---|
| Changeable | Name, target, settings, schedule, time zone |
| A save that changes nothing | Records nothing |
| A save that changes the target, a setting or the schedule of an enabled automation | The automation is saved and disabled. The page reads `The automation is saved and disabled. Review it, then enable it again.` |
| A save that changes only the name | The automation stays enabled |
| Adding one object's name from the object's page | The automation stays enabled ([Add to an automation](Operations-Automation-Per-Object-Panel#add-to-an-automation)) |
| A schedule change | The next run is recomputed |
| Who | The owner or an administrator. The editor needs create access to the environment and write access to the named objects |

Any write to an automation ends the holds of its health checker ([Budget and hold](Operations-Automation-Health-Checker#budget-and-hold)).

## Enable

An automation is created disabled and runs only after it is enabled. `Enable` opens a confirmation page that changes nothing.

![Enable confirmation of a container-updater automation in update mode](images/Operations-Automation-2.png)

| The page shows |
|---|
| Name, type, environment, target, schedule, settings, state |
| `What changes`: the schedule and target, and what each run does to them |
| `container-updater`: `Matches now`, the objects the target matches, as the viewer may see them ([Confirmations for update mode](Operations-Automation-Container-Updater-Confirmations#confirmations-for-update-mode)) |
| The job's failed-run count, when above zero. A job disabled after failures is enabled again and the count cleared |
| A notice when the subsystem is switched off, or when the automation is already enabled |
| `Dry run first`, where the type supports a dry run |

- If the automation changed after the page was opened, a pause included, the enable is refused: `The automation changed since you reviewed it; review it again to enable it.` Open the page again.
- First run: one interval after enabling for an interval schedule; the next matching minute for cron. `webhook-receiver` has no schedule: the first call starts it, and calls are refused until the automation is enabled.
- The requester needs create access to the environment and write access to the named objects.

## Disable, pause and resume

| Action | Effect |
|---|---|
| `Disable automation` | The job stops firing. Nothing is deleted. A run in progress finishes. No confirmation |
| `Pause for` 1 hour, 4 hours, 24 hours or 7 days, then `Pause automation` | No new scheduled runs until the time is up. A run in progress finishes. Offered on an enabled automation |
| `Resume` | Clears the pause at once. Needs the access that enabling needs |

- A paused automation can still be run now or dry run.
- Pause and resume are also offered on the [per-object panel](Operations-Automation-Per-Object-Panel#per-object-panel).
- Who: the owner or an administrator.

## Run now

`Run now` opens a confirmation page that changes nothing, then starts one run outside the schedule.

| Item | Behaviour |
|---|---|
| Who | The automation's owner or an administrator |
| Authority | The owner's, whoever asks. The requester's write access to the target is checked as well |
| After | The page opens the run, with `The run has started.` |
| Schedule | The next scheduled run does not move |
| While paused | Allowed; the pause stays |
| Changed since review | If the automation changed after the confirmation was opened, nothing runs: `The automation changed since you reviewed it; review it again to run it.` |
| Refused | The automation is disabled, its job was disabled after failures, the subsystem is switched off or not available, a run is in progress, no run slot is free, the owner already has 2 runs, or the scheduler is stopping |
| Counts toward | The run slots and the failure counter ([Jobs](Administration-Jobs)) |

- For an automation without an environment, the confirmation lists `Environment` as `This instance`.
- While automation is paused after a restore, the confirmation shows `Automation is paused after a restore. Scheduled jobs are not running. An administrator can resume automation from the notice at the top of the page.`
- A `container-updater` automation in update mode offers `Dry run instead`.
- When the automation cannot run, its page shows `Cannot run now.` and the reason in place of `Run now`.

## Dry run

A dry run reports what a run would do and changes no container, stack or automation. Every type supports it. No confirmation.

| Item | Behaviour |
|---|---|
| Requested by | The automation's owner or an administrator |
| Allowed on | An enabled, disabled, paused or auto-disabled automation |
| Refused | The subsystem is switched off or not available, a run is in progress, no run slot is free, the owner already has 2 runs, or the scheduler is stopping |
| Reads | The host, the owner's access, suppression, the restart budget and holds, and whether an object is locked. `container-updater` also requests manifests from registries |
| Changes | Nothing on the host, no object lock, no activity event from the run |
| Stores | `container-updater` stores the update status of the containers and Compose stacks it checks ([Images](Usage-Images)). Nothing for Swarm services and stacks |
| Counters | The failure counter, backoff and next run do not change |
| Outcome | `success`, unless the run cannot read its target |

- Run detail holds the counts of a real run, with `would_restart` and `would_restart_count` in place of `restarted`. `would_restart` lists container names, or `stack <name>`, sorted, cut to 256 characters and ending `and N more`. Other types: [container-updater](Operations-Automation-Container-Updater#dry-run), [container-log-exporter](Operations-Automation-Log-Exporter#dry-run).
- The run page reads `Dry run: no container, stack or automation was changed. The detail below lists what the run would have done.`
- The automation page links the last dry run under `Last dry run`.
- A container that has used its restart budget is counted `exhausted`. An object locked at that time is counted `busy`.

## Delete an automation

| Item | Behaviour |
|---|---|
| Who | The automation's owner or an administrator. No target check, so a user who lost access to the target can still delete their automation |
| Confirmation | Names the automation, its type, environment and target; the number of recorded runs that are deleted; that activity events stay; that nothing the automation did is undone |
| Typed name | `Type the automation's name to confirm`. A different entry re-renders the page: `Type the automation's name exactly as shown to confirm.` |
| Deleted | The automation, its job and the job's runs. For `webhook-receiver`, its webhook: the URL stops working |
| Kept | Activity events. They keep `rule_id` and `rule_name` in their detail |
| Replaced images waiting | For `container-updater`, the confirmation states how many: `N replaced images waiting for removal are kept on the host and will not be removed.` ([Removal of replaced images](Operations-Automation-Container-Updater-Holds-and-Cleanup#removal-of-replaced-images)) |
| While a run is in progress | Refused: `This automation is running. Try again when the run ends.` |
| Renamed meanwhile | Nothing is deleted: `The automation changed since you reviewed it; nothing was deleted.` |
| Deletion running | A second deletion is refused: `It is already being deleted.` |
| More than 2,000 activity events | They are detached 2,000 at a time before the automation is deleted. The page answers when it is done |
| Refused after events were detached | The automation stays. The message ends `N activity entries are already detached from it. Delete it again to finish.` Detached restarts no longer count towards a restart budget |

The confirmation for an `activity-log-exporter` automation adds `Activity held for export`: how many activity events the automation holds back from retention, and that deleting it ends the hold, so retention may then remove them ([Activity](Administration-Activity)). Its cursor is deleted with it.

## Schedules

| Property | `container-health-checker` | `stack-restarter` | `container-updater` |
|---|---|---|---|
| Schedule types | Fixed interval | Fixed interval, cron | Fixed interval, cron |
| Interval | 60 s to 30 days | 3600 s to 30 days | 900 s to 30 days |
| Time limit of a run | 30 minutes | 30 minutes | 60 minutes |
| Wait for an object lock | 10 s | 60 s | 60 s |

- All types skip an overlapping run; a missed run is recorded `skipped`, reason `missed`, and never replayed: a restart planned for 03:00 is not run at 10:00.
- `container-log-exporter`: interval 900 s to 30 days or cron, time limit 30 minutes. `activity-log-exporter` and `backup-syncer`: interval 3600 s to 30 days or cron. [Subsystems](Reference-Subsystems#properties) lists every property.
- `webhook-receiver` has no schedule: a call arms one run, started at least 60 s after the job's previous run began ([Calls](Operations-Webhooks#webhook-calls)).
- Schedule syntax, time zones and daylight saving time: [Jobs](Administration-Jobs#schedules).

## Unreachable environments

| Case | Result |
|---|---|
| The host is unreachable, does not answer in time, or answers as a node that is not an active Swarm manager | Run `skipped`, reason `environment_unreachable`, with `kind` `unreachable`, `outcome_unknown` or `not_swarm_manager`. Not counted toward the failure threshold |
| The address of a TCP environment is refused by the address policy ([Address policy](Reference-Security#address-policy)) | `skipped`, `kind` `unreachable` |
| The host fails mid-run | The remaining objects fail. The run is `partial` or `failure` |
| The host answers with an unexpected response | `failure`, reason `engine_error` |
| The environment's stored connection details cannot be used | `failure`, reason `environment_credentials`. Counted toward the failure threshold |
| The host runs an unsupported Engine API version | `failure`, reason `environment_unsupported`. Counted toward the failure threshold |
| Saving an automation with a container target while the host is unreachable | Refused: `The environment is unreachable; the target could not be checked.` |

Nothing is queued. An action planned for a host that was down is not run afterwards; the next fire reads the current state.

## Notifications for automation events

| Event type | Sent when | Actor subsystem |
|---|---|---|
| `automation_run_failed` | A run ends `failure` or `partial` | Any |
| `automation_run_succeeded` | A run ends `success` after attempting at least one action. Not for a dry run | Any |
| `automation_disabled` | A job is disabled after failed runs | Any |
| `update_applied` | The updater recreates a container, redeploys a stack or updates a service successfully | `container-updater` |
| `update_rolled_back` | The updater restores a container or service, or fails to | `container-updater` |
| `webhook_deployed` | A webhook call updates or redeploys a target successfully | `webhook-receiver` |
| `webhook_rolled_back` | A webhook call's update is rolled back, or the rollback fails | `webhook-receiver` |
| `container_restarted_by_automation` | An automation restarts a container | Any |
| `container_restart_failed` | An automation could not restart a container | Any |
| `job_unscheduled` | The scheduler leaves an automation's job with no next run | Any |
| `restart_hold_placed` | A container uses its restart budget | `container-health-checker` |
| `restart_hold_released` | A held container is released | Any |

Messages about a run name the objects acted on and the ones that failed, with the reason for each.

`automation_run_succeeded` is one of the 13 [limited types](Administration-Notifications#noise-limit): a channel holds at most 20 queued entries of it, and the next message reports the rest as `<n> more Automation run succeeded events not sent`. Subscriptions and delivery: [Notifications](Administration-Notifications-Event-Types#event-types).

## Subpages

| Page | Content |
|---|---|
| [Targets](Operations-Automation-Targets) | What an automation acts on, target fields, name matching |
| [Runs](Operations-Automation-Runs) | Owner authority, checks, outcomes and reasons |
| [Per-object panel](Operations-Automation-Per-Object-Panel) | The `Automation` tab of a container, stack or service |
| [Health checker and stack restarter](Operations-Automation-Health-Checker) | `container-health-checker`, `stack-restarter` |
| [Container updater](Operations-Automation-Container-Updater) | `container-updater` |
| [Log exporter](Operations-Automation-Log-Exporter) | `container-log-exporter` |

## See also

- [Webhooks](Operations-Webhooks)
- [Jobs](Administration-Jobs)
- [Access control](Usage-Access-Control)
- [Activity](Administration-Activity)
- [Troubleshooting automation](Troubleshooting-Automation)
- [Subsystems](Reference-Subsystems)
