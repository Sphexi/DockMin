Messages and reasons for stack variables, secret variables and their reveal, companion files, and image credentials.

## Variables and secrets

| Message | Cause | Fix |
|---|---|---|
| Reason `secrets_unreadable` (title `A stored secret cannot be read`) | A stored secret variable or secret file cannot be decrypted | See [Encryption troubleshooting](Troubleshooting-Encryption) |

| Message | Cause | Fix |
|---|---|---|
| `This name is reserved because it changes how Compose or the process runs.` | A variable has a reserved name | Rename it |
| `Enter a value for this secret.` | A new secret variable has no value | Enter a value |
| `A stored secret cannot be read with this server's key.` | The server's key cannot open a stored secret variable or file. Operations that need it are refused | Restore the key ([Encryption](Administration-Encryption)) |
| `Cannot be opened with the current key.` | The Variables tab cannot decrypt a secret | Same |
| `The current password is incorrect.` | Wrong password on reveal | Re-enter it |
| `Too many failed attempts. Try again later.` | The sign-in lock | Wait for the lock to clear |
| `The reveal window closed. Enter your password again.` | The window ended between the check and the reveal | Enter the password again |
| `The variable was renamed or replaced after this page loaded. Reload the Variables tab.` | The variable changed after the page loaded | Reload the tab |
| `The stored value cannot be read with this server's key.` | The key cannot open the value | Restore the key |
| `The variable no longer exists.` | The variable or stack is gone | Reload |

| Message | Cause | Fix |
|---|---|---|
| `An account created at access-platform sign-in has no dockmin password until an administrator sets one.` | The account has no dockmin password, so it cannot open a reveal window | Ask an administrator to set a password |

## Companion files

| Message | Cause | Fix |
|---|---|---|
| `The file names a file that is not added` (reason `file_missing`) | A reference names a well-formed file name that is not added to the stack | See [The reference rule](Usage-Stacks-Variables-and-Files#the-reference-rule) |
| `The file is still in use` (reason `file_in_use`) | A file cannot be removed while a document names it | See [Add, edit and remove a file](Usage-Stacks-Variables-and-Files#add-edit-and-remove-a-file) |

| Message | Cause | Fix |
|---|---|---|
| `Use 1 to 128 letters, digits, '.', '_' and '-', starting with a letter or digit.` | File name breaks the grammar | Rename |
| `Enter a name for the file.` | Empty name | Enter a name |
| `This name is already used, ignoring case.` | Two names differ only in case | Rename |
| `This name is used by Compose for its own files.` | A reserved Compose file name | Rename |
| `At most 20 files are allowed.` | Over 20 files | Remove a file |
| `The file is empty.` | A file has no content | Add content |
| `A file can be at most 64 KiB.` | A file is over 65,536 bytes | Shorten it |
| `Files can total at most 128 KiB.` | Files together over 131,072 bytes | Remove content |
| `A file must be UTF-8 text.` | Not valid UTF-8 | Save as UTF-8 |
| `The file contains control characters.` | NUL or a control character other than tab, line feed, carriage return | Remove them |
| `Enter the file's content or choose a file to upload.` | A plain file has no content, or an upload row has neither | Give content |
| `A file with this name is already added. Edit it instead.` | Add with an existing name | Edit the file |
| `No file named `app.env` is added to this stack.` | The Compose file names a file that is not added | Add the file |
| `a label file must be a plain file.` | A secret file used as a label file | Make it plain |
| `a secret must be read from a secret file.` | `secrets.*.file` names a plain file | Make the file secret |
| `a Compose file added to a stack must be a plain file.` / `the file {name} is used as a Compose file and for something else.` | A companion Compose file is secret or has two roles | Use a plain file in one role |
| `Compose files nest more than 4 levels deep.` / `this leads back to the file {name}.` | `include` or `extends` nesting or a cycle | Flatten |
| `this is read from two different files.` | Two documents name different files for one config or secret | Use one file |
| `app.env is still used at services.web.env_file.` | Remove of a file a document names | Edit the Compose file first |

## Images and credentials

| Message | Cause | Fix |
|---|---|---|
| Reason `credential_choice_required` (title `Choose how to pull the images`) or `credential_unavailable` (title `A credential set cannot be used`) | A pulled image needs a credential choice, or the chosen set cannot be used | See [Images and credentials](Usage-Stacks-Variables-and-Files#images-and-credentials) |

| Message | Cause | Fix |
|---|---|---|
| `The image is not on this host and the pull policy is never.` | `pull_policy: never` and the image is absent | See [Images and credentials](Usage-Stacks-Variables-and-Files#images-and-credentials) |
| `This image reference is not valid.` | Bad `image` value | Correct it |
| `Choose a credential set for each image in the Credentials section, then submit again.` | Several sets fit a reference and none was chosen | Choose a set for each image |

## See also

- [Stack troubleshooting](Troubleshooting-Stacks)
- [Variables and files](Usage-Stacks-Variables-and-Files)
- [Encryption troubleshooting](Troubleshooting-Encryption)
- [Encryption](Administration-Encryption)
