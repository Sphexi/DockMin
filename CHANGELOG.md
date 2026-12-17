# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). The project uses [Semantic Versioning](https://semver.org/).

## 0.5.0 - 2026-12-17

### Added

- `DOCKMIN_DIRECT_CLIENTS`: turns per-address limits on where clients connect without a proxy. [Reference-Configuration](https://github.com/Sphexi/DockMin/wiki/Reference-Configuration#listeners-and-network).
- Detail keys `integrity` and `volume_data_covered` on `container_imported` and `stack_imported`: whether the archive was verified. [Reference-Activity-Events-Export-and-Import](https://github.com/Sphexi/DockMin/wiki/Reference-Activity-Events-Export-and-Import).
- Activity action `instance_update_lost` and notification event type `dockmin_update_lost`, for an update of dockmin whose helper stopped without a result. The Instance page names the database copy, the steps back, and the directory to remove before the next update. [Administration-Instance](https://github.com/Sphexi/DockMin/wiki/Administration-Instance).
- Activity action `scheduled_job_unscheduled` and notification event type `job_unscheduled`, when the scheduler leaves a job with no next run. The Jobs page and the job page show the reason. [Administration-Jobs](https://github.com/Sphexi/DockMin/wiki/Administration-Jobs).
- Log event `scheduler_job_unscheduled_unrecorded`. [Reference-Log-Format-Events](https://github.com/Sphexi/DockMin/wiki/Reference-Log-Format-Events).
- Activity rows say why. `container_unhealthy` and the restarts of the health checker carry the failed health check: exit code, output, time, duration and the number of failures in a row. `container_exited` carries how long the container ran, Docker's restart count and its start error. `container_health_recovered` carries how long the container was unhealthy and whether a restart came first. `cause_event_id` names the event that led to a row. [Reference-Activity-Events-Host-Changes](https://github.com/Sphexi/DockMin/wiki/Reference-Activity-Events-Host-Changes), [Reference-Activity-Events-Containers](https://github.com/Sphexi/DockMin/wiki/Reference-Activity-Events-Containers).
- Automation run events name the objects acted on and the ones that failed, each with its reason, and carry the trigger and the message. A run's own detail still holds counts only. [Reference-Activity-Events-Operations](https://github.com/Sphexi/DockMin/wiki/Reference-Activity-Events-Operations).
- More names and facts on activity rows: the account of every user change, with the old username after a rename; the automation or subsystem of every automation and job change; the container of a file download or export; the step and the health check of a failed recreate; the references an automation updated; the storage target of a backup retention pass or a failed log export; the length of an environment's outage.
- A summary of every event in one sentence, on the Activity page, the activity panels and the event page. The event page links the events of one incident and opens the container's logs around the event. Observed events show their state, such as `Unhealthy` or `Recovered`, in place of `Success`; the stored result and the `Result` filter are unchanged. [Administration-Activity](https://github.com/Sphexi/DockMin/wiki/Administration-Activity).
- Field `summary`: the last column of the CSV, the last key of the NDJSON record, and a field of `GET /api/v1/activity`. Its wording may change. The NDJSON `schema_version` stays `2`. [Reference-Log-Format](https://github.com/Sphexi/DockMin/wiki/Reference-Log-Format).
- Notification event types `container_restarted_by_automation` and `container_restart_failed`. Neither is limited. [Administration-Notifications-Event-Types](https://github.com/Sphexi/DockMin/wiki/Administration-Notifications-Event-Types).
- `Include command output` on a notification channel: health check output, Docker's start error, Compose progress and the last log lines of a failed dockmin update. On for new channels. [Administration-Notifications](https://github.com/Sphexi/DockMin/wiki/Administration-Notifications).
- Webhook body fields `summary`, `facts`, `output` and `earlier_event_id`. `schema_version` stays `1`. [Administration-Notifications-Messages](https://github.com/Sphexi/DockMin/wiki/Administration-Notifications-Messages).
- `Send a test message` can send an invented event of a chosen type. [Administration-Notifications](https://github.com/Sphexi/DockMin/wiki/Administration-Notifications).
- Log event `activity_recorded`: one line for each activity row a subsystem writes, with its summary and without command output. Log events `host_change_inspect_failed` and `host_change_cause_read_failed`. [Reference-Log-Format-Events](https://github.com/Sphexi/DockMin/wiki/Reference-Log-Format-Events).

### Changed

- **Upgrade note:** a Swarm stack file is refused when it refers to a secret variable where readers would see the value, whatever its length: a service setting kept as text other than `environment`, config content, or a name, label, option, driver or address of a network, volume, config or secret. The refusal names the variable. Numbers, flags and `${NAME:+text}` are not affected. [Usage-Stacks-Swarm-Compose-File-Resources](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Swarm-Compose-File-Resources).
- The search for secret values in the configs, service settings, labels, options, drivers and addresses of a Swarm stack covers values of 8 characters or more, and no longer matches the Engine's own field names. [Usage-Stacks-Swarm-Compose-File-Resources](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Swarm-Compose-File-Resources).
- Submitting a reviewed redeploy or removal of a Swarm stack starts the job at once. The job page reports a stale review, a credential choice still needed or a port conflict, lists each problem with its place, and links back to the review. [Usage-Stacks-Swarm-Lifecycle](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Swarm-Lifecycle).
- A Swarm stack deployment runs Compose `config` once, and reads services, external objects and image digests together within limits. It did each twice or one after another. [Reference-Limits-Swarm](https://github.com/Sphexi/DockMin/wiki/Reference-Limits-Swarm).
- Creating a Swarm stack no longer looks up image digests at the registry. The first deployment does.
- A failed stack job keeps its specific reason, such as `changed_since_review`. It was `failed`.
- **Upgrade note:** per-address limits, which are the sign-in lock by address and the anonymous rate limit, no longer refuse on the HTTPS listener by default. Where clients connect directly and the activity log shows each client's own address, set `DOCKMIN_DIRECT_CLIENTS=true` to keep them. Deployments with `DOCKMIN_TRUSTED_PROXIES` are unchanged. The sign-in lock by username applies in every case. [Reference-Limits-Requests-and-Engine-Replies](https://github.com/Sphexi/DockMin/wiki/Reference-Limits-Requests-and-Engine-Replies#rate-limit).
- **Upgrade note:** a request whose `Host` header is missing, repeated or not a host with an optional port answers `400`. `/api/health` and `/api/ready` may be called without one. [Reference-Deployment](https://github.com/Sphexi/DockMin/wiki/Reference-Deployment#host-header).
- A quarter of `DOCKMIN_MAX_CONCURRENT_REQUESTS` serves signed-in requests only. [Reference-Limits-Requests-and-Engine-Replies](https://github.com/Sphexi/DockMin/wiki/Reference-Limits-Requests-and-Engine-Replies#concurrency).
- Requests without a session cookie or token are counted by the anonymous rate limit before their body is read, including those that match no route, and their body must arrive within 10 s with no pause over 5 s. [Reference-Limits-Requests-and-Engine-Replies](https://github.com/Sphexi/DockMin/wiki/Reference-Limits-Requests-and-Engine-Replies#rate-limit).
- `rate_limit_not_enforced` is logged for the HTTPS listener as well; `listener` is `http`, `https` or `both`. [Reference-Log-Format-Events](https://github.com/Sphexi/DockMin/wiki/Reference-Log-Format-Events).
- **Upgrade note:** the stop grace period in `compose.yaml` is 150 s, and the `docker run` example sets `--stop-timeout 150`. Both were 45 s. Change it in your own file so that a recreate in progress can be put back before Docker ends dockmin. With 45 s it is settled at the next start. [Reference-Deployment-Startup](https://github.com/Sphexi/DockMin/wiki/Reference-Deployment-Startup#time-allowed-for-a-stop).
- **Upgrade note:** container and stack exports have format version 2 and end with `integrity.json`, which holds a digest of every volume's data. Earlier releases refuse them. Archives of version 1 still import, with a notice that the passphrase does not cover their volume data. Schemas: `export-manifest-v2.schema.json` and `export-integrity-v2.schema.json`. [Reference-Archive-Formats](https://github.com/Sphexi/DockMin/wiki/Reference-Archive-Formats).
- **Upgrade note:** channels that exist at the upgrade do not send command output until an administrator opens `Edit` and ticks `Include command output`. Until then a message says that output was recorded. [Administration-Notifications](https://github.com/Sphexi/DockMin/wiki/Administration-Notifications).
- **Upgrade note:** channels subscribed to `Automation run succeeded` are also subscribed to `Container restarted by an automation`. Other channels are not subscribed to any new type.
- **Upgrade note:** the layout of notification messages changed for every channel kind. The title says what happened, the reason follows it, and the fields are named after the object instead of `Target`. Messages carry more of the recorded values; the ones never sent are listed. Adjust any receiver that reads the text of a message. The existing webhook fields are unchanged. [Administration-Notifications-Messages](https://github.com/Sphexi/DockMin/wiki/Administration-Notifications-Messages), [Reference-Security-Outbound](https://github.com/Sphexi/DockMin/wiki/Reference-Security-Outbound).
- Notification channels deliver independently, at most 8 messages at once. After a failure a channel waits 120 s, then 480 s, before it sends anything; saving a change to it ends the wait. A channel that did not answer delayed the others.
- Log lines of unexpected errors always carry `exception`, with the frames, the causes and a redacted message. Most carried the class name only, and `job_run_failed` needed `DOCKMIN_DEVELOPMENT_CHECKS`. [Reference-Log-Format](https://github.com/Sphexi/DockMin/wiki/Reference-Log-Format).
- An automatic or webhook sync checks a repository's content as the content of the user who last set the stack's Git source, as well as under the automation's owner. Sources set before this release count as set by a standard user. **Upgrade note:** a synced stack that uses options only administrators may use, or a `build`, is refused until an administrator opens `Edit source` and saves it. So is one that uses an external volume or network, or whose existing project volume has driver options or another driver. [Usage-Stacks-Git](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Git).
- Compose file checks have their own two process slots, so commands running on slow hosts no longer make them answer `The server is busy`.
- The onboarding review reads the host once instead of once for each project.
- The activity panel of a stack reads only that stack's events. It read up to 1,000 stack events of the environment and left out older ones.
- **Upgrade note:** the first start rebuilds the activity table once, which takes longer on a large log. Adding a subsystem no longer rebuilds it.
- Events retention kept for an automation are removed by age once the log proves that their container, service or stack was removed. [Administration-Activity-Retention-and-Export](https://github.com/Sphexi/DockMin/wiki/Administration-Activity-Retention-and-Export).
- Retention that stops at 50,000 kept events records an `activity_log_pruned` failure with reason `anchor_limit`. It only logged a warning.
- A stack or service log download of the newest lines holds its live view until the download ends, as other log downloads do.
- Update checks use a connection and a registry token again for other tags of the same repository within one check. Two tags of one repository take 2 or 3 connections and 1 token request; they took 10 and 2. [Usage-Images-Update-Checks](https://github.com/Sphexi/DockMin/wiki/Usage-Images-Update-Checks).
- Update checks of `container-updater` runs wait for a free check slot within the run's time limit, and checks started by a user go first. They ended as `busy` after 10 seconds. [Reference-Limits-Images-and-Registries](https://github.com/Sphexi/DockMin/wiki/Reference-Limits-Images-and-Registries).
- Holds of `container-updater` and `webhook-receiver` are stored apart from the activity log, and no longer depend on the rows activity retention keeps. Existing holds are carried over at the upgrade; one that cannot be read keeps holding. [Operations-Automation-Container-Updater-Holds-and-Cleanup](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Container-Updater-Holds-and-Cleanup#releasing-a-hold).
- Pausing, resuming, disabling, enabling or editing an updating automation no longer ends its holds. An edit of `verify_seconds` or `require_healthy` ends the rollback holds it concerns. [Operations-Automation-Container-Updater-Holds-and-Cleanup](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Container-Updater-Holds-and-Cleanup#releasing-a-hold).
- Runs of `container-updater`, `stack-restarter` and `stack-git-syncer` over several stacks list the host once instead of once for each stack. [Reference-Limits-Automation-Known-Limits](https://github.com/Sphexi/DockMin/wiki/Reference-Limits-Automation-Known-Limits).
- Deleting an environment or an automation with more than 2,000 activity entries detaches them 2,000 at a time, so other changes are saved meanwhile. An environment is then deleted by a background job with a progress page. Other changes waited, or failed with `database is locked`, until such a deletion ended. [Usage-Environments](https://github.com/Sphexi/DockMin/wiki/Usage-Environments#long-activity-history).
- The Tasks tab of a Swarm service stops refreshing itself when no task has changed for 5 minutes, or when tasks have kept restarting for as long, and shows `Not changing` with the `Refresh` link. It refreshed every 5 seconds without end. [Usage-Swarm-Services](https://github.com/Sphexi/DockMin/wiki/Usage-Swarm-Services#tasks).
- Container, stack and Swarm service pages read the automations of the object for the Automation tab only.
- Static files are sent with gzip to clients that accept it. [Contributing-Frontend-Conventions](https://github.com/Sphexi/DockMin/wiki/Contributing-Frontend-Conventions#targets-and-swaps).
- Pages stop refreshing themselves while their browser tab is hidden, and refresh once when it is shown. [Contributing-Frontend-Conventions](https://github.com/Sphexi/DockMin/wiki/Contributing-Frontend-Conventions#polls).

### Fixed

- Some refusals answered `500` and now say what happened: the import of a stack when the host's containers or other objects are too many to list, or when more credential sets fit an image than can be listed; the download of a file from a container whose configuration is too large; the form to push an image and the review of a recreate when the host fails while they are built; and the create or recreate of a container while dockmin is closing. They answer `503`, and the credential sets `400`.
- A failed request shows its error beside the part of the page it was for, and the same control works again. An error could remove that part, after which its controls did nothing. [Contributing-Frontend-Conventions-Accessibility](https://github.com/Sphexi/DockMin/wiki/Contributing-Frontend-Conventions-Accessibility#failed-requests).
- A part of a page that cannot refresh itself shows one line until a refresh succeeds, and stops refreshing when the object is gone or access to it has ended. Each failed refresh raised another notification.
- A request refused because its page is out of date, or because it came from an address that is not trusted, says so. Both said that the user's role did not allow it. [Troubleshooting](https://github.com/Sphexi/DockMin/wiki/Troubleshooting#pages).
- Enter in a field of a stack, volume, config, secret, label, custom template, volume import or environment form runs the form's main action. It added rows, or previewed the endpoint.
- A restart of a Compose stack whose request ended early records the step that failed. It named the stop when the start had failed, and a build's result was left out.
- A Swarm service changed on the cluster after a redeploy was reviewed refuses the redeploy. It was overwritten. A restart of dockmin makes an open review out of date. [Usage-Stacks-Swarm-Lifecycle](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Swarm-Lifecycle).
- The review of a Swarm redeploy marks services that will not be sent as `Unchanged`, and the JSON plan gives them the new `action` value `unchanged`. Every existing service was marked `Update`. [Usage-Stacks-Swarm-Lifecycle](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Swarm-Lifecycle).
- A role or label change that would make Swarm move dockmin off its node is refused, and so is every such change while dockmin cannot tell which node it runs on. [Usage-Swarm-Nodes](https://github.com/Sphexi/DockMin/wiki/Usage-Swarm-Nodes).
- Redeploying a Swarm stack no longer updates an unchanged service that publishes ports, sets `security_opt` or sets a zero failure ratio, and automations no longer report it as drifted. [Usage-Stacks-Swarm-Lifecycle](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Swarm-Lifecycle).
- Saving a Swarm stack's edit form is refused when its variables or files changed after the form was opened. The earlier change was overwritten. A Compose or Swarm form posted without its file or inputs digest is refused as out of date.
- Pages, redeploys, logs, restarts and automations of one Swarm stack no longer transfer the configs of every other stack, and no longer fail when those are too large to list.
- Automations and users can no longer change, remove or drain a Swarm target that may be dockmin's own while dockmin cannot tell which service it runs as. The reason is `self_identity_incomplete`. [Usage-Swarm-Services](https://github.com/Sphexi/DockMin/wiki/Usage-Swarm-Services#while-dockmins-own-service-is-unknown).
- Slow sign-in forms from one anonymous client no longer make every request answer `503`. [Reference-Limits-Requests-and-Engine-Replies](https://github.com/Sphexi/DockMin/wiki/Reference-Limits-Requests-and-Engine-Replies#concurrency).
- A connection that never sends complete request headers is closed after 10 s. It stayed open without limit.
- Refused sign-ins and wrong first-run setup tokens from one address are recorded once a minute, with the number of the others in `suppressed`. Each wrote its own activity row. [Reference-Activity-Events-Usage](https://github.com/Sphexi/DockMin/wiki/Reference-Activity-Events-Usage).
- Sign-ins from a shared address no longer wait for one another where per-address limits are off.
- Clients behind an unlisted proxy that connects to the HTTPS listener no longer lock each other out. [Getting-Started-Installation-Reverse-Proxy](https://github.com/Sphexi/DockMin/wiki/Getting-Started-Installation-Reverse-Proxy#trusted-proxy-and-headers).
- A host that accepts a connection and then stalls no longer delays the lists of every other host. The limit of two lists at once applies to each environment. [Reference-Limits-Requests-and-Engine-Replies](https://github.com/Sphexi/DockMin/wiki/Reference-Limits-Requests-and-Engine-Replies).
- Pages that need a connection to an unreachable host share one attempt. Each made its own, one after another. [Reference-Limits-Requests-and-Engine-Replies](https://github.com/Sphexi/DockMin/wiki/Reference-Limits-Requests-and-Engine-Replies).
- Signing a request in no longer fails because of another write to the database. The last-activity time of a session or API token and the environment the sidebar remembers are written only when they change, wait at most 0.25 s, and are skipped when the database is still busy.
- A change whose connection to the Docker host is lost before the answer is recorded as `outcome_unknown`, and the message says that it may still complete. It was recorded as `unreachable`, as if nothing had been sent. [Reference-Activity-Events](https://github.com/Sphexi/DockMin/wiki/Reference-Activity-Events#common-failure-reasons).
- A recreate that loses the connection at any step is read again and put back. It left the container stopped, or running under its temporary name, and said that nothing had happened. [Usage-Containers-Recreate-and-Duplicate](https://github.com/Sphexi/DockMin/wiki/Usage-Containers-Recreate-and-Duplicate#interrupted-recreates).
- A restore no longer fails to start the instance with `database is locked` when work of the previous runtime was still writing.
- A recreate whose step timed out is put back once the host shows a certain state, and otherwise names what is left on the host, each container with its name, id and state. It left the container stopped or renamed. [Usage-Containers-Recreate-and-Duplicate](https://github.com/Sphexi/DockMin/wiki/Usage-Containers-Recreate-and-Duplicate#interrupted-recreates).
- A recreate cut off by a stop or a crash of dockmin, or left because the host did not answer, is settled at the next start, every 5 minutes, or by the next run of the automation. A running container is never touched then, and nothing is changed once somebody else acted on the containers. [Usage-Containers-Recreate-and-Duplicate](https://github.com/Sphexi/DockMin/wiki/Usage-Containers-Recreate-and-Duplicate#later).
- A stop waits for creates, recreates and stack operations in progress before it closes the connections and the database. [Reference-Deployment-Startup](https://github.com/Sphexi/DockMin/wiki/Reference-Deployment-Startup#shutdown-order).
- A second `SIGTERM` or `SIGINT` ends a stop that is waiting. A second `SIGTERM` did nothing.
- A container that shares the network of an updated one and cannot be put back writes `container_update_rolled_back`. [Operations-Automation-Container-Updater-Holds-and-Cleanup](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Container-Updater-Holds-and-Cleanup#failed-rollback).
- A busy database no longer leaves a job with no next run, and the hourly housekeeping schedules an enabled job that has none. [Administration-Jobs](https://github.com/Sphexi/DockMin/wiki/Administration-Jobs#states).
- Changing one automation or job no longer drops the queued runs of the others. [Administration-Jobs](https://github.com/Sphexi/DockMin/wiki/Administration-Jobs).
- An update of dockmin whose helper stopped without a result keeps its update directory and the database copy in it. The directory was deleted and the update shown as `Not started`. [Administration-Instance-Self-Update](https://github.com/Sphexi/DockMin/wiki/Administration-Instance-Self-Update).
- An update of dockmin whose result cannot be read is shown as `Result unknown`, with the recovery steps, and writes `instance_update_lost` with reason `result_unreadable`. It was shown as `Not started` and recorded as `instance_update_abandoned`. [Administration-Instance](https://github.com/Sphexi/DockMin/wiki/Administration-Instance).
- An automated container update whose rollback fails is counted `rollback_failed` and writes `container_update_rolled_back` with result `failure`, the name the original was left under and the step that failed. A Swarm rollback that was skipped or could not start writes a `service_rolled_back` failure row. Channels subscribed to `update_rolled_back` or `webhook_rolled_back` receive both. [Operations-Automation-Container-Updater](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Container-Updater).
- A container form whose port ranges cover more than 4096 ports is refused before the ranges are expanded. Large ranges stopped the server from answering for seconds and used hundreds of megabytes. [Usage-Containers-Create](https://github.com/Sphexi/DockMin/wiki/Usage-Containers-Create).

### Security

- A recreate, and a restart of several containers, checked access to the environment only after contacting its Docker host. A standard user who named an environment they may not see could tell an unreachable host from a missing one. The check comes first now.
- The passphrase of a sealed container or stack export verifies its volume data. Changed data was imported without a notice; it is now refused before anything is created, and the upload is discarded. [Reference-Security-Archives-Import](https://github.com/Sphexi/DockMin/wiki/Reference-Security-Archives-Import).
- The review of a sealed archive says that it has not been verified until the passphrase opens it, also when the secrets are entered by hand.
- A standard user's Compose stack is refused when a volume it would create already exists with driver options or another driver, such as one bound to a host path. Removing the options from the file no longer passes the check.
- A standard user's Compose stack is refused when Compose would carry a host path or a host-backed volume from the present container into the new one, as it does for a volume entry without a source. The carried mount became writable.
- A non-zero `rtprio` ulimit needs an administrator in containers, Compose stacks and Swarm services. It granted real-time scheduling. Limit names other than the Engine's own are refused.
- Saving a Compose stack's file or variables needs write access to every container of the project, as editing its companion files does, and is refused when the variables or files changed since the page was opened.
- Large secret files and crafted Git server replies no longer stop the server from answering while they are processed.

## 0.4.6 - 2026-12-06

### Fixed

- An update from `Administration > Instance` to the tag dockmin already runs, such as `latest` at a new digest, starts the update helper. It was abandoned as `plan_failed` after both pulls on Engines that drop the running image's registry digest when its tag moves. The `update_plan_failed` log line carries the refusal `reason`. [Administration-Instance-Self-Update](https://github.com/Sphexi/DockMin/wiki/Administration-Instance-Self-Update).

## 0.4.5 - 2026-12-06

### Added

- Network create form for administrators: installed network driver plugins in the driver list, an IPAM driver list, and IPAM driver option rows. Driver options and IPAM driver options share a limit of 32 rows. `Attachable` stays overlay only, and a plugin driver needs no subnet. Standard users are unchanged, and container import does not create plugin-driver networks. Activity: `network_created` gains `ipam_driver` and `ipam_option_keys`, omits `scope` for a plugin driver, and `restricted` gains `ipam_driver` and `ipam_options`. [Usage-Networks](https://github.com/Sphexi/DockMin/wiki/Usage-Networks), [Reference-Activity-Events-Usage](https://github.com/Sphexi/DockMin/wiki/Reference-Activity-Events-Usage).
- Closing a terminal whose program is `sh`, `bash`, `ash` or `dash` sends `SIGHUP` to the process group of the command. `container_exec_started` carries `hangup_ready` and the ended rows carry `hangup_sent`. Other programs are unchanged and keep the `may still be running` message. [Usage-Containers-Terminal](https://github.com/Sphexi/DockMin/wiki/Usage-Containers-Terminal).
- A Swarm task container with no control of its own inherits the control of its service, at read access at most. The effective-access page names the service. [Usage-Swarm](https://github.com/Sphexi/DockMin/wiki/Usage-Swarm), [Usage-Access-Control](https://github.com/Sphexi/DockMin/wiki/Usage-Access-Control).
- Log events `plain_listener_sign_in_refused`, `terminal_hangup_failed` and `network_plugins_unread`. [Reference-Log-Format-Events](https://github.com/Sphexi/DockMin/wiki/Reference-Log-Format-Events).
- Environment status and counts refresh within seconds of a change on the host, including changes made outside dockmin: 2 s after the last event of a burst, at most 15 s after its first, at least 15 s apart. The interval refresh still runs. [Usage-Environments-Status](https://github.com/Sphexi/DockMin/wiki/Usage-Environments-Status).
- `DOCKMIN_ENGINE_EVENTS`, `all` by default or `health`. `all` watches up to 128 environments, one Engine events stream each, shared by the snapshot refresh, host-change rows and the health checker. `health` watches only environments with an open health automation and feeds only the health checker. [Reference-Configuration](https://github.com/Sphexi/DockMin/wiki/Reference-Configuration), [Reference-Limits-Environments](https://github.com/Sphexi/DockMin/wiki/Reference-Limits-Environments).
- Subsystem `container-state-recorder`, with no job, rule or switch. It records `container_exited` (an unrequested non-zero exit, out-of-memory kills included; a stop, restart, kill or removal through the Engine is not recorded), `container_unhealthy` and `container_health_recovered` (only for a container recorded unhealthy since dockmin started). One row for each container or Swarm service and action in 10 minutes, with `suppressed` counting the rest, and at most 30 rows per environment per minute. [Reference-Activity-Events-Operations](https://github.com/Sphexi/DockMin/wiki/Reference-Activity-Events-Operations), [Reference-Subsystems](https://github.com/Sphexi/DockMin/wiki/Reference-Subsystems).
- Notification event types `container_exited`, `container_unhealthy` and `container_health_recovered`, each capped at 20 unsent entries for a channel. Messages for `container_exited` carry `Exit code`, and the webhook body carries `details.exit_code`. [Administration-Notifications](https://github.com/Sphexi/DockMin/wiki/Administration-Notifications), [Administration-Notifications-Messages](https://github.com/Sphexi/DockMin/wiki/Administration-Notifications-Messages).
- The template page shows `not published for <architecture>` for an environment whose Engine architecture is not among the template's published architectures, and a note on Swarm stacks. The environment stores its Engine's architecture. [Operations-Templates](https://github.com/Sphexi/DockMin/wiki/Operations-Templates).
- Log events `engine_events_started`, `engine_events_stopped`, `engine_events_failed`, `engine_events_capacity`, `engine_events_reconcile_failed`, `engine_events_health_queue_full`, `engine_events_health_expedite_failed`, `engine_event_consumer_failed`, `snapshot_poke_failed`, `host_change_recording_capped`, `host_change_record_failed`, `host_change_replay_read_failed` and `host_change_services_read_failed`. [Reference-Log-Format-Events](https://github.com/Sphexi/DockMin/wiki/Reference-Log-Format-Events).
- `stack-restarter` takes Swarm services and Swarm stacks that dockmin manages. A service is force-updated; a stack has each running service force-updated in name order, with job services and services scaled to zero left alone, under one `stack_restarted` row with `kind` `swarm`. Run detail gains `jobs_left`, `scaled_to_zero_left`, `job_mode`, `update_in_progress` and `update_paused`. A `service_labels` target is still refused. [Operations-Automation-Health-Checker](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Health-Checker), [Operations-Automation-Targets](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Targets), [Reference-Subsystems-Automation](https://github.com/Sphexi/DockMin/wiki/Reference-Subsystems-Automation).
- Node role, labels and removal for administrators. Promotion and demotion show the managers, reachable managers, quorum and failures tolerated before and after; demoting the only manager, the manager the environment connects through, or a manager whose demotion leaves fewer reachable managers than the new quorum is refused before any call. A label edit names the services whose placement reads each changed key. A down worker can be removed; removal is never forced. Activity: `node_role_changed`, `node_labels_changed` and `node_removed`. [Usage-Swarm-Nodes](https://github.com/Sphexi/DockMin/wiki/Usage-Swarm-Nodes), [Reference-Activity-Events-Swarm](https://github.com/Sphexi/DockMin/wiki/Reference-Activity-Events-Swarm).
- JSON routes for Swarm under `/api/v1/environments/{environment_id}/swarm`: reads of services, a service's tasks, nodes (administrators), configs, secrets and managed Swarm stacks; service `scale` and `force-update`, each bound to the version read; and a Swarm stack `plan` and `redeploy`, bound to the file digest, inputs digest and plan the plan returned. No response holds config content, a secret value, an environment value or Docker status text; the stack detail returns the stored Compose file, the non-secret companion files and the values of non-secret variables. `remove_orphans: true` is refused. `schemas/openapi.json` adds the routes and changes none. [Reference-JSON-API](https://github.com/Sphexi/DockMin/wiki/Reference-JSON-API).
- Config and secret labels are edited in place, with a confirmation, no task replaced, and the stack namespace label kept. Activity: `config_labels_changed` and `secret_labels_changed`. [Usage-Swarm-Configs-and-Secrets](https://github.com/Sphexi/DockMin/wiki/Usage-Swarm-Configs-and-Secrets), [Reference-Activity-Events-Swarm](https://github.com/Sphexi/DockMin/wiki/Reference-Activity-Events-Swarm).
- Config and secret templating (`Go template`) on the create forms and as `template_driver: golang` in a Swarm stack, for everyone. `config_created` and `secret_created` gain `templating`. [Usage-Swarm-Configs-and-Secrets](https://github.com/Sphexi/DockMin/wiki/Usage-Swarm-Configs-and-Secrets), [Usage-Stacks-Swarm-Compose-File-Resources](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Swarm-Compose-File-Resources).
- Secret drivers for administrators: a secret takes its value from an enabled secret-provider plugin of the manager, on the create form and as `driver` and `driver_opts` in a Swarm stack. A standard user's use is refused as the option `secret_driver`; an administrator's is recorded under `restricted`, with `driver` and `driver_options` on `secret_created`. [Usage-Swarm-Configs-and-Secrets](https://github.com/Sphexi/DockMin/wiki/Usage-Swarm-Configs-and-Secrets), [Usage-Stacks-Swarm-Compose-File-Resources](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Swarm-Compose-File-Resources).
- A Swarm stack accepts `deploy.mode` `replicated-job` and `global-job`, and `platform` as `{os}/{arch}`. A job service has no update or rollback configuration. An unchanged job is not sent on redeploy; a changed one is sent and listed under `Jobs that run again`. Job services show `{completed} of {desired} completed`, and a reconstruction reads both job modes back. [Usage-Stacks-Swarm-Compose-File](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Swarm-Compose-File), [Usage-Stacks-Swarm-Lifecycle](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Swarm-Lifecycle).
- A standard user's service may mount a named volume when it is pinned with `node.id` to a node that is registered as an environment the user can reach. The service form gains `Run on node`. Two environments registered for one node are refused as `node_environment_ambiguous`. [Usage-Swarm-Services-Create-Restrictions](https://github.com/Sphexi/DockMin/wiki/Usage-Swarm-Services-Create-Restrictions), [Usage-Swarm-Services-Create-Fields](https://github.com/Sphexi/DockMin/wiki/Usage-Swarm-Services-Create-Fields).
- Compose stacks from a Git repository, over HTTPS with Git smart HTTP (protocol 2, then 0), SHA-1 repositories only. The reference is a branch, a tag or a pinned full 40-character commit id. The Compose file and the plain companion files it names are read from one commit and checked as if pasted. `Pull from repository` stores them and deploys nothing; `Edit source` changes the source and fetches nothing; `Detach` keeps the files. The Compose file and plain files are read-only while the stack is Git-backed (`git_managed`, `409` on the JSON routes); variables and secret files stay editable. The access token is encrypted, 8 to 1,024 characters, and removed when the repository address changes unless a new one is given. The stack detail of the JSON API gains `git`. Activity: `stack_git_source_updated` and `stack_git_source_removed`, and Git keys on `stack_created`, `stack_updated` and `stack_redeployed`. [Usage-Stacks-Git](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Git), [Troubleshooting-Stacks-Git](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Stacks-Git), [Reference-Limits-Stacks](https://github.com/Sphexi/DockMin/wiki/Reference-Limits-Stacks), [Reference-Security-Outbound](https://github.com/Sphexi/DockMin/wiki/Reference-Security-Outbound), [Reference-Activity-Events-Stacks](https://github.com/Sphexi/DockMin/wiki/Reference-Activity-Events-Stacks).
- Subsystem `stack-git-syncer`, which takes Compose stack names or stack name patterns, an interval of 300 s or more or cron, and no settings. It looks up each target's reference as the rule's owner and, when the commit moved, stores the files and redeploys the stack. A stack pinned to a commit is skipped with no fetch (`commit_pinned`). A dry run reports `would_sync`. [Usage-Stacks-Git](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Git), [Reference-Subsystems-Automation](https://github.com/Sphexi/DockMin/wiki/Reference-Subsystems-Automation), [Reference-Subsystems](https://github.com/Sphexi/DockMin/wiki/Reference-Subsystems).
- Webhook action `sync`, which runs the work of `stack-git-syncer` on the named Compose stacks. [Operations-Webhooks](https://github.com/Sphexi/DockMin/wiki/Operations-Webhooks).
- Custom templates: Compose and Swarm stack files kept in dockmin, owned by their creator and shared with every user by an administrator, referenced as `custom:<id>`. `Save as template` on a stack's Compose tab, and templates read from a Git repository with `Refresh from the repository`. A template holds at most 100 variables; limits are 100 templates for each owner and 1,000 for the instance. Activity: `custom_template_created`, `custom_template_updated`, `custom_template_deleted`, `custom_template_shared`, `custom_template_refreshed`, `custom_template_git_source_updated` and `custom_template_git_source_removed`. [Operations-Templates-Custom](https://github.com/Sphexi/DockMin/wiki/Operations-Templates-Custom), [Reference-Activity-Events-Usage](https://github.com/Sphexi/DockMin/wiki/Reference-Activity-Events-Usage), [Reference-Limits-Administration](https://github.com/Sphexi/DockMin/wiki/Reference-Limits-Administration).
- Container files for administrators: browse a container's directories (1,000 entries, 64 MiB and 30 s a listing, links listed and not followed) and download a file, or a directory as `.tar.gz`, with 1 download for each environment and 2 for the instance. Activity: `container_file_download_started` and `container_file_downloaded`. [Usage-Containers-Files](https://github.com/Sphexi/DockMin/wiki/Usage-Containers-Files), [Reference-Activity-Events-Containers](https://github.com/Sphexi/DockMin/wiki/Reference-Activity-Events-Containers), [Reference-Limits-Containers](https://github.com/Sphexi/DockMin/wiki/Reference-Limits-Containers).
- Name patterns as automation targets: container, stack and Swarm service patterns with `*` and `?`, up to 8 of 128 characters, matched against the whole name at every run. Offered by `container-updater`, `stack-restarter` and `container-log-exporter` for all three kinds, by `container-health-checker` for containers and stacks, and by `stack-git-syncer` for stacks; not by `webhook-receiver`. A run that matches nothing ends `skipped` with reason `no_match` and `matched` `0`. [Operations-Automation-Targets](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Targets), [Operations-Automation-Runs](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Runs), [Operations-Automation-Per-Object-Panel](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Per-Object-Panel).
- Log event `git_fetch_failed`. [Reference-Log-Format-Events](https://github.com/Sphexi/DockMin/wiki/Reference-Log-Format-Events).

### Changed

- With TLS and `DOCKMIN_HTTP_MODE=serve`, `/login`, `/login/continue`, `/setup`, `/account` and `/account/password` on the plain listener are redirected to the HTTPS listener with `308` without reading the request body. A request marked as HTTPS by a trusted proxy is not redirected. Other forms still post over plain HTTP when `DOCKMIN_COOKIE_SECURE` is `false`: [Reference-Deployment](https://github.com/Sphexi/DockMin/wiki/Reference-Deployment), [Reference-Security-Exposure](https://github.com/Sphexi/DockMin/wiki/Reference-Security-Exposure).
- Concurrent access platform requests with one token from one browser open one session. The session is reused for 5 seconds after it opens, checked active and with the account's current role. [Usage-Teams-and-Users-Access-Platform](https://github.com/Sphexi/DockMin/wiki/Usage-Teams-and-Users-Access-Platform).
- Swarm stack create, the first deployment job, redeploy jobs and Swarm stack import check published-port collisions, and the warnings are shown on the job page. [Usage-Stacks-Swarm-Compose-File-Resources](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Swarm-Compose-File-Resources).
- `com.docker.swarm.service.id` is a reserved label: it is refused on every submission that supplies labels, as `com.docker.compose.project` and `com.docker.stack.namespace` are.
- Log events of the health checker's watcher are renamed: `health_watch_started`, `health_watch_stopped`, `health_watch_capacity`, `health_watch_failed`, `health_watch_reconcile_failed` and `health_watch_expedite_failed` are now `engine_events_started`, `engine_events_stopped`, `engine_events_capacity`, `engine_events_failed`, `engine_events_reconcile_failed` and `engine_events_health_expedite_failed`. `health_watch_unavailable` is gone: an unavailable environment is logged as `engine_events_failed` with `error` `EnvironmentUnavailable`. Update any alert that matches the old names. [Reference-Log-Format-Events](https://github.com/Sphexi/DockMin/wiki/Reference-Log-Format-Events).
- The health checker's early runs read the shared Engine events stream of each environment. At most 128 environments are watched, up from 64, those with an open health automation first. [Operations-Automation-Health-Checker](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Health-Checker).
- The reconnect delay of an Engine events stream has a maximum of 60 s and returns to 1 s only after a connection lasted 30 s.
- The first start after upgrading rebuilds the activity table, the automation rule table and the scheduled job table to admit the new subsystems; the time taken grows with the number of activity rows.
- A change between `replicated`, `global`, `replicated-job` and `global-job` mode in a Swarm stack redeploy is refused before anything changes, for every pair. [Usage-Stacks-Swarm-Lifecycle](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Swarm-Lifecycle).
- A service edit, roll back or Swarm stack redeploy by a standard user that changes the placement constraints checks every named volume again on the new placement. [Usage-Swarm-Services-Create-Restrictions](https://github.com/Sphexi/DockMin/wiki/Usage-Swarm-Services-Create-Restrictions).
- A config or secret label a standard user sees as `[REDACTED]` keeps its stored value when the placeholder is resubmitted; any other value for that key replaces it.
- Node label values are limited to 4,096 characters. [Reference-Limits-Swarm](https://github.com/Sphexi/DockMin/wiki/Reference-Limits-Swarm).
### Fixed

- A build context archive is read with its own tar reader. One entry may carry at most 16 metadata headers and 1 MiB of them, and a longer chain is refused as `header_too_large` instead of ending the read with an internal error. A global pax header that sets `path`, `linkpath` or `size` is refused. [Troubleshooting-Stacks-Builds](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Stacks-Builds).
- A Swarm stack redeploy no longer sends a service again because its file sets a partial `restart_policy` or `update_config`: an omitted key equal to Docker's default counts as unchanged. A job service was run again by that send.
- A completed global job shows `{N} completed` in place of `{N} of 0 completed`.
- Database writes queue inside dockmin rather than in SQLite's busy handler. More than 32 concurrent writes no longer stall the transaction holding the lock and fail as `database is locked`.
- A container or stack import whose manifest lists volumes out of ascending index order is refused at review. Such an archive previously imported a volume empty and reported success, or failed partway through the import.
- A Git discovery redirect whose address carries query parameters besides `service=git-upload-pack` is followed. A redirect without that parameter is refused.

## 0.4.4 - 2026-11-27

### Changed

- A running container whose health check passes shows a `Healthy` badge in place of `Running` on the container list, the container page, the environment overview and the services table of a stack's Overview tab. A running container without a health check still shows `Running`. The environment overview now also shows `Health starting`, and the stack services table shows `Unhealthy` and `Health starting`; the stack page reads health with three extra container list requests. The JSON API still returns `health: null` for a healthy container.
- The Compose stack list and stack page show the state of the stack's containers on the host in place of the status recorded when the last operation ended, so a stack stopped or started outside dockmin shows `Stopped` or `Running`, and `Start`, `Stop` and `Restart` follow it. The list reads it with one container list request; an unreachable host shows the recorded status. The JSON API `status` field is unchanged.

## 0.4.3 - 2026-11-24

### Added

- Generated schema files in [`schemas/`](https://github.com/Sphexi/DockMin/blob/main/schemas/openapi.json): `openapi.json` for the JSON API under `/api`, and JSON Schema files for the log record (`log-record-v2.schema.json`), the activity record (`activity-record-v2.schema.json`), the export manifest (`export-manifest-v1.schema.json`), the volume manifest (`volume-manifest-v1.schema.json`) and the backup manifest (`backup-manifest-v1.schema.json`). `scripts/public_schemas.py --write` regenerates them and `--check` reports stale files.
- Published wiki pages with four or more sections start with a contents list linking each section.
- Ten notification event types: `container_removed`, `volume_removed`, `image_removed`, `stack_removed`, `network_removed` and `service_removed` (user actions only), `sign_in_refused` (a refused sign-in or a lockout), `user_changed`, `registry_credential_changed` and `automation_run_succeeded`. The sign-in, user, registry credential and removal types are limited to 20 queued, unsent entries per channel and type; the next message reports the rest as `<n> more <label> events not sent`. These types never trigger an immediate send: they wait for the 60 s sender run, a channel receives at most one message of them in 60 s, and they never share a message with other types, which go first. Removing a type from a channel's subscriptions drops its held count. Sign-in refusal and user events send client IP addresses and account names to the configured service.
- Notification messages carry the reason, the reference, the image and digest before and after, the role before and after, the client address and the automation run of an event, from a fixed allow-list of activity detail keys. Discord, Slack and Microsoft Teams messages are structured per event, and a message over a kind's size limit drops optional fields, then events, which stay queued for the next message. A channel whose delivery failed is not tried again in the same sender run. A one-sided image, digest or role pair reads `before: <value>` or `after: <value>`. In Slack, Teams, ntfy, Gotify and email values `://` is broken with an invisible word joiner, and Discord limits are counted in UTF-16 units. `Address` is sent for sign-in and user events only. Message bodies by kind: [Administration-Notifications-Messages](https://github.com/Sphexi/DockMin/wiki/Administration-Notifications-Messages).
- Notification target names resolve to usernames, automation names and environment names. A deleted user is named from the recorded name, and the operator `clear-lockout` command reads `operator command`.
- Generic webhook body: `events[].target.id`, `events[].run_id`, `events[].reason`, `events[].details` and a top-level `not_sent` list. `actor.type` can be `anonymous`. The additions are compatible with version 1, and `schema_version` is the constant `1`. The schema lists the `details` keys. The body is described by [`schemas/notification-webhook-v1.schema.json`](https://github.com/Sphexi/DockMin/blob/main/schemas/notification-webhook-v1.schema.json).
- Activity rows: `automation_run_succeeded` for a successful automation run that attempted at least one action, `locked` on the `login` failure that places a lockout, and `image_before`, `image_after` and `digest_after` on `container_recreated` rows written by `container-updater` and `webhook-receiver`.

### Changed

- The wiki is reorganised from 35 pages into 167 smaller pages. Every published page name still resolves, and each now opens its area and links its subpages. The sidebar is regrouped to match, and every page with four or more sections carries a generated contents list.
- Export and import are documented as one family, [Usage-Export-Import](https://github.com/Sphexi/DockMin/wiki/Usage-Export-Import), organised by action. The export and import sections of the container, volume, stack and Swarm pages moved there.
- Error messages are listed in `Message | Cause | Fix` tables on a Troubleshooting page per area, with subpages for the larger areas.
- New reference pages: the activity event catalogue ([Reference-Activity-Events](https://github.com/Sphexi/DockMin/wiki/Reference-Activity-Events)), limits ([Reference-Limits](https://github.com/Sphexi/DockMin/wiki/Reference-Limits)), [Reference-Log-Format](https://github.com/Sphexi/DockMin/wiki/Reference-Log-Format) and [Reference-Archive-Formats](https://github.com/Sphexi/DockMin/wiki/Reference-Archive-Formats). JSON API, log record and archive member detail links to the files in [`schemas/`](https://github.com/Sphexi/DockMin/blob/main/schemas/openapi.json). [Reference-Security](https://github.com/Sphexi/DockMin/wiki/Reference-Security) gained the subpages Archives, Archives-Import, Stacks, Outbound and Exposure.
- Section anchors moved with their content:
  - Recorded-action and activity-row sections moved to the activity event catalogue and its subpages.
  - Limits sections moved to the limits page and its per-area subpages.
  - JSON API, NDJSON record and archive member detail moved to the schema files.
  - Error message tables moved to the per-area Troubleshooting pages.
- A size test checks every wiki page against the page, section and table-cell limits, and a catalogue test checks the recorded activity actions against the event catalogue tables.

## 0.4.2 - 2026-11-19

### Added

- A restart of a single container also restarts the running containers that join its network (`network_mode: container:<id>`, `container:<name>` or an id prefix of 12 or more characters, which Compose's `network_mode: service:` becomes), and the containers that join those. Each follows the container it joins once that is running and, when it has a healthcheck, healthy. The waits share 90 s per web request, batch or API call and 600 s per automation run; a joiner not restarted when the budget runs out is reported as `wait_expired`. The chain stops at 50 joiners and 8 levels, and what it leaves out is reported. This covers the container page, batch restart, the JSON API, `stack-restarter` with a container target and `container-health-checker`. The confirmation names the whole chain and only confirmed joiners are restarted; one that joined later is reported `not_confirmed`. When the host's containers cannot be listed the owner restarts alone and the outcome sets `joiners_unlisted`. The owner's `container_restarted` row carries `joiners`, `joiners_refused`, `joiners_hidden`, `joiners_omitted` and `joiners_unlisted`, each joiner's row carries `joined`, and a joiner not restarted has a failure row: [Containers that share a network](https://github.com/Sphexi/DockMin/wiki/Usage-Containers-Lifecycle#containers-that-share-a-network).
- The JSON restart response gains `joiners`, `joiners_omitted` and `joiners_unlisted`, and the recreate response gains `joiners` and `joiners_omitted`: [Action fields](https://github.com/Sphexi/DockMin/wiki/Usage-Containers-Lifecycle#containers-that-share-a-network).
- A recreate from the container page or the JSON API brings the containers that join the network onto the new container, as `container-updater` does: a joiner using `container:<old id>` is recreated pointing at the new container, and one using `container:<name>` is restarted. A standard user's recreate of a joiner that uses `container:` mode fails with `restricted_option`: [Joiners of a recreated container](https://github.com/Sphexi/DockMin/wiki/Usage-Containers-Recreate-and-Duplicate#joiners-of-a-recreated-container).
- `container-health-checker` parameter `grace_seconds` (0 to 3600, default 120) and run skip `start_grace`. A container that started less than `grace_seconds` ago, by the daemon's time, is left alone: [What it restarts](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Health-Checker#what-it-restarts).
- Stale network: a running container whose network owner is not running, started after it or no longer exists is marked `Stale network` on the container page and the stack page. `container-health-checker` restarts a container whose owner is running and started after it, with trigger `stale_network`. It never starts an owner that is not running: such a joiner is skipped as `owner_not_running`, and one whose owner is gone as `owner_missing`: [Stale network](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Health-Checker#stale-network).
- The activity list shows the name an event recorded beside the target id for containers, services, configs, secrets and networks, and the event page shows it when the target is deleted: [Recorded names](https://github.com/Sphexi/DockMin/wiki/Administration-Activity#recorded-names).
- `container-updater` recreates the containers that join a recreated container's network, and the containers that join those, within the same limits: [Recreate](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Container-Updater#recreate).

### Changed

- `container-health-checker` stands back from a container, for its suppression window, after a restart, start, stop, redeploy, recreate or update of the container or its Compose stack by a user or by another automation, and from the new container after a recreate. Only a completed action counts; a refused or failed attempt records nothing. Other subsystems still stand back for user actions only. The skip message for such a run reads `The object was acted on recently.`: [Standing back](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Health-Checker#standing-back).
- A batch restart restarts each container after the container whose network it joins: [Batch actions](https://github.com/Sphexi/DockMin/wiki/Usage-Containers-Lifecycle#batch-actions).

### Fixed

- A single restart or update of a container no longer leaves the containers that share its network without a network: [Containers that share a network](https://github.com/Sphexi/DockMin/wiki/Usage-Containers-Lifecycle#containers-that-share-a-network).

## 0.4.1 - 2026-11-10

### Changed

- The Automation tab of a container, Compose stack, Swarm stack and Swarm service labels its list `Add this <object> to an existing automation`, with `Add to automation` below the list. A new automation now sits under its own heading, `Add this <object> to a new automation`, and the button is renamed from `Add automation` to `Add to new automation`: [Per-object panel](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Per-Object-Panel#per-object-panel).
- Unbound images are checked and updated anonymously against the registry their reference names, with no registry entry required when the registry and its token service resolve to globally routable addresses: update checks, `container-updater` runs, unattended Compose and Swarm redeploys and the check for a dockmin update. A registry on a private network (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `100.64.0.0/10`, IPv6 `fc00::/7`, loopback, link-local, and IPv4 addresses embedded in IPv6 forms of these) is checked only when a registry entry for its address, with authentication off if it needs none, is granted to the environment; otherwise the check fails with the new update reason `private_address` before connecting, and `container-updater` reports it once and holds the image until an entry is added. The check for a dockmin update is not restricted. A registry that refuses the anonymous request gives the new update reason `authentication_required`. The update state `not_bound` and the refusals `not_bound` and `registry_not_configured` are no longer produced: [Update check](https://github.com/Sphexi/DockMin/wiki/Usage-Images-Update-Checks#check-for-updates).
- An image whose bound set was deleted, or whose set changed its registry address, keeps its binding as a record (`Bound set deleted`, `Registry address changed`) and behaves as unbound: checks and updates fall back to anonymous access, subject to the private-network rule above, and the `container-updater` run detail counts `anonymous_fallback`. Updates for these images no longer stop, and the `credential_missing` refusal is gone. A bound set that still exists at the same address but is no longer granted to the environment does not fall back: it refuses with `credential_unavailable`. Any pull that names a set repairs the binding, standard users included: [When a set is deleted or its address changes](https://github.com/Sphexi/DockMin/wiki/Usage-Images-Credential-Bindings#deleted-or-re-addressed-sets).
- Anonymous bindings no longer exist. Migration `0034` deletes them, so those images read `Not bound`. A pull with `Anonymous` writes no binding, and an administrator choosing `Anonymous` for an image bound to a set removes the binding (`image_binding_removed` with `reason` `anonymous_choice`, or `image_rebound` with `removed` from the rebind page). The binding filter value `anonymous` now filters as `unbound`: [Credential bindings](https://github.com/Sphexi/DockMin/wiki/Usage-Images-Credential-Bindings#bindings).
- Entries with authentication off, and the Docker Hub and GitHub Container Registry entries a new instance starts with, keep working and are required only for a registry on a private network: [Anonymous entries](https://github.com/Sphexi/DockMin/wiki/Administration-Registries#anonymous-entries).
- `Bind unbound images anonymously` is renamed `Bind unbound images` and binds images to credential sets. For each tagged, unbound image with a local digest at an address with a granted credential set, it sends one manifest `HEAD` for each granted set, and an anonymous `HEAD` only when no set matched. One matching set is offered with that set; several give a picker with nothing preselected; an image only anonymous access reads is listed as `Works without binding` and is not bound; an image no set reads is listed as `Needs a credential set` with each set's failure. Each registry has its own `Bind` button and `Apply all bindings` covers every registry, both on the review page. An apply returns (`303`) to the review with a summary of bound, skipped, failed, changed and left-unbound images, and the applied images leave the review. A reference bound in the meantime is skipped and the rest of its registry applies; a registry that changed since the review is reported as changed and the other registries apply. The result page `/results/{token}` of this tool is gone, the paths under `/environments/{id}/images/anonymous-binding` are unchanged, and `image_bound` rows carry the set, `anonymous` `false` and `bulk`. The adoption review no longer offers an anonymous binding: [Bind unbound images](https://github.com/Sphexi/DockMin/wiki/Usage-Images-Credential-Bindings-Bulk#bind-unbound-images).
- Automations that skipped unbound images, or refused them as `not_bound`, act on them at their next run, possibly many at once. Run each automation as a dry run to see what changes first: [Detection](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Container-Updater#detection).

### Fixed

- A registry check that reaches no verdict makes its object a failed object in `container-updater`, so the run is `partial` or `failure` and notifies. It used to be counted `unknown` and the run reported success. The run reason is the check's own, such as `dns`. In update mode a check refused with `authentication_required` or `private_address` is written once as `image_update_refused` and then held until the image is bound to a credential set (`authentication_required`), a registry entry is added at the address (`private_address`) or the reason changes, and in a Compose stack the other services still update: [Detection](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Container-Updater#detection).
- A `partial` run now writes `automation_run_partial`, which notifies under `Automation run failed`, and leaves the consecutive failure count as it is. It used to clear the count and notify no one: [Outcomes](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Runs#outcomes).
- The review progress pages of `Bind unbound images` and `Adopt everything on this host` update themselves while the review runs and open the review when it is ready; without JavaScript they reload every 5 seconds. They used to change only when reloaded: [Bind unbound images](https://github.com/Sphexi/DockMin/wiki/Usage-Images-Credential-Bindings-Bulk#bind-unbound-images).

## 0.4.0 - 2026-11-10

### Added

- Anonymous registry entries: an entry with authentication off makes its address configured on the environments it is granted to, so images there can be bound anonymously and checked for updates: [Anonymous entries](https://github.com/Sphexi/DockMin/wiki/Administration-Registries#anonymous-entries).
- Two entries a new instance starts with, `Docker Hub (anonymous)` and `GitHub Container Registry (anonymous)`, marked `Added with this instance` and granted to each environment created afterwards. They exist only in a database with no user and no registry set, and a removal is final: [Entries a new instance starts with](https://github.com/Sphexi/DockMin/wiki/Administration-Registries#entries-a-new-instance-starts-with).
- `Bind unbound images anonymously` on the image list: a reviewed job that sends one manifest `HEAD` for each tagged image with no binding, groups the matches by registry with one confirmation each, and binds them anonymously without a pull. It checks at most 200 references, 5 at a time, within 120 seconds: [Bind unbound images anonymously](https://github.com/Sphexi/DockMin/wiki/Usage-Images-Credential-Bindings-Bulk#bind-unbound-images-anonymously).
- The `bulk` detail key on `image_bound`, `registry_grants` on `environment_created` and `seeded_default_cleared` on `registry_credential_updated`: [Anonymous registry rows](https://github.com/Sphexi/DockMin/wiki/Reference-Activity-Events-Administration#registries).
- `Add this container to an automation`, `Add this stack to an automation` and `Add this service to an automation` on the Automation tab of a container, Compose stack, managed Swarm stack and Swarm service: pick an enabled automation from a list, review it on a confirmation page and confirm to append the object's name to its target. The automation stays enabled. The confirmation is bound to the automation and the object's name as reviewed, and the add is recorded as `automation_rule_updated` with `target_changed` and the new detail key `target_added`: [Add to an automation](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Per-Object-Panel#add-to-an-automation).
- A sentence on the environment page naming the registry addresses an adoption review contacts: [Adopt everything on this host](https://github.com/Sphexi/DockMin/wiki/Usage-Environments-Adopt-Everything#what-adopt-everything-does).

### Changed

- On an instance with an entry that reads as anonymous beside one credential set at the same address, a pull with no explicit choice now uses that set, where it used to ask for a choice. A pull with no explicit choice that used to bind to such an entry now binds anonymously: [Anonymous entries](https://github.com/Sphexi/DockMin/wiki/Administration-Registries#anonymous-entries).
- The bulk anonymous binding review checks references used by containers first and resumes after the last reference the previous review checked, lists references at an address whose credential-free entries have their own certificate settings as `entry_tls_settings`, caps the rows it lists for each registry, refuses a confirmation when the number of credential sets granted at the address changed, reports a write that fails for one image on that image, and uses review wording on its job and on the adoption review job: [Bind unbound images anonymously](https://github.com/Sphexi/DockMin/wiki/Usage-Images-Credential-Bindings-Bulk#bind-unbound-images-anonymously).
- An entry with authentication off, certificate verification on and no CA bundle enables the anonymous candidate in the adoption review instead of counting as a second match, and is left out of the pull picker unless an image is bound to it: [Anonymous entries](https://github.com/Sphexi/DockMin/wiki/Administration-Registries#anonymous-entries).

## 0.3.0 - 2026-11-09

### Added

- Sortable column headers on the container, image, volume, network, Compose stack, Swarm service, config, secret and Swarm stack lists, with the `sort` and `dir` query parameters: [Sorting](https://github.com/Sphexi/DockMin/wiki/Usage-Containers#columns).
- The total size of every image on the host above the image list, read from the Engine's disk usage with each shared layer counted once: [Total size](https://github.com/Sphexi/DockMin/wiki/Usage-Images#total-size).
- Shift-click range selection on the batch checkboxes of the container, image and volume lists, the environment list and the onboarding review: [Range selection](https://github.com/Sphexi/DockMin/wiki/Usage-Containers#columns).
- The `request_id` filter on the activity log, its downloads and `GET /api/v1/activity`, an exact match backed by a new index: [Request id filter](https://github.com/Sphexi/DockMin/wiki/Administration-Activity#request-id-filter).
- A `websocket_connection` access line for each WebSocket connection, written with `DOCKMIN_ACCESS_LOG` on: [Access log](https://github.com/Sphexi/DockMin/wiki/Reference-Log-Format#access-log-lines).
- Access lines for refused requests and refused WebSocket handshakes of the redirect listener, with a `listener` field: [Redirect listener](https://github.com/Sphexi/DockMin/wiki/Reference-Log-Format#redirect-listener).
- Links to the Swarm config, Swarm secret and notification channel pages from activity targets, and `Deleted` marks on the event page for those targets and for backups: [Deleted targets](https://github.com/Sphexi/DockMin/wiki/Administration-Activity-Targets#deleted-targets).
- Volume export: an administrator downloads one `local` volume as a `tar.gz` archive of its files with a `manifest.json` (`format_version` 1) and a `skipped.json`, read through a helper container that is never started and is removed when the export ends, with `volume_export_started` and `volume_exported` activity rows: [Export](https://github.com/Sphexi/DockMin/wiki/Usage-Export-Import-Volumes#export-a-volume).
- Volume import: an administrator uploads an archive written by a volume export, reviews the volume it creates, and imports it as a new `local` volume owned by the importer, written through a helper container that is never started and removed when the import ends. The upload is checked in full before anything is created, a volume bound to a host path or share needs a separate confirmation, the new volume must be empty, the volume is removed if the write fails, and each import writes a `volume_imported` activity row: [Import](https://github.com/Sphexi/DockMin/wiki/Usage-Export-Import-Volumes#import-a-volume).
- Compose stack export: an administrator downloads a managed Compose stack as a `tar.gz` archive with a `manifest.json` (`format_version` 1), `stack/compose.yaml`, plain companion files, build contexts and the data of the `local` volumes chosen on the confirmation. Secret variables and secret files are sealed under a passphrase (Argon2id, AES-256-GCM, with an HMAC over the manifest that opening the values verifies) or left out. The confirmation names every variable, file, context, image digest and host path, and the running containers. Volume, stack and container exports share one limit of one export for each environment and two for the instance. Each export writes `stack_export_started` and `stack_exported` activity rows: [Export](https://github.com/Sphexi/DockMin/wiki/Usage-Export-Import-Stacks#export-a-compose-stack).
- Swarm stack export: the same archive for a managed Swarm stack, with the volumes visible on the manager: [Export (Swarm stacks)](https://github.com/Sphexi/DockMin/wiki/Usage-Export-Import-Stacks-Swarm#export-a-swarm-stack).
- Container export: an administrator downloads a container's create form state, environment, user-defined networks and the data of the named volumes chosen as a `tar.gz` archive. Environment variables marked secret on the confirmation are sealed under a passphrase or left out; every other value is written as plain text. Each export writes `container_export_started` and `container_exported` activity rows: [Export](https://github.com/Sphexi/DockMin/wiki/Usage-Export-Import-Containers#export-a-container).
- Sealing of exported secret values, with the algorithm and parameters and the effect of a lost passphrase: [Export sealing](https://github.com/Sphexi/DockMin/wiki/Reference-Security-Archives#export-sealing).
- Stack import: an administrator uploads a Compose or Swarm stack archive written by a stack export, reviews every object it creates, every host path and every name collision, and imports it as a managed stack owned by the importer. The archive passes the volume import's tar rules. Sealed secret values are opened with the passphrase, limited to 5 attempts for each session, or entered by hand. Each host path, bind source or volume device, is kept or replaced with a new named volume, a volume bound to a host path or share needs a separate confirmation and must be empty, a new stack name renames every name derived from it, and a credential set is chosen for each image with none preselected. Volumes are created and filled before the first deployment, which accepts exactly the volumes the import created. A failed import removes the volumes it created. The upload has its own cap of 7 GiB and 3,600 seconds. Each import writes a `stack_imported` activity row: [Import (Compose)](https://github.com/Sphexi/DockMin/wiki/Usage-Export-Import-Stacks#import-a-compose-stack), [Import (Swarm stacks)](https://github.com/Sphexi/DockMin/wiki/Usage-Export-Import-Stacks-Swarm#import-a-swarm-stack).
- Container import: an administrator uploads a container archive written by a container export, reviews the user-defined networks and volumes it needs and each host path, and the create form then opens filled from the archive. Missing networks are created from the archive's options and existing ones are used as they are; volumes are created with the `local` driver and filled; each host path is kept or replaced with a new named volume. Sealed environment values are opened with the passphrase, limited to the same 5 attempts for each session as stack import, or entered by hand. The form's values are held on the server under an id, and the URL carries only that id. The container is created by the form, with its restrictions, credential choice and start option unchanged. A failed import removes the networks and volumes it created. The upload has its own cap of 7 GiB and 3,600 seconds, and shares the hold of stack import. Each import writes a `container_imported` activity row: [Import](https://github.com/Sphexi/DockMin/wiki/Usage-Export-Import-Containers#import-a-container).

### Changed

- The Request value on the activity event page links to the log filtered by that id.
- A WebSocket connection is given a request id, so the activity rows and log lines written during a terminal session carry one.
- `backup_downloaded` activity rows record the id of the backup record as the target id.

### Fixed

- Duplicating a container created on a user-defined network showed the network's id as a second network row.

## 0.2.2 - 2026-11-08

### Changed

- Stack, image, volume, user, environment, team, automation and storage target names in tables open that object's page when the viewer can read it.
- Links from list pages and between detail pages carry the page they start from, and the target page offers a button back to it.

### Fixed

- The stack name on the container list filtered the list instead of opening the stack.
- A Compose file generated from a project's containers dropped a container's shared network and wrote the borrowed hostname, so a redeploy gave that container a network of its own. It is now written as `network_mode: service:{key}`, or `container:{name}` for a container outside the project.

## 0.2.1 - 2026-11-07

### Fixed

- Paging or sorting the image, container, stack, volume, network, environment, Swarm service and Swarm object lists repeated the notices and the controls below the table on every click.

## 0.2.0 - 2026-11-07

First public release.

### Added

#### Environments

- Environments for Docker Standalone and Docker Swarm hosts, reached over the local Unix socket or over TCP with mutual TLS. Plain TCP is refused.
- Connection test with staged results, and a stored status, Engine API version and Compose version per environment.
- Groups, tags, a cached status and object count per environment, and a refresh interval.
- Address policy that refuses loopback, link-local and metadata addresses unless permitted.
- First-run panel that adds the mounted Docker socket, and names the missing mount or group when the socket cannot be used.

#### Containers

- List and detail pages, create, duplicate, start, stop, restart, kill, pause, unpause, remove and recreate, singly or in batches.
- Logs, live statistics and an interactive terminal.
- NDJSON log downloads for containers, Compose stacks, services and Swarm stacks, at `schema_version` 2.
- Create options restricted to administrators.

#### Images

- List and detail pages, pull and push with progress, tag, untag, remove and prune.
- Update detection against the registry, with a stored result per reference.
- Binding of each image to the credential set that pulled it, reused by updates. Rebind to another credential set or to an anonymous pull, verified with a manifest request before the binding changes.

#### Networks and volumes

- Networks: list, create with driver options, attach, detach, remove and prune.
- Volumes: list, create, remove, force remove and prune.

#### Compose stacks

- Stacks created from pasted content or an uploaded file, with variables and secret variables.
- Deploy, redeploy, start, stop, restart and remove, run through the Compose CLI with machine-readable output. Docker Compose v2.32.0 or later is required.
- Adoption of projects that already exist on a host.
- Companion files for Compose and Swarm stacks, stored in the database: environment files, label files, config and secret sources, and files reached through `include` and `extends.file`. At most 20 files, 64 KiB each and 128 KiB in total. Secret files are encrypted at rest.
- `Changed since the last deploy` decided by digests of the file, variables and companion files. A redeploy confirmation is bound to the variables and files it showed.
- Container name and published port check on create and redeploy.
- Code editor for stack files with line numbers and a link from a refusal to its line.
- Image builds from uploaded contexts, for administrators.
- JSON routes to list, read, create, redeploy, start, stop and restart stacks, and to put and delete a companion file.

#### Swarm

- Services, tasks, nodes, configs and secrets, with scale, force update, rollback and node availability.
- Swarm stacks deployed through the Engine API from a Compose file, as services, networks, configs and secrets.

#### Automation

- Shared scheduler with interval and cron schedules, overrun policies, failure thresholds, pause, resume, run now and dry run.
- Subsystems: `container-health-checker`, `stack-restarter`, `container-updater`, `webhook-receiver`, `activity-log-exporter`, `backup-syncer`, `container-log-exporter` and `environment-snapshot-refresher`.
- `container-updater` for containers, Compose stacks, Swarm services and Swarm stacks, with verification and rollback, and optional removal of replaced images.
- `webhook-receiver`: an automation that runs when its URL is called, with `update` and `redeploy` actions, a hashed token shown once, rotation, revocation, and call limits.
- Suppression after a user acts on an object.
- JSON routes to list and read automations and runs, to pause, resume and disable an automation, and to start a run.

#### Templates

- Template catalogues in linuxserver.io or Portainer format, fetched over HTTPS and refreshed on demand.
- Templates that fill the container create form or the Compose stack create form. Nothing is created until the form is submitted.

#### Registries

- Credential sets for Docker Hub, GitHub Container Registry, Amazon ECR, Azure Container Registry, GitLab and generic registries, anonymous or authenticated.
- Connection test, per-set TLS settings and CA bundles, and token refresh for Amazon ECR.

#### Backups and restore

- Backup archives with a manifest and checksums. The archive never holds the encryption key.
- Download, and scheduled upload to S3-compatible object storage with path-style and virtual-host addressing and remote retention. Multipart upload of archives over 64 MiB, up to 7 GiB.
- Restore from an upload or from object storage, with key verification, an offline gate, a swap that keeps the replaced data, and progress.
- Operator command `python -m app restore` to review an archive and replace the data of a stopped instance.
- A backup is refused when a stored secret does not open.
- Automation stays paused after a restore until an administrator resumes it.

#### Notifications

- Channels for webhook, ntfy, Gotify, Discord, Slack, Microsoft Teams and email.
- Event types with per-channel subscriptions and environment scope, delivery with retries, and a signed webhook body.

#### Activity log

- A row for every action, with the user or subsystem that took it.
- Filters, event pages, per-object panels, CSV and NDJSON download, a JSON route and age-based retention.
- Scheduled export to an S3-compatible bucket as CSV or NDJSON.
- `request_id` on rows written by a user or an anonymous caller.
- Reading the activity log, container and service logs and dockmin's own output into a log platform: [Activity](https://github.com/Sphexi/DockMin/wiki/Administration-Activity).

#### Accounts and access control

- First-run setup with a one-time value written to the log.
- Users, teams, administrator and standard roles, and server-side sessions with idle and absolute expiry.
- Argon2id password hashing, a password policy, and a sign-in lock by username and by address. Operator command to lift a lock.
- API tokens that act as their owner.
- Access control at environment level and per object, enforced where data is fetched.

#### Encryption

- Per-field AES-256-GCM encryption of stored secrets, with a key generated at the first start into its own volume or supplied from the environment.
- Key rotation with a previous key, a check value that detects a wrong key at start, and an Encryption page that checks stored secrets and re-encrypts them under the offline gate.

#### Instance

- Instance page with the process and container, restart, and update from a newer image through an update helper, with rollback.

#### Deployment and interface

- A single `docker run` of the published image starts dockmin over HTTPS with a generated key and a self-signed certificate. Image for `linux/amd64` and `linux/arm64`, running as a non-root user.
- `compose.yaml` and examples for direct HTTPS and for nginx as a reverse proxy.
- Startup self-check, request limits, security headers, `Secure` and `__Host-` cookies, CSRF protection and a single-instance lock on the data directory.
- Server-rendered pages with HTMX fragments, plain CSS and JavaScript, light and dark themes, and pages that work without JavaScript.
