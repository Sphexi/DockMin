Container export downloads one container's configuration as a gzip archive: the state of the create form, the networks it uses and the data of the named volumes chosen. Container import prepares a container from such an archive. Administrators only.

## Export a container

Environment variables marked secret are sealed under a passphrase or left out. Every other value is written as plain text.

1. Open `Export` on the container page.
2. Read the confirmation.
3. Tick the environment variables that hold credentials, choose to seal them or leave them out, enter the passphrase twice when sealing, and tick the named volumes whose data goes into the archive.
4. Choose `Download archive`. The browser saves `container-{name}-{YYYYMMDDTHHMMSSZ}.tar.gz`. Characters of the name other than letters, digits, `_`, `.` and `-` are written `_`.

| Item | Value |
|---|---|
| Who | Administrators |
| Container | Any container the administrator can see, in any state, except the one dockmin runs in ([dockmin's own container](Usage-Containers#dockmins-own-container)) |
| Content | The create form state as [Duplicate](Usage-Containers-Recreate-and-Duplicate#duplicate) reads it for an administrator, the environment variables, the user-defined networks the container is attached to, the image reference with its digest |
| Environment values | Marked secret: sealed or left out. Not marked: written as they are ([Secret values](Usage-Export-Import#secret-values)) |
| Volumes | Named volumes the container mounts, chosen one by one. Driver `local` only |
| Bind mounts | Listed and written as they are. Their contents are not read |
| Running container | Nothing is stopped or started. The confirmation states that volume data can be inconsistent |
| Lock | Each chosen volume, from the confirmed download until it ends. The container is not locked |
| Concurrency | One export at a time on an environment, two in all, shared with volume and stack exports |
| Recorded | [Container export events](Reference-Activity-Events-Export-and-Import#container-export) |

- A user-defined network is any network not named `bridge`, `host` or `none`. Credentials in its driver options are removed and listed by key.
- Anonymous volumes are not offered and their data is not read. They are created new and empty on import.
- Data of volumes that are not chosen is not read.
- The member layout and manifest fields: [Container export archive](Reference-Archive-Formats#container-export-archive).
- What every export leaves out: [Comparison of object kinds](Usage-Export-Import#comparison-of-object-kinds).

## Export confirmation

The confirmation page creates, locks and records nothing. It carries the heading `Export container {name}?` and the subtitle `Review what the archive holds and leaves out. Nothing is read until you confirm.`

| Element | Content |
|---|---|
| Facts | `Environment`, `State`, `Image`, `Tag` (`none` when the reference has none), `Digest on this host` (`none` when the host holds none) |
| `What the archive holds` | The create form state, counted by group, such as `port mappings (2), mounts (1)`. The image reference, tag and digest. The user-defined networks, without credentials in driver options. The chosen volume data, when the container mounts a named volume |
| Alert `Everything except the secret values is written as plain text` | The command, entrypoint, labels, healthcheck command, log options and every environment value not marked secret are written as they are. Marked values are sealed or left out. Volume data is never encrypted |
| `Environment variables marked secret` | One checkbox for each variable name. Names only, never values. `Mark every variable that holds a credential.` With no variable: `The container has no environment variables.` |
| `Secret values` | Radio `Seal under a passphrase` (selected) or `Leave the values out`. Fields `Passphrase` and `Repeat the passphrase` |
| `Volume data` | One checkbox for each named volume, with `Mounted at {targets}.` and `{N} running containers mount it.` when any do |
| `Host paths` | Shown when the container has a bind mount. One line for each bind, `{source} at {target}`, with `, read-only` when it is. Bind mounts may not exist on the host that imports the archive. Their contents are not exported |
| `Networks` | One line for each user-defined network: `{name}, driver {driver}`, then `internal`, `attachable`, `IPv6` and `{N} address pools` as they apply, and `Credentials left out of the options: {keys}` when any were removed |
| `What is left out` | The settings the create form cannot carry, one sentence for each group, then the fixed list of what every export leaves out |
| Buttons | `Download archive`, `Cancel` |

Secret values:

- Sealing: `Argon2id derives the key and AES-256-GCM seals each value. The passphrase is never stored or logged; a lost passphrase loses the sealed values and the rest of the archive still imports.`
- Leaving out: `The archive records the names only and the values are entered again on import.`
- Passphrase: 12 to 1024 characters, used only when values are sealed. The passphrase is never put back into a page.
- Sealing with no variable marked uses no passphrase and does not check it.

Volume data:

| Case | What the page shows |
|---|---|
| Volume cannot be ticked | The checkbox is disabled with the reason: a driver other than `local`; a volume mounted in the container dockmin runs in, or whose `device` path it mounts; a volume that no longer exists |
| Container running, paused or restarting, or a running container mounts a listed volume | Alert `Volume data can be inconsistent`. Nothing is stopped. Text: [Volume texts](#volume-texts) |
| No named volume | `The container mounts no named volumes.` |
| Host has no image | Alert `The host has no image to use`. No volume can be ticked. Text: [Volume texts](#volume-texts) |
| Archive size | Not known until a volume is read. The archive is as large as the chosen volumes |

- The helper container for each chosen volume is created when that volume's turn comes and removed when the volume has been read, however that ends. It is named `dockmin-read-` followed by twelve characters, mounts the volume read-only, has no network and no capabilities, and is never started. Details: [Helper container](Usage-Export-Import-Volumes#helper-container).
- The confirmation form works without script.

## Volume texts

- Text under `Volume data`: `Choose the named volumes whose files go into the archive. A volume left unchosen is recorded by its mount only.`
- Alert `Volume data can be inconsistent`: `This container is {state}. If a running container writes to a chosen volume while the archive is read, the volume data can be inconsistent. A database's files are the usual case. Nothing is stopped.` The first sentence appears only when the container itself is running.
- Helper text: `For each chosen volume dockmin creates a container named dockmin-read- followed by twelve characters from the image {first 12 digits of the image id}, which is already on the host. It is never started, mounts the volume read-only, has no network and no capabilities, and is removed when its volume has been read, however that ends.`
- Alert `The host has no image to use`: `The helper container is created from an image that is already on the host, and nothing is pulled. Pull or load an image on the host, then review the export again to include volume data.`

## Export refusals

A refusal before the download starts shows a page with the message and, for a conflict or an unreachable host, a `Review again` link. Nothing is read from a volume and no helper container exists, except where the message says otherwise. Messages, causes and fixes: [Export refusals](Troubleshooting-Export-Import#export-refusals).

- The container dockmin runs in, or dockmin's own mounts being unknown.
- Passphrases that differ, a passphrase outside 12 to 1024 characters, or no secret choice.
- A marked name or chosen volume that does not belong to the container.
- An export running on the environment, or two running in the instance.
- A chosen volume held by another action, not `local`, gone, or mounted in dockmin's container.
- No image on the host for the helper container.
- A network the container is attached to that cannot be read.
- A configuration over a manifest limit ([Export and import limits](Reference-Limits-Export-and-Import#export-limits)).
- A container that differs from the confirmation.

- The review binding is a keyed hash of the container's form values including environment values, the user-defined networks, the image reference and the volumes' drivers. The key is held in memory by the dockmin process and the hash reveals no value. A restart of dockmin after the confirmation refuses the download as changed.
- The confirmation applies the checks for dockmin's own container and mounts, and for the host. It does not check the review binding, the locks or the limits.
- A request refused by the page's own checks writes no activity row. A refusal that reaches the service records a failed `container_export_started` with its reason.
- An export that fails after the download started ends without the gzip trailer. `container_exported` records that it did not complete, with the reason.

## Import a container

Import prepares one container from a container export archive in a chosen environment. It creates the user-defined networks and volumes the archive needs, fills the volumes, and opens the [create form](Usage-Containers-Create) filled from the archive. The container is created by that form.

1. Open `Import container` on the container list.
2. Choose the archive and `Upload and check`. The archive is read in full. Nothing is created.
3. Open the sealed environment values with the passphrase, or enter each secret value, when the archive holds secrets.
4. Read the review. Rename a volume whose name is in use, decide each host path, then choose `Check the choices`.
5. Choose `Create networks and volumes, then open the form`.
6. Review the form and create the container as in [Create](Usage-Containers-Create).

| Item | Value |
|---|---|
| Who | Administrators |
| Accepts | An archive whose manifest kind is `container`. A stack archive is refused at upload |
| Upload | At most 7 GiB as uploaded ([Limits](Reference-Limits-Export-and-Import#import-limits)) |
| Validation | Every member is checked before anything is created |
| Networks | Created from the archive's options when the environment has none of that name; used as they are when it has |
| Volumes | Created with the `local` driver and filled before the form opens |
| Host paths | Each bind source is kept or replaced with a new named volume |
| Name | The form's `Name` is filled from the archive. Another name is taken when the name is in use |
| Image | Nothing is pulled. The credential set for the pull is chosen on the create form |
| Container | Created by the create form, with its validation, restrictions and job. The import checks none of them |
| Overwrites | Nothing. An existing volume blocks the import until another name is chosen. An existing network is used as it is and never changed |
| Owner | The importing administrator owns each network and volume created. No other grant is carried |
| Lock | Each archived and replacing volume, while the import runs |
| Recorded | [Container import events](Reference-Activity-Events-Export-and-Import#container-import) |

- Page-by-page detail of upload, review, secret values, confirmation and the create form: [Container import](Usage-Export-Import-Containers-Import).
- Import failure behaviour: [Import failure](Troubleshooting-Export-Import#import-failure).

## Subpages

| Page | Content |
|---|---|
| [Container import](Usage-Export-Import-Containers-Import) | Upload and archive checks, review, secret values, confirmation, create form |
| [Troubleshooting](Troubleshooting-Export-Import) | Export and import messages |

## See also

- [Export and import](Usage-Export-Import)
- [Volume export and import](Usage-Export-Import-Volumes)
- [Containers](Usage-Containers)
- [Create a container](Usage-Containers-Create)
- [Container export archive](Reference-Archive-Formats#container-export-archive)
- [Archive security notes](Reference-Security-Archives)
