The JSON API is the set of routes under `/api`. Clients authenticate with a bearer token. Routes, parameters, fields and status codes are in the published schema; this page holds the rules every route shares.

## Schema files

[`schemas/openapi.json`](https://github.com/Sphexi/DockMin/blob/main/schemas/openapi.json) describes every route: method, path, role, parameters, request and response fields, and status codes.

| Contents of the schema | Where it is not repeated |
|---|---|
| Routes, parameters, request bodies, response fields, status codes per route | This wiki |
| Authentication schemes: the API token and the webhook token | [Authentication](#authentication) states the rules around them |

- The schema is generated from the code.
- The interactive documentation routes of the web framework and its schema route answer `404` on a running instance. Use the file.
- The record formats of exports and logs have their own schema files ([Log format](Reference-Log-Format), [Archive formats](Reference-Archive-Formats)).

## Authentication

Send `Authorization: Bearer <api-token>` on every request.

```bash
curl -H "Authorization: Bearer <api-token>" "http://127.0.0.1:8000/api/v1/environments?limit=5"
```

The address and port are those the deployment publishes ([Deployment](Reference-Deployment)). With the shipped `compose.yaml` the plain listener is published on `127.0.0.1:8000`.

| Role | Credential | What the token's user sees and changes |
|---|---|---|
| None | No credential | The unauthenticated routes only |
| Any user | A valid API token | Decided by the environment gate and resource controls ([Access control](Usage-Access-Control)) |
| Administrator | A valid API token of an administrator | Another role answers `403` |
| Webhook token | The webhook's own token, in the path or as the bearer credential | An API token is not accepted ([Webhook calls](#webhook-calls)) |

| Situation | Result |
|---|---|
| Sign-in cookie alone | `401` with `WWW-Authenticate: Bearer` on every `/api/v1` route except webhook calls |
| Header present, token empty or wrong | `401`; `404` on webhook calls. The request is authenticated by the token alone: cookies are not consulted |
| Bearer request | CSRF protection does not apply: a bearer request carries no cookie |
| `Authorization` header with another scheme | Not a bearer request. Treated as a request with no token |
| `Authorization` header outside `/api` | Ignored |
| Access platform token | The `/api` routes never read the access platform's header. A JWT sent as `Authorization: Bearer` is an invalid token and answers `401`. API tokens work as without the access platform feature ([Teams and users](Usage-Teams-and-Users)) |
| WebSocket | A token cannot open one |

Rules are readable and controllable by their owner: the token's user for a rule they own, an administrator for every rule. A rule of another user answers `404` for a standard user.

## Tokens

An API token is created by the signed-in user, for themselves, at `/account/tokens`. The value is shown once ([Teams and users](Usage-Teams-and-Users#api-tokens)).

| Item | Rule |
|---|---|
| Acts as | The token's user, with that user's role and access |
| Checked | On every request, from the database |
| Takes effect on the next request | A revocation, an expiry, a disabled account and a changed role |
| Revoked by | The user or an administrator revoking it; a password change or reset; ending all of a user's sessions |
| Scope | The `/api` routes only. A token opens no page and no WebSocket |
| Created through the API | Never. Tokens are created only in the browser |

## Request id

| Item | Rule |
|---|---|
| Response header | `X-Request-Id` on every HTTP response |
| Request header | An `X-Request-Id` of 1 to 64 letters, digits, `.`, `_` or `-` is reused. Any other value is replaced by a generated 32-digit hexadecimal id |
| WebSocket upgrade | The response to a WebSocket upgrade does not carry the header |
| Uniqueness | A client or a proxy chooses the header, so two requests can carry the same id. The id is a correlation aid, not a unique or authenticated value |
| Where it appears | The `request_id` of the log lines and activity events of the request ([Activity](Administration-Activity#request-id)) |
| Filter | `GET /api/v1/activity?request_id=<id>` returns the events recorded with that id, by exact match. An id outside the grammar above answers `422` with a field error |

## Pagination

Every list route takes `limit` and `cursor` and answers `{"items": [...], "next_cursor": string or null}`.

| Parameter | Rule |
|---|---|
| `limit` | 1 to 500. Default 25 |
| `cursor` | The `next_cursor` of the previous page. At most 512 characters. An invalid value answers `400` |

- `next_cursor` is `null` on the last page.
- A cursor is opaque. Do not construct one.
- List routes take no `sort` parameter. Each list has a fixed order, stated in the schema.
- A list can carry further parameters and extra response keys; the schema lists them per route. The container list also returns `total`, the number of matches.
- Activity has no item route: events are read through the list.

## Errors

An error under `/api` is JSON, whatever its cause.

```json
{"error": {"status": 422, "message": "Unprocessable Entity", "fields": [{"loc": ["query", "limit"], "msg": "Input should be less than or equal to 500"}]}}
```

| Key | Content |
|---|---|
| `error.status` | The HTTP status |
| `error.message` | The status phrase, or the product's text for a domain failure |
| `error.fields` | On `400` and `422` for a parameter or body: a list of `{loc, msg}`. The submitted value is never echoed |
| `error.reason`, `error.holder` | On some domain failures: a machine-readable reason, and the holder of a busy lock |
| `error.candidates`, `error.blockers`, `error.objects` | On some container and stack failures: the credential sets to choose between, the reasons a container cannot be recreated, the objects already present |
| `error.exit_code`, `error.events`, `error.progress`, `error.stderr`, `error.installed`, `error.required`, `error.stack_created`, `error.stack` | On stack operation failures |

| Status | Cause |
|---|---|
| 400 | Invalid cursor or parameter value, or a stack the checks refuse |
| 401 | Missing or invalid token. Carries `WWW-Authenticate: Bearer` |
| 403 | The role or access level is not enough |
| 404 | The object does not exist, or the token's user may not see it. The two are indistinguishable |
| 409 | Conflict, or the object is busy. A domain conflict carries `error.reason` |
| 413 | A request body over 256 KiB |
| 422 | A parameter or field outside its bounds |
| 429 | An address's anonymous bucket is empty, a webhook's call limit is reached, or the stack operation limit is reached. `Retry-After` gives the seconds where it applies |
| 502, 503 | The Docker host rejected or could not answer the request; the instance is offline for a restore; the concurrency limit is reached, with `Retry-After: 1` |

- While an offline gate is engaged for a restore or a re-encryption of stored secrets, a request under `/api` that changes something receives `{"error": {"status": 503, "message": "…"}}`.
- During a restore swap only `GET` and `HEAD` of `/api/health` are admitted. With a failed restore gate `/api/health` answers `503` as well.
- The status codes, reasons and extra keys of each route are in [`schemas/openapi.json`](https://github.com/Sphexi/DockMin/blob/main/schemas/openapi.json). Limits behind `413` and `429`: [Limits](Reference-Limits-Requests-and-Engine-Replies#request-limits).

## Unauthenticated routes

| Route | Answer |
|---|---|
| `GET /api/health` | `200` `{"status": "ok"}` while the process serves requests |
| `GET /api/ready` | `200` `{"status": "ready", "checks": {"data_dir": "up", "database": "up"}}`. `503` `{"status": "not_ready", ...}` when a check is `down` |
| `GET /api/settings/public` | `200` `{"authentication_methods": ["internal"], "instance_name": string}`. While access platform sign-in is on, `authentication_methods` is `["internal", "jwt"]` |

- `/api/health` and `/api/ready` answer before the first administrator exists and are not rate-limited. `/api/ready` counts toward the concurrency limit; `/api/health` does not ([Limits](Reference-Limits-Requests-and-Engine-Replies#request-limits)).
- Before the first administrator exists, every other API path is refused with `503`. The health and readiness routes and the favicon are exempt.
- `checks` holds `data_dir`, and `database` once the database has opened at start. A check that raises is reported `down` and logged as `readiness_check_failed` with `check` ([Log format](Reference-Log-Format#application-log-lines)).
- `/api/settings/public` carries those two fields and no others. `instance_name` is `DOCKMIN_INSTANCE_NAME` ([Configuration](Reference-Configuration#accounts-and-sessions)). The route is rate-limited per address when the limit is enforced.

## Not exposed

| Not exposed | Detail |
|---|---|
| The Docker Engine API | No route proxies it. The browser and API clients never reach a Docker host directly |
| Mutations other than those listed | Containers: `start`, `stop`, `restart`, `recreate`. Stacks: create, `redeploy`, `start`, `stop`, `restart`, and put and delete of one companion file. Rules: `pause`, `resume`, `disable`, `run`. Everything else is read-only |
| Container `kill`, `pause`, `unpause`, `remove`, create, duplicate, logs, terminals, attach | Web pages only |
| Stack check, save, remove, forget, adopt, read from host, build contexts | Web pages only |
| Swarm stacks | No JSON routes. A Swarm stack answers `404` on the stack routes. Every Swarm stack operation is in the web interface only |
| Images, networks, volumes, Swarm services, tasks, nodes, configs and secrets | No JSON route. Changing the credential set of an image binding without a pull is a web page |
| Registries, object storage targets, backups, restore | No JSON route. The `Authorization` header is read only under `/api`, so a request to these pages with a token carries no credential and is redirected to the sign-in page |
| Users, teams, groups, tags, grants, access controls, API tokens | No JSON route |
| Automation rule create, update, delete and enable; release of a held container; rotation and revocation of a webhook URL | Web pages only |
| Jobs | Read-only, administrators only |
| Terminals, log streams, stats streams, progress streams | Browser only: WebSocket and server-sent events |
| Secrets and TLS material | No response holds a secret value, the content of a secret file, a private key or certificate text. An API token cannot reveal a secret |
| Unauthenticated routes | Under `/api`, only the health, readiness and public settings routes |

## Webhook calls

A webhook call starts the run of a webhook-triggered automation ([Webhooks](Operations-Webhooks#webhook-calls)). The JSON API reads an automation and its runs and pauses, resumes, disables and runs it; every webhook URL operation (create, rotate, revoke) is in the web interface only.

| Item | Rule |
|---|---|
| Token form | `dkwh_<8 characters>_<43 characters>`, 57 characters. A webhook token is not an API token: an API token (`dkm_`) presented as a webhook token is refused |
| Path form | `POST /api/v1/hooks/{token}` |
| Header form | `POST /api/v1/hooks` with `Authorization: Bearer <token>` |
| Request | No body, query string or parameters. A body over 256 KiB answers `413`. A query string answers `400` |
| CSRF and cookies | No CSRF token is required; no cookie is read or set |
| Transport | With TLS enabled, a call that did not arrive over HTTPS answers `400` |
| Rate | Six calls, refilled one every 10 seconds, per webhook. The anonymous per-address limit applies as well ([Limits](Reference-Limits-Requests-and-Engine-Replies#request-limits)) |

- An accepted call answers `202` with `{"status": "accepted"}`, or `{"status": "already_pending"}` when a call was already waiting.
- An unknown, malformed, revoked or rotated-out token, an API token, a deleted webhook and a disabled or missing owner answer `404`, the same as an unknown `/api` path.
- Answers and error bodies are in [`schemas/openapi.json`](https://github.com/Sphexi/DockMin/blob/main/schemas/openapi.json). Deployment behind a proxy: [Reverse proxy](Getting-Started-Installation-Reverse-Proxy).

## See also

- [Teams and users](Usage-Teams-and-Users)
- [Access control](Usage-Access-Control)
- [Automation](Operations-Automation)
- [Webhooks](Operations-Webhooks)
- [Limits](Reference-Limits)
- [Log format](Reference-Log-Format)
- [Archive formats](Reference-Archive-Formats)
- [Security](Reference-Security)
