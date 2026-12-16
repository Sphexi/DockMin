Limits on backups and restore, the activity log and its export, and notification channels.

## Backups and restore

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Archive|7 GiB|Backup archive|Production fails with `production_failed`|
|Manifest|1 MiB, which about 6,900 stack files fill; 100 administrator names|Backup archive|Production fails with `production_failed`|
|Stack members|10,000; each Compose file 1 to 131,072 bytes|Backup archive|Production fails with `production_failed`|
|Build contexts for each stack|32 contexts and 64 MiB|Backup archive|Held in the database snapshot of a backup|
|Backup records kept|500|Backups page|Older records are deleted when a new one is written|
|Download, client idle|60 s without accepting data|Backup download|The client is disconnected and the work files are removed|
|Download concurrency|One production at a time for each process|Backup download, scheduled backup|`A backup or a restore is in progress. Try again when it has finished.`|
|Wait for a running production at `begin`|30 s|Restore|`A backup is still being produced. Try again shortly.`|
|Restore idle time before the key|15 minutes without a restore request|Restore|The restore ends `timed_out`|
|Wait for requests at the swap|15 s|Restore, service stop|The swap fails and is reversed|
|Progress kept after the outcome|30 minutes|Restore|—|
|Upload and fetch free-space floor|The archive's size, and at least 256 MiB left at every write|Restore upload and fetch from a bucket|`There is not enough free space on the data volume.`|
|Restore upload file|7 GiB|Restore upload|`The archive is larger than the size limit.`|
|Restore upload outside the file part|64 KiB|Restore upload|The upload is refused|
|Upload idle time|120 s without data|Restore upload|The upload is refused and no archive is kept|
|Restore fetch from a bucket|7 GiB; the archive's size plus 256 MiB free; no byte for 120 s; 1 s per MiB plus 120 s in total, at most 2 hours|Restore from a bucket|The fetch fails|
|Archives listed for a restore from a bucket|20 pages of 1,000 keys; 50 shown to a page|Restore from a bucket|`The folder holds more objects than were read. Only the first part of the listing is shown.`|
|Targets offered for a restore from a bucket|200|Restore from a bucket|—|
|Key read by the command-line restore|1024 bytes|Command-line restore|Exit status `2`|
|Remote retention listing|20 pages of 1,000 keys|`backup-syncer`|The rest of the folder is not read|
|Remote retention deletions|100 per run|`backup-syncer`|The remaining archives are deleted by later runs|
|Run time|180 minutes|`backup-syncer`|The run ends|
|Interval|3600 s or more, or cron|`backup-syncer`|The form refuses a shorter interval|
|Failures before the job is disabled|5, or the rule's `max_consecutive_failures` (1 to 100)|`backup-syncer`|The job is disabled|
|Upload to a bucket|One `PUT` up to 64 MiB; multipart parts of 64 MiB above that|`backup-syncer`|A failed multipart upload is aborted|
|Backup object key|1024 bytes|`backup-syncer`|The prefix is refused|

### Free space on the data volume

| Operation | Needs free on the data volume |
|---|---|
| Producing an archive | 2 × (database size + write-ahead log size) + 64 MiB, plus the archive itself |
| Restoring from the command line | The archive's size plus 256 MiB, then the staging space; too little gives `insufficient_space` |
| Staging a restore | 2 × the total size of the archive's members + 64 MiB |

Receiving an import upload needs the free space in [Import limits](Reference-Limits-Export-and-Import#import-limits).

### Encryption check and re-encryption

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Run kept|30 minutes|Encryption check, re-encryption run|The run page answers `404`|
|Re-encryption batch|100 rows|Re-encryption|—|
|Failed values listed|100 locations|Encryption check, re-encryption|`Showing the first N of M locations.`|
|Locations in a backup refusal message|10|Backup|`A stored secret could not be read with the loaded key, so no backup was made. Affected values:` lists the first 10 locations|

### Known limits of restore

| Limit | Behaviour |
|---|---|
| More than 100 enabled administrators | The manifest lists 100. An operator beyond them is refused at the review page |
| Scrubbing | The forms of a confirmed archive key stay registered with the log scrubber until the process ends |
| Terminal sessions | Open terminals are not drained at the swap. They close when the Engine connections stop |

## Object storage

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Target name|1 to 64 characters|Object storage target|A field error|
|Endpoint address|2048 characters|Object storage target|A field error|
|Region|1 to 63 characters|Object storage target|A field error|
|Access key ID|1 to 128 characters|Object storage target|A field error|
|Secret access key|1024 characters|Object storage target|A field error|
|Archives to keep|1 to 1000|Object storage target|A field error|
|CA bundle|10 certificates, 64 KiB|Object storage target|The bundle is refused|
|Connection test|30 s in all|Object storage target|A stage that is cut off reports `unreachable`|
|Client timeouts|Connect 10 s; 120 s per request|Object storage client|The request fails|
|Connections|4 at once|Object storage client|Further requests wait|
|Archive upload|One `PUT` up to 64 MiB; multipart parts of 64 MiB above that, at most 10,000 parts; at most 7 GiB|Archive upload|—|
|Archive upload time|1 s per MiB plus 120 s per request, at most 2 hours|Archive upload|The upload fails|
|Multipart abort|30 s|Archive upload|The parts stay on the server and `backup_multipart_abort_failed` is logged|
|Listing|1000 keys per page; response read up to 2 MiB|Object storage listing|A malformed page is `storage_error`|
|Error body|64 KiB read|Object storage error reply|Only the S3 error code is kept|
|Download from a bucket|7 GiB for an archive; no byte for 120 s|Archive download|The download fails|
|Rules listed on a target|100|Object storage target|`More rules use this target than are listed.`|

## Activity

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Filter field|256 characters; ids from 1 to 9223372036854775807|Activity log filters|A field error|
|`request_id` filter|1 to 64 letters, digits, `.`, `_` and `-`|Activity log filters|A field error|
|Stack panel search|The environment's newest 1,000 `stack` events|Stack activity panel|A stack with none among them shows an empty panel|
|Deleted-target check, host reads|3 seconds together|Activity links|The result is unknown and the link stays unmarked|
|Detail|32 keys; 512 characters per string|Activity event|—|
|CSV and NDJSON downloads at once|2 per process, together|Activity download|`The download was not started`, `Too many exports are running. Try again shortly.` Wait 5 seconds|
|Download page read|500 events|Activity download|—|
|Export object|20,000 events or 32 MiB of CSV or NDJSON, measured before compression; events read 500 at a time|`activity-log-exporter`|The object is stored and the run continues|
|Objects per run|50; none starts after 20 minutes; time limit 30 minutes|`activity-log-exporter`|The run ends `success` with `more_pending` `true`|
|Interval|3600 s or more, or cron|`activity-log-exporter`|The form refuses a shorter interval|
|Retry|One repeat after 2 s for `unreachable` or a status of 500 or above|`activity-log-exporter`|The run ends `failure` or `partial`|
|Failures before the job is disabled|5 runs in a row|`activity-log-exporter`|The job is disabled; the export hold stays|
|Exported object key|1024 bytes|`activity-log-exporter`|The prefix is refused|
|Dry run count|1,000,000|`activity-log-exporter` dry run|`pending_rows` stops at 1,000,000 and `pending_rows_capped` is `true`|
|Delete confirmation count|100,000|Delete confirmation of an `activity-log-exporter` automation|The held-back count reads `More than 100,000 activity events are held back from retention until this automation has copied them.`|

## Activity retention

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|`DOCKMIN_ACTIVITY_RETENTION_DAYS`|7 to 3650|Retention|Unset or empty keeps every event|
|Pass|20 batches; per batch 10,000 candidates read and 2,000 removed; 40,000 events a pass|Retention|The next hourly pass continues|
|Scan|The oldest 200,000 candidates|Retention|When all are kept, a pass removes nothing and logs `retention_scan_exhausted`|
|Anchors|50,000|Retention|A pass removes nothing, logs `retention_anchor_limit` and records one `activity_log_pruned` failure|
|Clock jump|A cutoff more than 2 hours past the last accepted cutoff|Retention|Removes nothing and logs `retention_clock_jump` until restart|

## Notifications

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Channels|200|Notifications|`At most 200 channels can be configured.`|
|Channel name|100 characters|Notification channel|`The name is at most 100 characters.`|
|Event types per channel|64|Notification channel|—|
|Environments listed per channel|10,000; the page lists 500|Notification channel|—|
|Events per message|20; 10 for Discord|Notification message|Events beyond the limit stay queued for the next message|
|Queued, unsent entries per channel and limited type|20, for the 13 limited types|Notification channel|The event is counted and the next message reports `<n> more <label> events not sent`|
|Messages of limited types only, per channel|1 in 60 s; limited types never trigger an immediate send|Notification delivery|The entries wait for a later sender run|
|Not-sent lines per message|One for each limited type with a count|Notification message|Lines that do not fit are left out|
|Message body, ntfy|4096 UTF-8 bytes|Notification message|Optional fields, then events from the end, are left out|
|Embed text, Discord|6000 UTF-16 units in titles, descriptions, field names and field values; `content` 2000 UTF-16 units|Notification message|The same|
|Header, Slack|150 characters|Notification message|The title is cut|
|Section text and fields, Slack|3000 characters; 10 fields|Notification message|Optional fields are left out; the link is left out when it does not fit|
|Card size, Microsoft Teams|28,000 bytes as JSON, counted as UTF-16|Notification message|Optional fields, then events from the end, are left out|
|Link in a message|600 characters|Notification message|The link is left out|
|Detail text sent|512 characters; names 256|Notification message|Cut|
|Email recipients|10|Email channel|`Enter 1 to 10 plain mailbox addresses.`|
|Email address|254 characters|Email channel|—|
|Address|2048 characters|Notification channel|—|
|Link base URL|512 characters|Notifications|`Enter an absolute http or https address with no query or fragment, up to 512 characters.`|
|Text field in a message|160 characters|Notification message|Cut|
|Title and reason line|120 and 300 characters|Notification message|Cut|
|Command output in a message|512 characters|Notification message|Only the end is sent|
|Attempts per entry|3|Notification delivery|—|
|Messages sent at once|8, at most 1 for each channel|Notification delivery|—|
|Messages to one channel in a sender run|5|Notification delivery|The rest go in the next run|
|Wait of a channel after a failed delivery|120 s, then 480 s|Notification delivery|The channel sends nothing until the wait ends or a change to it is saved|

## Template catalogues

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Template catalogues|20|Template catalogues|`At most 20 catalogues can be added. Delete one first.`|
|Templates per catalogue|2,000|Catalogue fetch|Further entries are skipped, `too_many_entries`|
|Stored templates of one catalogue|4 MiB as normalised JSON|Catalogue fetch|The entry that did not fit and every one after it are skipped, `size_limit`|
|Catalogue name|64 characters|Catalogue form|The form is refused|
|Catalogue address|2,048 printable ASCII characters|Catalogue form|The form is refused|
|Fetch time|20 s for the whole fetch|Catalogue fetch|The fetch fails, `timeout`|
|Document size|8 MiB on the wire and 8 MiB decoded|Catalogue fetch|The fetch fails, `too_large`|
|Redirects|3|Catalogue fetch|The fetch fails, `too_many_redirects`|

## Custom templates

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Templates for each owner|100, repository templates included|Custom templates|`The template limit has been reached. Delete a template first.`|
|Templates in the instance|1,000, repository templates included|Custom templates|The same|
|Title|128 characters|Custom template form|`The title is at most 128 characters.`|
|Description|2,000 characters|Custom template form|`The description is at most 2000 characters.`|
|Compose file|128 KiB|Custom template form|The form is refused|
|Variables|100|Custom template form|`At most 100 variables are allowed.`|
|Variable default|8 KiB each, 64 KiB in all|Custom template form|The form is refused|
|Search|128 characters|Custom template list|The list is refused|
|List page|25 templates|Custom template list|—|
|Fetches of a repository template|As for stacks ([Git fetches](Reference-Limits-Stacks#git-fetches))|Create and Refresh|`git_*` codes|

## Access panel

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Names in `Add users` or `Add teams`|50 for each field|Access panel|`Name at most 50 in one field.`|
|Grants on one control|500 users and 500 teams|Access panel|`At most 500 users and 500 teams.`|
|Name length|128 characters|Access panel|A longer name matches nobody|

## See also

- [Limits](Reference-Limits)
- [Backups](Administration-Backups)
- [Activity](Administration-Activity)
- [Notifications](Administration-Notifications)
