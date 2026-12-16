Requirements for running dockmin behind a reverse proxy, a `docker run` example, and an nginx example for Compose. The proxy ends TLS and reaches dockmin's plain listener.

## Trusted proxy and headers

dockmin reads the client address and the request scheme from `X-Forwarded-For` and `X-Forwarded-Proto`, but only when the connection comes from an address listed in `DOCKMIN_TRUSTED_PROXIES`. The launcher passes the same list to uvicorn as `forwarded_allow_ips`. When the variable is empty the launcher turns uvicorn's proxy header handling off: both headers are ignored from every peer, loopback included.

| Setting | Value |
|---|---|
| `DOCKMIN_TRUSTED_PROXIES` | IP addresses or networks, such as `172.18.0.2` or `10.0.0.0/8`. `*` trusts every peer and is safe only when nothing but the proxy can reach the port. A single address is a `/32` (or `/128`). Format: [Configuration](Reference-Configuration#listeners-and-network) |

| Proxy behaviour | Requirement |
|---|---|
| Client address | Send `X-Forwarded-For` with the client's address |
| Scheme | Send `X-Forwarded-Proto: https`. dockmin then treats the request as HTTPS and sends `Strict-Transport-Security` |
| `Host` | Send one `Host` with a host and an optional port; anything else answers `400` ([`Host` header](Reference-Deployment#host-header)). Preserve the public host, or list the public origin in `DOCKMIN_TRUSTED_ORIGINS` ([Streams and terminals](#streams-and-terminals)) |
| Request bodies | Allow at least 256 KiB. Larger bodies are for the uploads in [Request and upload limits](#request-and-upload-limits) only |
| Security headers | dockmin sends its own ([Security headers](Reference-Deployment#security-headers)). A header the proxy adds is sent in addition |
| TLS and renewal | The proxy's |
| Proxy on the same host | List `127.0.0.1` and `::1` in `DOCKMIN_TRUSTED_PROXIES` |
| Self-signed certificate | Set `DOCKMIN_TLS_SELF_SIGNED=false`. With the default, the plain listener answers every request with a redirect to the HTTPS port, and the proxy receives the redirect. The shipped `compose.yaml` sets it |
| Proxy connecting to port 8443 | The proxy sets HSTS itself ([Security headers](Reference-Deployment#security-headers)) |
| Container started with `docker run` | Add `-e DOCKMIN_TLS_SELF_SIGNED=false`, and publish `DOCKMIN_PORT` (`8000`) to the proxy in place of `8443` ([Example configuration](#example-configuration)) |

If the proxy is not listed, every client appears to come from the proxy's address. dockmin then:

- counts failed sign-ins per address and records the address in the activity log, but does not refuse a sign-in because of an address's count. Lockout by username applies in every case;
- counts anonymous requests per address, but does not refuse any ([Rate limit](Reference-Limits-Requests-and-Engine-Replies#rate-limit)).

This holds on both listeners, so also for a proxy that connects to port 8443. Per-address lockout and the rate limit turn on when `DOCKMIN_TRUSTED_PROXIES` is set. `DOCKMIN_DIRECT_CLIENTS=true` turns them on as well; do not set it behind a proxy that is not listed, where one client's failures would lock out every client.

Docker's published ports can also hide the client address. A container reached through a published port may see the Docker gateway as the peer; list that address as well, or run the proxy on the same Docker network and list the proxy.

## Example configuration

### docker run

A proxy that reaches dockmin's plain listener needs the self-signed certificate turned off. dockmin then serves the plain listener on `DOCKMIN_PORT` (default `8000`) and no HTTPS, so publish that port to the proxy only. Requirements and settings: [Trusted proxy and headers](#trusted-proxy-and-headers).

1. Stop and remove the container.

```bash
docker stop --time 45 dockmin
docker rm dockmin
```

2. Start it with the self-signed certificate off. `<proxy-facing-address>` is the host address the proxy connects to, such as `127.0.0.1` for a proxy on the same host. `<proxy-address>` is the address the proxy connects from, as dockmin sees it. A connection through a published Docker port can show the Docker gateway as the peer.

```bash
docker run -d --name dockmin --restart unless-stopped \
  -p <proxy-facing-address>:8000:8000 \
  --group-add "$(stat -c %g /var/run/docker.sock)" \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v dockmin-data:/data \
  -v dockmin-key:/key \
  -e DOCKMIN_TLS_SELF_SIGNED=false \
  -e DOCKMIN_TRUSTED_PROXIES=<proxy-address> \
  ghcr.io/sphexi/dockmin:latest
```

3. Point the proxy at `http://<proxy-facing-address>:8000`. It must send `X-Forwarded-For` and `X-Forwarded-Proto: https`, preserve `Host`, pass WebSocket upgrades and not buffer streams ([Trusted proxy and headers](#trusted-proxy-and-headers), [Streams and terminals](#streams-and-terminals)).
4. Open the proxy's public address.

Success: the sign-in page, or `Set up dockmin` before the first administrator exists. `Administration > Certificate` shows `TLS is not configured`. Failure: the proxy receives a redirect to port 8443, because the container still serves the self-signed certificate. Check `DOCKMIN_TLS_SELF_SIGNED=false` ([Proxy receives a redirect](Troubleshooting-Startup#proxy-receives-a-redirect)).

### Compose with nginx

nginx terminates TLS and forwards to dockmin on a private network. dockmin publishes no port.

| Item | Value |
|---|---|
| Override file | `examples/reverse-proxy/nginx/compose.yaml` |
| dockmin | Publishes no port. `DOCKMIN_TRUSTED_PROXIES` is `${DOCKMIN_PROXY_ADDRESS}/32`, default `172.29.250.2/32`. `DOCKMIN_TLS_SELF_SIGNED` stays `false`, as in `compose.yaml` |
| Certificate | `secrets/proxy_fullchain.pem`. Another path: `DOCKMIN_PROXY_TLS_CERT_SOURCE` |
| Key | `secrets/proxy_privkey.pem`. Another path: `DOCKMIN_PROXY_TLS_KEY_SOURCE` |
| Reader | uid 101, the nginx user |
| Published port | 443 on nginx, to nginx's port 8443. Port 80 is not published |
| Network | Subnet `${DOCKMIN_PROXY_SUBNET:-172.29.250.0/24}`, automatic assignment limited to `${DOCKMIN_PROXY_IP_RANGE:-172.29.250.128/25}`. `DOCKMIN_PROXY_ADDRESS` (default `172.29.250.2`) must lie inside the subnet and outside the range |
| nginx image | `nginx:1.31.8-alpine`, pinned by digest, run as `101:101` with the image's entrypoint. Pulled on the first start |
| nginx address | The fixed `${DOCKMIN_PROXY_ADDRESS:-172.29.250.2}` on the network |
| Upstream | `server dockmin:${DOCKMIN_PORT:-8000};`, rendered by the image's template mechanism from `dockmin-upstream.conf.template` (read-only bind) to `/tmp/dockmin-upstream.conf` with `NGINX_ENVSUBST_OUTPUT_DIR=/tmp` |
| Start order | After dockmin is healthy |
| Hardening | Read-only root filesystem, `tmpfs` `/tmp`, all capabilities dropped, `no-new-privileges`, limits of 1 CPU, 256 MiB and 128 processes |

| `nginx.conf` | Value |
|---|---|
| Listener | `8443 ssl`, TLS 1.2 and 1.3 |
| Request headers to dockmin | `Host $http_host`, `X-Forwarded-For $remote_addr`, `X-Forwarded-Proto $scheme`, `Upgrade` and `Connection` for WebSocket |
| Body size | `client_max_body_size 1m` |
| Terminal WebSocket | `proxy_buffering off`, 3600 s read and send timeouts |
| Streams, log downloads, `/activity/-/export`, `/backups/download` | `proxy_buffering off`, 3600 s read timeout |
| `/restore/archive` | `client_max_body_size 7g`, `client_body_timeout 600s`, `proxy_request_buffering off`, 3600 s read and send timeouts |
| Stack context uploads | `client_max_body_size 17m`, `client_body_timeout 300s`, `proxy_request_buffering off` |
| Access log | Method and path without the query string |
| Temporary paths | Under `/tmp` |

The override uses the `!reset` YAML tag of Compose files and is tested with Compose v2.33.0 and v5.5.1. A proxy other than nginx must meet the requirements in [Trusted proxy and headers](#trusted-proxy-and-headers), [Streams and terminals](#streams-and-terminals), [Webhook calls](#webhook-calls) and [Request and upload limits](#request-and-upload-limits).

1. For a trial, create a self-signed certificate. Browsers warn about it. For production, place the certificate and key from a certificate authority at the two paths.

```bash
openssl req -x509 -newkey rsa:2048 -nodes -days 30 \
  -keyout secrets/proxy_privkey.pem -out secrets/proxy_fullchain.pem \
  -subj "/CN=<host-name>" -addext "subjectAltName=DNS:<host-name>"
```

2. Check whether a host account uses uid 101. A line names an account that can read the files.

```bash
getent passwd 101
```

3. Make both files readable by uid 101, and set the cookies back to `Secure`.

```bash
chown 101:101 secrets/proxy_fullchain.pem secrets/proxy_privkey.pem
chmod 0400 secrets/proxy_fullchain.pem secrets/proxy_privkey.pem
sed -i 's/^DOCKMIN_COOKIE_SECURE=.*/DOCKMIN_COOKIE_SECURE=true/' .env
```

4. Start with the override file.

```bash
docker compose -f compose.yaml -f examples/reverse-proxy/nginx/compose.yaml up -d
docker compose -f compose.yaml -f examples/reverse-proxy/nginx/compose.yaml ps
```

Success: both services run and dockmin reports `(healthy)`. nginx starts after dockmin is healthy.

5. Read the one-time setup value with the same `-f` options, then open `https://<host-name>/`.

```bash
docker compose -f compose.yaml -f examples/reverse-proxy/nginx/compose.yaml logs dockmin | grep "First-run setup"
```

Success: the page `Set up dockmin`. Failures:

| Symptom | Check |
|---|---|
| nginx answers bad gateway (502) | dockmin is not running or not healthy ([Self-check failures](Troubleshooting-Startup#self-check-failures)) |
| nginx exits at start | Read its log with `docker compose -f compose.yaml -f examples/reverse-proxy/nginx/compose.yaml logs nginx`. A certificate or key that uid 101 cannot read is a cause |
| The browser is redirected to port 8443 | `DOCKMIN_TLS_SELF_SIGNED` is not `false` ([Proxy receives a redirect](Troubleshooting-Startup#proxy-receives-a-redirect)) |

Pass the same `-f` options to every later Compose command for this deployment.

## Streams and terminals

| Path | Requirement |
|---|---|
| `/environments/*/containers/*/terminal/ws` | Pass WebSocket upgrades: HTTP/1.1 to dockmin, with the `Upgrade` and `Connection` headers forwarded |
| Server-sent event paths, listed below | Do not buffer the response. dockmin sends `X-Accel-Buffering: no`; a proxy that ignores it needs response buffering turned off for these paths |

Server-sent event paths:

```text
/environments/*/containers/*/stats/stream
/environments/*/containers/*/logs/stream
/environments/*/images/jobs/*/events
/environments/*/stacks/*/logs/stream
/environments/*/stacks/-/jobs/*/events
/environments/*/swarm/services/*/logs/stream
/environments/*/swarm/stacks/*/logs/stream
/environments/*/swarm/stacks/-/jobs/*/events
```

- The WebSocket handshake is refused unless its `Origin` header names the host in the request's `Host` header, or is listed in `DOCKMIN_TRUSTED_ORIGINS`. A handshake with no `Origin` header is refused. A proxy that rewrites `Host` must either preserve the original or list the public origin.
- Each `DOCKMIN_TRUSTED_ORIGINS` entry is an origin such as `https://dockmin.example.com`, without a path, query or user name ([Configuration](Reference-Configuration#listeners-and-network)).
- A terminal, a stream or a download counts toward `DOCKMIN_MAX_CONCURRENT_REQUESTS` for as long as it is open.
- The activity download is read in pages of 500 events and streamed; the file is not built in memory. At most 2 activity downloads run at once in a process, CSV and NDJSON together; a third is refused with `Retry-After: 5`.

Terminal limits and timeouts: [Containers](Usage-Containers).

## Webhook calls

A webhook call is `POST /api/v1/hooks/<webhook-token>`, or `POST /api/v1/hooks` with `Authorization: Bearer <webhook-token>` ([Webhook calls](Reference-JSON-API#webhook-calls)).

| Requirement | Detail |
|---|---|
| Scheme | Forward `X-Forwarded-Proto: https` from a proxy listed in `DOCKMIN_TRUSTED_PROXIES`. With a certificate on dockmin, a call over plain HTTP is refused unless the proxy is trusted and sets the header. A proxy that connects over HTTPS needs nothing more |
| Client address | Forward `X-Forwarded-For` from a listed proxy. Otherwise the address recorded as `caller_address` is the proxy's, and the per-address limit does not refuse ([Rate limit](Reference-Limits-Requests-and-Engine-Replies#rate-limit)) |
| Query string | Do not add one |
| `Authorization` | Pass it unchanged. The header form carries the token in it |
| Path | Pass `/api/v1/hooks` and `/api/v1/hooks/<webhook-token>` unchanged |
| Access log | The request path of the path form holds the token. Leave the path of `/api/v1/hooks/` out of the proxy's access log, or have senders use the header form. The access log of `examples/reverse-proxy/nginx` records the path |
| Body size | A call carries no body. The proxy limit of 256 KiB or more applies as for any request; a body over 256 KiB is refused |

- The client address recorded for a call is the address dockmin sees as the peer, up to 64 characters. The per-address limit is a bucket of 60 calls, refilled one a second, and refuses only when `DOCKMIN_TRUSTED_PROXIES` is set or `DOCKMIN_DIRECT_CLIENTS` is `true`.
- A proxy that terminates TLS and reaches dockmin on the plain listener with `DOCKMIN_TLS_SELF_SIGNED=false` has no certificate on dockmin, so the scheme check does not apply ([Automation](Operations-Automation)).
- In any dockmin log line, including the access log, the secret part of a webhook token is replaced with `[REDACTED]`.

## Request and upload limits

nginx refuses a body over `client_max_body_size`, which defaults to 1 MiB. Set the directive for these uploads, and turn request buffering off so the body is not spooled to a small disk (`proxy_request_buffering off;`).

| Upload | Body to allow | nginx |
|---|---|---|
| Restore archive (`/restore/archive`) | As large as the archive, up to 7 GiB | `client_max_body_size 7g;` |
| Volume import | At least 7 GiB and 64 KiB | `client_max_body_size 8g;` |
| Stack and container imports | At least 7 GiB and 64 KiB | `client_max_body_size 8g;` |
| Build context upload | At least 16 MiB and 64 KiB | `client_max_body_size 17m;` |

| Upload | dockmin refuses or ends it |
|---|---|
| Restore archive | No body cap other than 7 GiB. Ends when no data arrives for 120 s |
| Volume import, stack and container imports | A body over 7 GiB and 64 KiB is refused. Ends when no data arrives for 15 s or the body takes more than 3,600 s |
| Build context upload | A body over 16 MiB and 64 KiB is refused. Ends when no data arrives for 15 s or the body takes more than 300 s |

| Download or request | Requirement |
|---|---|
| `/backups/download` | The first byte is sent after the archive is produced. A response timeout shorter than the production time ends the request. The response is a stream: do not buffer it. A client that stops reading for 60 s is disconnected |

- During a restore's swap dockmin answers only the progress page, `/static/` and `/api/health` ([The offline gate](Administration-Backups-Restore#the-offline-gate)). A health check that uses another path fails for the duration of the swap.
- A gate in phase `failed` refuses `/api/health` as well.

## See also

- [Installation](Getting-Started-Installation)
- [Compose installation](Getting-Started-Installation-Compose)
- [Deployment](Reference-Deployment)
- [Certificate](Administration-Certificate)
- [Webhooks](Operations-Webhooks)
- [Backups](Administration-Backups)
