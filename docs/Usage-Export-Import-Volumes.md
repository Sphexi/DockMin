Volume export downloads one volume as a gzip archive of its files and a manifest. Volume import creates one new volume from such an archive. Administrators only. The archive is not encrypted.

## Export a volume

1. Open `Export` on the volume page.
2. Read the confirmation.
3. Choose `Download archive`. The browser saves `volume-{name}-{YYYYMMDDTHHMMSSZ}.tar.gz`.

| Item | Value |
|---|---|
| Who | Administrators |
| Volume | Driver `local` only, with or without driver options. Any size |
| Read | A helper container is created on the host and never started. The volume is mounted into it read-only and the files are streamed from the Engine ([Helper container](#helper-container)) |
| Writes | Nothing on the host changes except the helper container, which is created and removed. Nothing is written to dockmin's disk |
| Lock | The volume is held until the download ends ([Busy volumes](Usage-Volumes#busy-volumes)) |
| Concurrency | One export at a time on an environment, two in all, shared with stack and container exports ([Limits](Reference-Limits-Export-and-Import#export-limits)) |
| Running containers | A running container does not stop the export |
| Import | An export archive is imported as a new volume ([Import a volume](#import-a-volume)) |
| Recorded | [Volume export events](Reference-Activity-Events-Export-and-Import#volume-export) |

- A volume with driver options (NFS, CIFS) is not refused. The Docker host mounts the storage when the volume is read.
- Archive layout and manifest: [Volume export archive](Reference-Archive-Formats#volume-export-archive).

## Export confirmation

The confirmation reads, creates and records nothing. Heading `Export volume {name}?`, subtitle `Review the volume below. Nothing is read until you confirm.`

| Element | Content |
|---|---|
| Facts | Driver, Created, Environment. The volume's size is not shown |
| `What the archive holds` | Every file under `data/` with its mode, numeric owner ids, timestamps and symbolic links |
| `manifest.json` | The volume's name, driver, labels and driver options. Credentials in driver options are left out and listed by key |
| Left out | Device files and FIFOs, listed in `skipped.json`. Sockets are not read |
| Alert `The archive is not encrypted` | `The archive holds the volume's files as they are. Anyone who holds the file can read everything in the volume.` |
| Alert `The volume is in use` | Shown when a container in state `running`, `paused` or `restarting` mounts the volume. It names up to 10 containers and counts the rest |
| Alert text | Writes while the archive is read can leave it inconsistent. A database's files are the usual case. Nothing is stopped |
| No container running | `No running container mounts the volume.` |
| `The helper container` | A description of the helper and the image it is created from |
| Buttons | `Download archive`, `Cancel` |
| No image on the host | Alert `The host has no image to use`, and no download button |
| Alert text | `The helper container is created from an image that is already on the host, and nothing is pulled. Pull or load an image on the host, then review the export again.` |

- The helper is created from the image the confirmation showed. The image is checked again when the download starts.
- The confirmation form works without script.

## Export refusals

A refusal before the download starts shows a page with the message. Nothing is read from the volume and no helper container is created, except for a volume that cannot be read, where the helper is removed before the page is shown. Messages, causes and fixes: [Volume export refusals](Troubleshooting-Export-Import-Volumes#volume-export-refusals).

- The volume is refused when it is mounted in the container dockmin runs in, when its `device` option is, holds or lies inside a source of one of dockmin's own mounts, or when dockmin's own mounts on the host are not known. No volume on a host with unknown mounts can be exported.
- The volume is refused when its driver is not `local`: a plugin driver can run code on the host when its volume is mounted.
- The volume is refused when its creation time differs from the confirmation's, when another action holds it, or when it was removed after the review.
- The volume is refused when an export already runs on the environment or two run in the instance. A running stack or container export counts against these limits.
- The volume is refused when the host has no image for the helper, when the named image declares a volume where the helper mounts the volume, or when Docker refuses to create the helper or cannot mount or read the volume.
- A host that is unreachable or answers unexpectedly shows the failure message of the host.
- The confirmation applies the same checks for dockmin's own volumes, mounts and plugin drivers. It does not check the creation time, the lock or the limits.

## What is left out

| Left out | Where it is recorded |
|---|---|
| Device files and FIFOs | `skipped.json`, and the count in `skipped` on the volume export activity row |
| Unix sockets | Nowhere. They are absent from the archive and from `skipped.json` |
| Entries of any other member type | `skipped.json` with type `other` |
| The volume's resource control (owner, teams) | Not exported |
| Credential option keys and values | The keys are listed in `removed_option_keys` of the manifest. No value is recorded |
| Labels `com.docker.compose.*`, `com.docker.stack.namespace`, `dockmin.*` | Not recorded |

## Helper container

The helper reads a volume for export and receives files for import ([Import helper](Usage-Export-Import-Volumes-Import#import-helper)).

| Item | Value |
|---|---|
| Image | An image already on the host. Nothing is pulled |
| Image choice | Smallest first, at most 16 inspected. The first that declares no `VOLUME` is used. When every one inspected declares a volume, the smallest is used. An image that declares a volume where the helper mounts the volume is never chosen |
| Name | `dockmin-read-{12 hexadecimal digits}` |
| Label | `dockmin.role=file-reader` |
| State | `created`, always. The container is never started and no code from the image runs |
| Isolation | The volume is mounted read-only. No network, read-only root filesystem, all capabilities dropped |
| Read | The Engine's container archive call for the mount point. The archive's top directory becomes `data/` |
| Visible | The helper is listed with the other containers on the host while it exists |
| Removed | When the download ends by completion, failure, client disconnect or cancellation. Anonymous volumes the image declared are removed with it. The exported volume is never removed |
| Removal refused | The activity row records that the helper was not removed |
| Leftover helpers | A helper in state `created` for over 10 minutes is removed with its anonymous volumes when the next helper is created on that environment, unless an export is still using it |
| Recorded | The helper's full container id on the volume export activity row |

## Import a volume

Import creates one new volume from a volume export archive and writes the archive's files into it.

1. Open `Import volume` on the volume list.
2. Choose the archive and `Upload and check`. The archive is read in full. Nothing is created.
3. Read the review. Change the name, driver or driver options if needed.
4. Choose `Import volume`. The result page opens.

| Item | Value |
|---|---|
| Who | Administrators |
| Accepts | Only an archive written by a volume export. A plain tar file, or any archive that does not start with `manifest.json`, is refused |
| Creates | A new volume on the host the environment connects to. On a Swarm environment that is the manager the environment reaches, no other node. An existing volume is never written to, replaced or adopted |
| Owner | The importing administrator, as for a created volume |
| Write | A helper container is created on the host and never started. The new volume is mounted into it read-write and the files are sent to the Engine |
| Empty target | The new volume is read through the helper before any write. A volume that holds any file is refused, the volume this import created is removed and the upload is kept |
| Host path or share | Files already written stay on the host when the volume is removed |
| Disk | The upload is kept in a private directory under the data directory until the import ends |
| Lock | The volume name is held from the absence check until the owner is saved |
| Recorded | [Volume import events](Reference-Activity-Events-Export-and-Import#volume-import) |

Upload, review, entry rules and failure behaviour: [Volume import](Usage-Export-Import-Volumes-Import).

## Subpages

| Page | Content |
|---|---|
| [Volume import](Usage-Export-Import-Volumes-Import) | Upload, review, accepted entries, modes, labels, driver, held uploads |
| [Troubleshooting](Troubleshooting-Export-Import) | Export and import messages |

## See also

- [Export and import](Usage-Export-Import)
- [Container export and import](Usage-Export-Import-Containers)
- [Volumes](Usage-Volumes)
- [Volume export archive](Reference-Archive-Formats#volume-export-archive)
- [Archive security notes](Reference-Security-Archives#volume-export)
- [Troubleshooting export and import](Troubleshooting-Export-Import)
