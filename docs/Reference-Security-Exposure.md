Security properties of what dockmin shows, records and withholds: webhook tokens, terminal sessions, values hidden from standard users, Swarm secrets and automation records. Authentication and cookies: [Security](Reference-Security).

## Webhook tokens

A webhook URL is a bearer secret. Anyone holding the token can start the automation's update or redeploy of its named targets.

| Item | Fact |
|---|---|
| Form | `dkwh_`, 8 letters or digits, `_`, 43 URL-safe characters. 256 random bits |
| Storage | Only a SHA-256 hash. No page, API route or backup shows the URL again |
| A call | Has no body, query string or parameters. It carries no setting and can only start the action the automation holds |
| Header form | `Authorization: Bearer <webhook-token>` is preferred. A reverse proxy's access log records the request path, which holds the token in the path form, and does not record headers |
| Logs | dockmin's own log lines replace the secret part of any webhook token with `[REDACTED]` |
| Refusals | An unknown, malformed, rotated-out or revoked token, a deleted automation and a disabled owner give the same answer, so a caller cannot tell them apart. A token is hashed and compared whether or not its prefix exists |
| Plain HTTP | An instance with a certificate refuses a webhook call over plain HTTP unless a trusted proxy marks the request `X-Forwarded-Proto: https` |
| Revocation | Rotating or revoking a URL takes effect at once. Changing a password, resetting a password, ending all sessions or disabling the account revokes or disables the owner's webhooks |

- A call acts with its automation's owner's authority and reads nothing else ([Security](Reference-Security#authentication)).
- Adding an object to a `webhook-receiver` automation states on the confirmation page: `The automation stays enabled, and anyone holding its webhook token can act on this <object> from now on.`

## Terminal sessions

| Item | Fact |
|---|---|
| Accepted when | A signed-in session, a container the user may see, write access to it and a reachable host |
| Origin | The `Origin` header names the address dockmin was reached on or is listed in `DOCKMIN_TRUSTED_ORIGINS`. There is no `Referer` fallback |
| Ticket | Single-use, 30 seconds, bound to one user, one browser session, one container and one validated form. The connection must present it within 5 seconds |
| Rechecks | The browser session and write access are checked every 60 seconds. A terminal ends within about 60 seconds of the user signing out, being disabled, losing administrator status or write access, or the browser session expiring |
| Inactivity | Input extends the session's inactivity expiry. Output does not |
| Standard users | Cannot open a terminal in a container that uses administrator-only options, in a local socket environment, or in the container dockmin runs in |
| dockmin's own container | Neither exec nor attach is allowed for any role |
| Command | Run as an argument list. No shell interprets it. Only an administrator may choose the user |

- A command started by a terminal can keep running in the container after the session ends: closing the page, an idle or session-length limit, a lost connection or lost access.
- When the program is `sh`, `bash`, `ash` or `dash`, dockmin sends `SIGHUP` to its process group at the end of the session. Processes that ignore `SIGHUP`, or that left the process group, keep running.
- For every other program dockmin does not stop the exec process. It checks for up to 1 second whether the process is still running and records the answer on the ended session.

## Withheld from standard users

| Object | What a standard user sees |
|---|---|
| Container environment variables | Not available. Administrators see them with the values of secret-named variables redacted |
| Container command and entrypoint, bind mount source paths, isolation facts | `Not shown for your role`, or not at all |
| Container label values | Values of secret-named keys redacted, and embedded secrets redacted in the other values |
| Swarm environment variable values | `Hidden` |
| Swarm label values | Values of secret-named keys redacted |
| Swarm bind mount sources | `Hidden` |
| Swarm task node | The host name only |

## Swarm secrets and Docker text

- A Swarm secret's value is never stored, logged, echoed or rendered by dockmin, administrators included. No page returns it, and Docker does not return it.
- The value is held in memory from the form to the request to Docker and dropped. It never appears in a log line, a database row, an exception message or a page.
- The activity row holds the name and the number of labels, and no size, hash or prefix of the value.
- A refused secret create returns the form with the value field empty and no hidden field carrying it.
- Join tokens and the swarm unlock key are never shown, stored or logged.
- A user with write access to a service can read the secrets already attached to it, for example by changing the service's command to print the file. References already attached to a service are not checked again on edit or roll back, so removing a user's access to a secret does not remove it from services that hold it.

| Docker text on Swarm pages | Handling |
|---|---|
| Task and update messages | Control characters removed, text that looks like a secret scrubbed, cut at 512 characters and escaped. Never written to a row or a log line |
| Docker's own error text | Shown to administrators only, under the message, in a block headed `Docker said`. Scrubbed, reduced to one line and cut to 300 characters. Not written to any log line or activity row, except the start error of an exited container |

## Automation records

| Record | Content |
|---|---|
| Run detail | Counts. Names appear only in a dry run and in the keys that report names the owner typed as targets. Counts exclude objects the owner cannot read |
| Activity events | No label value from a target, no container environment. Text a container or the Engine wrote only as health check output and command, start error and Compose progress: redacted, cut to 512 characters, read by administrators only |
| `container-updater` events and run detail | No text from a registry, no Swarm update message or task error, no registry credential or the header it travels in. A rollback event holds the new container's health check output and start error |
| `container-health-checker` | Health check output is on the restart and budget events, never in run detail |
| `container-log-exporter` | Counts and names, never log text |
| Settings and targets | An automation cannot hold a secret in its settings or target |

## Plain HTTP listener

| Setting | Exposure |
|---|---|
| TLS on, `DOCKMIN_HTTP_MODE=serve` | `/login`, `/login/continue`, `/setup`, `/account` and `/account/password` are redirected to the HTTPS listener without reading the body ([HTTP modes](Reference-Deployment#http-modes)) |
| TLS on, `serve`, `DOCKMIN_COOKIE_SECURE=false` | Every other form still posts over plain HTTP: user creation and password forms, restore confirmation, and registry, S3 and TLS key forms. The session cookie travels unencrypted. dockmin logs `cookie_secure_disabled` at start |
| TLS on, `redirect` or `off` | No form is served over plain HTTP |

## See also

- [Security](Reference-Security)
- [Automation](Operations-Automation)
- [Containers](Usage-Containers)
- [Swarm](Usage-Swarm)
- [Access control](Usage-Access-Control)
