A registry credential set holds the address, the login and the TLS settings dockmin uses to reach one container registry. Administrators open it from `Registries` under Administration. Stored secrets are sealed with the encryption key ([Encryption](Administration-Encryption)). Related setting: `DOCKMIN_PERMITTED_INTERNAL_NETWORKS` ([Configuration](Reference-Configuration#listeners-and-network)).

## List

The list shows every set. It shows no user name and no secret.

| Item | Value |
|---|---|
| Columns | Name, Provider, Registry address, Authentication, Environments, Users and teams |
| Authentication column | `Authenticated` or `Anonymous` |
| `Offered nowhere` | Under the Environments count when the set has no environment grant |
| `TLS not verified` | Badge beside the name when certificate verification is off |
| `Default` | Badge beside the name when the set is the default for its address |
| `Added with this instance` | Badge beside the name when the set is one of the [entries a new instance starts with](#entries-a-new-instance-starts-with) and still carries that mark |
| Users and teams | The number of user grants plus team grants |
| Empty list | `No registries`, with the `Add registry` action |

## Add a registry

1. Open `Registries` under Administration and choose `Add registry`. The form opens with `Docker Hub` selected.
2. Choose the `Provider`. With JavaScript the provider fields change at once. Without it, choose `Use this provider` to reload the form. The name and user name entered so far stay. The address and the provider settings reset to the new provider's defaults.
3. Enter the `Name` and the address and provider settings ([Providers](Administration-Registries-Providers)).
4. Under `Authentication`, check `Authenticate to this registry` and enter the user name and the secret. Leave it unchecked for a registry that allows anonymous pulls. Amazon ECR always needs credentials.
5. For a GitLab or custom registry, set `Server certificate`. `Verify the registry's TLS certificate` is checked by default. For a private CA, paste PEM certificates into `Additional CA certificates` or choose a file ([TLS and CA bundle](Administration-Registries-Providers#tls-and-ca-bundle)).
6. Choose `Add registry`.

Result: the registry's page opens. A set with no environment grant is offered nowhere, so the page reads `This set is offered nowhere. Grant it to an environment before it can be used for a pull.` Grant it ([Grant a set to an environment](Administration-Registries-Access#grant-a-set-to-an-environment)) and run `Test connection` ([Connection test](#connection-test)).

If the form returns with errors, each one is beside its field. The secret and the certificates are never filled back in. Enter them again. Refusal texts: [Troubleshooting](Troubleshooting-Images-and-Registries#registry-connection-test).

![Add registry form with GitLab Container Registry chosen](images/Administration-Registries-1.png)

## Fields

| Field | Accepted values | Default | Effect | Who may set it |
|---|---|---|---|---|
| Name | 1 to 64 characters after trimming. Control and format characters refused. Unique, ignoring case | None, required | Names the set | Administrators |
| Provider | One of the six [providers](Administration-Registries-Providers) | `Docker Hub` | Decides the address rules, labels and TLS options | Administrators |
| Registry address | [Address rules](#address-rules) | The provider's default, if any | Where the registry is reached | Administrators |
| Authenticate to this registry | On or off. Off is refused for Amazon ECR | Off | Stores and sends a login | Administrators |
| User name | At most 256 characters. No colon. Control and format characters refused | None, required when authentication is on | Login name | Administrators |
| Secret | At most 16,384 characters. Control characters other than tab, carriage return and line feed refused. Blank counts as not entered | None, required when authentication is on unless a stored one is kept ([Editing](#editing)) | Login secret | Administrators |
| Verify the registry's TLS certificate | GitLab and custom only | On | [TLS](Administration-Registries-Providers#tls-and-ca-bundle) | Administrators |
| Additional CA certificates | GitLab and custom only. A text area and `Or choose a file` | None | Extra trust anchors | Administrators |
| Remove the stored CA certificates | Edit form, when a bundle is stored | Off | Deletes the bundle | Administrators |
| Provider settings | The settings of the chosen provider | The provider's | Provider-specific | Administrators |

The label of the user name and secret fields follows the provider. All problems found are reported together, beside the field they belong to. A CA bundle that is too large, not text, or not valid PEM is reported with the other problems.

## Address rules

An address is a host name or IP address with an optional port. It is stored in the canonical form `host[:port]`.

| Input | Result |
|---|---|
| `Registry.Example.COM` | Stored as `registry.example.com` |
| `https://registry.example.com/` | Stored as `registry.example.com`. The scheme and one trailing `/` are removed |
| `registry.example.com.` | Stored as `registry.example.com`. One trailing dot is removed |
| `registry.example.com:443` | Stored as `registry.example.com`. Port 443 is omitted |
| `registry.example.com:5000` | Accepted |
| `bücher.example` | Stored as `xn--bcher-kva.example` (IDNA-encoded) |
| `192.0.2.10` | Accepted |
| `[2001:db8::1]`, `[2001:db8::1]:5000` | Accepted. IPv6 is stored in square brackets |
| `2001:db8::1` | Refused: IPv6 needs square brackets |
| `http://registry.example.com` | Refused: plain-HTTP registries are not supported |
| `ftp://registry.example.com` | Refused: only the `https` scheme may be written |
| `registry.example.com/path`, `user@host`, `host?x`, `host#x`, `host%41`, `host\x` | Refused: path, credentials, query, fragment, percent-encoding, backslash |
| `host:0`, `host:65536`, `host:` | Refused: the port must be 1 to 65535 |
| `127.1`, `0x7f.1`, `2130706433`, `host.123` | Refused: a host that looks like a number but is not a dotted IPv4 address |
| `localhost`, `127.0.0.1`, `169.254.169.254`, `[::1]` | Refused: on this server or a link-local network ([Internal addresses](#internal-addresses)) |
| Spaces, control or invisible characters | Refused |
| Empty | Refused |

| Limit | Value |
|---|---|
| Stored address | At most 262 characters |
| Host name | At most 253 characters |
| Label | 1 to 63 characters from `a-z`, `0-9`, `_`, `-`. No `-` at either end |

- A fixed-address provider (Docker Hub, GitHub Container Registry) takes its address from the provider. A blank address is accepted. Any other address is refused.
- Plain-HTTP registries are not supported. Credentials never cross the network unencrypted.

### Internal addresses

A registry on this server or a link-local network is refused unless `DOCKMIN_PERMITTED_INTERNAL_NETWORKS` permits it. The refused classes, the checks at save and at connect, the token service and Amazon ECR: [Address policy](Reference-Security#address-policy).

| Item | Behaviour |
|---|---|
| At save | The refusal is on the address field |
| Connection test | Fails at the TCP connection stage with the refusal text. A refused token service realm fails the Authentication stage, and no credentials are sent |
| Update checks | The reference is `Unknown` with reason `address_refused` ([Images](Usage-Images#image-list)) |

## Authentication

| Setting | Behaviour |
|---|---|
| Off (anonymous) | No user name and no secret are stored. Allowed for every provider except Amazon ECR |
| On | User name and secret are stored. The connection test sends them |
| Turned off on an edit | The stored user name and secret are deleted |
| Turned on on an edit | The user name and the secret are required |

An anonymous set records that pulls from the address need no login. The registry decides per repository, when the image is pulled, whether anonymous access is allowed. The connection test does not check it.

## Anonymous entries

An entry with authentication off is required only for a registry on a private network. Unbound images are checked and updated anonymously at the registry their reference names, with or without an entry, when the registry and its token service resolve to globally routable addresses.

| Where an entry with authentication off counts | Effect |
|---|---|
| Update checks and automatic updates | A registry whose address or token service is not globally routable is checked only when an entry for its address is granted to the environment. Without one the check reports `private_address`. With one, the [address policy](Reference-Security#address-policy) applies |
| Adoption review | The review checks unbound images at the address ([Adopt everything](Usage-Environments-Adopt-Everything)) |
| Pull picker and pull with no choice | An entry that reads as anonymous is handled as in the tables below |

| Item | Behaviour |
|---|---|
| Binding | An entry is never recorded as a binding. A pull with `Anonymous` writes no binding |
| Entry deleted | No effect on images at a public registry. Checks and updates of unbound images at a private-network registry report `private_address` |
| Standard user | Needs no grant on the entry |
| Stored | No user name and no secret |

An entry reads as anonymous when authentication is off, certificate verification is on and no CA bundle is stored. The provider does not matter.

| Entry | Adoption review | Pull picker | Pull with no choice made |
|---|---|---|---|
| Reads as anonymous | Enables the one anonymous candidate. It is not counted as a second match | Not listed beside `Anonymous (no credentials)`, unless an existing binding names it. That binding keeps it listed and preselected | Anonymous, unless another set fits ([Which set a pull uses](Usage-Images-Credential-Bindings#which-set-a-pull-uses)) |
| Authentication off with a CA bundle or with verification off | Tried as itself | Listed, with `no authentication` | Tried as itself, as any set at the address |

| Instance with | Pull with no explicit choice |
|---|---|
| An entry that reads as anonymous beside one credential set at the address | Uses that set and binds it |
| An entry that reads as anonymous, no set with authentication on | Pulls anonymously and writes no binding |

`Bind unbound images` does not count an entry that reads as anonymous as a credential set. A reference at an address where no other set is granted is not checked and reads `No credential set at this address; updates use anonymous access.` An entry with authentication off and a CA bundle or verification off is a credential set there.

## Entries a new instance starts with

A new instance holds two entries with authentication off.

| Name | Provider | Address |
|---|---|---|
| `Docker Hub (anonymous)` | Docker Hub | `docker.io` |
| `GitHub Container Registry (anonymous)` | GitHub Container Registry | `ghcr.io` |

| Item | Behaviour |
|---|---|
| When they exist | Added once, when the database holds no user and no registry set. A database that holds a user or a registry set when it is upgraded gets neither |
| Removal | Delete them as any set ([Deleting](#deleting)). A removed entry is not created again, not at a restart and not by a restore. A restore returns the database as it was |
| Mark | `Added with this instance` on the list and as `Origin` on the set's page |
| Mark cleared | When an edit turns authentication on or changes the provider or the address. A name or TLS edit keeps it |
| Name, TLS settings | Editable |
| Grant | Each environment created afterwards, the local socket environment of first-run setup included, is granted every entry that still has the mark and authentication off. Environments that exist already are not granted the entries |
| Withdraw a grant | Per environment, as for any set ([Remove a grant](Administration-Registries-Access#remove-a-grant)) |
| Contacted | Never at start, at setup, when an environment is created or when a page loads. Only by an administrator's pull, an administrator-run check, and the update checks that already contact configured registries ([Registry connections](#registry-connections)) |
| Docker Hub limits | Unauthenticated manifest `HEAD` requests do not count against Docker Hub's pull limit. A refusal that reads `rate_limited` is not retried |

## Secret handling

| Item | Behaviour |
|---|---|
| Secret | Stored encrypted. Never returned to the browser. The secret input is never given a value. The set's page shows `Stored. It is never shown.` |
| Derived registry token | Stored encrypted. Never shown ([Amazon ECR tokens](Administration-Registries-Providers#amazon-ecr-tokens)) |
| CA bundle | Stored as PEM certificates. Never shown. The page shows subject, issuer, expiry and SHA-256 fingerprint of each certificate |
| User name | Shown to administrators on the set's page |
| After a refused submission | The form is rendered again without the secret and without the certificates. Enter them again |
| Log lines, error messages | Never contain the secret, the registry token or certificate text |

A secret that cannot be decrypted with the current encryption key blocks the connection test and pulls until an administrator enters it again. Messages: [Troubleshooting](Troubleshooting-Images-and-Registries#registry-connection-test).

## Editing

1. Open the set's page and choose `Edit`.
2. Change the fields. A blank secret keeps the stored one, except where the table below requires it.
3. Choose `Save changes`.

Result: the set's page opens with `Changes saved.` When nothing changed, nothing is written and no activity entry is recorded. The page still reads `Changes saved.`

A form that lists bound images states how many are bound and that they will move.

The secret must be entered again when an edit changes any of these:

| Change | Secret |
|---|---|
| Provider | Required |
| Registry address | Required |
| Amazon ECR region | Required |
| GitLab instance URL | Required |
| CA bundle: added, replaced or removed | Required |
| Certificate verification: on or off | Required |
| No secret stored (authentication was off) and authentication turned on | Required |
| Name, user name, authentication kept on, other provider settings | Kept when blank |

| Edit that changes the registry address | Effect |
|---|---|
| Images bound to the set | Each becomes `credential_missing`, `Registry address changed`, and keeps the name of the set. Checks and automatic updates of those images use anonymous access until each is pulled again with a set for the new address ([Deleted or re-addressed sets](Usage-Images-Credential-Bindings#deleted-or-re-addressed-sets)) |
| Default for the address | The set's default flag is cleared |
| Form | A notice states how many images are bound and that they will move |
| A change of provider that changes the address | The same |

Any saved change to a derived set deletes the cached registry token. A name already used by another set, ignoring case, is refused.

## Connection test

`Test connection` on a set's page runs a staged test of the saved set. Rules, stages and the authentication stage: [Connection test](Administration-Registries-Connection-Test).

1. Open the set's page and find the `Connection` section.
2. Choose `Test connection`.
3. Read the result: a `Passed` or `Failed` badge with a message, the time taken, and a table of stages with `Stage`, `Outcome`, `Time` and `Detail`.

Result when it worked: `The registry is reachable and accepted the credentials.` For an anonymous set: `The registry is reachable.` followed by the Authentication detail. When it failed, the stage that failed names the cause. Check that stage first ([Registry connection test](Troubleshooting-Images-and-Registries#registry-connection-test)).

- The test runs from the dockmin server. It does not show what a Docker host can reach.
- Saving never runs a test and does not require one to pass.
- A secret is never sent to an address that was not saved, to a plain-HTTP address, or without a verified certificate.
- The result is shown on the page and not stored. The page reads `Not tested since saved.` until a test runs. An activity entry records the outcome.

## Default for an address

| Item | Value |
|---|---|
| Scope | One set per canonical registry address |
| Set | `Make the default` on the set's page. Any other default at the same address is cleared first |
| Clear | `Clear the default` |
| Shown | `Default` badge on the list. `Default for this address` on the set's page. `Default for this registry.` beside the set in the picker and on the push and recreate forms |
| Effect | Preselects the set in the picker, and on the push and recreate forms, for an image reference at the address that has no binding |
| Not used for | Deciding a pull. A bound image uses its bound set, and automatic updates use the bound set, or anonymous access when the image has none |
| Notices | `Marked as the default for its registry address.`, `No longer the default for its registry address.` |
| Unchanged | Nothing is written and no activity entry is recorded |
| Address edited | The flag is cleared |
| Set deleted | The flag goes with it |

## Duplicates

Two sets are duplicates when they have the same canonical address and the same login: both anonymous, or both authenticated with the same user name (compared ignoring case).

| Item | Behaviour |
|---|---|
| Effect | A notice on each set's page names the other sets, up to 50. Nothing is refused |
| Both sets | Kept. Each image is bound to the set that pulled it |
| Names | Still unique, ignoring case |

## Deleting

1. Open the set's page and choose `Delete`. The confirmation page changes nothing.
2. Read what the page lists.
3. Choose `Delete registry`, or `Cancel`.

Result: the page `Registry deleted` states that the credential set and its grants were deleted, that pulled images and running containers were not touched and that activity history is kept. It also states how many images read `Credential set deleted`.

| The confirmation lists |
|---|
| Name, provider and address |
| Environments the set is granted to, with the total |
| Users and teams whose grants end |
| Images bound to the set: the total, and the environment and reference of each. When the list is cut, the count per environment follows |

| Outcome | Behaviour |
|---|---|
| Deleted | The set, its environment grants and its user and team grants |
| Images bound to the set | Not deleted. Each binding becomes `credential_missing`, `Bound set deleted`, and keeps the name of the deleted set. One activity row is written for each |
| Checks and automatic updates for those images | Use anonymous access until each image is pulled again with another set ([Deleted or re-addressed sets](Usage-Images-Credential-Bindings#deleted-or-re-addressed-sets)) |
| Pulled images, running containers | Not touched |
| Activity history | Kept |
| Identifier | Never reissued |

The confirmation carries the set's name and the number of bound images. The delete applies only while both are unchanged. When it is refused, the confirmation is shown again with the current values and nothing is deleted.

![Delete registry confirmation with the bound images](images/Administration-Registries-2.webp)

## Registry connections

The dockmin server connects to registries directly, over HTTPS. It makes these connections when an administrator runs a connection test, when a token for an Amazon ECR set is needed, when an [image update check](Usage-Images#image-list) runs, when an administrator runs a bind-unbound-images review or an [adoption review](Usage-Environments-Adopt-Everything), and when an administrator checks for a dockmin update ([Instance](Administration-Instance)).

| Purpose | Destination | Port |
|---|---|---|
| Connection test | The set's registry address | The address's port; 443 when none |
| Connection test | The `https` token service named in the registry's `WWW-Authenticate` challenge. May be another host | The URL's port; 443 when none |
| ECR token exchange | `api.ecr.<region>.amazonaws.com` (`api.ecr.<region>.amazonaws.com.cn` in `cn-` regions) | 443 |
| Update check: manifest `HEAD` | The registry address of the bound set or, for an image with no binding or a `credential_missing` binding, of the image reference. `docker.io` is contacted at `registry-1.docker.io` | The address's port; 443 when none |
| Update check: token | The `https` token service named in the registry's challenge. May be another host | The URL's port; 443 when none |
| dockmin update check | The registry of dockmin's own image reference: manifest `HEAD` and tag list `GET` | The address's port; 443 when none |

| Requirement | Detail |
|---|---|
| Direct egress | Allow outbound TCP from the dockmin server to the destinations above. A proxy is not used |
| Egress policy | Compose provides none. The default bridge network allows all outbound traffic. Restrict it at the host's firewall |
| Internal addresses | Refused unless permitted ([Address policy](Reference-Security#address-policy)) |
| Update check requests | On a user's request and on each run of a `container-updater` automation ([Detection](Operations-Automation-Container-Updater#detection)). A manifest `HEAD`, and a `GET` to the token service when asked for a token. No image data is fetched |
| Idle | Nothing is sent when no check is requested and no automation runs |
| Registry entry for an update check | An image with no binding needs no entry when the registry and its token service resolve to globally routable addresses. Otherwise an entry granted to the environment at the registry address is required ([Anonymous entries](#anonymous-entries)) |
| Bind unbound images, adoption reviews | On an administrator's request only. `HEAD` requests, one for each granted credential set, and an anonymous `HEAD` only when no set matched |
| Pulls and pushes | The Docker host connects to the registry, not dockmin. The host needs outbound access to the registry. dockmin sends the credential set's login to the host with the request |
| Proxy variables | `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, `NO_PROXY` and their lower-case forms are not read |
| Operating system roots | The image dockmin runs from must contain root certificates ([TLS](Administration-Registries-Providers#tls-and-ca-bundle)) |
| `SSL_CERT_FILE`, `SSL_CERT_DIR` | Not read |
| Private CAs | GitLab and custom sets take a CA bundle per set. For every other provider, and for a TLS-intercepting gateway, add the CA to the image's operating system root store |
| DNS | The resolver configured in the dockmin container |
| Clock | The ECR exchange fails when the server's clock differs from AWS's by more than five minutes |

The test runs from the dockmin server and does not show what a Docker host can reach. Symptoms and causes: [Registry connection test](Troubleshooting-Images-and-Registries#registry-connection-test).

## Subpages

| Page | Content |
|---|---|
| [Providers](Administration-Registries-Providers) | Settings and rules of each provider, TLS and CA bundle, Amazon ECR tokens |
| [Access](Administration-Registries-Access) | Environment, user and team grants, and the credential picker |
| [Connection test](Administration-Registries-Connection-Test) | Rules, stages and authentication stage of the connection test |

## See also

- [Image credential bindings](Usage-Images-Credential-Bindings)
- [Images](Usage-Images)
- [Encryption](Administration-Encryption)
- [Address policy](Reference-Security#address-policy)
- [Registry events](Reference-Activity-Events-Administration#registries)
- [Registry and image troubleshooting](Troubleshooting-Images-and-Registries)
