Images are listed and managed per environment. The list and the image page are read from the host when the page loads. The update status beside each reference is the stored result of its last update check.

![Image list filtered by reference](images/Usage-Images-1.webp)

## Image references

A reference is parsed before any call to the host. Its canonical form keys the image's credential binding. Messages for a refused reference are on [Troubleshooting images and registries](Troubleshooting-Images-and-Registries#image-references).

| Part | Rule |
|---|---|
| Whole | Trimmed. At most 512 characters. ASCII, no whitespace, no control characters |
| Form | `[host[:port]/]path[:tag][@sha256:digest]` |
| Host | Present when the first segment contains `.` or `:`, or is `localhost`, and a slash follows. It follows the [address rules](Administration-Registries#address-rules), so a plain-HTTP, numeric-shorthand or malformed host is refused |
| Name | Host and path together: 1 to 255 characters. Each path component is lower-case letters and digits separated by `.`, `_`, `__` or hyphens |
| Tag | 1 to 128 characters: letters, digits, `_`, `.`, `-`; the first is not `.` or `-` |
| Digest | `sha256:` followed by 64 lower-case hexadecimal digits |
| Default tag | `latest`, added when there is neither a tag nor a digest |

### Docker Hub

| Input | Canonical form |
|---|---|
| `busybox` | `docker.io/library/busybox:latest` |
| `nginx:1.27` | `docker.io/library/nginx:1.27` |
| `myorg/app` | `docker.io/myorg/app:latest` |
| `index.docker.io/myorg/app:2`, `registry-1.docker.io/myorg/app:2` | `docker.io/myorg/app:2` |

- A name without a host is a Docker Hub name. A single path component gets the `library/` namespace.
- Hub names are shown without `docker.io/`, and without `library/` when that is the only namespace.

### Other registries and digests

| Input | Canonical form |
|---|---|
| `registry.example.com:5000/team/app` | `registry.example.com:5000/team/app:latest` |
| `Registry.Example.com/team/app:2` | `registry.example.com/team/app:2` |
| `ghcr.io/org/app@sha256:{64 hex digits}` | `ghcr.io/org/app@sha256:{64 hex digits}` |
| `busybox:1@sha256:{64 hex digits}` | `docker.io/library/busybox@sha256:{64 hex digits}` |

- A reference with a digest is pinned. Its canonical form leaves the tag out, because the host pulls by digest and ignores it.
- A pinned reference has its own binding. It is never the binding of the same repository's tag.

## Image list

Everyone who can see the environment ([Environments](Usage-Environments#access)) lists images and opens the image page. Pull and push are open to administrators and to standard users holding a grant on a remote environment. Tag, untag, remove, prune and every binding change are administrator-only ([Access control](Usage-Access-Control#what-a-standard-user-cannot-do)).

Every image on the host is listed. The list is not filtered by the viewer's access.

| Item | Value |
|---|---|
| Columns | Select (administrators), Image, Size, Created, Used by, Actions |
| Select column | A checkbox per image, for [bulk removal](Usage-Images-Remove-and-Prune#bulk-removal). Shift-click ticks a range |
| Actions column | `Details` for everyone; `Pull again` when the image has a tag and the user may pull; `Remove` for administrators |
| Order | The lowest reference in the form shown, ignoring case. Images with no tag come last. The Image, Size and Created headers sort the list |
| Count | `{N} images`; with a filter, `{N} images match these filters` (`1 image matches these filters`) |
| Total | `{size} for all images on this host.` after the count |
| Reference shown | The tags; the digests when the image has no tag |
| Used by | Names of up to 10 containers the viewer may see, linked; `and N others` for the rest |
| Buttons | `Pull image` for users who may pull; `Prune images`, `Remove selected...` and, while the environment is reachable, `Bind unbound images` for administrators |
| Empty list | `This host has no images.` (administrators); `You cannot see any images on this host. Ask an administrator for access to more images.` (standard users) |
| Empty result of a filter | `No matching images` and `Change the filters, or clear them to see every image.` |

On the first page, administrators see a notice when bindings refer to images no longer on the host ([Orphaned bindings](Usage-Images-Credential-Bindings#orphaned-bindings)).

### Filters

| Filter | Values | Matches |
|---|---|---|
| `Reference contains` | At most 128 characters | Case-insensitive substring of a reference, or a prefix of the image id |
| `dangling` | `yes`, `no` | The image has no tag |
| Usage | `used`, `unused` | A container, running or not, uses the image |
| Binding | `bound`, `credential_missing`, `unbound` | At least one reference shown for the image has that [binding state](#binding-states). `anonymous` filters as `unbound` |
| `Updates` | `available` | At least one reference shown for the image has the stored status `Update available` ([Stored update status](#stored-update-status)); an out-of-date result does not count |

Filters survive paging. The `Updates available` card of the [environment page](Usage-Environments#connection-fields) opens the list filtered to images with an update.

### Total size

The line above the table gives the bytes the host's images occupy.

| Item | Value |
|---|---|
| Text | `25 images. 2.5 GiB for all images on this host.` With a filter: `3 images match these filters. 2.5 GiB for all images on this host.` |
| Figure | The Engine's `LayersSize` for images: every layer on the host, each shared layer counted once. It is not the sum of the Size column, which counts a shared layer once for each image |
| Covers | Every image on the host. A filter does not change it, and a standard user sees the same figure |
| Read | Once per full page load. Paging, sorting and filtering leave the figure as it is |
| Absent | The count shows without a total when the host does not answer, answers too much, or reports a missing or negative figure. No message is shown |

## Binding states

Each reference of an image has its own state.

| State | Shown as | Meaning |
|---|---|---|
| `bound` | `Bound to {set name}` | The reference was pulled or pushed with that credential set, or bound to it without a pull |
| `credential_missing` | `Bound set deleted` or `Registry address changed`, with `was <set name>; updates use anonymous access` | The set was deleted, or its registry address changed. The binding stays as a record and behaves as `unbound` |
| `unbound` | `Not bound` | No binding exists. Update checks and automatic updates use anonymous access to the registry in the reference |

Administrators see a link beside a reference whose binding can be changed, on the list and on the image page:

| Binding | Link | Opens |
|---|---|---|
| `credential_missing` | `Repair` | The [rebind page](Usage-Images-Credential-Bindings-Bulk#rebind-without-a-pull); for a reference pinned by digest, the pull form |
| `bound`, reference not pinned by digest | `Change credential set` | The rebind page |
| `bound`, reference pinned by digest | None | |
| `unbound` | None | |

An image that runs on the host can be bound without a pull ([Bindings without a pull](Usage-Images-Credential-Bindings-Bulk#bindings-without-a-pull)). The rules for bindings are on [Credential bindings](Usage-Images-Credential-Bindings).

## Stored update status

Each reference in the image list shows the result of its last update check and when it was made. The image page does not show it.

| State shown | When |
|---|---|
| `Up to date`, `Update available`, `Unknown`, `Pinned` | The stored result, with `checked {time}` |
| `Not checked` | No result is stored, or the result is out of date |

A stored result is out of date when the image holds other digests for the reference's repository now:

| Stored result against the image's digests now | Shown |
|---|---|
| The stored local digest is among them, or none was stored | The stored state |
| The stored local digest is not among them, and the stored registry digest is | `Up to date` |
| Neither is among them | `Not checked` |

| Item | Value |
|---|---|
| Written | After every [update check](Usage-Images-Update-Checks), whoever started it: `Check for updates`, and each `container-updater` run, dry runs included, for containers and Compose stacks |
| Describes | The image the host holds locally for the reference, compared with the registry. Swarm services store nothing: two services of one reference can run different digests, so `container-updater` checks each against the digest in the service ([Swarm services](Operations-Automation-Container-Updater-Swarm#swarm-detection)) |
| Kept | The latest result for each environment and reference. No credential is stored |
| Retention | A row checked more than 30 days ago is deleted when a later result is stored for the same environment. Deleting the environment deletes its rows |
| Not stored | A result that is `busy`, `invalid_reference` or `image_id_reference`; `credential_not_available` and `credential_mismatch` from a check a user starts; `credential_not_available` from an automation whose owner holds no grant on the bound set |
| Visible to | Everyone who can open the list |

## Image page

| Tab | Content |
|---|---|
| Overview | Id, size, created, platform, `Used by`, the references with their binding state and actions (`Pull again`, `Untag`), and the update check |
| Configuration | Entrypoint, command, working directory, user, exposed ports, environment variables, labels |
| History | The layers, newest first: layer id, created, created by, size, tags |

- The summary offers `Pull again`, `Tag` (administrators), `Push` and `Remove` (administrators).
- `Pull again`, `Push` and `Untag` apply to tags. Digest references show the chip `digest`.
- At most 500 labels, variables and exposed ports are read; a notice reads `Only the first entries are shown.`
- An image whose configuration exceeds 4 MiB, or whose history exceeds 1 MiB, is not shown ([Limits](Reference-Limits-Images-and-Registries#image-references-and-lists)).

### Withheld from standard users

| Withheld | Shown to administrators |
|---|---|
| Entrypoint, command, environment variables (`Not shown for your role`) | Yes. Values of secret-named variables are redacted for everyone |
| Build command of each layer in the History tab | Yes |
| Values of secret-named label keys (`Redacted`) | Yes |
| Names of containers they may not see | Yes. The `Used by` count includes every container on the host |
| Name of the credential set an image is bound to, unless they hold a grant on the set | Yes. Otherwise `a credential set` |

Secret-named keys follow the rule in [Containers](Usage-Containers#tab-details).

### Host failures

An unreachable host replaces the list and the image page with an error. The messages are those of [Troubleshooting environments](Troubleshooting-Environments); image-specific messages are on [Troubleshooting images and registries](Troubleshooting-Images-and-Registries).

## Pull

Pull downloads an image to the host. It runs in the background as a [job](#pull-and-push-jobs). Standard users may pull on remote environments they hold a grant on, never on a local socket environment.

1. Select `Pull image` on the image list, or `Pull again` on a tag.
2. Enter the reference in `Image reference` and select `Continue`.
3. Read the canonical reference, its registry, its binding and the [credential picker](Administration-Registries-Access#the-credential-picker): `Anonymous (no credentials)` and the sets that fit. Choose one.
4. Select `Pull image`. The job page opens and shows the layers.
5. When the job ends, `View image` opens the image. If it failed, match the message under [Pull and push](Troubleshooting-Images-and-Registries#pull-and-push).

- `Anonymous` binds nothing. Which set a pull uses, and what the picker shows, is set out under [Which set a pull uses](Usage-Images-Credential-Bindings#which-set-a-pull-uses).
- A standard user whose reference is bound to a set they hold no grant on sees `This image is bound to a credential set you cannot use. Only an administrator can change which credential set this image uses.` and no button.
- A reference already on the host is pulled again.
- A reference with neither a tag nor a digest is pulled as `latest`. A pull never fetches every tag of a repository.
- A failed start renders the form with the heading `The image was not pulled`.

## Push

Push sends one tag of an image to the registry its reference names. Users who may pull may push.

1. On the image page, select `Push`.
2. Choose the tag in `Reference to push` and select `Continue`. The only tag is preselected.
3. Choose the credential set. The [same rules](Usage-Images-Credential-Bindings#which-set-a-pull-uses) apply.
4. Select `Push image`. The job page opens.

| Item | Value |
|---|---|
| Reference | A tag the image carries. A digest is refused |
| Credential set | A set for the registry in the tag |
| Binding | Written when the push ends cleanly |
| No tag | `This image has no tag to push.` Administrators are offered `Tag image`; others are told an administrator has to tag it |
| Failed start | The form is headed `The image was not pushed` |

The tag is checked again when the job runs. A tag moved to another image refuses the push: `This image changed since you reviewed it; nothing was changed.`

## Pull and push jobs

| Item | Value |
|---|---|
| Visible to | The user who started the job; administrators |
| Retention | Finished jobs for 15 minutes, at most 64. Jobs are held in memory and are lost on restart |
| Overall time limit | 3600 seconds. A job that reaches it ends as `outcome_unknown` |
| Cancel | The starter or an administrator, with `Cancel pull` or `Cancel push`. The transfer to the host is stopped |
| Lock | The reference is held for the whole job. Tag, untag, remove, pull, push and create on the same reference are refused as busy |
| Limits | 2 running jobs for each user, 8 in the process, the last slot kept for administrators ([Limits](Reference-Limits-Images-and-Registries#image-references-and-lists)). Container creates and recreates that pull count toward both |

The job page shows the progress of each transfer.

| Item | Value |
|---|---|
| State | `Running`, `Succeeded`, `Failed`, `Cancelled` |
| Summary | `N of M layers done`, bytes transferred of bytes known, and the share |
| Layers | At most 128 tracked, then `and N more layers`. Each shows its id (12 characters), stage and bytes |
| Stages | Queued, Waiting, Downloading, Verifying, Downloaded, Extracting, Complete, Already on the host, Preparing, Pushing, Pushed, Mounted from another repository, Working |
| Result | A message, and for a success a `View image` link |
| Success message | `Pulled {reference}.` or `Pushed {reference}.` |
| Binding result | `A binding was created for this reference.`, `The binding for this reference now names the credential set used.` or `The existing binding was kept.` |

- While the job runs the page updates live: `Progress updates live while this page is open.` `Refresh status` reloads it.
- The host's own status text and the registry's own text are never shown.
- Messages of failed and busy jobs are on [Troubleshooting images and registries](Troubleshooting-Images-and-Registries#pull-and-push).

## Tag

Tagging adds a reference to an image. Administrators only. It pulls nothing and writes no binding.

1. On the image page, select `Tag`.
2. Enter the reference in `New reference` and select `Review`. Without a tag, `latest` is used.
3. Read the review. It names the image and the reference, and states when the reference already belongs to another image, with that image's references. The other image is not removed.
4. Select `Add reference`, or `Move the reference to this image` when it moves. The image page opens with `Reference added.`

- A reference already on this image changes nothing and records nothing.
- The review carries the image that holds the reference now, or none. A different holder when the tag runs refuses it: `This image changed since you reviewed it; nothing was changed.`
- A digest cannot be assigned: `A tag is needed; a digest cannot be assigned.`

## Untag

Untag removes one tag from an image. Administrators only. The image page lists `Untag` for tags.

| Situation | Effect |
|---|---|
| The image keeps another reference | The reference is removed. The image stays |
| The reference is the last one, no container uses the image | The reference and the image are removed. The button reads `Remove reference and image` |
| The reference is the last one, containers use the image | Refused: `The image is used by one or more containers.` A separate force confirmation follows |
| Forced | The reference is removed and the image stays on the host without a reference. Containers keep using it. The button reads `Force remove reference` |

- The last reference is counted as Docker counts it: removing the last tag of a repository also drops that repository's digest references.
- The confirmation binds whether the reference is the last and the number of containers using the image. A change in either refuses the untag: `This image changed since you reviewed it; nothing was changed.`
- Success opens the image with `Reference removed.`, or the list with `Image removed.` when the image went.

## Subpages

- [Remove and prune images](Usage-Images-Remove-and-Prune)
- [Update checks](Usage-Images-Update-Checks)
- [Credential bindings](Usage-Images-Credential-Bindings)

## See also

- [Environments](Usage-Environments)
- [Containers](Usage-Containers)
- [Registries](Administration-Registries)
- [Access control](Usage-Access-Control)
- [Troubleshooting images and registries](Troubleshooting-Images-and-Registries)
- [Image events](Reference-Activity-Events-Usage#images)
