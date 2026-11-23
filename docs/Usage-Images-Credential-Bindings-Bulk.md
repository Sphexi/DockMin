Three administrator-only ways to change bindings without pulling an image: change one binding, bind the images a host already holds, and bind every unbound image in an environment. None of them pulls an image, calls the Docker Engine or changes a container. A standard user cannot reach any of them.

## Rebind without a pull

The rebind page changes which credential set a binding names, or removes the binding.

1. On the image list or image page, select `Repair` or `Change credential set` beside the reference.
2. Choose a credential set, or `Anonymous`, in the picker.
3. Select `Verify and change binding`. For a set, dockmin sends one manifest `HEAD` to the registry with it. `Anonymous` sends nothing.
4. The list opens with `The binding now uses the chosen credential set.` or, for `Anonymous`, `The binding was removed.` If the page shows a refusal instead, match it under [Credential bindings](Troubleshooting-Images-and-Registries#credential-bindings). The binding is unchanged.

| Item | Value |
|---|---|
| Page shows | The reference, its registry address, the current binding, and the [credential picker](Administration-Registries-Access#the-credential-picker) with the sets that fit the registry and `Anonymous` |
| Preselected | The bound set, and nothing when it is not among the sets offered. For a `credential_missing` binding, as for a reference with no binding ([Which set a pull uses](Usage-Images-Credential-Bindings#which-set-a-pull-uses)) |
| Buttons | `Verify and change binding`, `Pull the image instead` (the pull form with the reference), `Cancel` |
| Reference | Must be bound, as `bound` or `credential_missing`, and not pinned by digest |
| Verification | A `HEAD` of the reference's manifest, made with the chosen set ([Registry request](Usage-Images-Update-Checks#registry-request)). The binding changes only if the registry answers with a digest. A failed check leaves the binding as it was |
| Anonymous choice | Deletes the binding. No registry request is made. The reference is then `unbound` |
| Unchanged choice | Choosing the set the binding already names changes nothing, makes no registry request and records nothing |
| Review | The form carries the binding it was built on. If the binding is no longer that one when the request is applied, nothing changes |
| Digest | The stored observed digest is not changed |

The rows recorded are listed under [Image events](Reference-Activity-Events-Usage#images).

## Bindings without a pull

An image pulled outside dockmin has no binding. `Adopt everything on this host` ([Adopt everything](Usage-Environments-Adopt-Everything)) binds it to the credential set whose registry reports the digest the host holds. Nothing is pulled. The same digest check serves [Bind unbound images](#bind-unbound-images).

| Item | Value |
|---|---|
| References checked | The configured image of every container and, on a Swarm manager, the image of every service, with any digest suffix removed. Each reference in canonical form, less those that already have a binding |
| Containers created by image id | At most 100 are read. When one cannot be read, or there are more, the review shows `Some containers or services could not be read, so an image in use may be missing.` |
| Local digests | The `RepoDigests` of the local image whose tags carry the reference. A Swarm service's digest suffix is not used |
| Writes | Nothing is written during the check. The binding is written when the confirmed plan is applied |

## Candidates

| Rule | Value |
|---|---|
| Sets tried | Each credential set whose registry address equals the reference's and that is granted to the environment. At most 10 are tried |
| Anonymous | Tried only when no set matched, and when a set at the address is of a provider that allows anonymous access. Never for Amazon ECR |
| Entry that reads as anonymous | Not tried as a set. It enables the anonymous check, so an entry for a public registry and no account gives `anonymous_only` ([Anonymous entries](Administration-Registries#anonymous-entries)). An entry with authentication off and a CA bundle or verification off is tried as itself |
| Request | One manifest `HEAD` for each candidate, as in [Registry request](Usage-Images-Update-Checks#registry-request), with the set's TLS settings. A `Bearer` challenge adds the token request of that registry. No manifest is read with `GET` |
| Contacted | Only addresses that have a credential set granted to the environment, entries with authentication off included |
| Amazon ECR | The set's token is obtained before its request |
| Match | The digest the registry returns is one of the local `RepoDigests` |
| Failed candidate | Not a match. It is not retried, and the review shows it beside the reference with the cause |
| Digest differs | The candidate is shown as `a different image` |

Causes shown for a failed candidate: `refused the credentials`, `has no such repository or tag`, `did not answer in time`, `could not be resolved`, `could not be reached`, `failed the TLS handshake`, `certificate not accepted`, `is limiting requests`, `reply not understood`, `credential set unavailable`.

A match shows that the set can read the image. It does not show which set pulled it, so one match binds and several are never resolved by order.

## Outcomes of the digest check

| Outcome | Shown as | Meaning | Binding |
|---|---|---|---|
| `binds` | `Binds to {set}.` | Exactly one set matched, and at most 10 sets are at the address | Offered, ticked |
| `ambiguous` | `More than one set can read this image. Choose one.` | Several sets matched, or one matched and more than 10 sets are at the address | Offered, not ticked, with a select of the matching sets and nothing preselected. Ticking without a choice is refused |
| `anonymous_only` | `The registry answered without credentials; the image needs no binding.` | No set matched and the anonymous check did | None. The box is disabled |
| `no_match` | `No credential set could be matched to the image on the host.` | No candidate matched, or no set is granted to the environment at the address | None |
| `no_local_digest` | `The host holds no registry digest for it; it was built or tagged locally.` | The local image has no `RepoDigests`. No request is sent | None |
| `pinned` | `It names a digest, so it needs no binding.` | The reference names a digest. No request is sent | None |
| `not_checked` | `Not checked: the time or reference limit was reached.` | A limit was reached before every candidate was tried, or more than 200 sets are at the address | None |

A reference is `not_checked` as a whole when any of its candidates was not checked.

## Bounds of the check

| Bound | Value |
|---|---|
| References checked | 200 for each review. References that are `pinned` or `no_local_digest` do not count. The rest, in reference order, are `not_checked` and no candidate is tried |
| Sets tried for a reference | 10, then anonymous only when none matched. More than 10 sets give `ambiguous` when one matched; more than 200 give `not_checked` |
| Requests in flight | 5 |
| One request | 10 s, or the time left of the 120 s |
| Whole check | 120 s. A request not started by then is `not_checked` |

## Writing a binding

| Item | Value |
|---|---|
| Written | For each ticked image whose choice is a set, when the confirmed plan is applied. The binding names the set chosen and keeps the matching digest as its observed digest |
| Anonymous choice | Writes nothing. The image is reported `It is read without a binding.` |
| Checks at the write | The environment may use the set, the set is at the reference's registry address, the reference is not pinned and the digest is a `sha256:` digest. The host and the registry are not contacted |
| Binding exists | A reference that has a binding, in any state, is skipped. No row is written and the binding is not changed |
| Refused | A write that fails a check is recorded as a failure, and the result page shows the product message |
| Recorded | One `image_bound` row for each binding, with `verified` `true` and `pulled` `false` ([Image events](Reference-Activity-Events-Usage#images)) |

## Bind unbound images

`Bind unbound images` on the image list binds images that have no binding to the credential set that can read them. One manifest `HEAD` for each granted set shows which sets return the digest the host holds. Nothing is pulled and nothing on the host changes.

| Item | Value |
|---|---|
| Start | `Bind unbound images` on the image list, shown while the environment is reachable. Otherwise: `The environment is not reachable`, `Test the connection, then start the review again.` |
| Flow | A review job, a review page with one form, then an apply that returns to the same review page |
| Contacted before the start | Nothing |
| Job | Shares the limits of pull, push and container jobs: 2 running for each user and 8 in the process. Over a limit: `Too many jobs are running`. Visible to the administrator who started it |
| Job ends | Cancelled: `The review was cancelled. Nothing was written.` Unexpected failure: `The review failed.` |
| Job page | `Refresh status` and `Cancel the review` while running, `Open the review` once it succeeded. The review opens by itself when ready |
| Held review | Kept for 30 minutes after it finished, for the user and the environment that started it: 2 for each user and 16 in all, the oldest dropped first. Afterwards: `The review has expired` |
| Applied twice | While an apply runs, a second apply is refused: `Already being applied` |

## Which references are checked

| Item | Value |
|---|---|
| References | Every tag of every image on the host that has no binding row, in any state. A `credential_missing` binding counts as bound |
| Checked | A reference that is tagged, unbound, has a local registry digest, and names an address where at least one credential set is granted to the environment |
| Credential set | A set granted to the environment that does not read as anonymous: authentication on, or certificate verification off, or a CA bundle. Up to 200 granted sets are read |
| Not read | Swarm services |

| Left out | Shown as |
|---|---|
| `pinned` | `Pinned by digest.` |
| `no_local_digest` | `The image has no recorded registry digest.` |
| `no_credential_set` | `No credential set at this address; updates use anonymous access.` |

- Left-out references are listed under `Not checked ({N})` with `Reference` and `Why`. The first 200 are listed, with the total.
- No request is sent for a left-out reference.

## Checks and limits

Each reference is checked as under [Candidates](#candidates): each granted set at the address in parallel, anonymous only when none matched, never a manifest `GET`, a pull or an Engine write. More than 10 sets at the address offer a reference that a tried set read with a picker.

| Bound | Value |
|---|---|
| References checked | 200 for each review, with the [bounds](#bounds-of-the-check) above. The rest are counted: `{N} not checked; start another review to check the next ones.` |
| Order | References used by a container first, then the rest, each in reference order |
| Resume point | The review starts after the last reference checked by the same user's previous review of the environment, and continues from the start when it reaches the end. Lost at a restart. Cleared by a review that leaves nothing unchecked |

## Outcomes for each image

| Outcome | Shown as | Offered |
|---|---|---|
| One set matched | The reference with the set's name and digest | Yes, bound to that set |
| Several sets matched | The reference with a select of the matching sets, `Leave unbound` selected, and each set's digest | Yes, bound to the set chosen. An image with no set chosen stays unbound |
| No set matched, the anonymous request matched | `Works without binding.` under `Not offered` | No. The image needs no binding ([anonymous](#bind-unbound-images-anonymously)) |
| Nothing matched | `Needs a credential set.` under `Not offered`, with one line `{set name}: {reason}` for each set that failed or returned another digest | No |
| Not reached | `Not checked: the limit on references or the time budget was reached.` under `Not offered` | No |

| Reason of a set | Text |
|---|---|
| Another digest | `The registry holds a different digest for this tag.` |
| A failed request | The registry client's text for the failed stage ([Results](Usage-Images-Update-Checks#results); texts in [Update checks](Troubleshooting-Images-and-Registries#update-checks)) |
| A set that could not be used | `The check failed.` |

## Review page

| Part | Content |
|---|---|
| Latest apply | After an apply: the [summary](#apply) at the top |
| Not checked | `{N} not checked; start another review to check the next ones.` while any reference was not checked |
| Form | One form for every registry with an image to bind |
| `Apply all bindings` | Shown when more than one registry has an image to bind. It applies every registry in the form |
| Registry | One section for each address: the credential sets granted there, a table of `Reference`, `Credential set` and `Digest`, and its own button |
| Registry button | `Bind these {N} images at {address}`, or `Bind the chosen images at {address}` when the registry has an image with a picker. It applies that registry only |
| Picker | A select for each image that several sets read: `Leave unbound`, then each matching set. Help: `An image that more than one set can read stays unbound unless you choose a set for it.` |
| Not offered | `Not offered ({N})`: `Reference` and `Outcome` of the checked references that are not offered, with the reason lines. At most 200 for each registry, with the total |
| Registry with nothing to bind | `No image at this address can be bound.` |
| Nothing to bind at all | `No unbound image can be bound to a credential set.` and `An image with no credential set at its address updates with anonymous access.`, with `Back to the images` |
| Nothing left after an apply | `No image is left to bind.` |
| Left out | `Not checked ({N})`, as under [Which references are checked](#which-references-are-checked) |

The form reads:

- `Each image offered below is unbound, and a credential set granted to this environment returned the digest the host holds. Confirming a registry binds its images to the sets shown, so their updates use those sets. Nothing is pulled and nothing on the host changes. Each registry is confirmed on its own.`

## Apply

| Item | Value |
|---|---|
| Confirmed | One or more registries. Refusals before anything is written are on [Credential bindings](Troubleshooting-Images-and-Registries#credential-bindings) |
| Choice | Limited to the sets that matched for that image in the review |
| Plan | A digest of the bindings the review offered for the registry. The posted choice is not in the plan |
| Plan check | Before a registry is written, the local digests, the binding rows and the credential sets granted at the address are read again and compared with the review. No request goes to a registry |
| Plan differs | That registry is `changed`: nothing is bound there and it stays on the review. The other registries apply |
| Write | Each image is bound as its own operation to the set it is offered with, or the set chosen, with the checks of [Writing a binding](#writing-a-binding) |
| Left unbound | A picker image with no set chosen is `Left unbound`: `No credential set was chosen; it stays in the review.` |
| Bound meanwhile | A reference that has a binding when it is written is `Skipped`: `It was bound in the meantime.` The rest of its registry applies |
| One fails | `Failed`, with the product message, or `The operation failed.` for an error that is not a product error. The others proceed |
| Host not readable | The unavailable page. The review is kept |
| Afterwards | The review page opens with `Latest apply` above the list. The review keeps its first expiry |
| Leaves the review | Images that were bound or skipped. A registry with nothing left to show is dropped |
| Stays | Failed and left-unbound images and changed registries, which can be applied again |

| `Latest apply` | Content |
|---|---|
| Counts | `{N} bound, {N} skipped, {N} failed, {N} changed at {registries}.`, with `, {N} left unbound` when any |
| Changed registry | `{address}: Changed since the review; nothing was bound at this address. Start a new review to see the current images.` |
| Table | `Reference`, `Result` (`Bound`, `Skipped`, `Failed` or `Left unbound`) and `Detail` |
| Bound detail | `Bound to {set name}; nothing was pulled.` |

## Recorded bindings

| Item | Value |
|---|---|
| Row | One `image_bound` row for each binding, with the set, `verified` `true`, `pulled` `false` and the batch marker ([Image events](Reference-Activity-Events-Usage#images)) |
| Failure | A binding the write refuses records a failure row with its reason |
| No row | Starting the review, a refused apply, a changed registry, a skipped reference and a left-unbound image |
| Request id | The rows of one apply share a request id ([Request id](Administration-Activity#request-id)) |

## Bind unbound images anonymously

The tool writes no anonymous binding. An image that no granted set can read but its registry serves without credentials is listed as `Works without binding.` and is checked and updated anonymously like any unbound image ([Update checks](Usage-Images-Update-Checks)). An image at an address with no granted credential set is not checked and reads `No credential set at this address; updates use anonymous access.`

A bound image takes part in update checks at once.

## See also

- [Credential bindings](Usage-Images-Credential-Bindings)
- [Images](Usage-Images)
- [Adopt everything](Usage-Environments-Adopt-Everything)
- [Registry access](Administration-Registries-Access)
- [Update checks](Usage-Images-Update-Checks)
- [Troubleshooting images and registries](Troubleshooting-Images-and-Registries#credential-bindings)
