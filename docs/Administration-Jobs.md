A job is a schedule owned by one subsystem; a run is one execution of a job. One scheduler runs every job. The Jobs page, job pages, run pages and the subsystem switches are for administrators ([Access control](Usage-Access-Control)).

## Jobs page

The Jobs page lists every scheduled job: every user's automations and the system tasks that have no automation. Its introduction reads `The administrator's view of every scheduled job: every user's automations, and the system tasks that have no automation.` It is the first entry of the `Administration` group in the sidebar.

![Jobs list](images/Administration-Jobs-1.webp)

| Term | Meaning |
|---|---|
| Subsystem | A named automation actor ([Subsystems](Reference-Subsystems#registered-subsystems)) |
| Automation | A user-defined target and parameter set for a subsystem. An automation has exactly one job |
| Job | A schedule, an overrun policy, a failure counter and the next time it fires. One per automation. A subsystem without automations has one job of its own |
| Run | One execution of a job, with a trigger, an outcome and a reason |

- Automations are created and managed on the Automation pages, by their owners and by administrators ([Automation](Operations-Automation)). A standard user sees and manages their own automations, their runs and their dry runs there.
- Job and run state is stored in the database and survives restarts.
- The snapshot refresher and `notification-sender` take no automations. Each has one job that exists from first start.
- `container-health-checker`, `stack-restarter`, `container-updater` and `stack-git-syncer` take automations; each automation has one job.
- `activity-log-exporter` and `backup-syncer` take automations for administrators only, without an environment ([Automations without an environment](Operations-Automation-Targets#automations-without-an-environment)). `container-log-exporter` takes automations for administrators only, with an environment and a target ([Log exporter](Operations-Automation-Log-Exporter)).
- `webhook-receiver` takes automations whose job has no schedule: a call to the automation's URL starts a run ([Webhooks](Operations-Webhooks)).
- `activity-log-pruner` owns no job. It is not listed on the Jobs page or among the subsystem switches ([Housekeeping](Administration-Jobs-Runs#housekeeping)).
- `container-state-recorder` owns no job and is not listed on the Jobs page or among the subsystem switches. It writes from the Engine events stream ([Subsystems](Reference-Subsystems#registered-subsystems)).

| Column | Content |
|---|---|
| Name | The automation name, or the subsystem name for a job without an automation. The subsystem name is shown beneath. A job of an automation has an `Open automation` link |
| Kind | `Automation` for the job of an automation, `System task` for a job without one |
| Environment | The environment of the automation, or `All` |
| Schedule | `Every 5 minutes`, or the cron expression with its time zone. `When called` for a webhook job |
| State | See [States](#states) |
| Next run | UTC. `—` when nothing is scheduled. For a webhook job, `Pending` while a call is waiting and `When called` otherwise |
| Last run | Outcome of the latest run with its start time, linked to the run page when the run has a history row. `Never run` when there is none ([Latest run](Administration-Jobs-Runs#run-history)) |

| Control | Behaviour |
|---|---|
| `Subsystem` filter | `All subsystems` or one subsystem name. A subsystem that owns no job shows `Nothing matches these filters` |
| `Kind` filter | `All kinds`, `System task` or `Automation`. The two filters combine |
| `Apply filter`, `Reset` | A filter applies as soon as a value is chosen, and with `Apply filter`. `Reset` clears both |
| `Subsystems` | Opens the subsystem switches ([Pause, resume and switches](#pause-resume-and-switches)) |

An empty list reads `No jobs`, with an `Open subsystems` link.

## Job page

The job page shows the job's facts, its actions and its run history. The heading is the automation name, or the subsystem name for a job without an automation.

| Item | Content |
|---|---|
| `Stopped being scheduled` | When the scheduler gave up on the job, with a link to the event |
| Facts | State, kind, subsystem, automation, environment, schedule, next run, last run, pause end, `If a run is still going when the next is due` (the overrun policy), `Missed runs`, `Consecutive failures` with the threshold, `Subsystem switch`, `Automation status` |
| `Missed runs` | `Run once as soon as the application is running again` for a subsystem with catch-up, `Skipped` otherwise |
| Overrun policy labels | `Skip the new run`, `Queue one new run`, `Cancel the running one` |
| Actions | `Run now`, `Pause job` with `Pause for`, or `Resume`, `Enable job` after an automatic disable, `Dry run` where the subsystem supports it |
| Run history | Newest first: started, trigger, outcome, result (reason and message), duration |

- `Pause for` offers `1 hour`, `4 hours`, `24 hours`, `7 days`. On a job that belongs to an automation, `Pause job` and `Resume` act on the automation.
- A job in a state where it cannot run shows `Cannot run now.` with the reason in place of `Run now`.
- `Dry run` is offered when the subsystem supports it and the job is not `Not available`, `Subsystem disabled` or already running. A disabled automation and a job disabled after failures still offer it.
- `Run now`, `Enable job` and the subsystem switch open a confirmation page that changes nothing. `Pause job` and `Resume` act at once.
- An empty run history reads `No runs recorded`.

A job without an automation shows a note above the facts where its behaviour is set:

| Job of | Note |
|---|---|
| `notification-sender` | Built in; delivers queued notifications to the channels, which are set on the Notifications page ([Notifications](Administration-Notifications)) |
| `environment-snapshot-refresher` | Built in; refreshes each environment's status and object counts. Its interval is `DOCKMIN_SNAPSHOT_INTERVAL_SECONDS`, which takes effect at the next start |

Trigger labels in the history:

| Label | Started by |
|---|---|
| `On schedule` | The schedule |
| `Catch-up` | A missed fire of a job with catch-up |
| `Queued` | The queue overrun policy |
| `Run now` | An administrator, or the automation's owner |
| `Dry run` | An administrator, or the automation's owner |
| `Webhook call` | A call to a webhook automation's URL |

Outcome labels: `Running` (no outcome yet), `Success`, `Partial`, `Failed`, `Skipped`, `Interrupted` ([Outcomes and reasons](Administration-Jobs-Runs#outcomes-and-reasons)).

## Run page

The run page shows one run under the sections `Outcome`, `Detail` and `Job`. The heading is `Run <id>`.

| Item | Content |
|---|---|
| Outcome, `Reason`, `Message` | See [Outcomes and reasons](Administration-Jobs-Runs#outcomes-and-reasons) |
| `Trigger`, `Scheduled for`, `Started`, `Finished`, `Took` | `Scheduled for` is absent for a run no schedule fired. `Finished` reads `Still running` while the run is in progress |
| `Detail` | The recorded key and value pairs. `Yes` and `No` for booleans, `—` for null. `This run recorded no detail.` when empty |
| `Job` | Link to the job, the subsystem, the automation, and `State now` |

| Control | Behaviour |
|---|---|
| `Back to the job` | Opens the job page |
| `Events of this run` | Opens the activity log filtered to the run ([Filters](Administration-Activity#filters)) |

- A dry run shows the note `Dry run: no container, stack or automation was changed.`
- A run in progress refreshes its outcome and detail until it ends. The automation run page behaves the same ([Automation](Operations-Automation#run-now)).

## States

The state column of the Jobs page shows one label per job.

| Label | Meaning |
|---|---|
| `Running` | A run is in progress in this process |
| `Scheduled` | The job has a next run |
| `Paused until <time>` | The job, or the automation that owns it, is paused |
| `Automation disabled` | The automation that owns the job is switched off |
| `Disabled after N failures` | The job was switched off automatically ([Failures](Administration-Jobs-Runs#failures)) |
| `Subsystem disabled` | The subsystem switch is off ([Pause, resume and switches](#pause-resume-and-switches)) |
| `Not available` | This build has no implementation of the subsystem. Its jobs are kept and do not run |
| `Nothing scheduled` | The job is enabled and available, and has no next run. The reason follows the label |
| `Waits for calls` | A webhook job that is enabled and available, with no call waiting. A job with a call waiting is `Scheduled` and its next run reads `Pending` |

- When several apply, the first of these is shown: `Not available`, `Subsystem disabled`, `Disabled after N failures`, `Automation disabled`, `Running`, `Paused`, `Nothing scheduled` or `Waits for calls`, `Scheduled`.
- A job has a next run only when every gate is open: the job is enabled, the automation is enabled, no pause is in force, the subsystem is on and available.
- A restart, and the hourly [housekeeping](Administration-Jobs-Runs#housekeeping), recompute the next run of every enabled job that has none. Housekeeping leaves paused jobs and jobs that wait for calls alone.
- A busy database is retried and does not count as a failure to serve a job. The job stays due.

`Nothing scheduled` is reached when:

| Cause | Reason shown | Logged |
|---|---|---|
| The scheduler failed to serve the job three times in a row | `The scheduler could not start the job three times in a row.` | `scheduler_job_unscheduled` |
| The stored schedule cannot be read | `The stored schedule cannot be read.` | `scheduler_schedule_invalid`, `job_schedule_invalid` |
| The stored schedule has no further fire time | `The schedule has no further fire times.` | `scheduler_schedule_exhausted` |

- When the scheduler gives up on a job it writes one `scheduled_job_unscheduled` row ([Jobs and scheduler](Reference-Activity-Events-Operations#jobs-and-scheduler)), which the notification type `job_unscheduled` reports.
- The reason is read from that row. It is not shown once activity retention has removed the row.
- A webhook job that could not be served three times in a row drops the call, writes the row and reads `Waits for calls`.
- Housekeeping schedules a job again after three failures to serve it, and the reason is no longer shown. A job that fails again before it was served once is given up on again without a new row. A new row follows once the job was served, changed, or dockmin restarted.

A job disabled after failures is enabled again with `Enable job` ([Failures](Administration-Jobs-Runs#failures)). Messages and causes: [Job failures](Troubleshooting-Automation#job-failures).

## Schedules

A schedule is an interval or a five-field cron expression, with a time zone. Both are validated when saved. Cron syntax, macros, refused input, time zones and daylight saving time: [Cron and time zones](Administration-Jobs-Cron-and-Time-Zones).

### Interval

| Item | Rule |
|---|---|
| Value | Whole seconds, decimal digits only, up to 10 digits |
| Minimum | 60 s. A subsystem may set another: 900 s for `container-updater` and `container-log-exporter`, 300 s for `stack-git-syncer`, 3600 s for `stack-restarter`, `backup-syncer` and `activity-log-exporter`, 15 s for the snapshot refresher and `notification-sender` |
| Maximum | 2,592,000 s (30 days) |
| Phase, job of an automation | The next fire is the previous fire plus whole intervals, the first one after now |
| Phase, job without an automation | Fires when Unix time is a whole multiple of the interval |
| First fire, job of an automation | One interval after the job is enabled or enabled again |
| First fire, job without an automation | The first multiple of the interval after the job is created. A subsystem with catch-up creates its job due at once |
| Time zone | Validated and stored; not used |
| Description | The largest unit among days, hours, minutes and seconds that divides the value: `Every 5 minutes`, `Every hour`, `Every 2 days`, `Every 90 seconds` |

### System tasks

| Task | Interval | Fires |
|---|---|---|
| Job of `environment-snapshot-refresher` | `DOCKMIN_SNAPSHOT_INTERVAL_SECONDS`, default 60 s | When Unix time is a whole multiple of the interval |
| Job of `notification-sender` | 60 s | When Unix time is a whole multiple of 60 s, and as soon as a notification is queued ([Subsystems](Reference-Subsystems#registered-subsystems)) |
| Scheduler housekeeping | 3600 s | At the top of each hour, UTC. One pass runs at start first ([Housekeeping](Administration-Jobs-Runs#housekeeping)) |

| Interval | Fire times |
|---|---|
| 60 s | Every minute, at second 0 |
| 90 s | `hh:00:00`, `hh:01:30`, `hh:03:00`, `hh:04:30`, and so on. 90 divides 3600, so each hour repeats |
| 70 s | Every 70 s counted from the Unix epoch. 70 divides neither 60 nor 3600, so the offset into the hour changes from hour to hour |

- After a fire, the next fire is the first multiple of the interval after the current time.
- At start, a stored next run in the future that is not a multiple of the interval moves to the first multiple after start. A stored next run that has passed is served first ([Next run and missed runs](#next-run-and-missed-runs)).
- A changed interval setting takes effect at the next start. A fire already due is kept.
- After a pause, the next fire is the first multiple at or after the pause end.
- Jobs of automations do not use this grid. Each keeps its own phase.

## Next run and missed runs

| Item | Behaviour |
|---|---|
| Misfire grace | 60 s. A fire later than this is a missed fire |
| Missed fire, subsystem with catch-up | One `Catch-up` run, scheduled for the first missed fire. Later missed fires are not run |
| Missed fire, no catch-up | One `skipped` run, reason `missed`, then the schedule moves forward. Detail: `first_missed`, `missed_count` |
| No free run slot when due | The fire waits and is served as soon as a slot frees. If it is by then later than the grace: a catch-up run for a job with catch-up, otherwise a `skipped` run, reason `capacity` |
| Causes of a late fire | The application was stopped, the host was suspended, or the process was starved |
| Pause | Fires that fall inside a pause are not missed and not recorded. The first fire at or after the pause end is the next run |
| Subsystem switched off, or automation disabled | Fires in the meantime are not missed, not replayed and not recorded |
| Failure backoff | See [Failures](Administration-Jobs-Runs#failures) |
| Webhook job | No fire times and no misfire grace. A call arms the job: the next run is the call time, or 60 s after the previous run started if later ([Webhook calls](Operations-Webhooks#webhook-calls)) |
| Webhook call limit | At most one call waits |
| Webhook call waiting | Kept across a restart and served at the first tick. A pause, a disabled automation or a switched-off subsystem clears it |
| Early run | A health event can bring the next run of a `container-health-checker` automation forward to now. Every gate is respected, and a job with failed runs in a row is not moved ([Early runs](Operations-Automation-Health-Checker#early-runs)) |

- The scheduler re-reads the stored next run at least once a minute, so a clock change is absorbed within that time.
- The snapshot refresher, `notification-sender` and `backup-syncer` have catch-up. It is shown on the job page as `Missed runs`. At start:

  | Stored next run | Run at start |
  |---|---|
  | None: the first start ever, the job is created due at once | One `On schedule` run |
  | Passed by 60 s or less | One `On schedule` run |
  | Passed by more than 60 s | One `Catch-up` run, scheduled for the first missed fire |
  | In the future | None. The job fires when due |

  The next fire is then the first multiple of the interval after start ([System tasks](#system-tasks)).

## Overrun policies

An overrun is a fire that arrives while the job's previous run is still in progress.

| Policy | Behaviour | Recorded |
|---|---|---|
| `Skip the new run` (default) | The new fire does not run | `skipped` run, reason `overrun`, detail `running_run_id` |
| `Queue one new run` | One new run starts when the running run ends, with trigger `Queued`. A second fire while one is queued does not run | `skipped` run, reason `overrun_collapsed` |
| `Cancel the running one` | The running run is cancelled and recorded `interrupted`, reason `superseded`. The new run starts when it has stopped, within 30 s | If the old run has not stopped in 30 s: `skipped` run, reason `overrun`, message `The previous run did not stop in time.` |

- Every subsystem allows `Skip the new run`. `Cancel the running one` takes effect only for a subsystem whose runs are safe to cancel; under any other subsystem the job behaves as `Skip the new run`.
- The queued fire is held in memory. A restart discards it.
- A queued fire is dropped, recorded `skipped` with reason `queue_dropped`, when the job's own gates, schedule or automation settings change, or when the job cannot run at the moment the queued run would start.

## Pause, resume and switches

| Action | Applies to | Effect |
|---|---|---|
| Pause | A job without an automation, or the automation of a job | No new runs for 1 hour, 4 hours, 24 hours or 7 days. A run in progress finishes |
| Resume | The same | Clears the pause at once |
| Subsystem switch | All jobs of a subsystem | See below |
| `Run now` | One job | See [Run now](#run-now) |

- A pause ends by itself at its end time. Nothing is recorded when it does. There is no indefinite pause.
- On a job that belongs to an automation, `Pause` and `Resume` act on the automation.
- None of these actions deletes an automation, a job or a run.
- A resume that finds no pause records nothing.

### Subsystem switch

`Subsystems` on the Jobs page lists every subsystem that owns a job, with introduction `Switching a subsystem off stops every job it owns. Nothing is deleted.`

| Column | Content |
|---|---|
| Subsystem | The name |
| Status | `On` or `Off`, and `Not available in this build` |
| Actions | `View jobs` (the Jobs page filtered by the subsystem), `Switch off` or `Switch on` |

| Action | Effect |
|---|---|
| `Switch off` | No job of the subsystem fires, and `Run now` is refused. A run in progress finishes. The next run of each job is cleared |
| `Switch on` | Every job is scheduled again and runs when next due. Fires missed while it was off are not replayed |

1. Open `Jobs`, then `Subsystems`.
2. Select `Switch off` or `Switch on` for the subsystem.
3. Read the confirmation page. `What changes` lists the effect, and `N jobs affected` lists the first 25 jobs with the total. The page changes nothing.
4. Select `Switch off <name>` or `Switch on <name>`. The list answers `The subsystem is disabled.` or `The subsystem is enabled.`

- Switching to the state a subsystem is already in records nothing. The confirmation page says `The subsystem is already on. Confirming changes nothing.` or `The subsystem is already off. Confirming changes nothing.`
- `activity-log-pruner` and `container-state-recorder` have no switch.

## Run now

`Run now` starts one run outside the schedule from the job page, after a confirmation page. The automation's owner does the same from the automation's page ([Run now](Operations-Automation#run-now)).

![Run job now confirmation for a system task](images/Administration-Jobs-2.png)

1. Open the job page and select `Run now`.
2. Read the confirmation page `Run job now`. It lists the job, subsystem, automation, environment, schedule and state, then `What changes`: the job runs once, now, on its environment, and the schedule is not changed.
3. Select `Run job now`. The run page opens with `The run has started.`
4. A refusal renders `The job was not started`. Causes: [Messages when enabling, running, deleting or adding](Troubleshooting-Automation-Forms#messages-when-enabling-running-deleting-or-adding).

| Item | Behaviour |
|---|---|
| Trigger | `Run now`. `Scheduled for` is empty. The run records the user who asked |
| Schedule | `Next run` does not move |
| While paused | Allowed. The pause stays |
| Binding | The confirmation binds to the job, and its automation, as reviewed. A dry run is not bound |
| Changed since review | Nothing runs: `The job changed since you reviewed it; nothing was run.` |
| Changes that count | Any write to the automation, a pause of the automation included. The job's own pause, failure count and next run do not |
| Counts toward | The run slots and the failure counter |
| Attribution | The run's actions are attributed to the subsystem, the automation and the run. The user's request is recorded separately ([Jobs and scheduler](Reference-Activity-Events-Operations#jobs-and-scheduler)) |
| Authority | The automation's owner's, whoever asks |

## Dry run

`Dry run` on the job page acts at once and opens the run page with `The dry run has started.`

- A subsystem declares whether it supports a dry run. `container-health-checker`, `stack-restarter`, `container-updater`, `webhook-receiver`, `container-log-exporter`, `stack-git-syncer`, `activity-log-exporter` and `backup-syncer` support one ([Dry run](Operations-Automation#dry-run)). The snapshot refresher and `notification-sender` do not; for them the answer is `This job does not support a dry run.`
- A dry run has the trigger `Dry run`. It changes no container, stack or automation, takes no object lock and writes no activity event. A dry run that takes a lock or writes an event fails with reason `dry_run_took_lock` or `dry_run_wrote_event`. A `container-updater` dry run stores the update status it checked for host images; Swarm results are not stored.
- A dry run is allowed on a disabled automation and on a job disabled after failures. It is refused when the subsystem is off or not available, when a run is in progress, when no run slot is free, when the automation's owner already has 2 runs, and when the scheduler is stopping.
- A dry run does not change the failure counter, the backoff or the next run.
- The automation's owner starts one from the automation's page.

## Related settings

| Setting | Effect here |
|---|---|
| `DOCKMIN_SNAPSHOT_INTERVAL_SECONDS` | Interval of the snapshot refresher's job, 15 to 3600 s. A changed value takes effect at the next start ([System tasks](#system-tasks)) |
| `DOCKMIN_ACTIVITY_RETENTION_DAYS` | Activity retention in [Housekeeping](Administration-Jobs-Runs#housekeeping) |
| `DOCKMIN_DEVELOPMENT_CHECKS` | Logs `development_checks_enabled` at warning level at start. It changes nothing about jobs: a run that raised an error logs `job_run_failed` with `exception` whatever the value |

Defaults and ranges: [Storage](Reference-Configuration#storage), [Logging and diagnostics](Reference-Configuration#logging-and-diagnostics).

## Subpages

| Page | Content |
|---|---|
| [Job runs](Administration-Jobs-Runs) | Triggers, outcomes and reasons, time limits, restart and restore behaviour, failures and automatic disable, run history, housekeeping, object locks, suppression, automation rules |
| [Cron and time zones](Administration-Jobs-Cron-and-Time-Zones) | Cron syntax, macros, refused input, time zones, daylight saving time |

## See also

- [Job runs](Administration-Jobs-Runs)
- [Cron and time zones](Administration-Jobs-Cron-and-Time-Zones)
- [Automation](Operations-Automation)
- [Subsystems](Reference-Subsystems)
- [Notifications](Administration-Notifications)
- [Troubleshooting automation](Troubleshooting-Automation#job-failures)
- [Limits](Reference-Limits-Automation-and-Jobs#transfer-jobs)
