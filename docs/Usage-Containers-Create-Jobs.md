A create, duplicate or recreate that pulls an image runs as a job with its own page. One that does not pull runs in the request.

## Image pull

| Policy | Effect |
|---|---|
| `missing` | Pulls only when the image is not on the host. Default |
| `always` | Pulls before every create |
| `never` | Never pulls. The create is refused with `The image is not on this host.` beside the image field when the image is absent |

- A failed pull ends the job as `Failed` with `The image could not be pulled.` The registry's text is never shown.
- The review states whether the image will be pulled first, and offers the credential sets for it.
- `Create container` on a review that pulls opens the job page.

### Credential sets for a pull

| Item | Value |
|---|---|
| Where it is offered | The Image section of the form once an image is named; the review section `Credential set for the pull`; the confirmation of a [recreate](Usage-Containers-Recreate-and-Duplicate#recreate) |
| Pull policy `Never pull` | The picker is replaced by `The image is not pulled, so no credential set is used.` |
| Choices | `Anonymous (no credentials)` and every credential set whose address equals the image's registry address and that the user may use ([Registries](Administration-Registries-Access#the-credential-picker)) |
| No set for the registry | `Anonymous (no credentials)` is shown as text, with no control |
| Preselected | The bound set. With no binding or a `credential_missing` binding, the set marked default for the registry address, else `Anonymous` |
| Recreate confirmation | Preselects as set out in [Which set a pull uses](Usage-Images-Credential-Bindings#which-set-a-pull-uses) |
| Decision | The choice submitted is the explicit choice of [Which set a pull uses](Usage-Images-Credential-Bindings#which-set-a-pull-uses). Nothing else is tried: a failed pull is reported and no other set is used |
| Used | Only when a pull happens: the policy is `always`, or `missing` and the image is absent |
| Carried | `Back to edit` keeps the choice |
| Link | `pull the image on its own page` pulls with a progress page; the create then finds the image present |

- Changing the image field fetches the picker for the new image without a page load.
- An administrator who picks a set other than the bound one changes the binding. One who picks `Anonymous` removes it.
- A standard user facing a binding that names a set sees only the bound option and cannot change it.
- The reference is bound to the set used. A pull with `Anonymous` writes no binding. The binding is written together with the container's access control, and the reference is held against other actions from the choice to the binding.
- A bound set that is no longer granted to the user, or whose secret cannot be read, is found when the pull starts and fails the create.

| Message | Cause | Shown |
|---|---|---|
| `Choose which credential set to pull with.` | Several sets fit and none was chosen | Beside the choice |
| `That credential set is for a different registry.` | The chosen set is for another registry | Beside the choice |
| `Choose one of the listed credential sets.` | The value is neither `anonymous` nor a set id | Beside the choice |
| `Only an administrator can change which credential set this image uses.` | A standard user would change an existing binding | Beside the choice |
| `That registry credential set is not available here.` | The chosen set is not available | Above the review |

A refusal re-renders the review with every value kept.

## Review

| Section | Content |
|---|---|
| Container | Environment, image, name (`Assigned by Docker` when blank), pull, whether the container is started |
| Command | Command, entrypoint, working directory, user |
| Environment | One line per variable. Variables with secret-named names show `Value hidden` |
| Labels | Key and value |
| Ports | Published mappings as `host → container/protocol`, and `Publish all exposed ports` |
| Volumes and mounts | `volume`, `bind` and `tmpfs` mounts with target and read-only |
| Network | Mode, and each network with aliases and IPv4 address |
| Restart policy | Policy and maximum retries |
| Resources | CPUs, CPU shares, memory, swap, PIDs, shared memory |
| Health check | `disabled`, or the command, durations and retries |
| Logging | Driver and options |
| DNS and hosts | DNS servers, search domains, DNS options, extra hosts |
| Runtime and security | Init process, privileged, dropped and added capabilities, devices, runtime, host PID and IPC namespaces |

- A section with no values is omitted.
- Administrators see `Administrator options in use` with the [restricted options](Usage-Containers-Create#options-restricted-to-administrators) the configuration uses.
- Buttons: `Create container`, `Back to edit` (every value kept), `Cancel`.

## Create results

| Result | Message | Shown |
|---|---|---|
| Invalid field | The field's message | Beside the field |
| Restricted option (standard user) | `Only administrators may use {option}.` | Beside the field |
| Image absent with `never` | `The image is not on this host.` | Image field |
| Name taken | `A container with this name already exists.` | Name field |
| The image or a volume the container uses is held by another action | `{Who} started a {action} on the image or volume this container uses {N} seconds ago and it has not finished. Wait for it to complete, then try again.` The holder is named as in [Busy containers](Usage-Containers-Lifecycle#busy-containers) | The review page |
| Another refused value with no field of its own | The refusal text | Banner `Check the container's configuration` |
| A volume changed while the container was being created (standard users) | `A volume changed while the container was being created. The container was not kept.` | Banner `Docker refused this configuration` |
| Job limit reached ([Limits](Reference-Limits-Automation-and-Jobs#transfer-jobs)) | `You have 2 transfers running. Wait for one to finish.` or `This server is running as many transfers as it allows. Try again shortly.` | The review page |
| Docker refused the configuration | `Docker refused this configuration.` | Banner |
| Host unavailable | The host message ([Troubleshooting environments](Troubleshooting-Environments)) | Banner `The container was not created` |
| Host did not answer in time | `The Docker host did not answer in time. The action may still complete.` | Banner `The result of the request is not known`; check the container list before submitting again |

Docker's own error text is shown only to administrators, under the message, in a block headed `Docker said`:

| Item | Behaviour |
|---|---|
| Where | The create and duplicate form banner, the recreate result page and the [job page](#job-page), when Docker refuses the configuration |
| Who | Administrators. A standard user sees the message in the table above only |
| When | Only when the Engine refused the request as invalid or for a missing object and sent a message |
| Text | Scrubbed of secrets, control characters removed, reduced to one line, cut to 300 characters |
| Not recorded | Not part of the error message, any log line or the activity row |

## Job page

| Operation | Runs as a job when | Otherwise |
|---|---|---|
| Create, duplicate | The image will be pulled: pull policy `always`, or `missing` with the image absent | The request creates the container and opens it |
| Recreate from the web | `Pull the image again first` is ticked | The request recreates the container and opens the new one |
| Recreate through the JSON API | Never. The request waits for the pull and the recreate, and answers when both are done | |
| Recreate by `container-updater` | Never. It does not pull | |

- A refusal at the start shows the form (create) or the confirmation (recreate) in place, with the message of [Create results](#create-results) or [Failures and rollback](Usage-Containers-Recreate-and-Duplicate#failures-and-rollback). Otherwise the job starts and its page opens.
- The job validates and authorises again when it starts. A change since the submission ends the job as `Failed` with the message of the failure.
- A job continues when the page is closed.

![Job page of a create that pulled the image](images/Usage-Containers-4.webp)

| Item | Content |
|---|---|
| State | `Running`, `Succeeded`, `Failed` or `Cancelled`, and the image reference (create) or the container name (recreate) |
| Pull | The [layer progress](Usage-Images#pull-and-push-jobs) of the pull, from the pull step on |
| Steps | Each is `pending`, `in progress`, `done` or `stopped`. A step not reached is listed while the job runs and omitted once it has ended |
| Success | The notices of the synchronous result ([Create](Usage-Containers-Create#create-a-container), [Result](Usage-Containers-Recreate-and-Duplicate#result)), and a `View container` link to the new container |
| Failure | The failure's message. `Docker said` shows Docker's own text when an administrator started the job. After an unknown outcome: `Check the container list before trying again. The host may have changed.` |
| Cancelled | The state `Cancelled`, the message of [Cancel a job](#cancel-a-job), and `(cancelled)` on the pull step |

| Operation | Steps |
|---|---|
| Create | `Pull the image`, `Create the container`, `Start the container` |
| Recreate | `Pull the image`, `Stop the container`, `Set the original aside`, `Create the container`, `Start the container`, `Check that the new container runs`, `Restore the original container` |

- `Stop the container` is not listed when the original was not running.
- `Restore the original container` is listed only when a rollback happened ([Failures and rollback](Usage-Containers-Recreate-and-Duplicate#failures-and-rollback)).
- `Check that the new container runs` is listed only for a recreate that verifies the new container. A recreate started by a user has no verification, so a user's job never lists it.
- The page follows the job live. `Too many live views are open` appears when no slot is free.

## Cancel a job

| Item | Rule |
|---|---|
| Who | The user who started the job. Administrators |
| When | Only while the pull step is running. `Cancel pull` is shown only then. A cancel at any other time changes nothing |
| After the pull | The create or recreate runs to its end and cannot be cancelled |
| Effect on a create | The pull stops and no container is created. `The pull was cancelled. No container was created.` |
| Effect on a recreate | The pull stops and the container is not changed. `The pull was cancelled. The container was not changed.` |

- A job still pulling when the server shuts down is recorded as interrupted in the activity log
- The activity row of a cancelled job carries the message `The pull was cancelled before the container was created.` or `…recreated.`

## Job visibility and retention

| Item | Rule |
|---|---|
| Visible to | The user who started the job. Administrators |
| Other users | The page, the live view and the cancel answer as for an unknown job |
| Other job ids | A job id of another environment, or of an image pull or push, is unknown to these pages. A container job id is unknown to the image pages |
| Retention | As for [pull and push jobs](Usage-Images#pull-and-push-jobs): finished jobs for 15 minutes, at most 64, held in memory. A restart loses them, and the page is then unknown |

## See also

- [Create a container](Usage-Containers-Create)
- [Recreate and duplicate](Usage-Containers-Recreate-and-Duplicate)
- [Images](Usage-Images#pull-and-push-jobs)
- [Limits](Reference-Limits-Automation-and-Jobs#transfer-jobs)
- [Credential bindings](Usage-Images-Credential-Bindings)
- [Troubleshooting containers](Troubleshooting-Containers#create-and-recreate-failures)
