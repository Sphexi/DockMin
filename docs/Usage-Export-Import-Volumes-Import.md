Volume import reads a volume export archive, shows what it holds, creates one new volume and writes the archive's files into it. Administrators only. Overview: [Volumes](Usage-Export-Import-Volumes#import-a-volume).

## Upload

Choose `Import volume` on the volume list, then the archive. The heading is `Import volume`, with the environment name and badge.

| Item | Value |
|---|---|
| Panel `Upload an archive` | `The archive must have been written by a volume export. It is checked in full before anything is created, and you review what it holds before the volume is created.` |
| Field `Archive` | Required file, `.gz`, `.tgz` or `application/gzip`. A `.tar.gz` file written by a volume export, up to 7 GiB as uploaded ([Limits](Reference-Limits-Export-and-Import#import-limits)) |
| Refused at upload | Devices, FIFOs, sockets, absolute names, names containing `..` and entries below a symbolic link |
| Buttons | `Upload and check`, `Cancel` |
| Result | A valid archive opens the review. A refused archive shows the message beside `Archive` and is removed from disk at once |

- The archive is read in full before the review is shown, and again while it is sent to the Engine. Both reads apply every rule in [Accepted and refused entries](#accepted-and-refused-entries).
- Messages: [Volume import archive](Troubleshooting-Export-Import-Volumes#volume-import-archive).
- The proxy limits for the upload: [Request and upload limits](Getting-Started-Installation-Reverse-Proxy#request-and-upload-limits).

## Review

The review creates and records nothing. It carries the heading `Review the import` and the subtitle `Nothing has been created yet. Check what the archive holds, then confirm.`

| Section | Content |
|---|---|
| `The archive` | Environment, format version, export time, source volume, size as uploaded, file data size, `{N} devices or FIFOs` left out when exported, SHA-256 of the uploaded file |
| Entries | `{N}: {n} files, {n} directories, {n} symbolic links, {n} hard links` |
| `The volume this creates` | `Name` (required, defaults to the source name), `Driver` (defaults to the archive's), `Driver options` rows (default to the archive's), and the note on removed credential keys |
| `Labels` | The labels that will be applied and the labels that will not |
| `What happens` | The six statements below and a description of the helper container |
| Buttons | `Import volume` (absent when the host has no image), `Back to volumes`, `Discard the upload` |

| Element | Text |
|---|---|
| Alert, name exists | `A volume named {name} already exists on this host and is left as it is. Choose another name.` |
| `Name` help | `At least two characters: letters, digits, underscore, period and hyphen, starting with a letter or digit. The name must not exist on the host.` |
| `Driver` help | `Only the local driver can be imported. Leave empty for local.` |
| `Driver options` help | `Passed to the driver as they are. For the local driver, type, device and o bind a host path or mount a remote filesystem.` |
| Removed keys present | `Left out when the volume was exported, because they can hold credentials: {keys}. Enter them above if the volume needs them.` |
| No key removed | `No driver option was left out of the archive.` |
| No image on the host | Alert `The host has no image to use`: pull or load an image on the host, then review the import again |

Alert `This volume uses storage outside Docker's volume directory`:

- Shown when the option rows carry a `device` option, or a `type` other than empty or `tmpfs` (compared without regard to case). Facts `Type` and `Host path or share`.
- The archive's files are written onto it with the owners and modes archived. Removing a volume does not remove files written to a host path or share, so they stay there if the import fails or the volume is removed later.
- The import refuses unless the path or share is empty.
- Checkbox `Write the archive's files to the host path or share named above.` must be ticked.

`What happens` states:

- `The volume becomes yours, as when you create one.`
- `Files are written as archived: their numeric owner ids and modes are kept, except that setuid and setgid bits are cleared. A container that mounts the volume runs with whatever the files contain.`
- `The data directory's own owner and mode are not applied; the new volume's root keeps Docker's defaults.`
- `Extended attributes other than user. ones are not applied`, with `({N} entries carried some)` when entries carried others.
- `The new volume is read before anything is written. If it holds any file, nothing is written and the volume this import created is removed.`
- `If the data cannot be written, the volume this import created is removed.` With a host path or share: `Files already written to the host path or share are not removed with it.`

Credentials are shown nowhere. The review lists the keys the export removed, never a value. The option rows are added by a form post that imports nothing.

## Result and discard

`Import volume` shows the result page. The upload is removed once the volume has been created, so a second submission shows `The upload is gone`.

| Element | Text |
|---|---|
| Heading | `Volume imported`, with the environment name. Buttons `Open the volume`, `Back to volumes` |
| Status | `The volume {name} was created and holds the archived data.` |
| Facts | Environment, Driver, Entries written, File data, Labels applied (count), Labels dropped (the keys, or `None`), Owner |
| Owner | `You`, or `Not recorded. An administrator can assign access to the volume.` when the owner could not be saved |

`Discard the upload` removes the held upload and returns to the list with `The upload was discarded. Nothing was changed.` A discard while the upload is being imported removes nothing and shows `The upload is being imported and was not discarded.` on the review.

## Accepted and refused entries

| Rule | Value |
|---|---|
| Compression | gzip only |
| First entry | A regular file named `manifest.json` |
| Last entry | `skipped.json` when present. An entry after it is refused |
| Every other entry | `data`, or a name below `data/` |
| `data/` | May appear once, as a directory. It is not written |
| Empty archive | An archive with no entry below `data/` is refused |

| Entry type | Result |
|---|---|
| Regular file | Written with its content |
| Directory | Written |
| Symbolic link | Written as a link with its target as stored. An absolute target is stored as written. A relative target that resolves outside the volume's root is refused |
| Hard link | Written as a hard link. The target must be a regular file that comes earlier in the archive, named relative to `data/` |
| Character device, block device, FIFO, socket, sparse file (including PAX `GNU.sparse.` records), any other type | Refused |

Names refused:

- An absolute name.
- A name with a `..` component.
- A name with an empty or `.` component below `data/`, such as `data//x` or `data/./x`.
- A name with a control character, or a name that is not valid UTF-8.
- A path, component or depth over the name limits, or names that together take more than the name space allowed ([Limits](Reference-Limits-Export-and-Import#archive-entry-limits)).
- A name that appears twice, or a name used as both a file and a directory.
- An entry below a symbolic link of the archive.
- An owner uid or gid outside 0 to 4294967295, including a negative number in the header.
- A negative size, or a directory entry with a size.
- More extension headers for one entry than the limit allows.
- A hard link target that fails the name rules or is not an earlier regular file.

A `skipped.json` that is not an object with an integer `count` of 0 or more, or that exceeds its size limit, is refused as `The file is not a readable volume export archive.` A manifest that is not valid, or has a `format_version` the reader cannot read, is refused with the messages in [Volume import archive](Troubleshooting-Export-Import-Volumes#volume-import-archive).

Layout and format versions: [Volume export archive](Reference-Archive-Formats#volume-export-archive).

## Modes and owners

| Property | Result |
|---|---|
| Owner uid and gid | Kept as archived, numerically. Owner names are not applied |
| Permission bits | Kept as archived, except the setuid and setgid bits, which are cleared. The sticky bit is kept |
| Modification time | Kept as archived, clamped to 0 to 17179869184 seconds. A negative time is read as 0 |
| Extended attributes | Only `user.` attributes are applied. Others are dropped and counted on the review |
| A directory with no entry of its own | Created by the Engine with owner `0:0` and mode `0755` |
| The volume's root | The `data/` entry's owner and mode are not applied. The root keeps Docker's defaults for a new volume |
| Existing content | None. The volume is new |

- The files are written as archived. A container that mounts the volume runs with whatever the files contain.
- An application that runs as a non-root user reads its data only if the archived uid and gid match the user it runs as on the target.

## Labels

| Label | Result |
|---|---|
| `com.docker.stack.namespace`, and every label beginning `com.docker.compose.` or `dockmin.`, matched without regard to case | Not applied. Listed as dropped |
| `com.docker.volume.anonymous` | Not applied. Listed as dropped |
| Every other label | Applied as archived. Not editable on the review |
| `dockmin.import` | Added by the import to the volume it creates, with a value unique to that import. It is not on the review |

- The review shows applied labels as `Label` and `Value`, with values cut to 256 characters, or `The archive carries no labels to apply.`
- Dropped labels read `Not applied, because they grant access to a stack, belong to dockmin or are set by Docker:` followed by the keys, or `No label was dropped.`
- A label set that fails the [create rules](Usage-Volumes#create) refuses the import.
- The review and the result page list each dropped key. The activity row records their count.

## Driver and options

| Item | Result |
|---|---|
| Defaults | The archive's driver and options |
| Editable | `Driver` and the option rows, on the review. Rules as [Create](Usage-Volumes#create) for an administrator |
| Driver | `local`, or empty. Any other driver is refused, at upload when it is the archive's and on confirmation when it is typed |
| Options | Up to 32 rows ([Limits](Reference-Limits-Networks-and-Volumes#volumes)). Written to the volume as entered |
| Removed credentials | Options the export removed are not restored. The review lists their keys. Enter them in the option rows if the volume needs them |
| `device` option | Refused when the path is, holds or lies inside a source of a mount of dockmin's own container, or while dockmin's own mounts on the host are unknown |
| Protected paths | A path with a `..` component or a control character is treated as protected. The root directory is above every source |
| Host path or share | A `device` option, or a `type` other than empty or `tmpfs`, needs the confirmation checkbox on the review. Without it the import is refused before anything is created |
| Confirmation binding | The confirmation is bound to the archive's digest, the type and the device. A different type or device needs a new confirmation |

- A volume with the options `type`, `device` and `o` binds a host path or mounts a remote filesystem. The files are written to that path when the helper mounts the volume.
- A `device` path that is not a source of dockmin's own container is checked only for the confirmation and for the empty target.
- The path is compared with repeated slashes and `.` components collapsed, and a relative path is read from the root directory.

## Name collision

| Case | Result |
|---|---|
| Review | When the name exists, the alert shows above `Name`. `Import volume` is still offered |
| Confirmation | The name is checked on the host while the volume name is held. A name that exists shows the review again with `A volume with this name already exists.` at `Name`, the typed values kept and the upload still held |
| Existing volume | Never written to, replaced or adopted |
| Name taken between the check and the create | The volume the host returns must carry this import's `dockmin.import` label. A volume without it is refused with `A volume with this name already exists.`, nothing is written to it and it is left as it is |
| Stale access control | An access control left on the name by a volume removed outside dockmin is replaced by the new owner's |

## Held uploads

| Item | Value |
|---|---|
| Location | A private directory under the data directory, readable by the dockmin user only |
| Usable by | The user and environment that uploaded it. Any other use shows `The upload is gone` |
| Count | One for each user. A newer upload replaces the earlier one. Four in all. No hold is evicted. An upload is refused while the holds of other users and running imports fill the four |
| Message when full | `Other uploads are waiting for review. Try again when one has been imported or discarded.` |
| Lifetime | 30 minutes from the upload. An upload whose import is running never expires and is never dropped |
| Digest | SHA-256 of the file, shown on the review and sent back with the confirmation. A different digest is refused |
| Backups | Not part of a backup archive |

The upload is removed on a refused archive, a failed upload, a newer upload by the same user, discard, expiry, shutdown and start, and when the volume has been created, whether the import then succeeds or fails.

The upload is kept after a refusal that created nothing: name in use, invalid fields, a changed digest, no helper image, an unusable helper image, a host path or share not confirmed, an import already running, an unreachable host, a busy volume, a protected path. It is also kept when the new volume was not empty.

Limits: [Export and import](Reference-Limits-Export-and-Import#held-uploads).

## Import helper

| Item | Value |
|---|---|
| Image | An image already on the host, chosen as for [export](Usage-Export-Import-Volumes#helper-container). Nothing is pulled. A host with no image cannot import |
| Name, label, state | As for export: `dockmin-read-{12 hexadecimal digits}`, `dockmin.role=file-reader`, state `created`, never started |
| Isolation | The new volume is mounted read-write. No network, read-only root filesystem, all capabilities dropped |
| Write | One Engine archive call, sent as a chunked tar body |
| Source | The held file, validated again and rewritten as it is sent: setuid and setgid bits cleared, owner names emptied, names relative to the volume, and the `data/`, `manifest.json` and `skipped.json` entries left out |
| Visible | The helper is listed with the other containers while it exists |
| Removed | When the import ends by completion, failure, client disconnect or cancellation, with its anonymous volumes. The volume is not removed by this step. Leftover helpers are swept as for export |
| Recorded | The helper's full container id and whether it was removed, on the volume import activity row |

## Refusals

A refusal at the confirmation shows a page with the message. A refusal that created nothing keeps the upload held and carries a `Review again` link for a conflict, a Docker failure or an unreachable host. Messages, causes and fixes: [Volume import confirmation](Troubleshooting-Export-Import-Volumes#volume-import-confirmation) and [Volume import failure](Troubleshooting-Export-Import-Volumes#volume-import-failure).

- Refused: a field that fails validation, a driver that is not `local`, a `device` option naming a path dockmin's container mounts, a name that exists, a volume held by another action, no helper image or an unusable one, a host path or share not confirmed, an upload already being imported, a new volume that is not empty, Docker refusing the volume's configuration, an unreachable host.
- Failure after the volume was created: the helper is removed, then the volume this import created, without force. The upload is removed. A volume that existed before the import is never removed.
- When the volume cannot be removed, remove it from the volumes list.
- A request cancelled or a client that leaves during the create or write removes the helper and the volume.
- A request cancelled while the owner is being saved keeps the volume and its data.
- When the owner cannot be saved, the volume and its data stay, the result page shows `Owner: Not recorded.` and an administrator can assign access.
- The owner is saved last, so a failed import changes no access control.

## See also

- [Volume export and import](Usage-Export-Import-Volumes)
- [Export and import](Usage-Export-Import)
- [Volumes](Usage-Volumes)
- [Volume export archive](Reference-Archive-Formats#volume-export-archive)
- [Export and import limits](Reference-Limits-Export-and-Import)
- [Troubleshooting export and import](Troubleshooting-Export-Import)
