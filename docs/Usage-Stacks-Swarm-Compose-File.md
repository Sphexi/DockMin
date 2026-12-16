How dockmin turns a Compose file into Swarm objects: names and labels, key translation, refused keys, networks, volumes, configs and secrets, existing objects, port collisions, images, standard-user restrictions and the checks.

## Object names and labels

| Object | Name | Created by |
|---|---|---|
| Service | `{stack}_{key}`, `{key}` being the service key in the file | dockmin |
| Network | `{stack}_{key}`; `{stack}_default` for a service that names no network | dockmin |
| Config | `{stack}_{key}_{digest}`; `{digest}` is the first 12 hexadecimal digits of the SHA-256 of the content, and of the templating when `template_driver` is set | dockmin |
| Secret | `{stack}_{key}_{token}`; `{token}` is 12 random lower-case letters and digits stored with the secret variable and replaced each time a value is saved for that variable. With `template_driver` it is derived from the token and the templating | dockmin |
| Driver-backed secret | `{stack}_{key}_{digest}`; `{digest}` is the first 12 hexadecimal digits of a SHA-256 over the driver name, the sorted options and the templating when set | dockmin |
| Volume | `{stack}_{key}` | The first node that runs a task mounting it. dockmin never creates or removes a volume |
| External network, config, secret, volume | The name the file gives (`name:`, else the key) | Not created or removed by dockmin |

- `com.docker.stack.namespace` is set to the stack name on each service, on its container specification, on each network, config and secret dockmin creates, and in the volume options of each mount of a project volume. A node-local volume that already exists keeps its own labels.
- dockmin is the only writer of that label. A file that sets `com.docker.compose.project`, `com.docker.stack.namespace` or `com.docker.swarm.service.id`, in any case, on `labels` or `deploy.labels` of a service or on `labels` of a network, volume, config or secret is refused for everyone.
- Names must satisfy Docker. Service and network names: at most 63 characters, letters, digits, `-` and `_`, starting and ending with a letter or digit, no `.`. Config and secret names: at most 64 characters, letters, digits, `-`, `_` and `.`, starting and ending with a letter or digit. Config and secret names leave room for 13 characters of suffix. A key that makes a name invalid is refused at the key's path.
- Two keys that resolve to one Docker object are refused.
- An explicit `name:` on a network, volume, config or secret the stack creates is refused. A `name:` equal to the lower-case stack name, `_` and the key is the default Compose writes and is accepted. External objects may carry a `name:`.
- Compose omits a network, volume, config or secret that no service uses. Such an object is neither created nor listed.

## Translation of the Compose file

Compose resolves the file. dockmin reads the resolved model, never the YAML, and builds every Engine value itself. Lists are written in a fixed order, so an unchanged file produces an unchanged specification. Every value is checked and a failure names the Compose path.

| Compose key | Swarm |
|---|---|
| `image` | Required. Pinned to a digest ([Images and credentials](#images-and-credentials)). An image id (`sha256:` and 64 hexadecimal digits) is accepted and is neither pulled, pinned nor bound |
| `entrypoint`, `command` | The service's command and arguments. A present, empty `entrypoint` clears the image's entrypoint. A present, empty `command` is refused |
| `environment` | `KEY=VALUE`, sorted. A variable without a value (`- NAME`) is refused |
| `labels` | Container labels, plus the namespace |
| `deploy.labels` | Service labels, plus the namespace |
| `deploy.mode` | `replicated` (default), `global`, `replicated-job` or `global-job`. `replicated-job` sends `MaxConcurrent` and `TotalCompletions` equal to `deploy.replicas`; `global-job` sends an empty global job |
| `deploy.replicas` | Default 1; 0 is kept. `replicated` only. For `replicated-job` the default is 1 and 0 is refused. Refused with `global` and `global-job`: `Replicas apply only to replicated modes.` |
| `platform` | `{os}/{arch}`, such as `linux/amd64`, becomes the service's one placement platform. Each part is 1 to 32 characters of `a-z`, `0-9` and `_`. A variant such as `linux/arm/v7` is refused at its path |
| `deploy.placement` | `constraints` (`attribute`, `==` or `!=`, value), `preferences` (`spread`), `max_replicas_per_node` |
| `deploy.resources` | `limits` (`cpus`, `memory`, `pids`), `reservations` (`cpus`, `memory`, `generic_resources` with a `discrete_resource_spec`). A reservation cannot exceed its limit. `reservations.devices` is refused |
| `deploy.restart_policy` | `condition` (`none`, `on-failure`, `any`), `delay`, `window`, `max_attempts`. A job service is sent no restart policy unless the file sets one; `any` is accepted and does not restart a completed job |
| `restart` | Mapped to a restart condition, below. Refused together with `deploy.restart_policy`; any other value is refused |
| `deploy.update_config`, `deploy.rollback_config` | `parallelism`, `delay`, `failure_action`, `monitor`, `max_failure_ratio` (0 to 1), `order` (`stop-first`, `start-first`). Refused on a job service: `A job service has no update or rollback configuration.` |
| `deploy.endpoint_mode` | `vip` or `dnsrr`, in any case |
| `ports` | `target` 1 to 65535; `published` a single port or absent for a port Swarm chooses; `protocol` `tcp`, `udp` or `sctp`; `mode` `ingress` (default) or `host`; `name`. A range is refused. `ingress` needs the `vip` endpoint mode |
| `networks` | One attachment per network. `aliases`, including the service key that is added as an alias, except on `host`, `bridge` and `none`; `driver_opts` |
| `volumes` | `type: volume` (project, external, or no source for an anonymous volume) with `read_only`, `volume.nocopy`, `volume.subpath`; `type: tmpfs` with `tmpfs.size`, `tmpfs.mode`, no source; `type: bind` with an absolute `source` and `bind.propagation`. Targets are unique. `bind.create_host_path` is accepted and has no effect |
| `configs`, `secrets` (service) | `source`, `target`, `uid`, `gid`, `mode`. Targets are unique and contain no `..` segment |
| `healthcheck` | `test` (`CMD`, `CMD-SHELL` or `NONE`), `interval`, `timeout`, `retries`, `start_period`, `start_interval`. `disable: true` becomes `NONE`; `test` with `disable: true` is refused |
| `user`, `working_dir`, `hostname`, `stop_signal`, `stop_grace_period`, `tty`, `stdin_open`, `init`, `read_only`, `group_add` | The matching service fields |
| `dns`, `dns_search`, `dns_opt` | The service's DNS configuration |
| `extra_hosts` | `host` and an address. The address must be an IPv4 or IPv6 literal; `host-gateway` is refused |
| `ulimits`, `cap_add`, `cap_drop`, `sysctls`, `isolation` | The matching service fields |
| `logging` | The service's log driver and options |
| `security_opt` | `no-new-privileges`, `no-new-privileges:true`, `no-new-privileges=true`; `seccomp=unconfined`, `seccomp:unconfined`; `apparmor=unconfined`, `apparmor:unconfined`. Any other value is refused |
| `oom_score_adj`, `volume.subpath` | Refused when the environment's Docker API is older than 1.47 |
| `x-*` on a service | Ignored. A top-level `x-*` is allowed |

- A published port and protocol pair is used once.
- Defaults of `configs` and `secrets` entries: a config's target is its key, a secret's target is its key under the directory /run/secrets, `uid` and `gid` are `0`, `mode` is `0444`. `mode` is octal text (`0440`) or the number Compose versions before v2.34 write.
- `restart` mapping: `no` becomes condition `none`; `always` and `unless-stopped` become `any`; `on-failure` and `on-failure:N` become `on-failure`, with `N` as the maximum attempts when above 0. The Docker CLI sends no policy for `no`, which leaves Swarm's default `any`; dockmin sends `none`.
- Value ranges: replicas 0 to 100 for standard users and 0 to 1000 for administrators. Placement: at most 32 constraints of at most 256 characters, at most 8 preferences. At most 32 network attachments per service and 16 aliases per network. A healthcheck duration is 0 or 1ms to 24h.

## Refused keys

Refused for everyone, administrators included, whatever the value. The refusal names the Compose path (`services.web.container_name`). Nothing is dropped silently. The message of each refusal is in [Swarm stack errors](Troubleshooting-Stacks#swarm-stack-errors).

| Where | Key | Instead |
|---|---|---|
| Service | `container_name`, `depends_on` | None. Swarm names the containers and starts services in no order |
| Service | `scale` | `deploy.replicas` |
| Service | `tmpfs` | A `tmpfs` entry under `volumes` |
| Service | `cpus`, `mem_limit`, `mem_reservation`, `memswap_limit`, `mem_swappiness`, `pids_limit` | `deploy.resources` |
| Service | `links`, `external_links`, `network_mode`, `ipc`, `pid`, `uts`, `userns_mode`, `cgroup`, `cgroup_parent`, `privileged`, `devices`, `device_cgroup_rules`, `gpus`, `volumes_from`, `mac_address`, `domainname`, `shm_size`, `storage_opt`, `oom_kill_disable`, `cpu_rt_period`, `cpu_rt_runtime`, `cpu_shares`, `cpu_period`, `cpu_quota`, `cpuset`, `cpu_count`, `cpu_percent`, `blkio_config`, `expose`, `profiles`, `pull_policy`, `attach`, `platform`, `runtime`, `credential_spec`, `annotations`, `use_api_socket`, `post_start`, `pre_stop` | None |
| `deploy.resources.reservations` | `devices` | None |
| `ports[]` | `host_ip`, `app_protocol` | None |
| Service `networks.{key}` | `ipv4_address`, `ipv6_address`, `mac_address`, `priority`, `gw_priority`, `link_local_ips`, `interface_name` | None |
| `volumes[]` | `consistency`; `type` other than `volume`, `bind`, `tmpfs` | None |
| `volumes[].volume` | `labels` | None. The product sets volume labels |
| `volumes[].bind` | `selinux` | None |
| Network | `driver` other than `overlay` | `overlay` |
| Network `ipam` | `options`, `config[].aux_addresses` | None |
| Secret | `content` | A secret variable |
| Config, secret | `file` spelled in another case | The exact file name |
| Config | `file` naming a secret file | A plain file |
| Secret | `file` naming a plain file | A secret file |
| Network, volume, config, secret | `name` that is not the default | Remove `name` |
| Any level | A key the translation table does not name, including keys added by later Compose versions | None |

- The [refused constructs](Usage-Stacks-Compose-File-Checks#refused-constructs) of the Compose pre-check apply to Swarm stacks, with one difference: a config or secret may have an `external` source. The [companion file](Usage-Stacks-Variables-and-Files#companion-files) keys are admitted as they are for Compose stacks. A config or secret source other than `content`, `environment` or `external` is refused.
- Keys the resolved model carries by default are accepted when they hold their default: `command: null`, `entrypoint: null`, `networks: {default: null}`, `deploy.resources: {}`, `deploy.placement: {}`, `ports[].mode: ingress`, `ports[].protocol: tcp`, `volume: {}`, `bind: {}`, `ipam: {}`, and the default secret `target`.

## Images and credentials

Credentials are chosen per distinct `image` reference of the file, before anything is changed.

| Rule | Value |
|---|---|
| Choice | The rules of [Images and credentials](Usage-Stacks-Variables-and-Files#images-and-credentials) and [Images](Usage-Images). A credential picker ([Registries](Administration-Registries)) is shown for every image of the file on checks and on the redeploy review |
| Several sets | With several fitting sets and no choice posted, the picker for each reference is shown. A standard user's choice that differs from the binding is refused |
| Pull | None by dockmin. The nodes pull |
| Digest | dockmin asks the registry, with the same credentials, for each reference's digest. Every service of that reference runs `{reference}@sha256:{digest}`. A reference that already names a digest is not looked up |
| Digest lookups | Once for a redeploy review and once for a deployment; none on create |
| No answer | That reference is deployed as written and listed as not pinned on the confirmation and the result. Nodes may run different images of the tag |
| Binding | Written for each reference sent to a service by a create or an update that changes the image or carries a different set than the binding. Not written for an image id |

| Operation | Registry credential sent to Docker |
|---|---|
| Service created | The set's credential. None for an anonymous pull |
| Service updated, image string differs from the stored one | Always sent: the set's credential, or the empty credential for an anonymous pull |
| Service updated, same image string, different set chosen | Sent |
| Service updated, same image string | None. Swarm reuses the credential stored with the service |
| Service already identical | Not sent |

- Every redeploy looks up digests again, so a moved tag reaches its services.
- When an operation stops, bindings are written for the references already sent.
- Docker keeps the credential with the service. It appears in no response, activity row, log line, progress page or job result.
- dockmin refreshes a credential stored with a service only through `container-updater`, for services bound to an Amazon ECR set ([Swarm services](Usage-Swarm-Services#updates-by-container-updater)).
- Check results, confirmations and job pages hold no credential.

## Standard user restrictions

Administrators are not restricted. Three layers apply to a standard user, and a refusal in any of them reads `Only administrators may use {restricted use}.`

1. The resolved model is scanned against allow-lists by exact key. A key outside its list is refused whatever its value, including a key spelled in another case.
2. Every service specification is checked exactly as it will be sent, after pinning, with the rules of [Create a Swarm service](Usage-Swarm-Services-Create#standard-user-restrictions). A finding the scan did not make still refuses.
3. External networks, configs, secrets and named volumes are checked for access and placement.

A refusal names the Compose path (`services.web.cap_add`) and, when the specification check found it, the specification path in parentheses. The restricted uses are those of [Create a container](Usage-Containers-Create) and [Create a Swarm service](Usage-Swarm-Services-Create#standard-user-restrictions), plus network addressing, network driver, network option and volume option.

| Service key | Standard user |
|---|---|
| `image`, `command`, `entrypoint`, `environment`, `working_dir`, `user`, `hostname`, `tty`, `stdin_open`, `init`, `read_only`, `stop_signal`, `stop_grace_period`, `healthcheck`, `restart`, `group_add`, `dns`, `dns_opt`, `dns_search`, `extra_hosts`, `ulimits` (except a non-zero `rtprio`), `cap_drop`, `ports`, `labels`, `platform`, `x-*` | Allowed |
| `deploy` | Allowed: `mode` `replicated`, `global`, `replicated-job` or `global-job`, `replicas`, `labels`, `endpoint_mode`, `update_config`, `rollback_config`, `placement`, `restart_policy`, `resources.limits` and `resources.reservations` with `cpus` and `memory` (and `pids` for limits). `reservations.generic_resources` is a device request; any other key is refused |
| `volumes` | Allowed: `type: volume` (anonymous, project, external) with `read_only`, `volume.nocopy`, `volume.subpath`; `type: tmpfs` with `tmpfs.size`, `tmpfs.mode`. A bind mount, another type or another mount key is refused |
| `networks` | Allowed: `aliases`. `driver_opts` is refused, and so is a network named `host` |
| `configs`, `secrets` | Allowed: `source`, `target`, `uid`, `gid`, `mode` |
| `oom_score_adj` | Zero or positive |
| `security_opt` | `no-new-privileges` in the three spellings. Anything else is refused |
| `logging` | Driver `json-file`, `local` or `none`; options `max-size`, `max-file`, `compress`, `mode`, `max-buffer-size`. Otherwise refused |
| `isolation` | `default` |
| `cap_add`, `sysctls` | Refused when not empty |

| Top-level object | Standard user |
|---|---|
| Network | Allowed: `name`, `driver` absent or `overlay`, `driver_opts` with `encrypted` and `com.docker.network.driver.mtu`, `internal`, `attachable`, `enable_ipv6`, `labels`, `external`. A non-empty `ipam`, another driver or another option is refused |
| Volume | Allowed: `name`, `driver` absent or `local`, `labels`, `external`. `driver_opts` or another driver is refused |
| Config | Allowed: `name`, `content`, `environment`, `labels`, `external`, `template_driver` |
| Secret | Allowed: `name`, `environment`, `labels`, `external`, `template_driver`. `driver` and `driver_opts` are refused: `Only administrators may use secret drivers.` |

| Reference | Rule |
|---|---|
| External network | Write access. The `host` driver is refused. Refused when missing or not accessible |
| External config | Read access. Refused when missing or not accessible |
| External secret | Write access. Refused when missing or not accessible |
| Named volume (project or external) | Placement constraints must equate `node.id` to the connected manager's node id or to a [node registered as an environment](Usage-Swarm-Services-Create-Restrictions#node-environment) the user can reach. Otherwise each named mount is refused. A name that does not exist is accepted |
| Redeploy | A reference the service already holds is not checked for access again. It is still checked for the `host` network, host-backed volumes and the pin |

- An existing named volume needs write access (read access when the mount is read-only). A volume with a driver other than `local` or with driver options is refused.
- **Every member writable.** A standard user's check of a changed file, save, redeploy and remove are refused unless every service, network, config and secret that carries the namespace is visible and writable to them. The remove confirmation shows `You cannot change every object of this stack` with no button.
- A standard user's service specification is checked once more just before it is sent. A finding stops the sequence.
- A standard user on a local-socket environment holds read access at most: create, check, save, redeploy and remove are refused ([Containers](Usage-Containers)).

## Checks

The checks of create, check, save, redeploy and adopt run on the stored or submitted file and the cluster as it is now. A deploy repeats them and trusts nothing from the form.

| Order | Check |
|---|---|
| 1 | Name ([Stack names](Usage-Stacks-Swarm#stack-names)), file intake, YAML rules, variables |
| 2 | The [refused constructs](Usage-Stacks-Compose-File-Checks#refused-constructs) of the Compose pre-check |
| 3 | Docker Compose resolves the file with every profile enabled |
| 4 | [Refused keys](#refused-keys), product limits, reserved labels |
| 5 | Translation: values, names, references to variables, configs, secrets, networks and volumes |
| 6 | [Secret values](Usage-Stacks-Swarm-Compose-File-Resources#configs-and-secrets) in readable strings |
| 7 | Standard users: every member writable |
| 8 | External networks, configs and secrets exist and are reachable |
| 9 | Standard users: [restrictions](#standard-user-restrictions) and reach |
| 10 | [Objects that already exist](Usage-Stacks-Swarm-Compose-File-Resources#objects-that-already-exist) |
| 11 | A stack network that differs from the file; a service that would change between `replicated`, `global`, `replicated-job` and `global-job` mode |
| 12 | [Published ports](Usage-Stacks-Swarm-Compose-File-Resources#port-collisions), where the operation asks for it |
| 13 | Credentials and digests ([Images and credentials](#images-and-credentials)); not for save or adopt |

- `Check the file` runs the same checks and stores and changes nothing. It takes no lock. A passing check shows `The file is valid`, the note `Docker Compose resolved the file and every service it produces passed the checks for your role. Nothing was stored or run.`, and the facts `Services`, `Images`, `Networks to create` and `Volumes`, followed by `A volume is created on each node that runs a task using it, and is never removed by a stack operation.` and a table of services with image, ports (the first 8), networks and mount count. For an administrator it lists the restricted options the file uses.
- A Compose failure at step 3 shows Compose's scrubbed error text in a collapsible block, or a notice that Compose did not finish in time.

## See also

- [Swarm stacks](Usage-Stacks-Swarm)
- [Swarm stack objects](Usage-Stacks-Swarm-Compose-File-Resources)
- [Swarm stack lifecycle](Usage-Stacks-Swarm-Lifecycle)
- [Compose file checks](Usage-Stacks-Compose-File-Checks)
- [Variables and files](Usage-Stacks-Variables-and-Files)
- [Swarm services](Usage-Swarm-Services)
- [Stack troubleshooting](Troubleshooting-Stacks#swarm-stack-errors)
