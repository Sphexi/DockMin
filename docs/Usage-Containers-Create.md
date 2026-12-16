Create a container from an image on an environment. The form takes the options listed here; the review shows the resolved configuration before anything is created.

## Create a container

1. Open the environment's container list and select `Create container`.
2. Fill the form. Only `Image` is required. The sections after Image are `Command`, `Environment variables`, `Labels`, `Ports`, `Volumes and mounts`, `Network`, `Restart policy`, `Resources`, `Health check`, `Logging`, `DNS and hosts`, `Runtime and security` and `Start`.
3. Select `Review`. The review page lists the resolved configuration and whether the image will be pulled first. Nothing has been created.
4. When the image will be pulled, choose the credential set in `Credential set for the pull` ([Image pull](Usage-Containers-Create-Jobs#image-pull)).
5. Select `Create container`. A create that does not pull opens the new container with a notice. A create that pulls opens a [job page](Usage-Containers-Create-Jobs#job-page) that shows the pull, then the create and start steps.
6. If the form or review shows `Check the form`, fix the listed fields and submit again; see [Validation](#validation). Failures of the create itself are on [Troubleshooting containers](Troubleshooting-Containers#create-and-recreate-failures); host errors are on [Troubleshooting environments](Troubleshooting-Environments).

![Create review for an image not yet on the host](images/Usage-Containers-3.webp)

| Role | May create in |
|---|---|
| Administrators | Every environment, local socket environments included |
| Standard users | Remote environments they hold a grant on |

- A standard user sees no `Create container` button where creating is not permitted.
- On a local socket environment, administrators see `This environment is the host dockmin runs on. A container created here runs beside dockmin itself.` on the form and on the review.
- Review and create apply the same validation and the same [restrictions](#options-restricted-to-administrators).
- An app template fills the form ([Templates](Operations-Templates#create-a-container-from-a-template)), and [Duplicate](Usage-Containers-Recreate-and-Duplicate#duplicate) prefills it from a container. The submission is validated and restricted as any other. A duplicate takes precedence over a template.
- The form can add blank rows to a group, return to editing with every value kept, and review.
- Review reads the host and changes nothing.
- A create that does not pull answers with the new container and one of these notices. A job shows the same notices on its page when it succeeds.

| Notice | Condition |
|---|---|
| `Container created and started.` | Started |
| `Container created. It was not started.` | Start was not requested |
| `Created, but Docker could not start it.` | The start failed. The container exists and is stopped |
| `Created, but its access settings could not be saved.` | The [access control](Usage-Containers#ownership) could not be saved |

## Form fields

Blank rows are ignored. Section order is the order of the form. Syntaxes marked "value" are defined under [Value syntax](#value-syntax).

| Field | Accepted values | Default | Effect | Who may set it |
|---|---|---|---|---|
| Image (required) | `repository[:tag][@sha256:digest]`, optional registry host first ([Images](Usage-Images#image-references)) | None | The image the container is created from | Everyone |
| Pull policy | `Pull if missing` (`missing`), `Always pull` (`always`), `Never pull` (`never`) | `missing` | When the image is pulled ([Image pull](Usage-Containers-Create-Jobs#image-pull)) | Everyone |
| Name | 2 to 128 characters: letters, digits, `_`, `.`, `-`; first character a letter or digit; not 64 lower-case hexadecimal digits | Blank | Blank leaves the name to Docker | Everyone |
| Command, Entrypoint | Split like a POSIX shell: quotes and backslash escapes. At most 4096 characters, no NUL | Blank | Blank keeps the image's | Everyone |
| Working directory | Absolute path (value) | Blank | Sets the working directory | Everyone |
| User | `name` or `uid`, optionally `:group` or `:gid`. At most 256 characters of letters, digits, `_`, `.`, `-` | Blank | Sets the user the process runs as | Everyone |
| Environment variables: Name, Value | Name: at most 255 characters, no `=`, no NUL. Value: no NUL | None | Sets the variable | Everyone |
| Labels: Key, Value | Key: not blank, at most 255 characters, no control characters, not a [refused label](#refused-labels) | None | Sets the label | Everyone |
| Ports: Host IP | IP address (value) | Blank, every interface | Interface the port is published on | Everyone |
| Ports: Host port | Port or range (value) | Blank, Docker assigns one | Published port on the host | Everyone |
| Ports: Container port | Port or range (value) | None | Port inside the container | Everyone |
| Ports: Protocol | `tcp`, `udp`, `sctp` | `tcp` | Protocol of the mapping | Everyone |
| Ports: Publish all exposed ports to random host ports | Checkbox | Unticked | Publishes every exposed port | Everyone |
| Mounts: Type | `volume`, `bind`, `tmpfs` | `volume` | Kind of mount | `bind`: administrators |
| Mounts: Source | `volume`: volume name (2 to 255 characters: letters, digits, `_`, `.`, `-`), or blank for an anonymous volume. `bind`: absolute path. `tmpfs`: none | Blank | What is mounted | Everyone |
| Mounts: Target | Absolute path other than the root | None | Mount point in the container | Everyone |
| Mounts: Read-only | Checkbox | Unticked | Mounts read-only | Everyone |
| Mounts: Tmpfs size | Size (value); `tmpfs` only | Blank | Size of the tmpfs | Everyone |
| Network mode | `Default bridge` (`bridge`), `None` (`none`), `Host` (`host`), `Specific networks` (`networks`) | `bridge` | Network the container joins | `host`: administrators |
| Networks: Network | 2 to 128 characters of letters, digits, `_`, `.`, `-`; a network id is accepted | None | Network to attach; `networks` mode only | Everyone |
| Networks: Aliases | Up to 16 DNS labels separated by spaces or commas | None | Aliases on that network | Everyone |
| Networks: IPv4 address | IPv4 address | Blank | Fixed address on that network | Everyone |
| Restart policy | `Docker default` (blank), `Never restart` (`no`), `Always restart` (`always`), `Restart unless stopped` (`unless-stopped`), `Restart on failure` (`on-failure`) | `Docker default` | What Docker does when the container exits | Everyone |
| Maximum retries | Whole number from 0 to 1000; `on-failure` only | Blank, no limit | Number of restart attempts | Everyone |

- Image: at most 512 characters, no whitespace. Path components are lower-case letters and digits separated by `.`, `_`, `__` or `-`. Tag: at most 128 characters of letters, digits, `_`, `.`, `-`. `:latest` is added when there is neither tag nor digest.
- Network aliases and IPv4 address apply to the network named in the same row.
- Standard users are not offered the `host` network mode, the `bind` mount type or the administrator-only controls. A submission that contains them is refused all the same.
- The mount `Source` and network `Network` fields suggest names as the user types ([Name suggestions](#name-suggestions)). The suggestions never replace the checks.

## Resource, health check and runtime fields

| Option | Accepted values | Default | Effect | Who may set it |
|---|---|---|---|---|
| CPUs | Number above 0 and at most 100000, at most 2 decimal places | Blank | CPU limit | Everyone |
| CPU shares | Whole number, 2 or more | Blank | Relative CPU weight | Everyone |
| Memory limit | Size (value) of 6 MiB or more | Blank | Memory cap | Everyone |
| Swap limit | Size (value), or `-1` for unlimited. At least the memory limit | Blank | Swap cap | Everyone |
| PIDs limit | Whole number, 1 or more | Blank | Process cap | Everyone |
| Shared memory size | Size (value) above 0 | Blank | Size of the shared memory mount | Everyone |
| Health check: Mode | `Use the image's health check` (`image`), `Disable the health check` (`none`), `Run a command` (`command`) | `image` | Source of the health check | Everyone |
| Health check: Command | Run through the container's shell. At most 4096 characters. Required in `command` mode | Blank | Command that decides health | Everyone |
| Health check: Interval, Timeout, Start period, Start interval | Duration (value) | Blank | Health check timings | Everyone |
| Health check: Retries | Whole number from 0 to 100 | Blank | Failures before unhealthy | Everyone |
| Logging: Log driver | Lower-case letters, digits, `_`, `-` | Blank, the host's default | Logging driver | Allowed drivers: everyone. See [restrictions](#options-restricted-to-administrators) |
| Logging: Log options | Key: at most 128 characters of lower-case letters, digits, `.`, `-`, `_`. Value: at most 1024 characters, no NUL | None | Driver options | Allowed options: everyone |
| DNS servers | IP addresses separated by spaces or commas | Blank | Resolvers for the container | Everyone |
| Search domains | Host names separated by spaces or commas | Blank | DNS search list | Everyone |
| DNS options | Letters, digits, `_`, `:`, `.`, `-`, at most 128 characters each, separated by spaces or commas | Blank | Resolver options | Everyone |
| Extra hosts | Host name, and an IP address or `host-gateway` | None | Entries added to the hosts file | Everyone |
| Run an init process as PID 1 | Checkbox | Unticked | Runs an init process | Everyone |
| Dropped capabilities | Linux capability names separated by spaces or commas | None | Removes capabilities | Everyone |
| Added capabilities, Run in privileged mode, Runtime, Share the host's PID namespace, Share the host's IPC namespace, Devices | Runtime: letters, digits, `_`, `.`, `-`. Devices: host path, container path (defaults to the host path), permissions from `r`, `w`, `m` (default `rwm`) | None | Widens the container's access to the host | Administrators only |
| Start the container after creating it | Checkbox | Ticked | Starts the container once created | Everyone |

- Capability names are case-insensitive, may carry the prefix `CAP_`, and must be a Linux capability name or `ALL`.

## Value syntax

| Type | Syntax |
|---|---|
| Port or range | `1` to `65535`, or an inclusive range `low-high` such as `8000-8010`. Host and container ranges must cover the same number of ports |
| Size | A number (decimal when the result is whole bytes), an optional unit `k`, `m`, `g` or `t`, an optional `b` (`ib` after a unit). Case-insensitive. Units are multiples of 1024; no unit means bytes |
| Duration | One or more `<integer><unit>` parts with unit `ms`, `s`, `m` or `h`, from `1ms` to `24h`. Examples: `500ms`, `30s`, `1m30s` |
| Absolute path | Starts with one slash, not two. Already normalised: no `.` or `..` segments, no repeated or trailing slash. At most 4096 characters, no NUL |
| IP address | An IPv4 or IPv6 literal |
| Host name | At most 253 characters; dot-separated labels of letters, digits and `-`, each at most 63 characters, not starting or ending with `-` |

- Size examples: `512m`, `1.5g`, `2GiB`, `1048576`.

## Name suggestions

| Field | Suggested | Not suggested |
|---|---|---|
| Mount source | Named volumes the user holds read access to, at most 200, by name. A volume the user cannot write to is marked `read-only` | Anonymous volumes. For standard users, volumes with a driver other than `local` or with driver options |
| Network | Networks the user holds write access to, at most 200, by name | For standard users, networks with the `host` driver |

- Administrators are suggested every named volume and every network.
- A name can be typed that is not suggested. The submission is checked as in [Volumes and networks](#volumes-and-networks).
- When the lists cannot be read, the form is shown without suggestions.

## Validation

Every problem is reported at once: a `Check the form` summary lists them, each beside its field, and every submitted value is kept.

| Rule | Message or effect |
|---|---|
| Duplicate environment variable names, label keys, mount targets, network names, log option keys | `Variable names must be unique.`, `Label keys must be unique.`, `Mount targets must be unique.`, `Network names must be unique.`, `Log option keys must be unique.` |
| Same host IP, host port and protocol mapped twice (a blank host IP and `0.0.0.0` are the same) | `This host IP, port and protocol is mapped twice.` |
| Same container port mapped twice to the same host binding | `This container port is mapped twice to the same host binding.` |
| Port mappings covering more than 4096 ports in total, ranges expanded. Repeated ports are then not looked for | `Port mappings may cover at most 4096 ports in total.` |
| Ports published with network mode `host` or `none`, or with `Publish all exposed ports` | `Ports cannot be published in host or none network mode.` |
| Network mode `networks` with no network | `The networks mode needs at least one network.` |
| Networks listed in any other network mode | `Networks can be listed only in the networks mode.` |
| Swap limit without a memory limit | `Swap needs a memory limit.` |
| Swap limit other than `-1` below the memory limit | `Swap must be -1 or at least the memory limit.` |
| Capability both added and dropped | `A capability cannot be both added and dropped.` |
| Maximum retries without the `on-failure` policy | `Maximum retries apply only to the on-failure restart policy.` |
| Health check mode `command` without a command | `A health check command is required in command mode.` |
| Health check command, timings or retries outside `command` mode | `This setting applies only in command mode.` |
| Log options without a log driver | `A log driver is required when log options are set.` |
| Environment variables: name and value characters totalling more than 64 KiB | `Environment variables must total at most 64 KiB.` |
| Labels: key and value characters totalling more than 64 KiB | `Labels must total at most 64 KiB.` |
| More rows than the group's limit | `At most {limit} {group} are allowed.` |
| Name of 64 lower-case hexadecimal digits | `Name must not be 64 hexadecimal digits, which Docker reads as an id.` |

### Row limits

| Row group | Columns | Rows at most |
|---|---|---|
| Environment variables | Name, Value | 100 |
| Labels | Key, Value | 64 |
| Ports | Host IP, Host port, Container port, Protocol | 32 |
| Mounts | Type, Source, Target, Read-only, Tmpfs size | 32 |
| Networks | Network, Aliases, IPv4 address | 8 |
| Devices | Host path, Container path, Permissions | 16 |
| Extra hosts | Host name, Address | 32 |
| Log options | Option, Value | 16 |

### Refused labels

The label keys `com.docker.compose.project`, `com.docker.stack.namespace` and `com.docker.swarm.service.id` are refused, whatever their case and surrounding whitespace: `This label is set by the product and cannot be supplied.`

## Options restricted to administrators

Standard users cannot set the options below. The restriction is applied to the configuration sent to Docker, whatever the route: the create form, a duplicate, a recreate from the web or the JSON API. Hiding a control from the form is not the enforcement.

| Option id | Restricted use | Engine settings |
|---|---|---|
| `privileged` | Privileged mode | `HostConfig.Privileged` |
| `cap_add` | Added capabilities | `HostConfig.CapAdd` |
| `bind_mount` | Host bind mounts in any form: a bind mount type, a volume mount whose source is not a volume name, a `Binds` entry whose source is not a volume name | `HostConfig.Binds`, `HostConfig.Mounts[].Type`, `HostConfig.Mounts[].Source` |
| `volume_driver` | Volume drivers and driver options | `HostConfig.VolumeDriver`, `HostConfig.Mounts[].VolumeOptions.DriverConfig` |
| `host_backed_volume` | An existing volume whose driver is not `local` or that has driver options | Found by looking the volume up |
| `mount_type` | Mount types other than `volume` and `tmpfs` | `HostConfig.Mounts[].Type` |
| `volumes_from` | Volumes taken from other containers | `HostConfig.VolumesFrom` |
| `network_host` | Network mode `host`, a network attachment named `host`, or an attached network with the `host` driver | `HostConfig.NetworkMode`, `NetworkingConfig.EndpointsConfig` |
| `network_container` | Sharing another container's network (`container:` mode) | `HostConfig.NetworkMode`, `NetworkingConfig.EndpointsConfig` |
| `pid_namespace` | A PID namespace other than private: host or shared | `HostConfig.PidMode` |
| `ipc_namespace` | An IPC namespace other than private, shareable or none | `HostConfig.IpcMode` |
| `uts_namespace` | A UTS namespace setting | `HostConfig.UTSMode` |
| `userns_mode` | A user namespace setting | `HostConfig.UsernsMode` |
| `cgroupns_mode` | A cgroup namespace other than private | `HostConfig.CgroupnsMode` |
| `cgroup` | A cgroup setting | `HostConfig.Cgroup` |
| `cgroup_parent` | A cgroup parent | `HostConfig.CgroupParent` |
| `devices` | Device mappings, device requests, device cgroup rules | `HostConfig.Devices`, `HostConfig.DeviceRequests`, `HostConfig.DeviceCgroupRules` |
| `security_opt` | Any security option other than `no-new-privileges` | `HostConfig.SecurityOpt` |
| `masked_paths` | Masked and read-only path overrides | `HostConfig.MaskedPaths`, `HostConfig.ReadonlyPaths` |
| `sysctls` | Kernel parameters | `HostConfig.Sysctls` |
| `runtime` | A runtime other than the daemon's default | `HostConfig.Runtime` |
| `log_driver` | A log driver other than `json-file`, `local` or `none`; log options other than `max-size`, `max-file`, `compress`, `mode`, `max-buffer-size` | `HostConfig.LogConfig` |
| `links` | Container links | `HostConfig.Links`, `NetworkingConfig.EndpointsConfig[].Links` |
| `oom_kill_disable` | Disabling the OOM killer | `HostConfig.OomKillDisable` |
| `oom_score_adj` | A negative OOM score adjustment | `HostConfig.OomScoreAdj` |
| `realtime_cpu` | Real-time CPU scheduling | `HostConfig.CpuRealtimePeriod`, `HostConfig.CpuRealtimeRuntime`, `HostConfig.Ulimits` with a non-zero `rtprio` |
| `blkio_devices` | Per-device block I/O limits | `HostConfig.BlkioWeightDevice`, `HostConfig.BlkioDeviceReadBps`, `HostConfig.BlkioDeviceWriteBps`, `HostConfig.BlkioDeviceReadIOps`, `HostConfig.BlkioDeviceWriteIOps` |
| `storage_opt` | Storage driver options | `HostConfig.StorageOpt` |
| `annotations` | Runtime annotations | `HostConfig.Annotations` |
| `isolation` | An isolation mode other than `default` | `HostConfig.Isolation` |
| `endpoint_driver_opts` | Network driver options on an attachment | `NetworkingConfig.EndpointsConfig[].DriverOpts` |
| `container_id_file` | A container ID file | `HostConfig.ContainerIDFile` |
| `unknown_option` | Any setting this product does not recognise, at any level of the create body | Reported at its path |

| Aspect | Behaviour |
|---|---|
| Administrators | Not restricted. The review lists the options in use under `Administrator options in use` |
| Standard user, create or duplicate | Refused. `Only administrators may use {restricted use}.` sits beside the field; `unknown_option` reads `This Docker option is not recognised, so only administrators may use it.` |
| Standard user, recreate | Refused. The confirmation lists the options and offers no `Recreate` button. A request submitted anyway is refused with the fields keyed by Engine path |
| Standard user, duplicate prefill | The options are not copied, and a notice lists them ([Duplicate](Usage-Containers-Recreate-and-Duplicate#duplicate)) |

## Volumes and networks

Administrators are not checked. For standard users, on the form, a duplicate and a recreate:

| Volume source | Result |
|---|---|
| Name of an existing volume | Needs write access to the volume, or read access when the mount is read-only. Otherwise `No volume with this name is available to you.` |
| Existing volume with a driver other than `local`, or with driver options | Refused for standard users ([Options restricted to administrators](#options-restricted-to-administrators)) |
| Name that does not exist | Accepted. Docker creates the volume when the container is created. The volume is [owned by the creator](Usage-Containers#ownership) |
| Blank | An anonymous volume. Docker creates it. The volume is [owned by the creator](Usage-Containers#ownership) |

| Network | Administrators | Standard users |
|---|---|---|
| Existing network | Accepted | Needs write access to the network, otherwise `No network with this name is available to you.` A network with the `host` driver is refused for standard users ([Options restricted to administrators](#options-restricted-to-administrators)) |
| No such network | `No network with this name exists on this host.` | `No network with this name is available to you.` |
| Two entries naming the same network | `This network is already listed.` | `This network is already listed.` |

- A value of 64 lower-case hexadecimal digits, or of 25 lower-case letters and digits, is tried as a network id first and then as a name. Any other value is a name.
- Docker does not create networks as part of a create or a recreate.
- On a recreate, volumes and networks the container already uses are not checked for access. A host-backed volume is still refused.

### Checks after the container is created

A pull can take minutes, and a volume can change in that time. For a standard user, a create or duplicate checks again after the container exists and before it starts:

| Volume | Check | If it fails |
|---|---|---|
| An existing volume the mount names | Read again. The driver, the driver options and the creation time equal those seen at the first check, and the user still holds the access level the mount needs | The create is undone |
| A volume that was absent at the first check, and exists now | It uses the `local` driver and has no driver options. It has no resource control, or only the one it had at the first check | The create is undone |
| A volume that cannot be read | | The create is undone |

- Undone means the container just created is removed, without force and without its volumes, and the create fails with `A volume changed while the container was being created. The container was not kept.`
- When that removal fails, the container is made visible to administrators only when its control could be saved.
- An administrator's create is not undone. A volume that appeared in the interval and is not plain is left unclaimed ([Volumes](Usage-Volumes#access)).

## Subpages

- [Create jobs](Usage-Containers-Create-Jobs): image pull and credential sets, review, create results, job page, cancel.
- [Recreate and duplicate](Usage-Containers-Recreate-and-Duplicate): duplicate a container into the form, replace a container with a new one built from its own configuration.

## See also

- [Containers](Usage-Containers)
- [Container lifecycle](Usage-Containers-Lifecycle)
- [Images](Usage-Images)
- [Templates](Operations-Templates)
- [Volumes](Usage-Volumes)
- [Access control](Usage-Access-Control)
- [Troubleshooting containers](Troubleshooting-Containers#create-and-recreate-failures)
