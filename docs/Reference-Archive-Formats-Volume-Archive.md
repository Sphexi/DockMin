The checks the reader applies to a volume archive, in a volume import and in each volume of a container or stack import, and the `skipped.json` member. The layout is on [Archive formats](Reference-Archive-Formats#volume-export-archive).

## Reader rules

| Rule | Value |
|---|---|
| Reader | Accepts only an archive written by a volume export. A plain tar file, or any archive that does not start with `manifest.json`, is refused |
| Compression | gzip only |
| First entry | A regular file named `manifest.json` |
| Last entry | `skipped.json` when present. An entry after it is refused |
| Every other entry | `data`, or a name below `data/`. `data/` may appear once, as a directory, and is not written |
| Empty archive | An archive with no entry below `data/` is refused |
| Regular file, directory | Written |
| Symbolic link | Written as a link with its target as stored. An absolute target is stored as written. A relative target that resolves outside the volume's root is refused |
| Hard link | Written as a hard link. The target must be a regular file that comes earlier in the archive, named relative to `data/` |
| Refused types | Character device, block device, FIFO, socket, sparse file (including PAX `GNU.sparse.` records), any other type |
| Refused names | Listed below the table |
| Refused values | Listed below the table |
| Manifest refusals | `format_version` missing, not an integer or below 1; a field missing or not in the manifest; `kind` other than `volume`; `data_path` other than `data`; a driver other than `local` |

**Refused names:**

- Absolute.
- A `..` component.
- An empty or `.` component below `data/`.
- A control character or invalid UTF-8.
- A name that appears twice, or is used as both a file and a directory.
- An entry below a symbolic link of the archive.

**Refused values:**

- An owner uid or gid outside 0 to 4294967295, including a negative number in the header.
- A negative size, or a directory entry with a size.
- A hard link target that fails the name rules or is not an earlier regular file.

| Applied on import | Value |
|---|---|
| Owner | Uid and gid kept numerically. Owner names are not applied |
| Permission bits | Kept, except setuid and setgid, which are cleared. The sticky bit is kept |
| Modification time | Kept, clamped to 0 to 17179869184 seconds. A negative time is read as 0 |
| Extended attributes | Only `user.` attributes are applied. Others are dropped and counted on the review |
| Directory with no entry of its own | Created by the Engine with owner `0:0` and mode `0755` |
| Root | The `data/` entry's owner and mode are not applied. The root keeps Docker's defaults for a new volume |
| Labels not applied | `com.docker.stack.namespace`, labels beginning `com.docker.compose.` or `dockmin.` matched without regard to case, and `com.docker.volume.anonymous`. They are listed as dropped. Every other label is applied |
| Labels not recorded on export | `com.docker.compose.*`, `com.docker.stack.namespace`, `dockmin.*` |
| Removed option keys | Credential option keys are listed in `removed_option_keys`. Only the keys are recorded, never a value. Options the export removed are not restored on import |

## skipped.json

| Field | Value |
|---|---|
| `format_version` | `1` |
| `count` | An integer of 0 or more: the number of entries left out, exact |
| `truncated` | `true` when `count` exceeds the 10,000 entries listed |
| `skipped` | Objects with `path` (relative to `data/`) and `type`: `fifo`, `character_device`, `block_device` or `other` |

- Device files and FIFOs are recorded in `skipped.json`. Sockets are recorded nowhere.

## See also

- [Archive formats](Reference-Archive-Formats)
- [Volumes export and import](Usage-Export-Import-Volumes)
- [Archive security](Reference-Security-Archives)
