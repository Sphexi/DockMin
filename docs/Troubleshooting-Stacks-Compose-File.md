Messages and reasons from the Compose file checks: names, the create form, refused constructs, objects that already exist and name and port collisions.

## Names and the create form

### Stack names

| Message | Cause | Fix |
|---|---|---|
| `Use 1 to 63 lower-case letters, digits, '-' and '_', starting with a letter or digit.` | The name breaks the grammar. Other input is refused, never changed | Type a name that fits |
| `A stack or Compose project with this name already exists on this environment.` (reason `name_in_use`) | A stack, Compose project or Swarm namespace has the name in any case. The name is already used in the environment | Choose another name, or adopt the existing project. See [Stack names](Usage-Stacks-Compose-File#stack-names) |

### Create form

| Message | Cause | Fix |
|---|---|---|
| `Use either the text box or a file, not both.` | Both a pasted file and an upload were given | Give one |
| `Paste a Compose file or choose one to upload.` | Neither was given | Give one |
| `The Compose file can be at most 128 KiB.` | The file is over 131,072 bytes | Shorten the file |
| `The Compose file must be UTF-8 text.` | The bytes are not valid UTF-8 | Save the file as UTF-8 |
| `The Compose file is empty.` | No content | Add content |
| `The stack exists but was not deployed; redeploy it from its page.` | No job slot was free after the create step | Redeploy from the stack page |

## File checks

### Reasons

| Message | Cause | Fix |
|---|---|---|
| Reason `invalid` | A field broke its rule: a name, the file source, a variable name or value, an image reference or a limit | See [Checks](Usage-Stacks-Compose-File-Checks#checks) |
| `Docker Compose rejected the file` (reason `invalid_compose`) | The YAML broke a rule, Docker Compose rejected the file, or Compose did not finish checking it in time | See [Checks](Usage-Stacks-Compose-File-Checks#checks) |
| `The file uses something dockmin does not allow` (reason `refused_construct`) | The file holds a refused construct | See [Refused constructs](Usage-Stacks-Compose-File-Checks#refused-constructs) |
| `The file uses options your role cannot deploy` (reason `restricted`) | A standard-user restriction, a reserved label, a container or volume the user cannot change, or a credential rebind | See [Standard user restrictions](Usage-Stacks-Compose-File#standard-user-restrictions) and [Reserved labels](Usage-Stacks-Compose-File-Checks#reserved-labels) |
| `The file is too large` (reason `too_large`) | The Compose file is over 128 KiB, a companion file is over 64 KiB, or the stack would hold more than 20 files or 128 KiB of files | See [Limits](Reference-Limits-Stacks#compose-stack-limits) |
| `An image the stack needs is not on the host` (reason `image_missing`) | `pull_policy: never` and the image is absent | See [Checks](Usage-Stacks-Compose-File-Checks#checks) |

### Messages

| Message | Cause | Fix |
|---|---|---|
| `Docker Compose rejected this file.` | Step 3: Compose could not resolve the file. Compose's own text follows in `Docker Compose output` | Read the output and correct the file |
| `Docker Compose did not finish checking this file in time.` | Step 3 passed its 30 second limit | See [Checks](Usage-Stacks-Compose-File-Checks#checks) |
| `A volume or network name is not a valid Docker name.` | A project object name is not a valid Docker name | Rename the volume or network |
| `The stack membership labels are set by the product.` | A `com.docker.compose.project`, `com.docker.stack.namespace` or `com.docker.swarm.service.id` label is set | Remove the label |
| `Only administrators may use {restricted use}.` | A standard user's file uses a restricted option | See [Standard user restrictions](Usage-Stacks-Compose-File#standard-user-restrictions) |
| `This option is not recognised, so only administrators may use it.` | A key outside the standard user allow-list | See [Standard user restrictions](Usage-Stacks-Compose-File#standard-user-restrictions) |
| `No volume with this name is available to you.` | An external volume is missing or not accessible to a standard user | See [Standard user restrictions](Usage-Stacks-Compose-File#standard-user-restrictions) |
| `No network with this name is available to you.` | An external network is missing or not accessible to a standard user | Create the network or ask for access |

## Refused constructs and product limits

| Message | Cause | Fix |
|---|---|---|
| `dockmin cannot read other files on the server for a stack.` | `include`, `env_file`, `label_file`, `extends.file` or `file` spelled in another case, or a resolved path that is not a companion file | Name a file added to the stack |
| `Name a file added to this stack, as `name` or `./name`.` | A file reference is absolute, has `..`, a subdirectory, `~`, a URL, `oci://`, a Git reference, is empty or holds `$` | Use `name` or `./name` |
| `only `path` is supported for an include.` | An `include` entry has another key | Use `path` only |
| `this key is not supported.` / `this top-level key is not supported.` | `models`, `develop` or an unsupported top-level key | Remove it |
| `dockmin cannot build images for a stack.` | `build` or `pull_policy: build` where builds are not admitted | Use an image, or see [Builds](Usage-Stacks-Builds) |
| `dockmin does not run provider services.` | A `provider` service | Remove it |
| `only a `content` or `environment` source is supported.` | A config or secret source other than `content`, `environment` or `file` | Use a supported source |
| `YAML merge keys (`<<`) are not supported.` | A merge key under `services`, `configs`, `secrets` or `include` | Write the keys out |
| `keys must be text.` | A key is not text | Quote the key |
| `the variable NAME is reserved and cannot be used in a stack.` | The file refers to one of the six process names or a generated source variable | Remove the reference. Write `$$HOME` for a shell variable |
| `an environment variable name cannot be interpolated.` | An `environment` name contains `$` | Write the name literally |
| `this must be true or false.` / `this must be text.` | An `env_file` `required` or `format` has the wrong type | Correct the value |
| `A stack can have at most 50 services.` | Over 50 services | See [Limits](Reference-Limits-Stacks#compose-stack-limits) |
| `A stack can create at most 50 networks.` | Over 50 networks | Reduce them |
| `A stack can create at most 50 volumes.` | Over 50 volumes | Reduce them |
| `A service can run at most 20 replicas.` | `scale` or `deploy.replicas` over 20 | Lower it |
| `A container name cannot look like a container id.` | `container_name` is 64 hexadecimal digits | Rename it |
| `This top-level key is not supported.` | The resolved model has a top-level key outside the supported set | Remove it |

## Objects that already exist

| Message | Cause | Fix |
|---|---|---|
| Reason `preexisting_objects` | The deployment found objects that already exist on the host | See [Objects that already exist](Usage-Stacks-Compose-File-Checks#objects-that-already-exist) |

| Message | Cause | Fix |
|---|---|---|
| `Volume shop_data already exists and does not belong to this stack.` | A volume or network with the name exists without this project's label, or has its own access control. Several are joined with `; ` | See [Objects that already exist](Usage-Stacks-Compose-File-Checks#objects-that-already-exist) |

| Message | Cause | Fix |
|---|---|---|
| `Network {name} already exists and does not belong to this stack.` | The stack declares a network that exists without the stack's project label, or with a control of its own | See [Objects that already exist](Usage-Stacks-Compose-File-Checks#objects-that-already-exist) |

## Name and port collisions

| Message | Cause | Fix |
|---|---|---|
| `Container name in use` (reason `container_name_in_use`) or `Port in use` (reason `port_in_use`) | A container name or published port collides with another container | See [Name and port collisions](Usage-Stacks-Compose-File-Checks#name-and-port-collisions) |
| `Port range too large` (reason `port_range_too_large`) | The file publishes more than 1024 host ports | See [Name and port collisions](Usage-Stacks-Compose-File-Checks#name-and-port-collisions) |

| Message | Cause | Fix |
|---|---|---|
| `The container name {name} is already used by the container {holder} ({short id}).` | A container outside the stack has the name | See [Name and port collisions](Usage-Stacks-Compose-File-Checks#name-and-port-collisions) |
| `Port 8080/tcp on every address is already published by the container {holder}.` | A running, paused or restarting container publishes an overlapping port. Several ranges read `Ports 8000-8010, 8080/tcp on ...`, at most three, then `...` | See [Name and port collisions](Usage-Stacks-Compose-File-Checks#name-and-port-collisions) |
| `The file publishes more than 1024 host ports, which is more than can be checked. Publish fewer ports or a narrower range.` | Over 1024 host ports in all entries | Publish fewer ports |
| `Service {service}: port 8080/tcp on every address is published by the container {holder}, which is not running.` | Warning: a stopped container has an overlapping binding | See [Name and port collisions](Usage-Stacks-Compose-File-Checks#name-and-port-collisions) |
| `The container list was too large to read here, so container names and published ports were not checked.` | Warning | Check collisions by hand |
| `Some stopped containers were not checked for published ports.` | Warning: more than 50 containers are restarting or stopped, or one's configuration could not be read | Check by hand |
| `Some containers publish more ports than can be checked here; the rest were not checked.` | Warning: more than 512 port bindings on a restarting or stopped container | Check by hand |
| `The stored file could not be checked for container names and published ports.` | Warning on the redeploy confirmation: Compose cannot resolve the stored file | See [Name and port collisions](Usage-Stacks-Compose-File-Checks#name-and-port-collisions) |
| `Service {service}: a container you cannot see has a stopped port binding that overlaps the ports this service publishes.` | Warning: a stopped container the user cannot see | See [Name and port collisions](Usage-Stacks-Compose-File-Checks#name-and-port-collisions) |

At most 20 refusals or warnings are listed, then `and N more.`

## See also

- [Stack troubleshooting](Troubleshooting-Stacks)
- [Compose file](Usage-Stacks-Compose-File)
- [Checks](Usage-Stacks-Compose-File-Checks)
- [Deploy errors](Troubleshooting-Stacks-Deploy)
