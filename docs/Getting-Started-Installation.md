Installation paths for dockmin. Requirements: [Prerequisites](Getting-Started-Prerequisites). The commands below keep the volumes `dockmin-data` and `dockmin-key` of the [Quick start](Getting-Started-Quick-Start).

## Install with docker run

| Path | Use | Section |
|---|---|---|
| `docker run` | The default install, with a generated key and certificate | [Quick start](Getting-Started-Quick-Start) |
| `docker run` with a supplied certificate | Browsers that trust the issuer do not warn | [Own certificate](#own-certificate) |
| `docker run` behind a proxy | TLS ends at a reverse proxy | [Reverse proxy](Getting-Started-Installation-Reverse-Proxy) |
| `docker run` with container hardening | Read-only root filesystem, dropped capabilities, resource limits | [Hardened installation](#hardened-installation) |
| Docker Compose | The key as a Docker secret, plain HTTP on loopback, or the HTTPS and proxy examples | [Compose](Getting-Started-Installation-Compose) |
| Image built from source | No access to `ghcr.io` | [Build from source](https://github.com/Sphexi/DockMin/blob/main/CONTRIBUTING.md#build-from-source) |

To run a built image with `docker run`, use the [Quick start](Getting-Started-Quick-Start#start-dockmin) command with `dockmin:local` as its last argument. The same substitution applies to every other `docker run` command on these pages.

## Own certificate

A supplied certificate replaces the generated one. Browsers that trust its issuer do not warn, and dockmin sends HSTS ([HTTPS](Administration-Certificate#https)). The generated key volume is still used.

| Item | Value |
|---|---|
| Certificate | PEM, leaf first, then the chain |
| Key | Unencrypted PEM |
| Reader | uid 10001, which also needs search permission on the directory |
| Names | The certificate's subject alternative names must list the host name browsers use |
| Ignored | `DOCKMIN_TLS_SELF_SIGNED`. No `server-tls` directory is created |
| Variables | `DOCKMIN_TLS_CERT_FILE` and `DOCKMIN_TLS_KEY_FILE`, set together ([Configuration](Reference-Configuration#listeners-and-network)) |

Replace a running instance in this order. Both volumes are kept.

1. Put both files in one host directory and make them readable by uid 10001.

```bash
sudo chown 10001:10001 <certificate-directory>/<certificate-file> <certificate-directory>/<key-file>
sudo chmod 0400 <certificate-directory>/<certificate-file> <certificate-directory>/<key-file>
```

2. Stop and remove the container.

```bash
docker stop --time 45 dockmin
docker rm dockmin
```

3. Start it with the files mounted.

```bash
docker run -d --name dockmin --restart unless-stopped \
  -p 8443:8443 \
  --group-add "$(stat -c %g /var/run/docker.sock)" \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v dockmin-data:/data \
  -v dockmin-key:/key \
  -v <certificate-directory>:/certs:ro \
  -e DOCKMIN_TLS_CERT_FILE=/certs/<certificate-file> \
  -e DOCKMIN_TLS_KEY_FILE=/certs/<key-file> \
  ghcr.io/sphexi/dockmin:latest
```

4. Wait for `healthy`, then open `https://<host-name>:8443/`. `<host-name>` is a name the certificate lists.

```bash
docker ps --filter name=dockmin
```

Success: the status is `(healthy)`, the log has no `tls_certificate_self_signed` line, and `Administration > Certificate` shows the source `Supplied file` ([Certificate](Administration-Certificate)). Failure: a `startup_check_failed` line with `check` `tls_material` means the files are unreadable by uid 10001 or are not a PEM certificate and its key ([TLS material](Troubleshooting-Startup#tls-material)).

A replaced certificate is served after a restart.

```bash
docker restart dockmin
```

## Hardened installation

The quick-start command with the hardening that `compose.yaml` applies.

```bash
docker run -d --name dockmin --restart unless-stopped \
  -p 8443:8443 \
  --group-add "$(stat -c %g /var/run/docker.sock)" \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v dockmin-data:/data \
  -v dockmin-key:/key \
  --read-only \
  --tmpfs /tmp:size=64m,mode=1777,noexec,nosuid,nodev \
  --cap-drop ALL \
  --security-opt no-new-privileges:true \
  --memory 1g \
  --cpus 2 \
  --pids-limit 512 \
  --stop-timeout 150 \
  --log-opt max-size=10m \
  --log-opt max-file=5 \
  ghcr.io/sphexi/dockmin:latest
```

| Added flag | Effect |
|---|---|
| `--read-only` | Root filesystem read-only. `/data`, `/key` and `/tmp` stay writable. Without a mounted data or key volume the container refuses to start |
| `--tmpfs /tmp:…` | A 64 MB `/tmp` that does not allow executables, set-user-id files or devices |
| `--cap-drop ALL` | No Linux capabilities |
| `--security-opt no-new-privileges:true` | A process cannot gain privileges through `exec` |
| `--memory 1g`, `--cpus 2`, `--pids-limit 512` | Resource limits |
| `--stop-timeout 150` | Seconds Docker waits for the shutdown sequence before killing the container ([Time allowed for a stop](Reference-Deployment-Startup#time-allowed-for-a-stop)) |
| `--log-opt max-size=10m`, `--log-opt max-file=5` | Five log files of 10 MB each |

Success: `docker ps --filter name=dockmin` reports `(healthy)`. Failure: a `startup_check_failed` line in `docker logs dockmin` ([Self-check failures](Troubleshooting-Startup#self-check-failures)).

The Docker API grants effective root on the host to anything that can reach it. These flags limit what a compromised dockmin process can do to the container, not what the socket grants.

## Subpages

- [Compose](Getting-Started-Installation-Compose): the key as a Docker secret, plain HTTP on loopback, direct HTTPS example
- [Reverse proxy](Getting-Started-Installation-Reverse-Proxy): TLS ended at a proxy, with a `docker run` and an nginx Compose example
- [Upgrading and removing](Getting-Started-Upgrading-and-Removing): both installation types

## See also

- [Prerequisites](Getting-Started-Prerequisites)
- [Quick start](Getting-Started-Quick-Start)
- [Certificate](Administration-Certificate)
- [Deployment](Reference-Deployment)
- [Configuration](Reference-Configuration)
