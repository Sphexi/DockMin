A binding records which credential set pulled a reference in one environment. Re-pulling uses the same set. Bindings are written by pulls and pushes and changed by administrators.

## Bindings

| Item | Value |
|---|---|
| Key | The environment and the canonical reference |
| Value | One credential set |
| Survives | Removal, untagging and pruning of the image; a restart. Deleted with the environment |
| Created by | Whoever pulls or pushes a reference that has no binding, with a set chosen or the only set that fits. An administrator, without a pull, through [Bindings without a pull](Usage-Images-Credential-Bindings-Bulk#bindings-without-a-pull) or [Bind unbound images](Usage-Images-Credential-Bindings-Bulk#bind-unbound-images) |
| Changed by | Administrators only, by an explicit credential choice on a pull or push, or on the [rebind page](Usage-Images-Credential-Bindings-Bulk#rebind-without-a-pull). Any pull that names or is offered a set repairs a `credential_missing` binding |
| Not written | A pull or push with `Anonymous`. An unbound reference pulled anonymously stays unbound |
| Removed by | An administrator's `Anonymous` choice on a pull, a push or the rebind page; a [reap](#orphaned-bindings) |
| Tag | Tagging pulls nothing and binds nothing |

A binding is written:

- After a pull or push ends cleanly. A failed or cancelled transfer writes none.
- When a container create or recreate pulls the image.
- When a Swarm service create or edit changes the service's image ([Swarm services](#swarm-services)).
- When a Swarm stack deploy or redeploy sends an image to a service ([Swarm stacks](#swarm-stacks)).
- When an administrator applies `Adopt everything on this host` to a reference with no binding, or applies `Bind unbound images` to a registry ([Bulk binding](Usage-Images-Credential-Bindings-Bulk)).

A pull, push, create, recreate, Swarm service change or Swarm stack deployment reports what it did to the binding:

| Outcome | Meaning |
|---|---|
| Created | The reference had no binding; one was written |
| Rebound | An administrator's explicit choice changed the set, or a pull that named or was offered a set repaired a `credential_missing` binding |
| Removed | An administrator chose `Anonymous` against a binding that names a set; the binding was deleted |
| Kept | The existing binding already names the set used, or it differs and was not changed because the caller did not choose against the binding as it stands |
| Skipped | The set no longer exists, a `credential_missing` binding was not repaired, or an anonymous pull had no binding to remove |

## Which set a pull uses

The first rule that applies decides.

| Order | Condition | Result |
|---|---|---|
| 1 | The caller made an explicit choice | That set, or no credentials for `Anonymous`. A standard user whose choice differs from a binding that names a set is refused. An administrator's `Anonymous` removes that binding |
| 2 | The reference is bound to a set | That set. A standard user is offered only that option |
| 3 | No binding, or a `credential_missing` binding, and no set fits the registry | An anonymous pull |
| 3 | No binding, or a `credential_missing` binding, and one set fits | That set, which is then bound |
| 3 | No binding, or a `credential_missing` binding, and several sets fit | Refused: `Choose which credential set to pull with.` JSON routes refuse with `credential_choice_required` ([JSON API](Reference-JSON-API)) |
| 3 | No binding, or a `credential_missing` binding, and automation (no user) | An anonymous pull |

- A set fits when its address equals the reference's registry address, it is granted to the environment, and, for a standard user, it is granted to the user or one of their teams ([Access](Administration-Registries-Access#rules)).
- An entry that [reads as anonymous](Administration-Registries#anonymous-entries) does not count at order 3: it neither turns an anonymous pull into a pull bound to the entry nor makes a pull ask for a choice.
- At most 200 sets are offered. With more, the choice is refused: `Too many credential sets fit this registry to choose between.`
- The [credential picker](Administration-Registries-Access#the-credential-picker) of a form sends an explicit choice, so order 1 decides for every pull a form starts. Order 3 applies to callers that send no choice, such as the JSON routes.
- A bound set is used as bound, whatever the address match. A bound image is never matched to another set by its registry host.
- A bound set that is no longer granted to the environment or the user, or whose secret cannot be read, ends the job as `credential_unavailable`, with the messages on [Registry access](Administration-Registries-Access#rules).
- A chosen set for another registry than the reference's is refused: `That credential set is for a different registry.`
- Automation uses the bound set and needs only its environment grant. An unbound reference, and a `credential_missing` binding, are pulled anonymously. Automation never chooses a set by registry host.
- The [default flag](Administration-Registries#default-for-an-address) of a set only preselects a form.

### What the picker preselects

| Form | Preselected |
|---|---|
| Pull | The bound set. For no binding or a `credential_missing` binding: the default set for the address, else `Anonymous` |
| Push, recreate confirmation | The bound set. For no binding or a `credential_missing` binding: the default set, else the only fitting set, else `Anonymous` when none fits, and nothing when several fit |

The picker leaves out an entry that reads as anonymous unless the reference is bound to it.

### Text of the picker

| Picker state | Text shown |
|---|---|
| Administrator, binding is `bound` | `Choosing a different set changes the binding for every user of this image. Choosing Anonymous removes the binding.` The `Anonymous` option reads `Remove the binding. The image is then pulled and updated without signing in.` |
| Administrator, binding is `credential_missing` | `The credential set this image was bound to was deleted, so updates use anonymous access. Choose a set to bind the image to it.` |
| Reference not bound | `The set that pulls the image is bound to it, so updates use the same set. An anonymous pull binds nothing.` |
| Standard user, binding is `bound` | The bound set's name as text, with `Only an administrator can change which credential set this image uses.` |
| Standard user, bound set not granted to them | `This image is bound to a credential set you cannot use.`, then `Only an administrator can change which credential set this image uses.` No button |
| No credential set fits the registry | `No credential set is available for this registry.` The pull is anonymous |
| Binding `credential_missing`, no other set at the registry | `The credential set this image was bound to was deleted, and no other set is available for this registry. The image is pulled anonymously.` |

## Swarm services

A Swarm service create, and an edit that changes the image, choose credentials for the reference and pin it before the service is sent to Docker. The nodes pull the image ([Swarm services](Usage-Swarm-Services)).

| Item | Value |
|---|---|
| Set used | The rules of [Which set a pull uses](#which-set-a-pull-uses). The create form and the review of an edit offer the choice when several sets fit |
| Standard user | A choice that differs from the existing binding is refused beside the image field: `Only an administrator can change which credential set this image uses.` |
| Digest | dockmin asks the registry, with the same credentials, for the digest of the reference and stores the service with `@sha256:` and the digest, so every node runs one image. A reference that already names a digest is not looked up |
| Registry did not answer | The service is stored with the image as typed. The page warns that nodes may run different images of the tag |
| Binding written | For the reference as typed, with the digest observed, when the service's access control is settled |
| Not written | An image id; scale; force update; roll back; an edit that keeps the image |
| Stored by Swarm | Docker keeps the credential with the service and gives it to the nodes that pull. It is not returned by Docker and is not shown, stored or logged by dockmin |
| Updates by `container-updater` | The reference's bound set, resolved with no user and no choice; anonymous for a reference with no binding or a `credential_missing` binding. A binding is kept and its observed digest is updated ([Swarm services](Operations-Automation-Container-Updater-Swarm#swarm-services)) |

What is sent to Docker:

| Operation | Credential sent |
|---|---|
| Create | A non-anonymous set |
| Edit that changes the image | Always a credential: the chosen set, or the empty credential for an anonymous pull, so credentials stored with the earlier image are not reused |
| Edit that keeps the image, scale, force update | None. Swarm reuses the stored credential |
| Roll back | The credential stored with the previous configuration |

dockmin refreshes a credential stored with a service only through `container-updater`, for a service bound to an Amazon ECR set ([Credential renewal](Operations-Automation-Container-Updater-Swarm#credential-renewal-for-swarm-services)). Deleting a set does not remove it from services.

## Swarm stacks

A Swarm stack chooses credentials for each distinct image reference of its file before anything is sent to Docker ([Swarm stacks](Usage-Stacks-Swarm-Lifecycle#deploy-and-redeploy)).

| Item | Value |
|---|---|
| Set used | The rules of [Which set a pull uses](#which-set-a-pull-uses), per reference. When several sets fit and none is chosen, the form lists each reference with its sets |
| Standard user | A choice that differs from the existing binding is refused |
| Digest | Looked up once per reference and operation with the same credentials. Every service of the reference runs the pinned image. A failed lookup deploys the reference as written and lists it as not pinned |
| Binding written | For each reference sent to a service by a create, by an update that changes the image string, or by an update that carries a different set than the binding. When an operation stops, for the references already sent |
| Not written | An image id; a service that already holds the specification |
| Lifetime | dockmin refreshes a credential stored with a service only through `container-updater`, for a service bound to an Amazon ECR set |

| Operation | Credential sent |
|---|---|
| Create | A non-anonymous set |
| Update that changes the image string | Always one: the chosen set, or the empty credential for an anonymous pull |
| Any other update | None. Swarm reuses the stored credential |

## Deleted or re-addressed sets

| Event | Effect on its bindings |
|---|---|
| Set deleted | Every binding becomes `credential_missing`, `Bound set deleted`. None is removed |
| Registry address of the set edited | Every binding becomes `credential_missing`, `Registry address changed`. The set's default flag is cleared |

- The name of the lost set is kept with the binding.
- A `credential_missing` binding behaves as `unbound`. The update check and `container-updater` use anonymous access to the registry in the reference.
- The update check shows `Checked anonymously; the bound set was deleted.` beside the result. The run detail of `container-updater` counts `anonymous_fallback` ([Run detail](Operations-Automation-Container-Updater#run-detail)).
- A registry that refuses the anonymous request gives `authentication_required`; a registry on a private network with no entry granted at its address gives `private_address` ([Results](Usage-Images-Update-Checks#results)).
- Repair: any pull that names a set, or is offered the only fitting set, binds the reference to it. An administrator uses `Repair` to choose a set without a pull ([Rebind without a pull](Usage-Images-Credential-Bindings-Bulk#rebind-without-a-pull)). A reference pinned by digest is repaired by pulling it.
- An administrator's `Anonymous` choice on the rebind page deletes the record.

| Bound set | State | Update check and `container-updater` |
|---|---|---|
| Deleted, or its address changed | `credential_missing` | Anonymous access to the registry in the reference |
| Exists at the same address, no longer granted to the environment | `bound` | Refused: `credential_not_available` in a check, `credential_unavailable` in an automation. No fallback to anonymous access |
| Exists at the same address, secret cannot be read | `bound` | The same refusal |

Withdrawing an environment grant ([Remove a grant](Administration-Registries-Access#remove-a-grant)) changes no binding.

## Orphaned bindings

A binding is orphaned when its reference is on no image and in no container's configured image. Administrators only.

1. On the first page of the image list, select `Review and remove` in the notice about bindings that refer to images no longer on the host. The page `Image bindings` lists them.
2. Review the list. With no orphans the page reads `No bindings to remove`.
3. Select `Remove {N} bindings`. The list opens with `Removed N bindings.`

| Rule | Value |
|---|---|
| Listed | At most 200 bindings; `Showing the first 200. Run this again for the rest.` when cut |
| Containers created by image id | Their configured reference is read from the container. At most 100 such containers are read. When one cannot be read, or there are more, no binding is offered |
| Reap | Deletes each listed binding that is still orphaned and still names the reviewed reference. A binding that changed, or whose image returned, is left |
| Effect | The next pull of the reference asks for a credential set again |
| Refusal when containers could not be checked | `Some containers could not be checked, so no binding was removed.` |

## Subpages

- [Bulk binding](Usage-Images-Credential-Bindings-Bulk): rebind without a pull, bindings without a pull, bind unbound images

## See also

- [Images](Usage-Images)
- [Registry access](Administration-Registries-Access)
- [Registries](Administration-Registries)
- [Update checks](Usage-Images-Update-Checks)
- [Troubleshooting images and registries](Troubleshooting-Images-and-Registries#credential-bindings)
