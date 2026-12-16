Limits on transfer jobs, scheduled jobs, automations and the run caps of each subsystem. Behaviour that the limits do not cover is on [Known limits of automation](Reference-Limits-Automation-Known-Limits).

## Transfer jobs

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Running jobs per user|2|Image pulls, image pushes, container creates and container recreates, together|`You have 2 transfers running. Wait for one to finish.`|
|Running jobs per instance|8; standard users fill at most 7, the last slot is kept for administrators|The same|`This server is running as many transfers as it allows. Try again shortly.`|

- At a limit the request answers `429` and shows the review (create) or the confirmation (recreate) with the message. No job starts and no row is written.
- A job reloads its starter when it begins and rechecks every 5 seconds while it pulls. A disabled account, or an administrator who is no longer one, ends the job with `You no longer have permission for this action.` at the start or when the pull finishes, before anything is created or changed.
- Deletions of environments with a long activity history ([Environments](Reference-Limits-Environments#names-and-lists)), and review jobs of adoption and of bind unbound images, share the same slots ([Environments](Reference-Limits-Environments#adoption-review), [Credential bindings](Reference-Limits-Images-and-Registries#credential-bindings)).

## Jobs

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Concurrent runs, per process|8|Scheduled and manual runs|A fire that finds no free slot waits. A manual run that finds no free slot is refused|
|Slots usable by jobs that belong to an automation|7|Automation jobs|One slot is reserved for jobs without an automation|
|Concurrent runs per automation owner|2|Automation owner|—|
|Concurrent runs of `webhook-receiver`|3, across all its automations|Webhook automations|A due call waits for a slot|
|Concurrent runs of `stack-git-syncer`|2, across all its automations|Syncer automations|A due run waits for a slot|
|Start of a webhook run|At least 60 s after the start of the job's previous run|Webhook automations|—|
|Jobs per automation|1|Automation|—|
|Jobs per subsystem without automations|1|Subsystem|—|
|Finished runs kept per job|500|Job run history|—|
|Interval|60 s to 30 days, unless the subsystem sets another minimum|Job schedule|—|
|Cron expression|128 characters|Job schedule|—|
|Run `message`|512 characters|Job run|—|
|Run `detail`|24 keys; strings cut to 3,072 characters|Job run|Cut|
|List in a named-target run detail key|3,072 characters, ending `and N more`|Job run|Cut|
|Wait for an object lock|10 s unless the subsystem sets another, 0 to 60 s|Job run|—|
|Shutdown wait for running runs|10 s|Shutdown|—|

## Automations

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Automations per owner|50|Automation|—|
|Finished runs kept per automation|500|Automation|—|
|Automation name|64 characters|Automation|—|
|Target|4 KiB; 1 to 20 names; 1 to 8 label terms; label key 128, value 256 characters|Automation target|—|
|Name patterns|1 to 8 for each target, 1 to 128 characters each|Automation target|`Use 1 to 8 patterns.`, or the characters message of the kind ([Name patterns](Operations-Automation-Targets#name-patterns))|
|Stored settings|16 KiB|Automation|—|
|Restart budget|`max_restarts` 1 to 20; `window_seconds` 300 to 86400|`container-health-checker`|—|
|`verify_seconds`|0 to 300|`container-updater`, `webhook-receiver`|—|
|`prune_after_hours`|1 to 720|`container-updater`|—|
|Automations on the panel|10|Per-object automation panel|—|
|Held containers listed on the automation page|50|`container-health-checker`|—|
|Environments watched for health events|64|`container-health-checker`|—|
|Early run|Not within 60 s of the automation's last start; once per 15 s|Automation|—|

## Run caps of subsystems

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Interval|60 s to 30 days|`container-health-checker`|—|
|Interval|3600 s to 30 days|`stack-restarter`|—|
|Interval|300 s to 30 days|`stack-git-syncer`|—|
|Interval|900 s to 30 days|`container-updater`, `container-log-exporter`|—|
|Run time limit|30 minutes; `container-updater` and `webhook-receiver` 60 minutes; `backup-syncer` 180 minutes|Subsystem run|—|
|Distinct references, recreates and redeploys and service updates, pulls|100, 25, 25|`container-updater`, for each run|Counted `deferred`, left for the next run|
|Containers or Swarm services examined|200. For services, the services of a Swarm stack|`container-updater`, for each run|Counted `deferred`, left for the next run. A Swarm stack over it is counted `deferred`|
|Credential renewals|25|`container-updater`, for each run|Counted `deferred`|
|Replaced images|20 records examined, 10 removed|`container-updater`, for each run|The rest wait for the next run|
|Own access checks, for containers whose listed labels were cut|25|Each run of the updater and the health checker|Later runs reach the rest|
|Service update watch|`verify_seconds`, extended while the rollout runs to at most 300 s after the update is sent|`container-updater`, Swarm service|A rollout still updating succeeds with `verified: false` and `verify_failure: still_updating`|
|Start budget|30 minutes of the run|`container-updater`|No pull, recreate, redeploy, service update or credential renewal begins after it; the rest are `deferred`|
|Pull|900 s|`container-updater`|`outcome_unknown`|
|Registry checks at once|4 for each server, shared with the checks users start|`container-updater`|—|
|Waits for joiners of a recreated container|600 s shared, for each run|`container-updater`|See [Joiners of a recreated container](Usage-Containers-Recreate-and-Duplicate#joiners-of-a-recreated-container)|
|Consecutive failed runs of an updater automation|5|`container-updater`|The automation is disabled|
|Age at which a replaced-image record is dropped|The longer of 30 days and the grace period plus one day|`container-updater`|The record is dropped|
|Restarts per run|25|`container-health-checker`|—|
|Stacks examined per run|200, taken from a starting point that moves with each run, when a pattern matches more|`stack-git-syncer`, `stack-restarter`|Counted `deferred`, left for the next run|
|Containers examined per run|200|`container-health-checker`|—|
|Containers examined per run|50|`container-log-exporter`|Counted `deferred`, left for the next run|
|Per container per run|100,000 lines, 32 MiB of NDJSON, 120 s of reading|`container-log-exporter`|The read stops, `more_pending` is `true`. Lines past the limits wait for the next run|
|Start budget|20 minutes of the run|`container-log-exporter`|No container begins after it; the rest are `deferred`|
|Services examined per run|20, across every service, Swarm stack and `Services with labels` target of the automation|`container-log-exporter`|Counted `deferred`, `more_pending` is `true`|
|Objects stored per service run|100|`container-log-exporter`|Tasks past it keep their cursors|

## Webhooks

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Calls per webhook|Bucket of 6, refilled one every 10 seconds. A call with a valid token spends one, whatever its answer|`webhook-receiver`|The call is refused with `Retry-After`|
|Pending webhook calls|1|`webhook-receiver`|A call while one is waiting is answered `already_pending` and counted in it|
|Calls per address|Bucket of 60, refilled one a second, counting every call|`webhook-receiver`|Refused when `DOCKMIN_TRUSTED_PROXIES` is set or `DOCKMIN_DIRECT_CLIENTS` is `true`|
|Webhook call body|256 KiB|`webhook-receiver`|Refused|
|Pending call count|1,000,000|`webhook-receiver`|The count stops|

Webhook runs at once and the start of a webhook run are under [Jobs](#jobs).

## See also

- [Limits](Reference-Limits)
- [Known limits of automation](Reference-Limits-Automation-Known-Limits)
- [Subsystems](Reference-Subsystems)
- [Automation](Operations-Automation)
