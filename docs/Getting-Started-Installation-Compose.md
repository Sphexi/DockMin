Compose runs the same image with the key as a Docker secret and plain HTTP on the host's loopback. Every command on this page runs from the repository root, which [Get the source and image](#get-the-source-and-image) creates.

## Compose file

| Item | Value |
|---|---|
| Key | The file `secrets/dockmin_secret_key`, passed as `DOCKMIN_SECRET_KEY_FILE`. No key is generated and no key volume is used |
| HTTPS | `compose.yaml` sets `DOCKMIN_TLS_SELF_SIGNED` to `false`. Compose serves plain HTTP on `127.0.0.1`. The direct HTTPS example supplies a certificate |

The shipped [`compose.yaml`](https://github.com/Sphexi/DockMin/blob/main/compose.yaml) runs the image. It has no `build:` section.

| Setting | Value |
|---|---|
| Image | `${DOCKMIN_IMAGE:-dockmin:local}` |
| Published port | `127.0.0.1:${DOCKMIN_PORT:-8000}`: the plain listener on the host's loopback |
| Encryption key | A file secret from `./secrets/dockmin_secret_key`, read as `DOCKMIN_SECRET_KEY_FILE=/run/secrets/dockmin_secret_key`. A key is never generated, and no `/key` volume is mounted |
| Self-signed certificate | Off: `DOCKMIN_TLS_SELF_SIGNED` is fixed to `false`, so the published port serves the application |
| Data | The Compose volume `dockmin-data`, named `<project>_dockmin-data` by Docker (`dockmin_dockmin-data` for a directory named `dockmin`), at `/data` |
| Docker socket | `/var/run/docker.sock`, mounted read-write, with `group_add` of `${DOCKER_GID:-999}` |
| Root filesystem | `read_only: true` |
| `/tmp` | `tmpfs`, `size=64m,mode=1777,noexec,nosuid,nodev` |
| Capabilities | `cap_drop: [ALL]` |
| Privileges | `security_opt: [no-new-privileges:true]` |
| Limits | `cpus: "2"`, `memory: 1g`, `pids: 512` |
| Stop grace period | `150s` ([Time allowed for a stop](Reference-Deployment-Startup#time-allowed-for-a-stop)) |
| Logging | `json-file`, `max-size: 10m`, `max-file: "5"` |
| Restart | `unless-stopped` |
| Variables passed | [Variables passed by `compose.yaml`](Reference-Configuration#variables-passed-by-composeyaml) |

- [`.env.example`](https://github.com/Sphexi/DockMin/blob/main/.env.example) lists every variable the file and the examples read, with its default.
- The Docker API grants effective root on the host to anything that reaches it. The socket is the dockmin container's reach.
- Compose has no egress policy. Outbound access is the default bridge network's; restrict it at the host firewall ([Registry connections](Administration-Registries-Access)).

## Get the source and image

### Source

1. Clone the repository.

```bash
git clone https://github.com/Sphexi/DockMin.git dockmin
cd dockmin
```

Success: the directory `dockmin` holds `compose.yaml`, `.env.example` and `examples/`. Failure: `git: command not found` means `git` is not installed.

### Image

Published image: set `DOCKMIN_IMAGE` as described under [An image from a registry](#an-image-from-a-registry) and pull it before [Start](#start). Image built from source: build it as described in [Build from source](https://github.com/Sphexi/DockMin/blob/main/CONTRIBUTING.md#build-from-source). The build produces `dockmin:local`, which is the default of `DOCKMIN_IMAGE`.

## Create the encryption key

dockmin encrypts stored credentials with one key. Create it once.

1. Create the key file.

```bash
install -d -m 0700 secrets
(umask 077 && openssl rand -base64 32 | tr -d '\r\n' > secrets/dockmin_secret_key)
```

2. Check its size.

```bash
wc -c secrets/dockmin_secret_key
```

Success: `44 secrets/dockmin_secret_key`.

3. **Copy the key to a place outside this host and outside every backup before going on.** A backup archive never contains the key. A restore asks for it, and without it the archive and the credentials in the database cannot be read ([Backups](Administration-Backups)).
4. Give the file to the container user. Run as root, after copying the key.

```bash
chown 10001:10001 secrets/dockmin_secret_key
chmod 0400 secrets/dockmin_secret_key
```

Success: `ls -ln secrets/dockmin_secret_key` shows mode `-r--------` and owner `10001 10001`. After this only root and uid 10001 can read the file. A file that other host users can read gives them the key and, with any archive, every stored secret in it.

5. Check whether a host account uses uid 10001.

```bash
getent passwd 10001
```

No output means no host account uses the id. A line names an account that can read the key.

| Item | Value |
|---|---|
| Format | Base64 of 32 random bytes. Whitespace around the value is ignored |
| Location | `secrets/dockmin_secret_key`, mounted by `compose.yaml` as the Docker secret `dockmin_secret_key` |
| Reader | The container runs as uid 10001. The mounted file keeps the host file's owner and mode |
| Unreadable by uid 10001 | The container exits with `startup_check_failed`, check `encryption_key`, problem `DOCKMIN_SECRET_KEY_FILE does not point to a readable file` ([Self-check failures](Troubleshooting-Startup#self-check-failures)) |

## Configure

1. Copy the example environment file.

```bash
cp .env.example .env
```

| Variable | Set to |
|---|---|
| `DOCKER_GID` | The numeric group that owns the Docker socket. The container user needs it to open the socket |
| `DOCKMIN_PORT` | Port published on `127.0.0.1` and used by the plain HTTP listener ([Configuration](Reference-Configuration#listeners-and-network)) |
| `DOCKMIN_COOKIE_SECURE` | `false` only to sign in over plain HTTP on this host. Leave `true` when HTTPS is served |

2. Find the group and write it to `.env`.

```bash
stat -c %g /var/run/docker.sock
sed -i "s/^DOCKER_GID=.*/DOCKER_GID=$(stat -c %g /var/run/docker.sock)/" .env
```

Success: `grep ^DOCKER_GID= .env` prints the number `stat` printed.

3. To sign in over plain HTTP at `http://127.0.0.1:8000/`, turn the `Secure` attribute off.

```bash
sed -i 's/^DOCKMIN_COOKIE_SECURE=.*/DOCKMIN_COOKIE_SECURE=false/' .env
```

The session and CSRF cookies carry the `Secure` attribute by default, so a browser signs in only over HTTPS ([Cookies](Reference-Security#cookies)). Every variable: [Configuration](Reference-Configuration).

While `DOCKMIN_COOKIE_SECURE` is `false`:

- Passwords and session cookies travel over plain HTTP, and dockmin logs `cookie_secure_disabled` at start.
- Do not change the address `compose.yaml` publishes (`127.0.0.1`).

From another machine, forward the port over SSH and open `http://127.0.0.1:8000/` on that machine. Use the value of `DOCKMIN_PORT` for both ports when it is not `8000`.

```bash
ssh -L 8000:127.0.0.1:8000 <user>@<server-host>
```

### An image from a registry

Set `DOCKMIN_IMAGE` to the reference of an image pushed to a registry, then pull it. `<dockmin-image>` is that reference, for example the image in the [Quick start](Getting-Started-Quick-Start#start-dockmin) command.

```bash
sed -i 's|^DOCKMIN_IMAGE=.*|DOCKMIN_IMAGE=<dockmin-image>|' .env
docker compose pull
```

Success: `docker compose pull` ends with the service `Pulled`.

## Start

1. Start the service.

```bash
docker compose up -d
docker compose ps
```

Success: the `STATUS` column reports `Up <time> (healthy)` and `PORTS` shows `127.0.0.1:8000->8000/tcp, 8443/tcp`.

| Item | Value |
|---|---|
| Published port | `127.0.0.1:8000`, the plain HTTP listener |
| Data | The Compose volume `dockmin-data`, named `<project>_dockmin-data` by Docker, at `/data` |
| Restart policy | `unless-stopped` |

2. On failure, read the log. A failed start logs one `startup_check_failed` line and exits.

```bash
docker compose logs dockmin
```

| Symptom | Cause |
|---|---|
| `pull access denied for dockmin` | The image `dockmin:local` was not built ([Image](#image)) |
| Compose names a missing file under `secrets/` | The key file does not exist ([Create the encryption key](#create-the-encryption-key)) |
| `startup_check_failed`, check `encryption_key` | The key file is unreadable by uid 10001 or does not hold base64 of 32 bytes |

Other causes and actions: [Self-check failures](Troubleshooting-Startup#self-check-failures).

## First administrator

At the first start no user exists. Every request is redirected to `/setup` until an administrator is created. dockmin logs a one-time value once, at `WARNING`.

1. Read the one-time value.

```bash
docker compose logs dockmin | grep "First-run setup"
```

```text
dockmin-1  | {"timestamp": "…", "level": "WARNING", "logger": "app.auth.bootstrap", "message": "First-run setup is required. Open /setup and submit this one-time value: <value>", "request_id": null}
```

2. Open `http://127.0.0.1:8000/setup`.
3. Enter the one-time value in `Setup token`, an `Administrator username`, and a `Password` twice (`Confirm password`).
4. Choose `Create administrator`. The user is created as an administrator and the browser is sent to the sign-in page.
5. Sign in with that username and password.

The one-time value, username and password rules, and the failure messages are those of [Complete setup](Getting-Started-Quick-Start#complete-setup), steps 3 to 5. The environment list then shows the panel `Add your first environment` ([Environments](Usage-Environments)); with Compose, a socket the container user cannot open is fixed through `DOCKER_GID`.

## Direct HTTPS

dockmin serves HTTPS itself from a certificate and key. Port 443 serves the application and port 80 redirects to it ([HTTPS](Administration-Certificate#https)).

| Item | Value |
|---|---|
| Override file | `examples/direct-https/compose.yaml` |
| Certificate | `secrets/tls_fullchain.pem`: PEM, leaf first, then the chain. Another path: `DOCKMIN_TLS_CERT_SOURCE`. File secret `dockmin_tls_cert`, read as `DOCKMIN_TLS_CERT_FILE=/run/secrets/dockmin_tls_cert` |
| Key | `secrets/tls_privkey.pem`: unencrypted PEM. Another path: `DOCKMIN_TLS_KEY_SOURCE`. File secret `dockmin_tls_key`, read as `DOCKMIN_TLS_KEY_FILE=/run/secrets/dockmin_tls_key` |
| Reader | uid 10001 |
| Published ports | `${DOCKMIN_HTTPS_PUBLIC_PORT:-443}` to the HTTPS port (`DOCKMIN_HTTPS_PORT`), and `80` to `DOCKMIN_PORT` |
| Names | The certificate's subject alternative names must list the host name browsers use |
| Self-signed certificate | Not generated: the supplied files take precedence over `DOCKMIN_TLS_SELF_SIGNED` |

| Variable | Value in the example |
|---|---|
| `DOCKMIN_HTTPS_PUBLIC_PORT` | 443. Port a redirect names |
| `DOCKMIN_HTTPS_PORT` | `8443`. Port of the HTTPS listener inside the container |
| `DOCKMIN_HTTP_MODE` | `redirect`. What port 80 does: `redirect`, `serve` or `off` ([Configuration](Reference-Configuration#listeners-and-network)) |
| `DOCKMIN_DIRECT_CLIENTS` | `false`, from `compose.yaml`. `true` turns per-address limits on ([Configuration](Reference-Configuration#listeners-and-network)) |

The override uses the `!override` YAML tag of Compose files and is tested with Compose v2.33.0 and v5.5.1.

1. For a trial, create a self-signed certificate. Browsers warn about it. For production, place the certificate and key from a certificate authority at the two paths.

```bash
openssl req -x509 -newkey rsa:2048 -nodes -days 30 \
  -keyout secrets/tls_privkey.pem -out secrets/tls_fullchain.pem \
  -subj "/CN=<host-name>" -addext "subjectAltName=DNS:<host-name>"
```

2. Make both files readable by the container user, and set the cookies back to `Secure`.

```bash
chown 10001:10001 secrets/tls_fullchain.pem secrets/tls_privkey.pem
chmod 0400 secrets/tls_fullchain.pem secrets/tls_privkey.pem
sed -i 's/^DOCKMIN_COOKIE_SECURE=.*/DOCKMIN_COOKIE_SECURE=true/' .env
```

3. Start with the override file.

```bash
docker compose -f compose.yaml -f examples/direct-https/compose.yaml up -d
docker compose -f compose.yaml -f examples/direct-https/compose.yaml ps
```

Success: `STATUS` reports `(healthy)`. Failure: a `startup_check_failed` line with check `tls_material` means the files are unreadable by uid 10001 or are not a PEM certificate and its key ([TLS material](Troubleshooting-Startup#tls-material)).

4. Open `https://<host-name>/`. `http://<host-name>/` redirects to it. Pass the same `-f` options to every later Compose command for this deployment.

A replaced certificate is served after a restart. `Administration > Certificate` shows what is loaded ([Certificate](Administration-Certificate)).

## See also

- [Installation](Getting-Started-Installation)
- [Reverse proxy](Getting-Started-Installation-Reverse-Proxy): nginx example for Compose
- [Upgrading and removing](Getting-Started-Upgrading-and-Removing)
- [Configuration](Reference-Configuration)
- [Certificate](Administration-Certificate)
- [Backups](Administration-Backups)
