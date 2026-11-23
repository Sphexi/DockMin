`python -m app restore` reviews an archive and replaces the data of a stopped instance with it, without the web interface. Use it when the instance cannot start or no administrator can sign in. The archive must be a file on the host.

## Before you start

| Item | Rule |
|---|---|
| Instance | Stopped. The command takes the instance lock of the data directory and exits `3` while another process holds it |
| Image | The version the instance runs, or newer. An archive whose schema is newer than the image supports is refused |
| User | The user that owns the data directory: uid 10001 in the image, which `docker run` uses by default |
| Settings | The same `DOCKMIN_` variables as the server, read from the environment of the command. Pass every variable the instance sets, `DOCKMIN_DATA_DIR` and the key variables included ([Configuration](Reference-Configuration)) |
| Instance key | The key the restored data is re-sealed to when the archive's key differs ([Re-seal](Administration-Backups-Restore#re-seal)): `DOCKMIN_SECRET_KEY`, the file `DOCKMIN_SECRET_KEY_FILE` names, or `secret.key` in the key volume. The command never creates a key |
| Archive | Readable by uid 10001. The command never changes the file. With `--replace` it copies the archive to `<data-dir>/restore/<restore-id>/archive.tar.gz`, which needs the archive's size plus 256 MiB free on the data volume |
| Archive key | Read from a file or from standard input. At most 1024 bytes |
| Operator | An enabled administrator in the archive, recorded as the actor of the restore event |

| Argument | Required | Content |
|---|---|---|
| `--archive PATH` | Yes | The archive file |
| `--key-file PATH` | Yes | A file holding the archive's encryption key, or `-` to read it from standard input. Standard input must be a pipe or a redirected file |
| `--operator USERNAME` | Yes | The user name of an enabled administrator in the archive, compared ignoring ASCII case |
| `--replace SHA256` | No | The archive's SHA-256 exactly as the review prints it. Without it the command only reviews |

| Mode | Behaviour |
|---|---|
| Review (no `--replace`) | Checks the key, verifies every member, and prints the archive's facts, what the live data holds, the paths that would move and whether the secrets would be re-sealed. Changes nothing |
| Replace (`--replace`) | Runs the review checks and refuses a value other than the archive's SHA-256. Then verifies, stages, migrates and checks the staged database, decrypts and finalises it, replaces the data and checks that the restored data starts |

The key is held in memory and overwritten when the command ends.

The review prints these lines:

| Line | Content |
|---|---|
| `Archive:` | The path given |
| `SHA-256:` | The archive's digest, the value for `--replace` |
| `Created:`, `Product version:`, `Schema version:` | From the manifest |
| `Key:` | `version <n>, fingerprint <fingerprint>` |
| `Key check:` | `the key matches the archive and signs its manifest` |
| `Administrators:` | The enabled administrators in the archive |
| `Members verified:` | The member count |
| `Live data now:` | `<n> users, <n> environments, <n> stacks, <n> registry credentials, <n> object storage targets, <n> automation rules`, or `none (no database)`, or `unreadable (treated as empty)` |
| Paths | `These would move to <data-dir>/restore/<id>/previous/:` and the paths, or `Nothing in the data directory would move.` |
| `Secrets:` | `would be re-sealed to the target key, fingerprint <fingerprint>, as key version <n>`, or `stay under the archive's key, which is the target key` |
| Last lines | `Nothing was changed.` and `To replace the data, run again with --replace <sha256>` |

The previous data is kept ([Paths and previous data](Administration-Backups-Restore#paths-and-previous-data)). A replacement prints `[1/4] Verifying the archive members`, `[2/4] Staging the archive`, `[3/4] Migrating and checking the staged database` and `[4/4] Decrypting and finalising the staged database`, then `Replacing the data; the previous data is kept in <path>` and `Checking that the restored data starts`. It ends with `Restored. The previous data is kept in <path>` and `Automation is held at the next start until an administrator releases it.`

Exit statuses and messages: [Command-line exit statuses](Troubleshooting-Backups-and-Restore#command-line-exit-statuses).

## Restore with docker run

For a container named `dockmin` with the volumes `dockmin-data` and `dockmin-key`, started with the quick-start command ([Start dockmin](Getting-Started-Quick-Start#start-dockmin)). `<archive>` is the file name in the current directory, `<version>` the image tag the instance runs or a newer one, `<key-file>` the file that holds the archive's key, `<username>` an enabled administrator in the archive and `<sha256>` the value printed after `SHA-256:` by the review.

1. Read the image the instance runs.

```bash
docker inspect --format '{{.Config.Image}}' dockmin
```

Success: the command prints an image reference such as `ghcr.io/sphexi/dockmin:latest`. Its tag is `<version>`.

2. Stop the instance.

```bash
docker stop --time 45 dockmin
```

Success: the command prints `dockmin`.

3. Review the archive.

```bash
docker run --rm -i -v dockmin-data:/data -v dockmin-key:/key -v "$PWD/<archive>:/restore-input/archive.tar.gz:ro" ghcr.io/sphexi/dockmin:<version> python -m app restore --archive /restore-input/archive.tar.gz --key-file - --operator <username> < <key-file>
```

Success: exit status `0` and the last line `To replace the data, run again with --replace <sha256>`. Failure: a message and a non-zero [exit status](Troubleshooting-Backups-and-Restore#command-line-exit-statuses).

4. Replace the data.

```bash
docker run --rm -i -v dockmin-data:/data -v dockmin-key:/key -v "$PWD/<archive>:/restore-input/archive.tar.gz:ro" ghcr.io/sphexi/dockmin:<version> python -m app restore --archive /restore-input/archive.tar.gz --key-file - --operator <username> --replace <sha256> < <key-file>
```

Success: exit status `0` and the lines `Restored. The previous data is kept in <path>` and `Automation is held at the next start until an administrator releases it.` Failure: a message and a non-zero exit status.

5. Start the instance.

```bash
docker start dockmin
```

Success: the container reports `healthy`.

6. Sign in with an administrator account from the archive and choose `Resume automation` ([After a restore](Administration-Backups-Restore#after-a-restore)).

## Restore with Compose

Run in the directory that holds `compose.yaml`, with the same `-f` options as the deployment. The service supplies the image, the data volume and the key secret. The placeholders are those of the `docker run` procedure.

1. Stop the instance.

```bash
docker compose stop dockmin
```

2. Review the archive.

```bash
docker compose run --rm --no-deps -T -v "$PWD/<archive>:/restore-input/archive.tar.gz:ro" dockmin python -m app restore --archive /restore-input/archive.tar.gz --key-file - --operator <username> < <key-file>
```

Success: the review's last line is `To replace the data, run again with --replace <sha256>`, exit status `0`. Failure: a message and a non-zero [exit status](Troubleshooting-Backups-and-Restore#command-line-exit-statuses).

3. Replace the data.

```bash
docker compose run --rm --no-deps -T -v "$PWD/<archive>:/restore-input/archive.tar.gz:ro" dockmin python -m app restore --archive /restore-input/archive.tar.gz --key-file - --operator <username> --replace <sha256> < <key-file>
```

Success: exit status `0` and the line `Restored. The previous data is kept in <path>`.

4. Start the instance, then sign in and resume automation.

```bash
docker compose start dockmin
```

Success: the service reports `healthy`.

- `-i` (`docker run`) and `-T` (Compose) keep standard input open for the redirected key and allocate no terminal. The key is not read from a terminal: `Pipe or redirect the key into the command; it is not read from a terminal.`
- The mounted archive keeps its host owner and mode. Uid 10001 must be able to read it.
- Run the review and the replacement from the same archive file. The replacement refuses an archive whose SHA-256 differs from `--replace`.

## See also

- [Restore from the web interface](Administration-Backups-Restore)
- [Backups](Administration-Backups)
- [Restoring the key volume](Administration-Backups#restoring-the-key-volume)
- [Command-line exit statuses](Troubleshooting-Backups-and-Restore#command-line-exit-statuses)
