Messages shown by the volume pages: list, create, remove, bulk removal, prune and owner assignment, with their causes and fixes. Messages from the Docker Engine are never shown to standard users; an administrator also sees `Docker said` with the Engine's text.

## Volume list and create

### Volume list

| Message | Cause | Fix |
|---|---|---|
| `This host reports more volume data than can be listed here (limit 16 MiB).` | The host's volume list exceeds 16 MiB. No partial list is shown | [Volume list](Usage-Volumes#volume-list) |
| The host message of a failed list read | The host is unreachable, unsupported, refused credentials or failed | [Troubleshooting-Environments](Troubleshooting-Environments) |

### Create

| Message | Cause | Fix |
|---|---|---|
| `Only administrators can choose a volume driver.` | A standard user set a driver | [Create](Usage-Volumes#create) |
| `Only administrators can set the option <key>.` | A standard user set a driver option | [Create](Usage-Volumes#create) |
| `A volume with this name already exists.` | The name is taken. dockmin never adopts an existing volume | [Create](Usage-Volumes#create) |
| `This label is set by Docker.` | The label `com.docker.volume.anonymous` was entered | [Create](Usage-Volumes#create) |
| `Docker refused this volume configuration.` | Docker refused the driver, options or labels. An administrator also sees `Docker said` with Docker's text | [Create](Usage-Volumes#create) |
| `The Docker host did not answer in time. The action may still complete.` | The host did not answer | Check the volume list before submitting again |
| `A volume with this name appeared just before the request. It was left as it is and no ownership was recorded for it.` | A volume of the name with different settings appeared between the check and the create | [Create](Usage-Volumes#create) |
| The host message | The host is unavailable | [Troubleshooting-Environments](Troubleshooting-Environments) |

## Remove

### Remove one volume

| Message | Cause | Fix |
|---|---|---|
| `The volume is used by one or more containers.` | A container in any state mounts the volume | [Remove](Usage-Volumes#remove) |
| `This volume changed since you reviewed it; nothing was changed.` | The creation time or use count differs from the confirmation | Choose `Review again` |
| `The volume no longer exists.` | The volume was removed elsewhere | [Remove](Usage-Volumes#remove) |
| `Docker refused the action.` | Docker refused the removal | Read `Docker said` as an administrator |
| `The volume {name} is mounted in the container dockmin runs in. It cannot be removed from dockmin.` | The volume is mounted by dockmin's own container | [Remove](Usage-Volumes#remove) |
| `{Who} started a {action} on it {N} seconds ago and it has not finished. Wait for it to complete, then try again.` | Another action holds the volume | Wait for it to complete, then try again |

### Remove with its containers

| Message | Cause | Fix |
|---|---|---|
| `Containers that are running must be stopped first.` | A using container is `running`, `paused` or `restarting` | Stop the containers listed |
| `More than 25 containers use this volume.` | The force path covers at most 25 containers | [Remove with its containers](Usage-Volumes#remove) |
| `This volume changed since you reviewed it; nothing was changed.` | The containers, their names or the creation time differ from the confirmation | Choose `Review again` |
| The page counts the containers and names none | The user cannot change a using container | [Remove with its containers](Usage-Volumes#remove) |

## Bulk removal and prune

### Bulk removal

| Message | Cause | Fix |
|---|---|---|
| `Select at least one volume.` | No volume was ticked | [Bulk removal](Usage-Volumes#bulk-removal) |
| `Select at most 25 volumes.` | More than 25 were ticked | [Bulk removal](Usage-Volumes#bulk-removal) |
| `In use by a container. Stop and remove the container first.` | A container mounts the volume | Stop and remove the container first |
| `Another action on this volume is in progress.` | The volume is busy | [Bulk removal](Usage-Volumes#bulk-removal) |
| `Not found, or already removed.` | The volume is gone | [Bulk removal](Usage-Volumes#bulk-removal) |
| `You can read this volume but not change it.` | Read access only | [Bulk removal](Usage-Volumes#bulk-removal) |
| `The volume could not be removed.` | The removal failed | [Bulk removal](Usage-Volumes#bulk-removal) |

### Prune

| Message | Cause | Fix |
|---|---|---|
| `Select between 1 and 100 volumes.` | The posted list has none or more than 100 volumes | [Prune](Usage-Volumes#prune) |
| `Choose anonymous or all.` | The mode is neither | [Prune](Usage-Volumes#prune) |
| `N more volumes are not in this prune. Run it again afterwards for the rest.` | More than 100 volumes qualify | Run the prune again |

## Assign owners

| Message | Cause | Fix |
|---|---|---|
| `The volumes or their owners changed since you reviewed them; nothing was changed.` | The plan differs from the reviewed one | Choose `Review again` |
| `Skipped: the volume has an owner or access settings now.` | A control appeared after the review | [Run](Usage-Volumes-Owners#run) |
| `Skipped: the volume no longer exists.` | The volume was removed | [Run](Usage-Volumes-Owners#run) |
| `Skipped: the volume was replaced since you reviewed it.` | The volume was recreated | Choose `Review again` |
| `Skipped: another action on this volume is in progress.` | The volume is busy | [Run](Usage-Volumes-Owners#run) |
| `Skipped: the host could not be read.` | The host did not answer | [Run](Usage-Volumes-Owners#run) |
| `Not assigned: the owner could not be recorded.` | Saving the control failed | [Run](Usage-Volumes-Owners#run) |

## See also

- [Troubleshooting containers](Troubleshooting-Containers)
- [Volumes](Usage-Volumes)
- [Volume owners](Usage-Volumes-Owners)
- [Troubleshooting environments](Troubleshooting-Environments)
