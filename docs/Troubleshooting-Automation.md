Causes of automation changes and non-changes, and the messages that automation, job and notification pages show.

## Changed with an unknown cause

The activity log and the jobs list are for administrators ([Activity](Administration-Activity), [Jobs](Administration-Jobs)). A standard user reads the runs of their own automations on the automation's page.

1. Open `Activity`. Filter by `Environment`, `Target type` and `Target id` for the object, or by `Subsystem` for an automation.
2. Read the `Actor` column. A subsystem name with `Automation: <name>` beneath is an automation; a username is a person.
3. Open the event. For an automation its detail holds `rule_id` and `rule_name`, and the run is linked.
4. Open the run and choose `Events of this run`, or filter the log by `Run id`, to list everything the run wrote.
5. Read the detail keys that name the trigger:

| Event | Keys that explain it |
|---|---|
| Container restart by `container-health-checker` | `trigger` is `unhealthy` or `stale_network`; `failing_streak` for `unhealthy`; `restarts_in_window` |
| Container or stack restart by `stack-restarter` | `trigger` is `schedule` |
| Recreate, redeploy, service update or pull by `container-updater` | `trigger` is `update`; `update_reason`, `reference`, `digest_before`, `digest_after` where the event carries them |
| The same actions, and a forced service update, by `webhook-receiver` | `trigger` is `webhook`; `webhook_action`. The run has trigger `webhook`, and its detail holds `calls` and `caller_address` |
| Any event of a run started by hand | The run's `trigger` is `manual`, and the `job_run_requested` event names the person who asked |

6. Open the automation to read its target, schedule, settings and owner. `Events of this automation` lists its events.

## Not changed when expected

An automation writes no activity event when it skips an object. The run record is the record.

1. Open the automation page and read the run history for the time the change was expected.
2. If no run exists at that time, read the job's state:

| Job state | Meaning |
|---|---|
| `Automation disabled` | The automation is switched off ([Enable](Operations-Automation#enable)) |
| `Paused until <time>` | The automation or the job is paused ([Disable, pause and resume](Operations-Automation#disable-pause-and-resume)) |
| `Disabled after N failures` | Consecutive failed runs reached the threshold ([Jobs](Administration-Jobs#states)) |
| `Subsystem disabled` | The subsystem is switched off for every automation |
| `Scheduled` | The next run is in the future |
| `Waits for calls` | A `webhook-receiver` automation is enabled and no call is waiting. With a call waiting the state is `Scheduled` and `Next run` reads `Pending` |

3. If a run exists, read its outcome and reason:

| Outcome and reason | Meaning | Look at |
|---|---|---|
| `skipped`, `suppressed` | A user acted on the object inside the suppression window | Detail `acted_at`; the user's action in the log, filtered by the object |
| `skipped`, `object_busy` | The object stayed locked for the lock wait | Detail `holder_type`, `holder_label`, `holder_action`, `holder_age_seconds` |
| `skipped`, `environment_unreachable` | The host could not be used when the run began | Detail `kind`; the environment's status ([Status](Usage-Environments-Status)) |
| `skipped`, `missed` or `scheduler_stopped` | The fire was missed, or the application was stopping or suspended for a restore | [Jobs](Administration-Jobs-Runs#outcomes-and-reasons) |
| `skipped`, `token_revoked` | The webhook URL was revoked after the call armed the run | [Rotate, revoke and delete](Operations-Webhooks#rotate-revoke-and-delete) |
| `failure`, `owner_access_lost` | The automation's owner is deleted, disabled or lost access | [Owner authority](Operations-Automation-Runs#owner-authority) |
| `failure`, `restart_budget_exhausted` | The container used its budget | The budget-exhausted event in the log |
| `failure`, `permission_denied` | The owner may read the named target but not change it | [Per-object checks](Operations-Automation-Runs#per-object-checks) |
| `failure`, `target_missing` | No named target exists or is visible to the owner | [Names](Operations-Automation-Targets#names) |
| `partial` | Some objects failed and others succeeded. The reason is the failed object's when one failed, otherwise `some_objects_failed` | The partial-run event; detail `failed` |
| `failure` or `partial`, `authentication_required` | The registry refused the anonymous check of an image that has no binding. In update mode the next runs hold the object instead | Bind the image to a credential set ([Results](Usage-Images-Update-Checks#results)) |
| `failure` or `partial`, `private_address` | The registry is on a private network and no entry is granted at its address. In update mode the next runs hold the object instead | Add a registry entry for the address, with authentication off if it needs none ([Results](Usage-Images-Update-Checks#results)) |
| `success` with zero counts | Nothing matched, or every match was skipped | The run detail counts `matched`, `suppressed`, `busy`, `held`, `not_permitted`, `deferred`. For named targets, `target_outcomes` and `not_found_names` say what became of each name |

4. A container the health checker counts `held` used its budget earlier. The hold ends when a user acts on the container, when the automation is written to, when `Release` is used, or, with `auto_release`, when the container has stayed healthy long enough ([Budget and hold](Operations-Automation-Health-Checker#budget-and-hold)).
5. Run `Dry run` to see what the automation would do without changing anything ([Dry run](Operations-Automation#dry-run)).

## Job failures

| Symptom | Cause | Next step |
|---|---|---|
| State `Disabled after N failures` | The failure threshold was reached | Enable the automation again after fixing the cause ([Jobs](Administration-Jobs#states)) |
| State `Not available` | The build has no implementation of the subsystem | Jobs are kept and do not run |
| State `Nothing scheduled` | Three failed serves, or a schedule with no further fire time | Edit the automation's schedule, or restart to recompute |
| State `Subsystem disabled` | The subsystem switch is off | [Pause, resume and switches](Administration-Jobs#pause-resume-and-switches) |
| `Run now` is refused | A gate is closed or no slot is free | [Run now](Operations-Automation#run-now) |
| Run `interrupted`, reason `process_stopped` | The application stopped during the run | [Heartbeat, shutdown and restart](Administration-Jobs-Runs#heartbeat-shutdown-and-restart) |
| Run `failure`, reason `owner_access_lost` | The owner is disabled, deleted or lost access | [Owner authority](Operations-Automation-Runs#owner-authority) |
| Run `skipped`, reason `object_busy` or `suppressed` | A user holds or recently acted on the object | [Object locks](Administration-Jobs-Runs#object-locks), [Suppression after a user acts](Administration-Jobs-Runs#suppression-after-a-user-acts) |

### Activity log exporter

| Message | Cause | Fix |
|---|---|---|
| `credential_unreadable` | The target's stored secret cannot be decrypted | Enter the secret again on the target ([Object storage](Administration-Object-Storage#re-entering-the-secret)) |
| `prefix_invalid` | The target's activity log prefix does not form a valid key | Prefix rules are on [Object storage](Administration-Object-Storage#prefixes) |
| `rule_missing` | The automation was deleted during the run | [Outcomes and reasons](Administration-Jobs-Runs#outcomes-and-reasons) |
| `owner_access_lost` | The owner of an automation with no environment is no longer an administrator | [Owner authority](Operations-Automation-Runs#owner-authority) |
| `Disabled after 5 failures` | Five failed runs of the exporter in a row | [Jobs](Administration-Jobs#pause-resume-and-switches) describes how a disabled job is enabled |

## Updater and health checker

| Symptom | Cause | Fix |
|---|---|---|
| A container is counted `held` | It used its restart budget earlier | [Release](Operations-Automation-Health-Checker#release), or wait for an automatic release |
| An unhealthy container is not restarted | It started less than `grace_seconds` ago (`start_grace`) | Wait, or lower `grace_seconds` |
| A container with a stale network is skipped, `owner_not_running` | The container it joins is not running | Start the container it joins. The checker never starts one |
| A container with a stale network is skipped, `owner_missing` | The container it joins no longer exists | Recreate the container with a current network |
| A running unhealthy container is `suppressed` | A user or another automation acted on the container or its stack inside the window | Wait for `suppression_seconds` to pass |
| A stack restart fails and the next run starts extra services | A failed start left `unstarted` services | Act on the stack, or let a later run complete |
| A stack restart is `busy` | A stack operation or a container action holds the lock for over 60 s | Run again when it ends |
| `compose_unavailable` on a stack target | The server has no Compose binary | [Compose binary](Reference-Deployment#compose-binary-location) |
| An object is refused, `credential_mismatch` | The bound set belongs to another registry address | [Credential bindings](Usage-Images-Credential-Bindings#bindings) |
| An object is refused, `credential_unavailable` | The bound set is not granted to the environment, the owner holds no grant on it, or its secret cannot be used | [Credential bindings](Usage-Images-Credential-Bindings#bindings) |
| An object is refused, `authentication_required` | The registry refused the anonymous check of a reference with no usable binding | Bind the image to a credential set ([Credential bindings](Usage-Images-Credential-Bindings#bindings)) |
| An object is refused, `private_address` | The registry or its token service is on a private network and no registry entry is granted to the environment at its address | Grant a registry entry at the registry address ([Registries](Administration-Registries#entries-a-new-instance-starts-with)) |
| An object fails, `recreate_failed` | `container-updater`: the one failed object's recreate failed, rolled back or not. The activity row carries the recreate's own reason, such as `verification_failed` | [Failures and rollback](Usage-Containers-Recreate-and-Duplicate#failures-and-rollback) |
| A Swarm service fails, `service_changed_since_review` | The service's version or image reference changed between the plan and the send. The activity row reads `changed_since_review` | [Container updater on Swarm](Operations-Automation-Container-Updater-Swarm) |
| An object fails, `update_check_failed` | The update check could not be completed | [Detection](Operations-Automation-Container-Updater#detection) |
| An object fails, `registry_runtime_missing` | The server has no registry support to check or pull with | [Registries](Administration-Registries) |
| An object is counted `held` | A refusal or a rollback holds it | [Releasing a hold](Operations-Automation-Container-Updater-Holds-and-Cleanup#releasing-a-hold) |

## Swarm stack redeploy by container-updater

Swarm stack redeploys by `container-updater` are refused before anything is sent to the cluster. A refusal changes nothing and records a failure row with its reason.

| Message | Cause | Fix |
|---|---|---|
| `pending_changes` | The stack's stored file, variables or files differ from the last deploy | [Redeploy by container-updater](Usage-Stacks-Swarm-Lifecycle#redeploy-by-container-updater) |
| `would_remove` | The redeploy would remove a replaced config or secret, or an undeclared network no service uses | [Redeploy by container-updater](Usage-Stacks-Swarm-Lifecycle#redeploy-by-container-updater) |
| `would_create` | An object the file declares is missing on the cluster | [Redeploy by container-updater](Usage-Stacks-Swarm-Lifecycle#redeploy-by-container-updater) |
| `drifted` | A service to update differs from the file in more than its image digest, for example after a scale or an edit on the service page | Redeploy the stack by hand, or edit its file |
| `unresolved` | The digest of a reference could not be looked up, so the redeploy would send a bare tag | [Redeploy by container-updater](Usage-Stacks-Swarm-Lifecycle#redeploy-by-container-updater) |
| `restricted` | The rule owner is a standard user who could not change every service of the stack, or a service uses options only administrators may set | [Redeploy by container-updater](Usage-Stacks-Swarm-Lifecycle#redeploy-by-container-updater) |
| `credential_mismatch`, `credential_unavailable` | A reference's bound credential set cannot be used. `container-updater` writes `image_update_refused` for the stack | [Redeploy by container-updater](Usage-Stacks-Swarm-Lifecycle#redeploy-by-container-updater) |
| `object_busy` | Another operation holds the stack or one of its services, configs or secrets. No failure row is written | [Redeploy by container-updater](Usage-Stacks-Swarm-Lifecycle#redeploy-by-container-updater) |

## Subpages

| Page | Content |
|---|---|
| [Form and catalogue messages](Troubleshooting-Automation-Forms) | Saving, enabling, running, deleting and adding; run now and dry run; template catalogue forms and fetch failures |
| [Notification messages](Troubleshooting-Automation-Notifications) | Delivery symptoms and error texts, channel form messages |

## See also

- [Troubleshooting](Troubleshooting#automation)
- [Automation](Operations-Automation)
- [Runs](Operations-Automation-Runs)
- [Webhooks](Operations-Webhooks)
- [Jobs](Administration-Jobs)
