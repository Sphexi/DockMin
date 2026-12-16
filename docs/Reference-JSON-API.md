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
| 400 | Invalid cursor or parameter value, a stack the checks refuse, or a malformed `Host` header ([Deployment](Reference-Deployment#host-header)) |
| 401 | Missing or invalid token. Carries `WWW-Authenticate: Bearer` |
| 403 | The role or access level is not enough |
| 404 | The object does not exist, or the token's user may not see it. The two are indistinguishable |
| 409 | Conflict, or the object is busy. A domain conflict carries `error.reason` |
| 408 | The body arrives too slowly ([Limits](Reference-Limits-Requests-and-Engine-Replies#body-size)) |
| 413 | A request body over 256 KiB |
| 422 | A parameter or field outside its bounds |
| 429 | An address's anonymous bucket is empty, a webhook's call limit is reached, or the stack operation limit is reached. `Retry-After` gives the seconds where it applies |
| 502, 503 | The Docker host rejected or could not answer the request; the instance is offline for a restore; the concurrency limit is reached, with `Retry-After: 1`. A quarter of the places is kept for requests with a valid token or session |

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
- `/api/settings/public` carries those two fields and no others. `instance_name` is `DOCKMIN_INSTANCE_NAME` ([Configuration](Reference-Configuration#accounts-and-sessions)). The route is rate-limited per address when the limit is enforced ([Rate limit](Reference-Limits-Requests-and-Engine-Replies#rate-limit)).

## Swarm

Routes under `/api/v1/environments/{environment_id}/swarm`. The environment must be a Swarm manager the token's user can see. A missing environment, a hidden one, a non-Swarm one, a malformed id and an object the user may not see all answer the same `404`. Ids are 25 lower-case letters and digits.

| Route | Needs | Answer |
|---|---|---|
| `GET /api/v1/environments/{environment_id}/swarm/services` | Any user | A page of the services the user may see, by name. Parameters `limit`, `cursor`, `q` (name substring), `stack`, `mode` |
| `GET /api/v1/environments/{environment_id}/swarm/services/{service_id}` | Read access to the service | The service with its configuration |
| `GET /api/v1/environments/{environment_id}/swarm/services/{service_id}/tasks` | Read access to the service | A page of tasks, newest first. At most 500 tasks are read; `truncated` is `true` past that |
| `POST /api/v1/environments/{environment_id}/swarm/services/{service_id}/scale` | Write access to the service | `name`, `replicas_before`, `replicas_after`, `unchanged` |
| `POST /api/v1/environments/{environment_id}/swarm/services/{service_id}/force-update` | Write access to the service | `name`, `tasks_running` |
| `GET /api/v1/environments/{environment_id}/swarm/nodes`, `GET /api/v1/environments/{environment_id}/swarm/nodes/{node_id}` | Administrator. Another role: `403` | A page of nodes by hostname, and one node |
| `GET /api/v1/environments/{environment_id}/swarm/configs`, `GET /api/v1/environments/{environment_id}/swarm/configs/{id}`, `GET /api/v1/environments/{environment_id}/swarm/secrets`, `GET /api/v1/environments/{environment_id}/swarm/secrets/{id}` | Read access to the object | A page of the objects the user may see, by name. Parameters `limit`, `cursor`, `q`, `stack` |
| `GET /api/v1/environments/{environment_id}/swarm/stacks`, `GET /api/v1/environments/{environment_id}/swarm/stacks/{name}` | Read access to the stack | The Swarm stacks dockmin manages, by name (`limit`, `cursor`, `q`), and one with its file, variables, files and members |
| `POST /api/v1/environments/{environment_id}/swarm/stacks/{name}/plan` | Write access to the stack | What a redeploy would do, and the three values that bind a redeploy to it. Changes nothing |
| `POST /api/v1/environments/{environment_id}/swarm/stacks/{name}/redeploy` | Write access to the stack | The outcome, when the sequence has ended |

| Field | Values |
|---|---|
| Service `mode` | `replicated`, `global`, `replicated-job`, `global-job` or `unknown` |
| `mode` filter | `replicated`, `global`, `replicated-job`, `global-job`, or `job` for both job modes. Another value: `400` |
| Job service | `completed` is the number of completed tasks, `null` for other services |
| Node | `id`, `hostname`, `role`, `availability`, `state`, `manager_reachability`, `is_this_manager`, `engine_version`; the detail adds `version`, `labels`, `architecture`, `os`, `cpus`, `memory_bytes` |
| Config, secret | `id`, `name`, `stack`, `created_at`, `updated_at`; the detail adds `version`, `labels`, `labels_truncated`, `services`, `services_more`, `services_hidden`; a config adds `templated` and `size`, a secret `has_driver` |

| Rule | Value |
|---|---|
| Authentication | A token. A session cookie answers `401` |
| Write bodies | JSON, at most 256 KiB, unknown fields refused (`422`) |
| Scale body | `replicas`, `expected_version`, `expected_replicas`. Each bound to the values read from the service. `400` for a count outside 0 to 1000 (administrators) or 0 to 100 |
| Force update body | `expected_version` |
| Plan body | `remove_orphans` (only `false`) and `credential_choices` |
| Redeploy body | `expected_file_digest`, `expected_inputs_digest`, `expected_plan`, `remove_orphans` (only `false`) and `credential_choices` |
| `remove_orphans: true` | `400`, `reason` `invalid`, on `body.remove_orphans`. No JSON route removes a service. A redeploy removes only a config or secret the plan replaces |
| Changed since read | `409`, `reason` `changed_since_review`, when the service version, replica count, file digest, inputs digest or plan differ from the bound values |
| Busy, protected | `409`, `reason` `object_busy` with `holder`, `self_protected`, or `self_identity_incomplete` while dockmin cannot tell whether the target is its own ([Unknown service](Usage-Swarm-Services#while-dockmins-own-service-is-unknown)) |
| Replicas of a service that is not replicated | `409`, `reason` `not_replicated` |
| Read holder, or a standard user on a local-socket environment, on a write | `403` |
| Docker refuses a change | `502`, `reason` `engine_rejected` |
| Host unreachable, not a manager, outcome unknown | `503` |
| Credential choice outstanding on plan | `409`, `reason` `credential_choice_required` with `references` |
| Redeploy | Runs in the request and holds one of the user's stack operation slots. `429`, `too_many_operations`, when none is free. Needs the Compose binary: `503` without it |
| Plan and redeploy refusals | `network_differs`, `preexisting_objects`, `port_in_use`, `secret_in_config` and `restricted` (`403`) |

| Never in a response | Reason |
|---|---|
| Config content | Only `size` and `templated` are returned |
| A secret's value, size or hash | Not returned |
| Environment variable values | Services list `env_names` only |
| Docker's status text | An update's message and a task's message and error |
| Credentials | Registry credentials, join tokens, node TLS material |

- A service's `labels` and a config's or secret's `labels` redact values the caller may not see, as the pages do.
- The stack detail returns the stored Compose file, the non-secret companion files and the values of non-secret variables. A secret variable's value and a secret file's content are `null`.
- The schema of every route is in [`schemas/openapi.json`](https://github.com/Sphexi/DockMin/blob/main/schemas/openapi.json).

## Not exposed

| Not exposed | Detail |
|---|---|
| The Docker Engine API | No route proxies it. The browser and API clients never reach a Docker host directly |
| Mutations other than those listed | Containers: `start`, `stop`, `restart`, `recreate`. Stacks: create, `redeploy`, `start`, `stop`, `restart`, and put and delete of one companion file. Rules: `pause`, `resume`, `disable`, `run`. Swarm: service `scale` and `force-update`, Swarm stack `redeploy`. Everything else is read-only |
| Container `kill`, `pause`, `unpause`, `remove`, create, duplicate, logs, terminals, attach | Web pages only |
| Stack check, save, remove, forget, adopt, read from host, build contexts, create from a repository, Pull, edit of the Git source, detach | Web pages only |
| Container files, custom templates | Web pages only |
| Swarm stacks | Read, plan and redeploy only ([Swarm](#swarm)). A Swarm stack answers `404` on the Compose stack routes. Create, save, remove, forget, adopt and file edits are in the web interface only |
| Swarm services, tasks, nodes, configs and secrets | Reads, and scale and force update of a service ([Swarm](#swarm)). Service create, edit, roll back and remove, service logs, node changes, and config and secret writes are web pages only |
| Images, networks, volumes | No JSON route. Changing the credential set of an image binding without a pull is a web page |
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
| Rate | Six calls, refilled one every 10 seconds, per webhook. The anonymous per-address limit applies as well when it is enforced ([Rate limit](Reference-Limits-Requests-and-Engine-Replies#rate-limit)) |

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
