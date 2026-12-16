Create, save, deploy, redeploy, remove, forget and adopt a Swarm stack, and the progress and locks of those operations.

## Create

Who may: administrators, and standard users with create access in the environment on a remote environment. A standard user on a local-socket environment cannot create a stack.

1. Open the environment's `Swarm stacks` list and choose `Create stack`.
2. Enter `Name`, paste or upload the Compose file, add `Variables` and `Files` rows, and choose a credential set for each image that asks.
3. Optionally choose `Check the file`.
4. Choose `Create and deploy`. The progress page shows the object entries and the result `Deployed {name}.`
5. When the page shows a refusal, read the Compose path beside the message ([Swarm stack errors](Troubleshooting-Stacks#swarm-stack-errors)).

The form takes the fields of [Create a stack](Usage-Stacks-Compose-File#create-a-stack): name, Compose file (pasted or one uploaded file), variables, files, and a credential set for each image that needs a choice. `Create and deploy` runs two recorded operations in sequence.

| Step | Recorded as | Effect |
|---|---|---|
| 1 | `stack_created` | In the request: the name is reserved under the stack lock, the checks run, the stack is stored with its variables and files, the creator's access control is claimed. Nothing changes on the cluster |
| 2 | `stack_deployed` | A job: [Deploy and redeploy](#deploy-and-redeploy) |

- A failed deployment leaves the stack stored. Its status is `error` when anything on the cluster was changed, and unchanged otherwise. Edit the stack and redeploy it.
- When no job slot is free after step 1, the stack exists and was not deployed. The page says so and links to the stack; redeploy it from its page.
- Step 1 settles the credentials. The first deployment looks the digests up.
- The first deployment shows no confirmation and only creates. If the plan at that moment contains anything to remove, it is refused.

## Save

`Save changes` stores a new file and variables without deploying. It runs the checks of [Checks](Usage-Stacks-Swarm-Compose-File#checks) except credentials and digests.

1. Open the stack and choose `Edit`.
2. Change the file and the variables. Choose `Check the file` to run the checks without storing.
3. Choose `Save changes`, or `Save and review redeploy` to open the redeploy confirmation after saving.
4. The stack page shows `Changes saved. Redeploy the stack to apply them.` or `Nothing changed.`

| Item | Value |
|---|---|
| Needs | Write access to the stack; as a standard user, write access to every member |
| Buttons | `Check the file`, `Save changes`, `Save and review redeploy` |
| Stale form | Refused when the file, variables or companion files changed since it was opened, or when the request does not say which it was opened with: `This stack changed since you reviewed it; nothing was changed.` Reopen the editor |
| Variables | The submitted rows are the whole set, as in [Variables](Usage-Stacks-Variables-and-Files#variables) |
| Files | Not part of the form. The stored files are kept and the new text is checked with them |
| Recorded | `stack_updated`. Nothing is recorded when nothing changed |
| Cluster | Unchanged |

## Deploy and redeploy

A redeploy applies the stored file and variables. The first deployment (after create) is recorded as `stack_deployed`; every later one as `stack_redeployed`. Both run as a job.

1. Open the stack and choose `Redeploy`. The confirmation `Redeploy stack {name} on {environment}?` lists the objects to create, update, remove and keep ([Redeploy confirmation](#redeploy-confirmation)).
2. Read `Images that change` and the credentials. When a choice is needed, the page offers the sets and `Review the redeploy`.
3. Choose `Redeploy stack`. The progress page lists each object with its status and the result `Redeployed {name}.`
4. To remove services the file no longer declares, open `Review removing them as well` first.
5. When the stack, its inputs or the cluster changed since the confirmation was shown, nothing is changed. See [Refusals after the confirmation](#refusals-after-the-confirmation).
6. After a failure the page lists `Failed on` the object ([Partial failure](#partial-failure)).

The sequence of a deploy or redeploy:

| Step | Detail |
|---|---|
| 1 | The stack lock is taken. A redeploy requires the stored file and the stack's inputs to equal those the confirmation showed |
| 2 | Compose resolves the file once. The plan is computed, the existing members it touches are locked, and it is computed again from a new read of the cluster. A redeploy requires it to equal the confirmed plan |
| 3 | Networks the plan creates |
| 4 | Configs, then secrets, the plan creates |
| 5 | Services: a missing service is created. An existing service is read again under its lock and updated with the file's whole definition. A service that already holds the specification is not sent, is reported `Unchanged` and keeps its previous configuration |
| 6 | Services no longer in the file, when removal was chosen |
| 7 | Replaced configs and secrets, once no service references them |
| 8 | Networks no longer declared that no staying service uses |
| 9 | The stack's objects are read again and one transaction records the stack's state, the deployed file and resolved digests, the image bindings, the Compose version and the stack's member objects |

- A redeploy sets every service to the file's definition. Changes made elsewhere before the review are undone. One made after the review refuses the redeploy; one made after step 2 stops it at that service.
- A service already holds the specification when it equals the file's definition, image included, once the [Engine's own defaults](#drift-of-a-service) are set aside and a network written by name in one and by id in the other counts as equal. The force-update counter is kept as the service holds it.
- Only services that differ are sent, so the others keep their previous configuration, which the service page's `Roll back` uses.
- Swarm replaces a service's running tasks where its task definition changed, rolling according to the service's update configuration. Convergence continues after the job ends; the stack page shows running and desired counts read from the cluster when it loads.
- A change between `replicated`, `global`, `replicated-job` and `global-job` mode is refused before anything changes: `A service cannot change between {old} and {new} mode. Remove it from the file, redeploy with orphan removal, then add it again.`
- An unchanged job service is not sent and does not run again. A job service whose definition changed is sent, and Swarm runs it again. Docker fills a restart policy on a job that has none; dockmin compares an omitted `restart_policy` or `update_config` key with Docker's default as equal, so a partial setting does not make an unchanged service differ.
- A redeploy of a stack that holds objects named by the Docker command line (an adopted stack) replaces every service's tasks, because the command line writes an empty privileges block that dockmin's specification does not.
- Redeploy and remove are refused when they would change the Swarm service that runs the container dockmin runs in ([Swarm services](Usage-Swarm-Services#dockmins-own-service)).

Result of a deploy or redeploy:

| Item | Value |
|---|---|
| Message | `Deployed {name}.` or `Redeployed {name}.` |
| Lists | Created, Updated, Removed, Kept (`Kept objects were not removed because a service still uses them.`), Unchanged |
| Images | References deployed without a digest |

## Redeploy confirmation

| Section | Content |
|---|---|
| Networks | To create; to remove |
| Configs, secrets | To create; to remove; kept (with the reason `used by a service that stays`) |
| Services | To create; to update (`Swarm replaces a service's running tasks where its task definition changed`); `Unchanged`, which the job does not send; to remove; kept because the file no longer declares them |
| Jobs that run again | Each job service the redeploy sends because its definition or image changed. Absent when none runs again |
| Remove services no longer in the file | Chosen with `Review removing them as well`, and back with `Review keeping them instead`. Default: the services keep running |
| Images that change | Per service: `Service`, `Now`, `After`; `not pinned to a digest` where the lookup failed |
| Unpinned references | Listed |
| Credentials | Per reference under `Registry credentials`: the set it is bound to. When a choice is needed the page offers the sets and `Review the redeploy` |
| Bound to | The stored file and inputs, the objects and images listed, and what each service of the file holds |
| Out of date | A service changed on the cluster after the review, or a restart of dockmin, refuses the redeploy: `This stack changed since you reviewed it; nothing was changed.` |
| Changed since the last deploy | Shown by the rule of [Statuses](Usage-Stacks#statuses) |
| Adopted stack, first redeploy | Headed `First redeploy of an adopted stack`, with the notice below the table |
| Buttons | `Redeploy stack`, `Edit the file first`, `Cancel` |
| Compose not ready | The button is disabled |

- Notice for an adopted stack: `This stack was created outside dockmin. Its first redeploy replaces the running tasks of every service, and configs and secrets that the Docker command line named are replaced by the names below and removed afterwards.`
- The confirmation is bound to the stored file, the stack's inputs, the plan and the orphan choice. The plan covers the sorted object actions, the image each service will run (including its digest) and the resolved configuration with secret values masked. A change to the file, a variable, a secret token, an image digest or the cluster changes it.

## Refusals after the confirmation

| Decided | Redeploy | Remove |
|---|---|---|
| Before the job starts | Write access; the stored file and inputs; a busy stack; a free job slot | Write access; the stack itself; a busy stack; a free job slot |
| By the job | The plan; a credential choice still needed; a port collision; restricted options; members the user cannot change; dockmin's own service; Compose not ready; a host that cannot be read | The members; the user's access to them; dockmin's own service; a host that cannot be read |

- A refusal by the job is shown on the progress page with `Nothing was sent to the cluster.` and the button `Review the redeploy again` or `Review the removal again`.
- The page names each place in the file or image that caused the refusal ([Operation progress](Usage-Stacks-Deploy#operation-progress)).
- The review keeps the orphan choice and shows the credential picker when a choice is needed. Credential choices are not kept after a failure.
- Each refusal records one failure row.

## Partial failure

| Item | Behaviour |
|---|---|
| Stop | The sequence stops at the first step that fails |
| Rollback | None. Objects already created or updated stay. Old configs and secrets are not removed |
| Record | The failure row carries the counts so far and the failed object. The stack's status is `error` when the host was changed |
| Per-object result | The job page lists `Failed on`, then `Created`, `Updated`, `Removed`, `Kept` and `Unchanged` objects, and the last events |
| Retry | A redeploy continues from the cluster as it is |
| Refused by Docker | The message names the operation, the kind and the object name. A create that meets an existing object is reported as an object that already exists |
| Deadline | At `DOCKMIN_COMPOSE_TIMEOUT_SECONDS` the operation reports that what it did on the host is not known |
| Request ends | The operation runs to its end. If it finishes, the row is marked interrupted. If it does not finish, the stack's status is `partial` and the last outcome `interrupted` |
| Not settled | Past 30 seconds after the deadline, the row records an unknown outcome and a second row follows when the operation ends |
| Result not recorded | The page reports that the operation ran but its result could not be recorded |

## Redeploy by container-updater

`container-updater` redeploys a Swarm stack through the same operation when a service's image has a newer digest at its registry ([Automation](Operations-Automation)). Nodes pull; dockmin pulls nothing. The updater's own page: [Swarm stacks](Operations-Automation-Container-Updater-Swarm#swarm-stacks).

| Item | Rule |
|---|---|
| Actor | The subsystem, with the rule and the run. Category `automation` |
| Not available | `remove_orphans`, a credential choice, the confirmation's digests, the [port check](Usage-Stacks-Swarm-Compose-File-Resources#port-collisions) |
| Access | The rule owner's write access to the stack and to every service of it, checked at the run. A standard-user owner is held to the [restrictions](Usage-Stacks-Swarm-Compose-File#standard-user-restrictions), and needs a grant on each credential set a reference is bound to |
| Credentials | The bound set of each reference, never another set. A reference with no binding, or a `credential_missing` binding, is sent with no credential. A bound set that cannot be used refuses the redeploy |
| Locks | The stack and every existing service, config and secret the plan touches, action `redeploy`, waited for up to the automation's lock wait |
| Sent | The services whose specification differs from the file's. The others are not sent |
| Verification, rollback | None |

Each refusal is decided inside the locks and before anything is sent to the cluster. A refusal changes nothing and records a failure row with its reason and the counts that caused it, except `object_busy`, which records none.

| Check | Reason |
|---|---|
| The stored file, variables or files differ from the last deploy | `pending_changes` |
| The plan removes an object: a replaced config or secret, or an undeclared network no service uses | `would_remove` |
| The plan creates an object: one the file declares is missing on the cluster | `would_create` |
| A service to update differs from the file in more than its image digest ([Drift](#drift-of-a-service)) | `drifted` |
| The digest of a reference could not be looked up, so the redeploy would send a bare tag | `unresolved` |
| A standard-user owner could not change every service, or a service uses options only administrators may set | `restricted` |
| A reference's bound credentials cannot be used | `credential_mismatch` or `credential_unavailable` |

- Counts in the failure row appear when above zero: `remove_services`, `remove_networks`, `remove_configs`, `remove_secrets`, `create_services`, `create_networks`, `create_configs`, `create_secrets`, `drifted_services`, `unresolved_references`.
- `credential_mismatch` and `credential_unavailable` record no counts; `container-updater` writes `image_update_refused` for the stack.
- `pending_changes`, `would_remove`, `would_create`, `drifted` and `unresolved` are reached only by the automation.
- Nothing is created: a redeploy that would create a network, config, secret or service is refused.
- A service whose version changes between the plan and its update stops the sequence. Services already updated stay, and the stack's status is `error` when anything was changed ([Partial failure](#partial-failure)).

## Drift of a service

| Item | Rule |
|---|---|
| Compared | The running specification of each service the redeploy would update, with the specification the stored file would send |
| Set aside | The image digest, when the running image is the digest-pinned form of the file's own reference; the force-update counter; the Engine's own defaults; a network written by name in one and by id in the other |
| Engine defaults | Equal to being left out: `Isolation: default`; `Runtime: container`; endpoint mode `vip`; unset fields of a privileges block |
| Restart policy defaults | Condition `any`, delay 5s, unlimited attempts |
| Update and rollback defaults | Parallelism 1, failure action `pause`, monitor 5s, failure ratio 0, order `stop-first` |
| Drift | Every other difference: replicas changed by a scale, a setting edited on the service page, a different image reference, a running image that is unpinned, an image id or not an image reference, a specification that could not be read |

- A scale or an edit made on a member service's own page leaves the stack's automated redeploys refused until the stack is redeployed by hand or its file is edited.

## Remove

Remove deletes the stack's services, networks, configs and secrets and keeps its volumes with their data.

1. Open the stack and choose `Remove`.
2. Read the confirmation `Remove stack {name} from {environment}?`: `Services that are removed`, `Networks that are removed`, `Configs that are removed`, `Secrets that are removed` and `Volumes that are kept`.
3. Choose `Remove stack`. The progress page lists each object's status; the result reads `Removed {name}.`
4. When the members changed since the confirmation was shown, nothing is removed. Reopen the confirmation. After a failure, remove the stack again.

| Item | Value |
|---|---|
| Needs | Write access to the stack and, as a standard user, to every member |
| Confirmation | Every service (mode, replicas, running tasks), network, config and secret that carries the namespace, by name; the volumes of the stack visible on the manager; the statement that volumes on other nodes remain |
| Standard user | Sees the members they may see by name and a count of the rest. The confirmation is bound to every member, including ones the user cannot see, so a change to a hidden member also refuses it |
| Sequence | Services; then networks; then configs; then secrets. An object already gone counts as removed |
| Networks | One attempt after the services are gone. A network Docker reports as in use is tried once more after 2 seconds; still in use, it is kept and reported |
| Configs, secrets | One that Docker reports as in use is kept and reported |
| Volumes | Never removed |
| Afterwards | One transaction deletes the stack row, its variables and files and the stack's access control, deletes each own access control of a removed member, and removes the working copy |
| Kept objects | Each kept network, config and secret, and each volume of the namespace visible on the manager, that has no control of its own gets a copy of the stack's control: the same owner, visibility, access level and grants |
| Kept network | The row is deleted anyway; the network is then listed with the other namespaces as not managed |
| Failure | Objects already removed stay removed. The stack stays, with status `error` and last operation `remove`. Remove it again |
| Result | `Removed {name}.`, the lists of removed and kept objects, and `Kept {N} volumes with their data.` |
| Recorded | `stack_removed` |

## Forget

Forget deletes dockmin's record of a stack and changes nothing on the cluster. Administrators only. Use it for a cluster that is gone or cannot be reached.

1. Open the stack and choose `Forget`.
2. Read the confirmation `Forget stack {name} on {environment}?` with the number of objects found on the cluster.
3. Choose `Forget stack`. The list shows `Stack forgotten. Its objects are still on the cluster.`

| Item | Value |
|---|---|
| Deleted | The stack row, its variables and files, its working copy |
| Kept | The stack's access control. The objects keep the access it gives them |
| Cluster | Services, networks, configs and secrets are untouched. The name is listed again as a stack that is not managed |
| Recorded | `stack_forgotten` |

## Adopt

Adopt makes a namespace that already exists on the cluster into a managed stack. Administrators only. It records the stack and changes nothing on the cluster.

1. On the Swarm stack list, find the namespace and choose `Adopt`. Other namespaces read `Cannot be adopted`.
2. On the page `Adopt stack`, read `Stack on the cluster` (`Stack name`, `Services`, `Configs`, `Secrets`, `Networks`).
3. Choose `Reconstruct from the cluster` to have dockmin write the file from the objects, or paste the file under `Paste the file` with its variables and files.
4. Review the result page and choose `Adopt as is`, or `Edit in the paste form`; on the paste form choose `Adopt stack`.
5. The stack page shows the notice. Redeploy the stack to bring the namespace in line with the file.

| Item | Value |
|---|---|
| Offered for | A namespace on the list that is not managed, whose name satisfies the [Swarm stack name rules](Usage-Stacks-Swarm#stack-names), and that no Compose stack or project folds to |
| Name | Must be spelled exactly as the namespace's objects spell it. A name with no such namespace is refused, and so is a name a stack or project already uses |
| File | Pasted or uploaded, or [reconstructed from the cluster](Usage-Stacks-Swarm#reconstruct-a-stack-from-the-cluster). The cluster does not keep the file the stack was deployed from. Secret values cannot be read, so each secret is referenced by name |
| Variables | As in [Variables](Usage-Stacks-Variables-and-Files#variables) |
| Checks | [Swarm stack checks](Usage-Stacks-Swarm-Compose-File#checks) without credentials |
| Stored | A stack with origin `adopted` and no deployment recorded (status shown as `Unknown`), and the administrator as owner. An existing control on the name is kept |
| Result | `Stack adopted. Nothing was changed on the cluster. Redeploy the stack to apply its file.` |
| Deploying | Not offered with adoption. The first redeploy, through its confirmation, brings the namespace in line with the file |
| First redeploy | Every service is updated and its tasks replaced. The configs and secrets the Docker command line named (`{stack}_{key}` with no suffix) are replaced and removed, each named on the confirmation |
| Adopt as is | The reconstructed file is stored and the stack reads unchanged: the deployed file, inputs and resolved digests are set, and no deployment time is recorded |
| Adopt as is result | `Stack adopted as is. Nothing was changed on the cluster, and it reads as unchanged.` |
| Result page | Titled `Reconstruct from the cluster: {name} on {environment}`, with the layout of [The result](Usage-Stacks-Adopt#result) |
| Recorded | `stack_adopted`. A reconstruction is recorded as `stack_files_read` |

## Progress and locks

Create's deployment, redeploy and remove run as jobs. The `stack_created` and `stack_adopted` steps run in the request. Progress pages, streams and retention are those of [Operation progress](Usage-Stacks-Deploy#operation-progress).

| Item | Value |
|---|---|
| Cancel | None |
| States | `Running`, `Succeeded`, `Failed`, `Cancelled` (the server shut down while it ran) |
| Objects | One entry per object (`Network`, `Config`, `Secret`, `Service`, `Image`) with its latest status (`Working`, `Done`, `Error`) and text |
| Text | `Creating`, `Created`, `Updating`, `Updated`, `Removing`, `Removed`, `Kept`, `Failed`, `Refused`; for an image `Resolved` or `Unpinned` |
| Docker's text | Never shown |
| After the end | The message, the lists of the deploy result, the object the operation failed on, and links to the stack and the list. |

One operation runs on a stack at a time. A second is refused at once.

| Held by | Key |
|---|---|
| Create, save, deploy, redeploy, remove, forget, adopt, reconstruct from the cluster, export | The stack, by its folded name |
| Deploy, redeploy, remove | Also each existing service, config and secret the plan touches |

- The service, config and secret pages report those objects busy, and the stack reports busy when one of those pages holds a member.
- Objects the sequence creates were not held by anyone when they were created.
- The refusal text is that of [Locks and busy](Usage-Stacks-Deploy#locks-and-busy). The action is `create`, `update`, `deploy`, `redeploy`, `remove`, `forget`, `adopt`, `read` or `export`. An export also holds each chosen volume.

## See also

- [Swarm stacks](Usage-Stacks-Swarm)
- [Swarm stack Compose file](Usage-Stacks-Swarm-Compose-File)
- [Deploy](Usage-Stacks-Deploy)
- [Export and import of Swarm stacks](Usage-Export-Import-Stacks-Swarm)
- [Swarm stack activity events](Reference-Activity-Events-Stacks#swarm-stacks)
- [Stack troubleshooting](Troubleshooting-Stacks#swarm-stack-errors)
