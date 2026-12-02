Sign-in from a signed token that a trusted access platform adds to each request. The feature is off until `DOCKMIN_JWT_HEADER` is set.

## Set up sign-in

### How it works

| Item | Value |
|---|---|
| Token | A compact JWS in one request header, named by `DOCKMIN_JWT_HEADER` |
| Verified | Against a key supplied in the configuration, before any claim is read ([Verification](#verification)) |
| Identity | One claim of the token, mapped to a local account that an administrator linked to it ([Linking accounts](#linking-accounts)) |
| Result | A dockmin session of that account, checked against the token on every request ([Sessions](#sessions)) |
| Roles, teams, access | The local account's. Nothing is taken from a claim, groups included |
| Surfaces | Pages and WebSocket handshakes. The `/api` routes never read the header ([JSON API](Reference-JSON-API)) |
| Not supported | OIDC, SAML, LDAP, redirects to the platform, client secrets, discovery documents, userinfo calls |
| Off | With `DOCKMIN_JWT_HEADER` unset, no request reads the header and nothing is fetched |

### Steps

Prerequisites: the platform adds a signed token to each request it forwards, dockmin is reachable only through the platform ([Deployment](#deployment)), and the browser reaches dockmin over HTTPS.

1. Collect the values from the platform: the header name, the issuer (`iss`), the audience (`aud`), the address of its key document or its public key, and the claim that holds the user's identity.
2. Set the variables in the environment of the container:

```bash
DOCKMIN_JWT_HEADER=<header-name>
DOCKMIN_JWT_ISSUER=<issuer>
DOCKMIN_JWT_AUDIENCE=<audience>
DOCKMIN_JWT_JWKS_URL=https://<platform-host>/<key-document-path>
DOCKMIN_JWT_IDENTITY_CLAIM=<claim-path>
```

   Use `DOCKMIN_JWT_KEY_FILE=<path-in-container>` in place of `DOCKMIN_JWT_JWKS_URL` for a key file. Variables reach the container as in [Setting a variable compose.yaml does not pass](Reference-Configuration#variables-passed-by-composeyaml).
3. Recreate the container.
4. Check the start. Success: the container stays up, and the public settings list the method:

```bash
curl -k https://<dockmin-address>:8443/api/settings/public
```

   The answer holds `"authentication_methods":["internal","jwt"]`. Failure: the container exits with status `2` and the `startup_check_failed` line names the check `jwt_settings` and the setting ([Troubleshooting](Troubleshooting-Startup#jwt-settings)).
5. Link each account: open `Users`, open the user, enter the platform's value for the user in `Identity` under `Access platform identity`, and choose `Save identity`. The notice reads `Access platform identity updated.` ([Linking accounts](#linking-accounts)). With `DOCKMIN_JWT_CREATE_USERS` `true`, accounts are created on first sign-in instead ([Just-in-time accounts](#just-in-time-accounts)).
6. Open dockmin through the platform. Success: the session opens as the linked account without a password, and the activity log holds a `login` row with `method` `jwt`. When nobody is signed in, read the `jwt_refused` lines ([Log format](Reference-Log-Format)) and [Troubleshooting](Troubleshooting-Startup#jwt-settings).

## Settings

Types, ranges, defaults and blank-value handling of every access platform variable: [Access platform](Reference-Configuration#access-platform).

- With `DOCKMIN_JWT_HEADER` set, `DOCKMIN_JWT_ISSUER`, `DOCKMIN_JWT_AUDIENCE` and exactly one of `DOCKMIN_JWT_JWKS_URL` and `DOCKMIN_JWT_KEY_FILE` are required.
- `DOCKMIN_JWT_ISSUER`, `DOCKMIN_JWT_AUDIENCE`, `DOCKMIN_JWT_JWKS_URL`, `DOCKMIN_JWT_KEY_FILE` or `DOCKMIN_JWT_CREATE_USERS` set without `DOCKMIN_JWT_HEADER` is refused.
- A configuration that fails these rules, or a key file that is unreadable, empty or holds no usable key, stops the start with exit status `2`. The `startup_check_failed` line names the check `jwt_settings` and the setting ([Troubleshooting](Troubleshooting-Startup#jwt-settings)).
- A dedicated header is preferable to `Authorization`. API tokens travel in `Authorization: Bearer` ([Authentication](Reference-JSON-API#authentication)), so a gateway that overwrites `Authorization` on every request breaks API tokens sent through it. The `Bearer ` prefix is removed from the value whatever the header.
- `DOCKMIN_JWT_USERNAME_CLAIM` defaults to the identity claim. `DOCKMIN_JWT_ALGORITHMS` defaults to `ES256`. `DOCKMIN_JWT_MAX_AGE` defaults to 86,400 seconds.

## Verification

A token is checked in this order. The first failing step refuses it.

| Step | Rule | Reason |
|---|---|---|
| 1 | The header value is at most 8,192 characters | `too_long` |
| 2 | An optional `Bearer ` prefix, in any case, is removed. What remains is exactly three segments of letters, digits, `_` and `-`, separated by `.` | `malformed` |
| 3 | The first segment is at most 1,024 characters and decodes to a JSON object with a string `alg`. `kid`, when present, is a string | `malformed` |
| 4 | `alg` is in `DOCKMIN_JWT_ALGORITHMS`. `none` and every `HS*` are refused whatever the setting | `alg_not_allowed` |
| 5 | A key is chosen by `kid` ([Key selection](#key-selection)) | `unknown_kid`, `kid_required`, `keys_unavailable` |
| 6 | The key's type fits `alg`: P-256 for `ES256`, P-384 for `ES384`, P-521 for `ES512`, RSA for `RS*` and `PS*`, Ed25519 or Ed448 for `EdDSA`. A key that declares an `alg` verifies only that algorithm | `key_type_mismatch` |
| 7 | The signature verifies | `bad_signature` |
| 8 | `iss` equals `DOCKMIN_JWT_ISSUER`. `aud` is or contains `DOCKMIN_JWT_AUDIENCE`. `exp`, `iat`, `iss` and `aud` are present. `exp` is not past, and `nbf`, when present, is not ahead | `bad_issuer`, `bad_audience`, `missing_claim`, `expired`, `not_yet_valid` |
| 9 | `iat` is a number, is not ahead of now, and is not older than `DOCKMIN_JWT_MAX_AGE` | `iat_future`, `too_old`, `malformed` |
| 10 | The identity claim is present and is a string of 1 to 320 characters with no control characters | `identity_missing`, `identity_invalid` |

- The clock skew allowed on `exp`, `nbf` and `iat` is 30 seconds. It is fixed.
- `typ` is not checked. All other claims are ignored.
- The username claim is optional. A missing or invalid one counts as absent and matters only for [just-in-time accounts](#just-in-time-accounts).
- An unexpected error inside the verifier refuses the token with the reason `verifier_error_` followed by the exception's class name. It is logged as `jwt_verifier_failed` (error level, field `reason`), at most one line a minute for each reason.
- A refused token is treated as if the header were absent. Nothing falls back to another method. The reason reaches only the `jwt_refused` log line ([Log format](Reference-Log-Format)); no activity row is written, and no page names it.
- A verified token is remembered in memory by its SHA-256 digest until the earliest of its `exp`, five minutes, and `iat` plus `DOCKMIN_JWT_MAX_AGE`. At most 1,000 are remembered.
- A token value is never logged ([Access platform tokens](Reference-Security#access-platform-tokens)).

### Key selection

| Keys held | Token | Result |
|---|---|---|
| One key | No `kid`, or any `kid` when the key has none | That key |
| One key with a `kid` | A different `kid` | `unknown_kid`, after one refresh when the keys come from a URL |
| Several keys | A `kid` that names one key | That key |
| Several keys | No `kid` | `kid_required` |
| Several keys | A `kid` that names none | `unknown_kid`, after one refresh when the keys come from a URL |
| None usable | Any | `keys_unavailable` |

## Key sources

Exactly one source is configured.

| Source | Content | Read |
|---|---|---|
| `DOCKMIN_JWT_KEY_FILE` | A PEM public key (one key, no `kid`), or a JWKS document | At start. A change needs a restart |
| `DOCKMIN_JWT_JWKS_URL` | A JWKS document | On first need, then as described under [JWKS URL](#jwks-url). Nothing is fetched at start |

Both sources apply the same filter to a JWKS document.

| Entry | Kept |
|---|---|
| `use` | Absent or `sig` |
| `alg` | Absent, or in `DOCKMIN_JWT_ALGORITHMS` |
| `kid` | Absent, or a string of at most 256 characters |
| Key | A public EC, RSA, Ed25519 or Ed448 key. Private and symmetric keys are dropped |
| Count | The first 100 entries are read; at most 20 keys are kept |

### JWKS URL

| Rule | Value |
|---|---|
| Scheme | `https` only |
| Addresses | The outbound [address policy](Reference-Security#address-policy) applies. An internal address is refused unless `DOCKMIN_PERMITTED_INTERNAL_NETWORKS` permits it |
| Redirects | Not followed. Any `3xx` answer fails the fetch |
| Encoding | `Accept-Encoding: identity` is sent. An answer with any other `Content-Encoding` fails the fetch |
| Status | OK (200) only |
| Time | 5 seconds for the whole fetch |
| Size | 64 KiB. A larger `Content-Length`, or a larger body, fails the fetch |
| Certificate | Verified against the operating system's root certificates. `SSL_CERT_FILE` and `SSL_CERT_DIR` are ignored |
| Proxy variables | Not read |
| Document | Must hold at least one key that passes the filter above |

| Timing | Behaviour |
|---|---|
| First fetch | At the first verification after start |
| Refresh | At the next verification once the keys are an hour old |
| Unknown `kid` | A fetch, then the lookup is repeated |
| Rate | At most one fetch attempt every 60 seconds, for refresh and unknown `kid` together. Concurrent verifications share one fetch. An unknown `kid` within 60 seconds of the last attempt is refused without a fetch |
| Failed fetch | The last good keys are kept for at most 24 hours from the fetch that returned them. After that every token is refused with `keys_unavailable` until a fetch succeeds |
| Never fetched | Every token is refused with `keys_unavailable`. The next attempt is at least 60 seconds after the last |

A failed fetch logs `jwks_fetch_failed` with a `reason`: `not_https`, `redirect`, `status`, `content_encoding`, `too_large`, `timeout`, `address_refused`, `tls`, `network`, `invalid_document` or `no_usable_keys`. The URL is not logged.

## Linking accounts

An account signs in through the platform only when an administrator linked it to an identity. A username is never matched against the identity.

| Item | Value |
|---|---|
| Where | The user's page, section `Access platform identity`. Shown while the feature is on, and for any user that has an identity |
| Field | `Identity`: the value of the identity claim in the platform's token, such as an email address |
| Rule | 1 to 320 characters, no control characters. Unique across accounts, ignoring ASCII case |
| Comparison | The token's identity claim is compared with the linked identity ignoring ASCII case. The claim must be one the platform treats case-insensitively: an email address, or a username from a provider that does |
| Blank | Unlinks the account |
| Who | Administrators only. Notice `Access platform identity updated.` |
| Same value | Writes no row |
| Taken | `That identity is linked to another account.` |
| Recorded | The value is not a secret and is recorded in the activity log ([Users and access](Reference-Activity-Events-Usage#users-and-access)) |
| Effect on sessions | A platform session of the user ends at its next request when the token no longer maps to the user ([Binding](#binding)) |
| User page | An account with an identity shows `Signs in through the access platform as <identity>`. A user without one shows `Not linked.` |
| Administrators | A linked administrator signs in through the platform like any other account. The role is the account's, never a claim's |

A verified identity with no linked account is refused with the reason `jwt_unlinked` unless [just-in-time accounts](#just-in-time-accounts) are on. A linked account that is disabled is refused with `jwt_account_disabled`. The caller is not signed in in either case.

## Just-in-time accounts

`DOCKMIN_JWT_CREATE_USERS=true` creates an account for a verified identity that no account is linked to.

| Item | Value |
|---|---|
| Role | `standard`. Never an administrator |
| Username | The username claim, which defaults to the identity claim. It must match `[A-Za-z0-9][A-Za-z0-9._@-]{2,63}`. A failing value is refused with `jwt_username_invalid`. A name another account has, ignoring case, is refused with `jwt_username_taken` |
| Link | The identity is set on the new account |
| Password | An Argon2id hash of 32 random bytes that are discarded. No password signs in. The account cannot open a reveal window until an administrator sets a password ([Reveal a secret variable](Usage-Stacks-Variables-and-Files#reveal-a-secret-variable)) |
| Access | None until an administrator grants it ([Authorisation model](Usage-Access-Control#authorisation-model)) |
| After | The sign-in proceeds as for a linked account |

## Sessions

### Exchange

dockmin opens a session when all of these hold.

| Condition | Value |
|---|---|
| Route | A page route. Not `/api`, not the setup page, the health and readiness routes or the icon, and not a webhook call |
| Method | `GET`. A request with any other method is never exchanged |
| Session | The request carries no valid session cookie |
| Marker | The cookie `dockmin_signed_out` is absent ([Sign-out](#sign-out)) |
| Token | The header carries a token that verifies |
| Account | The identity is linked to an enabled account, or [just-in-time accounts](#just-in-time-accounts) are on and create one |

| The exchange | Detail |
|---|---|
| Session | A new session with the sign-in method `jwt`. Lifetime and idle timeout are those of password sessions ([Configuration](Reference-Configuration#accounts-and-sessions)) |
| Cookies | The session cookie is set on the response to the request that exchanged. The CSRF token is replaced |
| Request | Proceeds as the account |
| Last sign-in | Updated, as for a password sign-in |
| Recorded | A successful `login` row with `method` `jwt` |
| Refused | Recorded once per token. The caller stays signed out |

A request whose session cookie belongs to a password session ignores the header.

| Concurrent requests | Detail |
|---|---|
| Same browser | Requests with the same token, client address and user agent that arrive without a session cookie share one session, and one `login` row is written |
| Reuse | The session is shared for 5 seconds after it opens. Before each reuse it is checked active, and the request proceeds with the account's current role |
| Different browser | A different address or user agent opens its own session |
| Refused | A refusal is not shared |
| Limit | At most 1,000 sessions are held for sharing |

### Binding

Every request on a `jwt` session, page routes and WebSocket handshakes alike, must carry a token that verifies to the session's account.

| Ending | Cause |
|---|---|
| `platform_assertion_ended` | The header is absent, or its token is refused |
| `platform_identity_changed` | The token verifies to an identity that is not linked to the session's account: another account's, an unlinked identity, or a link that was changed or cleared |

| When a session ends | Detail |
|---|---|
| Session | Deleted |
| Recorded | A `logout` row, actor the account, with `reason`, `method` and `address` |
| The request | Handled as if no session existed |
| Cookie | The session cookie is cleared in the response, unless the same response opens a new session |
| New session | A `GET` that carries a verified token for another linked, enabled account opens a session for that account in the same request |
| After | A `POST` with no session answers as for any signed-out caller |

A WebSocket handshake is bound the same way. It never opens a session from the header alone.

Revocation at the platform takes effect at the next request: the token stops arriving or stops verifying, and the session ends.

## Sign-out

Signing out ends the session as for any user. For a `jwt` session it also sets a marker cookie.

| Item | Value |
|---|---|
| Cookie | `dockmin_signed_out` |
| Attributes | No expiry: it ends with the browser session. Other attributes: [Cookies](Reference-Security#cookies) |
| While present | No request is exchanged, so the browser stays signed out. A password session sets no marker |
| Login page | `Continue as <username>` is offered when the current token verifies to a linked, enabled account |
| `Continue as` | Verifies the current token, ends the caller's current session if there is one (reason `session_replaced`), opens the session, clears the marker and sets the cookies |
| `Continue as` while the instance is offline for a restore or re-key | Admitted, and no account is created |
| No account | The login page shows `The access platform did not identify an account that can sign in here.` |

## Password sign-in

| `DOCKMIN_JWT_PASSWORD_SIGN_IN` | Behaviour |
|---|---|
| `all` | Every account may sign in with a password |
| `administrators` | A standard user's password sign-in is refused while the feature is on. Administrators sign in with a password as before |

- The refusal is recorded as a failed `login` with the reason `password_sign_in_disabled`. It is judged after the password verifies, so a wrong password still reads `bad_password`.
- With `administrators`, a standard user's existing password session ends at its next request. The `logout` row carries the reason `password_sign_in_disabled` and `method` `password`.
- Administrators can always sign in with a password. It is the way in when the platform or its keys are unavailable.
- The first administrator is created on the setup page as without the feature ([Start dockmin](Getting-Started-Quick-Start#start-dockmin)).
- A password sign-in that fails still counts toward the [sign-in lock](Usage-Teams-and-Users#sign-in-lock). A refused token does not.

## Deployment

| Requirement | Detail |
|---|---|
| Reachability | dockmin is reachable only through the platform. Block every other path to the listeners: bind or publish only on the platform's network, or firewall other sources |
| Transport | The platform reaches dockmin over HTTPS, or over a network no other host shares. The header is a bearer credential |
| Header | The platform sets the header on every request it forwards, and the header is named in `DOCKMIN_JWT_HEADER` |
| Cookies | The browser reaches dockmin over HTTPS. `DOCKMIN_COOKIE_SECURE` stays at its default ([Cookies](Reference-Security#cookies)) |
| Proxy | The platform is a reverse proxy. Client addresses and the scheme follow [Trusted proxy and headers](Getting-Started-Installation-Reverse-Proxy#trusted-proxy-and-headers) |
| Clock | The host clock is within the 30 seconds of skew that `exp`, `nbf` and `iat` allow |
| Header from elsewhere | A header that no key signed is refused. A header a client forges costs nothing but a `jwt_refused` line |

### Token replay

| Item | Detail |
|---|---|
| Replay | A token a third party captured works against dockmin when presented directly to it, until `exp` or `DOCKMIN_JWT_MAX_AGE` after `iat`, whichever comes first |
| Cause | dockmin cannot tell which peer sent the header. Uvicorn replaces the peer address with the forwarded one for trusted proxies |
| Limits | Reachability only through the platform. A shorter `DOCKMIN_JWT_MAX_AGE`. HTTPS between the platform and dockmin |
| Ending a stolen session | Disable the account, or clear its identity: the session ends at its next request |

## Twingate

The values below are those of Twingate's published guides for web applications.

| Item | Value |
|---|---|
| Component | The Twingate Gateway adds the token to each request. The Controller signs it |
| Header | Configurable: a header name and a value template. Use `X-Twingate-Jwt` with the value `{{jwt}}` |
| JOSE header | `alg` `ES256`, `typ` `GAT`, `kid` |
| Claims used | `iss`, `aud` (the Twingate network name), `exp`, `iat`. The identity is under `user`: `user.email`, `user.username` or `user.id` |
| Claims not sent | `sub`. `nbf` is not documented |
| Keys | `https://<tenant>.twingate.com/api/v1/jwk/ec` |
| Not used | The plain headers `X-Twingate-User` and `X-Twingate-Groups`: they are not signed |

```bash
DOCKMIN_JWT_HEADER=X-Twingate-Jwt
DOCKMIN_JWT_ISSUER=twingate
DOCKMIN_JWT_AUDIENCE=<network-name>
DOCKMIN_JWT_JWKS_URL=https://<tenant>.twingate.com/api/v1/jwk/ec
DOCKMIN_JWT_IDENTITY_CLAIM=user.email
```

- `DOCKMIN_JWT_ALGORITHMS` stays at `ES256`.
- `DOCKMIN_JWT_IDENTITY_CLAIM=user.username` links accounts by Twingate username instead of email.
- `twingate` as the issuer and the network name as the audience are the values in Twingate's guides. Confirm both against a token the Gateway sends. A mismatch shows as `bad_issuer` or `bad_audience` in `jwt_refused`.
- The linked `Identity` of an account is the claim's value, such as `ana@example.com`.
- The JWKS host is public. `DOCKMIN_PERMITTED_INTERNAL_NETWORKS` is needed only when the name resolves to an internal address.
- Twingate documents no key rotation schedule. A new `kid` is picked up by the first request that names it ([JWKS URL](#jwks-url)).

## See also

- [Teams and users](Usage-Teams-and-Users)
- [Access control](Usage-Access-Control)
- [Access platform settings](Reference-Configuration#access-platform)
- [Access platform tokens](Reference-Security#access-platform-tokens)
- [Startup troubleshooting: JWT settings](Troubleshooting-Startup#jwt-settings)
- [Activity events: users and access](Reference-Activity-Events-Usage#users-and-access)
