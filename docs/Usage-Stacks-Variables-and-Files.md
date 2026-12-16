Variables, secret variables and companion files of a stack, and how image pulls choose credentials.

## Variables

Variables are name and value pairs the stack's Compose file refers to.

| Rule | Value |
|---|---|
| Name | `[A-Za-z_][A-Za-z0-9_]{0,127}`; case-sensitive; unique within the stack |
| Count | At most 100 |
| Value | At most 8 KiB as UTF-8. One line; a tab is allowed. Valid text |
| Total | Names and values together at most 64 KiB |
| Reserved names | Refused in any case, for everyone: `This name is reserved because it changes how Compose or the process runs.` |

Reserved names:

- Prefixes `DOCKER_`, `COMPOSE_`, `BUILDKIT_`, `BUILDX_`, `DOCKMIN_`, `LC_`, `LD_`, `OTEL_`, `SSL_`, `XDG_`
- Names ending `_PROXY`
- `PATH`, `HOME`, `TMPDIR`, `TMP`, `TEMP`, `LANG`, `LANGUAGE`, `TZ`, `NO_COLOR`, `PWD`, `SHELL`, `USER`, `LOGNAME`, `GODEBUG`, `GOGC`, `GOMAXPROCS`, `GOMEMLIMIT`, `GOTRACEBACK`

| Use | Behaviour |
|---|---|
| Interpolation | `${NAME}` in the file, and a bare `- NAME` under `environment:`, take the value. `$$` is a literal `$`. A reference to one of the [six names the Compose process carries](Usage-Stacks-Compose-File-Checks#refused-constructs) is refused |
| Delivery | Each variable is an environment variable of the Compose process, with its exact bytes. No file holds the values |
| `.env` files | Never read. Compose is given an empty environment file. A companion file cannot be named `.env` |
| Unset name | Compose substitutes an empty string and warns, unless the file uses `${NAME:?message}` |
| Unreferenced | A variable the file does not refer to has no effect |
| Set on save | The submitted rows are the whole set. A name not submitted, or with `Remove` ticked, is deleted |
| Changed | A change marks the stack `Changed since the last deploy` until the next deploy ([Statuses](Usage-Stacks#statuses)) |

On the edit form each stored row has a read-only `Name`, a `Value` (`New value` for a stored secret), a `Secret` chip or box, and `Remove`. Changing a stored variable between secret and plain needs `Remove` and a new row. Secret values are not put back in a form that is shown again.

## Secret variables

A variable with the secret box ticked is encrypted at rest with the server's encryption key, the way registry credentials are ([Encryption](Administration-Encryption#encryption-at-rest)).

| Where | Behaviour |
|---|---|
| Editor | The name, an empty replacement field with the placeholder `Set. Leave empty to keep it.` and a `Remove` box. The editor never carries the stored value |
| Variables tab | The name, the chip `Secret` and the mask. Administrators also get `Reveal`. A secret the server's key cannot open reads `Cannot be opened with the current key.` with the link `Open encryption` |
| Keep, replace, remove | Leave the replacement field empty; type a new value; tick `Remove` |
| New secret | A value is required: `Enter a value for this secret.` |
| JSON API | `value` is `null` for a secret. A request that omits `value` keeps the stored one. No JSON route reveals a value |
| Decrypted | Only in memory: while an operation runs, while an administrator's mask is built, and when a value is revealed |
| Activity rows, logs | Never hold a value |
| Compose output | Scrubbed of every secret value of the stack, in the spellings Compose can print, before it is shown or stored. A short secret can also remove the same characters from unrelated output |
| Check result | Secret values are masked in the services table |
| Unreadable | When the server's key cannot open a stored secret, operations that need it are refused: `A stored secret cannot be read with this server's key.` |

- A value interpolated into a service's `environment` or `command` is part of the container's configuration on the Docker host. Anyone with access to that host's Engine API can read it. Administrators see a container's environment values in the Environment variables section of its page; only the values of secret-named variables are redacted there. Standard users never see them. A secret variable interpolated into a variable whose name is not secret-named is therefore shown to administrators.
- A user who can write the stack can read a secret variable's value, by interpolating it into a label or through the error text of a Compose `config` check. A secret variable is not a boundary between the users who can write the same stack ([Security](Reference-Security-Stacks#revealing-stack-variables)).

### The mask

| Viewer | Mask |
|---|---|
| Standard user | 16 `•` characters |
| Administrator, value is one line of at least 24 printable characters with no leading or trailing whitespace | The first 4 characters, 16 `•` characters, the last 4 characters |
| Administrator, any other value | 16 `•` characters |

- An administrator's mask is built on the Variables tab only. The stored values are decrypted in memory for it, and only the mask leaves the process.
- A 24-character mask discloses that the value has at least 24 printable characters, and its first and last four. A mask of 16 `•` characters discloses only that the value does not qualify.
- A Swarm stack's Variables tab behaves the same way.

## Reveal a secret variable

`Reveal` shows a secret variable's value for up to 60 seconds. Administrators only, and only on a session sign-in. An API token and a standard user cannot reveal.

1. Open the Variables tab of the stack.
2. Choose `Reveal` on the row of the secret variable. When no reveal window is open, the row becomes a form with `Your password`.
3. Enter your own dockmin password and choose `Reveal`. The row shows the value in monospace, `Reveals stay open until {time}. {N} reveals left in this window.`, and `Hide`.
4. Choose `Hide`, or wait 60 seconds, to return the masked row.
5. When the form answers `The current password is incorrect.`, re-enter the password. When it answers `Too many failed attempts. Try again later.`, wait for the sign-in lock to clear ([Teams and users](Usage-Teams-and-Users#sign-in-lock)).

![Variables tab with a secret variable masked](images/Usage-Stacks-2.webp)

![Variables tab asking for the password before a reveal](images/Usage-Stacks-3.webp)

![Variables tab with one secret variable masked and one revealed](images/Usage-Stacks-4.webp)

| Item | Value |
|---|---|
| Password | The administrator's own. A wrong password counts as a failed sign-in. An account created at access-platform sign-in has no dockmin password until an administrator sets one |
| Window | 5 minutes from the password. It belongs to the session, not to a stack or a variable, and covers every secret variable of every stack |
| Reveals | At most 20 in a window. The reveal that opens the window is the first |
| Reopening | Entering the password again opens a new window of 5 minutes with 20 reveals |
| Shown | The row keeps the chip `Secret`, shows the value in monospace and the note on reveals left, and offers `Hide` |
| `Hide` | Returns the masked row. It spends nothing |
| Automatic hide | After 60 seconds the revealed row is replaced by the masked row. The page script also replaces the text with 16 `•` characters after 60 seconds and when the page is left |
| Without script | `Reveal` and the password form open the page `Reveal variable` with the form or the value, and `Back to the Variables tab`. The value stays on that page until it is left |
| Caching | Answers are never cached |
| Refusals | A refusal does not spend a reveal. A variable renamed or replaced after the page loaded, a value the server's key cannot open and a closed window each show a message ([Stack troubleshooting](Troubleshooting-Stacks#deploy-errors)) |

A reveal window ends when:

- 5 minutes have passed since the password.
- The 20th reveal has been spent.
- The session expires, idles out, is signed out or is revoked.
- The user's password changes: a change, a reset by an administrator, or a rehash at sign-in.
- The user's role changes, or the account is disabled or enabled.

A change of password, role or enabled state closes the window of every session of the user.

Each reveal is recorded as `stack_variable_revealed` and raises the notification event of the same name ([Notifications](Administration-Notifications-Event-Types#event-types)); a password that opens a window is recorded as `reveal_window_opened`. A record never holds the value. [Security](Reference-Security-Stacks#revealing-stack-variables) lists what a reveal discloses and what remains possible without one.

## Companion files

A companion file is a text file stored with the stack that the stack's Compose file names. Files are stored in the database with the stack and deleted with it. Both stack kinds have them ([Swarm stack files](Usage-Stacks-Swarm-Compose-File-Resources#stack-files)).

| Item | Value |
|---|---|
| Used for | Environment files, label files, the source of a config or secret, and Compose files reached through `include` and `extends` |
| Named by | The reference rule only. A companion file is never a path on the server |
| Added | On the create and adopt forms, on the Files tab, and through the JSON API |
| Plain or secret | A file is plain, or secret when added with the secret box ticked |
| Not supported | Binary files, subdirectories. A [build context](Usage-Stacks-Builds#build-contexts) is stored apart |
| Git-backed stack | Plain files come from the repository and are read-only. Secret files stay local ([Read-only](Usage-Stacks-Git#read-only-while-git-backed)) |

### Names and limits

| Rule | Value |
|---|---|
| Name | 1 to 128 characters from `A-Z`, `a-z`, `0-9`, `.`, `_`, `-`; the first is a letter or digit. Leading and trailing whitespace is trimmed first. Case is kept |
| Name refusal | `Use 1 to 128 letters, digits, '.', '_' and '-', starting with a letter or digit.` An empty name: `Enter a name for the file.` |
| Same name in another case | Cannot be in one stack: `This name is already used, ignoring case.` |
| Reserved names | `compose.yaml`, `compose.yml`, `docker-compose.yaml`, `docker-compose.yml`, and each with `.override` before the extension, in any case |
| Rename | Not possible |
| Files per stack | 20 |
| One file | 1 byte to 64 KiB |
| All files of a stack | 128 KiB |
| Encoding | Strict UTF-8. A leading byte order mark is removed. Line endings are kept. NUL and control characters other than tab, line feed and carriage return are refused |

A create or adopt form takes a row for each file with a name, pasted text or an upload (not both), and a secret box. A row with no name, no text and no upload is ignored. The edit form of the Compose file and variables carries no file rows: the stored files are kept and the new text is checked with them. Further files are added on the Files tab.

### Files tab

The Files tab lists the stack's files to everyone who can read the stack.

| Column | Content |
|---|---|
| Name | The file name |
| Used by | Each Compose path that names the file, with how it is read: `environment file`, `config or secret source` or `Compose file`, and `in {file}` when a companion Compose file names it. `Not used` when no document does |
| Kind | `Plain` or `Secret` |
| Size | Plain files; `Set` for a secret file |
| Digest | The first 12 hexadecimal digits of the SHA-256 of a plain file; `Not shown` for a secret file |
| Actions | `Edit` and `Remove`, for users with write access |

Each plain file's content is shown below the table. An empty tab reads `The stack has no files.`

## Admitted keys

Each key names a companion file by the reference rule. Every other key that names a file is refused ([Refused constructs](Usage-Stacks-Compose-File-Checks#refused-constructs)).

| Key | Accepted forms | Read as |
|---|---|---|
| `services.*.env_file` | A reference; a list of references; a list of mappings with `path`, and optionally `required` and `format` | Environment file |
| `services.*.label_file` | A reference; a list of references. Plain file only | Label file |
| `configs.*.file` | A reference | Config source |
| `secrets.*.file` | A reference to a secret file | Secret source |
| Top-level `include` | A list of references; a list of mappings that hold only `path` | Companion Compose file |
| `services.*.extends.file` | A reference, with `service` | Companion Compose file |

- A file named by `include` or `extends.file` must be plain and is used only in that role. One file can serve as an environment file and as a config source.
- Companion Compose files are checked by the refused-construct and YAML rules, and through their own `include` and `extends.file`. Nesting is at most 4 levels below the stack's file. A cycle is refused. A refusal names the file and the Compose path inside it.
- `required: false` does not excuse a file that is not added.
- `env_file` and `label_file` are allowed for standard users. What a file sets is checked as if it were written in the stack's file.

## The reference rule

A reference is exactly `name` or `./name`, where `name` is the name of a file added to the stack, in exact case. It is matched against the stack's files, never against a disk.

| Value | Result |
|---|---|
| `app.env` or `./app.env`, with `app.env` added to the stack | Accepted |
| A value holding `$`, an absolute path, `..`, a subdirectory, `~`, a URL, `oci://`, a Git reference, an empty value, or a value that is not text | Refused: `Name a file added to this stack, as `name` or `./name`.` |
| A well-formed name of a file that is not added | ``No file named `app.env` is added to this stack.`` |

On an add, edit or check, "added" means the stack's files with the submitted change applied. A file that a document names cannot be removed.

## Environment and label files

- Compose reads the file on the dockmin server and sends its entries to the host as the service's `environment` (environment file) or `labels` (label file). No file is sent to the host.
- Compose fills `$NAME`, `${NAME}` and `${NAME:-default}` in an environment file from the stack's [variables](#variables) and from values defined earlier in the same file. A single-quoted value and an entry with `format: raw` are not interpolated. A label file is not interpolated.
- A line that refers to one of the six reserved process names, alone or after `export`, is refused with the file, the line and the name.
- The refusal reads `services.web.env_file`: app.env line 3: the variable HOME is reserved and cannot be used in a stack.
- A label file that sets a project or namespace label is refused.
- In a check result, the values of the variables a secret environment file defines are masked.

## Config and secret files

A `configs.<key>.file` or `secrets.<key>.file` names a companion file.

- Nothing is mounted from the dockmin server. For the one Compose invocation dockmin replaces each `file` source with an `environment` source and passes the content to the Compose process in a generated variable, one for each source. Compose copies it into the container.
- The content exists only in the container, at the config's or secret's target, byte for byte, `$` included. No file is written on the host.
- The generated variables cannot be named in a stack's documents or environment files.
- An entry reached through `include` is delivered the same way. Two documents that name different files for one entry are refused.
- A secret needs a secret file. A Compose config may come from a plain or a secret file. A [Swarm](Usage-Stacks-Swarm-Compose-File-Resources#configs-and-secrets) config needs a plain file.

## Secret files

A file added with the secret box ticked.

| Where | Behaviour |
|---|---|
| Stored | Encrypted with the server's encryption key, as a secret variable is |
| Shown | Never. The Files tab and the JSON API show that it is set, with no size and no digest |
| Keep | Leave the content empty on the edit page to keep the stored content. This keeps a file that stays secret only |
| Change kind | Turning a secret file plain, or a plain file secret, needs the content |
| On disk | Written to the stack's project directory only for an invocation that reads it as an environment file, with mode `0600`, and removed when the invocation ends. A file used only as a config or secret source is never written |
| Output | The whole content, each line of 8 characters or more and, for an environment file, each value after the first `=` are removed from the Compose output that is shown or stored |
| Activity | File names appear. Content never does |
| Not allowed | A secret file as a label file or a Compose file |

As with a secret variable, a value from a secret environment file is visible to anyone with access to the host's Engine API, and to administrators in the Environment variables section of the container's page unless the variable's name is secret-named. A user who can write and deploy a stack can run a container that prints its own environment.

## Add, edit and remove a file

Adding, editing or removing a file needs write access to the stack and to every container of the project ([Access](Usage-Stacks#access-and-ownership)).

1. Open the Files tab. Choose `Add file`, or `Edit` or `Remove` on a row.
2. Add: enter `Name`, paste `Content` or choose `Or choose a file`, tick `Secret file` when needed, choose `Add file`.
3. Edit: change `Content` (leave it empty to keep a stored secret) and choose `Save file`.
4. Remove: the confirmation `Remove file {name} from {stack}?` names the file and `Where it is used`. Choose `Remove file`.
5. The tab shows the notice. The stack keeps running as it is until it is redeployed.

| Item | Behaviour |
|---|---|
| Checks | The whole stack is checked with the change, `config` included, in a throwaway directory. Nothing runs on the host. Compose not ready: the button is disabled |
| Add | The content is pasted or uploaded, not both. A name already used: `A file with this name is already added. Edit it instead.` |
| Edit | The name is fixed. A plain file needs content: `Enter the file's content or choose a file to upload.` |
| Remove | Refused while any document names the file: `app.env is still used at services.web.env_file.` The confirmation lists the uses with `Edit the Compose file` and `Back to the files` |
| Changed meanwhile | If the variables or files changed after the form was opened: `This stack changed since you reviewed it; nothing was changed.` |
| Notices | `File added. Redeploy the stack to apply it.` `File saved. Redeploy the stack to apply it.` `File removed. Redeploy the stack to apply the change.` |
| Effect | The stack reads `Changed since the last deploy` until it is redeployed, unless the change leaves the inputs as they were deployed |

## Images and credentials

Images are pulled before the containers are created. Compose never contacts a registry.

| Rule | Value |
|---|---|
| Where | On the environment's host through the Docker Engine API, as an image pull from the images page does |
| Which | Each distinct `image` in the resolved model |
| Reference with neither a tag nor a digest | Pulled as `latest` |
| `Pull the images again` (redeploy) | Pulls every image |
| `pull_policy: always` | Pulled |
| Image already on the host | Not pulled |
| Image absent, `pull_policy` absent, `missing`, `if_not_present`, `daily`, `weekly` or `every_*` | Pulled |
| Image absent, `pull_policy: never` | Refused: `The image is not on this host and the pull policy is never.` |
| Invalid reference | `This image reference is not valid.` |

Credentials are chosen per reference by the rules of [Images](Usage-Images#image-references). The stack pages send an explicit choice for each reference through the credential picker ([Registries](Administration-Registries)).

| Page | Pickers shown |
|---|---|
| Check of a new stack, an edited file and an adopted project | One for each image the check reports it will pull, at most 50, under `Credentials for image pulls` |
| Redeploy confirmation | One for each image the stored file names outright. An image written with a variable appears after a refused redeploy. A stack that builds adds one for each base image of a service that will build |
| Registry with no usable set | `Anonymous (no credentials)` as text, with no control |
| Reference already bound, standard user | The binding, fixed |

| Result | Behaviour |
|---|---|
| No choice for a reference with several fitting sets | Nothing is created until each is chosen. The picker is shown with `Choose a credential set for each image in the Credentials section, then submit again.` |
| Set not usable by the user or the environment, or for another registry | Refused |
| Standard user's choice differs from the existing binding | Refused |
| After a pull | The image is bound to the set used, as after any pull ([Credential bindings](Usage-Images-Credential-Bindings#bindings)). Pulls finished before a failure are bound as well |

## See also

- [Stacks](Usage-Stacks)
- [Compose file](Usage-Stacks-Compose-File)
- [Compose file checks](Usage-Stacks-Compose-File-Checks)
- [Builds](Usage-Stacks-Builds)
- [Encryption](Administration-Encryption)
- [Stack troubleshooting](Troubleshooting-Stacks)
