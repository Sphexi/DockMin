Networks are listed and managed per environment. The list and the network page are read from the host when the page opens. Nothing is cached.

## Access

Viewing needs sight of the environment ([Access](Usage-Environments#access)). A standard user without it sees nothing of its networks.

A network's visibility follows the order in [Visibility](Usage-Containers#visibility): the network's own resource control, then the control of its stack, then the default access policy for uncontrolled objects. A network belongs to a stack when it carries the label `com.docker.compose.project` or `com.docker.stack.namespace`.

| Action | Administrators | Standard users |
|---|---|---|
| List, network page | All networks | Networks they may see. Any other network is reported as not found |
| Create | Every offered driver, addressing and option | Remote environments they hold a grant on: `bridge`, and `overlay` on a Swarm manager, with automatic addressing and [allowed options](#options) only |
| Remove | Yes | Write access to the network |
| Prune | Yes | No |
| Attach | Yes | Write access to the container and to the network |
| Detach | Yes | Write access to the container |
| Access tab | Yes | No |

- A network the user may read but not change shows no `Remove` button.
- On a local socket environment a standard user has read access at most ([Local socket read ceiling](Usage-Access-Control#local-socket-read-ceiling)). Create, remove, attach and detach are refused.

| Withheld from standard users | Shown to administrators |
|---|---|
| Driver options (`Not shown for your role`) | Yes. Values are scrubbed of embedded secrets. A secret-named key shows `Redacted` |
| Values of secret-named label keys (`Redacted`) | Yes |
| Names of containers they may not see | Yes. The `Used by` count includes every container on the host |

## Network list

| Item | Value |
|---|---|
| Columns | Name (with short id and badge), Driver, Scope, Subnets, Flags, Stack, Used by, Actions |
| Flags | `Internal`, `Attachable`, `IPv6` |
| Actions column | `Details` for everyone. `Remove` for users with write access to a user network |
| Order | Name. The Name, Driver, Scope and Stack headers sort the list |
| Count | `N networks`, or `N networks match these filters, of M you can see` |
| Used by | Containers, then services. Those the viewer may see are named and linked. The rest are counted and not named. `Not used` when neither uses the network. `Service use unknown` when the host's services could not be read ([Service use](#service-use)) |
| Buttons | `Create network` for users who may create. `Prune networks` for administrators |

A container uses a network when it has an endpoint on it, in any state, including a container that has never started. A container whose network mode names the network without an endpoint does not count. A Swarm service counts as well.

| Badge | Networks |
|---|---|
| `Predefined` | `bridge` (driver `bridge`), `host` (driver `host`), `none` (driver `null`) |
| `System` | The Swarm `ingress` network, and `docker_gwbridge` (driver `bridge`) |
| None | Every other network |

A network is predefined or system by name and driver together. A user network called `bridge` with another driver is a user network.

| Filter | Match |
|---|---|
| Name contains | Case-insensitive substring of the name |
| Driver | `bridge`, `overlay`, `macvlan`, `ipvlan`, or `other` for any driver not listed |
| Scope | `local` or `swarm` |
| Use | `used` or `unused` |
| Kind | `user`, `predefined` or `system` |
| Stack | Case-insensitive exact match on the stack name |

An invalid filter value replaces the table with the message for the field. When the host cannot be read, an error replaces the list. Messages: [Network problems](Troubleshooting-Containers#network-problems).

## Network page

![Overview tab of the predefined bridge network](images/Usage-Networks-1.webp)

| Tab | Content | Shown to |
|---|---|---|
| Overview | Name, id, driver, scope, created, flags, stack, `Used by`, address pools (`Subnet`, `Gateway`, `IP range`), driver options, labels | Everyone. Driver options: administrators |
| Containers | `Connected now` (running containers: name, IPv4, IPv6 and MAC address), `Configured, not running` (stopped containers with an endpoint) and, on a Swarm manager, `Services` | Everyone, limited to what they may see |
| Access | Resource control | Administrators |

- `Used by` reads `{N} containers`, with `and {M} services` when a service uses the network, and `; service use is unknown` when the host's services could not be read.
- Values of driver options whose names look like secrets are redacted.
- The page offers `Remove` for networks the viewer may remove.

## Service use

On a Swarm manager, services use networks. A standalone host has no services.

| Item | Value |
|---|---|
| A service uses a network when | Its task template names the network as a target, by id or, when the target is not an id, by name. Or the service holds a virtual address on the network |
| Counted | Whether or not the service's tasks run |
| Read | From the service list, with the container list, on every list, network page, remove confirmation, removal and prune |
| Named | The services the viewer may see ([Access](Usage-Swarm#access-and-ownership)), linked to their pages. The rest are counted |
| `Use` filter | Counts containers and services together |

| Situation | List and network page | Remove confirmation, removal, prune |
|---|---|---|
| The service list is read | Services are counted and named | Services are counted. A network a service uses is not removed and is not a prune candidate |
| The service list cannot be read | The page renders and counts containers only. The list cell reads `Service use unknown` | Fails with the host message. Nothing is removed |

## Drivers

| Driver | Standalone | Swarm manager | Standard users |
|---|---|---|---|
| `bridge` | Yes | Yes (local scope) | Yes |
| `overlay` | No | Yes. `Attachable` is off by default | Yes |
| `macvlan` | Yes. A subnet is required | Yes (local scope). A subnet is required | No |
| `ipvlan` | Yes. A subnet is required | Yes (local scope). A subnet is required | No |
| `host`, `none` | Not created | Not created | No |
| Plugin driver | Administrators only | Administrators only | No |

- Overlay is offered only when the environment is recorded as a Swarm manager. A worker, a standalone host and an environment never contacted are offered none.
- `host` and `none` exist on every host and the daemon allows one of each, so neither is offered. `ingress` is not offered.
- Administrators also see the host's enabled network driver plugins under `Installed plugins`, and an `IPAM driver` list of `default` and the enabled IPAM plugins. A standard user sees neither.
- Plugin names come from the host's plugin list and the daemon's `Plugins.Network` list, read when the form opens and when it is submitted. At most 64 of each kind, built-in names excluded. A failed read lists none and logs `network_plugins_unread`.
- A plugin driver needs no subnet, and the Engine decides its scope. `Attachable` is overlay only.
- A driver not offered, or disabled after the form opened, is refused beside the field: `Choose one of the offered drivers.` A standard user gets the same message.
- The driver is chosen first. The fields of the chosen driver sit in one group whose legend names the driver (`Bridge settings`, `Overlay settings`, `Macvlan settings`, `Ipvlan settings`). `Attachable` is present for `overlay` only. Addressing is present for administrators only.
- An overlay network has scope `swarm` and a 25-character id. Services attach to overlay networks from the service form ([Create a service](Usage-Swarm-Services-Create#create-a-service)). A container attaches only to an attachable overlay network ([Attach](#attach)).
- `ingress` and `docker_gwbridge` carry the `System` badge, cannot be removed and are not offered for create. A service that publishes a port in `ingress` mode holds an address on `ingress` and is listed as its user.

## Create

1. Open `Create network` on the network list.
2. Choose the `Driver`. Choose `Continue` to redraw the form with the fields of that driver.
3. Fill `Name` and the driver's settings. Administrators may fill `Addressing`. Any user may add driver options and labels.
4. Choose `Create network`. The network page opens. When a field is refused, the form returns with the message beside the field.

| Field | Rule |
|---|---|
| Name | 1 to 255 characters: letters, digits, `_`, `.`, `-`. The first is a letter or digit. Not an id form (64 hexadecimal digits, or 25 lower-case letters and digits). Not `bridge`, `host`, `none`, `ingress` or `docker_gwbridge`, ignoring case |
| Driver | One of the [offered drivers](#drivers) |
| Internal | Containers on the network cannot reach outside it |
| Attachable | Overlay only |
| Enable IPv6 | An IPv6 subnet needs it. It may be on with no IPv6 subnet. Docker then allocates the range |
| Addressing | [Subnet, gateway and allocation range](#addressing), one set for IPv4 and one for IPv6. Administrators only |
| Driver options | Up to 32 key and value rows ([Options](#options)) |
| IPAM driver | `default` or an IPAM plugin. Administrators only |
| IPAM driver options | Key and value rows for the IPAM driver. Administrators only. Shared 32-row limit ([Options](#options)) |
| Labels | Up to 64 key and value rows, 64 KiB in all. Key at most 255 characters. No NUL in a value |

- Labels with the keys `com.docker.compose.project`, `com.docker.stack.namespace` and `com.docker.swarm.service.id` are refused, whatever their case and surrounding whitespace.
- A duplicate option key (ignoring case) or label key is refused.
- The new network is put under a resource control owned by its creator ([Ownership](#ownership)).
- A standard user who uses an administrator-only driver, address or option is refused beside the field.
- A subnet that overlaps another network is refused, naming the other network.
- When Docker refuses the configuration, or the host does not answer in time, the form shows a banner. Check the network list before submitting again after a timeout, because the action may still complete.
- An administrator also sees Docker's own error text under the message, in a block headed `Docker said`. It is scrubbed, reduced to one line and cut to 300 characters. It appears only when the Engine refused the request with a message, and it is not written to any log line or activity row. A standard user sees the message only.
- Messages: [Network problems](Troubleshooting-Containers#network-problems).

## Addressing

Administrators set addressing. Without a subnet, Docker allocates from its default pools.

| Item | Rule |
|---|---|
| Pools | At most one IPv4 pool and one IPv6 pool. Each has a subnet, and optionally a gateway and an allocation range. No auxiliary addresses |
| Subnet form | CIDR with no host bits set. `10.20.0.5/24` is refused: the network is `10.20.0.0/24` |
| IPv4 prefix length | 8 to 30 |
| IPv6 prefix length | 48 to 120 |
| Family | The IPv4 field takes an IPv4 network and the IPv6 field an IPv6 network |
| Gateway | Same family as the subnet. Inside the subnet. Not the network address. Not the IPv4 broadcast address |
| Allocation range | CIDR in the same family, inside the subnet. The gateway may lie outside it |
| Overlap | The subnet may not overlap the subnet of any other network on the host |
| Macvlan, ipvlan | A subnet is required |

| Refused ranges (any overlap) |
|---|
| IPv4: `0.0.0.0/8`, `127.0.0.0/8`, `169.254.0.0/16`, `224.0.0.0/4`, `240.0.0.0/4` |
| IPv6: `::/128`, `::1/128`, `::ffff:0:0/96`, `fe80::/10`, `ff00::/8` |

- Overlap is checked against the networks Docker reports. Overlap with the host's own routes cannot be seen through the Engine API, and the form says so.
- A standard user sets a static address on an attachment only on a network an administrator created with a subnet.

## Options

| Rule | Value |
|---|---|
| Rows | At most 32, driver options and IPAM driver options together |
| Key | 1 to 128 characters: letters, digits, `.`, `_`, `-`. The first is a letter or digit |
| Value | At most 256 characters, no control characters |

Values are checked wherever the key appears:

| Key | Value |
|---|---|
| `com.docker.network.driver.mtu` | Whole number from 68 to 65535. From 1280 when IPv6 is in use |
| `com.docker.network.bridge.enable_icc`, `com.docker.network.bridge.enable_ip_masquerade` | `true` or `false` |
| `encrypted` | Empty or `true` |
| `macvlan_mode` | `bridge`, `vepa`, `passthru` or `private` |
| `ipvlan_mode` | `l2`, `l3` or `l3s` |
| `ipvlan_flag` | `bridge`, `private` or `vepa` |
| `parent` | A Linux interface name of at most 15 characters (letters, digits, `_`, `.`, `@`, `-`; the first a letter or digit), such as `eth0.10` |

| Driver | Options a standard user may set |
|---|---|
| `bridge` | `com.docker.network.bridge.enable_icc`, `com.docker.network.bridge.enable_ip_masquerade`, `com.docker.network.driver.mtu` |
| `overlay` | `encrypted`, `com.docker.network.driver.mtu` |

- Any other key is refused for a standard user beside the row, including `com.docker.network.bridge.name`, `com.docker.network.bridge.gateway_mode_ipv4`, `com.docker.network.bridge.gateway_mode_ipv6`, `com.docker.network.bridge.host_binding_ipv4`, `com.docker.network.bridge.inhibit_ipv4`, `com.docker.network.bridge.trusted_host_interfaces` and `com.docker.network.driver.overlay.vxlanid_list`.
- Administrators may set any key that passes the key and value rules. The activity row lists the keys outside the standard list.
- Driver options are shown only to administrators.

## Attach

The Networks tab of a container ([Container page](Usage-Containers#container-page)) lists its attachments and, below them, an `Attach to a network` form.

1. Open the container's Networks tab.
2. Under `Attach to a network`, choose the `Network`. Fill `Aliases`, `IPv4 address` and `IPv6 address` as needed.
3. Choose `Attach`. The Networks tab shows the attachment. When a field is refused, the message appears beside it.

| Item | Value |
|---|---|
| Shown to | Users with write access to the container, when its network mode allows networks |
| Works on | Running and stopped containers. A stopped container joins the network when it starts |
| Offered networks | Not already joined. Not `host` or `none`. Not an overlay that is not attachable. A standard user is offered networks they hold write access to |
| Fields | Network, Aliases, IPv4 address, IPv6 address |
| Aliases | Separated by spaces or commas. At most 16. Each is a DNS label of letters, digits and hyphens, up to 63 characters, not starting or ending with a hyphen |
| Static addresses | Empty for Docker to assign one |
| Permission | Write access to the container and to the network |

Refused before Docker is asked:

- A container whose network mode is `host`, `none` or `container:`.
- A network with driver `host` or `none`.
- A network the container already has an endpoint on.
- An overlay network that is not attachable.
- Aliases or a static address on a predefined network.
- More than 16 aliases, or an alias that is not a DNS label.

### Static addresses

| Rule | Detail |
|---|---|
| Valid address | An IP address of the family of the field: IPv4 in the IPv4 field, IPv6 in the IPv6 field |
| IPv6 | Only on a network with IPv6 enabled |
| Subnet | The network has a subnet of that family, and the address lies inside it |
| Not allowed | The network address, the IPv4 broadcast address, the network's gateway, and an address held by an endpoint the network reports |

- Messages: [Network problems](Troubleshooting-Containers#network-problems).

## Detach

`Detach` on a row of the Networks tab opens a confirmation. It names the container, the network, and the addresses and aliases the container loses. The button reads `Detach container`.

| Item | Value |
|---|---|
| Permission | Write access to the container, when its network mode allows networks. Access to the network is not needed |
| Works on | Running and stopped containers. A running container leaves the network at once and its connections through it are dropped |
| Forced | Never. Docker is not asked to force the disconnect |
| The container dockmin runs in | Refused for every role. dockmin could lose its own connection ([dockmin's own container](Usage-Containers#dockmins-own-container)) |

A network is matched to an endpoint by id. For a container that has never started, whose endpoints carry no id, it is matched by name.

## Remove

Removal deletes a network. It needs write access to the network.

1. Open `Remove` on the network list or the network page.
2. Read the confirmation. When it reads `This network is in use`, detach the containers it names, or edit the services it names, and open `Remove` again.
3. Choose `Remove network`. The list opens with `Network removed.`

| Item | Value |
|---|---|
| Confirmation | The environment, the network, its driver, scope, stack, and the containers and services that use it |
| In use | A container in any state has an endpoint on it, or a service uses it ([Service use](#service-use)). Stopped containers count. A container's network mode is not consulted |
| In use: the confirmation | Reads `This network is in use`. Names the containers and services the viewer may see and counts the rest. Containers link to their Networks tab, where `Detach` is. The remove button is withheld |
| Force | None. A network in use is never removed |
| Predefined and system networks | Not removable. The confirmation reads `This network cannot be removed` and has no button |
| Reviewed state | A network renamed, or whose use changed, since the confirmation is not removed |
| Lock | The network is held for the removal ([Busy networks](#busy-networks)). The use is counted again under the lock |
| Access control | Deleted with the network |

- On a Swarm manager the confirmation and the removal read the services with the containers. When they cannot be read, both fail with the host message and nothing is removed.
- Messages: [Network problems](Troubleshooting-Containers#network-problems).

## Prune

Pruning removes unused networks in bulk. Administrators only.

1. Open `Prune networks` on the network list.
2. Read the list `N networks would be removed`. Each name is a target.
3. Choose `Remove N networks`. The result page lists each network and its outcome.

| Item | Value |
|---|---|
| Listing | Exactly the networks the prune removes |
| Candidates | Local-scope user networks that no container, in any state, has an endpoint on and that no service uses. Not predefined, not system, not swarm-scoped |
| Limit | At most 100 networks per prune, by name. A notice gives the rest: `N more networks are not in this prune. Run it again afterwards for the rest.` (`1 more network is not in this prune.` for one) |
| Run | The candidates are read again. A network that is no longer a candidate, or whose name changed, is skipped. Each network is removed on its own, and a failure does not stop the others |

| Result per network | Meaning |
|---|---|
| `Removed` | Gone |
| `Skipped: changed since you reviewed it` | No longer a candidate, or renamed |
| `Skipped: a container uses it now` | A container has an endpoint on it |
| `Skipped: another operation is running on it` | The network is busy |
| `Already gone` | Not found at removal |
| `Failed` | Docker refused or the host failed |

## Ownership

| Event | Access control |
|---|---|
| Create | The network is put under a resource control owned by its creator, administrators included, in the same operation. The control's access level is `write`. No other user or team is granted anything ([Ownership](Usage-Stacks#access-and-ownership)) |
| Saving fails | The network is kept. The page shows `Network created, but its ownership could not be recorded. An administrator can assign access to it.` The default access policy for uncontrolled objects applies |
| Remove | The control is deleted |
| Network made by a stack | It carries the stack's label and is visible to whoever may see the stack. A control on the network itself overrides the stack's |

Administrators see every network whatever its control and manage controls on the Access tab.

### Networks of a stack

A [stack](Usage-Stacks) names the networks it creates in its Compose file, and uses `{stack}_default` when a service has no network of its own. Compose reuses a network whose name matches.

| Event | Behaviour |
|---|---|
| A deployment declares a network that already exists | Refused unless the network carries the label `com.docker.compose.project` with the stack's name (any case) and has no control of its own. A network made on this page under a name a stack declares is refused until it is removed |
| A deployment declares a network that does not exist | Compose creates it with the project label. It has no control and is visible to whoever may see the stack |
| Stack removed | The project's networks are removed with its containers. The remove confirmation names them |
| External network in a stack file | Not created or removed by the stack. A standard user needs write access to it, and a network with the `host` driver is refused |
| Network driver, addressing and options in a stack file | A standard user may set the standard `bridge` options only, no `ipam` and no other driver: the rules of [Options](#options) and [Addressing](#addressing) ([Standard user restrictions](Usage-Stacks-Compose-File#standard-user-restrictions)) |

### Networks of a Swarm stack

A [Swarm stack](Usage-Stacks-Swarm) creates the overlay networks its file uses, named `{stack}_{key}`, and `{stack}_default` for a service that names none. Each carries the label `com.docker.stack.namespace`.

| Event | Behaviour |
|---|---|
| A deployment declares a network that already exists | Refused unless the network carries the stack's label (any case) |
| A network of the stack exists with other settings than the file | Refused. Docker cannot change a network in place |
| A deployment declares a network that does not exist | dockmin creates it with the stack's label. It has no control of its own and is visible to whoever may see the stack |
| Redeploy | A network of the stack that the file no longer declares is removed when no service that stays uses it |
| Stack removed | The stack's networks are removed after its services. A network Docker reports as in use is tried again once after 2 seconds, then kept as not managed with a copy of the stack's control |
| External network in a stack file | Not created or removed by the stack. It must be swarm-scoped or the predefined `host` network. A standard user needs write access to it, and `host` is refused |
| Driver, addressing and options in a stack file | Always `overlay`. A standard user may set `encrypted` and `com.docker.network.driver.mtu` only, and no `ipam` |
| Remove from this page | Refused while a service of the stack uses the network |

Messages: [Deploy errors](Troubleshooting-Stacks#deploy-errors), [Swarm stack errors](Troubleshooting-Stacks#swarm-stack-errors).

## Busy networks

One action runs on a network at a time. A second is refused at once and does not wait.

| Action | Held |
|---|---|
| Remove | The network |
| Attach, detach | The container and the network. A lifecycle action, recreate or remove on the container is busy meanwhile |

The refusal names who started the action (`You`, `Another user` or, for administrators, the holder's name) and how long ago. The holders follow [Busy containers](Usage-Containers-Lifecycle#busy-containers).

## See also

- [Usage-Containers](Usage-Containers)
- [Usage-Environments](Usage-Environments)
- [Usage-Swarm](Usage-Swarm)
- [Usage-Stacks](Usage-Stacks)
- [Usage-Volumes](Usage-Volumes)
- [Troubleshooting-Containers](Troubleshooting-Containers)
- [Reference-Activity-Events-Usage](Reference-Activity-Events-Usage)
