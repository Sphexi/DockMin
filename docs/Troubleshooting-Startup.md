Startup, certificate, instance and restart messages, each with its cause and fix. The checks themselves: [Startup self-check](Reference-Deployment-Startup#startup-self-check).

## Container exits or restarts

A failed startup precondition writes one log line whose `message` is `startup_check_failed`, with the fields `check`, `problem`, `remedy`, `fatal` and `during`. Read it for a container named `dockmin`, started with `docker run`:

```bash
docker logs dockmin
```

With Compose:

```bash
docker compose logs dockmin
```

```text
{"timestamp": "…", "level": "ERROR", "logger": "app.selfcheck", "message": "startup_check_failed", "request_id": null, "check": "<check>", "problem": "<problem>", "remedy": "<remedy>", "fatal": true, "during": "startup"}
```

Exit statuses: [Serving](Reference-Deployment#serving).

| Symptom | Cause | Fix |
|---|---|---|
| `Conflict. The container name "/dockmin" is already in use` | A container of that name exists | Remove it ([Remove a docker run installation](Getting-Started-Upgrading-and-Removing#remove-a-docker-run-installation)) or choose another `--name` and use it in every later command |
| `Could not find the file /key/secret.key in container dockmin` | The container uses a supplied key (`DOCKMIN_SECRET_KEY` or `DOCKMIN_SECRET_KEY_FILE`) and generated none | No key file is expected; the supplied key is the key |
| `pull access denied for dockmin` | The image `dockmin:local` was not built | Build it ([Compose installation](Getting-Started-Installation-Compose#get-the-source-and-image)) |
| Compose names a missing file under `secrets/` | The key file does not exist | [Create the encryption key](Getting-Started-Installation-Compose#create-the-encryption-key) |
| `startup_check_failed`, check `encryption_key` | The key file is unreadable by uid 10001 or does not hold base64 of 32 bytes | [Create the encryption key](Getting-Started-Installation-Compose#create-the-encryption-key) |
| `docker ps` alternates between `Restarting (2)` or `Restarting (3)` and `Up N seconds (health: starting)`. `Restarting` shows only between attempts | The container was started with `--restart unless-stopped` and exits at every start because a check failed. The number is the exit status | Read the log line, correct the cause and recreate the container. `docker stop dockmin` ends the restart loop first |

Read the log, then end the restart loop:

```bash
docker logs dockmin
docker stop dockmin
```

The exit status of a stopped container:

```bash
docker inspect --format '{{.State.ExitCode}}' dockmin
```

## Self-check failures

A configuration error in a `problem` column below is logged with the prefix `invalid configuration: `. Each check below has its own section. Failures that belong to no check:

| Message | Cause | Fix |
|---|---|---|
| `configuration_invalid` with a `problem` naming a variable. Exit `2` | A variable is outside its range or form ([Configuration](Reference-Configuration)); two listeners share a port (`DOCKMIN_HTTPS_PORT must differ from DOCKMIN_PORT`); `DOCKMIN_HTTP_MODE` is `redirect` or `off` with TLS off; or `DOCKMIN_TLS_SELF_SIGNED` is not a boolean | Correct the named variable. TLS is off with `DOCKMIN_TLS_SELF_SIGNED=false` and no certificate files. The boolean message reads `invalid configuration: DOCKMIN_TLS_SELF_SIGNED: Input should be a valid boolean, unable to interpret input` |
| uvicorn reports an error binding an address | The port is in use, or `DOCKMIN_HOST` is not an address of the container. Exit `3` | Change `DOCKMIN_PORT` or `DOCKMIN_HTTPS_PORT`, or stop the process that holds it |
| `Application startup failed. Exiting.` after a `startup_check_failed` line | The check above it. Exit `3` | Act on that line |

## Database

Applied migrations are matched to the image's migration files by version and name. Exit `3` for every row.

| Message (`problem`) | Cause | Fix |
|---|---|---|
| `The database schema check failed: This database was written by a newer dockmin (schema N; this build supports M). Run that version or restore a backup.` | The image is older than the database. The database is not modified. `remedy`: `The database has not been modified` | Run the image version that wrote it, or restore a backup taken before the upgrade |
| `The database schema check failed: migration NNNN_<name>.sql was applied but its file is missing` | The image lacks a migration file that the database applied | Reinstall the image the database was created with, or restore a backup |
| `The database schema check failed: migration NNNN was applied as NNNN_<name>.sql but the file is now NNNN_<other-name>.sql` | The image names a migration differently from the database's record | The same |
| `The database schema check failed: the ledger has no record of migration NNNN` | The database's migration record has a gap | The same |
| `The database schema check failed: migration file <file> does not match NNNN_name.sql`, `migration version NNNN is used by <file> and <file>`, `migration NNNN is missing before <file>` | The image's own migration files are malformed | Reinstall the image |
| `The database schema check failed: migration <file> would leave a row in <table> referring to a row that does not exist` | A migration failed its foreign-key check. The migration is rolled back | Reinstall the image, or restore a backup |
| `The database could not be opened: ...` | The file is damaged or is not a dockmin database, or a migration statement failed. A migration runs in one transaction, so a failed one is rolled back and the database stays at the earlier schema | Check that the data directory holds the dockmin database. Restore a backup if the file is damaged |
| `The database could not be read while checking the encryption key: ...` | The database opened and migrated, then failed while the key was checked against it | Check that the data directory holds the dockmin database and that the file is not damaged. Restore a backup if it is |
| `The database file could not be created or read: ...` | Permissions or free space | Check the data directory's permissions and free space |

- The `remedy` of every `database schema check failed` row except the newer-schema row reads: `Reinstall the image the database was created with, or restore a backup taken with it`.
- The `remedy` of the other rows reads: `Check that the data directory holds the dockmin database and that the file is not damaged; restore a backup if it is`, and for the last row `Check the permissions and free space of the data directory`.
- A database refused after a self-update: the copy of the earlier database is in `update/<update id>/db-before/` ([Manual recovery](Administration-Instance#manual-recovery)).

## Data directory

Exit `3` for every row.

| Message (`problem`) | Cause | Fix |
|---|---|---|
| `The data directory <dir> does not exist`, `<dir> is not a directory` | No volume is mounted at the data directory | Create the directory or mount a volume there, writable by uid 10001 |
| `The data directory <dir> is a symbolic link` | The path is a link | Point `DOCKMIN_DATA_DIR` at the directory itself, or mount a volume there |
| `The data directory <dir> is not writable` | The process user cannot write | Make the directory writable by uid 10001 |
| `Another dockmin process is using the data directory` | A second process, or a second container on the same volume, holds the instance lock | Stop the other process, or give this one its own data directory ([Single instance](Reference-Deployment-Startup#single-instance)) |
| `The data directory's lock file cannot be used` | `dockmin.lock` is not a regular file owned by the process user | Check the lock file in the data directory |
| `The SQLite temporary directory <path> cannot be created` | `SQLITE_TMPDIR` names a path the process user cannot create | Change `SQLITE_TMPDIR` or its parent's permissions |
| `The Docker connection work directory under the data directory cannot be prepared` | A link or a file stands where the directory should be | Check that it is a real directory owned by the process user |
| `A Compose work or stacks directory under the data directory cannot be prepared` | A link or a file stands where `compose-work` or `stacks` should be, or `stacks` belongs to another user | Check that they are real directories owned by the process user |

## Compose CLI

| Message (`problem`) | Cause | Fix |
|---|---|---|
| `The configured Docker Compose binary must be an absolute path to an executable file owned by root or the server's user, with no group or world write access to the file or its directory.` Exit `3` | The configured binary is not an absolute path to an executable owned by root or the process user, or its file or directory is writable by group or others | Set an absolute path to a binary that meets [Compose binary location](Reference-Deployment#compose-binary-location), or unset the variable |
| `The Docker Compose binary was not found; stacks are unavailable`, `The Docker Compose version could not be read; stacks are unavailable`, `Docker Compose <version> is older than v2.32.0; stacks are unavailable` | Not fatal: the process starts and every Compose operation is refused | Install Compose v2.32.0 or later, or use the image ([Stack troubleshooting](Troubleshooting-Stacks)) |

The `remedy` of the first row reads: `Set DOCKMIN_COMPOSE_BINARY to an absolute path to an executable that only root or the process user can write, or unset it to search PATH`.

## Buildx

| Message (`problem`) | Cause | Fix |
|---|---|---|
| `The buildx binary was not found or is not trusted; stack builds are unavailable` | No buildx binary was found, or the one found or configured is not owned by root or the process user, or its file or directory is writable by group or others. | Use the image, which carries buildx. Outside the image, install buildx or set `DOCKMIN_BUILDX_BINARY` to a binary that meets [Buildx binary](Reference-Deployment#buildx-binary). Restart |

- The `remedy` reads: `The image carries buildx; otherwise install it, or set DOCKMIN_BUILDX_BINARY to an absolute path to an executable that only root or the process user can write`.
- A rejected binary is logged as `buildx_binary_untrusted` or `buildx_binary_unusable`, with the path.
- The check is never fatal. The process starts and only a deploy that would build an image is refused (`buildx_unavailable`).

## TLS material

| Message (`problem`) | Cause | Fix |
|---|---|---|
| `DOCKMIN_TLS_CERT_FILE and DOCKMIN_TLS_KEY_FILE must be set together` (exit `2`) | Only one of the two variables is set | Set both, or neither |
| `startup_check_failed` with `check` `tls_material` | The certificate and key files are unreadable by uid 10001, or are not a PEM certificate and its key | Make both files readable by uid 10001 ([Own certificate](Getting-Started-Installation#own-certificate)) |
| `The certificate file <path> cannot be read: <reason>`, `The private key file <path> cannot be read: <reason>`, `The certificate or key file cannot be read: <reason>` (exit `3`) | The file is missing or unreadable by uid 10001 | Check the path, the mount and the owner |
| `The certificate file <path> holds no PEM certificate` | The file is not PEM | Supply a PEM certificate chain, leaf first |
| `The certificate in <path> has fields that cannot be read` | The certificate is malformed | Issue the certificate again |
| `The private key in <path> does not match the first certificate in <path>` | Key and certificate are from different pairs, or the chain starts with a different certificate | Put the leaf certificate first and use its key |
| `The private key in <path> is not an unencrypted PEM key that can be loaded` | The key is encrypted or malformed | Supply an unencrypted PEM key. A passphrase is removed as described in [TLS material](Usage-Environments-Remote-TLS#tls-material-in-dockmin) |
| `The certificate directory <dir> is a symbolic link`, `The certificate directory <dir> is not a directory` | `<dir>` is `<DOCKMIN_DATA_DIR>/server-tls`, where the self-signed pair is kept, and it is a link or a file | Remove the link or file. dockmin creates the directory and the pair at the next start |
| `The self-signed certificate in <dir> cannot be stored: <strerror>` | The data directory is read-only, full, or not writable by the process user | Make `<DOCKMIN_DATA_DIR>` writable by uid 10001, free space, or set `DOCKMIN_TLS_SELF_SIGNED=false` and supply a certificate or terminate TLS in front of dockmin |

- Exit `3` for every row except the first.
- The `remedy` of a configuration error and of a file failure with a supplied certificate reads: `Check that DOCKMIN_TLS_CERT_FILE and DOCKMIN_TLS_KEY_FILE are readable by the user the process runs as (uid 10001 in the image) and hold a PEM certificate and its key`.
- The `remedy` of a self-signed pair failure reads: `Make <data_dir> writable by the user the process runs as (uid 10001 in the image), or set DOCKMIN_TLS_SELF_SIGNED=false and supply a certificate or terminate TLS in front of dockmin`, with the data directory's path in place of `<data_dir>`.

## JWT settings

The `remedy` of every row reads as below. Exit `2` for every row. The settings are described in [Settings](Usage-Teams-and-Users-Access-Platform#settings).

```text
Set DOCKMIN_JWT_HEADER, DOCKMIN_JWT_ISSUER, DOCKMIN_JWT_AUDIENCE and exactly one of DOCKMIN_JWT_JWKS_URL (an https: URL) or DOCKMIN_JWT_KEY_FILE (a PEM public key or a JWKS document), or remove every DOCKMIN_JWT_* setting to turn access platform sign-in off
```

| Message (`problem`) | Cause | Fix |
|---|---|---|
| `DOCKMIN_JWT_HEADER must be set when <variable> is set` | `DOCKMIN_JWT_ISSUER`, `DOCKMIN_JWT_AUDIENCE`, `DOCKMIN_JWT_JWKS_URL`, `DOCKMIN_JWT_KEY_FILE` or `DOCKMIN_JWT_CREATE_USERS` is set without the header | Set `DOCKMIN_JWT_HEADER`, or remove the variable |
| `<variable> must be set when DOCKMIN_JWT_HEADER is set` | The issuer or the audience is missing | Set it |
| `exactly one of DOCKMIN_JWT_JWKS_URL or DOCKMIN_JWT_KEY_FILE must be set when DOCKMIN_JWT_HEADER is set` | Neither key source is set, or both | Keep one |
| `DOCKMIN_JWT_KEY_FILE does not point to a readable file` | The path is missing, or the file is unreadable by uid 10001 | Check the path, the mount and the owner |
| `DOCKMIN_JWT_KEY_FILE is not usable: <reason>` | The file is neither a PEM public key nor a JWKS document | Supply a PEM public key or a JWKS document |
| `DOCKMIN_JWT_KEY_FILE holds no key that can verify a permitted algorithm` | Every key is private, symmetric, not for signing, or declares an algorithm outside `DOCKMIN_JWT_ALGORITHMS` | Supply a public signing key that fits the algorithms |
| `DOCKMIN_JWT_JWKS_URL: ... must be an https: URL without credentials or a fragment` | The URL is not `https:`, is over 2,048 characters, or carries credentials or a fragment | Correct the URL |
| `DOCKMIN_JWT_ALGORITHMS: ... entries must be among ES256, ES384, ES512, RS256, RS384, RS512, PS256, PS384, PS512, EdDSA` | An entry is not one of the ten permitted algorithms. `none` and `HS*` are not | Correct the list |
| `DOCKMIN_JWT_HEADER: ... must be a header name of letters, digits and hyphens` | The header name has another character, or is over 64 characters | Correct the name |
| `DOCKMIN_JWT_IDENTITY_CLAIM: ... must be a claim name, or dotted names for a nested claim` | The claim path has another character, an empty name, or more than 8 names. The same message names `DOCKMIN_JWT_USERNAME_CLAIM` | Correct the path |
| `DOCKMIN_JWT_ISSUER: ... must be text without control characters`, and the same for `DOCKMIN_JWT_AUDIENCE` | The value is empty or holds a control character | Correct the value |

Symptoms while running:

| Symptom | Cause | Fix |
|---|---|---|
| `jwt_refused` lines with one `reason`, and nobody is signed in | The token fails a verification step ([Verification](Usage-Teams-and-Users-Access-Platform#verification)). `bad_issuer`, `bad_audience`, `alg_not_allowed`, `key_type_mismatch`, `bad_signature` and `missing_claim` point at a setting or a key. `expired`, `not_yet_valid`, `iat_future` and `too_old` point at the clock or `DOCKMIN_JWT_MAX_AGE`. `malformed` and `too_long` point at the header's content | Compare the token's claims with the settings |
| `jwt_refused` with `keys_unavailable`, `unknown_kid` or `kid_required`, and `jwks_fetch_failed` lines | The keys cannot be fetched or do not hold the token's `kid` ([Key sources](Usage-Teams-and-Users-Access-Platform#key-sources)). `address_refused` means the URL's address is internal | Read the `reason` of `jwks_fetch_failed`. For `address_refused`, set `DOCKMIN_PERMITTED_INTERNAL_NETWORKS` ([Address policy](Reference-Security#address-policy)) |
| A verified user is sent to the login page, and the `login` row reads `jwt_unlinked` | No account is linked to the identity | Enter the identity on the user's page, or turn on `DOCKMIN_JWT_CREATE_USERS` ([Linking accounts](Usage-Teams-and-Users-Access-Platform#linking-accounts)) |
| A signed-in user is signed out at every request, and `logout` rows read `platform_assertion_ended` | The platform does not send the header on every request, or the token fails | Make the platform send the header on every request it forwards |

## Certificate warning

| Symptom | Cause | Fix |
|---|---|---|
| The browser shows a certificate warning on the first visit to `https://<server-host>:8443/` | dockmin serves a self-signed certificate that no browser trusts. Expected ([Self-signed certificate](Administration-Certificate#self-signed-certificate)) | Read the fingerprint from the log, compare it with the fingerprint in the browser's certificate viewer, then accept the certificate for this address |
| The warning names the address or host name as a mismatch | The certificate holds only `localhost`, `127.0.0.1` and `::1` | Compare the fingerprint and accept, or supply a certificate for the name in use |
| The warning returns after the certificate was accepted | A new certificate was generated: the log line `tls_certificate_self_signed` has `generated` `true` and a `reason` (`missing`, `unusable`, `expiring`, `expired` or `not_yet_valid`), or the data volume is new | Compare the new fingerprint with the log and accept it again |
| A browser warning is not acceptable for this deployment | A browser removes the warning only for a certificate that a trusted authority issued for the name in use | Supply a certificate with `DOCKMIN_TLS_CERT_FILE` and `DOCKMIN_TLS_KEY_FILE`, or terminate TLS at a reverse proxy ([Reverse proxy](Getting-Started-Installation-Reverse-Proxy)) |

Read the fingerprint, for a container named `dockmin`:

```bash
docker logs dockmin | grep tls_certificate_self_signed
```

The certificate page shows the same fingerprint after sign-in ([Certificate page](Administration-Certificate#certificate-page)).

## Proxy receives a redirect

| Symptom | Cause | Fix |
|---|---|---|
| A reverse proxy, or a check that calls the plain port, receives `308` answers with `Location: https://…:8443/…`. A request other than `GET` or `HEAD` receives `400` with the body `Use HTTPS` | The plain listener redirects because `DOCKMIN_TLS_SELF_SIGNED` is at its default `true` | Set `DOCKMIN_TLS_SELF_SIGNED=false` and recreate the container ([Reverse proxy](Getting-Started-Installation-Reverse-Proxy)) |

## Container not identified

How the container is found: [How the container is identified](Administration-Instance#how-the-container-is-identified).

| Symptom | Cause | Fix |
|---|---|---|
| The Instance page reads `dockmin could not identify a container of its own.` No container is marked `This dockmin instance` | dockmin does not run in a container, or neither `/proc/self/mountinfo` nor `/proc/self/cgroup` names a 64-digit container id | Expected outside a container. In a container, check that the runtime mounts `/etc/hostname`, `/etc/hosts` and `/etc/resolv.conf` from a path containing `containers/{id}/`, or names the container in the cgroup path |
| The Instance page names the container and reads `No environment reports this container.` | No environment's Engine reports a container with this id and this process's host name | Add an environment for the Docker host dockmin runs on ([Local socket](Usage-Environments-Local-Socket)). The id is protected on every environment. Volumes, the Compose project and the Swarm service are not protected until a home is found |
| The Instance page lists no environment with the badge `Used for restart`, and the restart is refused with `dockmin could not confirm its container through an environment on the local Docker socket, so it cannot restart itself.` | Only environments reached over TLS report the container | Add an environment of type `Local Docker socket` for the host, then reload the page |
| A notice reads `Some environments could not be read, so the protection of volumes, Compose projects and Swarm services may be incomplete there. dockmin keeps trying.` and lists them | Those environments did not answer when dockmin looked | [Environments that could not be read](Troubleshooting-Environments#environments-that-could-not-be-read) |
| `dockmin could not identify a container of its own, so it cannot restart itself.` | dockmin does not run in a container | As in the first row |

## Restart did not happen

| Symptom | Cause | Fix |
|---|---|---|
| The restart is refused with `A restore is in progress. Restart is unavailable until it finishes.` | A restore is running | Wait for the restore to end ([Restore](Administration-Backups-Restore)) |
| The restart is refused with `Stored secrets are being re-encrypted. Restart is unavailable until it finishes.` | A re-encryption holds the instance offline ([Offline gate](Administration-Encryption-Re-key#offline-gate)) | Wait for it to end |
| The restart is refused with `An update is in progress, or an earlier one left files in the data directory. Restart is unavailable until they are gone.` | An update helper is running, or an earlier update left files under `update/` in the data volume | Wait, or follow [Manual recovery](Administration-Instance#manual-recovery) |
| `dockmin's container is no longer on the host that was used to find it.` | The container was removed or recreated after dockmin found it | Reload the Instance page. Restart the container from the host. dockmin identifies its new container at start |
| `dockmin's container could not be read from the host.` | The container's inspect reply is larger than dockmin reads | Restart the container from the host |
| `The restart could not be recorded, so it was not sent. Try again.` | The activity row could not be written | Try again. Read the server log for a database error |
| `dockmin has restarted since this page was shown. Review the instance again.` | The process started again between the page and the confirmation | Open the Instance page again |
| `The container dockmin runs in changed since you reviewed it. Review it again.` | The container id differs from the one reviewed | Open the Instance page again |
| `Confirm the restart to continue.` | The restart was submitted without confirmation | Confirm on the `Restart dockmin` page |
| The restarting page reads `dockmin did not restart within N seconds.` and `instance_restart_failed` is in the log | The Engine refused the restart call or it failed. The call is made after the response, so the browser is not told | Read `docker logs dockmin` and `docker inspect dockmin` on the host, and restart the container there |
| The restarting page reads `dockmin did not restart within N seconds.` and `instance_restart_unconfirmed` is in the log | The Engine did not answer the restart call, so its outcome is unknown | Read `docker ps` on the host. Restart the container there if it did not restart |
| The restarting page reads `dockmin did not restart within N seconds.` and the container is stopped | The container stopped and did not start | Read the log line of the failed start ([Self-check failures](#self-check-failures)). Without a restart policy, start the container from the host |
| The activity log holds `instance_restart_requested` with result `success` and nothing restarted | `success` records that the restart was requested, before it is sent | Look for `instance_restart_failed` or `instance_restart_unconfirmed` in the log |

`N` is the container's stop timeout, 45 s when unset, plus 60 s.

## See also

- [Deployment startup](Reference-Deployment-Startup)
- [Instance](Administration-Instance)
- [Certificate](Administration-Certificate)
- [Troubleshooting index](Troubleshooting)
- [Frequently asked questions](Troubleshooting-FAQ)
