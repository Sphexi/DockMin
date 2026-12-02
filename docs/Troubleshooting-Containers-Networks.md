Messages shown by the network pages: list, create, attach, detach, remove, busy and prune, with their causes and fixes. Messages about containers that share another container's network are on [Troubleshooting containers](Troubleshooting-Containers#network-problems).

## Network list and create

### Network list

| Message | Cause | Fix |
|---|---|---|
| `This host reports more network data than can be listed here (limit 16 MiB).` | The host's network list exceeds 16 MiB. No partial list is shown | [Network list](Usage-Networks#network-list) |
| The host message of a failed list read | The host is unreachable, unsupported, refused credentials or failed | [Troubleshooting-Environments](Troubleshooting-Environments) |

### Create

| Message | Cause | Fix |
|---|---|---|
| `Only administrators can create this kind of network.`, `Only administrators can choose addresses; leave this empty to use Docker's.`, `Only administrators can set the option {key}.` | A standard user used an administrator-only driver, address or option | Ask an administrator, or use `bridge` or `overlay` with automatic addressing and the allowed options |
| `Choose one of the offered drivers.` | The driver or IPAM driver is not an offered built-in, or not an enabled plugin on the host. A standard user is offered no plugin. A plugin disabled after the form opened | Choose a listed driver. Enable the plugin on the host, then reopen the form |
| `Only administrators can set the address management option {key}.` | A standard user set an IPAM driver option | Ask an administrator |
| `Driver and IPAM options total at most 32.` | More than 32 option rows across both lists | Remove rows |
| `Only overlay networks can be made attachable.` | `Attachable` on a driver other than overlay | Clear `Attachable` |
| `A network with this name already exists.` | The name is taken | Choose another name |
| `This subnet overlaps the existing network {name}.` | The subnet overlaps another network | Choose a free subnet |
| `The IPv4 subnet has host bits set; the network is 10.20.0.0/24.` (with the network of the entered subnet) | The subnet has host bits set | Enter the network address |
| `The IPv4 subnet overlaps {range}, which cannot be used here.` (`IPv6` for the IPv6 field) | The subnet overlaps a refused range | Choose another range |
| `A {driver} network needs a subnet.` | A `macvlan` or `ipvlan` network has no subnet | Enter a subnet |
| `Docker refused this network configuration.` | Docker refused the configuration. An administrator also sees `Docker said` with Docker's text | Correct the configuration |
| `The Docker host did not answer in time. The action may still complete.` | The host did not answer | Check the network list before submitting again |
| The host message | The host is unavailable | [Troubleshooting-Environments](Troubleshooting-Environments) |

## Attach and detach

### Attach

| Message | Cause | Fix |
|---|---|---|
| `This container shares another network namespace and cannot join networks.` | The container's network mode is `host`, `none` or `container:` | None |
| `A container cannot join this network.` | The network driver is `host` or `none` | Choose another network |
| `The container is already connected to this network.` | The container has an endpoint on the network | None |
| `This overlay network is not attachable.` | The overlay network is not attachable | Create the network with `Attachable` |
| `Aliases are not available on this network.`, `Static addresses are not available on this network.` | The network is predefined | Use a user network |
| `Use at most 16 aliases, each made of letters, digits and hyphens.` | More than 16 aliases, or an alias that is not a DNS label | Correct the aliases |
| `The container no longer exists.`, `The network no longer exists.` | The object was removed | Reload the page |
| `Docker refused to connect this container to the network. The address may be in use.` | Docker refused the attach | Choose another address |

### Static addresses

| Message | Cause | Fix |
|---|---|---|
| `Enter a valid IP address.` | The value is not an IP address | Enter an IP address |
| `Enter an IPv4 address.`, `Enter an IPv6 address.` | The wrong family for the field | Use the field of the family |
| `IPv6 is not enabled on this network.` | The network has IPv6 disabled | Choose another network |
| `This network has no IPv4 subnet configured.` (`IPv6` for the IPv6 field) | The network has no subnet of that family | Leave the address empty |
| `The address must lie inside the network's subnet.` | The address is outside the subnet | Enter an address in the subnet |
| `The address cannot be the network address of the subnet.`, `The address cannot be the broadcast address of the subnet.`, `The address is the network's gateway.` | The address is reserved | Enter another address |
| `This address is already in use on the network.` | An endpoint the network reports holds the address | Enter another address |

### Detach

| Message | Cause | Fix |
|---|---|---|
| `Docker refused to disconnect this container from the network.` | Docker refused the detach | [Detach](Usage-Networks#detach) |
| `This is the container dockmin runs in. It cannot be detached from a network from dockmin, because dockmin could lose its own connection.` | The container is the one dockmin runs in | Detach it on the host |

## Remove, busy and prune

### Remove

| Message | Cause | Fix |
|---|---|---|
| `The network is used by one or more containers or services.` | Containers or services use the network. Also shown when Docker refuses the removal of a swarm-scoped network | Detach the containers and edit the services, then remove again |
| `This network is provided by Docker and cannot be removed.` | The network is predefined or system | None |
| `This network changed since you reviewed it; nothing was changed.` | The name or the use differs from the confirmation | Open `Remove` again |
| `The network no longer exists.` | The network was removed | Reload the list |
| `Docker refused the action.` | Docker refused the removal | [Remove](Usage-Networks#remove) |

### Busy

| Message | Cause | Fix |
|---|---|---|
| `{Who} started a {action} on it {N} seconds ago and it has not finished. Wait for it to complete, then try again.` | Another action holds the network or the container. `{Who}` is `You`, `Another user` or, for administrators, the holder's name. The action is `remove`, `connect` or `disconnect` | Wait for the action to end |

### Prune

| Message | Cause | Fix |
|---|---|---|
| `Select between 1 and 100 networks.` | The prune selection is empty or over 100 | Run the prune again |
| `N more networks are not in this prune. Run it again afterwards for the rest.` | More than 100 candidates exist | Run the prune again |

## See also

- [Troubleshooting containers](Troubleshooting-Containers)
- [Networks](Usage-Networks)
- [Troubleshooting environments](Troubleshooting-Environments)
