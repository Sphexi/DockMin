The checks dockmin runs on a Compose file, the constructs it refuses, and the comparison with objects already on the host.

## Checks

Create, save, every deploy and redeploy, and the check buttons run the steps below in order. A deploy repeats all of them when it runs and trusts nothing from the form. Adding, editing or removing a [file](Usage-Stacks-Variables-and-Files#companion-files) runs them on the whole stack with the change applied, and stores nothing when one fails.

| Step | Applies to | What it checks |
|---|---|---|
| 1 | Everyone | Name, file intake, YAML rules, variables |
| 2 | Everyone | [Refused constructs](#refused-constructs) in the file and in the companion files it names |
| 3 | Everyone | Docker Compose resolves the file (`config`) with every profile enabled |
| 4 | Everyone | The same refusals and the product limits on the resolved model |
| 5 | Everyone | [Reserved labels](#reserved-labels) |
| 6 | Standard users | [Restrictions](Usage-Stacks-Compose-File#standard-user-restrictions), including external volumes and networks |
| 7 | Everyone | Project object names are valid Docker names: `A volume or network name is not a valid Docker name.` |
| 8 | Everyone | [Container names and published ports](#name-and-port-collisions), where the operation asks for it |
| 9 | Everyone | [Objects that already exist](#objects-that-already-exist) |
| 10 | Everyone | Images to pull, and for a deployment the [credential sets](Usage-Stacks-Variables-and-Files#images-and-credentials) |

- Step 2 runs again, on the stored file and files, before every Compose command: start, stop, restart, remove, deploy and redeploy. A stored text that fails it records a failure and Compose does not run.
- A check of a candidate runs in a throwaway project directory that holds the candidate file and files, and is removed afterwards. It never touches the stack's own directory.
- Step 3 failure reads `Docker Compose rejected this file.` with Compose's own error text in a collapsible block (`Docker Compose output`), scrubbed of secret values and of the data directory path. Past its 30 second limit it reads `Docker Compose did not finish checking this file in time.`
- An administrator is not refused by step 6. The options an administrator's file uses are listed in the check result.
- For an administrator on a stored Compose stack, steps 2 and 4 admit a `build` section by the rules of [Builds](Usage-Stacks-Builds). Create, adopt and standard users get `build` refused.
- A passing check shows `The file is valid`, the note `Docker Compose resolved the file. Nothing was stored or run.`, the facts `Services`, `Images`, `To pull on deploy` (`None: the host has every image` when empty), `Networks` and `Volumes`, and a table of services (`Service`, `Image`, `Ports` (the first 8), `Networks`, `Mounts`). Secret values are masked.
- A refusal shows `Check the form` (or the refusal's title) and each message with its Compose path. For a standard user it adds a table `Where in the file` / `What is refused`.
- Messages, causes and fixes: [Stack troubleshooting](Troubleshooting-Stacks#deploy-errors).

### YAML rules

| Rule | Limit |
|---|---|
| Documents | One, in the Compose file and in each companion Compose file |
| Duplicate keys in a mapping | Refused |
| Aliases | At most 64 |
| Nesting | At most 64 levels |
| Values after aliases and merge keys are expanded | At most 200,000 |
| YAML tags | Core schema only. `!reset`, `!override` and any other tag are refused in a file a user writes |
| Timestamps | Read as text |
| Top level | A mapping |

### Product limits

| Limit | Value |
|---|---|
| Services | 50 |
| Networks the project creates | 50 |
| Volumes the project creates | 50 |
| `scale`, `deploy.replicas` per service | 20 |
| `container_name` | Must not be 64 hexadecimal digits |

## Refused constructs

Refused for everyone, administrators included. A construct that makes Compose read a file on the dockmin server other than one of the stack's [companion files](Usage-Stacks-Variables-and-Files#companion-files), or run a program there, is refused before Compose reads the file. The only keys that name a file are the [admitted keys](Usage-Stacks-Variables-and-Files#companion-files), and they name a companion file by the [reference rule](Usage-Stacks-Variables-and-Files#companion-files).

Each refusal names the Compose path before its message, as in `services.web.env_file[0]`: Name a file added to this stack, as `name` or `./name`. A refusal found inside a companion Compose file or environment file names the file and, for an environment file, the line.

| Where | Refused |
|---|---|
| Top level | `include` spelled in another case, `include` that is not a list, an entry that is neither a reference nor a mapping, an entry with a key other than `path` |
| Top level | `models`, and any key other than `name`, `services`, `networks`, `volumes`, `configs`, `secrets`, `version`, `include` and `x-*` |
| Service | `build`, except an administrator's on a stored Compose stack; `pull_policy: build` |
| Service | `provider`, `develop` |
| Service | `env_file`, `label_file` or `extends.file` spelled in another case |
| Service | An `env_file` mapping with a key other than `path`, `required` and `format`; a `required` that is not a boolean; a `format` that is not text |
| Anywhere a key names a file | A value that breaks the reference rule: absolute, `..`, a subdirectory, `~`, a URL, `oci://`, a Git reference, empty, or holding `$` |
| `configs.*`, `secrets.*` | `file` spelled in another case; a source other than `content`, `environment` or `file` |
| Under `services`, `configs`, `secrets` or `include` | A YAML merge key (`<<`) |
| Anywhere | A key that is not text |
| Any key or value | A reference `$NAME` or `${NAME...}` naming one of the six names below, or a variable dockmin generates for a config or secret source |
| `environment` of a service, hook or config source | An entry naming one of the six names without a value; a variable name containing `$` |

- Keys are compared after the YAML is decoded, trimmed and case-folded, so quoting, escapes and respelling do not get past the check.
- The same rules, apart from references and `environment` entries, run again on the model Compose resolves. A top-level key outside the supported set there is refused. Every file path that remains in `env_file`, `label_file` or `extends.file` must be the path of a companion file. A `file` source of a config or secret is always refused there, because dockmin replaced it with an `environment` source ([Config and secret files](Usage-Stacks-Variables-and-Files#companion-files)).
- The six names are matched in exact case, in nested defaults too (`${A:-${DOCKER_HOST}}`). `docker_host` is not refused. A `$` written as a YAML escape is decoded first, so it is matched. `$$` is a literal `$` and names nothing. A reference in a YAML comment is ignored.
- An entry with a value is not refused: `DOCKER_HOST=tcp://example`.
- Write `$$HOME` for a variable the container's shell should expand. `$HOME` and `${HOME}` are refused.
- A `configs` or `secrets` entry takes only `content`, `environment`, `file`, `name`, `labels` and `x-*`, and needs one of `content`, `environment` or `file`.
- The six-name and `$` refusals apply to Compose and Swarm stacks, on create, edit, `Check the file`, adopt and redeploy.

### Names the Compose process carries

| Name | Holds in the Compose process |
|---|---|
| `DOCKER_HOST`, `DOCKER_TLS_VERIFY`, `DOCKER_CERT_PATH` | The Docker target |
| `DOCKER_CONFIG`, `HOME`, `TMPDIR` | A path on the dockmin server |

These six are separate from the [reserved variable names](Usage-Stacks-Variables-and-Files#variables) that govern the variables defined for a stack.

## Reserved labels

The labels `com.docker.compose.project`, `com.docker.stack.namespace` and `com.docker.swarm.service.id` are refused, whatever their case and surrounding whitespace, on a service's `labels` and `deploy.labels`, and on the `labels` of a network or volume. Compose sets the project label itself.

A label set by a [label file](Usage-Stacks-Variables-and-Files#companion-files) is read from the resolved model and refused in the same way. The message reads `The stack membership labels are set by the product.`

## Objects that already exist

Compose reuses a network or volume whose name matches one the project would create. The check applies to everyone.

| Rule | Value |
|---|---|
| Checked | Each volume the project creates (not `external`), by its resolved name; each network the project creates, and `{name}_default` when a service uses the default network |
| Absent | Accepted |
| Present | Accepted only when its `com.docker.compose.project` label equals the stack name and it has no access control of its own |
| Volume present with a driver other than `local` or with driver options, or network present with a driver other than `bridge` | Refused for a standard user. Compose mounts an existing volume with the options it was created with, even when the file no longer names them |
| Mount of a present container, at a target the service leaves without a named source | Compose carries it into the new container. Refused for a standard user when it is a host path, a host-backed volume, or a volume the user may not write |
| Otherwise | Refused: `Volume shop_data already exists and does not belong to this stack.` Several are joined with `; ` |
| Volume that does not exist but has a control | The control is stale. It is released when the project creates the volume |
| Locks | The project's volume names are held from this check until `up` returns. A volume create or remove of the same name answers busy |
| After `up` | The project's networks and volumes are read again. Any that has no project label, or has a control of its own, is recorded on the deploy's activity row |

A volume or network a standard user made on the volume or network pages has a control and no project label. A stack that declares the same name is refused until that object is removed ([Volumes](Usage-Volumes), [Networks](Usage-Networks)).

## Name and port collisions

For Compose stacks. The file's explicit container names and published host ports are compared with the containers on the host. The host is read once, when the check runs. The check writes nothing.

| Operation | Runs the check | Effect of a refusal |
|---|---|---|
| `Check the file` for a new stack, an existing stack and an adoption | Yes | The result shows the refusal |
| `Create and deploy` | Yes, in the create step and again in the deploy step | The form shows the refusal. A deploy step that refuses leaves the stack stored |
| Redeploy confirmation | Yes, on the stored file | The refusals are listed under `Resolve these before redeploying` and the redeploy button is disabled |
| Redeploy | Yes, before the job starts and again in the job | The page shows the refusal |
| JSON API create and redeploy | Yes, in the create step and again in the deploy step; and in the redeploy | Refused before any image is pulled. The answer carries the refusals and the warnings |
| Save, start, stop, restart, redeploy by the container updater | No | |

- The check is advisory. A container started after it ran is not seen. Docker's own error at deploy is final.
- The containers of the stack being checked are left out, so a stack does not collide with itself.
- A stored file that Compose cannot resolve is not checked on the redeploy confirmation, which warns that the file could not be checked.

### What is compared

| Claim in the file | Compared with | Refused when |
|---|---|---|
| `container_name` | The exact names of the containers outside the stack, in any state | A container outside the stack has the name |
| `ports` entry with a `published` port or range | The published host ports of the containers outside the stack, by protocol (`tcp` when the entry names none) | A running, paused or restarting container publishes an overlapping port at an overlapping address |

| Rule | Value |
|---|---|
| Entries without `published` | Not checked |
| Address overlap | An entry with no `host_ip`, `0.0.0.0` or `::` overlaps every address. Two specific addresses overlap when they are equal. An IPv4-mapped IPv6 address is read as its IPv4 form |
| Holder running or paused | Its published ports as the container list reports them |
| Holder in any other state | The port bindings in its configuration, read for at most 50 containers: restarting ones first, then the most recently created |
| Restarting holder | Refuses, like a running one |
| Stopped holder (`created`, `exited`, `dead` and any other state) | Warns |

### Refusals and warnings

- A refusal names the container name or port, and the holder with its short id.
- The file may publish at most 1024 host ports in all entries together. Past it the port check is skipped and the file is refused. Container names are still checked.
- At most 20 refusals or warnings are listed, then `and N more.`
- Warnings are listed under `Check these before you deploy` and do not stop an operation. A passing check counts them (`The file is valid. 2 services. 1 warning.`). `Create and deploy` shows the first 3 on the progress page.
- A warning is given for a stopped container with an overlapping binding; when the host's container list is too large to read; when more than 50 containers are restarting or stopped, or one's configuration could not be read; and when a restarting or stopped container has more than 512 port bindings.
- Messages: [Stack troubleshooting](Troubleshooting-Stacks#deploy-errors).

### Containers the user cannot see

| Item | Shown |
|---|---|
| Holder | `another container` in place of its name |
| Container id | Omitted |
| Address | The one the file declares, not the one the container binds |
| Stopped holder | One warning for the service: a container you cannot see has a stopped port binding that overlaps the ports the service publishes |

A container the user cannot see refuses like any other. No count, name or id of it is shown.

## See also

- [Compose file](Usage-Stacks-Compose-File)
- [Variables and files](Usage-Stacks-Variables-and-Files)
- [Builds](Usage-Stacks-Builds)
- [Deploy](Usage-Stacks-Deploy)
- [Stack troubleshooting](Troubleshooting-Stacks)
- [Limits](Reference-Limits-Stacks#compose-stack-limits)
