A Git-backed Compose stack takes its Compose file and plain companion files from one commit of an HTTPS Git repository. Swarm stacks cannot be Git-backed.

## Create from a repository

Anyone who may create a stack in the environment may create one from a repository ([Create a stack](Usage-Stacks-Compose-File#create-a-stack)). The Compose create form has a second form, `From a repository`. Nothing typed in the first form is used.

1. Enter `Name` ([Stack names](Usage-Stacks-Compose-File#stack-names)).
2. Enter `Repository address`, choose `Reference kind`, and enter `Reference` and `Compose file path`.
3. Optionally enter `User name` and `Access token`, and `Variables` rows.
4. Choose `Create from repository`.

Result: dockmin reads the repository once, stores the stack and its source, and deploys it on the progress page, as a pasted create does. A failed deployment leaves the stack stored.

| Field | Rule |
|---|---|
| `Repository address` | `https://host[:port]/path`. Printable ASCII, at most 400 characters, no user name or token, no query, no fragment, no `.` or `..` segment. A literal internal address is refused at save ([Outbound security](Reference-Security-Outbound#git-repositories)) |
| `Reference kind` | `Branch`, `Tag` or `Commit` ([Reference kinds](#reference-kinds)) |
| `Reference` | Branch or tag: up to 255 characters of letters, digits, `.`, `_`, `-` and `/`, in a form Git accepts as a ref name. Commit: `Full 40-character commit id` |
| `Compose file path` | Up to 256 characters in at most 16 segments of letters, digits, `.`, `_` and `-`, no `.` or `..` segment. Default `compose.yaml` |
| `User name` | Optional, up to 256 characters, no colon. Stored only with a token |
| `Access token` | Optional, for a private repository. [Token rules](#token-rules) |
| `Variables` | Rows of `Name`, `Value` and `Secret`, as on the pasted form ([Variables](Usage-Stacks-Variables-and-Files#variables)) |

- Every refusal of a field is shown beside it. A failed fetch shows `The repository could not be used` and the fixed message of its code ([Git sources](Troubleshooting-Stacks-Git)).
- Where the fetch cannot be made, the form reads `Git sources are not available on this server.`
- The fetched file and files are checked as a pasted file is ([What is read](#what-is-read-from-the-repository)).

## Reference kinds

| Kind | Follows | Pull and automation |
|---|---|---|
| `Branch` | The tip of the branch | Move to the tip |
| `Tag` | The tag. An annotated tag is read as the commit it points to | Move to the tag |
| `Commit` | Nothing. The stack is pinned to one commit | Pull re-reads that commit. Automation skips the stack |

| Pinned commit | Rule |
|---|---|
| Form | The full 40-character SHA-1 id. Letters are stored in lower case. An abbreviated id or a 64-character SHA-256 id is refused: `Enter the full 40-character commit id.` |
| Fetch | The commit is requested directly. A server that serves only commits a branch or tag advertises refuses it, and so does a repository that lacks it: `git_commit_not_fetchable` |
| Protocol version 0 | A pin is fetched only when it equals the tip of an advertised ref or the server advertises `allow-reachable-sha1-in-want` |
| Changing the pin | `Edit source`, then `Pull`, then redeploy |

## What is read from the repository

| Item | Rule |
|---|---|
| Compose file | The file at `Compose file path` |
| Companion files | The plain files the Compose file names by the [reference rule](Usage-Stacks-Variables-and-Files#the-reference-rule), read from the directory of the Compose file. Environment files, label files, config sources, and Compose files reached through `include` and `extends` |
| Secret files and variables | Never read. They stay in dockmin and stay editable |
| One commit | The file and every companion file come from the same commit |
| Refused | A directory (`git_not_a_file`), a symbolic link (`git_symlink_refused`), a submodule (`git_submodule_refused`), a Git LFS pointer (`git_lfs_refused`), a file over its limit (`git_file_too_large`), a missing path (`git_path_not_found`) |
| Checks | The file, the files and the variables are checked as if pasted, with the [restrictions for standard users](Usage-Stacks-Compose-File#standard-user-restrictions). A refusal reads as for a pasted file |
| Name clash | A repository file named like a local secret file, ignoring case: `A file in the repository has the same name as a local file.` (`git_file_conflict`) |
| Remote text | Never stored in a row or shown. Every message is fixed |

Protocol and limits:

| Item | Value |
|---|---|
| Protocol | Git smart HTTP, protocol version 2, with version 0 as the fallback. A server that serves only the dumb protocol is refused (`git_protocol_unsupported`) |
| Object format | SHA-1 only (`git_object_format_unsupported`) |
| Depth | The one commit, with no history. Blobs over 256 KiB are held back when the server supports object filters |
| Limits | [Git fetches](Reference-Limits-Stacks#git-fetches) |
| Credential | HTTP Basic: the user name, or `git` when only a token is stored, and the token. Sent only to the repository's own host |

## Source panel

The Overview tab of a Git-backed stack shows `Source` under the stack's facts, to everyone who can read the stack.

| Row | Content |
|---|---|
| `Repository`, `Reference`, `Compose file path` | The stored source. `Reference` reads `Branch`, `Tag` or `Commit` and the name |
| `Stored commit` | The commit the stored file and files were read from |
| `Deployed commit` | The commit the stack was last deployed from. `None` before the first deployment |
| `Commit at the last check` | The commit the reference named at the last check. Not shown for a pinned stack |
| `Last checked`, `Last check result` | When the repository was last contacted for this stack, and `Read` or `Failed` with the code and its message |
| `Credentials` | Users with write access: `Token stored for <user name>`, or `None` |

- A pinned stack shows `Pinned to commit <id>.` and says that automation skips it. When the stored commit differs from the pin, the panel says that Pull stores the pinned commit's files.
- The `Compose file` and `Files` tabs carry the read-only notices ([Read-only while Git-backed](#read-only-while-git-backed)).
- `Pull from repository`, `Edit source` and `Detach` need write access to the stack.

The last check is written by create, Pull, an automatic sync ([Automatic sync](#automatic-sync)), and a webhook `sync`. A dry run writes nothing.

## Pull

`Pull from repository` reads the repository again and stores the result. It deploys nothing.

| Item | Rule |
|---|---|
| Fetches | Always, for every reference kind. A pinned stack is fetched too, because `Edit source` may have changed the pin or the path |
| Stored | The Compose file and the plain files, replacing the stored ones. Plain files no longer in the repository are removed. Secret files and variables are untouched |
| Result | `Pulled <12 characters of the commit>. The stored files are updated and nothing was deployed. Redeploy the stack to apply them.` |
| Nothing changed | `Already at <12 characters of the commit>.` No row is written |
| Checks | The new file and files must pass the checks of a pasted file with the stack's variables. A refusal stores nothing |
| Bound to the page | The commit shown when the page loaded. When another pull stored a different commit meanwhile, or the source was edited meanwhile: `This stack changed since you reviewed it; nothing was changed.` |
| Lock | The stack's lock, action `update` ([Locks and busy](Usage-Stacks-Deploy#locks-and-busy)) |
| After | The stack reads `Changed since the last deploy` when the stored file or files differ from the deployed ones. Redeploy applies them ([Deploy](Usage-Stacks-Deploy#deploy-and-redeploy)) |

A failed fetch stores nothing, writes a failure row with the `git_*` reason, and records the code as the source's last check.

## Edit source

`Edit source` changes where the files come from. It fetches nothing and changes no stored file.

| Item | Rule |
|---|---|
| Fields | The fields of [Create from a repository](#create-from-a-repository), except the name and variables |
| Result | `Source saved. Nothing was fetched or changed on the host: pull to store the repository's files, then redeploy.` |
| Nothing changed | No row. An administrator who saves a source another user set becomes the user who set it, with a row |
| Bound to the page | `expected_updated_at`. A source edited meanwhile: `This stack changed since you reviewed it; nothing was changed.` |
| Token | [Token rules](#token-rules) |

## Detach

`Detach` opens a confirmation naming the stack, then forgets the source.

| Item | Rule |
|---|---|
| Removed | The repository address, the reference, the path, the stored token and user name |
| Kept | The Compose file and the files, exactly as stored. They are editable again |
| Host and repository | Not touched and not contacted |
| After | Pull and automation no longer apply. The stack is an ordinary stack |
| Result | `Detached. The stack keeps its file and files, and they can now be edited.` |

## Token rules

| Rule | Value |
|---|---|
| Form | 8 to 1,024 printable characters without spaces |
| Storage | Encrypted. Never shown, never returned by a page or the JSON API, never in a row or a log line |
| Blank on `Edit source` | The stored token is kept |
| Address changed | The stored token and user name are removed unless the same request carries a new token. The row records `credential_cleared` |
| User name | Stored only together with a token. `Edit source` shows the stored name; clearing it removes the name and keeps the token |
| Unreadable | A token that cannot be opened with the keys held fails the fetch as `git_auth_failed`. Enter a new token ([Encryption troubleshooting](Troubleshooting-Encryption)) |
| Detach, delete | The token is deleted with the source or the stack |
| Backup | Included in a backup and re-encrypted by a key change like every secret ([Encryption](Administration-Encryption#encryption-at-rest)) |

## Read-only while Git-backed

| Part of the stack | While Git-backed |
|---|---|
| Compose file | Read-only. The `Compose file` tab and the edit page show it with `The Compose file comes from the repository <address> (<reference>, stored commit <id>) and is read-only here. Change it in the repository, then pull.` |
| Plain companion files | Read-only. In the `Actions` column of the `Files` tab a plain file reads `From the repository`, with no `Edit` or `Remove`. Adding a plain file is refused. Secret files keep `Edit` and `Remove` |
| Secret files | Local. `Add file`, `Edit` and `Remove` work as usual |
| Variables, secret variables | Local. Edited on the edit page, which keeps `Save changes` and `Save and review redeploy` |
| Redeploy | Allowed. It redeploys the stored files and variables |

A change to the Compose file or to a plain file by a form, the JSON API or a redeploy that carries a new file is refused with reason `git_managed` and `The stack's files come from its repository and cannot be edited here.` The JSON API answers `409`. To change them, [Detach](#detach) the stack.

## Redeploy and the deployed commit

| Action | Effect on `Deployed commit` |
|---|---|
| Create, then the first deployment | Set to the stored commit |
| A user's redeploy, including after a Pull | Set to the stored commit |
| An automatic or webhook sync | Set to the commit it deployed |
| A failed deployment | Unchanged |

## Automatic sync

The automation type `stack-git-syncer` and the webhook action `sync` redeploy a Git-backed Compose stack when its branch or tag has moved ([Subsystems](Reference-Subsystems-Automation#stack-git-syncer), [Webhooks](Operations-Webhooks#webhook-actions)).

| Item | Value |
|---|---|
| Targets | Compose stack names, or stack name patterns ([Name patterns](Operations-Automation-Targets#name-patterns)). A webhook `sync` takes stack names only |
| Settings | None of its own |
| Schedule | Interval of 300 s or more, or cron |
| Acts as | The automation's owner. The owner's fetch slots are used ([Git fetches](Reference-Limits-Stacks#git-fetches)) |
| Dry run | Looks up the reference of each target and reports `would_sync` and `would_sync_count`. It fetches no file and writes nothing |

| Condition for one stack | Result |
|---|---|
| Not a Compose stack, missing, or not visible to the owner | A named target is not found (`target_missing`). A pattern does not match it |
| Not Git-backed | `skipped`, `not_git_backed` |
| Pinned to a commit | `skipped`, `commit_pinned`. Nothing is fetched and no row is written |
| dockmin's own stack | `skipped`, `self_protected` |
| A user acted on the stack inside the suppression window | `skipped`, `suppressed` |
| The stored token cannot be opened | `failed`, `secret_unreadable`. The last check records `git_auth_failed` |
| The reference cannot be looked up | `failed`, with the `git_*` code. The last check records it |
| The commit equals the stored and the deployed commit | `skipped`, `unchanged` |
| The stored file, variables or files differ from the deployed ones, an unredeployed Pull included | `skipped`, `pending_changes` |
| No container running, or only some | `skipped`, `not_running` or `partly_stopped` |
| The source was edited, pinned or detached after the check | `skipped`, `changed_since_review`, `commit_pinned` or `not_git_backed` |
| Otherwise | The repository is fetched, the file and files are checked and stored, and the stack is redeployed from them. `synced` counts it |

- A redeploy that fails leaves the previous file and files stored.
- The redeploy writes `stack_redeployed` by the subsystem, with `trigger` `git`, `commit_before` and `commit_after` ([Compose stacks](Reference-Activity-Events-Stacks#compose-stacks)).
- A run over patterns examines at most 200 stacks, starting from a point that moves with each run.

### Whose rights a sync has

The repository's content is checked as the content of the user who last set the source, not only as the automation owner's. The `Source` panel shows `Source set by`.

| Source set by | Restricted options and `build` | External volumes and networks, and registry credentials |
|---|---|---|
| An enabled administrator | As the automation's owner | As the automation's owner |
| A standard user, or a disabled or demoted administrator | Refused | Both users need access |
| `Not recorded`: no user is recorded, or the account is gone | Refused | Volumes and networks refused. Credentials as the automation's owner |

- Creating from a repository and every change on `Edit source` record the user who made it. A standard user who changes the stack's variables or files becomes the user who set the source, because the repository's file reads them.
- A user recorded as setting the source needs write access to the stack and to every container of its project, or the sync is refused.
- A refused sync ends `failed` with reason `restricted` or `build_administrator_only` and changes nothing. To allow the options, an administrator opens `Edit source`, reviews the repository and saves it.

## JSON API

The stack detail carries `git`, or `null`. The routes for create from a repository, Pull, Edit source and Detach are web pages only ([JSON API](Reference-JSON-API#not-exposed)).

| `git` key | Content |
|---|---|
| `repository`, `ref_kind`, `ref`, `compose_path` | The source. `ref_kind` is `branch`, `tag` or `commit` |
| `stored_commit`, `deployed_commit` | The commits, or `null` |

The key never holds the token, the user name or a check result.

## See also

- [Stacks](Usage-Stacks)
- [Compose file](Usage-Stacks-Compose-File)
- [Variables and files](Usage-Stacks-Variables-and-Files)
- [Deploy](Usage-Stacks-Deploy)
- [Git sources troubleshooting](Troubleshooting-Stacks-Git)
- [Git fetch limits](Reference-Limits-Stacks#git-fetches)
- [Outbound security](Reference-Security-Outbound#git-repositories)
- [Stack events](Reference-Activity-Events-Stacks#git-backed-stacks)
