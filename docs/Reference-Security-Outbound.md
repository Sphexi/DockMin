Security properties of connections dockmin makes to registries, Git repositories, remote Docker hosts, object storage and notification receivers, and of the credentials it holds for them. Which destinations are contacted and which addresses are refused: [Security](Reference-Security#outbound-contacts).

## Registry connections

| Item | Fact |
|---|---|
| Registry secret | Stored encrypted and never returned to the browser. The secret input is never given a value |
| Derived registry token | Stored encrypted and never shown |
| CA bundle | Stored as PEM certificates and never shown. The set's page shows the subject, issuer, expiry and SHA-256 fingerprint of each certificate. It may hold only certificates, never a private key |
| After a refused submission | The form is rendered again without the secret and without the certificates |
| Logs and errors | Log lines and error messages never contain the secret, the registry token or certificate text |
| Provider settings | Stored unencrypted. A setting whose name contains `secret`, `password`, `token`, `credential` or `private` is refused |
| Trust | The operating system's root certificates plus the set's CA bundle. The minimum TLS version is 1.2. `SSL_CERT_FILE`, `SSL_CERT_DIR` and the proxy variables are not read |
| Verification off | Allowed only for a set with authentication off. Credentials are never sent to a registry whose certificate is not checked. The database and the connection test enforce this |
| Registry tokens | An update check keeps a token in memory until it ends, for one registry, repository and credential set. It is sent only to that registry |
| Connection test | Sends credentials only to the saved registry address and to an `https` token service named in the registry's challenge |
| Update check | Never sends credentials without a verified certificate. Does not read proxy variables |

Connection test:

- Credentials are never sent to a plain-HTTP address and never without a verified certificate.
- A redirect from the token service is not followed.
- A secret is never sent to an address that was not saved.

Reviews that contact registries:

- An adopt everything review sends manifest `HEAD` requests to the address of every credential set granted to the environment, entries with authentication off included. With none granted, no registry is contacted.
- A held adoption review is kept in process memory only, never on disk. It holds the text and secret values of the files each stack would store. No page shows a secret value.

Swarm services:

- Swarm keeps a registry credential with the service and hands it to the nodes that pull the image. Docker does not return it, and dockmin never shows it, stores it in a row, or writes it to a log.
- Deleting a registry credential set does not remove the credential Swarm holds for a service.
- A credential stored with a service is renewed only by `container-updater`, and only for a service bound to an Amazon ECR set. Without a renewal the credential can expire. A service bound to any other provider is never renewed.

## Git repositories

dockmin reads Git repositories for stacks and custom templates ([Stacks from a repository](Usage-Stacks-Git), [Custom templates](Operations-Templates-Custom)).

| Item | Fact |
|---|---|
| Scheme | HTTPS only. Any other scheme is refused (`git_not_https`), at save and on a redirect |
| Address | No user name, password, query or fragment. A credential is never part of an address (`git_userinfo_refused`) |
| Address policy | Applied to every connection when it is made, on every request and every redirect, after the name is resolved. An internal address is refused (`git_address_refused`) unless `DOCKMIN_PERMITTED_INTERNAL_NETWORKS` permits it ([Address policy](Reference-Security#address-policy)) |
| At save | A literal internal address and an internal name are refused |
| Redirects | Followed only on the first request, at most 3. Each target is checked like the first address, and its path must end in `/info/refs`. Later requests are not redirected. Refusals: `git_redirect_refused`, `git_too_many_redirects` |
| Credential | HTTP Basic, with the stored user name or `git`, and the stored token. Sent only to the origin the source names. A redirect to another origin is refused while a token is set |
| Trust | The operating system's root certificates. No CA bundle can be added and verification cannot be switched off. A certificate that is not accepted is `git_tls` |
| Proxies | The proxy variables are not read |
| Responses | Content encodings are refused. Sizes and times are capped ([Git fetches](Reference-Limits-Stacks#git-fetches)) |
| Remote text | Never stored, shown or logged. Server messages are discarded and every refusal has fixed wording |
| Logs | A failed fetch logs `git_fetch_failed` with the code only. The token is scrubbed from every log line while a fetch runs |
| Token at rest | Encrypted, never shown ([Encryption](Administration-Encryption#encryption-at-rest)) |
| Request identity | The user agent is `git/dockmin` |

When a repository is contacted:

| Action | Contact |
|---|---|
| Create a stack from a repository, `Pull from repository` | One fetch by the signed-in user |
| `stack-git-syncer` run | A ref lookup for each Git-backed target of the rule's owner, and a fetch only for a stack that is to be redeployed. A dry run looks up refs only. A pinned stack is not contacted |
| Webhook `sync` call | As a `stack-git-syncer` run, for the named stacks |
| Create a custom template from a repository, `Refresh from the repository` | One fetch by the signed-in user |

Nothing contacts a repository at start, when a page loads, when a template is opened, listed or used, or for `Edit source` and `Detach`. Fetches are limited to 2 at once for a user and 4 for the instance.

## Remote Docker hosts

| Item | Fact |
|---|---|
| Transport | Mutual TLS only. Plain TCP (port 2375) is refused. An unauthenticated Docker socket grants root on the host |
| Server certificate | Verified against the supplied CA certificate only. System roots are not trusted. The minimum TLS version is 1.2 |
| Client key | Encrypted at rest and never shown |
| CA certificate | Never shown |
| Forms | No form field is given a value for the TLS items, and they are never sent back to the browser |
| Upload | Text outside PEM blocks is discarded |
| Daemon trust | Any client holding a certificate signed by the daemon's `tlscacert` has root-equivalent control of the host |
| Events connection | One long-lived Engine events connection per watched environment, at most 128, over the environment's own client. `DOCKMIN_ENGINE_EVENTS=health` limits it to environments with a health automation: [Engine events](Reference-Limits-Environments#engine-events) |
| Local socket environment | Access is access to the Docker host dockmin runs on. A standard user granted it can see its objects but cannot change anything on it. Only administrators can |

Compose invocations against a remote environment:

- The environment's CA, client certificate and decrypted client key are written to the invocation's work directory (directory `0700`, files `0600`).
- The directory is removed when the invocation ends, whether it succeeded, failed or timed out. Anything left by a crash is removed at start.
- The host's certificate is verified against the environment's CA only.
- The Compose process does not inherit the server's environment, receives no proxy variables and receives no registry credentials or credential helper.

## Object storage and exports

| Item | Fact |
|---|---|
| Secret access key | Stored encrypted and never shown |
| CA certificates | Never shown. Only subject, issuer, expiry and fingerprint are. A bundle that holds a private key is refused |
| Client behaviour | Does not follow redirects and does not read proxy environment variables |
| Restore | Reads through the credential of the target the administrator chooses and uses no other credential |
| `activity-log-exporter` | Connects to the configured endpoint of its object storage target only, and only at an address the [address policy](Reference-Security#address-policy) allows |
| Exported log content | Everything the log holds, including attempted usernames, addresses and `detail`. Read access to the bucket gives access to all of it |
| Container and service logs | Exported by `container-log-exporter` without scrubbing. A secret a container prints is in the bucket |

- An `http` endpoint carries the exported log in clear text, and a target with certificate verification off accepts any server at the address. Each client build for either logs `object_storage_plaintext` or `object_storage_tls_unverified`.
- Use a bucket credential that is not an administrator of the storage server. Some servers create a missing bucket when an administrator credential writes to it, so a wrong bucket name goes unnoticed.

## Notification messages

A message goes only to a channel an administrator configured, and only for the event types that channel subscribes to ([Notifications](Administration-Notifications)).

| Sent | When |
|---|---|
| What happened and why, in one or two sentences | Always |
| Names of the object, the environment, the automation and the user who acted | Always, where the event has them |
| Image references, image ids, digests, commit ids | When the event records them |
| Names of the containers, stacks and services a run acted on or failed on | Automation run events |
| The name of a stack variable, never its value | `stack_variable_revealed` |
| Client IP addresses | Sign-in and user events |
| The address of a registry | Registry credential events, in a webhook body |
| Product text of a failure | When the event records it |
| Command output: health check output and command, Docker's start error, Compose progress, the last log lines of a failed dockmin update | Only with [`Include command output`](Administration-Notifications#command-output) on |

| Never sent | Detail |
|---|---|
| Passwords, tokens, keys, variable values | Never recorded in the activity log |
| The name typed at a refused sign-in, linked identities, storage endpoints, file paths, key fingerprints | Kept on the event page ([Values never sent](Administration-Notifications-Messages#values-never-sent)) |
| Container log lines | Never copied into an event |

- Command output is written by the workload. Known secrets in it are redacted before it is stored, but a secret in a form dockmin does not recognise stays readable. Leave `Include command output` off for a receiver that must not get it.
- A new channel includes command output. A channel carried over from a release without the switch does not, until an administrator switches it on.
- An `http` receiver gets the message unencrypted. Email is never sent unencrypted.

## See also

- [Security](Reference-Security)
- [Stacks from a repository](Usage-Stacks-Git)
- [Registries](Administration-Registries)
- [Object storage](Administration-Object-Storage)
- [Environments](Usage-Environments)
- [Notifications](Administration-Notifications)
- [Activity](Administration-Activity)
