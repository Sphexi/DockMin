Limits on HTTP requests, WebSocket messages, streamed responses, Docker Engine replies and anonymous request rates, with the value of each and what happens at it. Limits that are settings are on [Configuration](Reference-Configuration).

## Request limits

Request limits apply in front of routing, outermost first: security headers, request id, send idle bound, concurrency, restore gate, body size, rate limit. The rate limit runs after the signed-in user is resolved ([Rate limit](#rate-limit)).

### Body size

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| Body cap | 256 KiB | Every HTTP request with a body, whatever the method and content type | A declared `Content-Length` over the cap: `413`, nothing read |
| Body cap, no declared length | 256 KiB | A chunked body, counted as received | The read stops at the first message that passes the cap: `413` |
| Slow body | 15 s without a body message; 30 s for the whole body | Every request under the cap | `408` with `Connection: close`. After the response has started, the same conditions end the request as a client disconnect |
|Restore archive upload|Exempt from the cap; the body is read as a stream|Restore from an archive|Limits: [Backups and restore](Reference-Limits-Administration#backups-and-restore)|
|Build context upload|16 MiB and 64 KiB; 300 s|Stack build context upload|Own caps in place of the body cap and the 30 s deadline|
|Import upload|7 GiB and 64 KiB; 3,600 s|Volume, stack, Swarm stack and container import|Own cap in place of the body cap and deadline. Limits: [Import limits](Reference-Limits-Export-and-Import#import-limits)|
|Compose file|131,072 bytes|Each stack Compose file|Checked by the route, inside the body cap|
|PEM field|65,536 bytes|Each PEM field|Checked by the route, inside the body cap|

### Concurrency

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Requests in flight|`DOCKMIN_MAX_CONCURRENT_REQUESTS`, default 256, 8 to 4096|HTTP requests and WebSocket sessions across both listeners, until finished. A stream counts while it is open|HTTP: `503` with `Retry-After: 1`. WebSocket: the handshake is refused before it is accepted, with close code 1013. Logged as `concurrency_limit_reached` with `limit`, at most once a minute|

- `/api/health` is exempt. `/api/ready` is counted.
- The redirect listener is not counted.

### Send idle bound

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Response body chunk|The client accepts each chunk within 60 s|Every streamed response: downloads, exports, log files, server-sent events. Not WebSocket sends|The application is stopped so the response's cleanup runs, and the connection is closed without completing the response|
|Unacknowledged sent data|120 s (`TCP_USER_TIMEOUT`)|Listening sockets on Linux|The connection is closed|

- At the bound, the cleanup covers the export slot, database session, backup work directory and Docker streams. `response_send_stalled` is logged with `path` (the route template, or `unmatched`) and `bytes_sent`, once per stalled response.

### WebSocket messages and restart wait

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| WebSocket message size | 65,536 bytes | Every WebSocket message | The connection closes with code 1009 |
| Wait for the restarting page | The container's stop timeout (45 s when unset) plus 60 s | The page shown while dockmin restarts | `dockmin did not restart within N seconds.` |

## Engine replies

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|List reply size|32 MiB|Container list, Swarm config list|The list is not shown|
|List reply size|16 MiB|Image, network, volume, Swarm service, task and secret lists|The list is not shown|
|Reply size|4 MiB|Node list; container, image, network, volume, Swarm service and config detail|Not shown|
|Reply size|1 MiB|Swarm, task, node and secret detail; image history|Not shown|
|Reply size|64 KiB|Action reply; API version negotiation; an Engine error body parsed for a message|Not read further|
|Event stream line|256 KiB|One line of the event stream|Not read further|
|Decoded list size|128 MiB, estimated|A list reply|The list is not shown|
|List replies at once|2 per process|Lists read and decoded|—|
|Docker error text|300 characters, one line|Refusals shown to administrators for container create, duplicate and recreate, Swarm service actions, volume create and other refused volume actions|The text is cut to 300 characters|

A list over a limit reads `This host reports more <kind> data than can be listed here (limit N MiB).` No partial list is shown. The Swarm list message ends after `here.` without the limit.

A container detail over its limit reads `This container's configuration is too large to show.` An image configuration or image history over its limit reads `This image's configuration is too large to show.`

Limits on the Engine replies a feature reads for itself are on that feature's limits page: the environment connection test and snapshot refresh on [Environments](Reference-Limits-Environments), the registry connection test on [Images and registries](Reference-Limits-Images-and-Registries#registry-connection-test).

## Rate limit

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Burst|60|Requests and WebSocket handshakes with no session and no valid API token, for each client address|Empty bucket, HTTP: `429` with `Retry-After` in seconds. WebSocket: the handshake is refused (close code 1008)|
|Refill|1 token a second|The same|—|
|Tracked addresses|At most 10,000|Rate limit buckets|The least recently used is dropped|

- Each counted request takes one token from the address's bucket. A webhook call is counted whatever its token.
- Not counted: authenticated requests; static files; `/api/health` and `/api/ready`; a request that matches no route (`404`) or whose body fails to parse (`422`).
- Key: the client address. An IPv6 address is keyed by its `/64`; an IPv4-mapped IPv6 address by its IPv4 address.
- Order: setup gate, sign-in resolution, rate limit, CSRF. A request refused for CSRF has been counted.

The limit refuses requests only where client addresses are per-client:

|Deployment|Refuses|
|---|---|
|`DOCKMIN_TRUSTED_PROXIES` set|Yes, on both listeners|
|No trusted proxies, request on dockmin's own HTTPS listener|Yes|
|No trusted proxies, request on the plain listener serving the application (`DOCKMIN_HTTP_MODE=serve`, or no TLS)|No|
|Redirect listener|Not applicable: it serves no application|

- Where it does not refuse, the bucket is still counted. An empty bucket is logged as `rate_limit_exceeded` with `enforced: false`, at most once a minute.
- At start, `rate_limit_not_enforced` with `listener: "http"` is logged when the plain listener serves the application and no proxy is trusted.
- Where every client reaches the HTTPS listener from one address, such as Docker's userland proxy or rootless Docker, all anonymous clients share one bucket and an empty bucket refuses all of them. No setting turns the limit off on the HTTPS listener.

## Access platform tokens

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Key fetch|`https` only, 5 seconds, 64 KiB, 20 keys, no redirects|Fetching the key set|—|
|Verified tokens remembered|At most 1,000, each for at most 5 minutes|Access platform tokens|—|
|Clock skew|30 seconds on `exp` and `nbf`; `iat` at most 30 seconds in the future|Access platform tokens|The token is treated as absent|

## Outbound addresses

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Host name resolution for Compose's Docker host|5 seconds|A TCP environment, before Compose starts|The operation fails before Compose starts|
|Logged refused address|Cut to 64 characters|The log line for a refused outbound address|The address is cut|

## See also

- [Limits](Reference-Limits)
- [Configuration](Reference-Configuration)
- [Deployment](Reference-Deployment)
- [Security](Reference-Security)
