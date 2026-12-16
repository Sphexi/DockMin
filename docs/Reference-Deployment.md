How dockmin is served, the headers it sends, what the image contains, the external binaries it runs and the files it keeps in the data directory. The order of start and stop is on [Startup](Reference-Deployment-Startup).

## Serving

The image's command, `app.serving`, loads the settings, prepares the TLS certificate, builds the application and serves one or two listeners in one process.

| Item | Value |
|---|---|
| Processes | One. One worker. No setting adds more |
| Listeners | The HTTPS listener when TLS is on ([Certificate](Administration-Certificate)), and the plain HTTP listener ([HTTP modes](#http-modes)) |
| Application lifespan | Started and stopped once, by the primary listener: the HTTPS listener when TLS is on, else the plain listener |
| WebSocket message size | 65,536 bytes. A larger message closes the connection with code 1009 |
| `Host` header | One host with an optional port, else `400` ([`Host` header](#host-header)) |
| Per-address limits | Refuse when `DOCKMIN_TRUSTED_PROXIES` is set or `DOCKMIN_DIRECT_CLIENTS` is `true`, on either listener. Otherwise addresses are counted and logged only ([Rate limit](Reference-Limits-Requests-and-Engine-Replies#rate-limit)) |
| Connections | At most `DOCKMIN_MAX_CONCURRENT_REQUESTS` plus 4,096 open on each listener, idle ones included. Above it every request on that listener answers `503`. A connection whose request headers are not complete after 10 s is closed |
| Server header | Not sent |
| uvicorn access log | Off. uvicorn's loggers follow `DOCKMIN_LOG_LEVEL`. dockmin writes its own request lines when `DOCKMIN_ACCESS_LOG` is `true` ([Logging and diagnostics](Reference-Configuration#logging-and-diagnostics)) |
| Signals | `SIGTERM` and `SIGINT` start the shutdown ([Startup and shutdown order](Reference-Deployment-Startup#startup-and-shutdown-order)). A second one ends the wait for work in progress; the process ends within 15 s. A second `SIGINT` also forces the listeners to exit |
| Open connections at stop | Given 10 s on each listener. A stream still open after that is cancelled |

| Exit status | Meaning |
|---|---|
| `0` | Clean stop |
| `2` | The configuration is invalid ([Startup self-check](Reference-Deployment-Startup#startup-self-check)). Logged as `startup_check_failed` when `check` is `encryption_key`, `tls_material` or `jwt_settings`, otherwise as `configuration_invalid` |
| `3` | A startup check failed, the application failed to start, a TLS file could not be loaded or the self-signed pair could not be stored, the encryption key was refused, or a listener could not bind |

Types, defaults and ranges of every variable: [Configuration](Reference-Configuration).

| Subject | Variables | Page |
|---|---|---|
| Listeners | `DOCKMIN_HOST`, `DOCKMIN_PORT`, `DOCKMIN_HTTPS_PORT`, `DOCKMIN_HTTPS_PUBLIC_PORT`, `DOCKMIN_HTTP_MODE` | [HTTP modes](#http-modes) |
| TLS | `DOCKMIN_TLS_CERT_FILE`, `DOCKMIN_TLS_KEY_FILE`, `DOCKMIN_TLS_SELF_SIGNED` | [Certificate](Administration-Certificate) |
| Encryption key | `DOCKMIN_SECRET_KEY`, `DOCKMIN_SECRET_KEY_FILE`, `DOCKMIN_SECRET_KEY_DIR` | [Encryption](Administration-Encryption) |
| Request limit | `DOCKMIN_MAX_CONCURRENT_REQUESTS` | [Configuration](Reference-Configuration#listeners-and-network) |
| Outbound addresses | `DOCKMIN_PERMITTED_INTERNAL_NETWORKS` | [Address policy](Reference-Security#address-policy) |
| Client addresses | `DOCKMIN_DIRECT_CLIENTS` | [Configuration](Reference-Configuration#listeners-and-network) |
| Proxy | `DOCKMIN_TRUSTED_PROXIES`, `DOCKMIN_TRUSTED_ORIGINS` | [Reverse proxy](Getting-Started-Installation-Reverse-Proxy) |

### `Host` header

The application checks the `Host` header of every request before anything else reads it, on both listeners.

| Rule | Value |
|---|---|
| Header count | Exactly one |
| Host | A DNS name, an IPv4 address, an IPv6 address in brackets, or a Docker service or container name, which may hold underscores. At most 253 characters, 63 in a label |
| Port | Optional, at most 65535 |
| Missing or empty | Accepted on `/api/health` and `/api/ready` only |
| Anything else | HTTP: `400`. WebSocket: the handshake is refused (close code 1008) |

- Any host name of that form is served. The [redirect](#redirect) has stricter rules.

## HTTP modes

`DOCKMIN_HTTP_MODE` selects what the plain listener on `DOCKMIN_PORT` does.

| TLS on | Mode | Listeners |
|---|---|---|
| No | `serve` (default) | The application on HTTP |
| Yes | `redirect` (default) | The application on HTTPS; the redirect on HTTP |
| Yes | `serve` | The application on HTTPS and on HTTP |
| Yes | `off` | The application on HTTPS only |

TLS is on with a supplied certificate or a generated self-signed one. With the self-signed default, the redirect answers on `DOCKMIN_PORT` inside the container and `DOCKMIN_HTTPS_PORT` (`8443`) is the port to publish.

| Mode | Plain listener |
|---|---|
| `serve` | The same application, behind the same limits. The cookies are `Secure` by default, so a browser cannot sign in over it. It serves health checks and a proxy on a private network |

On the `serve` plain listener with TLS on, these paths are answered by the [redirect](#redirect) without reading the request body. A password or setup value is not read from a request that reaches the plain listener. A request carrying a forwarded scheme of `https` from a trusted proxy is not refused.

| Guarded path | Also guarded with one trailing `/` |
|---|---|
| `/login` | Yes |
| `/login/continue` | Yes |
| `/setup` | Yes |
| `/account` | Yes |
| `/account/password` | Yes |

Every other path on the plain listener is served as before. With the access log off, each refusal logs `plain_listener_sign_in_refused` with `path` and `method`. Without TLS nothing is guarded.

| `redirect` | The redirect below. It reads no forwarded header and touches no application state |
| `off` | None |

### Redirect

| Request | Answer |
|---|---|
| `GET` or `HEAD` | `308` to `https://<host>[:<public port>]<path>?<query>`, not cached, empty body |
| Any other method | `400`, `Use HTTPS`, connection closed. No redirect, so a request body sent in clear is not forwarded |
| A `Host` that is not accepted, or a target that is not a path | `400`, `Invalid request`, connection closed |
| WebSocket handshake | Refused |

| `Host` rule | Value |
|---|---|
| Header count | Exactly one |
| Host | A DNS name or IP address, or an IPv6 address in brackets. At most 253 characters. No user name |
| Port in `Host` | Ignored. The redirect names the public port |
| Allowed hosts | When `DOCKMIN_TRUSTED_ORIGINS` lists `https` origins, the host must be the host of one of them. Origins with another scheme are ignored |

- The port in the redirect is `DOCKMIN_HTTPS_PUBLIC_PORT`, else `DOCKMIN_HTTPS_PORT`. Port `443` is omitted.
- The redirect sends the [security headers](#security-headers) except `Strict-Transport-Security`.
- With `DOCKMIN_ACCESS_LOG` on, a `400` and a refused WebSocket handshake each write a line. A redirect writes none.

## Security headers

Every HTTP response the application produces carries these headers: pages, fragments, JSON, static files, redirects and every error response. The redirect listener sends them as well. Values set by a route are replaced.

| Header | Value | When |
|---|---|---|
| `Content-Security-Policy` | The policy chosen for the response ([below](#content-security-policy)) | Always |
| `X-Content-Type-Options` | `nosniff` | Always |
| `Referrer-Policy` | `same-origin` | Always |
| `X-Frame-Options` | `DENY` | Always |
| `Strict-Transport-Security` | `max-age=31536000`, no `includeSubDomains`, no `preload` | Only when the request's scheme is `https`: on the HTTPS listener with a supplied certificate, or forwarded as `https` by a trusted proxy |
| `Cache-Control` | `no-store` | On the pages, fragments, redirects, streams and downloads listed under [Cache-Control](#cache-control) |

The header is never sent on the self-signed listener, so a proxy that connects to it sets the header itself.


- A WebSocket handshake refusal carries no headers.
- No report endpoint exists. `Permissions-Policy`, `Cross-Origin-Opener-Policy` and `Cross-Origin-Resource-Policy` are not sent.

### Cache-Control

`Cache-Control: no-store` is sent per route, not on every response. It is sent on:

- Sign-in, account, user, team, group and API token pages.
- Environment pages, including the sidebar counts, and the pages of containers, images, volumes, networks, stacks, Swarm nodes, services, configs, secrets and Swarm stacks. This covers create and recreate pages and their progress views, the terminal, live log, statistics and progress streams, and container, volume and stack exports.
- Pages for app templates, template catalogues, registries, object storage, notifications, tags and automations.
- Administration pages for backups, restore, encryption, the instance certificate, instance restart and update, and jobs, with the backup download.
- Activity pages and fragments, and the activity export download.
- Redirects after a posted form, outcome result pages, name suggestions and the offline page shown during a restore.
- Error pages and error fragments, and the answers of a webhook call other than 404.
- The redirect listener's redirects.

### Content-Security-Policy

| Policy | Used for | Value |
|---|---|---|
| Default | Every response except the terminal page | `default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'` |
| Terminal | The terminal page | The default policy plus `style-src-elem 'self' 'unsafe-inline'` |

- `script-src` is `'self'` in both policies: no inline script, no `eval`, no nonce, no hash.
- No page carries an inline `<script>`, an `on*` attribute or a `javascript:` URL.
- The terminal policy allows inline `<style>` elements, which xterm.js creates at run time. No other page loads xterm.js.
- `connect-src 'self'` admits the same-origin WebSocket of the terminal.
- A terminal WebSocket counts toward `DOCKMIN_MAX_CONCURRENT_REQUESTS` while it is open.
- The interactive API documentation pages and the OpenAPI document are not served by the application.

## The image

The published image is run as described in [Quick start](Getting-Started-Quick-Start).

To build the image from the repository root:

1. Build it:

   ```bash
   docker build -t dockmin:local .
   ```

   Result: the build ends with a line that names `dockmin:local`. To set the version and revision, add `--build-arg DOCKMIN_VERSION=<version>` and `--build-arg DOCKMIN_REVISION=<40-character-commit>`.

2. Read the version label:

   ```bash
   docker image inspect dockmin:local --format '{{ index .Config.Labels "org.opencontainers.image.version" }}'
   ```

   Result: the command prints `0+local` when no version was passed. When the build fails, check network access to Docker Hub and the Python package index, and that BuildKit is enabled ([Prerequisites](Getting-Started-Prerequisites)).

| Item | Value |
|---|---|
| Base | `python:3.12-slim`, pinned by digest. Debian root certificates at `/etc/ssl/certs/ca-certificates.crt` |
| User | `dockmin`, uid and gid `10001` |
| Data directory | `/data`, owned by uid 10001, mode `0700` |
| Key directory | `/key`, owned by uid 10001, mode `0700`. A named volume mounted there takes the owner and mode when it is first mounted. A bind mount keeps its host owner and mode ([Key directory](Administration-Encryption#key-directory)) |
| Volumes | None declared. `/data` and `/key` are mounted by the command that runs the image |
| Permission bits | No file has the setuid or setgid bit. No path is group-writable, except sticky directories and symbolic links |
| Platforms | `linux/amd64` and `linux/arm64` |
| Python environment | `/opt/venv`, first on `PATH`. Dependencies are installed from `requirements.lock` with hashes and binary wheels only. The project is built with the tools in `build-requirements.lock`. |
| Version | The `DOCKMIN_VERSION` build argument: the release version in a published image, `0+local` by default |
| Revision | `/usr/share/dockmin/revision`, owned by root, mode `0644`, holding the `DOCKMIN_REVISION` build argument. Absent when the argument is not 40 lowercase hexadecimal characters |
| Package tools | `pip` is removed. No compiler, no `docker` CLI |
| Environment | `DOCKMIN_DATA_DIR=/data`, `SQLITE_TMPDIR=/data/sqlite-tmp`, `PYTHONDONTWRITEBYTECODE=1`, `PYTHONUNBUFFERED=1` |
| Ports | `EXPOSE 8000 8443` |
| Command | `["python", "-m", "app.serving"]` |
| Labels | `org.opencontainers.image.title`, `org.opencontainers.image.version`, `org.opencontainers.image.licenses` |

| Binary | Version | Path | Licence files |
|---|---|---|---|
| Docker Compose | v5.5.1 | `/usr/local/libexec/docker/cli-plugins/docker-compose` | `/usr/share/licenses/docker-compose/` |
| Docker buildx | 0.38.2 | `/usr/local/libexec/docker/cli-plugins/docker-buildx` | `/usr/share/licenses/buildx/` |

- Each binary belongs to `root`, mode `0755`, and is run directly by dockmin. The image has no `docker` CLI.
- The buildx binary is 68,374,690 bytes on `linux/amd64` and 63,766,690 bytes on `linux/arm64`. The image is larger by that size.
- buildx runs only for [stack builds](Usage-Stacks-Builds). A server that never builds stacks still carries it. Outside the image, `DOCKMIN_BUILDX_BINARY` points at another binary ([Buildx binary](#buildx-binary)).
- Writable paths with a read-only root filesystem: `/data` (a volume), `/key` (a volume, written when the key is generated or replaced) and `/tmp` (a `tmpfs`). Without a volume at `/data`, or at `/key` when the key is generated, a read-only root filesystem makes the start fail.
- SQLite temporary files go to `/data/sqlite-tmp`, created at start with mode `0700`. Compose work directories are per invocation, and per image build, under `/data/compose-work`.

## Health check

The image checks itself every 30 s with a 5 s timeout, a 15 s start period and 3 retries, through the `app.serving.healthcheck` module.

| Item | Value |
|---|---|
| Probe | `GET /api/health` on `DOCKMIN_HOST`, with `0.0.0.0` read as `127.0.0.1` and `::` as `::1`. Timeout 4 s |
| Listener | The HTTPS listener, certificate not verified, when both TLS file variables are set in the environment or `DOCKMIN_TLS_SELF_SIGNED` is unset, blank, or not a false spelling below. Otherwise the plain listener |
| Port | `DOCKMIN_HTTPS_PORT` or `DOCKMIN_PORT`, by the listener |
| Result | Exit `0` on a `200` answer, else `1` |
| False spellings of `DOCKMIN_TLS_SELF_SIGNED` | `0`, `false`, `f`, `no`, `n`, `off`, in any case, with surrounding whitespace ignored |
| Input | The process environment only: `DOCKMIN_HOST`, `DOCKMIN_PORT`, `DOCKMIN_HTTPS_PORT` and the three TLS variables. No settings file |

## Docker Compose

Stacks need the Docker Compose v2 CLI on the dockmin server ([Stacks](Usage-Stacks)).

| Requirement | Value |
|---|---|
| Version | v2.32.0 or later |
| Form | The standalone Compose plugin binary (`docker-compose`), run directly with an argument list. The Docker CLI and its Compose subcommand are not used |
| The image | Carries the binary at `/usr/local/libexec/docker/cli-plugins/docker-compose`, v5.5.1 |
| Connections | From the dockmin server to the environment's host: the local socket, or TCP with the environment's TLS material. The host of a TCP environment passes the [address policy](Reference-Security#address-policy) first |
| Registries and proxies | Compose contacts no registry; the host pulls images. Proxy variables are not set |

Settings: `DOCKMIN_COMPOSE_BINARY` and `DOCKMIN_COMPOSE_TIMEOUT_SECONDS` ([Configuration](Reference-Configuration#docker-compose)).

- The shipped `compose.yaml` passes neither variable. Set them in an override file ([Variables passed by compose.yaml](Reference-Configuration#variables-passed-by-composeyaml)).
- `DOCKMIN_COMPOSE_TIMEOUT_SECONDS` limits one stack deploy, redeploy, start, stop or remove, covering its image pulls and its Compose command.
- At the time limit the Compose process group receives `SIGTERM`, then `SIGKILL` after 10 seconds. The stack's result is `outcome_unknown`.
- Version, check and container reads have fixed limits of 10, 30 and 30 seconds. At most 4 Compose processes run at once.

## Compose binary location

The binary is located once at start and run by its absolute path. `PATH` is not consulted again.

| Order | Source |
|---|---|
| 1 | `DOCKMIN_COMPOSE_BINARY`, when set |
| 2 | The first that exists of `/usr/local/libexec/docker/cli-plugins/docker-compose`, `/usr/libexec/docker/cli-plugins/docker-compose`, `/usr/local/lib/docker/cli-plugins/docker-compose`, `/usr/lib/docker/cli-plugins/docker-compose` |
| 3 | `docker-compose` on the `PATH` of the dockmin process |

| Requirement | Detail |
|---|---|
| Path | Absolute, to a regular executable file. Symbolic links are followed; the checks below apply to the target and its directory |
| Ownership | The file and its directory belong to `root` or to the user dockmin runs as |
| Mode | Neither the file nor its directory is writable by its group or by others |

| Situation | Result |
|---|---|
| `DOCKMIN_COMPOSE_BINARY` fails the requirements | dockmin does not start (status `3`). Logged as `startup_check_failed` |
| A path in the search fails the ownership or mode requirement | It is skipped. Logged as `compose_binary_untrusted` with the path; the search continues |
| No binary found | dockmin starts. Logged as `compose_binary_not_found` and `startup_check_failed` (not fatal). Stack pages render; every Compose operation is refused |
| Version older than v2.32.0 | dockmin starts. Logged as `compose_below_floor` with `installed` and `required`, and `startup_check_failed` (not fatal). Every Compose operation is refused |
| Version cannot be read | dockmin starts. Logged as `compose_version_unreadable` and `startup_check_failed` (not fatal). The next page load or operation tries again, at most once a minute |
| Version read | Logged as `compose_detected` |

The version is read once. Replacing the binary needs a restart.

## Buildx binary

Stack builds need the buildx binary on the dockmin server ([Stack builds](Usage-Stacks-Builds)).

| Requirement | Value |
|---|---|
| Form | The standalone buildx plugin binary (`docker-buildx`), run directly with an argument list as `docker-buildx build …`. The Docker CLI is not used |
| Version | No floor is checked. The image carries 0.38.2 |
| The image | Carries the binary at `/usr/local/libexec/docker/cli-plugins/docker-buildx` |
| Connections | buildx connects from the dockmin server to the environment's host, as Compose does. It contacts no registry: dockmin pulls the base images. Proxy variables are not set |

The binary is located once at start and run by its absolute path. The requirements of [Compose binary location](#compose-binary-location) apply: an absolute path to a regular executable file, owned with its directory by `root` or the dockmin user, writable by neither group nor others.

| Order | Source |
|---|---|
| 1 | `DOCKMIN_BUILDX_BINARY`, when set |
| 2 | The first that exists of `/usr/local/libexec/docker/cli-plugins/docker-buildx`, `/usr/libexec/docker/cli-plugins/docker-buildx`, `/usr/local/lib/docker/cli-plugins/docker-buildx`, `/usr/lib/docker/cli-plugins/docker-buildx` |
| 3 | `docker-buildx` on the `PATH` of the dockmin process |

| Situation | Result |
|---|---|
| A path in the search fails the ownership or mode requirement | It is skipped. Logged as `buildx_binary_untrusted` with the path; the search continues |
| `DOCKMIN_BUILDX_BINARY` is missing or fails the requirements | It is not replaced by a search. Logged as `buildx_binary_unusable` with the path, and `buildx_binary_untrusted` when the cause is ownership or mode |
| No usable binary | dockmin starts. Logged as `startup_check_failed` with `check` `buildx` (not fatal). Every stack operation except a build works. A deploy or redeploy that would build an image is refused (`buildx_unavailable`); one that reuses every built image proceeds |

- `DOCKMIN_BUILDX_BINARY` ([Configuration](Reference-Configuration#docker-compose)) never stops the start, unlike `DOCKMIN_COMPOSE_BINARY`.
- Replacing the binary needs a restart.
- A build runs for at most 30 minutes. The operation's time limit grows by 30 minutes for each image it builds.
- At most 2 builds run at once.

## Data directory

dockmin creates three directories beneath `DOCKMIN_DATA_DIR` (`/data` in the image) at start. The start fails when any of them is a symbolic link.

| Path | Mode | Content |
|---|---|---|
| `stacks/` | `0700` | One `0700` directory per stack, named by 32 random hexadecimal digits, holding `compose.yaml` (`0600`). The working copy of the stack's file; the database holds the authoritative one. Directories with no stack are removed at start |
| `compose-work/` | `0700` | One directory per running Compose invocation and per running image build. Deleted when the invocation or build ends, and emptied at start |
| `tls-work/` | `0700` | A short-lived directory for each Docker connection that loads a client identity. Deleted as soon as the identity is loaded |

- `compose-work/` holds, for a remote environment, the CA, client certificate and decrypted client key (`0600`) while the process runs. A build's directory also holds the extracted build context.
- `tls-work/` holds the client certificate and the key re-encrypted under a random passphrase, in `0600` files.
- All three directories must be on a filesystem the dockmin user can write, and are not shared with other users.
- `stacks/` holds Compose files only. Variable values are never written to disk outside the database.

Other paths:

| Path | Mode | Content |
|---|---|---|
| `dockmin.db`, `dockmin.db-wal`, `dockmin.db-shm` | — | The database and its journal files |
| `dockmin.lock` | `0600` | The instance lock ([Single instance](Reference-Deployment-Startup#single-instance)) |
| `server-tls/` | `0700` | The self-signed certificate and its key ([Self-signed certificate](Administration-Certificate#self-signed-certificate)). Created at start only when the certificate is self-signed |
| `sqlite-tmp/` | `0700` | SQLite temporary files, when `SQLITE_TMPDIR` names it (the image does). Created at start |
| `backup-work/` | `0700` | One directory per archive being produced, holding the snapshot and the finished archive. Removed when the download or upload ends, and deleted whole at every process start |
| `volume-import/` | `0700` | Held volume import uploads, one `0600` file each |
| `stack-import/` | `0700` | Held stack and container import uploads, one `0600` file each |
| `restore/` | `0700` | One directory per restore, named by the restore id |
| `update/` | `0700` | One directory per self-update ([Files](Administration-Instance-Self-Update-Helper#files)) |

- `volume-import/` and `stack-import/` files are named `{32 hexadecimal digits}.tar.gz`, written under a `.partial` name until complete, and created at the first upload. A file is removed when its upload is discarded, expires after 30 minutes, is replaced, or its import ends (for a stack or container import: once a volume or network of the import has been created). The whole directory is deleted at every process start, and a symbolic link at its path is removed.
- `restore/` holds the uploaded or fetched archive (`archive.tar.gz` for a command-line restore), `staging/`, and after a swap `previous/` (the replaced data) and `rejected/` (restored files that did not start). A restore directory is deleted at the restore's end or at start, except one holding `previous/` or `rejected/`, which is kept and logged as `restore_previous_data_present`. The product never deletes `previous/` or `rejected/` ([Restore](Administration-Backups-Restore#paths-and-previous-data)).
- `backup-work/` and `restore/` must be on the same filesystem as `dockmin.db` and `stacks/`. A restore moves data with renames.

## Free space

| Operation | Needs free on the data volume |
|---|---|
| Producing an archive | 2 × (database size + write-ahead log size) + 64 MiB, plus the archive itself |
| Receiving a restore upload, or fetching an archive from a bucket | The archive's size, and at least 256 MiB left at every write |
| Receiving a volume, stack or container import upload | The declared length of the request when it has one, and at least 256 MiB left at the start and at every write. The file is removed when the import ends |
| Restoring from the command line | The archive's size plus 256 MiB for the copy the command makes, then the staging space below |
| Staging a restore | 2 × the total size of the archive's members + 64 MiB |
| A restore that completes | The uploaded archive, the staged copy, and the replaced data kept in `previous/` |

## Subpages

- [Startup](Reference-Deployment-Startup): single instance, startup and shutdown order, startup self-check

## See also

- [Configuration](Reference-Configuration)
- [Certificate](Administration-Certificate)
- [Reverse proxy](Getting-Started-Installation-Reverse-Proxy)
- [Security](Reference-Security)
- [Startup troubleshooting](Troubleshooting-Startup)
