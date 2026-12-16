Messages shown by container actions, the container list, stats, logs, terminals and attach, with their causes and fixes. Messages from the Docker Engine are never shown.

## Why a container turned unhealthy, restarted or exited

Administrators read the reason from the activity log. Standard users do not see the log.

1. Open the container and read `Recent activity` on the `Overview` tab. For a container that is gone, open `Activity` and filter by the environment.
2. Read the sentence of the event, then select its time to open the [event page](Administration-Activity#event-page).
3. Read `Detail`, and follow `Linked events` to what came before and after.
4. Select `Container logs around this time` for the container's own output.

| Event reads | Cause | Next step |
|---|---|---|
| `<name> is unhealthy: 3 checks failed in a row, last exit code 1` | The health check command failed | Read `Check output` and `Check command` |
| `... the last one ran out of time` | The check did not end within its timeout | Compare `Check ran for` with the timeout. Raise the timeout, or find why the service is slow |
| `... its health check is failing` | No check result could be read. `Check result missing` says why | [Health evidence](Reference-Activity-Events-Host-Changes#health-evidence) |
| `<name> was restarted by <automation> because it was unhealthy (restart 1 of 3 in 1 hour)` | An automation acted | Open `Before` for the failed check |
| `<name> was restarted because <owner>, whose network it uses, was restarted` | The containers share a network | Read the events of the owner |
| `<name> is healthy again after 24 seconds, without a restart` | The check passed again by itself | None. When it repeats, compare the check's interval, timeout and retries with the service's response time |
| `<name> is still failing and will not be restarted again` | The restart limit is used up | Fix the cause, then [release the container](Operations-Automation-Health-Checker#release) |
| `<name> stopped unexpectedly after 3 hours: exit code 137, out of memory` | The kernel ended it for memory | Raise the memory limit or reduce use |
| `<name> stopped unexpectedly`, with another exit code | The process ended by itself | Read `Docker's start error` when present, then the container's log |

| No event | Cause |
|---|---|
| The container was stopped, restarted or killed through Docker | Requested stops are not recorded as exits. An action taken in dockmin has its own event |
| It exited with code `0` | Not recorded |
| It exited or turned unhealthy more than once in 10 minutes | One event is recorded. The next carries `Repeats not recorded` ([Recording limit](Reference-Activity-Events-Host-Changes#recording-limit)) |
| dockmin was not watching the host | [Engine events](Reference-Limits-Environments#engine-events) |

To get these events as messages: [Event types](Administration-Notifications-Event-Types#containers-restarted-by-an-automation).

## Lifecycle action failures

A failure offers `Review again`. An action whose outcome is unknown may have taken effect; check the container list before repeating it.

### Single action

| Message | Cause | Fix |
|---|---|---|
| `This is the container dockmin runs in. It cannot be stopped, restarted, recreated or removed from dockmin; restart it from Administration > Instance.` | The container is the one dockmin runs in | Restart it from Administration > Instance ([Instance](Administration-Instance#restart-dockmin)) |
| `This container is busy`, followed by the holder | Another action holds the container, or a stack operation is running on its stack | Wait for the action to finish, then try again ([Busy containers](Usage-Containers-Lifecycle#busy-containers)) |
| A state message from the next table | The Engine refused the action for the container's state | See the next table |
| `The container no longer exists.` | The container was removed | See [Container list](Usage-Containers#container-list) |
| `The Docker host could not be reached.` | The connection failed or timed out | See [Troubleshooting environments](Troubleshooting-Environments) |
| `The Docker host did not answer in time. The action may still complete.` | The host did not answer in time | Check the container list before repeating the action |
| `Docker refused the action.` | The Engine rejected or failed the action | See [Troubleshooting environments](Troubleshooting-Environments) |
| `This container changed since you reviewed it; nothing was removed.` | Remove only: the name differs from the one the confirmation showed | Review again |
| `This container's configuration is too large to show.` | The container's inspect reply exceeds 4 MiB | See [Limits](Reference-Limits-Requests-and-Engine-Replies#request-limits) |
| `The request could not be read` | A force removal was posted without the force confirmation | Open `Force remove container` and confirm there |

## State messages

When the state cannot be read after a refusal, or no row below matches, the message is `The container cannot be {started|stopped|restarted|killed|paused|unpaused|removed} in its current state.`

| Message | Cause | Fix |
|---|---|---|
| `The container is paused. Unpause it first.` | `start` on a paused container | Unpause it, then start it |
| `The container is being removed.` | `start`, `stop` or `restart` on a container in state `removing` | None: the container is going away |
| `The container is dead and cannot be started.` | `start` on a dead container | See [Lifecycle actions](Usage-Containers-Lifecycle#lifecycle-actions) |
| `The container is not running.` | `kill` or `pause` on a container in state `created`, `exited` or `dead` | Choose an action offered for the state ([Lifecycle actions](Usage-Containers-Lifecycle#lifecycle-actions)) |
| `The container is already paused.` | `pause` on a paused container | Choose an action offered for the state ([Lifecycle actions](Usage-Containers-Lifecycle#lifecycle-actions)) |
| `The container is restarting. Try again once it is running.` | `pause` on a restarting container | Try again once it is running |
| `The container is not paused.` | `unpause` on a container in state `created`, `running`, `restarting`, `exited` or `dead` | Choose an action offered for the state ([Lifecycle actions](Usage-Containers-Lifecycle#lifecycle-actions)) |
| `The container is running. Stop it first, or choose to kill it first.` | `remove` on a running container | Stop it, or use `Force remove` with the kill option |
| `The container is paused. Stop it first, or choose to kill it first.` | `remove` on a paused container | Stop it, or use `Force remove` with the kill option |
| `The container is restarting. Stop it first, or choose to kill it first.` | `remove` on a restarting container | Stop it, or use `Force remove` with the kill option |
| `The container is already being removed.` | `remove` on a container in state `removing` | None: the removal is in progress |

## Batch results

A batch result row other than `Done.` shows one of these.

| Message | Cause | Fix |
|---|---|---|
| `No change was needed.` | The container was already in the requested state | None |
| `Not found, or already removed.` | The container no longer exists | Check the container list ([Container list](Usage-Containers#container-list)) |
| `You can read this container but not change it.` | The user holds read access only | See [Access control](Usage-Access-Control#roles) |
| The refusal text of dockmin's own container | The container is the one dockmin runs in. `Protected` counts as failed | [dockmin's own container](Usage-Containers#dockmins-own-container) |
| `Another action on this container is in progress.` and the holder | An action or stack operation holds the container | Wait, then review the selection again |
| A state message from the table above, or the name-changed message | The Engine refused the action for the state, or the name changed | See the tables above |
| The unreachable or outcome-unknown message | The host could not be reached or did not answer | See [Troubleshooting environments](Troubleshooting-Environments) |
| `Docker refused the action.`, the too-large message, or `The action could not be completed.` | The Engine failed the action | See [Troubleshooting environments](Troubleshooting-Environments) |
| `The volumes of a selected container changed since you reviewed them. Nothing was removed; review the selection again.` | Batch force remove: the volumes differ from the review | Review the selection again |
| `The confirmation was incomplete. Review the selection again.` | Batch force remove: a name or volume list is missing | Review the selection again |

## Container list unavailable

The list is replaced by an error titled `The environment is not reachable`, with a retry link, followed by `Check that the Docker host is running and reachable, then try again.`

| Message | Cause | Fix |
|---|---|---|
| `The Docker host could not be reached.` | The connection failed or timed out while listing | See [Troubleshooting environments](Troubleshooting-Environments) |
| `The Docker host runs an Engine API version this product does not support.` | The environment status is `version_unsupported`, or the daemon is outside the supported range | See [Troubleshooting environments](Troubleshooting-Environments) |
| `The connection details stored for this environment cannot be used.` | Stored TLS material is unreadable | See [Troubleshooting environments](Troubleshooting-Environments) |
| `The Docker host returned an unexpected response.` | Any other Engine failure | See [Troubleshooting environments](Troubleshooting-Environments) |
| `This host reports more container data than can be listed here (limit 32 MiB).` | The container list reply exceeds 32 MiB; no partial list is shown | See [Limits](Reference-Limits-Requests-and-Engine-Replies#request-limits) |
| `Health could not be read from this host. Health badges and the health filter are incomplete.` | The health requests failed while the listing succeeded | See [Troubleshooting environments](Troubleshooting-Environments) |

## Create and recreate failures

Messages of the create form, the create job, recreate blockers and rollback: [Create and recreate messages](Troubleshooting-Containers-Create-and-Recreate).

| Message | Cause | Fix |
|---|---|---|
| A refusal naming a volume | The new container joins dockmin's process, IPC or network namespace, takes its volumes, or mounts a named volume it has mounted | See [dockmin's own container](Usage-Containers#dockmins-own-container) |
| `restricted_option` on a joiner in the recreate result | A standard user may not recreate a container whose network mode is `container:` | An administrator recreates it, or an automation does ([Recreate and duplicate](Usage-Containers-Recreate-and-Duplicate#joiners-of-a-recreated-container)) |
| `Created, but its access settings could not be saved.` | The container was created and saving its resource control failed | An administrator sets its access on the container's `Access` tab ([Access control](Usage-Access-Control#access-panel)) |

## Network problems

A container that joins another container's network keeps the network of the owner's previous run. The owner's restart creates a new one, and a joiner is not given it until it restarts.

| Message | Cause | Fix |
|---|---|---|
| A container runs with only a loopback interface. It has `network_mode: container:<name>`, or `network_mode: service:<name>` in a Compose file, and the container it shares a network with restarted. The container page and the stack page show `Stale network` | The owner's restart created a new network that the joiner does not have | Restart the owner from the container page: the running containers that share its network are restarted with it ([Containers that share a network](Usage-Containers-Lifecycle#containers-that-share-a-network)). Or restart the stale container |
| `Its network belongs to <owner>, which is not running, so this container has no network. Restart <owner> to restore it; this container is restarted with it.` | The owner is not running | Start the owner, then restart the stale container |
| `<Owner> was restarted after this container started, so this container is attached to a network that no longer exists. Restart this container, or restart <owner>, which restarts this container with it.` | The owner started after this container | Restart this container, or the owner |
| `The container whose network this one shares (<owner>) no longer exists. Recreate this container so it joins a current one.` | The owner was removed or recreated under another id | Recreate the container so that it joins a current one |
| `Not restarted: restarting it is not permitted.` | The user may read the container and not change it | A user who may change it restarts it. Until then it has no network |
| `Not restarted: the container it shares a network with is not running.` | The owner exited, was removed, or was not running when the wait ended | Start the owner, then restart the stale container |
| `Not restarted: the time allowed for waiting ran out.` | The owner was not running when the shared budget ended: 90 seconds for a request, batch or API call, 600 seconds for an automation run | Restart the stale container once the owner is running |
| `Not restarted: the container it shares a network with was not restarted.` | The container it follows in the chain was not restarted | Restart the container it follows, then this one |
| `Not restarted: it joined this network after the confirmation was shown.` | The container joined after the confirmation named the chain | Restart it, or restart the owner again and confirm |
| `The containers sharing its network could not be listed, so none were restarted.` | The host's container list could not be read | Restart each container that shares the network |
| `<N> more sharing its network were not restarted, because the chain is limited.` | More than 50 joiners, or joiners more than 8 levels deep | Restart the remaining containers that share the network |
| `Not restarted, because you may not change it: <names>. It keeps a network that no longer exists until someone who may restart it does.` | The confirmation names joiners the user may read and not change | A user who may change them restarts them |
| `<N> more containers share its network and are not shown to you and will not be restarted.` | The user may not see those joiners | A user who may see and change them restarts them |
| The `container-health-checker` run counts `owner_not_running` or `owner_missing` | The container whose network the joiner uses is stopped or gone. The checker does not start it | Start the owner, which restarts its joiners, or recreate the joiner when the owner is gone ([Health checker](Operations-Automation-Health-Checker#stale-network)) |

## Terminal and attach

### Opening

| Message | Cause | Fix |
|---|---|---|
| `This is the container dockmin runs in. A terminal cannot be opened in it from dockmin.` | The container is the one dockmin runs in | See [dockmin's own container](Usage-Containers#dockmins-own-container) |
| `Only administrators may open a terminal in a container that uses {options}.` | A standard user, and a container with administrator-only options | An administrator opens the terminal ([Create](Usage-Containers-Create#options-restricted-to-administrators)) |
| `You can no longer open a terminal in this container.` | The user no longer has write access to the container, or can no longer see it | See [Access control](Usage-Access-Control#roles) |
| `The container is not running.` | The container is stopped or was removed | Start it, then open the terminal ([Lifecycle actions](Usage-Containers-Lifecycle#lifecycle-actions)) |
| `Another action on this container is in progress. Try again shortly.` | An action holds the container | Try again shortly |
| `You have 2 terminals open. Close one, then try again.` | The user's terminals are all open | Close one |
| `This server has reached its limit of open terminals. Try again shortly.` | The instance's terminals are all open | Try again shortly |
| `The terminal request was not valid. Reload the form and try again.` | The request chose a user and the caller is not an administrator | Reload the form and try again |
| `The terminal ticket is not valid or has expired.` | The terminal's ticket is missing, expired, used or bound to something else | Open a new terminal |
| `The Docker host could not be reached.` | The host could not be reached | See [Troubleshooting environments](Troubleshooting-Environments) |
| `The Docker host did not answer in time. The terminal may have started.` | The host did not answer in time | Check the container before opening another terminal |
| `JavaScript is required` | The browser has JavaScript off | Turn JavaScript on and open a new terminal |
| `The terminal could not be loaded. Reload the page, or open a new terminal.` | The terminal script could not load | Reload the page, or open a new terminal |
| A refused connection with no message | The sign-in is missing, the user holds read access only, the host is unavailable, the instance is at its request limit, or the browser's `Origin` does not name the address dockmin was reached on and is not in `DOCKMIN_TRUSTED_ORIGINS` | See [Configuration](Reference-Configuration) for `DOCKMIN_TRUSTED_ORIGINS` and [Deployment](Reference-Deployment) for the request limit |

## Terminal form errors

| Message | Cause | Fix |
|---|---|---|
| `The command is at most 1024 characters.` | The command is too long | Shorten it |
| `The command cannot contain null characters.` | The command holds a null character | Remove it |
| `The command has an unclosed quotation mark or a trailing backslash.` | The command cannot be split into words | Close the quotation mark or remove the backslash ([Command splitting](Usage-Containers-Terminal#terminal-form)) |
| `Enter the program to run.` | The command has no program | Enter the program |
| `The command has at most 64 words.` | The command has too many words | Shorten it |
| `Enter an absolute path of at most 1024 characters.` | The working directory is relative or too long | Enter an absolute path |
| `Running as another user is not available to your role.` | A standard user submitted a user | Leave the user blank |
| `Use a name or id, optionally followed by a colon and a group.` | The user is not a name or id with an optional group | Use `name`, `uid`, `name:group` or `uid:gid` |

## Attach refusals

| Message | Cause | Fix |
|---|---|---|
| `This container was not started with a terminal and open standard input, so there is nothing to attach to. Open a terminal with exec instead.` | The container has no terminal or no open standard input | Open a terminal |
| `This container closes its standard input when a session detaches, which usually stops it. Open a terminal with exec instead.` | The container sets `StdinOnce` | Open a terminal |
| `Another session is already attached to this container.` | One attach per container, across all users | Wait for the other session to end |

## Terminal session endings

| Message | Cause | Fix |
|---|---|---|
| `The process exited with code {N}.` and `[Process exited with code {N}]` in the terminal | The exec process exited | Open a new terminal |
| `The session detached from the container.` | An attach session detached, or an exec process did not exit | Open a new terminal |
| `The session ended, but the command may still be running in the container.` | An exec process outlived the session | Open a new terminal and stop it, or stop the container ([Processes that outlive a terminal](Usage-Containers-Terminal#processes-that-outlive-a-terminal)) |
| `The container stopped.` | The container stopped | Start it |
| `The terminal was closed after 15 minutes without input.` | The idle limit | Type within 15 minutes ([Session endings](Usage-Containers-Terminal#session-endings)) |
| `The terminal was closed at the four hour session limit.` | The session length limit | Open a new terminal |
| `Your access to this container ended, so the terminal was closed.` | The user signed out, was disabled, lost administrator or write access, or the sign-in ended | See [Access control](Usage-Access-Control#roles) |
| `Your access to this container could not be confirmed, so the terminal was closed.` | Three access checks in a row could not be completed | Open a new terminal |
| `Your sign-in expired.` | The browser session expired | Sign in again |
| `The connection to the Docker host was closed.` | dockmin closed its connection to the host | See [Troubleshooting environments](Troubleshooting-Environments) |
| `The Docker host reported an error and the terminal was closed.` | The host reported an error or the stream failed | See [Troubleshooting environments](Troubleshooting-Environments) |
| `The terminal was closed after an unexpected message.` | The browser sent a malformed or oversized message | Open a new terminal |
| `The terminal could not connect. Open a new terminal, or sign in again if your session ended.` | The connection never opened | Open a new terminal, or sign in again |
| `The terminal session ended.` | The connection closed normally | None |
| `The connection to dockmin was lost.` | The connection dropped | Open a new terminal |
| `The connection was refused. Open a new terminal to get a fresh ticket.` | The connection was refused | Open a new terminal |
| `A message was too large and the terminal was closed.` | A message exceeded the size limit | Open a new terminal; see [Limits](Reference-Limits-Containers) |
| `The server reported an error and closed the terminal.` | The server failed | Open a new terminal |
| `No terminal is free. Close one of your open terminals, then try again.` | The terminal limit was reached | Close one of your open terminals |
| `The terminal was closed.` | Any other close | Open a new terminal |

## Stats and logs

| Message | Cause | Fix |
|---|---|---|
| `The container is not running, so there are no readings to show.` | The Stats tab of a stopped container | Start the container |
| `Stats are no longer available.` | The stats stream was refused or ended for good | Use `Take another reading` |
| `Readings are not available` | The host is unavailable or the container is too large | See [Troubleshooting environments](Troubleshooting-Environments) |
| `Too many live views are open` | The user or the instance has all its live views open: stats, log streams, log downloads and recent-lines reads share them | Leave a tab that shows stats or follows logs, then try again ([Limits](Reference-Limits-Containers)) |
| `Logs are no longer available.` | The host failed or its reply was too large while following | See [Troubleshooting environments](Troubleshooting-Environments) |
| `Logs are not available` | The host failed before the first line, so there is no output or file | See [Troubleshooting environments](Troubleshooting-Environments) |
| `Choose a number of lines from 0 to {maximum}.` | The newest-lines value is out of range | Enter a number in range |
| `Enter a date and time such as 2026-10-19T14:30 (UTC), or a duration such as 15m.` | Since or Until is not a time value | Use a time value ([Log selection](Usage-Containers-Logs-and-Stats#log-selection)) |
| `Until must be after since.` | The range is empty | Set Until after Since |
| `The filter is at most 128 characters of plain text.` | The filter is too long | Shorten it |
| `Select at least one of stdout and stderr.` | Neither stream is on | Select a stream |
| `Choose text or ndjson.` | The download format is neither | Use `Download text` or `Download NDJSON` |
| `This container has written no output in the selected range.` | The selection matches no lines | Widen the range ([Log selection](Usage-Containers-Logs-and-Stats#log-selection)) |

## Subpages

| Page | Content |
|---|---|
| [Create and recreate messages](Troubleshooting-Containers-Create-and-Recreate) | Pull, create results, recreate blockers, failures and rollback, joiners of a recreated container |
| [Network messages](Troubleshooting-Containers-Networks) | Network list, create, attach, detach, remove, busy, prune |
| [Volume messages](Troubleshooting-Containers-Volumes) | Volume list, create, remove, bulk removal, prune, owner assignment |

## See also

- [Containers](Usage-Containers)
- [Lifecycle actions](Usage-Containers-Lifecycle)
- [Terminal](Usage-Containers-Terminal)
- [Logs and stats](Usage-Containers-Logs-and-Stats)
- [Troubleshooting environments](Troubleshooting-Environments)
- [Troubleshooting](Troubleshooting)
