`container-log-exporter` copies the log lines each matched container has written since its last export to an object storage target, as one gzip-compressed NDJSON object per container per run. A Swarm service, Swarm stack or `Services with labels` target gets one object per task. Reading a log changes no container.

## What it exports

| Item | Behaviour |
|---|---|
| Who | Administrators only. Step 1 does not offer the type to a standard user |
| Environment | One, chosen in step 1 and fixed |
| Acts on | `Container`, `Stack`, `Swarm service`, `Containers with labels`, `Services with labels`, `Every container in the environment`, or name patterns of containers, stacks or Swarm services ([Targets](Operations-Automation-Targets#targets), [Name patterns](Operations-Automation-Targets#name-patterns)). `Swarm service` and `Services with labels` need a Swarm manager environment |
| Settings | `Object storage target` (required, [Object storage](Administration-Object-Storage)), then the common settings ([Fields](Operations-Automation#fields)). The format is always NDJSON |
| Schedule | `Fixed interval` of 900 s or more, or `Cron expression`. Time limit 30 minutes |
| Containers matched | Running and stopped. Swarm task containers on the host and containers Compose manages are exported like any other |
| Service target | 1 to 20 service names, matched exactly. A service the owner cannot read fails with `permission_denied` |
| Stack target | 1 to 20 stacks stored in dockmin, Compose or Swarm; one automation may name both. A name that is not stored, or that the owner cannot see, is not found |
| Services with labels target | 1 to 8 label terms. Every service whose own labels carry all of them is matched, including stacks dockmin does not manage. A run with no match succeeds with `matched` `0` |
| Owner | Checked at every run and again for each container before its log is read. A run whose owner is no longer an administrator fails with `owner_access_lost` |
| Leave-alone window | A container a user acted on inside `suppression_seconds` is skipped and counted `suppressed`. Its lines are exported by a later run |
| Storage location | Container logs go to the target's activity log folder under `container-logs/`; service logs under `service-logs/` ([Object storage](Administration-Object-Storage#container-logs)) |

- A Compose stack target exports its containers. A Swarm stack target exports each service whose `com.docker.stack.namespace` label equals the name, ignoring case.
- A service whose labels were cut when read is skipped by a `Services with labels` target.
- A Swarm stack target outside a Swarm manager is refused on save: `This environment is not a Swarm manager.` A stored one fails the run with `target_missing`.

## Label convention

| Item | Value |
|---|---|
| Label | `dockmin.export-logs=true` |
| Use | Set the label on the containers to export. Create the automation with `Containers with labels` and the term `dockmin.export-logs=true` |
| Meaning to dockmin | None. No automation exports a container because it carries the label unless a labels target names it |

## Caps

| Cap | Value |
|---|---|
| Containers examined per run | 50, never-exported first, then least recently examined |
| Services examined per run | 20, never-exported first, then least recently examined. Counted over every service, Swarm stack and `Services with labels` target of the automation together |
| Objects stored per service run | 100, across the services |
| Lines per container per run | 100,000. For a service: per read |
| NDJSON per container per run | 32 MiB, before compression. For a service: per read |
| Read time per container | 120 s. For a service: per read |
| Start budget | No container begins once 20 minutes of the run have passed |
| Beyond a cap or the budget | Counted `deferred` or left in the log for the next run. The run detail reports `more_pending` `true` |

## Cursor

The cursor makes each line exported once.

| Item | Behaviour |
|---|---|
| Kept per | Automation, environment and container id |
| Read | From the cursor's timestamp. A line is neither repeated nor dropped when several lines share a timestamp |
| Moves | After the object is stored, forward only |
| Failed upload | The cursor stays. The next run reads the same lines and writes the same key |
| New container | Starts at the container's creation time |
| Recreated container | A new container id, so a new cursor at its creation time |
| Line without a timestamp | Exported with `time` `null`. It does not move the cursor. Such lines are stored only together with a timestamped line; a run whose new lines have none stores nothing (`no_timestamps`) |
| Removed with | The automation. A new automation starts with no cursors |
| Pruned | When the container is no longer on the host and was last examined before the oldest run still kept for the automation (500 runs) |

A service target keeps its cursors per automation, environment, service and task:

| Item | Behaviour |
|---|---|
| New task | Starts at the task's creation time |
| Moves | After the task's object is stored, forward only |
| Removed | When the task is no longer listed, when the service is gone from the Swarm, and with the automation |

## Swarm services

| Item | Behaviour |
|---|---|
| Objects | One per task with new lines, per run. The service's log is read once and the lines are split by the task id Docker names on each line |
| Lines naming no task | Stored under the folder `no-task` |
| Lines of a task that is not listed | Dropped and counted `unlisted_task` |
| Ended tasks | A task in the state `complete`, `failed`, `shutdown`, `rejected`, `orphaned` or `remove` is read from its own log. Once read to its end it is marked finished and no longer read |
| Live tasks | Share one read of the service's log |
| Environment | A stored environment whose type is not Swarm fails the run with `target_missing`, counted toward the failure threshold. A host that answers as a node that is not a usable manager gives `skipped`, `environment_unreachable`, `kind` `not_swarm_manager` |
| Activity rows | As for containers, with target type `service` |

- Lines of one task that reach the Engine out of timestamp order across its two streams after a cap are not exported.
- A task far behind the others makes each run read the other tasks' lines again from its position; the 120 s read cap bounds it.

## Object key

Container logs:

```text
<prefix>/container-logs/rule-<rule-id>-<rule-created-utc>/<environment-id>/<container-name>-<container-id-12>/<yyyy>/<mm>/<dd>/<first-line-ns-20-digits>.ndjson.gz
```

Service logs, one folder per task:

```text
<prefix>/service-logs/rule-<rule-id>-<rule-created-utc>/<environment-id>/<service-name>-<service-id-12>/<task-id-or-no-task>/<yyyy>/<mm>/<dd>/<first-line-ns-20-digits>.ndjson.gz
```

| Part | Value |
|---|---|
| Prefix | The target's activity log folder, without a trailing slash ([Object storage](Administration-Object-Storage)) |
| Rule folder | `rule-<id>-<created>`: the automation's id and creation time as `YYYYMMDDTHHMMSS` in UTC. A later automation that reuses the id writes elsewhere |
| Container folder | The container's name, with characters outside letters, digits, `.`, `_` and `-` replaced by `_`, a hyphen, and the first 12 characters of its id. For a service: the same with the service's name and id |
| Task folder | Service keys only. The 25-character task id, or `no-task` |
| Date folders | The UTC date of the first line in the object |
| File name | The first line's timestamp in nanoseconds since the Unix epoch, zero-padded to 20 digits, and `.ndjson.gz`. An object that continues from lines already exported at that same nanosecond has `-<count>` before the suffix, such as `...-2.ndjson.gz` |

- A retried upload overwrites the same object.
- Content type `application/gzip`; gzip header time 0.
- Record format: [Log format](Reference-Log-Format#container-log-record).

## Failures

| Case | Result |
|---|---|
| Storage upload fails with `unreachable` or a status of 500 or above | Repeated once after 2 s |
| Storage failure that remains | The run stops: `failure`, or `partial` when an object was stored earlier. One failure row. `more_pending` `true` |
| Target missing, secret unreadable, prefix not a valid key | The run stops before reading: `target_missing`, `credential_unreadable`, `prefix_invalid` |
| A container's, service's or task's log cannot be read | That container or service fails with `logs_unavailable`. One failure row. The run goes on |
| The log driver is `none`, or the Engine reports that reading logs is not implemented | Not a failure. Counted `logs_not_readable` |
| Read reaches 120 s with nothing to store | Counted `timed_out`. `more_pending` `true` |
| The owner may not read a named container | That container fails with `permission_denied`. Under a labels or environment target it is counted `not_permitted` |
| Object path not a valid key | That container fails with `key_invalid` |
| The run ends before anything is examined: no named target found, a stored environment that is not Swarm for a service, labels or Swarm stack target, or a failure that needs a person | `failure` with that reason. One failure row for the target. Not written by a dry run |

- A failure is recorded as the activity event `container_log_exported`, result `failure`, actor `container-log-exporter`, with the automation and run. A successful export writes no event. No row holds log text.
- After 5 failed runs in a row the job is disabled ([Jobs](Administration-Jobs)).
- Messages and fixes: [Troubleshooting](Troubleshooting-Automation#job-failures).

## Run detail

Run detail holds counts. In a dry run it also holds container names. Keys appear when above zero, except `target_id`, `lines`, `more_pending` and the keys marked `Present even at zero`.

| Key | Content |
|---|---|
| `target_id` | The object storage target |
| `exported` | Containers whose lines were stored in the run. In a service run, the objects stored: one for each task |
| `lines` | Lines stored |
| `more_pending` | `true` when containers or lines remain for the next run |
| `failed` | Containers that failed |
| `not_permitted` | Containers the owner may not read |
| `suppressed` | Containers a user acted on inside the leave-alone window. They are read by the next run |
| `deferred` | Containers, services or tasks left for the next run |
| `up_to_date` | Containers with no new lines |
| `gone` | Containers removed before they were read |
| `unaddressable` | Containers whose id could not be used |
| `no_timestamps` | Containers whose new lines carried no timestamp |
| `timed_out` | Containers whose read reached its time limit before a timestamped line |
| `logs_not_readable` | Containers whose log cannot be read back |
| `targets`, `target_outcomes`, `not_found`, `not_found_names` | How each name fared ([Names](Operations-Automation-Targets#names)) |
| `services`, `tasks`, `unlisted_task` | Service runs only: services read, tasks listed for them, lines dropped because their task was not listed. Present even at zero |
| `matched` | `Services with labels` runs only: services the terms matched, before the 20-service cap. Present even at zero |

## Dry run

A dry run reads no log, opens no connection to the target, moves no cursor and writes no activity event. It lists the containers a run would examine, in order.

| Key | Content |
|---|---|
| `target_id`, `more_pending` | As for a run |
| `would_export_count`, `would_export` | The containers, by name. For a service target, the tasks as `<service name>/<first 12 characters of the task id>` or `<service name>/no-task` |
| `with_cursor`, `without_cursor` | Containers or tasks that would continue from a cursor, and those that would start at their creation |
| `next_object_path` | The folder, with a trailing slash, that holds the first object. Absent when nothing would be examined |
| `services`, `tasks` | Service targets: the services and the tasks that would be read |
| `matched` | `Services with labels` only: the services the terms matched, before the cap |

## See also

- [Automation](Operations-Automation)
- [Targets](Operations-Automation-Targets)
- [Object storage](Administration-Object-Storage)
- [Log format](Reference-Log-Format)
- [Subsystems](Reference-Subsystems)
