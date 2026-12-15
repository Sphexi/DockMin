Compose binary, version and process-limit messages, the arguments dockmin passes to Compose, and the files dockmin keeps for each stack on the server.

## Compose requirement

| Message | Cause | Fix |
|---|---|---|
| Stack pages render and every Compose operation is refused. The log has `compose_binary_not_found` and a non-fatal `startup_check_failed` with `check` `compose_cli` | No Compose binary was found | In the image the binary is at `/usr/local/libexec/docker/cli-plugins/docker-compose`. Outside the image, install Compose v2.32.0 or later, or set `DOCKMIN_COMPOSE_BINARY` to it. Restart |
| The log has `compose_below_floor`. The environment page shows the badge `Below the required v2.32.0` | The binary is older than v2.32.0 | Install a newer binary. The image carries v5.5.1. Restart: the version is read once at start |
| The log has `compose_version_unreadable` | The binary does not print a version | Check the binary. The next page load or operation tries again, at most once a minute |
| The log has `compose_binary_untrusted` with a path | The binary or its directory is not owned by root or the process user, or is writable by group or others | Correct ownership and mode. The search continues and skips that path |
| `Docker Compose was not found on this server.` (reason `compose_unavailable`) | No binary. The banner `Docker Compose is not ready` is shown | See the first row |
| `Docker Compose <version> is installed on this server; dockmin requires <floor> or later.` (reason `compose_version_unsupported`) | A version below the floor | See the second row |
| `The server is busy. Try again shortly.` (reason `compose_busy`) | No Compose process slot was free. At most 4 Compose commands on hosts and 2 file checks run at once | Retry when running operations end |

```bash
docker compose exec dockmin /usr/local/libexec/docker/cli-plugins/docker-compose version
```

The command prints the version of the binary the image carries. For a container started with `docker run`, write `docker exec dockmin` in place of `docker compose exec dockmin`. The requirement is described in [Compose requirement](Usage-Stacks-Compose-File#compose-requirement).

## Compose invocation

dockmin runs the Compose binary directly, with an argument list and no shell, from the stack's project directory.

| Command | Arguments after the common ones | Time limit |
|---|---|---|
| Version | `version --format json` | 10 s |
| Check | `config --format json`, with `--profile *` | 30 s |
| Containers | `ps --all --format json` | 30 s |
| Deploy, redeploy | `up --detach --pull never --no-build` [`--remove-orphans`] | `DOCKMIN_COMPOSE_TIMEOUT_SECONDS`, plus 30 minutes for each image built in the operation |
| Remove | `down` [`--remove-orphans`] | Same |
| Start, stop | `start`, `stop` | Same |
| Restart | `stop {services}` then `start {services}`, at most 256 service names | Same, for both together |

- Process limits: at most 4 Compose processes run at once on the server. A check waits up to 5 seconds for a slot and an operation up to 30 seconds, within its time limit. Operations are limited by `DOCKMIN_COMPOSE_TIMEOUT_SECONDS` (default 600, 60 to 3600) ([Configuration](Reference-Configuration#docker-compose)).
- Common arguments: `--progress json --ansi never --project-name {name} --project-directory {directory} --file {directory}/compose.yaml --env-file {empty file}`. The empty `--env-file` stops Compose reading a project `.env`. A stack with config or secret files, or a deployment that built images ([override](Usage-Stacks-Builds#deploy-with-a-build)), adds `--file {work directory}/sources.yaml` after the stack's file ([Config and secret files](Usage-Stacks-Variables-and-Files#config-and-secret-files)). Builds run through buildx, not Compose ([buildx invocation](Usage-Stacks-Builds#deploy-with-a-build)).
- Output is read only in machine-readable form. Human-readable output is never parsed.
- One time limit covers the image pulls and the Compose command of an operation. At the limit the process group receives `SIGTERM`, then `SIGKILL` after 10 seconds. The result is an unknown outcome (reason `outcome_unknown`).
- The process environment is built from nothing; the server's environment is not inherited.

| Variable | Value |
|---|---|
| `PATH` | `/usr/local/bin:/usr/bin:/bin` |
| `HOME`, `TMPDIR` | Empty directories in the invocation's work directory |
| `DOCKER_CONFIG` | A directory holding `{}`. No registry credentials, no credential helper |
| `LANG`, `LC_ALL` | `C.UTF-8` |
| `TZ` | `UTC` |
| `NO_COLOR` | `1` |
| `DOCKER_CLI_HINTS`, `COMPOSE_MENU` | `false` |
| `DOCKER_HOST` | `unix://{socket path}` or `tcp://{host}:{port}`, from the environment |
| `DOCKER_TLS_VERIFY`, `DOCKER_CERT_PATH` | `1` and the invocation's `tls` directory. Remote environments only |
| The stack's variables | Name and value |
| A generated variable for each config or secret read from a file | The content of that file, one variable for each file, numbered from 1. Present only for a stack with such files |

- Proxy variables are never set. The Docker host is reached directly.
- For a TCP environment, every address the host resolves to must pass the [address policy](Reference-Security#address-policy) before the process starts. Compose resolves the name again itself.
- A remote environment's CA, client certificate and decrypted client key are written to the invocation's work directory (directory `0700`, files `0600`) for the life of one invocation. The directory is removed when the invocation ends, whether it succeeded, failed or timed out, and anything left by a crash is removed at start.
- The host's certificate is verified against the environment's CA only.

| Message | Cause | Fix |
|---|---|---|
| `Docker Compose produced more output than dockmin accepts.` | Compose wrote more than 8 MiB to its standard output | The cap is fixed. See [Compose invocation](#compose-invocation) and [Operation progress](Usage-Stacks-Deploy#operation-progress) |

The last 500 progress events and 200 error lines of an invocation are kept, and a line is cut at 64 KiB.

## Files on the server

Beneath the data directory:

| Path | Content |
|---|---|
| `stacks/{token}/compose.yaml` | The working copy of one stack's file. `{token}` is 32 random hexadecimal digits chosen at create. The directory is `0700`, the file `0600` |
| `stacks/{token}/{file name}` | A [companion file](Usage-Stacks-Variables-and-Files#companion-files) that Compose reads as an environment file or as a Compose file, written before an invocation, `0600`. Not present for a file used only as a config or secret source |
| `stack-import/` | One file for each held stack import upload ([Stack import](Usage-Export-Import-Stacks#import-a-compose-stack)) |
| `compose-work/` | Per-invocation work directories ([Data directory](Reference-Deployment#data-directory)). A build's work directory holds the extracted [build context](Usage-Stacks-Builds#build-contexts), deleted when the build ends |

| Rule | Value |
|---|---|
| Authority | The database holds the file and the companion files. The project directory is rewritten before every invocation. Edits to it are lost |
| Reconciled | Before each invocation every entry that is not `compose.yaml` or a plain file the invocation reads is removed: other files, symlinks (never followed) and directories |
| Secret files | Written only for an invocation that reads them as environment files, and removed when it ends. At start, everything except `compose.yaml` is removed from every project directory |
| Plain files | Remain in the directory until the next invocation or the next start |
| Directory content | `compose.yaml` and plain companion files. No variable value is written there |
| Relative bind sources | A relative host path in `volumes` is resolved by Compose against `stacks/{token}/` and sent to the Docker host as that path. Bind mounts are administrator-only |
| Removed | When the stack is removed or forgotten |
| Orphans | Directories with no stack are removed at start and after an environment is deleted. Directories younger than 10 minutes are kept after a delete |

Compose records the project directory, file path and environment file path as `com.docker.compose.project.*` labels on the project's containers. Anyone who can read a container's labels sees a random directory name beneath the data directory.

## See also

- [Stack troubleshooting](Troubleshooting-Stacks)
- [Deploy errors](Troubleshooting-Stacks-Deploy)
- [Docker Compose requirement](Usage-Stacks-Compose-File#compose-requirement)
- [Configuration](Reference-Configuration#docker-compose)
