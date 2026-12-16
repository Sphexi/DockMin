Limits on HTTP requests, WebSocket messages, streamed responses, Docker Engine replies and anonymous request rates, with the value of each and what happens at it. Limits that are settings are on [Configuration](Reference-Configuration).

## Request limits

Request limits apply in front of routing, outermost first: security headers, request id, send idle bound, [`Host` header](Reference-Deployment#host-header), concurrency, restore gate, rate limit, body size. The rate limit of a request that carries a session cookie or an API token runs after the user is resolved ([Rate limit](#rate-limit)).

### Body size

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| Body cap | 256 KiB | Every HTTP request with a body, whatever the method and content type | A declared `Content-Length` over the cap: `413`, nothing read |
| Body cap, no declared length | 256 KiB | A chunked body, counted as received | The read stops at the first message that passes the cap: `413` |
| Slow body | 15 s without a body message; 30 s for the whole body | Every request under the cap | `408` with `Connection: close`. After the response has started, the same conditions end the request as a client disconnect |
| Slow body, no credential | 5 s without a body message; 10 s for the whole body | A request with no session cookie and no bearer token under `/api`, on every route, uploads included | As above |
|Restore archive upload|Exempt from the cap; the body is read as a stream|Restore from an archive|Limits: [Backups and restore](Reference-Limits-Administration#backups-and-restore)|
|Build context upload|16 MiB and 64 KiB; 300 s|Stack build context upload|Own caps in place of the body cap and the 30 s deadline|
|Import upload|7 GiB and 64 KiB; 3,600 s|Volume, stack, Swarm stack and container import|Own cap in place of the body cap and deadline. Limits: [Import limits](Reference-Limits-Export-and-Import#import-limits)|
|Compose file|131,072 bytes|Each stack Compose file|Checked by the route, inside the body cap|
|PEM field|65,536 bytes|Each PEM field|Checked by the route, inside the body cap|

### Concurrency

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Requests in flight|`DOCKMIN_MAX_CONCURRENT_REQUESTS`, default 256, 8 to 4096|HTTP requests and WebSocket sessions across both listeners, until finished. A stream counts while it is open|HTTP: `503` with `Retry-After: 1`. WebSocket: the handshake is refused before it is accepted, with close code 1013. Logged as `concurrency_limit_reached` with `limit`, at most once a minute|
|Requests not shown to be signed in|Three quarters of the limit: the limit less a quarter of it, rounded down. 192 of 256|Every request, until its user is resolved|As above, unless the request carries a valid session cookie or API token and the limit itself is not reached|
|Requests not shown to be signed in, from one address|An eighth of those places, at least 8. 24 of 192. An IPv6 address counts by its `/64`|Only where [per-address limits](#rate-limit) are enforced|As the row above|
|Check of the cookie or token for a remaining place|2 s, the wait for it included|A request that finds no other place|As the first row|
|Request headers|10 s from the opening of the connection, or from the first byte of a later request|Every listener|The connection is closed without an answer|

- The remaining quarter serves signed-in requests only. A session cookie or token that is expired, revoked, unknown or of a disabled user does not count as signed in.
- A request leaves the three quarters once its user is resolved, so a signed-in user's terminals and streams do not use them up.
- `/api/health` is exempt. `/api/ready` and static files are counted.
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
|List reads at once|2 per environment|Lists, from the request until decoded|Further lists of that environment wait|
|List decodes at once|2 per process|Lists already read|Further lists wait|
|Connection attempts at once|1 per environment|Pages and automations that need a connection|All of them share the attempt and its result|
|Failed connection remembered|5 s|An unreachable host. Not the connection test; a test that succeeds clears it|The same failure is shown without a new attempt|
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
- Not counted: authenticated requests; static files and the icon; `/api/health` and `/api/ready`; a request refused by the concurrency limit or the offline gate.
- Key: the client address. An IPv6 address is keyed by its `/64`; an IPv4-mapped IPv6 address by its IPv4 address.
- A request with no session cookie and no bearer token is counted before its body is read and before routing, so one that matches no route (`404`) or fails to parse (`422`) is counted.
- A request whose cookie or token resolves to no user is counted once, after the body is read and before the CSRF check. One that matches no route or fails to parse is not counted.
- A header of an access platform on a `GET` or `HEAD` of a page is treated as a cookie is.

The limit, and the sign-in lock by address, refuse only where a setting says that an address is one client:

|Deployment|Refuses|
|---|---|
|`DOCKMIN_TRUSTED_PROXIES` set|Yes, on both listeners|
|`DOCKMIN_DIRECT_CLIENTS` is `true`|Yes, on both listeners|
|Neither|No, on either listener|
|Redirect listener|Not applicable: it serves no application|

- Where it does not refuse, the bucket is still counted. An empty bucket is logged as `rate_limit_exceeded` with `enforced: false`, at most once a minute.
- At start, `rate_limit_not_enforced` is logged when neither is set. `listener` names the listener that serves the application: `http`, `https` or `both`.
- With `DOCKMIN_DIRECT_CLIENTS` `true` where every client reaches dockmin from one address, such as an unlisted proxy, Docker's userland proxy or rootless Docker, all anonymous clients share one bucket and one sign-in lock.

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
