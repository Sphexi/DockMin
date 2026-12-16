Activity rows `container-state-recorder` writes for what happens to containers on a host without dockmin asking for it, and the health check result rows carry. Conventions and common detail keys: [Activity events](Reference-Activity-Events).

## Host-side container changes

Rows written by `container-state-recorder` from an environment's Engine events stream, with category `automation`, actor type `subsystem`, no automation and no run. Target type `container`, target id the container's full 64-character id, result `success`. Nothing is recorded for an environment that is not watched, or in mode `health` of `DOCKMIN_ENGINE_EVENTS` ([Engine events](Reference-Limits-Environments#engine-events)).

| Action | Written when |
|---|---|
| `container_exited` | A container exits with a non-zero code, or is killed for lack of memory, and nothing asked it to stop |
| `container_unhealthy` | A container's health check turns `unhealthy` |
| `container_health_recovered` | A container this process recorded as `container_unhealthy` reports `healthy` |

| Detail key | On | Content |
|---|---|---|
| `name` | All | The container name, cut to 256 characters |
| `reference` | All | The image reference the Engine reports, cut to 512 characters |
| `exit_code` | `container_exited` | Integer 1 to 255. Left out when the Engine reports no code, a code above 255, or one that is not a number of at most three digits |
| `oom_killed` | `container_exited` | `true`, only when the Engine reported an out-of-memory kill within 60 s before the exit |
| `engine_time_nano` | All | The Engine's time of the event in nanoseconds. Left out when the event carries none |
| [Health evidence](#health-evidence) | `container_unhealthy` | The failed check, or `health_unavailable` |
| `ran_seconds` | `container_exited` | How long the container had run. Left out when it was already started again |
| `restart_count` | `container_exited` | How often Docker's restart policy has restarted the container |
| `start_error` | `container_exited` | Docker's own error from starting the container: redacted, one line, cut to 300 characters. Only when Docker recorded one |
| `health_unavailable` | `container_exited` | Why the container could not be read. The three keys above are then absent |
| `unhealthy_seconds` | `container_health_recovered` | How long the container was unhealthy |
| `recovered_by` | `container_health_recovered` | `restart` when the container stopped and started in between, otherwise `itself`. Absent when dockmin missed events in between |
| `restarted_by` | `container_health_recovered` | The automation that restarted it, when a recorded restart by one followed the unhealthy turn |
| `cause_event_id` | `container_health_recovered` | The event of that restart, else of the unhealthy turn. Left out when the turn has no row |
| `suppressed` | All | Events of the same container and action held back by the [recording limit](#recording-limit) since the previous row. Present only when above zero |

## Health evidence

What Docker held about the failed health check when the row was written. On `container_unhealthy`, and on the rows automations write about an unhealthy container.

| Detail key | Content |
|---|---|
| `health_exit_code` | The exit code of the newest failed check. `-1` when the Engine ended the check for running too long |
| `health_output` | What the check printed: secrets redacted, control characters removed, the last 512 characters |
| `health_checked_at` | When the check ended, UTC |
| `health_duration_ms` | How long the check ran, in milliseconds |
| `failing_streak` | Failed checks in a row |
| `health_command` | `container_unhealthy` only: the check's command, secrets redacted, cut to 512 characters |
| `health_unavailable` | Why there is no result. The exit code, the output and the times are then absent |

| `health_unavailable` | Cause |
|---|---|
| `no_result` | Docker holds no failed check |
| `unreachable` | The host did not answer |
| `timeout` | The host did not answer within 3 seconds |
| `too_large` | The container's description exceeds the read limit |
| `removed` | The container no longer exists |
| `replaced` | The host answered with another container |
| `read_failed` | The host refused the read, or the read failed in an unexpected way |

Docker keeps the newest five check results. On rows of the health checker and the container updater only `no_result` occurs.

## What is recorded

| Case | Recorded |
|---|---|
| A stop, restart, kill or forced removal through the Engine API, from dockmin, the Docker CLI or Swarm | No. The Engine sends `kill` before the exit, and a `kill` in the last 15 minutes marks the exit as requested |
| A process exit or an out-of-memory kill with no `kill` before it | `container_exited`, when the exit code is above `0`, or when no usable code is reported and an out-of-memory kill came first |
| An exit with code `0`, including one after an out-of-memory event | No |
| `health_status: unhealthy` | `container_unhealthy` |
| `health_status: healthy` for a container recorded unhealthy in this process | `container_health_recovered` |
| `health_status: healthy` for any other container, including every start | No |
| A recorded `container_exited`, or a `destroy` | Clears the container's unhealthy record, so no recovery follows |

## Recording limit

| Item | Behaviour |
|---|---|
| Window | One row for each container and action in 10 minutes. A Swarm task container counts under its service when the environment lists that service |
| Inside the window | The event writes no row and adds one to `suppressed`, which the next row after the window carries |
| Rate | At most 30 rows per environment per minute, and 64 waiting to be written |
| Over the rate or queue | The row is not written. `host_change_recording_capped` is logged with the count, at most once a minute |
| A crash-looping container | At most six rows an hour for each action |
| Suppressed or dropped unhealthy row | The container still counts as unhealthy, so its recovery is recorded |

## Limits of recording

- The unhealthy record is held in memory: 4,096 containers, oldest dropped first. A recovery across a dockmin restart, or for a dropped container, is not recorded.
- On connecting, the stream replays the last 60 s. Rows recorded in the last 180 s are not written again, but a replay overlapping a restart can add one row or count an event twice in `suppressed`.
- A `kill` with a signal that does not stop the container, followed by a crash within 15 minutes, is read as requested and not recorded.
- A `kill` older than the replay window when dockmin connects is not seen.
- Recording continues while automation is held after a restore.
- A row is notified as the types `container_exited`, `container_unhealthy` and `container_health_recovered` ([Event types](Administration-Notifications-Event-Types#limited-event-types)).

## See also

- [Activity events](Reference-Activity-Events)
- [Operations events](Reference-Activity-Events-Operations)
- [Why a container turned unhealthy, restarted or exited](Troubleshooting-Containers#why-a-container-turned-unhealthy-restarted-or-exited)
- [Engine events](Reference-Limits-Environments#engine-events)
