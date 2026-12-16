A run is one execution of a job. This page covers how a run starts, how it ends, what the scheduler does around it and what is kept.

## Triggers

| Trigger | Started by |
|---|---|
| On schedule | The schedule |
| Catch-up | A missed fire of a job with catch-up |
| Queued | The queue overrun policy ([Overrun policies](Administration-Jobs#overrun-policies)) |
| Run now | An administrator, with `Run now`; or the automation's owner, with `Run now` on the automation's page |
| Dry run | An administrator, with `Dry run`; or the automation's owner, with `Dry run` on the automation's page |
| Webhook call | A call to a webhook automation's URL ([Webhook calls](Operations-Webhooks#webhook-calls)). `Scheduled for` is the time the call armed the job |

## Outcomes and reasons

| Outcome | Meaning |
|---|---|
| In progress | No outcome yet |
| `success` | The run finished |
| `partial` | The run finished and some of its objects failed |
| `failure` | The run failed |
| `skipped` | The run did not act, and says why |
| `interrupted` | The run was cut short |

Every outcome other than `success` and `partial` has a reason, a lowercase code of up to 64 characters. A `partial` run of an automation has one too ([Outcomes](Operations-Automation-Runs#outcomes)).

| Outcome | Reason | Meaning |
|---|---|---|
| `skipped` | `missed` | The fire was later than the misfire grace |
| `skipped` | `capacity` | No run slot was free |
| `skipped` | `overrun`, `overrun_collapsed` | [Overrun policies](Administration-Jobs#overrun-policies) |
| `skipped` | `queue_dropped` | A queued fire was dropped |
| `skipped` | `object_busy` | Another action held the object's lock ([Object locks](#object-locks)) |
| `skipped` | `suppressed` | A user acted on the object recently; for `container-health-checker`, also another automation restarted, started, stopped, redeployed, recreated or updated it or its stack ([Suppression after a user acts](#suppression-after-a-user-acts)) |
| `skipped` | `environment_unreachable` | The host could not be used when the run began, and no person needs to act. Detail `kind`: `unreachable`, `outcome_unknown` or `not_swarm_manager`. Not counted toward the failure threshold ([Unreachable environments](Operations-Automation#unreachable-environments)) |
| `skipped` | `rule_disabled`, `rule_paused` | The automation was switched off or paused as the run began |
| `skipped` | `scheduler_stopped` | The application was stopping, or the scheduler was suspended for a restore, as the run was claimed |
| `skipped` | `dry_run_unsupported` | A dry run reached a subsystem that does not support one |
| `failure` | `owner_access_lost` | The automation's owner can no longer run it ([Owner access at every run](#automations)) |
| `failure` | `rule_missing`, `environment_missing`, `parameters_invalid` | The automation is gone, has no environment, or its parameters no longer validate |
| `failure` | `deadline` | The run exceeded its time limit and was cancelled safely |
| `failure` | `outcome_unknown` | The run exceeded its time limit and was cancelled; what it changed is not known. Detail: `time_limit_seconds` |
| `failure` | `no_activity_event` | The run acted and recorded no activity event ([Jobs and scheduler](Reference-Activity-Events-Operations#jobs-and-scheduler)) |
| `failure` | `dry_run_took_lock`, `dry_run_wrote_event` | A dry run took an object lock or wrote an activity event ([Dry run](Administration-Jobs#dry-run)) |
| `failure` | `target_missing`, `target_invalid`, `selector_invalid`, `permission_denied`, `restart_budget_exhausted`, `all_objects_failed`, `compose_unavailable`, `engine_error`, `environment_credentials`, `environment_unsupported` | Reasons written by automations ([Reasons](Operations-Automation-Runs#reasons)) |
| `failure` | `subsystem_unavailable` | No implementation of the subsystem is registered |
| `failure` | `detail_invalid`, `run_unsettled` | The run's result could not be stored |
| `failure` | The exception class name in lower case with underscores, such as `connection_error` | The run raised an error. `unspecified` when no code can be derived |
| `interrupted` | `process_stopped` | The application stopped while the run was in progress. Found at the next start |
| `interrupted` | `shutdown` | The application shut down in an orderly way during the run |
| `interrupted` | `superseded` | Replaced by `Cancel the running one` |
| `interrupted` | `suspended` | A restore took the instance offline while the run was in progress ([Restore and the scheduler](#restore-and-the-scheduler)). Message: `The scheduler was paused while this run was in progress.` |

- `Message` is up to 512 characters of text the product wrote. Text from an unexpected error is never stored; only the reason code is.
- `Detail` is a flat map of at most 24 keys with string, number, boolean or null values. Strings are cut to 3,072 characters.
- Message and detail are scrubbed of secrets before storage.

## Time limit

A run that exceeds its limit is cancelled and recorded `failure`, reason `deadline` or `outcome_unknown`.

| Subsystem | Limit |
|---|---|
| `environment-snapshot-refresher` | 10 minutes |
| `notification-sender` | 15 minutes |
| `container-updater`, `webhook-receiver` | 60 minutes |
| `backup-syncer` | 180 minutes |
| Default for any other subsystem | 30 minutes |

## Heartbeat, shutdown and restart

| Event | Behaviour |
|---|---|
| While running | The scheduler stamps every running run every 30 s |
| Orderly shutdown | Every running run is cancelled and recorded `interrupted`, reason `shutdown`, within 10 s. A recreate or stack operation of the run is then waited for ([Time allowed for a stop](Reference-Deployment-Startup#time-allowed-for-a-stop)) |
| A run not recorded within that time, or a crash | Recorded `interrupted`, reason `process_stopped`, at the next start. The message names the last heartbeat |

At every start, in this order:

1. Every run left in progress becomes `interrupted`, reason `process_stopped`. Each gets an activity event, except runs of subsystems that write none.
2. Each enabled job's gates are re-read. A job that cannot run has its next run cleared. A job that can run and has none gets one. A stored next run that has already passed is kept.
3. The scheduler serves every job whose next run has passed. Within the misfire grace the run is a normal scheduled run. Later, it is one catch-up run or one `skipped` run with reason `missed` ([Next run and missed runs](Administration-Jobs#next-run-and-missed-runs)).
4. The loop starts.

- The start-up sweep logs `scheduler_recovered`.
- A job whose subsystem has no implementation in this build is logged once at start as `scheduler_subsystem_unavailable`.

## Restore and the scheduler

A restore suspends the scheduler ([The offline gate](Administration-Backups-Restore#the-offline-gate)).

| Item | Behaviour |
|---|---|
| Runs in progress | Cancelled and recorded `interrupted`, reason `suspended`. They leave the failure count unchanged |
| Due jobs | Not claimed while the scheduler is suspended |
| `Run now`, `Dry run` | Refused: `The scheduler is not accepting runs right now.` |
| A fire in flight | A fire that was being started when the suspension began is recorded `skipped`, reason `scheduler_stopped` |
| End of a cancelled or failed restore | The suspension ends and jobs are claimed again |
| Re-encryption of stored secrets | Suspended from the start of the re-key until it ends |
| After a restore that replaced the data | The suspension stays until an administrator resumes automation, across restarts ([After a restore](Administration-Backups-Restore#after-a-restore)) |

## Failures

| Item | Behaviour |
|---|---|
| A run fails when | It reports `failure`, raises an error, exceeds its time limit, finds its owner without access, or records no required activity event |
| Counter | `Consecutive failures` rises by 1 on `failure`. `success` resets it to 0. `partial`, `skipped`, `interrupted` and dry runs leave it |
| Threshold | The count at which the job is disabled. 5 unless the subsystem declares another. An automation sets its own with the parameter `max_consecutive_failures` (1 to 100). A subsystem with no threshold never disables its jobs |
| Backoff | After a failure of a scheduled run: `min(1 hour, 60 s × 2^(n−1))`, where `n` is the failure count, multiplied by a random factor from 0.5 up to but excluding 1.0. The retry time is now plus that delay |
| Backoff, interval schedule | The next run is the first slot of the schedule's own phase at or after the retry time, and not earlier than the next scheduled fire |
| Backoff, cron schedule | The later of the next scheduled fire and the retry time |
| No backoff | Jobs with no threshold, failed `Run now` runs, and webhook jobs |
| Auto-disable | At the threshold the job is disabled: no next run, state `Disabled after N failures`. One activity event is recorded. The automation is not deleted or changed |
| Re-enable | An administrator, with `Enable job` (a confirmation page); or the automation's owner or an administrator, by enabling the automation on its page ([Enable](Operations-Automation#enable)). Resets the counter to 0 and schedules the next run |
| After re-enable | The job fires again after one interval for an interval schedule, or at the next matching minute for cron |

- A failure is never retried sooner than the schedule says.
- The snapshot refresher and `notification-sender` have no threshold. They are never disabled by failures and are not backed off.
- Re-enabling a job whose automation is disabled leaves it without a next run until the automation is enabled.

### Enable a job disabled after failures

1. Open `Jobs` and find the job. Its state reads `Disabled after N failures`.
2. Open the job and read `Last run` and the run history for the reason of the last failures. Fix the cause named there ([Job failures](Troubleshooting-Automation#job-failures)).
3. Select `Enable job`. The confirmation page lists what changes: the failure count is reset to 0, the job runs on its schedule again, and it is disabled again after the threshold.
4. Select `Enable job`. The job page reads `The job is enabled.`; the state is `Scheduled` and `Next run` shows a time.
5. When the state is not `Scheduled`, check the other gates in [States](Administration-Jobs#states): the automation, the subsystem switch and any pause.

An enable that finds the job already enabled records nothing. The confirmation page says `The job is already enabled. Confirming changes nothing.`

## Run history

| Item | Behaviour |
|---|---|
| Not recorded | A successful scheduled run of a job without an automation whose subsystem writes no activity event. The snapshot refresher and `notification-sender` are such subsystems |
| Recorded | Every other run of those jobs: `Run now`, catch-up, and any run ending `partial`, `failure`, `skipped` or `interrupted`. Every run of a job of an automation |
| Kept | The newest 500 finished runs of each job |
| Deleted | Finished runs beyond those 500, by the hourly pass |
| Never deleted | A run in progress, and any run an activity event refers to. Those runs stay as long as the event does |
| Deleted with | The job. A job is deleted with its environment |
| Not deleted by this pass | Activity events. Retention removes them when it is set ([Housekeeping](#housekeeping)) |

- The pass runs at start and then at the top of each hour ([Housekeeping](#housekeeping)). A failure of the run step is logged as `run_pruning_failed`; the step runs again the next hour.
- A run that leaves no row has no run page. An orderly shutdown or a suspension that ends one inserts its row as `interrupted`. A run in progress when the process stops without an orderly shutdown leaves no row.
- A deleted run's id is never reused.
- Deleting an environment deletes its automations, their jobs and the jobs' runs ([Deleting an environment](Usage-Environments#deleting-an-environment)). The activity events written for them stay and keep the automation's id and name.
- Deleting an automation deletes its job and the job's runs ([Delete an automation](Operations-Automation#delete-an-automation)). The activity events stay.

### Latest run

| Place | Shows |
|---|---|
| Jobs list, column `Last run` | The latest run, recorded or not: outcome and start time. Linked to the run page when the run has a history row |
| Job page, fact `Last run` | The same |

- The start time and outcome of a run that leaves no row are held in memory since start and stored on the job. The stored copy is written when the job's previous run did not succeed or its failure counter is above 0, and otherwise at most once an hour. After a restart the stored copy is shown until the job runs again.
- A recorded run later than the held one replaces it.

## Environment status and check times

| Item | Behaviour |
|---|---|
| Stored by a refresh | The environment's status, check time and counts, when the status, the failed stage, the status message, a host version field, the Compose CLI version, a count or the snapshot error differs from the stored value |
| Stored on the first refresh | The first refresh of each environment after start always writes |
| Stored at least hourly | A refresh writes when the stored check time, or the stored snapshot time, is an hour or more behind |
| Not stored | A refresh that finds nothing changed and is none of the above |
| Shown | Pages show the time of the latest check, stored or not ([Environment list](Usage-Environments#environment-list)) |

## Housekeeping

One pass runs at start and then at the top of each hour (UTC), inside the scheduler's loop. It has three steps, in this order.

| Step | Work | Failure |
|---|---|---|
| 1 | Gives an enabled job without a next run one, when every gate is open and its schedule has a further fire time ([States](Administration-Jobs#states)) | Logged as `scheduler_job_rearm_failed` or `job_rearm_failed`. Step 2 still runs |
| 2 | Prunes finished runs ([Run history](#run-history)) | Logged as `run_pruning_failed`. Step 3 still runs |
| 3 | Applies activity retention, only when `DOCKMIN_ACTIVITY_RETENTION_DAYS` is set ([Set retention](Administration-Activity-Retention-and-Export#set-retention)) | Logged as `retention_failed`. The next pass retries |

- No job is claimed while a pass runs. Retention is bounded to 20 batches a pass.
- The pass logs `scheduler_housekeeping` when it removed runs or events or scheduled a job again ([Application log lines](Reference-Log-Format#application-log-lines)).
- Retention removes events as the actor `activity-log-pruner` ([Subsystems](Reference-Subsystems#registered-subsystems)). Each batch that removes events writes one `activity_log_pruned` event.

## Object locks

A user and a subsystem contend for the same object lock.

| Item | Behaviour |
|---|---|
| A subsystem finds the object locked | Waits up to its lock wait (10 s unless the subsystem sets another) |
| Still locked | `skipped` run, reason `object_busy`. Detail: `holder_type` (`user` or `subsystem`), `holder_label` (the user name or the subsystem name), `holder_action`, `holder_age_seconds` |
| A user finds the object locked by a subsystem | The user's action fails at once |
| Administrator kill during a held `stop` or `restart` | Allowed, whoever holds the lock. The held action finishes and records its own outcome |

## Suppression after a user acts

Automation stands back from an object a user has just acted on.

| Item | Behaviour |
|---|---|
| Starts when | A user's action on a container, stack, network, volume, image or node ends. An administrator's kill that overrides a held `stop` or `restart` counts |
| Does not start for | An action a subsystem takes, an action refused because the object was locked, and `Run now` |
| Window | The automation's `suppression_seconds` (0 to 3600; 0 turns suppression off for the automation), otherwise the subsystem's default, 5 minutes unless it sets another |
| Checked | By the subsystem, for each object it is about to act on |
| Effect | The object is skipped. A run that acts on that one object only is `skipped`, reason `suppressed` |
| Memory | Entries older than 60 minutes are dropped. At most 10,000 objects are held. After an entry has been dropped for space, a lookup that finds nothing reads the activity log for the last 60 minutes |
| After a restart | Reloaded from the user actions in the activity log of the last 60 minutes, up to 10,000 |

### Lifecycle actions by other actors

`container-health-checker` also stands back from lifecycle actions by other actors.

| Item | Behaviour |
|---|---|
| Starts when | A user or a subsystem other than `container-health-checker` starts, stops, restarts, redeploys, recreates or updates a container or a Compose stack. A rollback of an update counts |
| Checked | Against the container and against the stack it belongs to |
| Window, memory, reload | As above, kept separately from user actions. The reload reads `container_started`, `container_stopped`, `container_restarted`, `container_recreated`, `container_update_rolled_back`, `stack_started`, `stack_stopped`, `stack_restarted`, `stack_redeployed` and `stack_updated` |
| Recorded | When the action completed. A refused or failed attempt records nothing. After a recreate the new container is recorded as well |
| Effect | `suppressed`, as for a user action. The run skip reads `The object was acted on recently.` |

## Automations

An automation names a subsystem, an environment, a target selector, parameters and a schedule.

| Item | Rule |
|---|---|
| Created | Disabled, with its job. It runs only after it is enabled |
| Name | 1 to 64 printable characters. Unique among the owner's automations of one subsystem, ignoring case |
| Target selector | At most 1 KiB, in the form the subsystem defines |
| Parameters | At most 16 KiB of JSON, validated by the subsystem. Unknown keys are refused. They are stored unencrypted and never hold a secret |
| Common parameters | `suppression_seconds` (0 to 3600), `max_consecutive_failures` (1 to 100) |
| Schedule | A kind the subsystem allows, with its minimum interval |
| Overrun policy | One the subsystem allows. The subsystem's default when none is given |
| Per owner | 50 automations |

- Automations are created, edited, enabled, disabled, paused, run and deleted on the Automation pages ([Automation](Operations-Automation)). They are also available through the JSON API ([JSON API](Reference-JSON-API#schema-files)).
- Administrators manage every automation. A standard user manages their own automations, and only for subsystems that act on one environment. An automation with no environment is for administrators only.
- Creating, changing, enabling or resuming an automation needs create access to the automation's environment and the subsystem's own target check. A standard user is refused on a local-socket environment ([Local socket](Usage-Environments-Local-Socket)). Another user's automation is not found.
- The automation's owner is the user who created it.

### Owner access at every run

An automation's runs act with the authority of its owner, whoever started them. The owner is checked at every run: scheduled, `Run now` and dry run.

| Owner | Result |
|---|---|
| Deleted, or disabled | `failure`, reason `owner_access_lost` |
| Administrator | Run proceeds |
| Standard user | Needs create access to the automation's environment (not a local socket) and the subsystem's own target check. Otherwise `failure`, reason `owner_access_lost` |

- Before acting on each object, the run checks the owner's current write access to that object. An object the owner may not write to is not acted on. For an administrator the check confirms the account is still enabled and still an administrator.
- `owner_access_lost` counts toward the threshold, so an automation whose owner lost access ends disabled, with an activity event.
- Nothing is written to the host by a run that fails this check.

## See also

- [Jobs](Administration-Jobs)
- [Automation](Operations-Automation)
- [Automation runs](Operations-Automation-Runs)
- [Troubleshooting automation](Troubleshooting-Automation#job-failures)
- [Activity events: jobs and scheduler](Reference-Activity-Events-Operations#jobs-and-scheduler)
