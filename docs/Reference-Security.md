Trust boundaries of an instance: how callers authenticate, what the server contacts, which addresses it refuses, and what protects dockmin's own container. Roles and restrictions on standard users: [Usage-Access-Control](Usage-Access-Control). Archives and stacks have their own pages: [Archive security](Reference-Security-Archives) and [Stack security](Reference-Security-Stacks).

## Authentication

| Item | Fact |
|---|---|
| Browser | A session cookie. Lifetime and idle timeout: `DOCKMIN_SESSION_LIFETIME`, `DOCKMIN_SESSION_IDLE_TIMEOUT` ([Configuration](Reference-Configuration#accounts-and-sessions)). Cookie attributes: [Cookies](#cookies) |
| Forms | Every state-changing request from a browser carries a CSRF token |
| API | A bearer token that acts as its user ([JSON API](Reference-JSON-API#authentication)) |
| Access platform | Off by default. A signed token in a configured header, verified against an operator-supplied key and mapped to a linked account, opens a session that is checked against the token on every request ([Access platform tokens](#access-platform-tokens)) |
| Webhook calls | A webhook token, in the URL path or as the bearer credential ([JSON API](Reference-JSON-API#webhook-calls)) |
| Passwords | Hashed with Argon2id. Length and character-class rules and hash costs: [Configuration](Reference-Configuration#accounts-and-sessions) |
| Sign-in lock | After repeated failures a username is locked ([Teams and users](Usage-Teams-and-Users#sign-in-lock)) |
| Rate limit | Requests with no signed-in user are limited per address when the limit is enforced ([Rate limit](Reference-Limits-Requests-and-Engine-Replies#rate-limit)). A quarter of the request places is kept for signed-in users ([Concurrency](Reference-Limits-Requests-and-Engine-Replies#concurrency)) |
| Outbound addresses | Endpoints an administrator names may not be on this server or a link-local network unless `DOCKMIN_PERMITTED_INTERNAL_NETWORKS` permits it ([Address policy](#address-policy)) |

Webhook token rules:

- A webhook call starts one run of one automation, with that automation's owner's authority, and reads nothing else.
- The token is stored as a SHA-256 hash and shown once.
- A password change, a password reset and `End all sessions` revoke it.
- It is refused while the owner is disabled.
- Token form, the header form, logging and what a call reveals: [Exposure security](Reference-Security-Exposure#webhook-tokens).

## Outbound contacts

| Contact | Destination | Started by | Detail |
|---|---|---|---|
| Template catalogue fetch | The address an administrator saved for the catalogue, and its redirects | An administrator choosing `Enable and fetch` or `Refresh`. Never at start, on a page load or on a schedule | [Template catalogues](Administration-Template-Catalogues#when-a-catalogue-is-contacted) |
| Registry connection test, Amazon ECR token, image update check | The registry address of a credential set or image, and its token service | An administrator's connection test, a token needed for an ECR set, a user's update check, or a run of a `container-updater` automation | [Registries](Administration-Registries#registry-connections) |
| Adoption review | Manifest `HEAD` requests to addresses that have a credential set granted to the environment, and the token service of each | An administrator starting the review. Never at start, on a page load or on a schedule | [Environments](Usage-Environments-Adopt-Everything) |
| Bind unbound images review | Manifest `HEAD` requests to addresses that have a credential set granted to the environment, with each granted set's login, then without a login when no set matched, and the token service of each | An administrator starting the review. Never at start, on a page load or on a schedule | [Credential bindings](Usage-Images-Credential-Bindings) |
| dockmin update check | The registry of dockmin's own image reference: a manifest `HEAD` and a tag list `GET` | An administrator's update check ([Instance](Administration-Instance)) | [Registries](Administration-Registries#registry-connections) |
| Git repository for a stack or a custom template | The HTTPS address saved on the stack or template, and its redirects | A user creating a stack or template from a repository, a Pull or a Refresh, a `stack-git-syncer` run, or a webhook `sync` call. Never at start or on a page load | [Git repositories](Reference-Security-Outbound#git-repositories) |
| Object storage, notification receivers, environment hosts, access platform key URL | The address an administrator saved | The feature that names it | [Address policy](#address-policy) |

- A fresh installation contacts no catalogue.
- Nothing contacts a registry at start, at setup, when an environment is created or when a page loads. Pulls are made by the Docker host.
- The dockmin server contacts the registry of an image reference only for an update check: a user's request, an administrator's review, or a `container-updater` run.
- An image bound to a credential set is checked with it. Any other image is checked anonymously.
- An anonymous check reaches only globally routable addresses, for the registry and for its token service, unless a registry entry is granted to the environment at the registry address. Any credential set counts as an entry, authentication off included. The [address policy](#address-policy) then applies.
- Without an entry, a private, carrier-grade NAT (`100.64.0.0/10`), unique-local, loopback or link-local address, or an IPv4 address embedded in an IPv6 form of these, is refused after name resolution and before connecting. The update check reports the registry as on a private network.
- The check for a dockmin update is not restricted.
- A new instance holds two entries with authentication off, `docker.io` and `ghcr.io`, granted to each environment created afterwards ([Registries](Administration-Registries#entries-a-new-instance-starts-with)).
- Every destination passes the [address policy](#address-policy).
- Handling of registry, TLS and object storage credentials on these connections: [Outbound connection security](Reference-Security-Outbound).

## Address policy

Connections to operator-named hosts are refused when the address is internal, unless `DOCKMIN_PERMITTED_INTERNAL_NETWORKS` permits it.

| Applies to | Where |
|---|---|
| Object storage endpoints | Save, connection test, backup upload and retention, activity export, container log export |
| Notification receivers | Save, test message and delivery, for webhook, ntfy, Gotify, Discord, Slack, Teams and email servers ([Notifications](Administration-Notifications)) |
| Registry addresses | Save, connection test, update checks |
| Template catalogue addresses | Save, each fetch and each redirect ([Template catalogues](Administration-Template-Catalogues)) |
| Git repository addresses | Save (literal addresses and internal names), each connection and each redirect ([Git repositories](Reference-Security-Outbound#git-repositories)) |
| A registry's token service | The `realm` the registry names |
| The Amazon ECR endpoint | Token exchange |
| Environment TCP hosts | Save, connection test, Engine requests, container terminals and other raw streams |
| Access platform key URL | Each fetch of `DOCKMIN_JWT_JWKS_URL` ([Configuration](Reference-Configuration#access-platform)) |
| Compose's Docker host | Checked before Compose starts, for a TCP environment |
| Not applied to | The local Unix socket |

| Internal address class | Range |
|---|---|
| Unspecified | `0.0.0.0/8`, `::` |
| Loopback | `127.0.0.0/8`, `::1` |
| Link-local | `169.254.0.0/16`, `fe80::/10` |
| AWS IPv6 metadata | `fd00:ec2::/64` |
| Embedded IPv4 | An internal IPv4 address inside an IPv4-mapped (`::ffff:0:0/96`), IPv4-compatible (`::/96`), IPv4-translated (`::ffff:0:0:0/96`), NAT64 (`64:ff9b::/96`), NAT64 local-use (`64:ff9b:1::/48`, every prefix placement) or 6to4 (`2002::/16`) address |
| Names | `localhost`, `*.localhost`, `metadata`, `metadata.goog`, `metadata.google.internal`, `instance-data`, `instance-data.ec2.internal`, and numeric spellings of an internal IPv4 address. Names are compared in lower case, without brackets or a trailing dot |

Private ranges (RFC 1918, `fc00::/7` outside `fd00:ec2::/64`) are not internal.

`DOCKMIN_PERMITTED_INTERNAL_NETWORKS` takes IP addresses or networks, such as `127.0.0.1/32` or `10.0.0.0/8`. Empty permits nothing. Format: [Configuration](Reference-Configuration#listeners-and-network).

- An embedded address is allowed when the address itself is permitted, or when every internal IPv4 address it embeds is permitted.
- Each entry lets an administrator's session reach that address from the server, including a cloud metadata service on `169.254.169.254`.
- Checked twice: at save, for an IP literal or one of the internal names, as a field error; at connect, after name resolution, on every address dialled.

| Connection | Resolved addresses |
|---|---|
| Object storage, registry, token service, ECR, Engine requests, notification receivers (HTTP and SMTP) | Refused addresses are skipped. The connection fails as refused only when no permitted address is left |
| Compose's Docker host | Every resolved address must be permitted, else the operation fails before Compose starts. A name that does not resolve within 5 s fails the same way |

| Surface | Result |
|---|---|
| Save, connection test (TCP stage) | A field error or test failure that names `DOCKMIN_PERMITTED_INTERNAL_NETWORKS` |
| Registry token service | The token service is not used, with the same text |
| Update check | Unknown, with the same text. An anonymous check with no entry granted at the registry address is unknown and names the missing registry entry |
| Object storage | The operation fails and is not retried |
| Notification receiver | Field error at save for an IP literal or an internal name. At send, the delivery fails and is tried again on the [retry schedule](Administration-Notifications#delivery). A test message fails with the same text |
| Amazon ECR | The set's token exchange fails with the same text |
| Engine requests | The environment is unreachable with the same text. The event stream reconnects with its longest delay |
| Stack operations | The operation fails for a refused or unresolved host |
| Log | `outbound_address_refused`, with `address` cut to 64 characters |

Messages: [Troubleshooting environments](Troubleshooting-Environments#connection-field-refusals), [Troubleshooting images and registries](Troubleshooting-Images-and-Registries#update-checks).

What the policy does not cover:

- An address that is not internal. Cloud metadata services at `100.100.100.200` (Alibaba Cloud), `168.63.129.16` (Azure) and `192.0.0.192` (Oracle Cloud) are reachable; restrict them at the network.
- AWS instance metadata version 2 answers a container only when the instance's hop limit is 2 or more.
- A host that is reachable through an address the policy does not classify as internal: a Docker bridge gateway address, or a LAN address that fronts a service bound to loopback.
- Teredo and ISATAP addresses are not decoded.
- A host name that resolves to a different address inside the Compose process than at the check.

## Access platform tokens

| Item | Fact |
|---|---|
| Verification | Every token is verified before any claim is read, in this scope: algorithm allow-list (`none` and `HS*` never), key type matching the algorithm, signature, `iss`, `aud`, `exp`, `nbf`, `iat` |
| Time checks | `iat` not more than 30 seconds in the future and no older than `DOCKMIN_JWT_MAX_AGE`. `exp` and `nbf` allow 30 seconds of skew |
| Failure | A token that does not verify is treated as absent. Nothing falls back to another method |
| Identity | One claim, matched to an account an administrator linked. Usernames are never matched. Roles, teams and groups are never read from a claim |
| New accounts | Only with `DOCKMIN_JWT_CREATE_USERS`: a standard user with an unusable password, never an administrator |
| Sessions | A session opened from a token ends at the first request whose token is absent, refused, or names another identity. Revocation at the platform applies at the next request |
| Exchange | `GET` only |
| Sign-out | Sets a marker cookie until the user chooses `Continue as` |
| Password sign-in | Administrators can always sign in with a password. `DOCKMIN_JWT_PASSWORD_SIGN_IN` can refuse it for standard users and ends their existing password sessions |
| JSON API | Never reads the header. A JWT in `Authorization` is an invalid API token ([JSON API](Reference-JSON-API#authentication)) |
| Stored | No token is stored. A verified token is remembered in memory by its SHA-256 digest for at most 5 minutes, and never past its `exp` or `iat` plus `DOCKMIN_JWT_MAX_AGE`. At most 1,000 are remembered |
| Logs | A token value is not written to a log line, an activity row or a page. The log scrubber replaces text shaped like a compact JWS, three base64url segments with the first beginning `eyJ`, with `[REDACTED]` |
| Key fetch | `https` only, under the address policy, no redirects, 5 seconds, 64 KiB, 20 keys. Nothing is fetched while the feature is off |
| Replay | A captured token works against dockmin until `exp` or `DOCKMIN_JWT_MAX_AGE` after `iat`, when presented directly to it |

dockmin cannot tell which peer sent the header. Make it reachable only through the platform, over HTTPS or a network no other host shares, and shorten `DOCKMIN_JWT_MAX_AGE` where tokens live longer than needed ([Teams and users](Usage-Teams-and-Users)).

## Cookies

| Cookie | Name with `DOCKMIN_COOKIE_SECURE` at its default | Name with it `false` | Attributes |
|---|---|---|---|
| Session | `__Host-dockmin_session` | `dockmin_session` | `HttpOnly`, `SameSite=Lax`, path `/`, `Secure` by the setting, lifetime `DOCKMIN_SESSION_LIFETIME` |
| CSRF | `__Host-dockmin_csrf` | `dockmin_csrf` | `HttpOnly`, `SameSite=Lax`, path `/`, `Secure` by the setting, a browser-session cookie |
| Notice | `__Host-dockmin_flash` | `dockmin_flash` | `HttpOnly`, `SameSite=Lax`, path `/`, `Secure` by the setting, 120 seconds. Signed with a key generated at process start, so a restart drops any pending notice |
| Access platform sign-out marker | `dockmin_signed_out` | `dockmin_signed_out` | `HttpOnly`, `SameSite=Lax`, path `/`, `Secure` by the setting. No `__Host-` prefix |
| Theme | `dockmin_theme` | `dockmin_theme` | Written by the page script, one year, `SameSite=Lax`, `Secure` on an HTTPS page. Holds `light` or `dark` |

The `__Host-` prefix and the `Secure` attribute make a browser send the cookie only over HTTPS and refuse a copy set by a sibling subdomain.

- Serve HTTPS directly (a supplied or a self-signed certificate) or terminate TLS at the proxy, and leave `DOCKMIN_COOKIE_SECURE` at its default.
- `DOCKMIN_COOKIE_SECURE` is the configured value, not the scheme the process sees: behind a TLS-terminating proxy the cookies still carry `Secure`.
- `compose.yaml` passes `DOCKMIN_COOKIE_SECURE` and `DOCKMIN_SESSION_LIFETIME` through from `.env`.

| While `DOCKMIN_COOKIE_SECURE` is `false` | Detail |
|---|---|
| Cookie attribute and prefix | The session, CSRF and notice cookies drop the `Secure` attribute and the `__Host-` prefix |
| Passwords and session cookies | Travel over plain HTTP, readable by anyone on the network path |
| Published address | Do not change the address `compose.yaml` publishes (`127.0.0.1`) |
| Remote access | Forward the port over SSH ([Installation](Getting-Started-Installation)) |
| Log | `cookie_secure_disabled`, at warning level, once at start |

## dockmin's own container

dockmin finds the container it runs in at start ([Instance](Administration-Instance#how-the-container-is-identified)). The container, its volumes, its Compose project and its Swarm service stay visible. What would stop it, or take away what it runs on, is refused for every role, administrators included. The refusal is not a role restriction: no grant lifts it.

| Surface | Result |
|---|---|
| `stop`, `restart`, `kill`, `pause`, `remove`, recreate, batch of these | Refused. `start` and `unpause` are allowed |
| Terminal, attach | Refused |
| Detach from a network | Refused |
| Create, duplicate or recreate a container with `PidMode`, `IpcMode` or `NetworkMode` of the form `container:{name or id}` naming it, `VolumesFrom` naming it, or a named volume it has mounted | Refused, in every environment that reports the container |
| Remove a volume it has mounted: single, with containers, bulk, prune, stack removal with volumes | Refused, or the volume is kept |
| Export a volume it has mounted, or a `local` volume bound to a path it mounts | Refused. While its mounts on the host are unknown, every volume of that host is refused |
| Export a Compose or Swarm stack that holds it, or the container itself | Refused. While its mounts on the host are unknown, every stack and container export on that host is refused |
| Import into a `local` volume whose `device` option names a path it mounts | Refused. While its mounts on the host are unknown, every `device` path is refused |
| Deploy, redeploy, stop, restart or remove its Compose project | Refused |
| Change or remove its Swarm service; change the Swarm stack that holds it; drain its node | Refused |
| Restart | Only by an administrator, from the Instance page, through an environment on the local Docker socket |
| Automation | The object is skipped |

- A shell in the container can read the encryption key and the data volume and can stop the process. A terminal or attach to dockmin's container is refused to administrators too, and a second container may not join its namespaces or inherit its volumes.
- A refused request records a failure with the reason `self_protected` ([Activity events](Reference-Activity-Events-Administration#self-protection-refusals)).
- The protection of the container's own id holds from start. The protection of its volumes and Compose project needs an environment that reports the container; until every environment has been read it may be incomplete. Every Swarm service, stack and node of an environment not yet read at its present address is protected, with the reason `self_identity_incomplete` ([Instance](Administration-Instance#how-the-container-is-identified)).
- An environment reached over TLS can report the container, and is then protected as well, but is never used to send a restart.
- The update plan holds the replacement container's create body, which includes its environment variables. It is written with mode `0600` inside a `0700` directory and deleted as soon as the update outcome is recorded.
- The update helper runs with the Docker socket of dockmin's local environment mounted, no network, `no-new-privileges` and all capabilities dropped.
- When dockmin runs as a Swarm service, its protection holds on a manager that does not run the container itself, because dockmin matches its container to a task of the manager it is connected to. Pausing the node that runs the container is allowed; draining it is refused.
- Terminal and attach are never allowed in dockmin's container ([Terminal sessions](Reference-Security-Exposure#terminal-sessions)).
- Per-object detail: [Containers](Usage-Containers#dockmins-own-container), [Volumes](Usage-Volumes#dockmins-volumes), [Stacks](Usage-Stacks-Deploy#dockmins-own-stack), [Swarm services](Usage-Swarm-Services#dockmins-own-service), [Networks](Usage-Networks#detach).

## Files read from a host

Reading a Compose project's files from its host makes dockmin bind-mount a host directory into a helper container ([Adopt](Usage-Stacks-Adopt#helper-container)).

| Item | Value |
|---|---|
| Who | Administrators only. A standard user is answered as if the page did not exist |
| Path | Only the working directory the project's containers record ([Adopt](Usage-Stacks-Adopt#what-is-read-from-the-host)) |
| Path refused when | It is `/`, is relative or not normalised, holds control characters or `:`, or holds, lies inside or equals the source of a mount of dockmin's own container |
| Mount | The directory, read-only, at `dockmin-read` in the root of the helper's file system. Nothing else is mounted |
| Helper | Created from an image already on the host, never started, no network, read-only root file system, all capabilities dropped. Removed after the read |
| Reads | Regular files only, each under a size limit, inside the working directory. Symbolic links, directories and archives that are not exactly one file are refused |
| Output | A secret file's content and a secret variable's value are held in memory for 15 minutes, at most 8 reads for each user and 32 in all, stored encrypted when adopted, and never shown or recorded |
| Labels | Compose records the stack's project directory, file path and environment file path as `com.docker.compose.project.*` labels on the project's containers. Anyone who can read a container's labels sees a random directory name beneath the data directory |
| Recorded | `stack_files_read` names the project, the helper container and the reasons files were refused ([Activity events](Reference-Activity-Events-Stacks#files-contexts-and-builds)) |

## Reporting a vulnerability

1. Open the repository at `https://github.com/Sphexi/DockMin` and choose the Security tab.
2. Choose `Report a vulnerability`. The report goes to the repository's private vulnerability reporting, not to a public issue.
3. Fill in the form with:

   | Include | Detail |
   |---|---|
   | Version | The product version and the image tag |
   | Description | What was done and what happened |
   | Reproduction | The steps, or a minimal configuration |
   | Impact | What an attacker gains, and what access they need |

4. Submit the report. GitHub keeps it private and creates no public issue.

- Do not open a public issue for a vulnerability.
- Do not include a real encryption key, credential or archive in a report.

## Subpages

| Page | Content |
|---|---|
| [Archive security](Reference-Security-Archives) | Volume, stack and container export and import, export sealing, what an archive never holds, what it holds in plain text |
| [Stack security](Reference-Security-Stacks) | Stack builds and their residual risk, revealing secret variables, what a Swarm stack discloses |
| [Outbound connection security](Reference-Security-Outbound) | Registry, remote Docker host and object storage connections: secrets, certificates, trust and what leaves the server |
| [Exposure security](Reference-Security-Exposure) | Webhook tokens, terminal sessions, values withheld from standard users, Swarm secrets, automation records |

## See also

- [Access control](Usage-Access-Control)
- [JSON API](Reference-JSON-API)
- [Configuration](Reference-Configuration)
- [Deployment](Reference-Deployment)
- [Encryption](Administration-Encryption)
- [Backups](Administration-Backups)
- [Limits](Reference-Limits)
