Adopt makes a Compose project that is already on the host into a stack. Administrators only. A Swarm namespace is adopted from [Swarm stack lifecycle](Usage-Stacks-Swarm-Lifecycle#adopt).

## Adopt a project

1. On the stack list, find the project under `Compose projects not managed here` and choose `Adopt` ([Projects not managed here](Usage-Stacks#projects-not-managed-here)). A project whose name does not fit the [stack name](Usage-Stacks-Compose-File#stack-names) grammar reads `The name cannot be used for a stack` and has no button.
2. On the page `Adopt project`, read `Compose project on the host` (`Project`, `Containers`, `Services`, `Networks`, `Volumes`).
3. Choose `Read from host` to have dockmin read the project's files, or paste the file under `Paste the file` with its variables and files.
4. Optionally tick `Deploy now` (paste form only). Choose `Check the file` to run the checks without storing.
5. Choose `Adopt stack`. The stack page shows `Stack adopted. Nothing was changed on the host.`
6. When a read cannot produce a file, the result page reads `A file is needed`. Use the paste form ([Reasons a file is needed](#reasons-a-file-is-needed)).

| Item | Value |
|---|---|
| Unmanaged project | A `com.docker.compose.project` label on any container, network or volume of the host, with no stack of that name. Names are case-folded |
| Listed | On the stack list, for administrators: containers (running), services, networks, volumes, at most 200 projects |
| Paste form | The sections `Compose file`, `Variables`, `Files` and `After adopting` (`Deploy now`) |
| File | Pasted or uploaded, or the result of a [read from the host](#what-is-read-from-the-host) |
| Variables | As in [Variables](Usage-Stacks-Variables-and-Files#variables), or the variables of the project's [environment file](#environment-file) |
| Files | Rows as on the create form ([Companion files](Usage-Stacks-Variables-and-Files#companion-files)), or the [files the project's Compose files name](#referenced-files) |
| Checks | The [checks](Usage-Stacks-Compose-File-Checks#checks) for a new file, with the name required to exist on the host |
| Stored | A stack with origin `Adopted`, the status from the project's containers, and a control owned by the administrator |
| Host | Unchanged. Pasted: `Stack adopted. Nothing was changed on the host.` Adopted as is: `Stack adopted as is. Nothing was changed on the host, and it reads as unchanged.` |
| `Deploy now` | Paste form only. Runs a redeploy on the progress page after the adoption, listing the project's containers that deploying may recreate. Credential sets are chosen as in [Images and credentials](Usage-Stacks-Variables-and-Files#images-and-credentials) |

The actions recorded are in [Compose stacks](Reference-Activity-Events-Stacks#compose-stacks).

## What is read from the host

`Read from host` reads the project's own files from the host and shows what would be stored. Nothing is stored and nothing is started.

| Item | Value |
|---|---|
| Who | Administrators. For a standard user the read and adopt-as-is actions do not exist |
| Needs | An unmanaged project with at least one container. A project with no container records no labels and has nothing to generate from, so a file is needed |
| Order | 1. The project's own files, read through a [helper container](#helper-container). 2. When they cannot be used, a [generated file](#generated-file). 3. When neither can be produced, `A file is needed`: the result page offers only the paste form |
| Merging | Several Compose files are merged with `config`, which needs Docker Compose ([Compose requirement](Usage-Stacks-Compose-File#compose-requirement)) |
| Lock | The stack's lock, action `read` ([Locks and busy](Usage-Stacks-Deploy#locks-and-busy)) |
| Result | Held in memory ([Result](#result)) |

dockmin takes three labels from the project's containers:

| Label | Holds | Used for |
|---|---|---|
| `com.docker.compose.project.working_dir` | One absolute directory | The directory the helper container mounts |
| `com.docker.compose.project.config_files` | Comma-separated paths | The Compose files, in order |
| `com.docker.compose.project.environment_file` | Comma-separated paths, optional | The [environment file](#environment-file) |

- Every container of the project carries the same value for each label.
- The working directory and the Compose files are recorded.

| Rule | Limit |
|---|---|
| The working directory is absolute, normalised, not the root directory, free of control characters and of `:` | At most 1,024 bytes |
| Each Compose file and environment file lies inside the working directory | A relative path is taken from the working directory. No component is `.` or `..` |
| Compose files | At most 8 |
| Where dockmin's own container runs in the environment, the working directory is not equal to, inside or holding the source of any mount of that container | A mount source of the root directory refuses every directory |
| dockmin's own mounts can be established on the environment | The environment was read at the last identity check and, where dockmin's container is there, its mount list was recorded |

The Engine refuses a source that does not exist instead of creating it.

A project that breaks a rule needs a file. Each reason is in [Reasons a file is needed](#reasons-a-file-is-needed). When the identity of the environment is unverified, no file of the host is read and the file is generated.

| File | Size limit |
|---|---|
| Compose file | 128 KiB each |
| Referenced file | 64 KiB each |
| Environment file | 64 KiB each |

Each path is read as one regular file. A symbolic link, a directory, a missing path or a file over the limit is refused, and none of its content is kept or shown. A file that is not UTF-8 text, is empty or holds control characters is refused as `invalid`.

| Compose files read | Result |
|---|---|
| One file | Stored as read, with each [reference](#referenced-files) rewritten |
| Several files | Each is pre-checked as a stack file with the project's companion files, then merged in the order of the label by `config` into one `compose.yaml` |
| Several files, one naming `include` or `extends.file` | Needs a file |
| Compose refuses the merge | Needs a file |

- A merged file loses the comments, the anchors and the layout of each file. The loss is listed on the result page.
- The merged text keeps the `name` key Compose resolves; the stack name overrides it.
- A `build` section is refused. Every refusal of the [checks](Usage-Stacks-Compose-File-Checks#checks) that applies to a stored file applies to a read one.

## Referenced files

A Compose file's `env_file`, `label_file`, `configs.*.file`, `secrets.*.file`, top-level `include` paths and `extends.file` are read from the host and stored as [companion files](Usage-Stacks-Variables-and-Files#companion-files).

| Rule | Value |
|---|---|
| Where it must lie | Inside the working directory. A path is taken from the working directory, or from the directory of the included or extended file that holds it. An absolute path is accepted only inside the working directory |
| Name | The path below the working directory with each slash written `_`: `env/app.env` is stored as `env_app.env`. It must meet the file name grammar ([Companion files](Usage-Stacks-Variables-and-Files#companion-files)). Two paths that give one name, ignoring case, are refused |
| Secret | A file named as an `env_file` or a `secrets.*.file` source. A file named in both ways is secret. Every other file is plain |
| One kind per file | A file named both as an `include` or `extends.file` and as another kind of file is refused, naming the later reference |
| Text | Each reference in the stored Compose text becomes `./{name}`. Everything else in the text is kept |
| Counts | At most 20 files and 128 KiB in total. A file read once is stored once however many references name it. `include` and `extends` nest at most 4 levels |
| Refused | A path holding `$`. A reference that is not a plain or quoted single-line scalar. A reference shared through a YAML alias |

A refusal makes the project need a file. The reason is shown with the Compose path of the reference.

## Environment file

The files named by the `environment_file` label become stack variables. A `.env` file the label does not name is not read. The [variable limits](Usage-Stacks-Variables-and-Files#variables) apply. The environment file itself is not stored as a companion file.

| Rule | Value |
|---|---|
| Lines | Blank lines, lines starting with `#`, and `[export ]NAME=value` |
| Name | Meets the variable name grammar and is not reserved |
| Value, unquoted | No `$`, `"`, `'`, `\` or backtick, no ` #` comment, not starting with `#` |
| Value, quoted | In single or double quotes, closed, with no `\`, no `$` and no quote of its own kind inside |
| Repeated name | The later line wins |
| Secret variable | The name holds `PASS`, `PWD`, `SECRET`, `TOKEN`, `KEY`, `CREDENTIAL`, `AUTH`, `PRIVATE` or `DSN`, in any case, anywhere in it, or the value holds `scheme://user:password@` |
| Refused | Any other line, naming `{file}:{line}`. The value is never shown |

## Reasons a file is needed

The reason and, where it has one, the path are shown on the result page. The paste form stays available for every reason. When the project's own files cannot be used, a file is generated and the result shows `The project's own files: Not used`.

| Reason | Meaning |
|---|---|
| `labels_disagree` | Containers of the project carry different values for a label. The label is named |
| `labels_missing` | The working directory or Compose files label is not recorded. The label is named |
| `working_directory_not_absolute` | The working directory is not an absolute path |
| `working_directory_not_normalised` | The working directory has an empty, `.` or `..` component |
| `working_directory_root` | The working directory is the root directory |
| `working_directory_control_characters` | The working directory holds control characters |
| `working_directory_bind_separator` | The working directory holds `:` |
| `working_directory_too_long` | The working directory is over 1,024 bytes |
| `own_mount` | The working directory is, is inside or holds the source of a mount of dockmin's own container |
| `identity_unverified` | dockmin's own mounts cannot be established on the environment |
| `config_file_outside`, `environment_file_outside` | A Compose file or environment file lies outside the working directory |
| `too_many_config_files` | The label names more than 8 Compose files |
| `helper_image_missing` | No image of the project's containers is on the host |
| `working_directory_unmountable` | The host would not mount the working directory. The label is named |
| `missing` | The path does not exist |
| `symlink` | The path is a symbolic link |
| `not_regular_file` | The path is a directory or another kind of file |
| `too_large` | The file is over its size limit |
| `malformed`, `member_count`, `member_name`, `invalid_path` | The host's reply was not a single regular file with the requested name, or the path is not a plain path below the working directory |
| `reference_outside` | A referenced file lies outside the working directory |
| `reference_has_variable`, `reference_not_plain`, `reference_aliased` | A reference holds `$`, is not a plain or quoted single-line scalar, or is shared through a YAML alias |
| `file_name_unusable`, `file_name_collision` | A referenced file's stored name does not meet the file name grammar, or two paths give one name |
| `file_claimed_twice` | A file is named both as an `include` or `extends.file` and as another kind of file |
| `too_many_files`, `too_deep` | More than 20 referenced files, or `include` and `extends` nested deeper than 4 levels |
| `merge_unsupported`, `merge_failed` | Several Compose files, one naming `include` or `extends.file`; or Compose refused the merge |
| `environment_file_unsupported` | A line of an environment file is not supported. `{file}:{line}` is named |
| `refused_construct`, `invalid_compose`, `invalid`, `file_missing` | The text, a file or a variable fails the [checks](Usage-Stacks-Compose-File-Checks#checks) |
| `no_containers`, `invalid_service_key`, `image_missing`, `invalid_environment_name`, `too_many_services`, `secret_value_unusable` | A [generated file](#generated-file) cannot be written |

## Generated file

A file written from the inspect data of the project's running containers, used when the project's own files cannot be used. It is shown on the result page, with its losses, before anything is stored.

| Item | Value |
|---|---|
| Services | One per `com.docker.compose.service` value, at most 64. Containers marked `com.docker.compose.oneoff` are ignored. The container with the lowest number supplies the settings. A count other than 1 is written as `deploy.replicas` |
| Image defaults | Environment, labels, command, entrypoint, user, working directory and health check are written only where they differ from the image's own. An image that is not on the host is listed as a loss and its defaults are written out |
| Refused | No container of the project; a container of another project; a service name outside `[A-Za-z0-9][A-Za-z0-9._-]*`; a container with no image reference; an environment name outside `[A-Za-z_][A-Za-z0-9_.-]*`; more than 64 services; text or a variable that fails the checks |
| Restricted options | Recorded on adoption, as for any administrator's file |

| Written | From |
|---|---|
| `image` | The container's image reference |
| `command`, `entrypoint`, `healthcheck` | Where they differ from the image's |
| `environment` | The container's variables minus the image's |
| `ports`, `expose` | Published ports and exposed ports not set by the image |
| `volumes`, `tmpfs` | Named volumes, bind mounts, tmpfs mounts and anonymous volumes the image does not declare |
| `networks` | Each network with its aliases |
| `network_mode` | `host`, `none`, `bridge`. A container on another container's network: `service:{key}` when that container belongs to the project, `container:{name}` when it is named outside the project. `hostname`, `ports`, `expose` and `networks` are not written for it |
| `labels` | The container's labels minus `com.docker.compose.*` and the image's |
| `restart` | `always`, `unless-stopped`, `on-failure` and `on-failure:{N}` |
| `user`, `working_dir`, `hostname` | Where set. A hostname equal to the short container id is not written |
| `mem_limit`, `mem_reservation`, `memswap_limit`, `cpu_shares`, `pids_limit`, `cpus`, `cpuset` | Where set |
| `cap_add`, `cap_drop`, `devices`, `privileged` | Where set |
| `depends_on` | The `com.docker.compose.depends_on` label. An entry naming a service with no container is dropped and listed |
| Top-level `networks`, `volumes` | Objects named `{project}_{key}` are declared under `{key}` with defaults (a volume keeps a driver other than `local`). Every other object is `external: true`, with `name` where it differs from the key |

- A literal `$` in any written value is written `$$`.
- An environment value whose name matches the [secret names](#environment-file) becomes a secret stack variable, written `${NAME}` in the text. The variable takes the environment name. A second, different value under one name takes `{service}_{NAME}`. A name that is reserved or outside the variable grammar is rewritten to fit, with `SECRET_{N}` as the last resort. Empty values stay in the text.
- A secret value that cannot be a variable (several lines, or over 8 KiB) refuses the file. The value is never written.

Losses listed on the result page:

- Comments, anchors and the original layout.
- A `build` section: a built service is written with the image it ran.
- `profiles` and `extends`.
- Values equal to Docker's defaults, and everything the image already sets.
- Settings outside the table above: `logging`, `dns`, `extra_hosts`, `ulimits`, `sysctls`, `security_opt`, `init`, `tty`, `stdin_open`, `read_only`, `stop_signal`, `stop_grace_period`, `group_add`.
- Secret screening applies to environment values only: a secret in a command or a label is written as found.
- Network drivers, options and address pools. Project networks are declared with defaults.
- A mount that is not a volume, bind or tmpfs, and a tmpfs option other than `size` and `mode`.
- A `network_mode` naming an outside container by id only.

## Helper container

Files are read through a container that is created and removed and never started.

| Item | Value |
|---|---|
| Image | The image id of the first container of the project that has one. It is on the host, so nothing is pulled |
| Name and label | `dockmin-read-{12 hexadecimal digits}`, label `dockmin.role=file-reader` |
| State | `created`, always |
| Isolation | The working directory is mounted read-only. No network, a read-only root filesystem, all capabilities dropped |
| Read | One file at a time, from the working directory. A symbolic link in a parent directory resolves inside the helper container, never on the host |
| Removed | Within 30 seconds, after the last read, after a failed read and when the request is cancelled. Volumes are kept |
| Removal refused | Logged. The next read removes the helper as a leftover |

A file must arrive as exactly one regular-file member. A symbolic link, a directory, another kind of file, a member with links or sparse data, or a size over the limit is refused, and a file over its limit is refused before its body is downloaded. Before each read, containers carrying the label `dockmin.role=file-reader` are listed in every state:

| Found | Action |
|---|---|
| State `created`, named `dockmin-read-{12 hexadecimal digits}`, created more than 10 minutes ago | Removed |
| Any other state, or another name | Reported and left |
| A removal the host refuses | Reported as left |

## Result

The read answers a page titled `Read from host: {project} on {environment}`.

| Section | Content |
|---|---|
| Result | The project, how the file was obtained, and why the project's own files were not used or why no file was produced |
| Files on the host | Each path requested with `Read` or `Refused` and the reason. No content |
| What would be stored | The services, the number of files and variables, `What is not carried over`, and the file as it would be stored under `The file that would be stored` |
| Files and variables | A secret file reads `Secret file. Stored encrypted and never shown.` A plain file reads `Plain file, {N} bytes`. A secret variable reads `Secret` and `Not shown` |
| Hidden values | Every `environment` value in the file that is secret by its name or carries URL credentials shows `(hidden)` |
| Adopt as is | A confirmation `Adopt {project} as is on {environment}?` naming the services and saying nothing will be redeployed |
| Buttons | `Adopt as is`, `Edit in the paste form`, `Cancel`. `Back to the paste form` in the page header, and `Paste the file` when a file is needed |

| How obtained | Shown as |
|---|---|
| Own files, one | `Read from the project's files on the host` |
| Own files, several | `Read from the project's files on the host and merged into one file` |
| Running containers | `Generated from the project's running containers` |

| Held result | Value |
|---|---|
| Where | In memory in the dockmin process. Never written to disk. Lost on restart |
| Lifetime | 15 minutes |
| Capacity | 32 results, and 8 for each user. The oldest is dropped first, a user's own before anyone else's once the user holds 8 |
| Bound to | The user, the environment, the kind and the name that made it. No file content and no variable value is carried in the page |
| Used | `Adopt as is` consumes it. `Edit in the paste form` opens the paste form filled in. A secret variable and a secret file come with their names and no value |
| Gone | `The read has expired`: `The files read from the host are no longer held. Read them again.` With a link to the paste form |

## Adopt as is

`Adopt as is` stores the result of a read and redeploys nothing.

| Item | Value |
|---|---|
| Needs | A held result and no `Deploy now` |
| Checks | The [checks](Usage-Stacks-Compose-File-Checks#checks) for a new file with the name required to exist on the host, with no credential choice. `config` runs; no other Compose command |
| Host unchanged since the read | Under the stack's lock, the project's containers must be the ones the read described: each container's id and `com.docker.compose.config-hash` label, one-off containers left out |
| Host changed since the read | A `compose up` or a recreate since the read refuses the adoption. Nothing is stored and the project is read again |
| Stored | The file, variables and companion files of the result, a control owned by the administrator, origin `Adopted`, status from the project's containers |
| Deployed digests | The deployed file digest is the file's digest, and the deployed inputs digest is the inputs digest. No deployment is recorded and the last deployed time is not set |
| Result | The stack reads unchanged: [Changed since the last deploy](Usage-Stacks#statuses) shows nothing |
| Host | The helper container of the read is the only change. No container, network or volume is created, started, stopped or removed |
| Message | `Stack adopted as is. Nothing was changed on the host, and it reads as unchanged.` |
| First redeploy | Through the [redeploy confirmation](Usage-Stacks-Deploy#deploy-and-redeploy), which names the containers Compose may recreate. Compose recreates the containers whose configuration differs from the stored file |

## See also

- [Stacks](Usage-Stacks)
- [Projects not managed here](Usage-Stacks#projects-not-managed-here)
- [Deploy](Usage-Stacks-Deploy)
- [Swarm stack lifecycle](Usage-Stacks-Swarm-Lifecycle)
- [Stack troubleshooting](Troubleshooting-Stacks)
- [Files read from a host](Reference-Security#files-read-from-a-host)
- [Limits](Reference-Limits-Stacks#compose-stack-limits)
