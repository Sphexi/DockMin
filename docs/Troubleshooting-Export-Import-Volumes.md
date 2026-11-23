Messages shown when a volume export or import is refused or fails, with the cause and what to do. Container messages are on [Troubleshooting export and import](Troubleshooting-Export-Import).

## Volume export refusals

A refusal before the download starts shows a page with the message. Nothing is read from the volume and no helper container is created, except for a volume that cannot be read.

| Message | Cause | Fix |
|---|---|---|
| Not found | The user is not an administrator, the name is not a valid volume name, or the volume does not exist or is not visible | [Access control](Usage-Access-Control#roles) |
| `The volume {name} is mounted in the container dockmin runs in. It cannot be exported from dockmin.` | The volume is mounted in dockmin's container, or its `device` option is, holds or lies inside a source of one of dockmin's mounts | None. The volume cannot be exported from dockmin |
| `dockmin cannot establish which volumes its own container mounts on this host, so no volume here can be exported until it can.` | dockmin's own mounts on the host are not known. No volume on that host can be exported | [Containers](Usage-Containers#dockmins-own-container) |
| `Only volumes of the local driver can be exported. A plugin driver can run code on the host when its volume is mounted.` | The driver is not `local` | None. Only `local` volumes are exported |
| `This volume changed since you reviewed it; nothing was changed.` | The creation time differs from the confirmation's | Review the export again |
| The busy message | Another action holds the volume | [Busy volumes](Usage-Volumes#busy-volumes) |
| `A volume export is already running on this environment. Try again when it has finished.` | An export, of a volume, stack or container, runs on the environment | Try again when it has finished |
| `Too many volume exports are running. Try again shortly.` | Two exports run in the instance | Try again shortly |
| `The volume no longer exists.` | The volume was removed after the review | [Volumes](Usage-Volumes) |
| `The host has no image to create the helper container from. Pull or load an image on the host, then review the export again.` | The host has no image, or the image the confirmation named is gone | Pull or load an image on the host, then review the export again |
| `The image the confirmation named declares a volume where the helper mounts the volume. Review the export again.` | The image named declares a volume at or below the helper's mount point | Review the export again |
| `Docker refused to create the helper container.` | Docker refused to create the helper | [Helper container](Usage-Export-Import-Volumes#helper-container) |
| `Docker could not mount or read the volume.` | Docker answered the helper or the stream with an error | [Helper container](Usage-Export-Import-Volumes#helper-container) |
| `Docker could not read the volume's contents.` | Docker could not read the volume. The helper is removed before the page is shown | [Helper container](Usage-Export-Import-Volumes#helper-container) |

## Volume import archive

| Message | Cause | Fix |
|---|---|---|
| `The file is not a gzip archive.` | The first two bytes are not a gzip header | [Upload](Usage-Export-Import-Volumes-Import#upload) |
| `The file is not a readable volume export archive.` | A truncated or corrupt gzip or tar stream, an invalid `skipped.json`, a directory entry with a size, a negative size, uid or gid, too many extension headers for one entry, or an unreadable modification time | [Upload](Usage-Export-Import-Volumes-Import#upload) |
| `The archive was not written by a volume export: it does not start with manifest.json.` | The first entry is not `manifest.json` | [Upload](Usage-Export-Import-Volumes-Import#upload) |
| `The archive's manifest.json is not a valid volume manifest.` | `manifest.json` is too large, not JSON, has a missing or invalid `format_version`, has a missing or unknown field, has `kind` other than `volume`, or has `data_path` other than `data` | [Volume export archive](Reference-Archive-Formats#volume-export-archive) |
| `The archive's format version is {N}; this build reads up to 1.` | The `format_version` is above the reader's | [Format versions](Reference-Archive-Formats#format-versions) |
| `The archive holds an entry that is not a file, directory or link, such as a device, FIFO or socket.` | An entry of a refused type, or a PAX sparse record | [Accepted and refused entries](Usage-Export-Import-Volumes-Import#accepted-and-refused-entries) |
| `The archive holds an entry with an absolute name.` | An absolute name | [Accepted and refused entries](Usage-Export-Import-Volumes-Import#accepted-and-refused-entries) |
| ``The archive holds an entry whose name contains `..`.`` | A `..` component | [Accepted and refused entries](Usage-Export-Import-Volumes-Import#accepted-and-refused-entries) |
| `The archive holds an entry with a name that is too long.` | A name or component over the limit | [Limits](Reference-Limits-Export-and-Import#archive-entry-limits) |
| `The archive holds an entry nested too deeply.` | Too many components below `data/` | [Limits](Reference-Limits-Export-and-Import#archive-entry-limits) |
| `The archive's entry names take more space than allowed.` | Entry names over the name budget | [Limits](Reference-Limits-Export-and-Import#archive-entry-limits) |
| `The archive holds an entry with an unusable name or link target.` | An unusable name, or a symbolic link target that is empty, has a control character or is too long | [Accepted and refused entries](Usage-Export-Import-Volumes-Import#accepted-and-refused-entries) |
| `The archive holds an entry outside its data directory.` | An entry that is not below `data/`, or that follows `skipped.json` | [Accepted and refused entries](Usage-Export-Import-Volumes-Import#accepted-and-refused-entries) |
| `The archive holds the same name twice.` | A repeated name | [Accepted and refused entries](Usage-Export-Import-Volumes-Import#accepted-and-refused-entries) |
| `The archive uses a name as both a file and a directory.` | A name used as a file and a directory | [Accepted and refused entries](Usage-Export-Import-Volumes-Import#accepted-and-refused-entries) |
| `The archive holds an entry below a symbolic link.` | An entry below a symbolic link of the archive | [Accepted and refused entries](Usage-Export-Import-Volumes-Import#accepted-and-refused-entries) |
| `The archive holds a symbolic link whose relative target leaves the volume.` | A relative symbolic link target that leaves the volume | [Accepted and refused entries](Usage-Export-Import-Volumes-Import#accepted-and-refused-entries) |
| `The archive holds a hard link to a file that does not come earlier in the archive.` | A hard link whose target is not an earlier regular file | [Accepted and refused entries](Usage-Export-Import-Volumes-Import#accepted-and-refused-entries) |
| `The archive holds an entry with an owner id out of range.` | An owner id outside 0 to 4294967295 | [Accepted and refused entries](Usage-Export-Import-Volumes-Import#accepted-and-refused-entries) |
| `The archive holds more entries than the limit allows.` | More than 2,000,000 entries, counting each extension header as one | [Limits](Reference-Limits-Export-and-Import#import-limits) |
| `The archive extracts to more than the size limit.` | File data over 64 GiB, or more decompressed bytes than the ceiling | [Limits](Reference-Limits-Export-and-Import#import-limits) |
| `The archive holds no data.` | No entry below `data/` | [Upload](Usage-Export-Import-Volumes-Import#upload) |
| `Only volumes of the local driver can be imported. A plugin driver can run code on the host when its volume is mounted.` | The manifest's driver, or the driver typed on the review, is not `local` | Leave `Driver` empty or `local` |
| `The archive is larger than the upload limit.` | The upload exceeds 7 GiB | [Limits](Reference-Limits-Export-and-Import#import-limits) |
| `There is not enough free space on the data volume for this upload.` | The data volume has less than 256 MiB free after the upload's size | [Free space](Reference-Deployment#free-space) |
| `Other uploads are waiting for review. Try again when one has been imported or discarded.` | The four held-upload slots are full | Try again when one has been imported or discarded |

## Volume import confirmation

A page for a refusal that created nothing keeps the upload held and carries a `Review again` link for a conflict, a Docker failure or an unreachable host.

| Message | Cause | Fix |
|---|---|---|
| Not found | The user is not an administrator, or an id in the address has the wrong form | [Access control](Usage-Access-Control#roles) |
| `This upload is no longer held. Upload the archive again; nothing was changed.` | The upload is not held for this user and environment | Choose `Upload the archive again` |
| `The archive changed since you reviewed it; nothing was changed.` | The digest differs from the review's | [Held uploads](Usage-Export-Import-Volumes-Import#held-uploads) |
| The field's message | A field fails validation. The driver typed is not `local`: the `local` driver message above, at `Driver` | Correct the field |
| `The volume's device option names a path that the container dockmin runs in has mounted, or dockmin cannot establish which paths it mounts. Data cannot be imported into it from dockmin.` | The `device` option names a protected path, or dockmin's mounts are unknown | [Driver and options](Usage-Export-Import-Volumes-Import#driver-and-options) |
| `A volume with this name already exists.` at `Name` | The name exists, or the created volume does not carry this import's label | Choose another name |
| The busy message | Another action holds the volume being imported | [Busy volumes](Usage-Volumes#busy-volumes) |
| `The host has no image to create the helper container from. Pull or load an image on the host, then review the import again.` | The host has no image, or the image the review named is gone | Pull or load an image on the host, then review the import again |
| `The image the review named declares a volume where the helper mounts the new volume. Review the import again.` | The image named declares a volume at or below the helper's mount point | Review the import again |
| `Confirm that the archive's files may be written to the host path or share named above.` at `confirm_mount` | The options bind a host path or share and the checkbox is not ticked, or is for another type or device | Tick `Write the archive's files to the host path or share named above.` |
| `This upload is already being imported.` | An import of this upload is running | [Refusals](Usage-Export-Import-Volumes-Import#refusals) |
| `The new volume already holds files, so nothing was written to it and the files that are there were not touched.` followed by the removal sentence | The new volume holds a file, or cannot be read as empty. The upload stays held | [Review](Usage-Export-Import-Volumes-Import#review) |
| `Docker refused this volume configuration.` | Docker refused the volume's configuration. An administrator sees the Engine's message under `Docker said` | [Driver and options](Usage-Export-Import-Volumes-Import#driver-and-options) |

## Volume import failure

| Message | Cause | Fix |
|---|---|---|
| `The archive could not be written to the new volume. The volume this import created was removed.` | The data could not be written after the volume was created: host unreachable, the Engine refused the archive, the archive no longer passes validation, or the helper could not be created | [Refusals](Usage-Export-Import-Volumes-Import#refusals) |
| `The archive could not be written to the new volume. The volume this import created could not be removed; remove it from the volumes list.` | The write failed and the volume could not be removed | Remove the volume from the volumes list ([Remove](Usage-Volumes#remove)) |
| `The archive could not be written to the new volume. The volume this import created was removed. Files already written to its host path or share are not removed with it.` | The write failed on a volume bound to a host path or share | [Review](Usage-Export-Import-Volumes-Import#review) |

| Stage | Result |
|---|---|
| Before the volume is created | Nothing is changed. The upload stays held, except after the upload is gone |
| The data cannot be written | The helper is removed, then the volume this import created. The upload is removed |
| The new volume holds any file | Nothing is written. The helper is removed, then the volume. The upload stays held |
| The request is cancelled during the create or write | The helper is removed, then the volume |
| The request is cancelled while the owner is being saved | The volume and its data stay |
| The owner cannot be saved | The volume and its data stay. The result page shows `Owner: Not recorded.` |

Only the volume the import created is removed, without force. A volume that existed before the import is never removed.

## See also

- [Volume export and import](Usage-Export-Import-Volumes)
- [Volume import](Usage-Export-Import-Volumes-Import)
- [Busy volumes](Usage-Volumes#busy-volumes)
- [Export and import limits](Reference-Limits-Export-and-Import)
- [Troubleshooting export and import](Troubleshooting-Export-Import)
