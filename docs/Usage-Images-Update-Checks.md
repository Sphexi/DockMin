An update check compares the digest an image holds locally for a reference with the digest its registry reports now. Everyone who can see the environment may run one.

## Check for updates

1. Select `Check for updates` on the image list (it checks the tags of the page) or on the image page (its tags).
2. Read the result. The status of each reference updates in place.
3. For `Unknown`, read the reason under [Results](#results).

| Item | Value |
|---|---|
| Started by | `Check for updates` on the list and on the image page. `container-updater` runs also check ([Detection](Operations-Automation-Container-Updater#detection)) |
| References | 1 to 25 distinct references at once. More is refused: `Check between 1 and 25 references at once.` |
| Stored | The latest result of each reference, shown in the list ([Stored update status](Usage-Images#image-list)) |
| Result cache | The server keeps each answer for 30 seconds, `Unknown` included, for every caller. A check inside that time returns it. A `busy` answer is not kept |
| Swarm services | `container-updater` compares the digest in a service's image with the registry's, not the host's images, and stores nothing ([Swarm detection](Operations-Automation-Container-Updater-Swarm#swarm-detection)) |
| Run from | The dockmin server. A registry only the Docker host can reach reads as `Unknown` |
| Limits | 2 update-check requests at once for each user; 4 registry checks at once for the instance, shared with `container-updater` runs. A check joins an identical one already running ([Limits](Reference-Limits-Images-and-Registries#image-references-and-lists)) |

## Registry request

| Item | Value |
|---|---|
| Request | `HEAD` of the manifest of the repository and tag, through the registry's v2 API, over HTTPS, accepting OCI and Docker manifest and index media types, `User-Agent: dockmin-image-update-check` |
| Authentication | Unauthorised (401) with a `Bearer` challenge sends one `GET` to the `https` token service, with the set's login when there is one, and repeats the `HEAD` with the token. A `Basic` challenge sends the set's login to the registry |
| Token reuse | Within one check, a token is used again for other tags of the same repository with the same credential set. A refused token is replaced once. No token is kept after the check |
| Connections | Within one check, a connection is used again for the same registry and credential set when the registry keeps it open. Reconnects go to the address that was checked |
| Compared | The `Docker-Content-Digest` header, which must be one `sha256:` value |
| Connects to | The address of the bound set, with the set's TLS settings. For a reference with no binding or a `credential_missing` binding: the registry in the reference, with verified certificates and no login. `docker.io` is contacted at `registry-1.docker.io` |
| Limits | 5 s name lookup, 5 s per connection, 10 s per exchange, 30 s in all. Redirects are not followed |
| Proxy variables | Not read ([Registry connections](Administration-Registries#registry-connections)) |
| Credentials | Never sent without a verified certificate |

A reference with no usable binding is checked anonymously at the registry its reference names.

| Registry address | Entry needed |
|---|---|
| The registry and its token service resolve to globally routable addresses | None. The Docker Hub and GitHub Container Registry entries a new instance starts with are not required ([Entries a new instance starts with](Administration-Registries#entries-a-new-instance-starts-with)) |
| Either resolves to another address | An entry for the registry address, with authentication off if it needs none, granted to the environment. Any credential set counts, an entry with authentication off included |

- Without that entry the check refuses every address that is not global, after name resolution and before connecting, for the registry and for the token service it names. The result is `Unknown` with `private_address`.
- Refused addresses: `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `100.64.0.0/10`, IPv6 `fc00::/7`, loopback, link-local, and IPv4 addresses embedded in IPv6 forms of these.
- With an entry granted, only the [address policy](Reference-Security#address-policy) applies.
- The check for a dockmin update is not restricted.
- Nothing contacts a registry without an administrator's pull or check, a user's update check or a `container-updater` run.

## Results

| State | Meaning |
|---|---|
| `Up to date` | A local digest equals the registry's |
| `Update available` | The registry's digest differs from every local digest |
| `Pinned` | The reference names a digest, so it does not change |
| `Unknown` | The check could not decide. The reason follows |

| Reason | Cause |
|---|---|
| `no_local_digest` | The host holds no registry digest for the image; it was built or tagged locally |
| `credential_not_available` | The user holds no grant on the bound set, or the set is not granted to the environment, or its secret cannot be read |
| `credential_mismatch` | The bound set is for a different registry |
| `invalid_reference` | The reference is not valid |
| `image_id_reference` | The text is an image id, not a registry reference. No registry is contacted |
| `busy` | Not checked: no check slot came free within 10 seconds. Not kept. Only checks started by a user; a `container-updater` run waits |
| `authentication_required` | The anonymous check was refused as unauthorised (401) or forbidden (403). Bind the image to a credential set |
| `private_address` | No registry entry is granted to the environment at the registry address, and the registry or its token service resolves to an address that is not globally routable |
| `no_digest` | The registry reported no digest |
| `dns`, `tcp`, `tls`, `certificate`, `authentication` | The connection stage that failed |
| `address_refused` | The registry or its token service is on this server or a link-local network and no permit covers it: `The registry or its token service is on this server or a link-local network. Set DOCKMIN_PERMITTED_INTERNAL_NETWORKS to allow it.` ([Address policy](Reference-Security#address-policy)) |
| `not_found` | The registry has no such repository or tag |
| `rate_limited` | The registry answered too many requests (429) |
| `protocol` | The reply was not a valid registry response |
| `timeout` | The registry did not answer in time |

`private_address` reads: `The registry is on a private network. Add a registry entry for its address, with authentication off if it needs none.`

A failure is the reference's `Unknown`, never `Up to date`. For a reference whose binding is `credential_missing`, the result carries `Checked anonymously; the bound set was deleted.`

### Refused by the registry

| Where | `authentication_required` | `private_address` |
|---|---|---|
| Update check | `Unknown` with the reason, each time the check runs. Binding the image to a credential set clears it | `Unknown` with the reason, each time the check runs. Granting a registry entry at the registry address clears it |
| `container-updater`, update mode | The first run that meets it records `image_update_refused` for the image and fails the object. Later runs count the object `held` and fail nothing, until the image is bound to a credential set or the reason changes | The same, until an entry is granted at the address or the reason changes |
| `container-updater`, report mode | Failed object, reason `authentication_required`. Holds are ignored | Failed object, reason `private_address`. Holds are ignored |

- Holds are explained under [Refusals and holds](Operations-Automation-Container-Updater-Holds-and-Cleanup#refusals-and-holds).
- A Compose stack reference whose check fails, for this or any other reason, is a failed object. The other services of the stack still update.
- With an entry granted at the address, only the loopback, link-local and metadata classes still need `DOCKMIN_PERMITTED_INTERNAL_NETWORKS`.

## See also

- [Images](Usage-Images)
- [Credential bindings](Usage-Images-Credential-Bindings)
- [Registries](Administration-Registries)
- [Container updater](Operations-Automation-Container-Updater)
- [Troubleshooting images and registries](Troubleshooting-Images-and-Registries)
