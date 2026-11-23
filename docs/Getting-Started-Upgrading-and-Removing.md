Upgrade and removal steps for a `docker run` installation and a Compose installation.

## Upgrade a docker run installation

An administrator can also update a container started with the Quick Start command from `Administration > Instance`, with `Check for updates` ([Instance](Administration-Instance)). The steps below update it by hand.

1. Download a backup from the Backups page and confirm that the key copy exists outside this host ([Copy the key](Getting-Started-Quick-Start#copy-the-key), [Backups](Administration-Backups)).
2. Pull the new image.

```bash
docker pull ghcr.io/sphexi/dockmin:latest
```

Success: the output ends with `Status: Downloaded newer image` or `Status: Image is up to date`.

3. Remove the container. Both volumes are kept.

```bash
docker stop --time 45 dockmin
docker rm dockmin
```

4. Run the command the container was created with. For the quick start, that is the command under [Start dockmin](Getting-Started-Quick-Start#start-dockmin).
5. Read the log.

```bash
docker logs dockmin
```

Success: no `startup_check_failed` line, and `docker ps --filter name=dockmin` reports `(healthy)`.

| Item | Behaviour |
|---|---|
| Migrations | Run at startup, before the listeners accept requests |
| Data | The volume `dockmin-data` is kept |
| Key | The volume `dockmin-key` is kept and the same key file is read |
| Certificate | Reused while valid |
| Version tag | A container created from a version tag stays on that version. Pull and run the new tag |
| Database written by a newer version | The start is refused: `This database was written by a newer dockmin`. The database is not modified. The `database` check fails and the exit status is `3` ([Database](Troubleshooting-Startup#database)) |
| Going back | Restore the backup taken before the upgrade, with the older image ([Restore](Administration-Backups-Restore)) |

## Upgrade a Compose installation

The Instance page offers no update to a Compose deployment ([Instance](Administration-Instance)).

1. Download a backup from the Backups page and keep the encryption key ([Backups](Administration-Backups)).
2. Update the source to the new release.

```bash
git fetch --tags
git checkout <release-tag>
```

3. Build the new image.

```bash
docker build -t dockmin:<new-version> .
```

4. Point `DOCKMIN_IMAGE` at the new image.

```bash
sed -i 's|^DOCKMIN_IMAGE=.*|DOCKMIN_IMAGE=dockmin:<new-version>|' .env
```

5. Recreate the container. Use the same `-f` options as the deployment.

```bash
docker compose up -d
```

6. Read the log.

```bash
docker compose logs dockmin
```

Success: no `startup_check_failed` line, and `docker compose ps` reports `(healthy)`.

| Item | Behaviour |
|---|---|
| Migrations | Run when the container starts, ahead of the listeners |
| Data | The volume `<project>_dockmin-data` is kept |
| Key | The same key file is read |
| `.env` and `secrets/` | Only the `DOCKMIN_IMAGE` line of `.env` changes. `secrets/` is unchanged |
| Database written by a newer version | `This database was written by a newer dockmin`: the start is refused, the database is unchanged, the `database` check fails and the exit status is `3` ([Database](Troubleshooting-Startup#database)) |
| Going back | Run the older image and restore the backup taken before the upgrade ([Restore](Administration-Backups-Restore)) |

For an image from a registry, step 2 still applies: `compose.yaml` and `examples/` must come from the same release as the image. Skip step 3, set `DOCKMIN_IMAGE` to the new reference in step 4, and pull it before step 5.

```bash
docker compose pull
```

## Remove a docker run installation

Run every command in this section in the same shell.

1. Read the image reference, because the next commands remove the container it is read from.

```bash
image="$(docker inspect --format '{{.Config.Image}}' dockmin)"
```

2. Remove the container, keeping the data and the key.

```bash
docker stop --time 45 dockmin
docker rm dockmin
```

Success: `docker ps -a --filter name=dockmin` prints only the header. The volumes `dockmin-data` and `dockmin-key` remain.

3. Optional. **Remove the data.** The next command deletes the volume `dockmin-data`: the database, every stored credential, the stack files, the generated certificate and any restore leftovers. Without a backup and its key the data cannot be recovered.

```bash
docker volume rm dockmin-data
```

4. Optional. **Remove the key.** The next command deletes the volume `dockmin-key`, the only copy of the key on this host once the copy made by `docker cp` is moved off it. Without a copy of `secret.key`, the stored credentials in any surviving data volume and every archive made with this key can never be read.

```bash
docker volume rm dockmin-key
```

5. Remove the image.

```bash
docker image rm "$image"
```

Containers, stacks, networks and volumes created through dockmin on managed hosts are not removed. Key copies made with `docker cp` remain where they were written. Failure at `docker volume rm`: `volume is in use` means a container still mounts it. Remove that container first.

## Remove a Compose installation

1. Stop and remove the container, keeping the data. Pass the same `-f` options used to start.

```bash
docker compose down
```

Success: `docker compose ps` lists no service. The volume `<project>_dockmin-data` and the files in `secrets/` remain.

2. Optional. **Remove the data.** The next command deletes the volume `<project>_dockmin-data`: the database, every stored credential, the stack files and any restore leftovers. Without a backup and its key the data cannot be recovered.

```bash
docker compose down --volumes
```

3. Remove the image.

```bash
docker image rm dockmin:local
```

The files in `secrets/` stay until deleted by hand, including the key.

## See also

- [Installation](Getting-Started-Installation)
- [Compose installation](Getting-Started-Installation-Compose)
- [Instance](Administration-Instance): update from the interface
- [Backups](Administration-Backups)
- [Restore](Administration-Backups-Restore)
