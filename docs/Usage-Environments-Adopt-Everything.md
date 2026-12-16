Adopt everything brings the existing workloads of one host under dockmin in a single reviewed confirmation. Only administrators run it.

## What adopt everything does

One confirmation adopts every unmanaged Compose project and Swarm namespace that is not dismissed, binds every image in use that has no credential binding, and gives access settings to the objects that have none. Nothing is pulled, redeployed, restarted or removed.

| Item | Value |
|---|---|
| Who | Administrators. A standard user does not see the feature |
| Start | `Adopt everything on this host`, in the `Existing workloads` section of the [environment page](Usage-Environments-Status#environment-page). Shown when the stored status is `reachable` |
| Scope | One environment per review |
| Host not reachable | The review is refused: `The environment is not reachable`. Test the connection, then start the review again |
| Flow | Review job, review page, confirmation, apply, result page |
| Changes to the host | The review creates and removes the helper containers of the stack reads ([What is read from the host](Usage-Stacks-Adopt#what-is-read-from-the-host)). Apply changes nothing on the host |

Image checks send manifest HEAD requests to the address of every credential set granted to the environment, entries with authentication off included. The environment page states them before the start. The statement reads `Checking images sends manifest HEAD requests to these registry addresses: {addresses}.` With no set granted it reads `No registry credential set is granted to this environment, so no registry is contacted.`

## Review job

The review runs as a background job of kind `onboarding_review`.

| Item | Value |
|---|---|
| Stages | `Reading the files of every unmanaged project and namespace`, `Checking unbound images against their registries`, `Listing the objects without access settings` |
| Page | The state, the stage, `Refresh status` and `Cancel the review` while running. `Open the review` once it succeeded. The page refreshes itself and opens the review when it is ready |
| Visible to | The administrator who started it |
| Cancel | A cancelled review ends with `The review was cancelled. Nothing was written.` |
| Failure | The job ends `failed` with a message when the host cannot be read in full |
| Limits | Review jobs share the job limits of pulls, pushes and container jobs, per user and per instance. A finished job is kept for 15 minutes |

The review reads, in order:

1. Each unmanaged Compose project ([What is read from the host](Usage-Stacks-Adopt#what-is-read-from-the-host)) and, on a Swarm manager, each unmanaged namespace ([Reconstruct a stack from the cluster](Usage-Stacks-Swarm#reconstruct-a-stack-from-the-cluster)), except those with a dismissal that applies. Each read is recorded in the activity log.
2. Each image reference in use with no binding ([Bindings without a pull](Usage-Images-Credential-Bindings-Bulk#bindings-without-a-pull)).
3. The objects with no access settings.

### Held review

| Item | Value |
|---|---|
| Where | In memory in the dockmin process. Never written to disk. Lost on restart |
| Lifetime | 30 minutes from the end of the review |
| Bound to | The user and the environment that started it |
| Holds | The text and secret values of the files each stack would store. No page shows a secret value |
| Gone | Once applied, after 30 minutes, or after a restart. Start a new review |

## Review page

| Section | Per target | Default |
|---|---|---|
| Stacks | Name, kind (`Compose project` or `Swarm namespace`), how the file was obtained, and `View the file`. A stack with no file shows `Needs a file` and the reason | Ticked. A stack that needs a file has a disabled box and cannot be adopted here |
| Images | Reference, outcome of the digest check, the set it binds to, or a select of the sets that read it | Ticked when the outcome is `binds`. `ambiguous` is unticked, with the select on `Choose a set`. Any other outcome has a disabled box |
| Objects without access settings | Type, name, environment. A volume with a candidate owner shows `Owner {username}, from the containers that mount it.` ([Candidate owner](Usage-Volumes-Owners#candidate-owner)) | Ticked |
| Ownership | `Owner (username)`, `Team (name)`, `Team access` | Empty, with `Read and write` |
| dockmin's own objects | Type and name of each object | Listed, never offered |

Below the stacks, `{N} dismissed projects not reviewed` counts the Compose projects and Swarm namespaces whose dismissal applies.

Shift-click on a box of the Stacks, Images or Objects section ticks or clears the enabled boxes between it and the last box clicked in that section. A disabled box is left as it is, and a range does not cross into another section.

| How the file was obtained | Text |
|---|---|
| Read | `Read from the project's files on the host` |
| Merged | `Read from the project's files on the host and merged into one file` |
| Generated | `Generated from the project's running containers` |
| Reconstructed | `Reconstructed from the cluster's service specifications` |

| Reason a stack needs a file | Text |
|---|---|
| A reason of a read | The text of [What is read from the host](Usage-Stacks-Adopt#what-is-read-from-the-host) or [Reconstruct a stack from the cluster](Usage-Stacks-Swarm#reconstruct-a-stack-from-the-cluster) |
| The name cannot be a stack name | `The name cannot be a stack name.` |
| A Swarm namespace whose Compose stack of the same name is managed | `A Compose stack of this name is managed.` |
| Another action holds the stack | `Another action on it is in progress.` |
| The read failed | `The files could not be read.` |

| File page | Content |
|---|---|
| Facts | The project or namespace, how the file was obtained, and the services |
| Files | A secret file reads `Secret file. Stored encrypted and never shown.` A plain file reads its size in bytes |
| Variables | A secret variable reads `Secret` and `Not shown`. A plain one shows its value |
| Not carried over | What the file does not keep, when anything |
| The file | `The file that would be stored`, the compose text |

### Objects listed

| Rule | Value |
|---|---|
| Types | Containers, volumes, user-defined networks, and on a Swarm manager services, configs and secrets. Predefined and system networks are never listed |
| Without access settings | An object with a control of its own is not listed |
| Stack members | A member of a stack that has a control, or that is adopted in this review, is not listed. The stack's control covers it. Members of a stack that needs a file are listed |
| Order | By type (container, volume, network, service, config, secret), then name |
| Cap | At most 2,000 objects. When more exist: `{N} more objects have no access settings and are not listed. They are left as they are; run this review again afterwards for the next ones.` |

### Protected objects

dockmin's own container, its Compose project or Swarm namespace with every member of either, its Swarm service, and the volumes it mounts are listed under `dockmin's own objects`. They are never offered and never written. They are matched by identity, never by a label ([Container](Usage-Containers#dockmins-own-container), [Volumes](Usage-Volumes#dockmins-volumes), [Stack](Usage-Stacks-Deploy#dockmins-own-stack), [Service](Usage-Swarm-Services#dockmins-own-service)).

| Notice | Shown when |
|---|---|
| `Some containers or services could not be read, so an image in use may be missing.` | A container's configured image or the Swarm services could not be read |
| `The Swarm services, configs and secrets of this host could not be read, so they are not listed.` | Those lists could not be read |
| `dockmin cannot yet tell which Swarm service of this host it runs as, so the Swarm services and the members of Swarm stacks are not listed. Run this review again shortly.` | [dockmin's own service is unknown](Usage-Swarm-Services#while-dockmins-own-service-is-unknown). Its Swarm stacks are listed and cannot be adopted |

## Ownership

| Field | Value |
|---|---|
| Owner | A username. Empty means no owner |
| Team | A team name. Empty means no team |
| Team access | `read` or `write`. Default `write` |

Rules and effects: [Bulk ownership in onboarding](Usage-Access-Control#bulk-ownership-in-onboarding).

## Confirmation

The confirmation writes nothing. It holds the selection with the review.

| Selection | Posted |
|---|---|
| Stacks | Each ticked stack |
| Images | Each ticked image, with the chosen set or `anonymous` |
| Objects | Each ticked object |
| Ownership | Owner, team and team access, as above |

A selection that is not part of the review, a target that cannot be selected, an `ambiguous` image with no set chosen, a set that did not read the image, an unknown owner or team, and a review that is gone are refused. Messages: [Troubleshooting](Troubleshooting-Environments).

| Page part | Content |
|---|---|
| Notice | `Nothing is pulled, redeployed or restarted.` No container, service, network, volume, config or secret is changed and no image is downloaded |
| `Left out: changed since the review` | Each ticked target that is no longer eligible, with the reason when there is one |
| `Stacks to adopt as is` | Each stack, with its kind |
| `Images to bind without a pull` | Each reference, with the set |
| `Access settings to create` | Each object, with `owner {name}` and `team {name} ({level})` |
| Left administrators-only | `{N} ticked objects stay visible to administrators only: no owner or team applies.` |
| Stacks with no ownership | `The stacks adopted here get no access settings either, so they stay visible to administrators only.` |
| Empty plan | `The selection writes nothing.` and no apply button |
| Apply | `Adopt everything listed` |

The apply button carries a fingerprint of the plan shown. Apply builds the plan again and refuses the whole request if it differs.

## Apply

| Step | Behaviour |
|---|---|
| Needs | A confirmed selection of the review. Only one apply of a review runs at a time |
| Recompute | The plan is built again from the host and the database as they are at apply time. A plan that differs from the confirmed one refuses the whole request before any write: `The host changed`. The refusal writes no row |
| 1 | Stacks, each adopted as is |
| 2 | Images, each bound |
| 3 | Controls, each created |

| The recomputation reads again | The recomputation does not read |
|---|---|
| The unmanaged projects and namespaces of the host | The files of a stack. Apply uses the files of the held read and creates no helper container |
| The local images, against the registry digest that proved each binding, and the binding rows | The registries. No request goes to a registry |
| The objects with no access settings, and the controls over them | |

- A ticked target that is no longer eligible drops out of the plan. The confirmation names it. One that drops out between the confirmation and the apply makes the plans differ, and the request is refused.
- Each target is its own audited operation, committed on its own. Nothing is rolled back when a later one fails.
- The control phase scans the objects again after the stacks and bindings are written. A scan that fails marks every planned control `Failed` with the message of the error. The stacks and images already written stay and the result page is shown.
- A stack is adopted only while its host objects are the ones the review read: a Compose project's containers and a Swarm namespace's services are compared under the stack's lock.
- A Compose stack is adopted as in [Adopt as is](Usage-Stacks-Adopt#adopt-as-is): `docker compose config` runs, and no other Compose command. A Swarm namespace is adopted as in [Adopt](Usage-Stacks-Swarm-Lifecycle#adopt).
- No container, service, network, volume, config or secret is created, started, stopped, restarted or removed, and no image is pulled.

| Target | Write |
|---|---|
| Stack | Adopted as is. With an owner or a team, the stack's control is claimed for them at the chosen level. With neither, none is claimed. A control the stack name already has is kept |
| Image | Bound without a pull ([Bindings without a pull](Usage-Images-Credential-Bindings-Bulk#bindings-without-a-pull)) |
| Object, owner only | A control owned by the owner, with the plan's access level (`write`), granting nothing to anyone else |
| Object, with a team | A control with a grant to the team at the chosen level, owned by the owner when there is one |
| Volume with a candidate owner | The typed owner, else the candidate. With a team and no typed owner, the candidate stays the owner |
| Object with no owner, no team and no candidate | No control. Counted as left visible to administrators only |

A control written here is never public.

## Result

The result page is titled `Adopt everything result`. Reloading it runs nothing again. The held review is dropped once the apply has run.

| Part | Content |
|---|---|
| Counts | `Stacks: {N} done, {N} skipped, {N} failed.`, then the same for `Images` and `Objects` |
| Left | `{N} ticked objects left visible to administrators only.`, when any |
| Tables | One for each section with targets: `Target`, `Result` (`Done`, `Skipped` or `Failed`) and `Detail` |

| Done detail | Message |
|---|---|
| Stack | `Adopted as is.` |
| Image | `Bound to {set}.`, or `It is read without a binding.` (skipped) for an image whose choice is anonymous |
| Object | `Access set: owner {name}, team {name} ({level}).`, with the parts that apply |

| Skipped detail | Message |
|---|---|
| Stack is managed now | `It is managed now.` |
| Stack is busy | `Another action on it is in progress.` |
| Stack is no longer on the host | `It is no longer on the host.` |
| Stack changed on the host since the review | `It changed on the host since the review.` |
| Image has a binding now | `It has a binding now.` |
| Object has a control now, or is gone | `It has access settings now or is gone.` |
| A volume's mounting containers changed | `The containers that use it changed.` |
| Object is busy | `Another action on it is in progress.` |
| Object gained a control after the check | `It has access settings now.` |

A target that fails shows the product message of the error, or `The operation failed.` Other targets proceed. The activity log records one row for each target: [Reference-Activity-Events-Usage](Reference-Activity-Events-Usage).

## See also

- [Usage-Environments](Usage-Environments)
- [Usage-Environments-Status](Usage-Environments-Status)
- [Usage-Stacks-Adopt](Usage-Stacks-Adopt)
- [Usage-Images-Credential-Bindings-Bulk](Usage-Images-Credential-Bindings-Bulk)
- [Usage-Access-Control](Usage-Access-Control)
- [Troubleshooting-Environments](Troubleshooting-Environments)
