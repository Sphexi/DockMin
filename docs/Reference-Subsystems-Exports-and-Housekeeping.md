The subsystems that copy data to a bucket or keep the instance running: `activity-log-exporter`, `container-log-exporter`, `backup-syncer`, `notification-sender`, `environment-snapshot-refresher` and `activity-log-pruner`. Shared properties are on [Subsystems](Reference-Subsystems#properties).

## `activity-log-exporter`

| Item | Value |
|---|---|
| Job | One per rule. Rules are administrators only and take no environment or target selector |
| Targets | None |
| Settings | `object_storage_target_id`; `format`, `csv` (default) or `ndjson` |
| Schedule | Interval of 3600 s or more, or cron. Overrun policy `skip` only |
| Per run | At most 50 objects of up to 20,000 events or 32 MiB of CSV or NDJSON; none begins after 20 minutes of the run |
| Activity rows | `activity_log_exported`, on failure only, with the rule and the run |
| Retention | The lowest cursor of all its rules holds events back from retention ([Activity](Administration-Activity-Retention-and-Export)) |
| Configuration pages | `Automation`, `New automation` for the automations ([Automation](Operations-Automation)); `Object storage` for the targets ([Object storage](Administration-Object-Storage)) |
| Where to see it | `Jobs` under the subsystem name, and `Automation` for an existing rule |

- Work: copies activity events past the rule's cursor to the object storage target as gzip-compressed CSV or NDJSON, then moves the cursor. It deletes nothing ([Activity](Administration-Activity-Retention-and-Export)).

## `container-log-exporter`

| Item | Value |
|---|---|
| Job | One per rule. Rules are administrators only, and each has an environment and a target |
| Label convention | `dockmin.export-logs=true`. A labels target naming it selects the containers that carry it. dockmin reads no label by itself |
| Settings | `object_storage_target_id`. The format is always NDJSON ([Containers](Usage-Containers)) |
| Schedule | Interval of 900 s or more, or cron. Overrun policy `skip` only. A missed run is not made up |
| Order | Containers with no cursor first, then the container examined least recently, then by name |
| Time limit of a run | 30 minutes. The run is safe to cancel: the cursor moves only after an object is stored |
| Activity rows | `container_log_exported`, on failure only, with the rule and the run |
| Who | The owner must be an administrator at every run, else `owner_access_lost`. Standard users cannot create the rule |
| Configuration pages | `Automation`, `New automation`; `Object storage` ([Object storage](Administration-Object-Storage)) |
| Where to see it | `Automation` for an existing rule, `Jobs` under the subsystem name |

- Work: copies the log lines each matched container has written since the rule's cursor to the object storage target, as one gzip-compressed NDJSON object per container per run, or per task of a Swarm service. It reads the Engine's log and changes nothing on the host ([Log exporter](Operations-Automation-Log-Exporter)).
- Targets: a container, a Compose stack, containers with labels, every container in the environment, a Swarm stack, a Swarm service, or Swarm services with labels ([Swarm services](Operations-Automation-Log-Exporter#swarm-services)). Stopped containers and Swarm task containers on the host are matched like any other by the first four.
- Per run: at most 50 containers examined. For each, at most 100,000 lines or 32 MiB of NDJSON before compression, read for at most 120 s. No container begins after 20 minutes of the run. A service target has its own limits ([Swarm services](Operations-Automation-Log-Exporter#swarm-services)).
- Left for the next run: containers past 50 or past the start budget (`deferred`), and lines past a container's limits. The run reports `more_pending` `true`.

## `backup-syncer`

| Item | Value |
|---|---|
| Job | One per rule. Administrators only; no environment or target selector |
| Targets | None |
| Settings | `object_storage_target_id` |
| Schedule | Interval of at least 3600 s, or cron. Overrun policy: `skip` only |
| Missed runs | One catch-up run at start |
| Time limit of a run | 180 minutes |
| Also writes | A backup record for each stored or failed archive ([Backups](Administration-Backups)) |
| Run detail | `target_id`, `object_path`, `size_bytes`, `retention_deleted`, `retention_kept`, `retention_skipped` |
| Where to see it | `Backups`, `Automation`, and `Jobs` under the subsystem name |

- Work: produces a backup archive, uploads it to the object storage target, and deletes older archives beyond the target's retention count ([Backups](Administration-Backups)).
- Activity rows: `backup_uploaded` for each stored archive and each failure; `backup_remote_pruned` for a retention pass that deleted or failed, with the rule and the run.

## `notification-sender`

| Item | Value |
|---|---|
| Job | One, always present. Created at first start; no rule |
| Work | Sends the queued notifications of each channel as one message and retries failures ([Notifications](Administration-Notifications)) |
| Schedule | Interval of 60 s, on the grid: it fires when Unix time is a whole multiple of 60 s. Overrun policy `skip` only |
| Missed runs | A catch-up run at start |
| Per run, retries | [Notifications](Administration-Notifications#delivery) |
| Time limit of a run | 15 minutes |
| Run detail | `delivered`, `retried` and `failed`: messages in the run |
| Run record | A successful scheduled run leaves no run row ([Jobs](Administration-Jobs)). A manual or catch-up run is recorded |
| Switch | A paused job or a subsystem switched off sends nothing. Queued events stay queued |
| Configuration pages | `Notifications` ([Notifications](Administration-Notifications)). Administrators only |
| Where to see it | `Notifications` for each channel's last success and last error, and `Jobs` under the subsystem name |

- Activity rows: `notification_delivery_failed`, for each message that failed its third attempt. Actor `notification-sender`; the run when the run is recorded; no automation.
- Early runs:
  - A queued notification brings the next run forward to the time it was queued.
  - A job that is disabled, paused or backing off, and a subsystem that is switched off, are not moved: the job has no next run then, and the queued notifications wait.
  - Requests made meanwhile are folded into one more pass.

## `environment-snapshot-refresher`

| Item | Value |
|---|---|
| Job | One, always present; created at first start; takes no rule |
| Work | Refreshes the status and object counts of every environment |
| Schedule | Interval of `DOCKMIN_SNAPSHOT_INTERVAL_SECONDS`, 15 to 3600 s, default 60 s ([Configuration](Reference-Configuration#storage)) |
| Overrun | A refresh pass still running when the next is due makes a `skipped` run, reason `overrun` |
| Missed runs | One catch-up run at start after a stop that left the next run more than 60 s past |
| Failures | Recorded as `failure` runs. The job is never disabled and never backed off |
| Where to see it | `Jobs`, under the subsystem name ([Environments](Usage-Environments-Status)) |

- Activity rows:
  - `environment_unreachable` when an environment's status moves from `reachable` to `unreachable`, and `environment_reachable` when it moves back.
  - Result `success`, category `automation`, target `environment`, no automation, no run.
  - Detail: `previous_status`, and `failed_stage` when there is one.
  - No row for a first observation or any other change. Each status change is also a log line named `environment_status_changed`.
- A refresh requested on demand (`Refresh counts`, after an environment is created, after a connection change) is not a run.
- While the job is paused, or the subsystem is off, snapshots age and are marked `Stale` ([Snapshot cache](Usage-Environments-Status#snapshot-cache)). Refreshes requested on demand still work.

## `activity-log-pruner`

| Item | Value |
|---|---|
| Job | None. No rule, no schedule, no switch, no handler |
| Work | Removes activity events older than `DOCKMIN_ACTIVITY_RETENTION_DAYS`, except those automation reads back and those an exporter has not copied ([Activity](Administration-Activity-Retention-and-Export)) |
| Runs | Inside the scheduler's hourly housekeeping pass, only when the setting is present ([Jobs](Administration-Jobs)) |
| Activity rows | `activity_log_pruned`, one per batch that removes events. Category `automation`, no rule, no run, no environment |
| Not shown | The Jobs page and the subsystem switches do not list it. It is listed in the activity filter |
| Pruned | Its own rows are never removed by retention |

## See also

- [Subsystems](Reference-Subsystems)
- [Automation subsystems](Reference-Subsystems-Automation)
- [Object storage](Administration-Object-Storage)
- [Backups](Administration-Backups)
