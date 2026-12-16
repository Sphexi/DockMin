An environment is one Docker host managed by dockmin. Every managed object belongs to exactly one environment.

Administrators add, edit, test and delete environments and manage groups, tags and access. Standard users see the environments they are granted, in a reduced view. The sidebar group `Environments` holds `All environments` and, for administrators, `Groups` and `Tags`.

## Connection fields

| Kind | Transport | Form fields | Stored endpoint |
|---|---|---|---|
| Local Docker socket | Unix domain socket | `Socket path` | `unix:///var/run/docker.sock` |
| Remote host over TLS | TCP with mutual TLS | `Host`, `Port`, `CA certificate`, `Client certificate`, `Client key` | `tcp://host:port` |

- Plain TCP is refused. There is no kind without TLS.
- Remote TLS verifies the daemon's certificate against the supplied CA only. System roots are not trusted. TLS 1.2 is the minimum version.
- One environment exists per endpoint. A second environment with the same endpoint is refused.
- A name is unique, ignoring case.
- A local socket environment shows the badge `Local socket · this host`. A remote environment shows the badge `TLS` and `host:port`.
- `Group` and `Tags` appear on the edit form only.
- Steps: [Local socket](Usage-Environments-Local-Socket), [Remote TLS](Usage-Environments-Remote-TLS). Refusal messages: [Troubleshooting](Troubleshooting-Environments).

### Name

| Rule | Value |
|---|---|
| Length | 1 to 64 characters after trimming |
| Characters | Printable. Control, format and line-separator characters are refused |
| Uniqueness | Case-insensitive |

### Local socket path

| Rule | Value |
|---|---|
| Default | The standard Docker socket path ([Local socket](Usage-Environments-Local-Socket)) |
| Form | Absolute path of at most 256 characters |
| Refused | `..` segments, `?`, `#`, control or invisible characters |
| Socket limit | At most 107 UTF-8 bytes |

### Remote port

| Rule | Value |
|---|---|
| Default | `2376`, used when the field is empty |
| Range | 1 to 65535, ASCII digits only |

### Host field

The host is a name or an IP address with no scheme and no port. IPv6 is stored bracketed in the endpoint (`tcp://[2001:db8::1]:2376`). Host names are at most 253 characters. Each label is 1 to 63 characters from `a-z`, `0-9`, `_` and `-`, and does not begin or end with `-`.

| Input | Result |
|---|---|
| `Docker-Host.Example.COM` | Accepted as `docker-host.example.com` |
| `bücher.example` | Accepted as `xn--bcher-kva.example` (IDNA-encoded) |
| `192.0.2.10` | Accepted |
| `2001:db8::1`, `[2001:db8::1]` | Accepted as `2001:db8::1` |
| `tcp://host`, `https://host` | Refused: scheme |
| `unix:///path` | Refused: use the local socket kind |
| `host:2376` | Refused: enter the port in the port field |
| `127.1`, `0x7f.1`, `2130706433`, `0177.0.0.1`, `host.123` | Refused: numeric forms other than dotted-quad IPv4 |
| `faß.de` | Refused: characters that name lookup would rewrite. Enter the ASCII or `xn--` form |
| `fe80::1%eth0` | Refused: `%` |
| `host/path`, `user@host`, `back\slash` | Refused: slash, at sign, backslash |
| Whitespace, control or invisible characters | Refused |
| `[host]` | Refused: brackets are valid only around IPv6 |
| `localhost`, `127.0.0.1`, `169.254.169.254`, `[::1]` | Refused unless `DOCKMIN_PERMITTED_INTERNAL_NETWORKS` permits it |

#### Internal addresses

A remote host on this server or a link-local network is refused unless `DOCKMIN_PERMITTED_INTERNAL_NETWORKS` permits it. The local socket kind is not affected. The refusal is on the `Host` field. The checks at save, at connect, for Compose and for the event stream: [Address policy](Reference-Security#address-policy).

### Endpoint preview

The form shows the canonical endpoint the fields resolve to before anything is saved. A preview opens no connection and writes nothing.

| Item | Detail |
|---|---|
| Shows | `Will connect to`, the connection badge, the socket path or host and port, the endpoint, and a note |
| Note for a socket | `This is the Docker daemon of the host this product runs on.` |
| Note for a remote host | `Connects over mutual TLS to <host> on port <port>.` |
| Update | Changing the kind, socket path, host or port updates the preview. `Preview endpoint` does the same |
| Save check | The save is refused unless the previewed endpoint equals the endpoint of the submitted fields |
| On edit, endpoint changed | `This changes where the environment connects. The connection is tested again when you save.` |
| On edit, remote to local | `Saving deletes the stored TLS certificates and key. A local socket needs none.` |

## Connection test

| Kind | Stages, in order |
|---|---|
| Local socket | Socket, Docker Engine |
| Remote | DNS lookup, TCP connection, TLS handshake, Server certificate, Docker Engine |

A stage ends as `Passed`, `Failed`, `Skipped` or `Not run`. The first failure stops the test and later stages are `Not run`. The DNS stage is `Skipped` when the host is an IP address.

The report is headed `Connection test`. It holds the status badge, a message `Finished in N ms.` with `Engine <version>, API <version>.` when read, and a table with the columns `Stage`, `Outcome`, `Time` and `Detail`. A reachable host reads `Connected to Docker Engine <version> (API <version>).` An unreachable host reads the message of the failed stage.

A TLS handshake that completes with an unverifiable server certificate reports `Passed` for the TLS handshake and `Failed` for the server certificate.

The two Docker Engine failures about API versions set the status `version_unsupported`. Every other failure sets `unreachable`. Messages, causes and fixes: [Troubleshooting](Troubleshooting-Environments).

### Time limits

| Stage | Limit |
|---|---|
| DNS lookup | 5 s |
| TCP connection | 5 s per address; up to 3 resolved addresses are tried |
| Socket | 5 s |
| TLS handshake | 10 s, including the wait for the first reply to a ping request |
| Docker Engine | 10 s |
| Whole test | 30 s |

### When the test runs

| Event | Test runs | On failure |
|---|---|---|
| Create | Always | Save refused, unless `Save even though the connection failed` is ticked. The environment is then saved as unreachable with the failed stage |
| Edit changing kind, endpoint or TLS material | Yes | Same as create |
| Edit changing only name, group or tags | No | Not applicable |
| `Test connection` on the environment page | Yes, administrators | Status recorded with the failed stage |
| Snapshot refresh | Every refresh checks the status | Status recorded ([Snapshot cache](Usage-Environments-Status#snapshot-cache)) |

An on-demand result is recorded only if the connection was not changed while the test ran. An edit is refused if someone else changed the connection while the form was open.

## Registry entries on a new environment

A new environment is granted every registry entry that carries the `Added with this instance` mark and has authentication off ([Entries a new instance starts with](Administration-Registries#entries-a-new-instance-starts-with)).

| Item | Behaviour |
|---|---|
| When | In the transaction that creates the environment: a local socket environment, a remote TLS environment and the environment of the first-run panel |
| Entries | `Docker Hub (anonymous)` and `GitHub Container Registry (anonymous)` on a new instance, until they are deleted or edited to use authentication |
| Effect | The entries are listed as granted to the environment. They are not required for public registries |
| Private network | A registry on a private network is checked only when an entry for its address is granted to the environment ([Registry request](Usage-Images-Update-Checks#registry-request)) |
| Existing environments | Not granted. Grant an entry as any set ([Grant a set to an environment](Administration-Registries-Access#grant-a-set-to-an-environment)) |
| Withdraw | Per environment ([Remove a grant](Administration-Registries-Access#remove-a-grant)) |
| Contacted | Creating the environment contacts no registry |

## Environment list

The list shows the environments the viewer may see, ordered by name. It reads stored results and never contacts a host.

| Item | Administrators | Standard users |
|---|---|---|
| Columns | Select, Environment, Status, Group, Tags, Containers, Images, Volumes, Networks, Stacks, Last contact | Environment, Status, Group, Tags, Last contact |

| Filter | Rule |
|---|---|
| Name contains | At most 64 characters. Case-insensitive substring |
| Group | A group, or `none` for ungrouped |
| Status | `unknown`, `reachable`, `unreachable` or `version_unsupported` |
| Tags | At most 10. An environment must carry every selected tag |

- `Apply filters` applies the filters and `Reset` clears them. The `Tags` disclosure appears when any tag exists.
- A standard user's group and tag filter lists offer only groups and tags that apply to environments they can see.
- `Delete selected environments` below the table opens the confirmation for the ticked rows ([Deleting an environment](#deleting-an-environment)). Administrators only.
- Shift-click on a Select box ticks or clears every box between it and the last box clicked. The list has no sortable columns.
- Counts, the `Stale` badge and status labels: [Status](Usage-Environments-Status).
- While no environment exists, an administrator sees the first-run panel: [First-run panel](Usage-Environments-Local-Socket#first-run-panel).

## Groups

| Rule | Value |
|---|---|
| Name | 1 to 64 printable characters. Unique, ignoring case |
| Description | Optional. At most 256 printable characters |
| Membership | An environment is in at most one group |
| Management | Administrators only |

- The list shows `Group`, `Description`, `Environments` and `Created`. `New group` opens the form `Group name` and `Description`.
- A group grant gives access to every environment in the group, including environments added later.
- Environments are added from the group page (`Add environments`: search by name, at most 50 chosen at once, `Add to group`) or from the environment's edit form. Each addition is its own recorded operation. A group page lists its environments with status and tags.
- Adding an environment that is in another group moves it. The checkbox label names the current group: `<name> (now in <group>)`.
- The result reads `Moved N environments into the group.` and, when some failed, `N environments could not be moved. Reload the page and try again.`
- `Save group` in the `Details` section renames the group or changes its description. The result reads `Group saved.`
- The group page carries an `Access` disclosure with the same grant controls as an environment ([Access](#access)).

### Delete a group

1. Open `Delete` on the group page.
2. Read the confirmation. It lists the environments that become ungrouped (up to 50 names, with the total), the users and teams whose grants end, and the number of standard users who lose access to an environment through the group.
3. Confirm. The result reads `Group deleted.`

Deleting a group ungroups its environments. It does not delete them. A group renamed since the review is not deleted: `Changed since it was reviewed; nothing was deleted.`

## Tags

| Rule | Value |
|---|---|
| Name | 1 to 64 characters from letters, digits, spaces, `.`, `_`, `-`. Unique, ignoring case |
| Per environment | At most 20 |
| Access | None. A tag grants nothing and restricts nothing |
| Management | Administrators create, delete and assign tags. Tags are not renamed |

- The tags page holds the form `Create a tag` and the table `Tag`, `Environments`, `Created` with a `Delete` button. Creating answers `Created the tag <name>.`
- Tags are assigned on the environment's edit form.
- Deleting a tag removes it from the environments that carry it. The environments are unchanged. The confirmation lists up to 50 environments with the total.

## Access

Administrators see and manage every environment and need no grant. A standard user sees an environment through at least one grant:

| Grant | Reaches |
|---|---|
| User grant on the environment | That environment |
| Team grant on the environment | That environment, for members of the team |
| User grant on a group | Every environment in the group |
| Team grant on a group | Every environment in the group, for members of the team |

- Grants are added by exact username or team name in the `Access` disclosure: `Grant to` `A user` or `A team`, the field `Username or team name`, and `Grant access`. Administrators and disabled users cannot be named.
- Removing one grant (`Remove <name>`, confirmed with `Remove this access?`) leaves access held through another grant.
- An environment the user cannot see is reported as not found, the same as a missing one. A visible environment's administrator-only actions are refused.
- The environment page lists direct grants and the grants inherited through the group in an `Access` disclosure, closed on load. It opens after a grant or revoke and when the grant field has an error. A group page has the same disclosure.
- Moving an environment into or out of a group changes who reaches it.
- The roles and the authorisation model: [Usage-Access-Control](Usage-Access-Control#authorisation-model).
- Grant refusal messages: [Troubleshooting](Troubleshooting-Environments).

### What a standard user sees

| Shown | Not shown |
|---|---|
| Name, status, Engine and API version, type, Swarm state | Endpoint, host, port, socket path |
| Group name, tags | Failed stage, status message |
| `Local socket · this host` badge | Client certificate details |
| Last check, last contact | Object counts and the snapshot |
| Compose CLI version | Date added |

The cards, the stack grid and the container table of a standard user are limited to the stacks and containers that user may see. The `Automation` card counts the user's own automations and shows no `last backup` ([Environment page](Usage-Environments-Status#environment-page)).

### Local socket environment

The Access section of the local socket environment carries a notice, and the grant form repeats it: `This environment is the Docker host this product runs on. Standard users granted it can see its objects but cannot change anything on it; only administrators can.` The grant field reads `This grants read access to the objects on the Docker host this product runs on.`

Access to the environment is access to the Docker host dockmin runs on. The reach of administrators and standard users: [Local socket read ceiling](Usage-Access-Control#local-socket-read-ceiling).

## Deleting an environment

Open `Delete` on the environment page (header, beside `Edit` and `Back to environments`), or `Delete selected environments` on the list (up to 50 environments). The confirmation changes nothing. Its button reads `Delete N environment(s)`. `Cancel` returns to the list.

| The confirmation lists |
|---|
| Name, kind and endpoint of each environment |
| Direct grants, and grants inherited through the group |
| Number of standard users who lose access |
| Records deleted with it: `TLS material`, `Tag links`, `Access grants`, `Resource controls` (total, and `Resource controls: <type>` for each type), `Registry access links`, `Image bindings`, `Stack records`, `Automation rules`, `Scheduled jobs`, `Job runs`, `Snapshot` |
| Totals across all selected environments when more than one is selected |

| Outcome | Behaviour |
|---|---|
| Host | Nothing on the host is changed. Containers keep running and are no longer managed |
| Activity history | Kept. Entries stay in the log, detached from the environment |
| Administrators | Lose access to it too |
| Identifiers | An environment's id is never reissued |
| Dismissals | The dismissals of its projects and namespaces are deleted. The sidebar forgets it if it was the remembered environment |
| Stack files | The working copies of the environment's stack files are removed from the data directory |
| Automation | The environment's rules, their jobs and the jobs' runs are deleted. The activity events they wrote stay and keep `rule_id` and `rule_name` in their detail |
| Automation running | The environment is not deleted while a run of one of its jobs is in progress. The result reports `Failed` |
| Deletion running | A second deletion of the same environment is refused: `It is already being deleted.` |

- The confirmation carries each environment's id and name. An environment whose name differs at deletion is left alone and reported `Changed`. An environment that no longer exists is reported `Not found`.
- Each environment is deleted in its own recorded operation. A batch is not atomic.
- Selecting none, or more than 50, is refused.
- The result page, titled `Deletion result`, reports `Deleted`, `Not found`, `Changed` or `Failed` for each environment.
- Messages: [Troubleshooting](Troubleshooting-Environments).

### Long activity history

When a selected environment has more than 2,000 activity entries, the selection is deleted by a background job and the page `Deleting environments` opens.

| Item | Behaviour |
|---|---|
| Order | The entries are detached 2,000 at a time, then the environment is deleted. Other changes are saved in between |
| Progress | Detached entries of about how many. The page updates itself and opens the result. Without script it reloads every 5 s and links the result |
| Leaving the page | The job goes on. Only the administrator who started it can open the page. It cannot be cancelled |
| Checks | The name, the account's rights and running automations are checked before the first entry and again at the deletion |
| Automations | They keep running until the deletion |
| Refused at the deletion | The environment stays. The message ends `N activity entries are already detached from it. Delete it again to finish.` |
| dockmin stops meanwhile | The environment stays, with part of its entries detached. Delete it again |

- Detached entries stay on the Activity page and in exports. They no longer match the environment filter.
- While an environment stays with detached entries, `container-health-checker` does not count the detached restarts towards a restart budget.

## Related settings

| Setting | Effect here |
|---|---|
| `DOCKMIN_SNAPSHOT_INTERVAL_SECONDS` | Interval of the status and count refresh. Sets the `Stale` threshold ([Snapshot cache](Usage-Environments-Status#snapshot-cache)) |
| `DOCKMIN_PERMITTED_INTERNAL_NETWORKS` | Internal addresses a remote environment may use ([Internal addresses](#internal-addresses)) |
| `DOCKER_GID` | Group that lets the Compose deployment open the local socket ([Local socket](Usage-Environments-Local-Socket)) |

All settings: [Configuration](Reference-Configuration).

## Subpages

| Page | Content |
|---|---|
| [Local socket](Usage-Environments-Local-Socket) | Add the host dockmin runs on. First-run panel |
| [Remote TLS](Usage-Environments-Remote-TLS) | Generate TLS material, configure and verify the daemon, add a remote host, replace material |
| [Status](Usage-Environments-Status) | Status values, supported Engine API versions, Swarm type, snapshot counts, the environment page |
| [Adopt everything](Usage-Environments-Adopt-Everything) | Adopt every unmanaged project, bind every unbound image and assign access in one reviewed confirmation |

## See also

- [Usage-Networks](Usage-Networks)
- [Usage-Access-Control](Usage-Access-Control)
- [Troubleshooting-Environments](Troubleshooting-Environments)
- [Administration-Registries](Administration-Registries)
- [Reference-Security](Reference-Security)
