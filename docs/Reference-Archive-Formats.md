dockmin writes four kinds of archive: a backup, a container export, a stack export (Compose and Swarm) and a volume export. All are gzip-compressed tar files. This page gives each layout, member order and format version.

## Schema files

| Archive | Manifest | Schema file |
|---|---|---|
| Backup | `manifest.json` | [`schemas/backup-manifest-v1.schema.json`](https://github.com/Sphexi/DockMin/blob/main/schemas/backup-manifest-v1.schema.json) |
| Container export, Compose stack export, Swarm stack export | `manifest.json` | [`schemas/export-manifest-v2.schema.json`](https://github.com/Sphexi/DockMin/blob/main/schemas/export-manifest-v2.schema.json) |
| Container export, Compose stack export, Swarm stack export | `integrity.json` | [`schemas/export-integrity-v2.schema.json`](https://github.com/Sphexi/DockMin/blob/main/schemas/export-integrity-v2.schema.json) |
| The same exports, format version 1 | `manifest.json` | [`schemas/export-manifest-v1.schema.json`](https://github.com/Sphexi/DockMin/blob/main/schemas/export-manifest-v1.schema.json) |
| Volume export, and each volume inside another export | `manifest.json`, `volumes/{index}/manifest.json` | [`schemas/volume-manifest-v1.schema.json`](https://github.com/Sphexi/DockMin/blob/main/schemas/volume-manifest-v1.schema.json) |

- The schema files hold every manifest field, its type and its meaning. A manifest field that is not in the schema is refused by a reader.
- The security properties of the archives, including what is never in one: [Archive security](Reference-Security-Archives).
- Size and count limits of each archive: [Limits](Reference-Limits-Administration#backups-and-restore) and [Limits](Reference-Limits-Export-and-Import#export-limits).

## Backup archive

A backup is a gzip-compressed tar named `dockmin-backup-<UTC YYYYMMDDTHHMMSSZ>.tar.gz`. Producing, downloading and restoring it: [Backups](Administration-Backups), [Restore](Administration-Backups-Restore). Manifest schema: [`schemas/backup-manifest-v1.schema.json`](https://github.com/Sphexi/DockMin/blob/main/schemas/backup-manifest-v1.schema.json).

| Member | Contents |
|---|---|
| `manifest.json` | The manifest |
| `database.sqlite3` | A snapshot of the database |
| `stacks/<32 hex digits>/compose.yaml` | One per stack: the stack's stored Compose file. The directory is the stack's project directory. Sorted by directory |

| Rule | Value |
|---|---|
| Order | Manifest, database, then stack files |
| Other members | None. No directories, no links, no `tls/` or environment files |
| Companion files | Not members. They are rows of the database snapshot |
| Build contexts | Not members. They are rows of the database snapshot |
| Headers | Mode `0600`, user and group id 0, empty user and group names, modification time the manifest's `created_at` |
| Manifest encoding | UTF-8 JSON in canonical form: sorted keys, no insignificant whitespace, ASCII only |
| Manifest trust | Everything in the manifest can be read without the key and can be altered by anyone who can write the archive. It is unverified until the key step of a restore |

- The restore reads the archive with its own reader and never extracts it.
- Only regular files named as in the member list, in that order, are accepted.
- Refused: links, devices, directories, extended tar headers, a name outside the list, a repeated name, an oversize member, data after the end marker and a damaged stream.

## Container export archive

A container export holds the create form state as Duplicate reads it for an administrator, the environment variables, the user-defined networks the container is attached to, and the image reference with its digest. Exporting and importing: [Containers](Usage-Export-Import-Containers). Manifest schema: [`schemas/export-manifest-v2.schema.json`](https://github.com/Sphexi/DockMin/blob/main/schemas/export-manifest-v2.schema.json).

| Member | Content |
|---|---|
| `manifest.json` | JSON, keys sorted, indented two spaces. `kind` is `container` |
| `volumes/{index}/manifest.json` | The manifest of a chosen volume. Equal to the same volume's section of the top-level manifest |
| `volumes/{index}/data/...` | The volume's files, laid out as in the [volume archive](#volume-export-archive) |
| `volumes/{index}/skipped.json` | Entries left out of the volume, when present |
| `integrity.json` | The [integrity record](#integrity-record). Always present, last |

- Members come in this order: `manifest.json`, then each `volumes/{index}/` in the manifest's order, then `integrity.json`.
- `{index}` counts from 0, in the order the volumes were chosen on the form. A container with no volume chosen has no `volumes/` member.
- A container manifest declares no documents: the first member after `manifest.json` is under `volumes/`, or is `integrity.json`.
- A volume with no entries is accepted.
- Every member passes the volume entry rules ([Reader rules](Reference-Archive-Formats-Volume-Archive#reader-rules)).
- Bind mounts are listed and written as they are. Their contents are not read.
- The image is not included. Nothing is pulled.
- A failed export ends the response without the gzip trailer, so the file does not decompress cleanly.

## Compose stack export archive

A Compose stack export holds the stack file, its variables, companion files and build contexts, and the data of the volumes chosen on the host. Exporting and importing: [Stacks](Usage-Export-Import-Stacks). Manifest schema: [`schemas/export-manifest-v2.schema.json`](https://github.com/Sphexi/DockMin/blob/main/schemas/export-manifest-v2.schema.json).

| Member | Content |
|---|---|
| `manifest.json` | JSON, keys sorted, indented two spaces. `kind` is `compose_stack` |
| `stack/compose.yaml` | The stack file as stored |
| `stack/files/{name}` | Each plain companion file, by name. A secret file has no member |
| `stack/contexts/{index}` | Each build context archive exactly as uploaded. `{index}` counts from 0 in the order of `stack.contexts` in the manifest |
| `volumes/{index}/manifest.json` | The manifest of the volume |
| `volumes/{index}/data/...` | The volume's files, as in the [volume archive](#volume-export-archive) |
| `volumes/{index}/skipped.json` | Entries left out of the volume |
| `integrity.json` | The [integrity record](#integrity-record). Always present, last |

- Members come in the order of the table: `manifest.json`, `stack/compose.yaml`, `stack/files/{name}`, `stack/contexts/{index}`, the `volumes/{index}/` members, then `integrity.json`.
- Every member of `stack/` is declared in the manifest with its byte size and SHA-256.
- A volume's `{index}` counts from 0, in the order of the volumes' names. A stack with no volume chosen has no `volumes/` member.
- Images are not included. Container state is not exported. The stack's origin and project directory are not recorded.
- A failed stack export also ends the response without the gzip trailer; the file does not decompress cleanly.

### Import checks

| Check | Rule |
|---|---|
| Compression | gzip only |
| First member | `manifest.json`, at most 16 MiB, a valid manifest |
| Kind | `compose_stack` for a Compose import, `swarm_stack` for a Swarm import |
| Documents | Every document the manifest declares (`stack/compose.yaml`, each plain `stack/files/{name}`, each `stack/contexts/{index}`) is present once, with its declared size and SHA-256. A member the manifest does not declare is refused |
| Text | The stack file and every plain companion file are UTF-8 text |
| Volumes | Each `volumes/{index}/` comes in the manifest's order. It holds `manifest.json` equal to the same volume's section of the top-level manifest, then its entries, then `skipped.json` when present |
| Volume entries | The [reader rules](Reference-Archive-Formats-Volume-Archive#reader-rules) apply. Each volume's entries sit below its own prefix |
| Empty volume | A volume with no entries is accepted |
| Integrity record | Format version 2: present, last, and equal to what was read ([Integrity record](#integrity-record)). Version 1 has none |

### Exported volumes

| Item | Value |
|---|---|
| Offered | Volumes that carry the project's Compose label, and named volumes that a container of the project mounts in any state. At most 64; more are counted and cannot be chosen |
| Chosen | Ticked on the confirmation. A volume that is not chosen is not read and is not named in the archive |
| Not selectable | Listed under `Volumes that cannot be exported` with the reason |
| Size | Not known until a volume is read. The archive is as large as the chosen volumes |
| Consistency | Volume data is read as it is on the host at that moment. A running container that writes during the read can leave the data inconsistent |
| Driver options | Credentials are removed from each volume's manifest and listed by key |

| Reason shown | Cause |
|---|---|
| `Only volumes of the local driver can be exported. A plugin driver can run code on the host when its volume is mounted.` | The driver is not `local` |
| `The container dockmin runs in has this volume mounted.` | That container has the volume mounted, by name or by a `device` path |
| `Docker's description of the volume is too large to read.` | The volume's description exceeds the read limit |
| `No volume of this stack is visible on the host.` | Shown when there is nothing to offer |

- One helper container is created for each chosen volume when its turn comes, and removed when that volume has been read, however that ends. It is named `dockmin-read-` followed by twelve characters, is created from an image already on the host, is never started, mounts the volume read-only, and has no network and no capabilities. It appears in the container list until the volume has been read.
- With no image on the host the alert `The host has no image to use` is shown and no volume can be ticked. Pull or load an image on the host, then review the export again.
- Left out and not recorded: resource controls and team grants, automation rules and webhooks, image bindings and credential sets, activity rows, dismissals, and the volume labels `com.docker.compose.*`, `com.docker.stack.namespace` and `dockmin.*`.

## Swarm stack export archive

A Swarm stack export has the layout, manifest and format version of the Compose stack archive, with these values ([Swarm stacks](Usage-Export-Import-Stacks-Swarm)). Manifest schema: [`schemas/export-manifest-v2.schema.json`](https://github.com/Sphexi/DockMin/blob/main/schemas/export-manifest-v2.schema.json).

| Manifest field | Value |
|---|---|
| `kind` | `swarm_stack` |
| `stack.stack_kind` | `swarm` |
| `description` | `Swarm stack {name}` |

- Secret values that dockmin stores (secret variables, secret companion files) are sealed or left out as in a Compose export. The cluster's configs and secrets are not read.
- Build contexts are included when the stack's record holds any.
- Only volumes visible on the manager are offered.

## Integrity record

`integrity.json` ends every container and stack export of format version 2. JSON, keys sorted, indented two spaces, at most 64 KiB. Schema: [`schemas/export-integrity-v2.schema.json`](https://github.com/Sphexi/DockMin/blob/main/schemas/export-integrity-v2.schema.json).

| Field | Value |
|---|---|
| `format_version`, `archive_id` | The manifest's |
| `manifest_sha256` | SHA-256 of the bytes of `manifest.json` |
| `volumes` | One entry for each volume, in archive order: `prefix`, `members`, `size`, `sha256`. Empty with no volume |
| `members` | Number of tar members under the prefix, `manifest.json` and `skipped.json` included |
| `size`, `sha256` | Length and SHA-256 of the volume's uncompressed tar bytes: from the first header of `volumes/{index}/manifest.json`, extension headers included, to the last padding byte of `volumes/{index}/skipped.json` |
| `mac` | Base64 HMAC-SHA-256 when the archive has sealed values; `null` otherwise |

- One digest covers the name, type, owner, mode, time, size, content and order of every member of a volume.
- The MAC input is the bytes `dockmin/export-integrity/2`, a zero byte, and the record without `mac` as JSON with sorted keys and no spaces.
- The MAC key is 32 bytes from HKDF-SHA-256 of the Argon2id output of [Export sealing](Reference-Security-Archives#export-sealing), without salt, with the info string `dockmin/export-integrity/2 hmac-sha256`.
- The reader compares every field but `mac` with the archive at upload, and `mac` when the passphrase is entered.

## Volume export archive

A volume export is a tar archive in PAX format, compressed with gzip (level 6, no timestamp in the gzip header). Exporting and importing: [Volumes](Usage-Export-Import-Volumes). The reader's checks and `skipped.json` are on [Volume archive details](Reference-Archive-Formats-Volume-Archive). Manifest schema: [`schemas/volume-manifest-v1.schema.json`](https://github.com/Sphexi/DockMin/blob/main/schemas/volume-manifest-v1.schema.json).

| Member | Content |
|---|---|
| `manifest.json` | JSON, keys sorted, indented two spaces. `kind` is `volume` |
| `data/` | The volume's root directory, then every entry below it as `data/{relative path}`, in the order the Engine lists them |
| `skipped.json` | Entries left out. Always present, last |

| Entry in the volume | In the archive |
|---|---|
| Regular file | Copied with content, mode, numeric uid and gid, and modification time |
| Directory | Copied with mode, ids and modification time |
| Symbolic link | Copied as a link with its target as written. Targets are not rewritten or followed |
| Hard link | Copied as a hard link. The target is rewritten to its path under `data/` |
| Extended attributes | `SCHILY.xattr.*` records are kept. Other PAX records are rebuilt from the member, not copied |
| FIFO, character device, block device | Left out and listed in `skipped.json` |
| Unix socket | Not in the archive and not in `skipped.json`. The Engine's archive stream does not carry sockets |
| Any other member type | Left out and listed in `skipped.json` with type `other` |

- Owner names are not recorded. Ownership is the numeric uid and gid.
- The archive holds the files as they are on the host at the time of the read.
- A stream that is not the complete tar of one directory fails the export, and the response ends without the gzip trailer so the file does not decompress cleanly. Causes: no end marker, data after the end marker, a header over 1 MiB, a member outside the directory, a member with a `..` segment.

## Format versions

| Archive | Written | Read | Newer archive |
|---|---|---|---|
| Backup | `format_version` `1` in the manifest | Version 1 only. Any other value is refused | Refused as `format_unsupported`: `The archive format is not supported; this build reads version 1.` |
| Container and stack export | `format_version` `2` in the manifest and in `integrity.json`; `1` in the manifest of each volume | Every earlier version | Refused when the manifest's or a volume manifest's `format_version` is above the version the release knows. The message names the version |
| Volume export | `format_version` `1` in the manifest and in `skipped.json` | Every earlier version | Refused when above the version the release knows |

- The refusal texts and their fixes: [container archive](Troubleshooting-Export-Import#import-refusals), [stack archive](Troubleshooting-Export-Import-Stacks#stack-import-archive), [volume archive](Troubleshooting-Export-Import-Volumes#volume-import-archive).
- Container and stack format version 2 adds `integrity.json`. The manifest fields are those of version 1. A version 1 archive imports, and its volume data has no digest. Releases that read only version 1 refuse version 2.
- A volume manifest whose `format_version` is missing, not an integer or below 1 is refused.

## See also

- [Backups](Administration-Backups)
- [Restore](Administration-Backups-Restore)
- [Export and import](Usage-Export-Import)
- [Archive security](Reference-Security-Archives)
- [Limits](Reference-Limits)
- [Log format](Reference-Log-Format)
- [JSON API](Reference-JSON-API)
