Administrators browse the file system of a container one directory at a time and download a file, or a directory as a `.tar.gz` archive. A page never shows file content.

## Who

| Role | Files |
|---|---|
| Administrator | `Files` button on the container page, the listing and the download |
| Standard user | None. The button is absent, and the listing and download routes answer as for a page that does not exist. No row is written |

- The button is not shown for the container dockmin runs in.
- The administrator must be able to read the container ([Access control](Usage-Access-Control)).
- Browsing and downloading is read-only. Nothing is written to the container.

## Browse

`Files` opens the root directory `/`. The path is in the query of the page address.

| Element | Behaviour |
|---|---|
| Path trail | Each directory above the current one is a link. `/` links to the root |
| `Go to path` | A text field with `Open path`. An absolute path inside the container |
| `Up to <path>` | Opens the parent directory. Absent at `/` |
| Table | `Name`, `Type`, `Size`, `Mode`, `Owner`, `Modified`, `Actions`. `Mode`, `Owner` and `Modified` are optional columns on a narrow screen |
| Order | Directories first, then by name, ignoring case |
| `Name` | A directory is a link. Other entries are plain text. A name with control characters is shown escaped |
| `Type` | `Directory`, `File`, `Link`, `Hard link`, `Device`, `Pipe` or `Other` |
| `Size` | Bytes of a regular file. A dash for every other type |
| `Mode` | Four octal digits |
| `Owner` | `uid:gid` |
| Empty directory | `This directory is empty` |

- A symbolic link shows `links to <target text>`. A link is listed and never followed, whatever it points at.
- Only the immediate children of the directory are listed.
- A listing writes no activity row.

### Listing limits

The listing is read from the directory's archive while it streams. Past a limit it shows what it has read and the notice `The listing stopped at its limit of entries after <n> entries. More may exist in this directory.` The notice reads `its size limit` or `its time limit` for the other two.

| Limit | Value |
|---|---|
| Entries kept | 1,000 |
| Archive read | 64 MiB |
| Time | 30 seconds |
| Long name or link header | 64 KiB. Above it the listing is refused as `malformed` |
| Path | At most 4,096 bytes |
| Listings at once | 2 for each user, 8 across the instance. Over it: `429` with `Retry-After`, and the notice `The listing was not started` |

Use `Go to path` to reach an entry past the limit.

## Download

| Item | File | Directory |
|---|---|---|
| Control | `Download` in the row | `Download` in the row, and `Download this directory` below the table |
| Delivered as | The file's bytes, `application/octet-stream`, with its size known | A gzip-compressed tar archive, `application/gzip`, streamed with no size known in advance |
| File name | The file's name | The directory's name followed by `.tar.gz` |
| Size limit | None | None |
| Headers | `Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`, `Cache-Control: no-store` | The same |

- `Download this directory` is not offered at `/`. A download of `/` is refused as `invalid_path`.
- Only regular files and directories download. A link, device, pipe and socket do not.
- Downloads at once: 1 for each environment, 2 across the instance. Over it: `429` with `Retry-After`, and the notice `The download was not started`.
- A download of a file costs two requests to the Docker host.
- A host that sends no byte for 60 seconds ends the download as `unreachable`.

## Refusals

| Reason | Message | Status |
|---|---|---|
| `self_protected` | `This is the container dockmin runs in, it shares a volume or path with it, or dockmin cannot establish what its own container mounts. Its files cannot be browsed or downloaded from dockmin.` | `409` |
| `missing` | `There is no file or directory at that path.` | `404` |
| `invalid_path` | `The path must be absolute and normalised, with no repeated slashes, no . or .. components and no control characters.` | `400` |
| `not_regular_file` | `Only regular files and directories can be downloaded. This path is a device, pipe, socket or another special file.` | `409` |
| `symlink` | `This path is a symbolic link. Links are listed but never followed or downloaded.` | `409` |
| `not_directory` | `This path is not a directory.` | `409` |
| `malformed` | `Docker returned a response for this path that could not be read.` | `502` |
| Host not reachable | The unreachable-host notice | `503` |

`self_protected` applies to the container dockmin runs in, to a container that mounts a volume dockmin's own container mounts or a path inside a source it mounts, and to every container of an environment while dockmin's own mounts are unknown ([dockmin's own container](Usage-Containers#dockmins-own-container)).

## Activity

A download writes `container_file_download_started` before the first byte and `container_file_downloaded` when it ends ([Container events](Reference-Activity-Events-Containers#file-downloads)). A listing and a refused request by a standard user write nothing.

## See also

- [Containers](Usage-Containers)
- [Container events](Reference-Activity-Events-Containers#file-downloads)
- [Container limits](Reference-Limits-Containers#container-files)
- [Container troubleshooting](Troubleshooting-Containers)
