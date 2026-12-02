A custom template is a Compose or Swarm stack file with its variables, kept in dockmin to start new stacks from. It is not part of a catalogue ([Templates](Operations-Templates)).

## Access

The `Custom templates` button on the `Templates` page opens the list.

| Action | Owner | Administrator | Other user |
|---|---|---|---|
| See in the list, open, create a stack from it | Yes | Every template | Only a shared one |
| Edit, delete | Yes | Yes | No |
| Share, stop sharing | No | Yes | No |
| Refresh, edit the source, detach ([Templates from a repository](#templates-from-a-repository)) | Yes | Yes | No |
| Create a template | Any signed-in user | Yes | Yes |

- A template belongs to the user who created it. When that user is deleted the template has no owner and only administrators see it. They may share, edit, refresh or delete it.
- A template that a user may not see is answered as not found, and writes no row.
- Creating a stack from a template needs the right to create a stack in that environment ([Create a stack](Usage-Stacks-Compose-File#create-a-stack)).

| List item | Value |
|---|---|
| Filter | `Search` (text found in the title or the description, ignoring case, at most 128 characters) and `Kind` (`All kinds`, `Compose`, `Swarm`), with `Apply filter` and `Reset` |
| Columns | `Template` (the title, with the description beneath), `Kind`, `Source` (`From a repository` or `Stored here`), `Sharing` (`Shared`, `Private`, or `Not yours` for a shared template of another user), `Last changed` |
| Order | By title, ignoring case. 25 to a page |
| Empty | `No custom templates` |

## Create a template

`New template` has two forms: `Paste a file` and `From a repository` ([Templates from a repository](#templates-from-a-repository)).

| Field | Rule |
|---|---|
| `Title` | 1 to 128 characters, no control characters. It suggests the stack name |
| `Description` | Optional. At most 2,000 characters. Line breaks and tabs are the only control characters allowed |
| `Kind` | `Compose stack` or `Swarm stack`. Cannot be changed later |
| `Compose file` | At most 128 KiB, strict UTF-8, no control characters other than tab, line feed and carriage return ([Compose file](Usage-Stacks-Compose-File#compose-file)). Checked for structure when saved |
| `Variables` | Up to 100 rows of `Name`, `Value` and `Secret`. Names follow the [variable rules](Usage-Stacks-Variables-and-Files#variables). Defaults: 8 KiB each, 64 KiB in all. A secret has none: `A secret variable has no default value.` |

- A new template is private. Result: `Template saved.`
- The checks of a stack run when a stack is created from the template, not when the template is saved.
- Limits: 100 templates for each owner and 1,000 across the instance, repository templates included. At the limit: `The template limit has been reached. Delete a template first.`
- Companion files are not stored with a template. A Compose file that names one is a file the new stack's form must supply.

### Save as template

`Save as template` on the `Compose file` tab of a Compose stack and of a managed Swarm stack opens `New template` filled from the stack. The reader needs read access to the stack.

| Taken | Not taken |
|---|---|
| The Compose file, the stack name as the title, the kind | Companion files, a Git source |
| The names and values of plain variables | The value of a secret variable. The name is kept, marked secret, with no default |

The form notes `Taken from the stack's Compose file and variables. Companion files are not copied, and a secret variable keeps its name but not its value. Nothing is stored until you save.`

## Create a stack from a template

1. Open the template. In `Create a stack`, choose `Create stack` on the row of an environment.
2. Review the form and submit it as any other stack create form.

| Item | Rule |
|---|---|
| Environments listed | Those where the user may create a stack. A Compose template lists the environments that are not Swarm and a Swarm template lists the Swarm environments |
| `Name` | The title in lower case, with runs of characters outside `a-z`, `0-9`, `_` and `-` as `-`, the ends trimmed, at most 63 characters. Blank when it is not a valid [stack name](Usage-Stacks-Compose-File#stack-names) |
| Compose file | The template's text, unchanged. It is never interpolated. The panel reads `The file below is the template's text, unchanged. Review it before you create the stack.` |
| Variables | One row for each template variable, with its default. A secret variable's row has no value |
| Recorded | `stack_created` carries `template` `custom:<id>` ([Compose stacks](Reference-Activity-Events-Stacks#compose-stacks)) |

- A reference to a template that is deleted, not visible to the user, or of the other kind leaves the form blank.
- The restrictions for standard users, the checks and the deployment are those of the form the template fills ([Create a stack](Usage-Stacks-Compose-File#create-a-stack), [Swarm stack lifecycle](Usage-Stacks-Swarm-Lifecycle)).

## Edit, share and delete

| Action | Rule |
|---|---|
| Edit | `Title`, `Description`, `Compose file` and `Variables`. Bound to the page: `Changed since it was reviewed; nothing was saved.` when the template changed since the form loaded. `Changes saved.`, or `Nothing changed.` with no row |
| Share | Administrators only. `Share with every user` and `Stop sharing`. A shared template is seen and used by every signed-in user and changed only by its owner and administrators. `The template is shared with every user.` |
| Delete | `Delete` opens a confirmation naming the template and its title. It deletes the file, the variables, and any repository settings and token. Stacks created from it are not touched |
| Delete, title changed meanwhile | `Changed since it was reviewed; nothing was deleted.` |

A user who may only use a shared template sees `This template is shared with you. Only its owner or an administrator can change it.`

## Templates from a repository

A template's Compose file may be read from an HTTPS Git repository. The repository is contacted only when the template is created and when its owner or an administrator chooses `Refresh from the repository`. Opening, listing and using a template reads the stored text and never reaches the network.

| Item | Rule |
|---|---|
| Create | The `From a repository` form: `Title`, `Description`, `Kind`, `Repository address`, `Reference kind`, `Reference`, `Compose file path`, `User name`, `Access token`, `Variables`. `Fetch and save template`. Fields follow [Create from a repository](Usage-Stacks-Git#create-from-a-repository), and a reference may be a pinned commit |
| Read | The Compose file at the path, alone. Companion files are never followed. Variables are typed in dockmin and kept across refreshes |
| Stored | The fetched text. The file must pass the intake and the structural check of a pasted file |
| Who creates | Any signed-in user. The address policy applies to every creator ([Outbound security](Reference-Security-Outbound#git-repositories)) |
| Compose file | Read-only while the template has a repository. An edit is refused as `git_managed`: `The Compose file comes from the template's repository and cannot be edited.` |

The template page of an owner or administrator shows a `Repository` section.

| Row or control | Content |
|---|---|
| `Address`, `Branch` or `Tag` or `Commit`, `Compose file path` | The stored source |
| `Credentials` | `A token is stored for <user name>`, or `None` |
| `Stored commit`, `Last refresh` | The commit of the stored text and when the repository was last contacted |
| `The last refresh failed.` | Shown with the fixed message of the failure code |
| `Refresh from the repository` | Fetches once and replaces the Compose file. Nothing else about the template changes. `Compose file updated from the repository.` |
| Refresh, stored commit changed meanwhile | The commit shown when the page loaded must still be the stored one. Otherwise `Changed since it was reviewed; nothing was saved.` |
| Nothing differs | `Already at <commit>`. No row |
| `Edit source` | Changes the repository, reference, path, user name or token. Fetches nothing. `Source saved. The next refresh applies it.` |
| `Detach` | Confirmation, then the repository address, settings and token are deleted. The template keeps its text, which becomes editable. `The template no longer has a repository. Its text is now editable.` |

- A failed create stores nothing. A failed Refresh keeps the stored text and records the code as the last refresh.
- A changed repository address removes the stored token and user name unless the same request carries a new token. `The stored token was removed because the repository is on another host. Enter a new token to use one.`
- The token follows the rules of [Token rules](Usage-Stacks-Git#token-rules). A token that cannot be opened fails the action as `credential_unreadable`: `The stored token cannot be read. Enter a new one.`
- A shared template shows its other users the title, description, kind, stored text, variables and `From a repository`. The address, reference, path, commit and controls reach only the owner and administrators. Another user's use of the template never spends the token.
- A Refresh, `Edit source` or `Detach` by a user who may not manage the template is answered as not found.
- Fetch limits: [Git fetches](Reference-Limits-Stacks#git-fetches). Messages: [Git sources](Troubleshooting-Stacks-Git).

## Activity

Rows are written for success and for failure: [Custom templates](Reference-Activity-Events-Usage#custom-templates).

## See also

- [Templates](Operations-Templates)
- [Stacks from a repository](Usage-Stacks-Git)
- [Compose file](Usage-Stacks-Compose-File)
- [Administration limits](Reference-Limits-Administration#custom-templates)
