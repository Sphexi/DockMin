The form fields of a Swarm service, and the host, security, resource limit and logging settings. The create steps and the review are on [Create and edit a service](Usage-Swarm-Services-Create).

## Form fields

| Field | Rule |
|---|---|
| Name | 1 to 63 letters, digits, `-` and `_`, starting and ending with a letter or digit. Not 25 lower-case letters and digits. Cannot be changed later |
| Image | An image reference, normalised with the `latest` tag when none is given, or an image id (`sha256:` and 64 hexadecimal digits). An image id is never pulled or pinned |
| Mode | `replicated` (default) or `global`. Cannot be changed later |
| Replicas | Replicated mode only. 0 to 1000 for administrators, 0 to 100 for standard users. `Replicas apply only to replicated mode.` in global mode |
| Command | Replaces the image's command. Split as a POSIX shell would. At most 4096 characters |
| Environment variables | At most 100 rows of name and value. A name is at most 255 characters without `=` or NUL; names are unique; a value has no NUL. Names and values together at most 64 KiB |
| Labels | At most 64 rows. A key is at most 255 characters without control characters; keys are unique. Service, container and mount-volume labels together at most 64 KiB |
| Reserved labels | `com.docker.compose.project`, `com.docker.stack.namespace` and `com.docker.swarm.service.id` are refused, whatever their case and surrounding whitespace: `This label is set by the product and cannot be supplied.` |
| Published ports | At most 64 rows. Container port 1 to 65535. Published port 1 to 65535, blank for Swarm to choose. Protocol `tcp`, `udp` or `sctp`. A published port and protocol pair is used once |
| Port mode | `ingress` (default) or `host`. Mode `ingress` needs the `vip` endpoint mode |
| Endpoint mode | `vip` (default) or `dnsrr` |
| Networks | At most 32 rows. A network name or id, unique, with up to 16 aliases (DNS labels of letters, digits and `-`) |
| Mounts | At most 64 rows. Type `volume` (default), `tmpfs`, or `bind` for administrators. Target: absolute, normalised, not the root directory, unique. `Read-only` checkbox |
| Mount sources | Volume: a volume name, blank for an anonymous volume. Bind: an absolute, normalised host path on the node. A tmpfs mount takes no source and an optional size |
| Configs | At most 64 rows: config name or id, file path, UID and GID, mode in octal. File paths are unique and have no `..` |
| Config row defaults | File path: a slash followed by the config name. UID and GID `0`. Mode `0444` |
| Secrets | At most 64 rows: the same fields. The file path defaults to the secret's name |
| Placement constraints | One per line, at most 32, each at most 256 characters: an attribute, `==` or `!=`, and a value, such as `node.role==worker` |
| Placement preferences | One per line, at most 8: `spread=<descriptor>`, such as `spread=node.labels.zone` |
| Most replicas per node | 0 to 2,147,483,647. Blank or 0 for no limit |
| Run on this manager node | Adds the constraint `node.id==<manager-node-id>`, the id of the connected manager, unless one is present. `The manager node of this environment could not be determined.` when the id cannot be read |
| Run on node | A select of `Any node` and one entry per node that verifies against an environment the user can reach, labelled with the environment's name. Shown when one exists. Adds `node.id==<node-id>` ([Node environment](Usage-Swarm-Services-Create-Restrictions#node-environment)) |
| CPU limit, CPU reservation | A number of CPUs from 0.001 to 100,000, such as `0.5` |
| Memory limit, memory reservation | A size of at least 4 MiB ([value syntax](Usage-Containers-Create#value-syntax)) |
| PIDs limit | 1 to 2,147,483,647 |
| Reservations | A reservation cannot exceed its limit |
| Restart policy | Condition `any`, `on-failure` or `none`; delay and window as durations; maximum attempts 0 to 2,147,483,647 |
| Update configuration | Parallelism 0 to 2,147,483,647 (0 replaces all tasks at once); delay and monitor as durations; failure action `continue`, `pause` or `rollback`; failure ratio 0 to 1; order `stop-first` or `start-first` |
| Rollback configuration | The same, with failure action `continue` or `pause` |
| Health check, Process, Host and DNS, Security, Resource limits, Logging | [Container settings](Usage-Swarm-Services-Create#container-settings) (Health check, Process) and [below](#host-security-and-logging-settings) |

- A duration is `0`, `0s`, or a duration in the [value syntax](Usage-Containers-Create#value-syntax) (`500ms` to `24h`).
- Rows that are blank are ignored. `Add row` appends a row.
- The network, config, secret and volume fields suggest names as the user types, from the objects the user may attach ([Networks, configs and secrets](Usage-Swarm-Services-Create-Restrictions#networks-configs-and-secrets)). Suggestions never replace the checks.

## Host, security and logging settings

Every field is optional; a blank field leaves the setting out. Specification paths are under `TaskTemplate.ContainerSpec` unless stated.

| Section | Field | Specification path | Rule |
|---|---|---|---|
| Host and DNS | Host name | `Hostname` | At most 253 characters; a [host name](Usage-Containers-Create#value-syntax) |
| Host and DNS | Host entries | `Hosts` | One per line, at most 32, as `host:address` with an IPv4 or IPv6 literal. Stored as `address host` |
| Host and DNS | Name servers | `DNSConfig.Nameservers` | At most 8 IP address literals, separated by spaces or commas |
| Host and DNS | Search domains | `DNSConfig.Search` | At most 8. Each is at most 253 characters of letters, digits, `.`, `_`, `-` |
| Host and DNS | Resolver options | `DNSConfig.Options` | At most 8. Each is at most 128 characters of letters, digits, `_`, `:`, `.`, `-`, such as `ndots:2` |
| Security | Read-only root file system | `ReadOnly` | Checkbox |
| Security | No new privileges | `Privileges.NoNewPrivileges` | Checkbox |
| Security | Dropped capabilities | `CapabilityDrop` | At most 64 Linux capability names, or `ALL`, separated by spaces or commas. Case-insensitive; `CAP_` is optional. Stored as `CAP_NAME` or `ALL` |
| Security | Added capabilities | `CapabilityAdd` | Administrators only. The same rule. A capability both added and dropped is refused: `A capability cannot be both added and dropped.` |
| Security | Kernel parameters | `Sysctls` | Administrators only. One per line as `name=value`, at most 64. A name is set once |
| Security | Kernel parameter name and value | `Sysctls` | The name is `net.` or `kernel.` followed by 1 to 250 characters of letters, digits, `_`, `.`, `-`. The value is at most 1024 characters without control characters |
| Resource limits | Limit | `Ulimits` | At most 32 rows. `core`, `cpu`, `data`, `fsize`, `locks`, `memlock`, `msgqueue`, `nice`, `nofile`, `nproc`, `rss`, `rtprio`, `rttime`, `sigpending` or `stack`; each once |
| Resource limits | Soft limit, Hard limit | `Ulimits` | Soft: required, a whole number from -1 (unlimited) to 9223372036854775807. Hard: the same range; blank equals the soft limit. The soft limit cannot exceed a hard limit other than -1 |
| Logging | Log driver | `TaskTemplate.LogDriver.Name` | Administrators: 1 to 64 characters of lower-case letters, digits, `_`, `-`; blank for the node's default. Standard users: `json-file`, `local` or `none`, or the default |
| Logging | Log options | `TaskTemplate.LogDriver.Options` | At most 16 rows of option and value. Option: 1 to 64 characters of lower-case letters, digits, `.`, `_`, `-`; each once. Value: at most 1024 characters without control characters |
| Logging | Log options, driver | `TaskTemplate.LogDriver.Options` | A driver is required: `A log driver is required when log options are set.` |

## See also

- [Create and edit a service](Usage-Swarm-Services-Create)
- [Restrictions on stored values, volumes and references](Usage-Swarm-Services-Create-Restrictions)
- [Swarm services](Usage-Swarm-Services)
- [Swarm messages](Troubleshooting-Swarm)
