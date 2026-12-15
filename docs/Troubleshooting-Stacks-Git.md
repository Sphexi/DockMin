Messages and reasons for stacks and custom templates read from a Git repository ([Stacks from a repository](Usage-Stacks-Git), [Custom templates](Operations-Templates-Custom)).

A failed fetch of a stack's repository shows `The repository could not be used` and the message of its code. The code is the failure reason of the activity row, and the `Last check result` of the stack's `Source` panel. A template's `Refresh` and create show the same messages. The page status is `400` for a code the user can correct, `429` for `git_busy` and `502` for the rest.

## Reaching the repository

| Code | Message | Cause | Fix |
|---|---|---|---|
| `git_not_https` | `The repository address must start with https://.` | The address or a redirect is not HTTPS | Use an `https://` address |
| `git_userinfo_refused` | `The repository address may not contain a user name or token.` | The address holds `user@` or `user:token@` | Remove it. Enter the user name and token in their own fields |
| `git_address_refused` | `The repository address is not one this instance may contact.` | The name resolves to an internal address the [address policy](Reference-Security#address-policy) refuses | An administrator adds the network to `DOCKMIN_PERMITTED_INTERNAL_NETWORKS`, or use a reachable address |
| `git_timeout` | `The repository did not answer in time.` | A request or the whole fetch passed its time | Retry. A large repository may need a smaller one ([Git fetches](Reference-Limits-Stacks#git-fetches)) |
| `git_tls` | `The repository's certificate was not accepted.` | The certificate does not verify against the operating system's roots, or dockmin's host has no trust store | Use a certificate from a trusted authority. No CA can be added |
| `git_network` | `The repository could not be reached.` | The connection failed or was refused | Check the address, the host and the firewall |
| `git_status` | `The repository answered with an unexpected status.` | A status other than success, authentication failure or not found | Check the server. Retry |
| `git_auth_failed` | `The repository refused the credentials, or none were accepted.` | A `401` or `403`, or the stored token cannot be opened with the keys held | Enter a valid token in `Edit source`. For an unreadable token see [Encryption troubleshooting](Troubleshooting-Encryption) |
| `git_repository_not_found` | `The repository was not found at that address.` | A `404`. A private repository reached without a token can answer so | Check the path. Add a token |
| `git_too_many_redirects` | `The repository redirected too many times.` | More than 3 redirects | Use the final address |
| `git_redirect_refused` | `The repository redirected to an address that is not allowed.` | The target is not HTTPS, holds user information, is not a repository path, is on another origin while a token is set, or came from a later request | Use the final address |
| `git_protocol_unsupported` | `The address does not serve Git over smart HTTP.` | The server answers with another protocol or the dumb protocol, or lacks features the fetch needs | Use the repository's clone address |
| `git_object_format_unsupported` | `Only SHA-1 repositories are supported.` | The repository uses SHA-256 | None. Use a SHA-1 repository |

## Reading the content

| Code | Message | Cause | Fix |
|---|---|---|---|
| `git_ref_not_found` | `The branch or tag was not found in the repository.` | The name matches no branch or tag | Correct `Reference` and `Reference kind` |
| `git_path_not_found` | `The path was not found in the repository.` | The Compose file, or a file it names, is not at that commit | Correct `Compose file path`, or add the file |
| `git_not_a_file` | `The path names a directory, not a file.` | `Compose file path` is a directory | Name the file |
| `git_symlink_refused` | `The path is a symbolic link, which is not followed.` | The file is a symbolic link | Commit the file itself |
| `git_submodule_refused` | `The path is a submodule, which is not followed.` | The path is a submodule | Commit the file itself |
| `git_lfs_refused` | `The file is stored in Git LFS, which is not supported.` | The file is an LFS pointer | Store the file without LFS |
| `git_file_too_large` | `The file is larger than the limit.` | The server held the file back because it is over 256 KiB | Keep files under 256 KiB |
| `git_too_large` | `The repository content is larger than the limit.` | A reply, the pack, the inflated content, a file, a directory listing, the object count or a delta chain passed its cap ([Git fetches](Reference-Limits-Stacks#git-fetches)) | Fetch from a smaller repository or one with less history |
| `git_invalid_response` | `The repository sent a response that could not be read.` | The reply is corrupt, truncated, or does not hold the wanted commit | Retry. Check the server |
| `git_remote_error` | `The repository reported an error.` | The server answered with an error. Its text is discarded | Check the server |
| `git_busy` | `Too many repository fetches are running. Try again shortly.` | 2 fetches for the user or 4 for the instance are running | Retry shortly |
| `git_commit_not_fetchable` | `The repository will not serve that commit, or does not have it.` | A pinned commit that the server does not serve or does not hold. A server that serves only commits a ref advertises refuses it | Check the id. Pin a commit that a branch or tag still reaches, or follow a tag |

## Stack and template rules

| Code | Message | Cause | Fix |
|---|---|---|---|
| `git_managed` | `The stack's files come from its repository and cannot be edited here.` | A change to the Compose file or a plain file of a Git-backed stack | Change it in the repository and pull, or detach the stack |
| `git_file_conflict` | `A file in the repository has the same name as a local file.` | A repository file is named like a secret file of the stack, ignoring case | Rename one of them |
| `commit_pinned` | `The stack is pinned to a commit, so it does not move.` | A sync reached a stack pinned to a commit. A skip reason of `stack-git-syncer` and webhook `sync` | Edit the source to a branch or tag to have it follow |
| `not_git_backed` | `The stack is not deployed from a repository.` | A Pull, source edit or detach on a stack with no source, or a sync of one | None |
| `credential_unreadable` | `The stored token cannot be read. Enter a new one.` | A custom template's token cannot be opened with the keys held | Enter a new token in `Edit source` |

- A refused file reads as for a pasted file: [File checks](Troubleshooting-Stacks-Compose-File#file-checks), [Companion files](Troubleshooting-Stacks-Variables-and-Files#companion-files).
- `changed_since_review` on a Pull, source edit or detach: the source or stored commit changed after the page loaded. Reopen the stack.
- `secret_unreadable` on a `stack-git-syncer` run: the stored token cannot be opened. Enter a new token.

## See also

- [Stacks from a repository](Usage-Stacks-Git)
- [Custom templates](Operations-Templates-Custom)
- [Git fetch limits](Reference-Limits-Stacks#git-fetches)
- [Outbound security](Reference-Security-Outbound#git-repositories)
- [Stack troubleshooting](Troubleshooting-Stacks)

## Sync refused

| Reason | Cause | Fix |
|---|---|---|
| `restricted` or `build_administrator_only`, with `source_set_by` `standard` or `unknown` on the event | The repository uses something the user who last set the source may not deploy, or no user is recorded | An administrator reviews the repository, variables and files, opens `Edit source` and saves it. Or remove the option |
