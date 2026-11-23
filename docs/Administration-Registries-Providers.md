Each registry credential set uses one of six providers. The provider decides the address rule, the settings, the field labels and the TLS options. Fields common to all providers: [Registries](Administration-Registries#fields).

## Docker Hub

| Item | Value |
|---|---|
| Address | Fixed: `docker.io`. Contacted at `registry-1.docker.io` |
| Settings | None |
| Authentication | Optional |
| User name label | `Docker Hub user name` |
| Secret label | `Access token`: a personal access token, not the account password |
| TLS options | None. Docker Hub certificates are always verified |
| Secret kind | Static |

## GitHub Container Registry

| Item | Value |
|---|---|
| Address | Fixed: `ghcr.io` |
| Settings | `GitHub organisation` (optional), `Pull images under the organisation` (checkbox, default off) |
| Authentication | Optional |
| User name label | `GitHub user name` |
| Secret label | `Personal access token`: a classic personal access token with the `read:packages` scope |
| TLS options | None. ghcr.io certificates are always verified |
| Secret kind | Static |

| Setting | Accepted values |
|---|---|
| `GitHub organisation` | A GitHub name: at most 39 characters, letters, digits and hyphens, starting with a letter or digit, no hyphen at the end or next to another hyphen |
| `Pull images under the organisation` | Requires an organisation |

## Azure Container Registry

| Item | Value |
|---|---|
| Address | Editable, no default. Example: `myregistry.azurecr.io` |
| Settings | None |
| Authentication | Optional |
| User name label | `Token name or service principal ID` |
| Secret label | `Token password or service principal secret` |
| TLS options | None. Azure registry certificates are always verified |
| Secret kind | Static |

## GitLab Container Registry

| Item | Value |
|---|---|
| Address | Editable. Default: `registry.gitlab.com` |
| Settings | `GitLab instance URL`, `Project ID` (optional), `Project path` (optional) |
| Authentication | Optional |
| User name label | `User name or deploy token name` |
| Secret label | `Personal access token or deploy token`, with the `read_registry` scope |
| TLS options | Verification toggle and CA bundle |
| Secret kind | Static |

| Setting | Accepted values |
|---|---|
| `GitLab instance URL` | Default `https://gitlab.com`. An `https` address of at most 256 ASCII characters: a host, an optional port, an optional path of letters, digits, `.`, `_`, `~`, `-`. No credentials, query or fragment. A trailing `/` is removed |
| `Project ID` | Positive integer, at most 9007199254740991 |
| `Project path` | `group/project` or deeper. At least two segments, at most 512 characters in total. A segment starts with a letter, digit or `_`, then letters, digits, `_`, `.`, `-`, at most 255 characters |

## Amazon ECR

| Item | Value |
|---|---|
| Address | Editable, no default. `123456789012.dkr.ecr.<region>.amazonaws.com`, ending `.amazonaws.com.cn` in a `cn-` region |
| Settings | `AWS region` (required) |
| Authentication | Always on. Anonymous is refused |
| User name label | `Access key ID` |
| Secret label | `Secret access key` |
| TLS options | None. The ECR endpoint and registry certificates are always verified |
| Secret kind | Derived ([Amazon ECR tokens](#amazon-ecr-tokens)) |

| Rule | Value |
|---|---|
| `AWS region` | At most 32 characters: two lower-case letters, one or more `-word` groups, a number of one or two digits, as in `eu-west-2` |
| Address and region | The address is 12 digits, `.dkr.ecr.`, the region and `.amazonaws.com`. The region in the address must equal `AWS region`. A `cn-` region requires the `.amazonaws.com.cn` form, and any other region refuses it |
| User name | `AKIA` followed by 16 uppercase letters or digits. Temporary access keys are refused |

## Custom registry

| Item | Value |
|---|---|
| Address | Editable, no default. Example: `registry.example.com:5000` |
| Settings | None |
| Authentication | Optional |
| User name label | `User name` |
| Secret label | `Password or token` |
| TLS options | Verification toggle and CA bundle, as for GitLab |
| Secret kind | Static |

Any registry that serves the Docker registry v2 API over HTTPS. A custom set with the address `docker.io` is contacted at `registry-1.docker.io`.

## Provider settings

- Settings other than the chosen provider's are discarded.
- Settings are stored unencrypted. A setting whose name contains `secret`, `password`, `token`, `credential` or `private` is refused.
- Choosing another provider resets the address and the provider settings to the new provider's defaults. On an edit it also requires the secret again.
- Stored settings are shown on the set's page.
- Pulls, update checks and the connection test use the registry address. No connection reads `GitHub organisation`, `Pull images under the organisation`, `GitLab instance URL`, `Project ID` or `Project path`.
- A change to `GitLab instance URL` or `AWS region` requires the secret again ([Editing](Administration-Registries#editing)).

Refusal texts: [Registry connection test](Troubleshooting-Images-and-Registries#registry-connection-test).

## TLS and CA bundle

| Item | Behaviour |
|---|---|
| Trust | The operating system's root certificates, plus the set's CA bundle when one is stored. The bundle is added to the roots and does not replace them |
| Minimum version | TLS 1.2 |
| `SSL_CERT_FILE`, `SSL_CERT_DIR` | Not read |
| Proxy variables (`HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, `NO_PROXY`) | Not read. Connections are direct |
| Options per provider | GitLab and custom: verification toggle and CA bundle. Every other provider: always verified, no bundle |

Operating system roots are taken from the TLS library's default file or directory when it exists. If neither exists, `/etc/ssl/certs/ca-certificates.crt` and then `/etc/pki/tls/certs/ca-bundle.crt` are tried. With none, every verified connection fails ([Registry connections](Administration-Registries#registry-connections)).

### CA bundle

| Rule | Value |
|---|---|
| Content | PEM `CERTIFICATE` blocks only. A private key or any other block type is refused |
| Count | At most 10 certificates |
| Size | At most 64 KiB, pasted or uploaded. A chosen file replaces pasted text. A file that is not UTF-8 text is refused |
| Validity | Each certificate is currently valid. Expired and not-yet-valid certificates are refused with the date |
| CA flag | Not required. A self-signed server certificate is accepted as a trust anchor |
| Loadable | The bundle must load into the TLS library together with the system roots |
| Text outside PEM blocks | Discarded |
| With verification off | A bundle is refused |

- On an edit, empty bundle input keeps the stored bundle. `Remove the stored CA certificates` deletes it.
- A stored certificate expiring within 30 days is marked `Expires soon`. After expiry it is marked `Expired`.

Refusal texts: [Registry connection test](Troubleshooting-Images-and-Registries#registry-connection-test).

### Turning verification off

| Rule | Value |
|---|---|
| Providers | GitLab and custom only |
| Authentication | Must be off. Credentials are never sent to a registry whose certificate is not checked |
| Enforcement | Also enforced by the database, and by the connection test, which refuses credentials without verification |

Supply the registry's certificate as a bundle instead when the registry needs a login.

Where an unverified set is marked:

| Place | Mark |
|---|---|
| List | `TLS not verified` badge beside the name |
| Set's page | Panel `Certificate verification is off.` The Certificate verification entry shows the same badge |
| Form | Warning beside the toggle |
| Connection test | Server certificate stage `Skipped`: `The certificate was not checked: verification is turned off for this set.` |

## Amazon ECR tokens

An ECR set stores a long-lived IAM access key. Each use exchanges it for a short-lived registry token.

| Item | Value |
|---|---|
| Credentials | IAM user access key ID as the user name, secret access key as the secret. Long-lived keys only (`AKIA…`). Temporary keys are refused |
| Permission | The key's IAM policy must allow `ecr:GetAuthorizationToken` |
| Exchange | A signed (AWS Signature Version 4) `GetAuthorizationToken` request to `https://api.ecr.<region>.amazonaws.com/` (`api.ecr.<region>.amazonaws.com.cn` in `cn-` regions) |
| Exchange connection | Certificates verified against the operating system roots. Redirects not followed. Proxy variables not read |
| Token lifetime | The expiry AWS reports, capped at 12 hours from the exchange |
| Cache | The token is stored encrypted on the set, with its expiry and refresh time |
| Shown | `Registry token` section of the set's page: `Cached token` (`None yet`, `Valid`, `Expired`), `Expires`, `Last refreshed`. The token itself is never shown |

### Refresh

| Rule | Value |
|---|---|
| When | At use, when a token is needed. No timer runs |
| Threshold | The cached token is refreshed when its remaining validity is at or below the smaller of 1 hour and half of its lifetime |
| Swarm service credential renewal | A [renewal](Operations-Automation-Container-Updater-Swarm#credential-renewal-for-swarm-services) needs a token with at least the longer of the job's period between runs and 6 hours of validity left, at most the token's lifetime less 1 hour. A cached token with less is replaced |
| No token cached | A token is requested |
| Concurrency | One exchange at a time per set |
| Edit of the set | The cached token is deleted |
| Edit during an exchange | The result is discarded and the exchange repeated, at most 2 attempts |
| Database busy | The new token is used but not cached |

### Failures

| Rule | Value |
|---|---|
| Retry | A failed exchange is not repeated for 60 seconds. Requests inside that window fail at once with the earlier failure |
| Cached token still valid | It is used when a refresh fails |
| No valid cached token | The set cannot be used |
| Success | Clears the failure |

Messages: [Amazon ECR](Troubleshooting-Images-and-Registries#amazon-ecr).

## See also

- [Registries](Administration-Registries)
- [Connection test](Administration-Registries-Connection-Test)
- [Registry access](Administration-Registries-Access)
- [Address policy](Reference-Security#address-policy)
- [Registry and image troubleshooting](Troubleshooting-Images-and-Registries)
