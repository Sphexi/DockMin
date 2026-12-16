Retention removes activity events older than an age. `activity-log-exporter` copies events to an S3-compatible bucket and deletes nothing. The log itself is described on [Activity](Administration-Activity).

Removal cannot be undone; each batch is recorded as an `activity_log_pruned` event ([Activity events](Reference-Activity-Events-Administration)).

## Set retention

Retention is off by default.

| Item | Value |
|---|---|
| Setting | `DOCKMIN_ACTIVITY_RETENTION_DAYS`, an integer from `7` to `3650`. Unset or empty keeps every event ([Configuration](Reference-Configuration#storage)) |
| Cutoff | The current time minus the configured days |
| Cadence | At start, then once an hour, inside the scheduler's housekeeping pass ([Jobs](Administration-Jobs)) |
| Actor of the removal | `activity-log-pruner` ([Subsystems](Reference-Subsystems#registered-subsystems)). It has no automation, no job and no switch |
| Row cap | None. Retention is by age only |
| A changed value | Takes effect at the next start |

1. Set the variable in `.env`:

   ```bash
   DOCKMIN_ACTIVITY_RETENTION_DAYS=<days>
   ```

2. Recreate the container so it reads the new value:

   ```bash
   docker compose up -d
   ```

3. Open `Activity`. The line above the filters reads `Events older than <days> days are removed hourly.`
4. After the next top of the hour, filter the log by `Subsystem` `activity-log-pruner`. An `activity_log_pruned` row appears when events were removed.
5. When no row appears and old events remain, check [Rows kept beyond the cutoff](#rows-kept-beyond-the-cutoff), [Export hold](#export-hold), [A retention pass](#a-retention-pass) and [Clock jumps](#clock-jumps), then [Troubleshooting](Troubleshooting).

An event is removed only when all of these hold:

- It is older than the cutoff.
- It is not kept for automation ([Rows kept beyond the cutoff](#rows-kept-beyond-the-cutoff)).
- An exporter does not still hold it ([Export hold](#export-hold)).
- It was not written by `activity-log-pruner`.

## Rows kept beyond the cutoff

| Kept | Rows | Read by |
|---|---|---|
| Anchors | For each automation that still exists, the newest event by time and id of each subsystem action on each target in each environment | `container-health-checker` budget hold (`container_restart_budget_exhausted`) and automatic release (`container_restart_budget_released`), `stack-restarter` carried `unstarted`, and the Swarm credential refresh due time. The holds of `container-updater` and `webhook-receiver` are stored apart and do not need these rows |
| Release evidence | For each anchor older than the cutoff, the `user_action` events in the same environment at or after the anchor's time, on the same target or, for a `stack` anchor, on any `service` target. A stack name is compared ignoring case | The health checker's holds and the [holds of an updating automation](Operations-Automation-Container-Updater-Holds-and-Cleanup#releasing-a-hold): a later user action on the target, or on a member service of a Swarm stack, releases them |
| Age floor | Every event younger than the cutoff. The minimum of 7 days exceeds every window an automation counts over | `container-health-checker` budget window (up to 24 hours), the Swarm refresh interval (6 hours), suppression after a user acts (up to 1 hour), the required-event check of a run |

- An anchor goes when its automation is deleted. The event is then removed by age. A Swarm refresh that depended on it becomes due early and sends an update that replaces no task.
- An anchor lapses when the log proves that its target is gone ([Lapsed anchors](#lapsed-anchors)). The event is then removed by age.
- Anchors grow with live automations, their targets and their actions.
- A `stack` anchor older than the cutoff keeps every later user action on a `service` target in its environment while the anchor stands.
- A pass reads every event written under an automation once, to find the anchors.
- A pass that finds more than 50,000 anchors removes nothing, logs `retention_anchor_limit` and records one `activity_log_pruned` failure with reason `anchor_limit`. Later passes log only, until a pass removes events again.

## Lapsed anchors

| Target | Proof that it is gone |
|---|---|
| Container | A later successful `container_removed`, or a successful `container_recreated` with `old_removed` `true` |
| Service | A later successful `service_removed` |
| Stack | A later successful `stack_removed` that is the newest event on the stack's name, ignoring case |
| Any of the three | Its environment was deleted from dockmin |

- Retention reads no host. An anchor stays when its target was removed outside dockmin, was replaced by a stack deploy, or was a service of a removed stack.
- An unreachable environment lapses nothing.

## Export hold

| Item | Behaviour |
|---|---|
| Watermark | The lowest `last_event_id` over every `activity-log-exporter` automation, enabled or not, paused or not, disabled by failures or not. An automation that has exported nothing counts as 0 |
| No exporter automation | No hold |
| Held | An event with an id above the watermark is not removed, whatever its age |
| Release | Deleting the exporter automation. Disabling it does not release the hold |
| Page | When retention is on and the first unexported event by id is older than the cutoff, the log page shows the held notice and the number of automations |
| Log | `retention_held_by_export` once per pass |

## A retention pass

| Item | Value |
|---|---|
| Batches | At most 20 per pass |
| Per batch | Reads at most 10,000 candidate events, oldest first, removes at most 2,000. One transaction deletes the rows and writes the pruning row |
| Candidates | Events older than the cutoff, at or below the export watermark, not written by `activity-log-pruner` |
| Stops | After 20 batches; when no candidate remains; when a batch removes nothing and the export hold blocks the oldest remaining event; when a batch makes no progress |
| Largest removal | 40,000 events a pass |
| Kept events | Every pass scans from the oldest candidate. When the oldest 200,000 candidates are all kept, a pass removes nothing and logs `retention_scan_exhausted` |

- The pass runs inside the scheduler's loop. No job is claimed until it ends.
- A failing pass logs `retention_failed` and writes no row. The next hour retries.
- The delete repeats the age, watermark and actor conditions, and fails the batch if the number of rows removed differs from the number selected.

## Clock jumps

| Condition | Result |
|---|---|
| First pass after a start | Any cutoff is accepted |
| Later pass whose cutoff is more than 2 hours past the last accepted cutoff | Removes nothing and logs `retention_clock_jump` with `accepted_cutoff`, `cutoff` and `limit_seconds`. Every later pass in the process does the same until dockmin restarts |
| Cutoff earlier than the last accepted one | Accepted |

## Export to a bucket

`activity-log-exporter` copies events to an S3-compatible bucket as gzip-compressed CSV or NDJSON. It deletes nothing.

| Item | Value |
|---|---|
| Automations | Administrators only. No environment, no target selector |
| Field `Object storage target` | The target that receives the objects |
| Field `File format` | `CSV` (default) or `NDJSON`. An automation stored without it writes CSV. The next run after a change writes the new format; objects already stored are not changed |
| Schedule | Interval of 3600 s or more, or cron |
| Overrun policy | `skip` only |
| Properties | [Subsystems](Reference-Subsystems#registered-subsystems) |

- Administrators create the targets on the `Object storage` pages ([Object storage](Administration-Object-Storage)) and the automations on the Automation pages ([Automation](Operations-Automation-Targets#automations-without-an-environment)). An automation has the usual automation, job and run pages.
- An automation with no environment is visible to administrators only, whoever owns it. A run whose owner is no longer an administrator fails with `owner_access_lost`.
- Two automations on one target write two sets of objects. Each automation has its own cursor.

## Create an exporter

1. Create an object storage target with a credential allowed to write the activity log folder ([Object storage](Administration-Object-Storage#credential)).
2. Open `Automation`, then create an automation of type `activity-log-exporter` ([Automation](Operations-Automation-Targets#automations-without-an-environment)).
3. Choose the `Object storage target` and the `File format`, and set an interval of 3600 s or more, or a cron expression.
4. Save, then enable the automation. It is created disabled.
5. Select `Dry run` on the automation page. The run detail shows `pending_rows` and `next_object_path` ([Dry run](#dry-run)).
6. Select `Run now`, or wait for the schedule. The run ends `success`; the run detail shows `objects` and `rows`, and the bucket holds an object at the key shown in [Object key](#object-key).
7. When the run ends `failure` or `partial`, read `reason` on the run page and use [Failure classification](#failure-classification) ([Troubleshooting](Troubleshooting)).

## Run

| Step | Behaviour |
|---|---|
| 1 | Read the automation's cursor: the id of the last event it copied. 0 when it has none |
| 2 | Open the target. Missing: `target_missing`. Secret unreadable: `credential_unreadable`. Prefix not a valid key: `prefix_invalid` |
| 3 | Read events with an id above the cursor, in id order, 500 at a time, until the object holds 20,000 events or 32 MiB of encoded rows (CSV or NDJSON, before compression) |
| 4 | Compress with gzip and `PUT` the object |
| 5 | On a 2xx answer, move the cursor to the object's last id, in its own transaction |
| 6 | Repeat from step 3 until nothing is pending, 50 objects are written, or 20 minutes have passed |

| Item | Value |
|---|---|
| Rows in an object | Every event past the cursor, `activity-log-pruner` rows included, in the [CSV format](Administration-Activity#csv-download) with its header line or the [NDJSON format](Reference-Log-Format#activity-event-record), oldest first |
| Content type | `application/gzip` |
| Overwrite | A `PUT` replaces any object at the key |
| Cursor | Moves forward only. A lower id leaves it where it is |
| More pending | The run ends `success` with `more_pending` `true`. The next fire continues from the cursor |
| Retry | A `PUT` that fails with `unreachable` or a status of 500 or above is repeated once after 2 s. Other failures, `address_refused` included, are not repeated |
| Failure | The run ends `failure`, or `partial` when an earlier object of the run was stored. The cursor stays at the last stored object. The next fire starts there |
| Timeout | The run time limit is 30 minutes. The run is safe to cancel: an object is stored before the cursor moves, and the next run writes it again under the same key |
| Rows copied | Everything the log holds, including attempted usernames, addresses and `detail` |

## Object key

```text
<prefix>/rule-<rule-id>-<rule-created>/<YYYY>/<MM>/<DD>/<first-event-id>.csv.gz
<prefix>/rule-<rule-id>-<rule-created>/<YYYY>/<MM>/<DD>/<first-event-id>.ndjson.gz
```

| Part | Value |
|---|---|
| `<prefix>` | The target's activity log prefix, without a trailing slash. An empty prefix starts the key at `rule-` |
| `rule-<rule-id>-<rule-created>` | The automation's id and creation time, UTC `YYYYMMDDTHHMMSS`. A later automation that reuses the id writes to a different folder |
| `<YYYY>/<MM>/<DD>` | The UTC date of the object's first event |
| `<first-event-id>` | Zero-padded to 20 digits |
| `.csv.gz`, `.ndjson.gz` | The automation's `format` |

- The key depends on the automation, its creation time, the first event id and the format only. A retry after a failed `PUT`, or after a `PUT` whose cursor write failed, writes the same key.
- No event is in two objects of one automation.
- Key alphabet: letters, digits, `.`, `_`, `-`, and a slash between segments. No empty segment, no `.` or `..` segment, at most 1024 bytes.

## Target and endpoint

Endpoint, region, bucket, addressing, TLS and the client's limits are set and described on the target: [Object storage](Administration-Object-Storage).

| Item | Rule |
|---|---|
| Integrity | Each `PUT` carries `Content-MD5` and `x-amz-content-sha256`. A server may check `Content-MD5` as its only integrity check. A mismatch answers `digest_mismatch` |
| Connects to | The configured endpoint only |
| `http` endpoint | Carries the exported log in clear text. Each client build for one logs `object_storage_plaintext` |
| `verify_tls` off | Logs `object_storage_tls_unverified` for each client build |
| Credential | Use one that is not an administrator of the storage server. Some servers create a missing bucket when an administrator credential writes to it, so a wrong bucket name goes unnoticed |

## Failure classification

Reasons written by the exporter:

| `reason` | Cause |
|---|---|
| `target_missing` | The target no longer exists |
| `credential_unreadable` | The target's stored secret cannot be decrypted |
| `prefix_invalid` | The target's activity log prefix does not form a valid key |
| `rule_missing` | The automation was deleted during the run |

Reasons of the S3 client (`endpoint_invalid`, `key_invalid`, `unreachable`, `address_refused`, `tls_failed`, `refused`, `bucket_missing`, `digest_mismatch`, `clock_skew`, `storage_error`) and their causes: [Object storage](Administration-Object-Storage#failure-reasons). Any 2xx answer is success.

- A run records at most one failure row, with the reason, the failed object's key and the events of that object. Success writes none. The row is listed in [Activity events](Reference-Activity-Events-Administration).
- Event policy `failures_only`: a run that ends `failure` or `partial` must have written one.
- After 5 failed runs in a row the job is disabled ([Jobs](Administration-Jobs#pause-resume-and-switches)). The export hold stays in place.

## Run detail

| Key | Content |
|---|---|
| `target_id` | The target |
| `objects` | Objects stored by the run |
| `rows` | Events stored by the run |
| `more_pending` | `true` when events past the last stored object remain |
| `first_id`, `last_id` | The lowest and highest event id stored. Absent when no object was stored |

## Dry run

`Dry run` reads and writes nothing in the bucket, decrypts nothing, opens no connection and moves no cursor.

| Key | Content |
|---|---|
| `target_id` | The target |
| `pending_rows` | Events past the cursor, counted up to 1,000,000 |
| `pending_rows_capped` | `true` when more than 1,000,000 are pending |
| `next_object_path` | The key the next object would have. Absent when nothing is pending |

- A dry run ends `failure` with reason `target_missing` when the target is gone and `prefix_invalid` when the prefix is not a valid key.

## Deleting an exporter automation

The delete confirmation page has a section `Activity held for export`.

| Case | Text |
|---|---|
| The automation holds nothing back | `This automation holds no activity events back from retention.` |
| The automation holds events back | `N activity events are held back from retention until this automation has copied them. Deleting the automation ends the hold.` |
| One event held back | `1 activity event is held back from retention until this automation has copied it.` |
| Retention on | The text ends `Retention may then remove them.` (`remove it` for one event) |

- N is the number of events between this automation's cursor and the next lowest cursor of the other exporter automations, or every event past the cursor when it is the only automation. It is counted up to 100,000; above that the text reads `More than 100,000`. Numbers carry thousands separators.
- Deleting the automation deletes its cursor. Objects already in the bucket are not touched.

## See also

- [Administration-Activity](Administration-Activity)
- [Administration-Object-Storage](Administration-Object-Storage)
- [Administration-Jobs](Administration-Jobs)
- [Operations-Automation](Operations-Automation)
- [Reference-Subsystems](Reference-Subsystems)
- [Reference-Limits](Reference-Limits)
