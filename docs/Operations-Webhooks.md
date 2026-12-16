A webhook is an automation of the type `webhook-receiver`. Each call to its URL starts one run that updates, redeploys or syncs the automation's named targets.

## How it works

| Item | Value |
|---|---|
| Created | On the `Automation` page, like any automation. The URL is shown once, on the page that creates the automation |
| Schedule | None. The state is `Waits for calls`; the next run reads `When called`, and `Pending` while a call is waiting ([Jobs](Administration-Jobs#states)) |
| Acts as | The owner, at every run ([Owner authority](Operations-Automation-Runs#owner-authority)) |
| Targets | Named containers, Compose stacks, Swarm stacks and Swarm services, 1 to 20 names |
| Calls | `POST /api/v1/hooks/<webhook-token>`, or `POST /api/v1/hooks` with the token as the bearer credential ([Webhook calls](#webhook-calls)) |
| Answer | The call is accepted with `{"status": "accepted"}`. The run happens afterwards |
| Token | `dkwh_`, 8 letters or digits, `_`, 43 URL-safe characters: 57 characters. 256 random bits. Only a SHA-256 hash is stored |
| Who can create | Any user who can create an automation in the environment. Not the local socket environment, for a standard user |
| Run time limit, lock wait | 60 minutes, 60 s |
| Run now, dry run | As for any automation. They carry no call and do not use up a waiting one ([Run history](#run-history)) |

## Webhook actions

The `action` setting decides what a run does to every target.

| Target | `update` | `redeploy` |
|---|---|---|
| Container | Checks the image reference at its registry. When a newer image exists, pulls it with the credential set the image is bound to and recreates the container. A container that fails verification is restored | Recreates the container from its own configuration with the image it already has. No registry request. A container that fails verification is restored |
| Compose stack | Checks the images of the stack's containers. When one is newer, pulls it and redeploys the stack from its deployed file; only containers whose image changed are recreated. Not rolled back | Redeploys the stack from its deployed file without pulling. Not rolled back |
| Swarm service | Checks the image reference. When a newer digest exists, sends it with the bound set's credential and watches the rollout. A rollout that pauses or leaves fewer tasks running is rolled back | Forces an update: Swarm replaces the service's tasks with the same configuration and image. No registry request. Not rolled back |
| Swarm stack | Checks the images of the stack's services. When one is newer, redeploys the stack; only services whose image changed are updated. Refused when it would create or remove anything or overwrite a service-page edit. Not rolled back | Redeploys the stack from its deployed file without pulling. The same refusals. Not rolled back |

- `update` that finds nothing new pulls nothing and changes nothing.
- `update` runs the update pass of [container-updater](Operations-Automation-Container-Updater) over the targets, once per call. It refuses an image whose bound credential set cannot be used, for the reasons in [Refusals and holds](Operations-Automation-Container-Updater-Holds-and-Cleanup#refusals-and-holds). `redeploy` does not read bindings.
- A Compose stack whose file has a `build` section is skipped by `update`, reason `built_image`. `redeploy` never builds: it reuses the image built from the stored inputs, or is refused (`built_image_missing`) ([Builds](Usage-Stacks-Builds)).
- Containers that Compose manages, containers that carry the Swarm service label, stopped containers, stacks with a container that is not running, and pinned references are skipped or refused as for `container-updater`.
- No image is removed. No credential renewal is made.
- Verification and rollback: [Standalone containers](Operations-Automation-Container-Updater#standalone-containers) and [Swarm services](Operations-Automation-Container-Updater-Swarm#swarm-services).

### Sync

`sync` redeploys a Git-backed Compose stack when its branch or tag has moved ([Automatic sync](Usage-Stacks-Git#automatic-sync)).

| Item | Rule |
|---|---|
| Targets | Compose stack names only. A container, service or Swarm stack target is refused when the automation is saved, and a name that is a Swarm stack at a run is not found |
| Each call | Looks up the commit of the branch or tag of each named stack, as the owner. When it differs from the stored or the deployed commit, stores the files from it and redeploys |
| Skipped | Not Git-backed (`not_git_backed`), pinned to a commit (`commit_pinned`, with no fetch), already deployed from that commit (`unchanged`), with edits not yet deployed (`pending_changes`), not running (`not_running`), partly running (`partly_stopped`) |
| Skipped, `suppressed` | A user acted on the stack inside the suppression window |
| Saving | A rule or webhook naming a pinned stack saves. The stack's source can change after the save |
| Settings | `verify_seconds` and `require_healthy` are ignored |
| Activity | `stack_redeployed` with `trigger` `git`, `commit_before` and `commit_after` |

- The repository's content is also checked as the content of the user who last set the stack's Git source ([Whose rights a sync has](Usage-Stacks-Git#whose-rights-a-sync-has)).

## Settings

| Setting | Accepted values | Default |
|---|---|---|
| `action` (`Action`, `Update`, `Redeploy` or `Sync`) | `update`, `redeploy` or `sync` | `update` |
| `verify_seconds` (`Watch each recreated container, in seconds`) | 0 to 300 | 30 |
| `require_healthy` (`Require a healthy container`) | on or off. A container with a health check must report healthy before the change counts as successful. Not used for Swarm services | On |
| `suppression_seconds` | 0 to 3600 | 0 |
| `max_consecutive_failures` | 1 to 100 | 5 |

- A call carries no setting. A call can only start the action the automation holds.
- A save that changes the target or a setting of an enabled automation disables it ([Edit](Operations-Automation#edit)).

## Targets

| Target | Value |
|---|---|
| Container | 1 to 20 exact names |
| Stack | 1 to 20 stack names. A name is read as a Compose stack or a Swarm stack from the stored stack at each run |
| Swarm service | 1 to 20 exact service names |

- Containers with labels, name patterns and every container in the environment are not offered. `sync` takes Compose stack names only.
- A container that Compose manages is refused on save, with the name of its stack.
- The owner needs write access to each named object on save, enable, resume and every run. Names, outcomes and run detail keys: [Names](Operations-Automation-Targets#names).

## Create a webhook

1. Choose `New automation`, `webhook-receiver` and an environment, then `Continue`.
2. Fill in the name, the target and the settings. The form has no schedule section and notes `The webhook URL is shown once, when you create the automation.`
3. Choose `Create automation`. The page `Webhook URL` shows the full URL and the header form once. The automation is created disabled.
4. Copy the URL, or the address and the `Authorization` header, into the sender as a secret.
5. Open the automation, choose `Dry run`, then `Enable` and confirm ([Enable](Operations-Automation#enable)).
6. Call the URL ([Webhook calls](#webhook-calls)). The call is accepted with `{"status": "accepted"}` and the run appears in the automation's run history.

If the URL is lost, [rotate](#rotate-revoke-and-delete) it.

- The page `Webhook URL` is sent with `Cache-Control: no-store` ([Cache-Control](Reference-Deployment#security-headers)).
- The URL starts with the `Link base URL` setting of the Notifications page ([Notifications](Administration-Notifications)), otherwise with the address of the request.
- No page, API route or backup shows the URL again. Only a hash is stored.
- A call is refused until the automation is enabled.
- The JSON API cannot create, rotate or revoke a webhook ([JSON API](Reference-JSON-API)).

The automation's page holds a `Webhook` section:

| Item | Content |
|---|---|
| URL | `<base>/api/v1/hooks/dkwh_<prefix>_…`. The secret part is not shown |
| State | `Active`, `Revoked` or `Revoked by account recovery` |
| Issued | When the current token was issued |
| Last called | The time and address of the last accepted call, or `Never called` |
| Pending | `A call is waiting`, while a call is armed |
| `Rotate URL` | The owner only |
| `Revoke URL` | The owner or an administrator, while the state is `Active` |

## Webhook calls

A call has no body, no query string and no parameters. Nothing in the body is read, and a cookie is neither read nor set.

| Form | Request |
|---|---|
| Path | `POST /api/v1/hooks/<webhook-token>` |
| Header | `POST /api/v1/hooks` with `Authorization: Bearer <webhook-token>` |

```bash
curl -fsS -X POST https://<dockmin-address>/api/v1/hooks/<webhook-token>
```

```bash
curl -fsS -X POST -H "Authorization: Bearer <webhook-token>" https://<dockmin-address>/api/v1/hooks
```

- Prefer the header form. A reverse proxy's access log records the request path, which holds the token in the path form; it does not record headers.
- dockmin's own log lines replace the secret part of any webhook token with `[REDACTED]`.
- `-f` makes `curl` exit with status 22 when the call is refused.
- An API token (`dkm_`) is not a webhook token and is refused.
- CSRF protection does not apply to the two routes.
- Answers, statuses and error bodies: [`schemas/openapi.json`](https://github.com/Sphexi/DockMin/blob/main/schemas/openapi.json). A call is refused while the automation is disabled, paused or auto-disabled, or while `webhook-receiver` is switched off.
- Reverse proxy requirements: [Webhook calls](Getting-Started-Installation-Reverse-Proxy#webhook-calls).

### Transport

| Instance | Call over plain HTTP | Call over HTTPS |
|---|---|---|
| With a certificate (supplied or self-signed) | Refused. A request that a trusted proxy marks `X-Forwarded-Proto: https` counts as HTTPS | Accepted |
| Without TLS | Accepted. Terminate TLS in front of dockmin | Accepted |

### Call limits

| Limit | Value |
|---|---|
| Calls per webhook | A bucket of 6, refilled one every 10 seconds. A call with a valid token spends one, whatever its answer. A call over the limit is answered with `Retry-After` |
| Pending calls | One. A call while one is waiting is answered `already_pending` and counted in it |
| Start of a run | At least 60 seconds after the start of the job's previous run, a manual run or a dry run included |
| Webhook runs at once | 3 across all webhooks |
| Runs at once per owner | 2 ([Jobs](Administration-Jobs)) |
| Run slots | A due call that finds no free slot waits; the call has already been accepted |
| Calls per address | A bucket of 60, refilled one a second. Counts every call, whatever the token. Refuses only when `DOCKMIN_TRUSTED_PROXIES` is set or `DOCKMIN_DIRECT_CLIENTS` is `true` ([Rate limit](Reference-Limits-Requests-and-Engine-Replies#rate-limit)) |
| Body | Over 256 KiB, refused |
| Pending count | Up to 1,000,000 |

- A call that arrives while a run is going arms one more run. It starts when the current run has ended and 60 seconds have passed since that run started.
- A waiting call survives a restart and starts at the first scheduler tick.
- Disabling the automation, pausing it, switching `webhook-receiver` off, revoking the URL or rotating it discards a waiting call.
- While automation is paused after a restore, a call is accepted and waits ([Backups](Administration-Backups)).
- A failed run does not delay the next call. After 5 failed runs in a row, or the number set by `max_consecutive_failures`, the job is disabled and calls are refused. Enabling the automation clears it.
- Refused calls write no activity row. One log line, `webhook_refused`, carries the counts of each answer since the last line, at most once a minute.
- The client address recorded for a call is the peer address as dockmin sees it, up to 64 characters.

## Rotate, revoke and delete

| Action | Who | Effect |
|---|---|---|
| Rotate | The owner | `Rotate URL`, then a confirmation. Issues a new token and shows its URL once. The previous URL stops working at once, and a call waiting on it is discarded. A revoked webhook is issued again |
| Revoke | The owner or an administrator | `Revoke URL`, then a confirmation. The URL stops working at once. A waiting call is discarded. The automation, its settings and history stay. A run in progress finishes. A run armed but not yet started is skipped, reason `token_revoked` |
| Delete the automation | The owner or an administrator | The delete confirmation names that the URL stops working. The webhook is deleted with the automation |

Revoking does not stop scheduled and manual runs; disable the automation for that.

1. Open the automation and choose `Rotate URL` or `Revoke URL`.
2. Review the confirmation page. It shows the automation and the masked URL and changes nothing.
3. Choose `Rotate webhook URL` or `Revoke webhook URL`.
4. After a rotation, copy the new URL from the page that follows and update the sender straight away. After a revocation, the automation page reads `The webhook URL is revoked. It no longer starts the automation.`

| Item | Behaviour |
|---|---|
| Token changed meanwhile | Nothing changes: `The webhook changed since you reviewed it; nothing was changed.` |
| Rotate checks | The owner needs the access that enabling needs: create access to the environment and write access to the named objects |
| Rotate by another user | Refused, an administrator included |
| Revoke of a revoked URL | `The webhook URL is already revoked.` Nothing is recorded |
| Expiry, grace period | None. A token does not expire and a rotated token has no overlap |

## Account recovery

| Action | Effect on the user's webhooks |
|---|---|
| The user changes their password | Every active webhook the user owns is revoked, state `Revoked by account recovery` |
| An administrator resets the user's password | The same |
| An administrator ends all of the user's sessions | The same |
| An administrator disables the account | The webhooks stop working. They work again when the account is enabled |

A revoked webhook gets a new URL only when its owner rotates it ([Teams and users](Usage-Teams-and-Users)).

## Run history

A run started by a call has trigger `webhook`, and `scheduled for` is the time the call armed. The run page carries the detail below ([Runs](Administration-Jobs-Runs#run-history)).

| Detail key | Content |
|---|---|
| `calls` | Calls accepted since the previous webhook run took the count, `already_pending` calls included. Up to 1,000,000 |
| `caller_address` | The address of the last caller, up to 64 characters |
| `mode` | `update` or `redeploy`. Not set by `sync` |
| The sync keys | `sync`: `synced`, `matched`, `unchanged`, `failed`, a count for each skip reason, `targets`, `target_outcomes`, `not_found`; a dry run has `would_sync` and `would_sync_count` |
| The updater keys | `update` and `redeploy`: `matched`, `targets`, `target_outcomes`, `not_found`, `failed`, `held` and the skip counts, as for `container-updater` ([Run detail](Operations-Automation-Container-Updater#run-detail)). The count of changed objects is `updated` for `update` and `redeployed` for `redeploy`; a dry run has `would_update` or `would_redeploy` |

- `Run now` and `Dry run` on a webhook automation have trigger `manual` and `dry_run`. They carry neither `calls` nor `caller_address` and leave the waiting count alone.
- A call writes no activity row. The run records it.
- Failed and partial runs notify like any automation run ([Notifications](Administration-Notifications-Event-Types#event-types)).

## Webhooks and restore

| Item | Behaviour |
|---|---|
| Archive content | The webhook rows as they were when the archive was made: prefix, token hash, state, call bookkeeping. A hash cannot be turned back into a URL |
| URL active when the archive was made, rotated out or revoked since | Works again after the restore |
| URL issued after the archive was made | Does not exist after the restore |
| URL revoked or rotated out before the archive was made | Stays revoked or rotated out |

After a restore, rotate every webhook whose token changed since the archive was made, and update its sender.

## See also

- [Automation](Operations-Automation)
- [Runs](Operations-Automation-Runs)
- [Reverse proxy](Getting-Started-Installation-Reverse-Proxy)
- [Container updater](Operations-Automation-Container-Updater)
- [JSON API](Reference-JSON-API)
- [Troubleshooting automation](Troubleshooting-Automation)
