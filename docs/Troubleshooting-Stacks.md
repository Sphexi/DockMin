Entry point for stack messages and reasons. Each group lists symptoms and links the page that holds the Message, Cause and Fix rows.

## Compose requirement

| Symptom | Page |
|---|---|
| Stack pages render and every Compose operation is refused; `compose_binary_not_found`, `compose_below_floor`, `compose_version_unreadable` or `compose_binary_untrusted` in the log | [Compose requirement](Troubleshooting-Stacks-Compose-CLI#compose-requirement) |
| `Docker Compose was not found on this server.`, the version message, or `The server is busy. Try again shortly.` | [Compose requirement](Troubleshooting-Stacks-Compose-CLI#compose-requirement) |
| The version of the binary in the image | [Compose requirement](Troubleshooting-Stacks-Compose-CLI#compose-requirement) |

## Deploy errors

| Symptom | Page |
|---|---|
| A deploy, redeploy, start, stop, restart or remove is refused: changed since review, busy, protected, not deployed, not running, restricted, too many operations | [Deploy errors](Troubleshooting-Stacks-Deploy#deploy-errors) |
| Log views refused, logs not available, a log format refused, an expired read | [Logs and reads](Troubleshooting-Stacks-Deploy#logs-and-reads) |
| `Docker Compose exited with status {N}.`, a failed pull, an unknown outcome, a host that cannot be reached | [Compose operation failures](Troubleshooting-Stacks-Deploy#compose-operation-failures) |
| Removing a stack with volumes, dismissing a project entry | [Remove and dismiss](Troubleshooting-Stacks-Deploy#remove-and-dismiss) |

## File and build refusals

| Symptom | Page |
|---|---|
| A stack name or the create form is refused | [Names and the create form](Troubleshooting-Stacks-Compose-File#names-and-the-create-form) |
| `Docker Compose rejected the file`, a refused construct, a restricted option, a file that is too large, an image that is missing | [File checks](Troubleshooting-Stacks-Compose-File#file-checks) |
| A key, instruction or limit the file breaks: services, networks, volumes, replicas, `include`, `extends` | [Refused constructs and product limits](Troubleshooting-Stacks-Compose-File#refused-constructs-and-product-limits) |
| A volume or network already exists and does not belong to the stack | [Objects that already exist](Troubleshooting-Stacks-Compose-File#objects-that-already-exist) |
| A container name or published port is already in use | [Name and port collisions](Troubleshooting-Stacks-Compose-File#name-and-port-collisions) |
| A variable name, a secret value or a reveal is refused; a stored secret cannot be read | [Variables and secrets](Troubleshooting-Stacks-Variables-and-Files#variables-and-secrets) |
| A companion file is refused, missing or still in use | [Companion files](Troubleshooting-Stacks-Variables-and-Files#companion-files) |
| A credential choice is required or a credential set cannot be used; the image is not on the host | [Images and credentials](Troubleshooting-Stacks-Variables-and-Files#images-and-credentials) |
| A build is refused: administrator only, buildx, secret argument, image name, base image | [Build refusals](Troubleshooting-Stacks-Builds#build-refusals) |
| A build context upload or an archive is refused | [Build contexts](Troubleshooting-Stacks-Builds#build-contexts) |
| A key of the `build` section is refused | [Build section](Troubleshooting-Stacks-Builds#build-section) |
| `Dockerfile line {N}: {message}` | [Dockerfile rules](Troubleshooting-Stacks-Builds#dockerfile-rules) |

## Swarm stack errors

| Symptom | Page |
|---|---|
| A reason on a Swarm stack operation | [Swarm stack errors](Troubleshooting-Stacks-Swarm#swarm-stack-errors) |
| A Swarm stack name is refused, or an adopt names no stack | [Names and adopt](Troubleshooting-Stacks-Swarm#names-and-adopt) |
| A Swarm check or a standard-user restriction refuses the file | [Checks and standard user restrictions](Troubleshooting-Stacks-Swarm#checks-and-standard-user-restrictions) |
| Docker refuses an object, a redeploy times out, a namespace cannot be dismissed | [Create, deploy, remove and dismiss](Troubleshooting-Stacks-Swarm#create-deploy-remove-and-dismiss) |
| An object name or label is refused | [Object names and labels](Troubleshooting-Stacks-Swarm-File#object-names-and-labels) |
| A key has no Swarm form or fails translation | [Refused keys](Troubleshooting-Stacks-Swarm-File#refused-keys) |
| A config or secret is refused | [Configs and secrets](Troubleshooting-Stacks-Swarm-File#configs-and-secrets) |
| A network or volume is unavailable or differs | [Networks and volumes](Troubleshooting-Stacks-Swarm-File#networks-and-volumes) |
| An object already exists, or a published port collides | [Existing objects and port collisions](Troubleshooting-Stacks-Swarm-File#existing-objects-and-port-collisions) |

## Git sources

| Symptom | Page |
|---|---|
| `The repository could not be used` with an address, TLS, authentication, redirect or protocol message; a `git_*` code in a source's `Last check result` | [Reaching the repository](Troubleshooting-Stacks-Git#reaching-the-repository) |
| A reference, path, file, size, busy or pinned-commit message; `git_commit_not_fetchable` | [Reading the content](Troubleshooting-Stacks-Git#reading-the-content) |
| `git_managed`, `git_file_conflict`, `commit_pinned`, `not_git_backed`, `credential_unreadable` | [Stack and template rules](Troubleshooting-Stacks-Git#stack-and-template-rules) |

## Compose invocation

| Symptom | Page |
|---|---|
| The arguments and time limits of a Compose command | [Compose invocation](Troubleshooting-Stacks-Compose-CLI#compose-invocation) |
| `Docker Compose produced more output than dockmin accepts.` | [Compose invocation](Troubleshooting-Stacks-Compose-CLI#compose-invocation) |
| The environment, proxy and TLS material a Compose process receives | [Compose invocation](Troubleshooting-Stacks-Compose-CLI#compose-invocation) |

## Files on the server

| Symptom | Page |
|---|---|
| Where a stack's files are written and which are removed | [Files on the server](Troubleshooting-Stacks-Compose-CLI#files-on-the-server) |
| Edits made to a project directory are gone | [Files on the server](Troubleshooting-Stacks-Compose-CLI#files-on-the-server) |
| A container label shows a directory beneath the data directory | [Files on the server](Troubleshooting-Stacks-Compose-CLI#files-on-the-server) |

## See also

- [Stacks](Usage-Stacks)
- [Deploy](Usage-Stacks-Deploy)
- [Adopt](Usage-Stacks-Adopt)
- [Swarm stack lifecycle](Usage-Stacks-Swarm-Lifecycle)
- [Stacks from a repository](Usage-Stacks-Git)
- [Git sources](Troubleshooting-Stacks-Git)
- [Troubleshooting](Troubleshooting)
- [Configuration](Reference-Configuration)
