Detail of the Swarm objects a stack creates or reads: networks, volumes, configs and secrets, stack files, objects that already exist and port collisions.

## Networks

| Case | Behaviour |
|---|---|
| Network the stack creates | Always an `overlay` network, with the file's `attachable`, `internal`, `enable_ipv6`, `labels`, `driver_opts` as options, and `ipam` (`driver`, `config[]` with `subnet`, `gateway`, `ip_range`; each address inside its subnet) |
| Default network | A service that names no network joins `{stack}_default`, created like any other |
| External network (`external: true`) | Found by inspecting its name. Never created or removed. Refused when missing, when not visible to a standard user, when not swarm-scoped, and for the `host` network |
| Network of the stack that exists with other settings | Refused at the network's path, because Docker cannot change a network in place. Remove the network, or change the file back |
| Network of the stack no longer declared | Removed by a redeploy when no service that stays uses it. One a staying service uses is kept and shown as `Keep` on the confirmation |
| Network that exists without the stack's label | Refused: [Objects that already exist](#objects-that-already-exist) |

- Compared: driver, `internal`, `attachable`, `enable_ipv6`, options, the IPAM driver and every subnet, gateway and range the file states. What Docker adds (the VXLAN id option, a gateway, an allocated subnet) and what the file leaves out are ignored.

## Volumes

| Case | Behaviour |
|---|---|
| Project volume | Not created by dockmin. The first task that runs on a node creates `{stack}_{key}` there, labelled with the namespace. `driver` and `driver_opts` of the top-level volume become the mount's driver configuration (administrators) |
| External volume | The mount's source is the volume's name. No label |
| Anonymous volume | A mount with no source. Volumes an image declares are created by the node, carry no namespace label, and are not listed or promised by any confirmation |
| Removal | Never. Not by remove, not by redeploy |
| Visibility | dockmin lists and controls volumes only on the manager it is connected to. A volume on another node is checked only for a standard user's service pinned to that node ([Node environment](Usage-Swarm-Services-Create-Restrictions#node-environment)) |
| Pin | `deploy.placement.constraints` with `node.id==<node-id>`. An administrator reads the id on the node page ([Nodes](Usage-Swarm-Nodes)) |
| Bind mount | An administrator may mount an absolute host path of the node. A path inside the stack's own directory or the dockmin server's data directory is refused for everyone, because it names a path on the server |

## Configs and secrets

| Item | Rule |
|---|---|
| Config source | Inline `content`, `environment` naming a variable of the stack, or `file` naming a plain companion file ([Stack files](#stack-files)). Exactly one of `content` and `environment`. A secret variable or a secret file is refused. The variable must exist |
| Secret source | `environment` naming a secret variable of the stack that holds a value, or `file` naming a secret file. A secret never comes from `content` or from a plain file |
| External | `external: true`, with an optional `name`. Found by exact name. Never created or removed |
| Templating | `template_driver: golang` on a config or secret, for everyone. Any other value: `Must be golang.` The content is stored as written and expanded on each node when a task starts |
| Secret driver | `driver` and optional `driver_opts` on a secret, administrators only. No value is sent to Docker. A standard user's use is refused as `secret_driver` |
| Driver name, options | Name of 1 to 128 characters. At most 16 options: lower-case keys, values of at most 1,024 characters |
| Driver refusals | `Use either a driver or environment.` with `environment` or a secret file. `Set a driver for the options.` with options and no driver |
| Immutable | Docker never changes a config's or secret's data. A changed config has a new digest in its name; a secret saved or written again has a new token. Each is created as a new object |
| Name changes | A changed `template_driver`, driver or driver option gives the object a new name, so it is replaced on the next redeploy |
| Saving a value | Every value saved for a secret variable gets a new token, including a value equal to the old one. The secret is replaced on the next redeploy |
| Writing a secret file | Every write of content to a secret file gets a new token, including content equal to the old. The secret that reads the file is replaced on the next redeploy |
| Services | A redeploy updates each service to reference the new objects, which replaces its tasks |
| Old objects | A config or secret that carries the namespace, begins with `{stack}_` in any case, is no longer named by the file and is referenced by no service on a fresh read is removed after every service has been updated |
| Kept | One a service outside the stack uses is kept and reported |
| Failure | Nothing is removed when the sequence fails |
| Names | The confirmation names each config and secret to create and each to remove |

## Secret values

| Where | Behaviour |
|---|---|
| By name: a secret variable | Refused wherever its value would be shown, at any length: every `services` setting that reaches the specification as text, except `environment`, and the [object settings](#object-settings-that-refuse-a-secret-variable) below |
| Forms refused by name | `$NAME`, `${NAME}` and `${NAME` with an operator other than `+` and `:+`, nested references included, in the stack's file and companion Compose files. Services nobody extends, overridden settings and unused configs are checked too |
| Refusal by name | Names each path and the secret variables used there, never a value |
| Numbers and flags | Not refused by name: ports, replicas, limits, durations, `ulimits`, file modes, `tty`, a network's `attachable`, `internal` and `enable_ipv6`, and the like |
| Also not refused by name | `${NAME:+text}`; `$$NAME`; a mapping key, which Compose leaves as written; environment and label files; the `environment` and `file` source of a secret; `x-` extensions nothing refers to; a variable whose value is empty |
| By value: every string of a service specification except environment values, config content, and the labels, options, driver and addresses of each network, config and secret the stack creates | Refused when it contains, anywhere in it, the value of a secret variable of the stack or the whole content of a secret file, of 8 characters or more |
| Keys | The keys the file writes are searched as well: label names, kernel parameters, driver and log options. The Engine's own field names are not |
| Shorter than 8 characters | Not searched for by value. One typed as plain text is accepted and shown |
| Environment values | May contain a secret variable's value and carry the values a secret environment file defines. They are part of the service configuration on the host: anyone with access to the Engine API can read them |
| Why refused | Each object is shown to every reader of its kind: services, networks, volumes, configs and secrets |
| Transit | A secret value is decrypted for one operation, held in memory from the variable to the Engine call, and dropped. It is in no activity row, log line, progress page, plan digest or exception |
| Display | dockmin shows environment values to no standard user and redacts names that look like secrets for administrators ([Swarm services](Usage-Swarm-Services)) |
| Name | The secret's name carries a random token, not a digest of the value |

### Object settings that refuse a secret variable

| Object | Settings |
|---|---|
| Network | `name`, `driver`, `driver_opts`, `labels`, `ipam` |
| Volume | `name`, `driver`, `driver_opts`, `labels` |
| Config | `name`, `content`, `labels`, `template_driver` |
| Secret | `name`, `labels`, `driver`, `driver_opts`, `template_driver` |
| External object (`external: true`) | `name` |

## Stack files

A Swarm stack takes [companion files](Usage-Stacks-Variables-and-Files#companion-files) with the same names, limits, admitted keys, reference rule, secret files and pages. The Files tab is on the managed stack page. The differences:

| Item | Swarm stack |
|---|---|
| Read by | `config` only, as for the Compose file. Nothing is sent to the cluster as a file |
| `env_file`, `label_file` | Compose merges their entries into each service's `environment` and `labels`, and dockmin translates the resolved model |
| `include`, `extends.file` | Admitted. The merged model is translated and checked as one file |
| Config from a file | `configs.{key}.file` names a plain file. The config is named `{stack}_{key}_{digest}` from the content. A secret file is refused |
| Secret from a file | `secrets.{key}.file` names a secret file. The secret is named `{stack}_{key}_{token}`, `{token}` being the file's token, which changes with every write of content. A plain file is refused |
| Rotation | A written secret file gives its secret a new name. The next redeploy creates the new secret, updates the services that use it, and then removes the old one ([Configs and secrets](#configs-and-secrets)) |
| Sizes | A config 1 byte to 128 KiB, a secret 1 byte to 64 KiB, a file at most 64 KiB |
| Secret environment files | Their values are part of each service's specification, as the value of a secret variable under `environment:` is ([Secret values](#secret-values)) |
| Add, edit, remove | The whole stack is checked with the change as for [save](Usage-Stacks-Swarm-Lifecycle#save), and the cluster is not changed. Needs write access to the stack and, for a standard user, to every member of it |

## Objects that already exist

For everyone, on create, check, save, redeploy and adopt. Each service, network, config and secret the plan would create is looked up on the host.

| Case | Behaviour |
|---|---|
| Absent | Created |
| Present with the stack's label (any case) | The stack's own: reused, or updated |
| Present without it | Refused, with the object named. Several are joined with `; ` |
| Config of the stack with other content under the same name | Refused as above |
| Config of the stack whose label has a spelling that the stack's name, its folded form and the other objects do not have | Refused as above when the file declares a config of that name. Adoption counts it as the stack's own |
| Project volume on the connected manager | Must carry the stack's label and have no access control of its own, else refused as above. Volumes on other nodes cannot be checked |
| Creation conflicts at the Engine | Reported as a refusal for that object |

## Port collisions

The published ports of the stack's services are compared with the ports other services publish and, for host-mode ports, with the containers on the manager. The cluster is read once, when the check runs. The check writes nothing. Container names are not checked, because Swarm names the containers.

| Operation | Runs the check |
|---|---|
| `Check the file` for a new stack, an existing stack and an adoption | Yes |
| Redeploy confirmation | Yes, on the stored file |
| Redeploy | Yes, when the confirmation is submitted, and again in the job before anything is sent |
| `Create and deploy`: creating the stack | Yes. Warnings are shown on the job page |
| `Create and deploy`: the first deployment job | Yes, before anything is sent |
| [Swarm stack import](Usage-Export-Import-Stacks-Swarm): creating the stack and its first deployment job | Yes |
| Save | No |
| Redeploy by `container-updater` | No |

A port refusal in a job fails the job with reason `port_in_use` and sends nothing to the cluster. Warnings of a job are listed on its job page under `Check these before you deploy`.

| Published port of the stack | Compared with | Result |
|---|---|---|
| Mode `ingress` | The published ports of every other service, in either mode | Refused |
| Mode `host` | The `ingress` ports of every other service | Refused |
| Mode `host` | The containers on the manager this environment connects to, in any state | Warns, naming the holder container. A conflict arises if a task of the service is placed there |
| Mode `host` | The containers on the other nodes | Not checked |
| Mode `host` | The `host` ports of other services | Not compared |

| Rule | Value |
|---|---|
| Other services | Every service that does not carry the stack's `com.docker.stack.namespace` label. The stack's own containers are left out of the manager comparison in the same way |
| Match | The same protocol (`tcp`, `udp` or `sctp`) and the same port. A port Swarm chooses is not checked |
| Address | Swarm ports have none; every port is held on every address |
| Limit | At most 1024 published ports in the file; past it the file is refused and nothing else is compared |
| Note on the result | `Host-mode ports were checked against the containers on the manager this environment connects to. Other nodes were not checked.` Listed whenever the file has a `host` port |
| Service list too large | Warns that ports published by other services were not checked |

- Reasons, limits and the warnings about the container list and stopped containers are those of [Name and port collisions](Usage-Stacks-Compose-File-Checks#name-and-port-collisions). A refusal carries the field `services.{service}.ports`.
- A service or container the user cannot see is shown as `another service` or `another container`. A manager container the user cannot see gives one warning for the service.
- The check is advisory. Docker's error at deploy is final.

## See also

- [Swarm stack Compose file](Usage-Stacks-Swarm-Compose-File)
- [Swarm stack lifecycle](Usage-Stacks-Swarm-Lifecycle)
- [Compose file checks](Usage-Stacks-Compose-File-Checks)
- [Swarm stack errors](Troubleshooting-Stacks#swarm-stack-errors)
