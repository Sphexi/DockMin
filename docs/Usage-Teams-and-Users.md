Users, accounts, sessions, API tokens, the sign-in lock and teams. Roles and what each role may reach: [Access control](Usage-Access-Control#roles).

## Users

The sidebar group `Teams and users` holds `Teams` for every role and `Users` for administrators. The user menu in the top bar holds `Account` and `Sign out`.

| Page | Administrators | Standard users |
|---|---|---|
| Teams | Every team | The teams they belong to |
| New team | Yes | Refused |
| Team | Every team | A team they belong to; any other team is not found |
| Users, New user, User | Yes | Refused |
| Your account | Yes | Yes |
| API tokens (`/account/tokens`) | Yes | Yes |

### Create a user

Administrators only.

1. Open `Users` in the sidebar and choose `New user`.
2. Enter `Username`.
3. Enter `Initial password`. The help text under the field states the rule in force.
4. Choose a `Role`: `administrator` or `standard`. The default is `standard`.
5. Choose `Create user`.
6. The page of the new user opens. The account is enabled and has no access to any environment until a grant is made ([Access](Usage-Environments#access)). The new user changes the password on `Your account`.

A refused field shows its message beside the field ([User fields](#user-fields)).

### User fields

| Field | Rule | Refusal |
|---|---|---|
| `Username` | 3 to 64 characters from letters, digits, `.`, `_`, `@` and `-`, starting with a letter or digit. Unique, ignoring ASCII case | `Use 3 to 64 letters, digits, dots, hyphens, underscores or at signs, starting with a letter or digit.` `That username is taken.` |
| `Initial password`, `New password` | At least `DOCKMIN_PASSWORD_MIN_LENGTH` characters (default 12, range 8 to 128), at most 1,024. Not equal to the username, ignoring case | `Use at least N characters.` `Use at most 1024 characters.` `The password must not be the same as the username.` Several refusals are joined in one message |
| `Initial password`, `New password`, with `DOCKMIN_PASSWORD_REQUIRED_CLASSES` above 0 | At least that many of lower case, upper case, digits and symbols | `Mix at least N of: lower case, upper case, digits, symbols.` |
| `Role` | `administrator` or `standard` | `Choose administrator or standard.` |
| `Identity` | Shown while access platform sign-in is on or the user has an identity: 1 to 320 characters without control characters. Unique ignoring ASCII case ([Linking accounts](Usage-Teams-and-Users-Access-Platform#linking-accounts)) | `Use 1 to 320 characters without control codes.` `That identity is linked to another account.` |

Passwords are stored as Argon2id hashes. The cost settings are in [Configuration](Reference-Configuration#accounts-and-sessions).

### User page

The page opens from `Users`. It shows `Status` (`Enabled` or `Disabled`, with `You` on the viewer's own account), `Role`, `Created`, `Last sign-in` (`Never` until a sign-in) and `Active sessions`. Sections in order:

| Section | Content |
|---|---|
| `Access` | `Disable user` while enabled; `Enable user` while disabled |
| `Sign-in lock` | Present only while the account is locked: `Failed sign-in attempts have locked this account.` with the wait and `Lift the lock` ([Sign-in lock](#sign-in-lock)) |
| `Profile` | `Username` and `Role`, saved with `Save changes` |
| `Access platform identity` | Present while access platform sign-in is on or the user has an identity ([Linking accounts](Usage-Teams-and-Users-Access-Platform#linking-accounts)) |
| `Reset password` | `New password`, saved with `Reset password` |
| `Sessions` | `End all sessions` |
| `API tokens` | The user's tokens ([Token list of another user](#token-list-of-another-user)) |
| `Delete` | `Delete user` |

![User page of the signed-in administrator](images/Usage-Teams-and-Users-1.webp)

## Manage a user

### Change a username or role

1. Open the user's page and edit `Username` or `Role` under `Profile`.
2. Choose `Save changes`. The notice reads `User updated.`

- A role change applies to the next request of every session and API token of the user.
- A change of role ends the reveal window of every session of the user ([Sessions and tokens](#sessions-and-tokens)).
- Demoting an administrator is refused when no other enabled administrator remains: `This is the last administrator who can sign in, so it cannot be demoted, disabled or deleted.`

### Disable and enable

| Action | Confirmation | Effect |
|---|---|---|
| `Disable user` | `Disable this user?`: `This ends every session and blocks sign-in. The account and its history stay.` Names the user. On the viewer's own account the section adds `This is your own account, so you will be signed out.` | Ends every session. Sign-in is refused. History stays |
| `Enable user` | None | The account can sign in again |

- Disabling the last enabled administrator is refused with the message above.
- A disabled account cannot be named in an environment grant or added to a team.

### Deleting a user

| Item | Value |
|---|---|
| Who | Administrators, on the user's page |
| Allowed | An account that has never acted. An account with recorded activity can only be disabled: `This user has recorded activity and cannot be deleted. Disable the account instead.` |
| Last administrator | Refused: `The last administrator cannot be deleted.` An enabled administrator is also refused when no other enabled administrator remains |
| Confirmation | The dialog `Delete this user?` names the user: `This permanently removes the account.` |
| Binding | The form carries the username that was shown. If the username changed meanwhile, nothing is deleted: `The account changed since you reviewed it; nothing was deleted.` |
| Result | The user list opens |

### Reset a password

1. Open the user's page, enter `New password` under `Reset password`, and choose `Reset password`.
2. The notice reads `Password reset. Their sessions were ended and their API tokens and webhook URLs revoked.`

A refused password shows its message beside the field. The password is checked against the rules in [User fields](#user-fields). The effect on sessions and credentials: [Sessions and tokens](#sessions-and-tokens).

## Your account

`Your account` holds two forms for the signed-in user. The page header links `API tokens`.

| Form | Fields | Result |
|---|---|---|
| `Profile` | `Username` | `Save profile`: `Profile updated.` Same rules as [User fields](#user-fields) |
| `Password` | `Current password`, `New password`, `Confirm new password` | `Change password`: `Password changed. Your other sessions have been signed out and your API tokens and webhook URLs revoked.` |

| Refusal | Field | Message |
|---|---|---|
| Wrong current password | `Current password` | `The current password is incorrect.` |
| Account locked | `Current password` | `Too many failed attempts. Try again later.` The password is not changed |
| Confirmation differs | `Confirm new password` | `The passwords do not match.` |
| New password breaks a rule | `New password` | The messages of [User fields](#user-fields) |

## Sessions and tokens

| Action | Sessions | API tokens | Webhook URLs |
|---|---|---|---|
| User changes own password | Every other session of the user ends; the current one stays | Every token of the user is revoked | Every active webhook URL of the user is revoked |
| Administrator resets a password | Every session of the user ends | Every token of the user is revoked | Every active webhook URL of the user is revoked |
| Administrator ends a user's sessions (`End all sessions`, confirmation `End all sessions?`) | Every session of the user ends | Every token of the user is revoked | Every active webhook URL of the user is revoked |
| Administrator disables an account | Every session of the user ends | Kept, and refused while the account is disabled | Kept, and not found while the account is disabled |
| Administrator enables an account | None | Tokens not revoked or expired work again | Active URLs work again |
| Administrator links, changes or clears an access platform identity | Access platform sessions of the user end at their next request, when the token no longer maps to the user | None | None |
| User revokes one of their tokens (confirmation `Revoke this token?`) | None | That token | None |
| Administrator revokes one token of a user (confirmation `Revoke this token?`) | None | That token | None |

- Revoked webhook URLs are the active URLs of the webhooks the user owns. They then show `Revoked by account recovery`. Only the owner can issue a new URL, by rotating it ([Account recovery](Operations-Webhooks#account-recovery)). The revocation and the password or session change happen in one transaction.
- `End all sessions` answers `Ended N session(s) and revoked the user's API tokens and webhook URLs.`
- A revoked token fails authentication from its next request.
- A change of a user's password, a reset of it, a change of the user's role, and disabling or enabling the account each end the reveal window of every session of the user, which stays signed in ([Reveal a secret variable](Usage-Stacks-Variables-and-Files#reveal-a-secret-variable)). A password sign-in that stores a rehashed password does the same for the user's other sessions.
- A token's `Revoke` button opens a confirmation that names the token's label and prefix. Nothing is revoked until `Revoke token` is confirmed: `A revoked token stops working on its next request. It cannot be restored; create another to replace it.`
- Session lifetime and idle timeout: `DOCKMIN_SESSION_LIFETIME` and `DOCKMIN_SESSION_IDLE_TIMEOUT` ([Configuration](Reference-Configuration#accounts-and-sessions)).

## API tokens

Every signed-in user creates tokens at `/account/tokens`, for themselves. An administrator cannot create a token for another user. The JSON API side is in [Tokens](Reference-JSON-API#tokens).

### Create a token

1. Open `Account` in the user menu and choose `API tokens`.
2. Under `Create a token`, enter `Label` and, optionally, `Expires after (days)`.
3. Choose `Create token`.
4. The page shows `Copy your new token now` with the value. Copy it before leaving the page: the value is shown once and cannot be recovered.
5. Send it as `Authorization: Bearer <token>` ([Authentication](Reference-JSON-API#authentication)).

| Item | Value |
|---|---|
| Label | 1 to 64 printable characters. Unique among the user's tokens: `You already have a token with that label.` Refusal for the form: `Use 1 to 64 printable characters.` |
| Expiry | A whole number of days from 1 to 3650, or blank for none. A token with none does not expire. Refusal: `Use a whole number of days from 1 to 3650.` |
| Value | `dkm_`, 8 letters or digits, `_`, then 43 URL-safe characters. Shown once, on the page that creates it. Only a SHA-256 hash is stored |
| Acts as | The user, with the user's role and access. Read on the `/api` routes only: a token opens no page and no WebSocket |
| Checked | At every request, from the database: a revocation, an expiry, a disabled account and a changed role take effect on the next request |
| Last used | Updated at most once a minute |
| Status | `Active`, `Expired` or `Revoked` |
| Columns | `Label`, `Token` (the prefix), `Created`, `Last used`, `Expires`, `Status`, `Actions` |

The page `API tokens` states: `A token stops working when you or an administrator changes your password or ends your sessions.`

### Token list of another user

| Item | Value |
|---|---|
| Who | Administrators, on the user's page, section `API tokens` |
| Shows | Label, token prefix, created, last used, expires, status. Never the value |
| Revoke | `Revoke` on the token's row, after the confirmation. A token that is not that user's is not found. Revoking a token that is already revoked records nothing. Notice `Token revoked.` |

## Sign-in lock

| Item | Value |
|---|---|
| Failures that lock a username | `DOCKMIN_LOGIN_MAX_FAILURES`, default 5 |
| Window and lock time | `DOCKMIN_LOGIN_LOCKOUT_WINDOW`, default 15 minutes |
| Lock by address | Refused only when `DOCKMIN_TRUSTED_PROXIES` is set or `DOCKMIN_DIRECT_CLIENTS` is `true`. Otherwise failures are counted by address and refuse nothing ([Trusted proxy and headers](Getting-Started-Installation-Reverse-Proxy#trusted-proxy-and-headers)) |
| Counted | A wrong password at sign-in, a wrong current password on the change-password form, and a wrong password on the reveal form of a secret stack variable |
| Not counted | A token from an access platform that is refused or names no account |
| Sign-in while locked | Refused with the header `Retry-After` and the message `Too many failed attempts. Try again later.` |
| Change-password form, while locked | Refused on the field `Current password`: `Too many failed attempts. Try again later.` The password is not changed |
| Change-password form, wrong password | `The current password is incorrect.` |
| Reveal form, while locked or with a wrong password | Refused on the field `password` with the same two texts |
| Lifting a lock | An administrator, on the user's page, or the command in [Unlock an account](#unlock-an-account) |

A successful sign-in clears the username's failures and takes back the address's count of that attempt.

### Sign-in refusals

The sign-in page answers `Invalid username or password.` whatever the cause. The failed `login` row in the activity log records the cause in `reason`: `unknown_user`, `bad_password`, `account_disabled`, `password_sign_in_disabled`, `locked_out`, `server_busy` or `commit_failed` ([Users and access](Reference-Activity-Events-Usage#users-and-access)).

- `account_disabled` is judged after the password verifies.
- `password_sign_in_disabled` applies to a standard user while `DOCKMIN_JWT_PASSWORD_SIGN_IN` is `administrators` ([Password sign-in](Usage-Teams-and-Users-Access-Platform#password-sign-in)).
- `server_busy` means password hashing was at capacity. The attempt is not counted.

### Lift a lock from the user page

1. Open the locked user's page. The section `Sign-in lock` reads `Failed sign-in attempts have locked this account.` with the time left.
2. Choose `Lift the lock`. The notice reads `Sign-in lock lifted.`, or `This account was not locked.` when the lock had ended.

The button lifts the lock on the username. A lock held on a client address is lifted by the command below.

### Unlock an account

Use when no administrator can sign in. Run it inside the container.

1. For a container named `dockmin`, started with `docker run`:

```bash
docker exec dockmin python -m app clear-lockout <username-or-address>
```

With Compose:

```bash
docker compose exec dockmin python -m app clear-lockout <username-or-address>
```

2. Read the output. Success: `lifted N lock(s)`. When nothing was held on that subject: `no lock was held on that subject`. When the data directory holds no database: `no database at <path>` and exit status 2.
3. A lock is also held on the client address when dockmin serves HTTPS itself or trusts a proxy. Clearing the username alone leaves a sign-in refused. Run the command once for the username and once for the address. The `login_refused` log line carries the `address`.

The command lifts any lock held on that username or that address and records `lockout_cleared` in the activity log: actor `anonymous`, detail `source` `operator_command` and `subject`.

## Teams

| Item | Value |
|---|---|
| Name | 1 to 64 printable characters, unique ignoring ASCII case: `Use 1 to 64 printable characters.` `That team name is taken.` |
| Create | Administrators: `New team` on the `Teams` page, field `Team name`, `Create team`. `Team created.` The team page opens |
| Rename | Administrators: `Rename`, `Save name`. `Team renamed.` |
| Delete | Administrators. The dialog `Delete this team?` names the team and states that its memberships and the access grants made to it are removed. The users keep their accounts |
| Delete binding | The form carries the team name that was shown. If the team was renamed meanwhile, nothing is deleted: `The team changed since you reviewed it; nothing was deleted.` |
| List | Columns `Team` and `Created`. An administrator sees every team; anyone else sees the teams they belong to. Empty for a standard user: `You are not a member of any team yet. Ask an administrator to add you to one.` |
| Team page | `Created` and the roster `Members of <team>` with `Member`, `Role` (`Leader` or `Member`), `Joined` and, for those who manage members, `Actions` |

![Team page with a leader and the Add a member form](images/Usage-Teams-and-Users-2.webp)

### Members and leaders

| Action | Who | Detail |
|---|---|---|
| Add a member | An administrator, or a leader of this team | `Add a member`: `Username` (an enabled account) and, for administrators only, `Appoint as team leader`. `Added <username> to the team.` |
| Remove a member | An administrator, or a leader for a member who is not a leader | `Remove <username>` opens the dialog `Remove this member?`: `This removes the member from the team and the access they have through it.` and the username. Nothing changes until `Remove member` is confirmed. `Member removed.` |
| Appoint or dismiss a leader | Administrators | `Make leader` or `Remove as leader` on the member's row. `Leader appointed.` or `Leader dismissed.` |

| Refusal | Message |
|---|---|
| Name is not an enabled account | `No enabled user has that name.` |
| Already a member | `That user is already a member.` |
| Removing or changing someone who is not a member | `That user is not a member of this team.` |
| A leader appoints a leader, or removes a leader | Refused: only an administrator can appoint or remove a team leader |
| A member who is not a leader changes membership | Refused: only a team leader can change membership |

- A grant to a team reaches every member. Leaving a team removes the access held through it.
- The team page tells a member who is not a leader `Only a team leader or an administrator can change who belongs to this team.` and a leader `You lead this team, so you can add and remove members. Only an administrator can appoint or remove a leader.`
- A role change takes effect on the next request. A team leader's rights apply to the team they lead only.

## Related settings

| Setting | Effect here |
|---|---|
| `DOCKMIN_PASSWORD_MIN_LENGTH`, `DOCKMIN_PASSWORD_REQUIRED_CLASSES` | Password rules |
| `DOCKMIN_LOGIN_MAX_FAILURES`, `DOCKMIN_LOGIN_LOCKOUT_WINDOW` | [Sign-in lock](#sign-in-lock) |
| `DOCKMIN_SESSION_LIFETIME`, `DOCKMIN_SESSION_IDLE_TIMEOUT` | Session length |
| `DOCKMIN_TRUSTED_PROXIES`, `DOCKMIN_DIRECT_CLIENTS` | Whether the address lock refuses a sign-in |
| `DOCKMIN_JWT_*` | [Access platform sign-in](Usage-Teams-and-Users-Access-Platform) |

All settings: [Configuration](Reference-Configuration).

## Subpages

- [Access platform sign-in](Usage-Teams-and-Users-Access-Platform): sign-in from a signed token added by a trusted access platform.

## See also

- [Access control](Usage-Access-Control)
- [Activity events: users and access](Reference-Activity-Events-Usage#users-and-access)
- [JSON API](Reference-JSON-API)
- [Configuration](Reference-Configuration#accounts-and-sessions)
- [Webhooks](Operations-Webhooks#account-recovery)
