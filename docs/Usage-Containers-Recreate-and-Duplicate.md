Duplicate opens the create form prefilled from an existing container. Recreate replaces a container with a new one built from its own configuration.

## Duplicate

1. Select `Duplicate` on a list row or on the container page.
2. Read the panel `Not carried over from the source`. It lists what the form did not copy.
3. Edit the form, then continue as for [Create](Usage-Containers-Create#create-a-container).

- The `Duplicate` button is on each list row and on the container page for users who may create in the environment.
- Needs permission to create in the environment, and read access to the source.
- Submitting the form is a create.
- Values identical to the source image's own defaults are not copied; the duplicate follows the image.

| Field | Value |
|---|---|
| Image | The source's image reference. The source's first image tag when it was created from a bare image id |
| Pull policy | `missing` |
| Name | Blank. The placeholder is `{source name}-copy`, at most 128 characters. A blank name leaves the name to Docker |
| Start | Ticked |
| Networks, source on a network other than the default bridge | Mode `networks`, with each attached network, primary first, its aliases (the source's short-id alias excluded) and its IPv4 address |
| Networks, other modes | Mode `none` is copied. Mode `host` is copied for administrators only |
| Named volumes | Referenced by name. The duplicate uses the source's volume |
| Anonymous volumes | A new, empty anonymous volume at the same target. The notice lists the targets |

Never copied, for any role:

| Item | Notice |
|---|---|
| Labels whose key starts with `com.docker.compose.`, `com.docker.stack.` or `com.docker.swarm.` | `Not copied, a duplicate is not a member of a stack: {keys}.` |
| Settings the form has no field for: exposed ports without a host binding, volume options, tmpfs options other than size, attachment driver options and links, other Engine settings | `Not copied, this form cannot set them: {names}.` |
| Values the form would refuse | `Not copied, the values are not valid in this form: {names}.` |
| An exec-form health check command | Converted to shell form. `Converted to the form this page uses: health check command (exec form to shell form).` |

By role:

| Item | Administrators | Standard users |
|---|---|---|
| Environment variables | Copied | Withheld |
| Command, entrypoint | Copied | Withheld |
| Health check command | Copied | Withheld. The mode and timings stay; the form asks for the command again |
| Label values with a secret-named key or an embedded secret | Copied | Blanked |
| Host bind mounts | Copied | Not copied |
| Every other [restricted option](Usage-Containers-Create#options-restricted-to-administrators), including log drivers and log options outside the allowed set | Copied | Not copied |

| Notice | Items |
|---|---|
| `Withheld from your view and not copied: {items}.` | `command`, `entrypoint`, `environment variables`, `health check command`, `values of labels with sensitive names` |
| `Not copied, only administrators may set them: {items}.` | The restricted uses ([table](Usage-Containers-Create#options-restricted-to-administrators)) |

The notices appear in the panel `Not carried over from the source`.

## Recreate

1. Select `Recreate` on a list row or on the container page.
2. Read the confirmation. It names the container, short id, image, state and environment, and lists the steps, the volumes and networks kept, and any blockers. Nothing has changed.
3. Tick `Pull the image again first` to fetch the current image. Choose the credential set when the confirmation offers one.
4. Select `Recreate container`. Without the pull, the request runs the recreate and opens the new container with notices. With the pull, a [job page](Usage-Containers-Create-Jobs#job-page) opens.
5. If the result names a rollback or an unknown outcome, see [Failures and rollback](#failures-and-rollback) and [Troubleshooting containers](Troubleshooting-Containers#create-and-recreate-failures).

The new container has a new id and the same name. The `Recreate` button is on each list row and on the container page for users with write access.

| Item | Rule |
|---|---|
| Access | Write access. Standard users may not recreate on a local socket environment |
| Restrictions | A standard user is refused when the container's configuration uses a [restricted option](Usage-Containers-Create#options-restricted-to-administrators). The confirmation lists them and offers no button |
| Pull | Checkbox `Pull the image again first`, offered unless the container was created from a bare image id |
| Credential set | The confirmation offers the [credential sets](Usage-Containers-Create-Jobs#image-pull). The choice is used only when the box is ticked |
| Job | A recreate with the box ticked runs as a [job](Usage-Containers-Create-Jobs#job-page). Without it the request runs the recreate and waits |
| Name binding | The confirmation binds the container's name. If the name differs when the recreate runs, nothing changes: `This container changed since you reviewed it; nothing was recreated.` |
| Busy | The container is held for the whole operation ([Busy containers](Usage-Containers-Lifecycle#busy-containers)). The new container is held from its creation to the end |
| Closed browser | The operation continues on the server. The activity row is written when it settles. A job's page can be opened again while the server holds the job ([retention](Usage-Containers-Create-Jobs#job-visibility-and-retention)) |
| JSON API | The restrictions apply to the configuration sent to Docker, whatever the route |

### Steps

| Order | Step | When | If it fails |
|---|---|---|---|
| 1 | Check the name, the blockers and the restrictions | Always | Nothing has changed |
| 2 | Pull the image | `pull` requested | Nothing has changed. `The image could not be pulled. The original container was not changed.` A job ends `Failed` with the same message and can be [cancelled](Usage-Containers-Create-Jobs#cancel-a-job) during this step |
| 3 | Stop the original, waiting out its stop timeout | The container is `running`, `paused` or `restarting` | Nothing has changed |
| 4 | Rename the original to `{name}-recreating-{12-character id}` | Always | Rolled back |
| 5 | Create the new container under the original name | Always | Rolled back |
| 6 | Start the new container | The original was `running`, `paused` or `restarting`. A stopped original leaves the new container stopped | Rolled back |
| 7 | Remove the original, without force and without its volumes | Always | The recreate stands; the original is kept ([Original kept](#original-kept)) |
| 8 | Move the access control | Always | [Access control](#access-control) |
| 9 | Compare the old and new configuration | Always | The change reads `Not determined: the new container could not be read` |

## Preserved and dropped settings

| Preserved | Detail |
|---|---|
| Configuration | Every setting the Engine reports for the container, except the items below. Labels are kept, stack labels included |
| Named volumes | By name. The data stays attached |
| Anonymous volumes | By their generated name, at the same target, read-only flag kept. The data stays attached |
| Bind mounts, tmpfs | As configured |
| Network attachments | Every attached network, with its IP configuration, aliases, links, driver options and gateway priority. The modes `host`, `none` and `container:` are kept as modes and list no attachments |
| Access control | Moved to the new container |

| Dropped | Detail |
|---|---|
| Generated hostname | A hostname equal to the original's 12-character id. An explicit hostname is kept. A container sharing another's network keeps neither hostname nor domain name |
| MAC address | Not copied |
| Aliases equal to the original's short or full id | Not copied |
| Container ID file | Not copied |
| Settings equal to the original image's defaults | Not sent. The new container takes the image's values, so a pulled image's new defaults apply. Covers environment entries, labels, exposed ports, volume declarations, command, entrypoint, working directory, user, health check, stop signal and shell |
| The default masked and read-only path lists | Not sent. The daemon's defaults apply |
| Log configuration equal to the daemon's default, and a host cgroup namespace on cgroup v1 | Not sent, for standard users. The daemon's defaults apply |

When the original image is no longer on the host, nothing is subtracted: the image's values are copied as explicit settings and do not follow a newer image. The confirmation says so.

## Blockers

A container with any of these cannot be recreated. The message joins the messages below with a space.

| Message | Condition |
|---|---|
| `This container has more label data than can be preserved.` | Its labels exceeded the label budget ([Containers](Usage-Containers#container-list)) |
| `This container is managed by a Swarm service.` | It carries the label `com.docker.swarm.service.id` |
| `This container is removed when it stops, so there is nothing to roll back to.` | Auto-remove is set |
| `This container was created from an image id, which cannot be pulled.` | `pull` requested and the image reference is a bare image id |
| `This container's name is 64 hexadecimal digits, which Docker reads as an id.` | The name is 64 lower-case hexadecimal digits |

## Failures and rollback

| Situation | Result | Message |
|---|---|---|
| Container gone | Nothing changed | `The container no longer exists.` |
| State conflict while stopping | Nothing changed | `The container cannot be recreated in its current state.` |
| Engine refused the stop, or failed it and the container still runs | Nothing changed | `Docker refused to recreate the container; nothing was changed.` |
| Host unreachable before any change | Nothing changed | `The Docker host could not be reached.` |
| Rename, create or start failed | Rollback | `Docker could not recreate the container. The original container was restored.` |
| Create failed, image missing | Rollback | `The image is no longer on this host. The original container was restored.` |
| Create failed, another referenced object missing | Rollback | `Something the container's configuration refers to is no longer on this host. The original container was restored.` |
| Host unreachable during rename, create or start | Rollback | `The Docker host could not be reached.` |
| Rollback failed | The original is kept under the name in the message | `Docker could not recreate the container and the original could not be restored. The original is kept as {name}.` |
| A step timed out, and the host then showed a certain state | Rollback | `The Docker host did not answer in time. The original container was restored.` |
| A step timed out, and the state stayed uncertain | Nothing more is changed | `The Docker host did not answer in time, so the state of {name} is unknown.` followed by `Left on the host:` and the name, id and state of the original and the new container |

- Rollback removes the new container if it exists (forced), renames the original back, and starts the original if the recreate stopped it.
- An unknown result shows `The result of the recreate is not known` and the instruction to check the container list.
- A failure that left the container unchanged or rolled back offers `Review again`.

### Original kept

When the last step fails, the recreate succeeds and the original stays on the host, stopped if it was running, under `{name}-recreating-{12-character id}`.

| Outcome | Notice |
|---|---|
| Removal refused or failed | `The original container was not removed. It is still on the host under a name containing -recreating-. Remove it when it is no longer needed.` |
| Removal refused or failed, original had a control | The same notice, which adds `, with the same access settings as the new container` |
| Removal timed out | `Docker did not confirm whether the original container was removed. Check the container list.` |

### Access control

| Situation | Result |
|---|---|
| Original removed | The control, its owner and its grants move to the new container |
| Original kept | The new container receives a copy. The original keeps its own |
| Moving or copying fails | The new container is made visible to administrators only. The page shows `Recreated, but its access settings could not be moved. An administrator can review them on its Access tab.` |

## Interrupted recreates

A recreate whose step got no answer, whose rollback got none, or that was cut off with dockmin is settled by reading the host.

| Item | Rule |
|---|---|
| Read | The original by its id, the new container by its recorded id, and whatever carries the original name and the renamed name |
| Certain | Two identical complete readings in a row, 2 s apart |
| Time | Readings repeat for up to 60 s. Each step taken is confirmed by new readings |
| May be done | Start the original, rename it back, and remove the new container by the id this recreate recorded |
| Never done | Removing a container found by name, and starting the new container |

### Within the recreate

| Found | Done | Result |
|---|---|---|
| Original stopped under its own name | Started if the recreate stopped it | Restored |
| Original under the renamed name, the original name free | Renamed back and started | Restored |
| Original under the renamed name, the recorded new container under the original name, not verified | New container removed, original renamed back and started | Restored |
| The original name taken by another container, a container renamed, a stop that can still arrive, or no answer | Nothing | Reported |

### Later

| When | What is settled |
|---|---|
| A start of dockmin | Every recreate left open. Its containers are held until then ([Busy containers](Usage-Containers-Lifecycle#busy-containers)) |
| Every 5 minutes, for environments that are reachable | The same |
| The next run of the automation that started it | What that automation left open in the environment. A dry run and report mode settle nothing |

A running container is never removed, stopped or renamed. Something is changed only when all of these hold:

- No user and no other automation acted on either container or its stack since the recreate began.
- The access control of the original has not changed, and the new container has none.
- The user is enabled and may still write to the original. For an automation: it is enabled and not paused, and its owner may.
- The recreate began at most 6 days ago.
- The original stopped within its stop timeout plus 10 s of the recreate's stop, and has not started since. An unlimited stop timeout never qualifies.
- The new container never started, or ran only within 60 s of the recreate's own start.

| Found | Done | Result |
|---|---|---|
| New container running, original still there | Nothing. Remove the one that is not needed | Reported |
| New container verified before the cut, or the original gone | Nothing. The access control moves to the new container, or is copied when the original is still there | Recreated |
| Original running under its own name | Nothing | Restored |
| All conditions hold | New container removed, original renamed back and started | Restored |
| Any other state | Nothing | Reported |
| No answer from the host | Nothing | Tried again later |

- Each ends with one event, under the user or the automation that started the recreate ([Events](Reference-Activity-Events-Containers#recreate)). A finding already reported is not written again.
- The event names a container that took the original name. The message of the recreate only says that the name is taken.
- The event names containers that still join the network of a replaced original. They are not recreated.
- A backup holds no open recreate.
- When a step got no answer, the host is read once more at least 2 minutes after the recreate ended, also when the original was restored. A second event is written only when the state has changed and nobody else acted on the container.
- A stop by hand outside dockmin within the original's stop timeout plus 10 s of the recreate's own stop cannot be told apart from it. The original is started again. A stop through dockmin is recognised at any time.

## Result

A successful recreate opens the new container with these notices. A recreate that runs as a job shows the same notices, and a `View container` link, on its job page.

| Notice | Condition |
|---|---|
| `Container recreated and started.` | The new container was started |
| `Container recreated. It was left stopped, as the original was.` | The original was not running |
| `The image was pulled again.` | Appended when the image was pulled |
| `Changed: {categories}.` | The categories below, separated by `; ` |

| Shown as | Compared between the original and the new container |
|---|---|
| Image | The image id |
| Command | Command |
| Entrypoint | Entrypoint |
| Environment variables | Environment variables |
| Labels | Labels |
| Ports | Exposed ports, port bindings, publish-all |
| Mounts | Mounts and tmpfs |
| Networks | Attachments with aliases and IP configuration, network mode |
| Restart policy | Restart policy |
| Resources | Memory, swap, CPU, PIDs, shared memory, block I/O weight, ulimits, OOM settings |
| Health check | Health check |
| User | User |
| Working directory | Working directory |
| Logging | Log configuration |
| Other settings | Any other setting that differs, including an explicit hostname |
| No configuration changed | Nothing differs |
| Not determined: the new container could not be read | The new container could not be read |

Only category names are shown. No value is.

## Joiners of a recreated container

A recreate gives the container a new id, so each container that joined its network follows it. This applies to a recreate from the container page, the JSON API and `container-updater`.

| Joiner | Handling |
|---|---|
| Network mode `container:<old id>` (full id, or a prefix of at least 12 characters) | Recreated with its network mode `container:<new id>`. One that was stopped is recreated and left stopped |
| Network mode `container:<name>` | Restarted when running. A stopped one is left alone |
| Managed by Compose (`com.docker.compose.project` label) | Not recreated. Its stack is updated instead |
| Joiner of a recreated joiner | Followed the same way, after it, to 50 joiners and 8 levels. The rest are counted as omitted and not changed |

| Item | Behaviour |
|---|---|
| Access | Each joiner is checked as the recreated container is: write access for a user, the automation owner's access for an automation. A joiner the actor cannot see is skipped unnamed |
| Restrictions | A standard user's recreate of a joiner whose network mode is `container:` fails, because that mode is a [restricted option](Usage-Containers-Create#options-restricted-to-administrators). The JSON API recreates joiners with the same restrictions as any recreate |
| Order | Joiners are changed after the new container exists. A running joiner waits until the container it follows is running, and healthy when it has a health check |
| Wait | 90 seconds for a web request or API call, 600 seconds for an automation run |
| Confirmation | Lists the chain under `Containers sharing its network`: `is recreated on the new container`, `is restarted`, or `is not changed, because Compose manages it` |
| Confirmation, joiners not changed | A joiner the user may not change is named under `Not changed, because you may not change it`. Hidden and omitted joiners are counted |
| Joined later | Only the joiners listed are changed. One that joined after the confirmation is not changed: `It joined this network after the confirmation was shown.` |
| JSON API | No confirmation. Every joiner found is followed |
| Failure | A joiner that cannot be changed is reported and does not undo the recreate. Its own joiners are not followed |
| Notices | `Containers sharing its network: <N> recreated, <M> restarted.` and `<N> sharing its network could not be brought onto it and <M> more were left out because the chain is limited. The activity log lists each.` |

| Joiner not changed | Message |
|---|---|
| Managed by Compose | `Compose manages this container; update its stack to recreate it.` |
| The container it follows is not running | `The container it shares a network with is not running.` |
| The wait ran out | `The time allowed for waiting on the container it follows ran out.` |
| The actor may read it and not change it | `Changing it is not permitted.` |
| The host could not be reached to wait | `The host could not be reached to wait for the container it follows.` |
| The joiners could not be listed | No message. The container whose joiners could not be read is reported as failed in the response |
| Another action holds it | No message. For an automation the run reports a skip |
| Its recreate or restart failed | The message of [Failures and rollback](#failures-and-rollback) |

## Recreate by container-updater

`container-updater` recreates a container through the same operation, with these differences ([Automation](Operations-Automation-Container-Updater#standalone-containers)).

| Item | Rule |
|---|---|
| Actor | The subsystem, with the automation and the run |
| Access | The automation owner's: write access to the container, checked again at the recreate. The owner's role selects the [restrictions](Usage-Containers-Create#options-restricted-to-administrators) and the [volume and network checks](Usage-Containers-Create#volumes-and-networks) |
| Pull | Never. The image already on the host is used |
| Joiners | As for [joiners of a recreated container](#joiners-of-a-recreated-container). A joiner recreated by the updater is verified as the updater verifies its own recreate. A joiner that cannot be changed fails the object and is reported |
| Name binding | The name read when the container was examined |
| Container state | Only a `running` container. Any other state is refused before anything changes, and no activity row is written |
| Verification | Between step 6 and step 7. The original is removed only if the new container passes ([Verification and rollback](Operations-Automation-Container-Updater#verification-and-rollback)) |
| Failed verification | The new container is removed (forced), the original is renamed back and started. Rolled back |
| Lock wait | The type's lock wait, 60 seconds |

## See also

- [Containers](Usage-Containers)
- [Create a container](Usage-Containers-Create)
- [Create jobs](Usage-Containers-Create-Jobs)
- [Container lifecycle](Usage-Containers-Lifecycle)
- [Container updater](Operations-Automation-Container-Updater)
- [Troubleshooting containers](Troubleshooting-Containers#create-and-recreate-failures)
