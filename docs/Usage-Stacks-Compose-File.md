The Compose file of a stack: the Compose requirement, stack names, creating a stack, the editor and the restrictions on standard users.

## Compose requirement

Compose stacks need Docker Compose v2.32.0 or later as a standalone binary on the dockmin server. Swarm stack operations that read or check a file need it too.

| Item | Value |
|---|---|
| Binary | Found as described in [Compose binary location](Reference-Deployment#compose-binary-location). `DOCKMIN_COMPOSE_BINARY` sets its path ([Configuration](Reference-Configuration#docker-compose)) |
| Read | Once at start, within 10 seconds. While no version has been read, a later page load or operation tries again, at most once a minute |
| Applies to | Every environment. Compose runs on the dockmin server and connects to the environment's host |
| Recorded | The version is written to the environment's `Compose CLI` value by each successful stack operation and status refresh ([Environments](Usage-Environments)) |
| Replaced binary | Not noticed until dockmin restarts |

| Verdict | Stack lists and pages | Operations |
|---|---|---|
| Ready | Normal | Normal |
| No usable binary | Render from the host. A banner reads `Docker Compose is not ready` | Refused |
| Older than v2.32.0 | Render from the host. The banner shows `Installed` and `Required` | Refused |

- The banner ends `Stacks can still be listed and read. Anything that runs Compose is refused until this is fixed.`
- Checking a file runs Compose, so it is refused in the same way.
- dockmin starts whatever the verdict. A missing or old binary is logged once at start.
- The environment page states `below the required v2.32.0` beside an older recorded version, and `Not checked` while none is recorded.
- To fix a refusal: install the binary on the dockmin server, or set `DOCKMIN_COMPOSE_BINARY`, then restart dockmin. The refusal messages are in [Stack troubleshooting](Troubleshooting-Stacks#compose-requirement).

## Stack names

| Rule | Value |
|---|---|
| Grammar | 1 to 63 characters from `a-z`, `0-9`, `-`, `_`; the first is a letter or digit. Leading and trailing whitespace is trimmed first |
| Message | `Use 1 to 63 lower-case letters, digits, '-' and '_', starting with a letter or digit.` |
| Other input | Refused, never changed. `Shop` is refused, not turned into `shop`. The form keeps what was typed |
| Unique | Within the environment |
| `name:` in the file | Overridden by the stack name |
| Rename | Not possible |

A name is in use when any of these exist, in any case:

- A stack of either kind with that name.
- A container, network or volume on the host whose `com.docker.compose.project` label equals the name.
- When the daemon reports Swarm: a service, config, secret or network whose `com.docker.stack.namespace` label equals the name, or a container or volume that carries that label.

The refusal reads `A stack or Compose project with this name already exists on this environment.` When the host cannot be read in full, the name is not known to be free and the create is refused. An existing project on the host cannot be created over; adopt it ([Adopt](Usage-Stacks-Adopt)).

## Create a stack

Administrators, and standard users with create access in the environment on a remote environment, may create a stack. A standard user on a local socket environment may not.

1. Choose the environment in the sidebar's environment switcher, then `Stacks`.
2. Choose `Create stack`.
3. Enter `Name`. Paste the Compose file into `File contents`, or use `Or choose a file`.
4. Add `Variables` rows if the file uses them, and `Files` rows for the companion files it names. If the form shows `Credential set for <reference>`, choose a set or `Anonymous (no credentials)`.
5. Optionally choose `Check the file`. It stores nothing and changes nothing on the host. A passing check reads `The file is valid` ([Checks](Usage-Stacks-Compose-File-Checks#checks)).
6. Choose `Create and deploy`. The progress page shows the create step, then the deploy. On success it reads `Deployed {name}.` and offers `Open stack`.
7. When the page shows a refusal, the form keeps what was typed. Read the message and the Compose path beside it ([Stack troubleshooting](Troubleshooting-Stacks#deploy-errors)).

| Field | Rule |
|---|---|
| Name | [Stack names](#stack-names). Cannot be changed later |
| Compose file | Pasted text or one uploaded file (`.yaml`, `.yml`), not both |
| Variables | Rows of `Name`, `Value` and a `Secret` box ([Variables](Usage-Stacks-Variables-and-Files#variables)). `Add rows` adds more |
| Files | Rows of `Name`, `Secret file`, `Content` or `Or choose a file`. Rows left empty are ignored ([Companion files](Usage-Stacks-Variables-and-Files#companion-files)) |
| Credential sets | One choice for each image that needs one ([Images and credentials](Usage-Stacks-Variables-and-Files#images-and-credentials)) |

Create is always followed by a deployment. Two recorded operations run in sequence on one progress page.

| Step | Effect |
|---|---|
| 1. Create | The name is reserved, the file, variables and files are checked, the stack is stored and its access control is created. Nothing changes on the host |
| 2. Deploy | [Deploy](Usage-Stacks-Deploy#deploy-and-redeploy) |

- A failed step 2 leaves the stack stored with the recorded status. Edit it and redeploy.
- When no job slot is free after step 1, the stack exists and was not deployed. The page says `The stack exists but was not deployed; redeploy it from its page.`
- `Check the file` runs the same checks as step 1, stores nothing and runs nothing on the host.
- A template fills `Name` and `File contents` with a generated one-service file, with the note `The file below is generated from the template. Review it before you create the stack.` ([Templates](Operations-Templates#create-a-stack-from-a-template)).
- On the local environment an administrator sees `This environment is the host dockmin runs on. A stack deployed here runs on that host.`
- A Compose file kept in a Git repository is created with the second form, `From a repository` ([Stacks from a repository](Usage-Stacks-Git)).

### Compose file

| Rule | Value |
|---|---|
| Source | The text box or one uploaded file. Both: `Use either the text box or a file, not both.` Neither: `Paste a Compose file or choose one to upload.` |
| Size | At most 128 KiB as UTF-8: `The Compose file can be at most 128 KiB.` |
| Encoding | Strict UTF-8: `The Compose file must be UTF-8 text.` A leading byte order mark is removed. Line endings are kept |
| Characters | NUL and control characters other than tab, line feed and carriage return are refused |
| Empty | `The Compose file is empty.` |
| Stored | The text as submitted, with its SHA-256 digest |

## Editor

The Compose file box of the create, edit and adopt forms, and the content box of a plain companion file, are code editors.

| Item | Behaviour |
|---|---|
| With script | Line numbers beside the text, and a status line `Line N, column M` for the caret. Lines do not wrap |
| Without script | A plain text box. Every form works and posts the same text |
| Keyboard | Tab moves focus out of the box. It does not insert a tab. Nothing is coloured, indented or completed |
| Go to line | A refusal found in the text links to its line: `Go to line N`. The link puts the caret at the start of that line |
| Lines named | A YAML syntax error, a repeated key, a refused construct or reference, a line of an environment file, and, for a companion Compose file, the line within that file |
| Restricted option | A restricted option of the resolved file names a line when its path is written out in the text |
| No line | Docker Compose's own error text, shown as printed |

## Standard user restrictions

Administrators are not restricted. For a standard user the resolved model is checked against allow-lists. A key outside its list is refused whatever its value, including a key spelled in another case or added by a newer Compose. The refusal names the Compose path (`services.web.privileged`) and reads `Only administrators may use {restricted use}.` An unlisted key reads `This option is not recognised, so only administrators may use it.`

The model is read after Compose has merged in the values of `env_file` and `label_file` and the services reached through `extends` and `include`. An option set in an environment file, a label file or a companion Compose file is checked as if it were written in the stack's file. Each service is also converted to a container create request and checked with the rules of [Containers](Usage-Containers-Create).

### Service keys

Allowed:

- `image`, `command`, `entrypoint`, `environment`, `env_file`, `label_file`, `working_dir`, `user`, `hostname`, `domainname`, `tty`, `stdin_open`, `init`, `read_only`, `stop_signal`, `stop_grace_period`, `healthcheck`, `restart`, `mac_address`, `shm_size`, `group_add`, `dns`, `dns_opt`, `dns_search`, `extra_hosts`, `cap_drop`, `ports`, `expose`, `tmpfs`, `labels`, `container_name`, `platform`, `profiles`, `depends_on`, `scale`, `pull_policy`, `attach`, `x-*`
- `mem_limit`, `mem_reservation`, `memswap_limit`, `mem_swappiness`, `cpus`, `cpu_shares`, `cpu_period`, `cpu_quota`, `cpuset`, `cpu_count`, `cpu_percent`, `pids_limit`

Refused when the value is not empty, false or zero: `privileged`, `cap_add`, `devices`, `device_cgroup_rules`, `gpus`, `volumes_from`, `links`, `external_links`, `cgroup_parent`, `userns_mode`, `uts`, `sysctls`, `storage_opt`, `oom_kill_disable`, `cpu_rt_period`, `cpu_rt_runtime`, `annotations`. Any other key, including `use_api_socket` and `credential_spec`, is refused.

Allowed with conditions:

| Key | Allowed | Refused |
|---|---|---|
| `oom_score_adj` | Zero or positive | Negative |
| `ulimits` | Every limit except a non-zero `rtprio` | A non-zero `rtprio`, which grants real-time scheduling |
| `volumes` | `type: volume` (anonymous, a project volume or an [external volume](#external-volumes-and-networks)) with `read_only`, `consistency`, `volume.nocopy`, `volume.subpath`; `type: tmpfs` with `tmpfs.size`, `tmpfs.mode` | Bind mounts, other mount types, other mount keys |
| `networks` | Per network: `aliases`, `ipv4_address`, `ipv6_address`, `mac_address`, `priority`, `gw_priority` | `driver_opts`, a network named `host`, `container:` networks |
| `network_mode` | Absent, `bridge`, `none` | `host`, `service:*`, `container:*` |
| `ipc` | `private`, `shareable`, `none` | Any other value |
| `pid` | Absent, `private` | Any other value |
| `cgroup` | `private` | `host` |
| `security_opt` | `no-new-privileges`, `no-new-privileges:true` | Any other value |
| `logging` | Driver `json-file`, `local`, `none`; options `max-size`, `max-file`, `compress`, `mode`, `max-buffer-size` | Other drivers and options |
| `runtime`, `isolation` | The daemon's default runtime; `default` | Any other value |
| `deploy` | `replicas`; `mode: replicated`; `restart_policy` (`condition`, `delay`, `max_attempts`, `window`); `resources.limits` (`cpus`, `memory`, `pids`); `resources.reservations` (`cpus`, `memory`); an empty `placement` | Reserved devices; any other key |
| `blkio_config` | `weight` | Device keys; any other key |
| `configs`, `secrets` (service) | Entries with `source`, `target`, `uid`, `gid`, `mode` | Any other key |
| `post_start`, `pre_stop` | Entries with `command`, `user`, `working_dir`, `environment` | `privileged: true`; other keys |

### Networks, volumes, configs and secrets

| Object | Allowed | Refused |
|---|---|---|
| Network | `name`, `driver` absent or `bridge`, `driver_opts` with `com.docker.network.bridge.enable_icc`, `com.docker.network.bridge.enable_ip_masquerade`, `com.docker.network.driver.mtu`, `internal`, `attachable`, `enable_ipv6`, `labels`, `external`, `x-*` | A non-empty `ipam`, another driver, another option key, any other key |
| Volume | `name`, `driver` absent or `local`, `labels`, `external`, `x-*` | `driver_opts`, another driver, any other key |
| Config, secret | `name`, `content`, `environment`, `labels`, `x-*`; one of `content` or `environment` is required | Any other key |

### External volumes and networks

Administrators are not checked; Compose fails at deployment when an external object is missing.

| Object | Rule |
|---|---|
| External volume (`external: true`) | Must exist. Needs write access, or read access when every mount of it is read-only. Missing or not accessible: `No volume with this name is available to you.` A non-`local` driver or driver options: refused |
| External network | Looked up by id when the value is an id, otherwise by name. Needs write access. Missing or not accessible: `No network with this name is available to you.` A network with the `host` driver is refused |
| Volumes and networks the project creates | No access check. A volume that already exists with a driver other than `local` or with driver options is refused, whatever the file says. See [Objects that already exist](Usage-Stacks-Compose-File-Checks#objects-that-already-exist) |

### Profiles

- Checks run with every profile enabled, so a restricted key in a service under a profile is refused.
- No profile is enabled when a stack is deployed, so services that declare a profile are not started. Compose refuses a file in which a service without a profile depends on one.

## Example

A Compose file a standard user may create. It uses a variable, a published port, a project volume and an environment file added to the stack as `web.env`.

```yaml
services:
  web:
    image: nginx:${NGINX_TAG}
    ports:
      - "8080:80"
    env_file:
      - web.env
    volumes:
      - content:/usr/share/nginx/html
    restart: unless-stopped
volumes:
  content: {}
```

| Added to the stack | Value |
|---|---|
| Variable `NGINX_TAG` | `1.27` |
| File `web.env` | `GREETING=hello` |

## Subpages

| Page | Content |
|---|---|
| [Compose file checks](Usage-Stacks-Compose-File-Checks) | Checks, refused constructs, reserved labels, collisions |
| [Variables and files](Usage-Stacks-Variables-and-Files) | Variables, companion files, image credentials |
| [Builds](Usage-Stacks-Builds) | Image builds |

## See also

- [Stacks](Usage-Stacks)
- [Deploy](Usage-Stacks-Deploy)
- [Adopt](Usage-Stacks-Adopt)
- [Swarm stack Compose file](Usage-Stacks-Swarm-Compose-File)
- [Stack troubleshooting](Troubleshooting-Stacks)
