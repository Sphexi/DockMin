A re-key replaces the key without losing the stored secrets. Administrators only: `Administration > Encryption`.

Stage 1, rotate: the instance starts with the new key as the current key, the old key as the previous key and `DOCKMIN_ALLOW_KEY_ROTATION` set. The start seals the encrypted check value again under the new key at the next key version. Stored values stay at the old version and remain readable, and a value written afterwards is sealed at the new version. Stage 2, re-encrypt: an administrator rewrites every stored secret under the new key ([Re-encrypt stored secrets](#re-encrypt-stored-secrets)). Then the previous key and `DOCKMIN_ALLOW_KEY_ROTATION` are removed ([After the re-encryption](#after-the-re-encryption)). Variables: [Configuration](Reference-Configuration#encryption-key).

## Re-encrypt stored secrets

`Review and re-encrypt` opens a review page that names every column and count a re-encryption would rewrite. Nothing changes until the box `Re-encrypt the stored secrets listed above` is ticked and `Re-encrypt stored secrets` is chosen.

| Item | Fact |
|---|---|
| Review | Refused with `Every stored secret is already at key version N.` when nothing is below the current version |
| Confirmation | The box `Re-encrypt the stored secrets listed above`. Not ticked: `Confirm that stored secrets will be re-encrypted.` |
| Review is current | The review carries a digest of the counts. A count that changed since the review is refused: `Changed since it was reviewed; nothing was rewritten.` |
| Rewrites | Every secret below the current key version, in batches of 100 rows. Each batch is its own transaction. A value is rewritten only if it is unchanged since it was read |
| Then | Every value already at the current version is opened and checked |
| Stopped half way | Every value stays readable at the version it holds. Starting again resumes where the run stopped |
| Gate | The offline gate is engaged for the whole run ([Offline gate](#offline-gate)) |
| Recorded | An activity event when it starts and when it ends ([Encryption events](Reference-Activity-Events-Administration#encryption)) |

Other refusals at the start, each with the message shown to the administrator, are listed under [Re-encryption failures](Troubleshooting-Encryption#re-encryption-failures). Nothing is taken when a start is refused.

## Offline gate

| While the gate is engaged | Behaviour |
|---|---|
| Banner | `This instance is re-encrypting stored secrets. Changes are refused until it finishes.` |
| Requests that change something | Refused with `Retry-After: 30`, page `Offline while stored secrets are re-encrypted`. A path under `/api` receives a JSON error. Every `/restore` request is refused too |
| Admitted | Reading pages, sign-in and sign-out |
| WebSocket handshakes | Refused |
| Scheduler | Suspended. Scheduled jobs stop, and runs in progress end `interrupted` |
| Backups | Downloads and scheduled backups are refused: `Stored secrets are being re-encrypted. Try again when it has finished.` |
| Restore | Refused with the same message |
| Update | Refused: `Stored secrets are being re-encrypted. Updating is unavailable until it finishes.` |
| Restart | Refused: `Stored secrets are being re-encrypted. Restart is unavailable until it finishes.` |
| End | The gate reopens and the scheduler resumes, whatever the outcome |

## Run page

The run page follows a check or a re-encryption. It refreshes every 2 s while the run goes, and has a `Refresh status` link.

| Section | Content |
|---|---|
| Progress panel | Title, outcome badge, and for a re-encryption a bar of rewritten against total |
| Counts | `Key version`, `Started`, `Finished` (when it has ended). For a re-encryption `Rewritten` and `Still below key version N`. Then `Opened and checked`, `No key opens it`, `Does not open with the current key`, `Not well formed` |
| Values that did not open | The failed values, when there are any ([Failed values](Troubleshooting-Encryption#failed-values)) |
| After the re-encryption | Shown when a re-encryption completed: the variables to remove ([After the re-encryption](#after-the-re-encryption)) |

| Outcome | Message | Action |
|---|---|---|
| `Complete` | Re-encryption: `Every stored secret is now sealed under key version N.` Check: `Every stored secret opened.` | For a re-encryption, [After the re-encryption](#after-the-re-encryption) |
| `Finished with values that did not open` | `N stored secrets are still below key version V.` and `N stored secrets did not open. Enter each of them again on the page named below.` | Enter each value listed again on the page named, then re-encrypt or check again |
| `Interrupted` | Re-encryption: `Stopped before it finished. Every stored secret is still readable. Re-encrypting again resumes where this stopped.` Check: `Stopped before it finished. Nothing was changed.` | Start again |
| `Failed` | `The run failed before it finished. Every stored secret is still readable. The server log names the reason; start it again when it is resolved.` | Read the server log, then start again |

- A check ends `Failed` when an error ends it. A re-encryption that an error ends reads `Interrupted`.
- A run is kept for 30 minutes after it ends. A process restart loses it.

## Supplying the previous key

| Source | Variable | Notes |
|---|---|---|
| File (recommended) | `DOCKMIN_PREVIOUS_SECRET_KEY_FILE` | Path, inside the container, of a file that holds the base64 old key. The key is not in the container's environment. The file must be readable by uid 10001 |
| Variable | `DOCKMIN_PREVIOUS_SECRET_KEY` | The base64 old key. Visible to anyone who can inspect the container while it is set |

- At most one of the two may be set. Both ends the start with status `2`.
- The previous key must differ from the current key.
- The Encryption page names the source and the fingerprint of the previous key the instance loaded.
- Refusals at start during a re-key: [Refusals during a re-key](Troubleshooting-Encryption#refusals-during-a-re-key).

| Key source | Steps |
|---|---|
| Generated key, container started with `docker run` | [Re-key with a generated key](#re-key-with-a-generated-key) |
| Key file or variable, Compose | [Re-key with a supplied key](#re-key-with-a-supplied-key) |

## Re-key with a supplied key

When a start is refused, read `docker compose logs dockmin` for the `startup_check_failed` line and match it in [Startup failures](Troubleshooting-Encryption#startup-failures).

1. Download a backup. It needs the old key to restore. Keep the old key, stored apart from the archive ([Download](Administration-Backups#download)).

   Result: the archive downloads and the Backups page lists it.

2. Give the old key a file of its own. Run as root in the repository root. The copy keeps the owner and mode the container needs:

```bash
install -m 0400 -o 10001 -g 10001 secrets/dockmin_secret_key secrets/dockmin_secret_key_previous
```

   Result: no output. `ls -l secrets/dockmin_secret_key_previous` shows mode `-r--------` and owner `10001`.

3. Create `compose.override.yaml` beside `compose.yaml`. It mounts the copy as a Docker secret, names it as the previous key and allows the rotation. Compose reads this file only when no `-f` option is given. With `-f` options, add `-f compose.override.yaml` to every Compose command ([Configuration](Reference-Configuration#variables-passed-by-composeyaml)).

```yaml
services:
  dockmin:
    environment:
      DOCKMIN_PREVIOUS_SECRET_KEY_FILE: /run/secrets/dockmin_secret_key_previous
      DOCKMIN_ALLOW_KEY_ROTATION: "true"
    secrets:
      - dockmin_secret_key_previous
secrets:
  dockmin_secret_key_previous:
    file: ./secrets/dockmin_secret_key_previous
```

   Result: `docker compose config` prints the merged file with both variables under `dockmin`.

4. Write the new key to the key file. Run as root, so that the file keeps its owner and mode. Where the key is passed in the environment instead, set the new key as `DOCKMIN_SECRET_KEY`.

```bash
openssl rand -base64 32 | tr -d '\r\n' > secrets/dockmin_secret_key
```

   Result: no output.

5. Store a copy of the new key outside this host and outside every backup ([Backups](Administration-Backups#the-key-is-not-in-the-archive)). Then recreate the container. A restart does not apply changed environment values.

```bash
docker compose up -d
```

   Result: the log holds two `encryption_key_loaded` lines, one for the new key version and one for the old, and no `startup_check_failed`. The Encryption page shows `Key version` raised by one, a `Previous key` fingerprint, and status `Below the current key` while any secret is stored.

6. The start rotated the check value to the next key version. Delete the `DOCKMIN_ALLOW_KEY_ROTATION` line from `compose.override.yaml` and recreate the container:

```bash
docker compose up -d
```

   Result: the start passes with the previous key and without the rotation setting.

7. Re-encrypt the stored secrets on the Encryption page ([Re-encrypt stored secrets](#re-encrypt-stored-secrets)).

   Result: the run ends `Complete` and the overview reads `Current`. If it ends otherwise, see [Run page](#run-page).

8. Remove the previous key from the deployment. Delete the override file and recreate the container:

```bash
rm compose.override.yaml
docker compose up -d
```

   Result: the Encryption page shows `Previous key`: `None configured`.

9. Delete `secrets/dockmin_secret_key_previous` when no archive made before the re-key may be restored. Otherwise keep a copy of the old key outside this host.

- To pass the old key as a variable, replace the two `secrets` blocks and the `DOCKMIN_PREVIOUS_SECRET_KEY_FILE` line of the override with `DOCKMIN_PREVIOUS_SECRET_KEY: <old-key>`, and skip step 2. The override file then holds the old key: delete it at step 8.
- The old key still opens every archive made before the re-key.
- With `-f` options, recreate with the same options.

## Re-key with a generated key

For a container named `dockmin` with the volumes `dockmin-data` and `dockmin-key`, started with the Quick Start command ([Start dockmin](Getting-Started-Quick-Start#start-dockmin)). A container started with other options is recreated with those options. When a start is refused, read `docker logs dockmin` for the `startup_check_failed` line and match it in [Generated key startup failures](Troubleshooting-Encryption#generated-key-startup-failures).

1. Download a backup ([Download](Administration-Backups#download)).

   Result: the archive downloads.

2. Copy the old key off the container, under a name that keeps it apart from the new key, and check that the copy equals the key in the volume. Under `sudo`, the copy belongs to root: give it to the current user first ([Copy the key](Getting-Started-Quick-Start#copy-the-key)). `cmp` prints nothing when the two are equal:

```bash
docker cp dockmin:/key/secret.key ./dockmin-secret-previous.key
docker exec dockmin cat /key/secret.key | cmp - dockmin-secret-previous.key
```

   Result: `cmp` prints nothing. Any output means the copy is wrong: do not continue.

3. Give the copy to the container user, as root, so that the container can read it when the file is mounted:

```bash
sudo chown 10001:10001 dockmin-secret-previous.key
sudo chmod 0400 dockmin-secret-previous.key
```

4. Stop the container and remove it. The volumes stay:

```bash
docker stop --time 45 dockmin
docker rm dockmin
```

   Result: both commands print `dockmin`.

5. Replace `secret.key` in the key volume with a new key. This overwrites the only key in the volume. Run it only once `dockmin-secret-previous.key` from step 2 exists and `cmp` printed nothing. Without that file, the stored values and every archive made before the re-key can never be read. The command writes `secret.key.new` and renames it over `secret.key`. The new file has mode `0600`:

```bash
docker run --rm -v dockmin-key:/key --entrypoint python ghcr.io/sphexi/dockmin:latest -c 'import base64, os, pathlib, secrets; os.umask(0o077); pathlib.Path("/key/secret.key.new").write_text(base64.b64encode(secrets.token_bytes(32)).decode() + "\n"); os.replace("/key/secret.key.new", "/key/secret.key")'
```

   Flush the host's filesystems, so that a host crash cannot leave an empty `secret.key`, which the next start refuses:

```bash
sync
```

   Result: no output from either command.

6. Start the container with the old key mounted as a file, named as the previous key, and the rotation allowed. The start rotates the check value to the next key version:

```bash
docker run -d --name dockmin --restart unless-stopped \
  -p 8443:8443 \
  --group-add "$(stat -c %g /var/run/docker.sock)" \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v dockmin-data:/data \
  -v dockmin-key:/key \
  -v "$PWD/dockmin-secret-previous.key:/run/previous-key:ro" \
  -e DOCKMIN_PREVIOUS_SECRET_KEY_FILE=/run/previous-key \
  -e DOCKMIN_ALLOW_KEY_ROTATION=true \
  ghcr.io/sphexi/dockmin:latest
```

   Result: `docker logs dockmin` holds two `encryption_key_loaded` lines and no `startup_check_failed`. The Encryption page shows `Key version` raised by one and a `Previous key` fingerprint.

7. Copy the new key off the container, apart from every backup ([Backups](Administration-Backups#the-key-is-not-in-the-archive)). The copy has mode `0600`:

```bash
docker cp dockmin:/key/secret.key ./dockmin-secret-current.key
```

8. Remove `DOCKMIN_ALLOW_KEY_ROTATION`: stop and remove the container, then start it again with the previous key only.

```bash
docker stop --time 45 dockmin
docker rm dockmin
```

```bash
docker run -d --name dockmin --restart unless-stopped \
  -p 8443:8443 \
  --group-add "$(stat -c %g /var/run/docker.sock)" \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v dockmin-data:/data \
  -v dockmin-key:/key \
  -v "$PWD/dockmin-secret-previous.key:/run/previous-key:ro" \
  -e DOCKMIN_PREVIOUS_SECRET_KEY_FILE=/run/previous-key \
  ghcr.io/sphexi/dockmin:latest
```

   Result: the start passes. The Encryption page still names the previous key.

9. Re-encrypt the stored secrets on the Encryption page ([Re-encrypt stored secrets](#re-encrypt-stored-secrets)).

   Result: as in step 7 of the supplied-key procedure.

10. Stop and remove the container, then start it again without the previous key:

```bash
docker stop --time 45 dockmin
docker rm dockmin
docker run -d --name dockmin --restart unless-stopped \
  -p 8443:8443 \
  --group-add "$(stat -c %g /var/run/docker.sock)" \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v dockmin-data:/data \
  -v dockmin-key:/key \
  ghcr.io/sphexi/dockmin:latest
```

   Result: the Encryption page shows `Previous key`: `None configured`.

11. Delete `dockmin-secret-previous.key` from this host when no archive made before the re-key may be restored. Otherwise move it outside this host.

- To pass the old key as a variable, prefix the commands of steps 6 and 8 with `DOCKMIN_PREVIOUS_SECRET_KEY="$(cat dockmin-secret-previous.key)"`, replace the `-v "$PWD/dockmin-secret-previous.key:…"` and `-e DOCKMIN_PREVIOUS_SECRET_KEY_FILE=…` lines with `-e DOCKMIN_PREVIOUS_SECRET_KEY`, and skip step 3. The old key is passed by name, so it is not in the arguments of the `docker` process, which other users of the host can read. `sudo` resets the environment by default and drops the variable: run the command as a user that can run `docker` without `sudo` ([Installation](Getting-Started-Installation)).
- A start with the previous key and without `DOCKMIN_ALLOW_KEY_ROTATION` is refused while the check value is still at the old key version. Once the rotation has happened, the same start passes.
- A start with a previous key set and no `secret.key` in the key volume is refused.

## After the re-encryption

| Do | Consequence of not doing it |
|---|---|
| Remove `DOCKMIN_PREVIOUS_SECRET_KEY` or `DOCKMIN_PREVIOUS_SECRET_KEY_FILE`, and `DOCKMIN_ALLOW_KEY_ROTATION`, from the container's configuration, and recreate the container | A variable is visible to anyone who can inspect the container while it is set. A start that still names the previous key keeps it loaded |
| Keep the old key outside this host while an archive made before the re-key may be restored | The old key opens every archive made before the re-key. A restore asks for the key the archive was made with |

## Ways a value reaches the new version

| Way | Detail |
|---|---|
| Re-encrypt on the Encryption page | Every stored secret below the current key version is rewritten under the current key ([Re-encrypt stored secrets](#re-encrypt-stored-secrets)) |
| The secret is entered again | Editing a registry credential set, an object storage target, an environment's TLS material, a notification channel's secrets, a stack variable or a secret stack file seals the new value at the current version |
| A backup is restored with the current key | An archive holds every secret sealed at the key version current when it was made. Restoring one made after the rotation, with the running key, gives a database whose values are all at the new version ([Changes the restore makes](Administration-Backups-Restore#changes-the-restore-makes)) |

A backup produced while some values are below the current version holds them re-sealed at the current version, and needs the current key to restore.

## See also

- [Encryption](Administration-Encryption)
- [Backups](Administration-Backups)
- [Encryption messages](Troubleshooting-Encryption)
- [Configuration](Reference-Configuration#encryption-key)
