A subsystem name is the actor recorded against an automated action. Subsystems run as scheduled jobs ([Jobs](Administration-Jobs)), except `activity-log-pruner`, which runs inside the scheduler's housekeeping pass, and `container-state-recorder`, which runs from each environment's Engine events stream ([Host-side container changes](Reference-Activity-Events-Host-Changes#host-side-container-changes)). Rules for every subsystem that takes rules are managed on the Automation pages ([Automation](Operations-Automation)).

## Name format

- Lowercase kebab-case, ASCII only.
- `<object>-<agent-noun>`, with the object spelled out.
- No version, environment or deployment detail.
- One name per subsystem, however many jobs it registers.
- A name is a stable identifier: activity rows keep the name they were written with.

## Attribution

- Every action a subsystem takes is recorded with the subsystem as actor, the rule where the subsystem takes rules, and the run.
- The scheduler is never recorded as an actor.
- Events carry the rule's id and name in their detail, which stay after the rule is deleted.
- Events and the job tables: [Jobs](Administration-Jobs).

## Properties

Each subsystem declares how its jobs behave. Administrators see them on the job page.

| Property | Default | Snapshot refresher | `container-health-checker` | `stack-restarter` | `container-updater` | `activity-log-exporter` | `backup-syncer` | `container-log-exporter` | `notification-sender` | `webhook-receiver` | `stack-git-syncer` |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Rules | Takes rules | None; one job of its own | Takes rules | Takes rules | Takes rules | Takes rules; administrators only | Takes rules; administrators only | Takes rules; administrators only | None; one job of its own | Takes rules | Takes rules |
| Schedule kinds | Interval, cron | Interval | Interval | Interval, cron | Interval, cron | Interval, cron | Interval, cron | Interval, cron | Interval | Webhook: no schedule, runs when called | Interval, cron |
| Minimum interval | 60 s | 15 s | 60 s | 3600 s (interval only; cron is not checked) | 900 s (interval only; cron is not checked) | 3600 s (interval only; cron is not checked) | 3600 s (interval only; cron is not checked) | 900 s (interval only; cron is not checked) | 15 s | Not used | 300 s (interval only; cron is not checked) |
| Overrun policy | `skip` | `skip` | `skip` | `skip` | `skip` | `skip` | `skip` | `skip` | `skip` | `skip` | `skip` |
| Overrun policies allowed | `skip`, `queue` | `skip` | `skip` | `skip` | `skip` | `skip` | `skip` | `skip` | `skip` | `skip` | `skip` |
| `cancel_previous` allowed | No; only where runs are safe to cancel | No | No | No | No | No | No | No | No | No | No |
| Missed runs | Skipped | One catch-up run | Skipped | Skipped | Skipped | Skipped | One catch-up run | Skipped | One catch-up run | Not used | Skipped |
| Time limit of a run | 30 minutes | 10 minutes | 30 minutes | 30 minutes | 60 minutes | 30 minutes | 180 minutes | 30 minutes | 15 minutes | 60 minutes | 30 minutes |
| Object lock wait | 10 s | Not used | 10 s | 60 s | 60 s | Not used | Not used | Not used | Not used | 60 s | 60 s |
| Suppression window | 5 minutes | Not used | 5 minutes | 5 minutes | 5 minutes | Not used | Not used | 5 minutes | Not used | 0; `suppression_seconds` sets one | 5 minutes |
| Failures before a job is disabled | 5 | Never | 5 | 5 | 5 | 5 | 5 | 5 | Never | 5 | 5 |
| Event policy | `per_action` | `none` | `per_action` | `per_action` | `per_action` | `failures_only` | `per_action` | `failures_only` | `none` | `per_action` | `per_action` |
| Dry run | Not supported | Not supported | Supported | Supported | Supported | Supported | Supported | Supported | Not supported | Supported | Supported |
| Needs an environment | No | No | Yes | Yes | Yes | No | No | Yes | No | Yes | Yes |
| Target kinds | None | None | Container, Compose stack, labels, environment, container pattern, Compose stack pattern | Container, Compose stack, and the three name patterns | Container, Compose stack, Swarm stack, Swarm service, labels, and the three name patterns | None | None | Container, Compose stack, Swarm stack, Swarm service, labels, Swarm service labels, environment, and the three name patterns | None | Container, Compose stack, Swarm stack, Swarm service | Compose stack, Compose stack pattern |

- The three name patterns are a container pattern, a Compose stack pattern and a Swarm service pattern ([Name patterns](Operations-Automation-Targets#name-patterns)). `webhook-receiver` takes no pattern.
- A subsystem with no implementation in this build is listed `Not available`. Its jobs are kept and do not run.
- A subsystem is switched on or off for all its jobs from the Jobs page ([Jobs](Administration-Jobs)). `activity-log-pruner` and `container-state-recorder` have no switch.
- Event policies: [Jobs](Administration-Jobs).

## Rules

- A rule is created disabled and runs only after it is enabled.
- A rule's runs act with its owner's authority. The owner is checked at every run, and again for each object before it is acted on. A run whose owner lost access fails with `owner_access_lost` and writes nothing to the host.
- A manual run and a dry run act with the owner's authority too, whoever starts them. The rule's owner or an administrator may start them ([Automation](Operations-Automation)).
- Limits: 50 rules per owner, 2 concurrent runs per owner ([Limits](Reference-Limits-Automation-and-Jobs#transfer-jobs)).
- Other rule fields: [Jobs](Administration-Jobs). Pages, targets and settings: [Automation](Operations-Automation).

## Registered subsystems

| Name | Responsibility |
|---|---|
| `container-updater` | Detects newer images, pulls with the bound credential set, recreates containers, redeploys stacks, updates Swarm services and renews their stored registry credentials |
| `container-health-checker` | Watches Docker health status and restarts containers reporting unhealthy |
| `stack-restarter` | Scheduled periodic restarts of containers and Compose stacks, and force updates of Swarm services and Swarm stacks |
| `backup-syncer` | Makes a backup archive on a schedule, uploads it to the rule's S3-compatible bucket and applies the target's remote retention |
| `activity-log-exporter` | Copies the activity log to the configured bucket as gzip-compressed CSV or NDJSON |
| `container-log-exporter` | Copies the new log lines of matched containers, or of the tasks of matched Swarm services, to the configured bucket as gzip-compressed NDJSON |
| `notification-sender` | Delivers queued notifications to the configured channels. One job of its own; takes no rules |
| `webhook-receiver` | Runs a webhook automation when its URL is called: updates or redeploys the named containers, stacks or services, or syncs named Git-backed Compose stacks ([Webhooks](Operations-Webhooks)) |
| `stack-git-syncer` | Pulls the Compose file and companion files of matched Git-backed Compose stacks from their repository and redeploys a stack whose ref has moved |
| `activity-log-pruner` | Removes activity events past the retention age. Not scheduled: no job, rule or switch |
| `container-state-recorder` | Records containers that exit unexpectedly, turn unhealthy or recover, from each environment's Engine events. Not scheduled: no job, rule or switch |
| `environment-snapshot-refresher` | Refreshes the cached per-environment counts and status that the multi-host list view reads |

Job, targets, settings, schedule, per-run caps, activity rows and where to see each subsystem:

- [Automation subsystems](Reference-Subsystems-Automation): `container-updater`, `webhook-receiver`, `container-health-checker`, `stack-restarter`, `stack-git-syncer`.
- [Exporters and housekeeping subsystems](Reference-Subsystems-Exports-and-Housekeeping): `activity-log-exporter`, `container-log-exporter`, `backup-syncer`, `notification-sender`, `environment-snapshot-refresher`, `activity-log-pruner`.

## Adding a subsystem

| Change | Location |
|---|---|
| Registry entry, with whether its actions carry a rule | `SUBSYSTEMS` in [app/services/activity.py](https://github.com/Sphexi/DockMin/blob/main/app/services/activity.py) |
| A name that owns no job | `UNSCHEDULED_SUBSYSTEMS` in [app/services/activity.py](https://github.com/Sphexi/DockMin/blob/main/app/services/activity.py) |
| Row in the Registered subsystems table | This page |
| Migration widening the subsystem name checks of `automation_rule` (a subsystem that takes rules) and `scheduled_job` (one that owns a job). `activity_event` accepts any lowercase kebab-case name of two words or more, up to 64 characters | [app/db/migrations/](https://github.com/Sphexi/DockMin/blob/main/app/db/migrations) |
| Implementation declaring the properties above; one that takes rules also implements its target authorisation | [app/subsystems/](https://github.com/Sphexi/DockMin/blob/main/app/subsystems) |

## See also

- [Jobs](Administration-Jobs)
- [Automation](Operations-Automation)
- [Activity event catalogue](Reference-Activity-Events)
- [Limits](Reference-Limits)
