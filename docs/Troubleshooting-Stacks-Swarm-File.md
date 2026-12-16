Messages from the Swarm Compose file checks: object names, translation, refused keys, configs and secrets, networks and volumes, existing objects and port collisions.

## Object names and labels

| Message | Cause | Fix |
|---|---|---|
| `The stack membership labels are set by the product.` | The file sets `com.docker.compose.project`, `com.docker.stack.namespace` or `com.docker.swarm.service.id` on a service, network, volume, config or secret | [Object names and labels](Usage-Stacks-Swarm-Compose-File#object-names-and-labels) |
| `A Swarm service name cannot contain '.' or end with '-' or '_'.` | A service key makes an invalid Docker name | [Object names and labels](Usage-Stacks-Swarm-Compose-File#object-names-and-labels) |
| `A Swarm network name cannot contain '.' or end with '-' or '_'.` | A network key makes an invalid Docker name | [Object names and labels](Usage-Stacks-Swarm-Compose-File#object-names-and-labels) |
| `A Swarm config name can use letters, digits, '-', '_' and '.' only.` | A config key makes an invalid Docker name | [Object names and labels](Usage-Stacks-Swarm-Compose-File#object-names-and-labels) |
| `The stack name and this key are too long together.` | The name built from the stack name and the key exceeds Docker's limit | [Object names and labels](Usage-Stacks-Swarm-Compose-File#object-names-and-labels) |
| `This network and another one resolve to the same Docker network.` | Two network keys give one Docker object | [Object names and labels](Usage-Stacks-Swarm-Compose-File#object-names-and-labels) |
| ``The name is set by the product; remove `name`.`` | `name:` on a network, volume, config or secret the stack creates, other than the default | [Object names and labels](Usage-Stacks-Swarm-Compose-File#object-names-and-labels) |

## Translation of the Compose file

| Message | Cause | Fix |
|---|---|---|
| `A Swarm service cannot clear the image command.` | A present, empty `command` | [Translation of the Compose file](Usage-Stacks-Swarm-Compose-File#translation-of-the-compose-file) |
| `Set this variable; a variable without a value is not supported.` | An `environment` entry without a value (`- NAME`) | [Translation of the Compose file](Usage-Stacks-Swarm-Compose-File#translation-of-the-compose-file) |
| `Must be replicated, global, replicated-job or global-job.` | `deploy.mode` has another value | [Translation of the Compose file](Usage-Stacks-Swarm-Compose-File#translation-of-the-compose-file) |
| `A job service has no update or rollback configuration.` | `deploy.update_config` or `deploy.rollback_config` on a `replicated-job` or `global-job` service | Remove the key |
| `Must be an operating system and an architecture, such as linux/amd64.` | `platform` that is not two parts, such as a variant `linux/arm/v7` | [Translation of the Compose file](Usage-Stacks-Swarm-Compose-File#translation-of-the-compose-file) |
| `The operating system and architecture can use a-z, 0-9 and '_' only.` | A `platform` part outside `a-z`, `0-9` and `_` | [Translation of the Compose file](Usage-Stacks-Swarm-Compose-File#translation-of-the-compose-file) |
| `A service can run at most {N} replicas.` | `deploy.replicas` is above 100 for a standard user, above 1000 for an administrator | [Translation of the Compose file](Usage-Stacks-Swarm-Compose-File#translation-of-the-compose-file) |
| `Replicas apply only to replicated modes.` | `deploy.replicas` with mode `global` or `global-job` | [Translation of the Compose file](Usage-Stacks-Swarm-Compose-File#translation-of-the-compose-file) |
| `Must be a single port from 1 to 65535.` | A port range in `ports` | [Translation of the Compose file](Usage-Stacks-Swarm-Compose-File#translation-of-the-compose-file) |
| `Use deploy.restart_policy alone.` | `restart` and `deploy.restart_policy` together | Use `deploy.restart_policy` alone |
| `test and disable can't be set at the same time.` | `healthcheck` has `test` and `disable: true` | [Translation of the Compose file](Usage-Stacks-Swarm-Compose-File#translation-of-the-compose-file) |
| `The address must be an IPv4 or IPv6 literal.` | An `extra_hosts` address that is not a literal, such as `host-gateway` | [Translation of the Compose file](Usage-Stacks-Swarm-Compose-File#translation-of-the-compose-file) |
| `This security option has no Swarm form.` | A `security_opt` value other than the accepted spellings | [Translation of the Compose file](Usage-Stacks-Swarm-Compose-File#translation-of-the-compose-file) |
| `This needs Docker API 1.47 or later on the environment.` | `oom_score_adj` or `volume.subpath` on an older Docker API | [Translation of the Compose file](Usage-Stacks-Swarm-Compose-File#translation-of-the-compose-file) |
| `Must be a whole number from 0 to 1000.` | A value outside the range | [Translation of the Compose file](Usage-Stacks-Swarm-Compose-File#translation-of-the-compose-file) |
| `Must be 0 or a duration between 1ms and 24h, such as 30s or 1m30s.` | A duration outside the range | [Translation of the Compose file](Usage-Stacks-Swarm-Compose-File#translation-of-the-compose-file) |
| `Must be an absolute, normalised path.` | A path that is relative or not normalised | [Translation of the Compose file](Usage-Stacks-Swarm-Compose-File#translation-of-the-compose-file) |

## Refused keys

Refused for everyone, administrators included. The message names the Compose path, such as `services.web.container_name`.

| Message | Cause | Fix |
|---|---|---|
| `Swarm names the containers, so this key has no Swarm form.` | `container_name` | [Refused keys](Usage-Stacks-Swarm-Compose-File#refused-keys) |
| `Swarm starts services in no order, so this key has no Swarm form.` | `depends_on` | [Refused keys](Usage-Stacks-Swarm-Compose-File#refused-keys) |
| `This key has no Swarm form; use deploy.replicas.` | `scale` | Use `deploy.replicas` |
| `This key has no Swarm form; use a tmpfs entry under volumes.` | Service `tmpfs` | Use a `tmpfs` entry under `volumes` |
| `This key has no Swarm form; use deploy.resources.` | `cpus`, `mem_limit`, `mem_reservation`, `memswap_limit`, `mem_swappiness`, `pids_limit` | Use `deploy.resources` |
| `This key has no Swarm form.` | Any other refused service key, `ports[].app_protocol`, a refused service network key | [Refused keys](Usage-Stacks-Swarm-Compose-File#refused-keys) |
| `Device reservations have no Swarm form.` | `deploy.resources.reservations.devices` | [Refused keys](Usage-Stacks-Swarm-Compose-File#refused-keys) |
| `Binding a port to a host address has no Swarm form.` | `ports[].host_ip` | [Refused keys](Usage-Stacks-Swarm-Compose-File#refused-keys) |
| `Mount consistency has no Swarm form.` | `volumes[].consistency` | [Refused keys](Usage-Stacks-Swarm-Compose-File#refused-keys) |
| `A mount of this type has no Swarm form.` | A mount `type` other than `volume`, `bind`, `tmpfs` | [Refused keys](Usage-Stacks-Swarm-Compose-File#refused-keys) |
| `Volume labels are set by the product.` | `volumes[].volume.labels` | [Refused keys](Usage-Stacks-Swarm-Compose-File#refused-keys) |
| `Relabelling a bind mount has no Swarm form.` | `volumes[].bind.selinux` | [Refused keys](Usage-Stacks-Swarm-Compose-File#refused-keys) |
| `Only the overlay driver is supported for a Swarm network.` | A network `driver` other than `overlay` | [Refused keys](Usage-Stacks-Swarm-Compose-File#refused-keys) |
| `Address pool options have no Swarm form.` | Network `ipam.options` | [Refused keys](Usage-Stacks-Swarm-Compose-File#refused-keys) |
| `Auxiliary addresses have no Swarm form.` | Network `ipam.config[].aux_addresses` | [Refused keys](Usage-Stacks-Swarm-Compose-File#refused-keys) |
| `a secret value must come from a secret variable, not from the file.` | Secret `content` | [Refused keys](Usage-Stacks-Swarm-Compose-File#refused-keys) |
| `dockmin cannot read other files on the server for a stack.` | Config or secret `file` spelled in another case | [Refused keys](Usage-Stacks-Swarm-Compose-File#refused-keys) |
| `a config must be read from a plain file.` | A config `file` names a secret file | [Refused keys](Usage-Stacks-Swarm-Compose-File#refused-keys) |
| `a secret must be read from a secret file.` | A secret `file` names a plain file | [Refused keys](Usage-Stacks-Swarm-Compose-File#refused-keys) |
| `This key is not supported for a Swarm stack.` | A key the translation does not name, including keys added by later Compose versions | [Refused keys](Usage-Stacks-Swarm-Compose-File#refused-keys) |
| ``only a `content`, `environment` or `external` source is supported.`` | A config or secret source other than those three | [Refused keys](Usage-Stacks-Swarm-Compose-File#refused-keys) |

## Configs and secrets

| Message | Cause | Fix |
|---|---|---|
| `A config cannot be read from a secret variable.` | A config `environment` names a secret variable | [Configs and secrets](Usage-Stacks-Swarm-Compose-File-Resources#configs-and-secrets) |
| `A service setting other than environment cannot use the secret variable {names}.` | A `services` setting refers to a secret variable | Use it in `environment` or a secret, or make it a plain variable. [Secret values](Usage-Stacks-Swarm-Compose-File-Resources#secret-values) |
| `Config content cannot use the secret variable {names}.` | A config's `content` refers to a secret variable | Use a secret, or a plain variable |
| `A volume setting cannot use the secret variable {names}.` | A volume's `driver`, `driver_opts` or `labels` refers to a secret variable | Use a plain variable |
| `A network setting cannot use the secret variable {names}.` | A network's `driver`, `driver_opts`, `labels` or `ipam` refers to a secret variable | Use a plain variable |
| `A config setting cannot use the secret variable {names}.` | A config's `labels` or `template_driver` refers to a secret variable | Use a plain variable |
| `A secret's labels, driver and options cannot use the secret variable {names}.` | One of these settings, or `template_driver`, refers to a secret variable | Use a plain variable |
| `A name cannot use the secret variable {names}.` | The `name` of a network, volume, config or secret refers to a secret variable | Use a plain variable |
| `A config must be read from a plain file.` | A config `file` names a secret file | [Configs and secrets](Usage-Stacks-Swarm-Compose-File-Resources#configs-and-secrets) |
| `Use exactly one of content and environment.` | A config sets both or neither | [Configs and secrets](Usage-Stacks-Swarm-Compose-File-Resources#configs-and-secrets) |
| `This must name a variable of the stack.` | `environment` names an undefined variable | [Configs and secrets](Usage-Stacks-Swarm-Compose-File-Resources#configs-and-secrets) |
| `A secret must name a secret variable.` | A secret `environment` names a plain variable | [Configs and secrets](Usage-Stacks-Swarm-Compose-File-Resources#configs-and-secrets) |
| `This must name a secret variable of the stack.` | A secret `environment` names no variable of the stack | [Configs and secrets](Usage-Stacks-Swarm-Compose-File-Resources#configs-and-secrets) |
| `This secret variable holds no value.` | The secret variable is empty | [Configs and secrets](Usage-Stacks-Swarm-Compose-File-Resources#configs-and-secrets) |
| `A secret must be read from a secret file.` | A secret `file` names a plain file | [Configs and secrets](Usage-Stacks-Swarm-Compose-File-Resources#configs-and-secrets) |
| `This config contains the value of a secret variable, which every reader of configs would see.` | Config content holds a secret value | [Configs and secrets](Usage-Stacks-Swarm-Compose-File-Resources#configs-and-secrets) |
| `This setting contains the value of a secret variable, which every reader of {kind} would see.` | A label, option, driver or address of a network, config or secret holds a secret value | [Secret values](Usage-Stacks-Swarm-Compose-File-Resources#secret-values) |
| `This value contains the value of a secret variable, which every reader of services would see.` | A service specification string other than an environment value holds a secret value | [Configs and secrets](Usage-Stacks-Swarm-Compose-File-Resources#configs-and-secrets) |
| `Content must be from 1 byte to 128 KiB.` / `A secret must be from 1 byte to 64 KiB.` | A config or secret outside its size range | [Configs and secrets](Usage-Stacks-Swarm-Compose-File-Resources#configs-and-secrets) |
| `Must be golang.` | `template_driver` on a config or secret with another value | [Configs and secrets](Usage-Stacks-Swarm-Compose-File-Resources#configs-and-secrets) |
| `Must be a secret driver name.` | Secret `driver` that is not a driver name | [Configs and secrets](Usage-Stacks-Swarm-Compose-File-Resources#configs-and-secrets) |
| `Use either a driver or environment.` | A secret with `driver` and `environment` or a secret file | [Configs and secrets](Usage-Stacks-Swarm-Compose-File-Resources#configs-and-secrets) |
| `Set a driver for the options.` | Secret `driver_opts` without `driver` | [Configs and secrets](Usage-Stacks-Swarm-Compose-File-Resources#configs-and-secrets) |
| `Only administrators may use secret drivers.` | A standard user's secret with `driver` or `driver_opts` | [Configs and secrets](Usage-Stacks-Swarm-Compose-File-Resources#configs-and-secrets) |

## Networks and volumes

| Message | Cause | Fix |
|---|---|---|
| `This network is not available.` | An external network is missing, or not visible to a standard user | [Networks](Usage-Stacks-Swarm-Compose-File-Resources#networks) |
| `This network cannot be used by a service.` | An external network is not swarm-scoped, or is the `host` network | [Networks](Usage-Stacks-Swarm-Compose-File-Resources#networks) |
| `This network exists with other settings, and Docker cannot change a network in place.` | A network of the stack differs from the file in driver, flags, options or addressing | Remove the network, then deploy again, or change the file back |
| `A path inside the stack's own directory or this server's data directory names a path on this server, not on a Swarm node.` | A bind mount source inside the stack's directory or the data directory | [Networks](Usage-Stacks-Swarm-Compose-File-Resources#networks) |

| Message | Cause | Fix |
|---|---|---|
| `Network {name} already exists and does not belong to this stack.` | The stack declares a network that exists without the stack's namespace label | See [Objects that already exist](Usage-Stacks-Swarm-Compose-File-Resources#objects-that-already-exist) |
| `A service cannot change between {old} and {new} mode. Remove it from the file, redeploy with orphan removal, then add it again.` | A redeploy changes a service between `replicated`, `global`, `replicated-job` and `global-job` | Follow the message, or keep the mode |
| `No environment you can reach is registered for this node.` | A standard user's service mounts a named volume and is pinned with `node.id` to a node that no environment the user can reach verifies as. Shown at the service's `deploy.placement.constraints` | [Node environment](Usage-Swarm-Services-Create-Restrictions#node-environment) |
| `More than one environment is registered for this node.` | Two environments verify as the pinned node. Activity reason `node_environment_ambiguous` | Remove one of the two environments, or pin to another node |

## Existing objects and port collisions

### Objects that already exist

| Message | Cause | Fix |
|---|---|---|
| `Service Shop_web already exists and does not belong to this stack.` | A service, network, config or secret of that name exists without the stack's label, or a config of the stack has other content under the same name. Several objects are joined with `; ` | [Objects that already exist](Usage-Stacks-Swarm-Compose-File-Resources#objects-that-already-exist) |

### Port collisions

| Message | Cause | Fix |
|---|---|---|
| `Port 8080/tcp on every address is already published by the service {holder}.` | A published port of the file matches a port another service publishes. The refusal carries the field `services.{service}.ports` | [Port collisions](Usage-Stacks-Swarm-Compose-File-Resources#port-collisions) |
| `Service {service}: port 8080/tcp on every address is published on the manager by the container {holder}. This conflicts if a task of the service is placed there.` | Warning: a host-mode port matches a container on the manager | [Port collisions](Usage-Stacks-Swarm-Compose-File-Resources#port-collisions) |
| `The service list was too large to read here, so ports published by other services were not checked.` | Warning: the cluster's service list could not be read in full | [Port collisions](Usage-Stacks-Swarm-Compose-File-Resources#port-collisions) |
| `Service {service}: a container you cannot see on the manager publishes a port that overlaps the host-mode ports this service publishes.` | Warning: a container the user cannot see holds an overlapping port | [Port collisions](Usage-Stacks-Swarm-Compose-File-Resources#port-collisions) |
| The file is refused with no other comparison | More than 1024 published ports in the file | [Port collisions](Usage-Stacks-Swarm-Compose-File-Resources#port-collisions) |

## See also

- [Stack troubleshooting](Troubleshooting-Stacks)
- [Swarm Compose file](Usage-Stacks-Swarm-Compose-File)
- [Swarm resources](Usage-Stacks-Swarm-Compose-File-Resources)
- [Swarm stack errors](Troubleshooting-Stacks-Swarm)
