Roles, ownership and access rules for every object dockmin manages. Other pages link here instead of repeating them.

## Roles

| Role | Reach |
|---|---|
| Administrator | Every environment and every object. Manages users, teams, groups, tags and every page of the `Administration` group. Restores backups. Manages the automation of every owner |
| Standard user | Only what grants give: the environments they hold a grant on and, in them, the objects their access allows. Manages their own API tokens and, in environments where they may create, their own automation rules |

- The first administrator is created on the setup page ([Start dockmin](Getting-Started-Quick-Start#start-dockmin)). The last enabled administrator cannot be demoted, disabled or deleted ([Users](Usage-Teams-and-Users#users)).
- A team leader is a standard user marked as leader of a team. A leader manages the membership of that team only. Administrators manage every team ([Teams](Usage-Teams-and-Users#teams)).
- A role change applies to the next request, including requests made with an existing API token.
- An account created at access platform sign-in is a standard user with no access until an administrator grants it ([Just-in-time accounts](Usage-Teams-and-Users-Access-Platform#just-in-time-accounts)).

## Authorisation model

Four checks apply in this order. A hidden object is reported as not found. An action the caller may not take on an object they can see, and an administrator-only page, are refused.

| Order | Check | Rule |
|---|---|---|
| 1 | Environment gate | A standard user needs a grant on the environment: a user or team grant on it, or on the group it is in ([Access](Usage-Environments#access)). Without one every page of the environment is not found |
| 2 | Resource control | The object's own control decides, otherwise its stack's control, otherwise the default for objects no control covers ([Visibility](Usage-Containers#visibility)) |
| 3 | Access level | `read` lets the caller see and inspect. `write` lets the caller change. A change needs `write` |
| 4 | Role | Some actions need the administrator role whatever the grants ([What a standard user cannot do](#what-a-standard-user-cannot-do)) |

| Concept | Fact |
|---|---|
| Controlled objects | Containers, Swarm services, configs, secrets, networks, volumes and stacks. A control holds a visibility, an access level, an owner, and user and team grants ([Access panel](#access-panel)) |
| Visibility | `restricted` (specific users and teams), `public` (everyone who can sign in) or `administrators_only` |
| Access level | One level for the whole control, `read` or `write`. Every holder of access through it has that level |
| Inheritance | A container, Swarm service, config, secret, network or volume with no control of its own takes the control of the stack named by its `com.docker.compose.project` or `com.docker.stack.namespace` label. A task container takes its service's control first ([Visibility](Usage-Containers#visibility)) |
| Reserved labels | `com.docker.compose.project`, `com.docker.stack.namespace` and `com.docker.swarm.service.id` are refused on every submission that supplies labels for a new object, so a caller cannot place an object under a stack or a service |
| Objects no control covers | Visible to administrators only. No page changes this default |
| Teams | A grant to a team reaches every member. Leaving a team removes the access held through it |
| Create | A standard user needs a grant on the environment to create objects. In a local socket environment they cannot create ([Local socket read ceiling](#local-socket-read-ceiling)) |
| Where it is enforced | Where data is fetched. Lists omit what the caller may not see, counts cover only what the caller may see, and a template never receives a hidden object |
| Hidden and missing | A hidden object and a missing one are answered identically |
| Effective access | Administrators read the reasons behind a decision on the effective-access page of a host's container list ([Containers](Usage-Containers)). The page asks for a username and lists the account's level and reasons for every container of the host |
| Recorded | Every change of a control, grant or role is an activity event ([Users and access](Reference-Activity-Events-Usage#users-and-access)) |

| Reason on the effective-access page | Meaning |
|---|---|
| `administrator` | The caller is an administrator |
| `owner` | The caller owns the control |
| `user_grant`, `team_grant` | A grant to the caller or to one of the caller's teams. The page names the teams |
| `public` | The control's visibility is public |
| `administrators_only` | The control hides the object from non-administrators. It overrides every grant and the owner |
| `not_granted` | A control exists and gives the caller nothing |
| `uncontrolled_default` | No control covers the object and the default gives access |
| `uncontrolled_denied` | No control covers the object and the default gives none |
| `no_environment_access` | The environment gate refused |
| `service_read_only` | The access was capped at read because it was inherited from the service of a task container. The page reads `Inherited from the service {name}.`, with the service id when the service is not visible to the page |
| `local_socket_read_only` | The access was capped at read ([Local socket read ceiling](#local-socket-read-ceiling)) |

## Access panel

The panel is the `Access` tab of a controlled object: container, Compose stack, Swarm stack, Swarm service, config, secret, network and volume. Administrators only. A standard user who can see the object is refused; one who cannot sees it as not found.

### Set ownership and access on an object

1. Open the object's page and choose the `Access` tab. The heading is `Ownership and access`.
2. Read the facts: `Object`, `Control` (`Uncontrolled`, `Administrators only`, `Public` or `Restricted`) and, for a controlled object, `Access level`, `Owner`, `Users`, `Teams` and `Changed`. A stack control also shows `Covers N objects`, the members recorded at the last refresh of the stack, for reference only.
3. Open `Change ownership and access`.
4. Choose who can reach the object, set the access level, name the owner, and keep or add users and teams ([Panel fields](#panel-fields)).
5. Choose `Create control` for an uncontrolled object or `Save control` for a controlled one.
6. Success: the tab reloads with `Access control saved.` and the new facts. Failure: the form reloads with the message beside the field, or with the current control ([Stale form](#stale-form)).

![Access tab of an uncontrolled volume with Change ownership and access open](images/Usage-Access-Control-1.webp)

The facts are expanded on load. `Change ownership and access` is collapsed, and opens again after a rejected save. `Remove the control` is collapsed.

### Remove a control

1. Choose `Remove control` under `Remove the control`.
2. The confirmation `Remove this control?` names the object and its type: `Every grant is dropped and the default for uncontrolled objects applies to the object this control covers.`
3. Confirm. The tab reloads with `Access control removed.` The object returns to the default for uncontrolled objects: visible to administrators only.

## Access panel rules

### Panel fields

| Field | Accepted values | Default | Effect |
|---|---|---|---|
| `Who can reach this object` | `Specific users and teams` (`restricted`), `Everyone who can sign in` (`public`) or `Administrators only` (`administrators_only`). Anything else: `Choose who can reach this object.` | The current visibility | Sets visibility. With `public` or `administrators_only`, kept boxes and added names are dropped from the saved control |
| `Access level` | `read` or `write`. Anything else: `Choose read or write.` | The current level | Every holder of access has this level |
| `Owner` | A username. Empty means no owner | The current owner's name | Names the owner. An unknown name: `No user is named “x”. Check the spelling.` |
| `Users with access` | One checked box per user who holds a grant | All checked | Unticking a box removes the grant on save |
| `Add users` | Usernames separated by commas or new lines | Empty | Adds grants |
| `Teams with access` | One checked box per team that holds a grant | All checked | Unticking a box removes the grant on save |
| `Add teams` | Team names, one per line. Commas are not separators, because a team name may contain one | Empty | Adds grants |

Every field is set by administrators only.

| Rule | Value |
|---|---|
| Names per field | At most 50 in `Add users` and in `Add teams`: `Name at most 50 in one field.` |
| Grants per control | At most 500 users and 500 teams: `At most 500 users and 500 teams.` |
| Name length | At most 128 characters |
| Matching | Names are stripped, empty ones dropped, and repeats kept once. Matching ignores ASCII case |
| Unknown name | Refused beside the field that held it: `No users are named “x”, “y”. Check the spelling.` for several; the same for teams. Up to 5 names are quoted, then `and N more` |
| Owner name unchanged | The owner stays the account the page showed, whatever it is called now. Renaming accounts after the page loaded does not move ownership |
| Owner name edited | The typed name is looked up as for any other name |
| Owner account deleted before the save | Refused beside `Owner`: `That account no longer exists.` |
| A user or team deleted before the save | Refused: `A user or team no longer exists.` |
| Shown names | Only the users and teams the control grants, and its owner. The page never lists every account |
| A grant whose account is gone | Shown as `User N (no longer exists)` or `Team N (no longer exists)`, and keeps its box |
| Stack names | A stack control is keyed by an ASCII name: `A stack name uses ASCII characters only.` |
| Typed text after a refusal | A rejected save shows the form again with what was typed. A stale form shows the saved control and drops the typed names |

### Stale form

The save form and the confirmation to remove a control carry the state of the control as the page showed it: visibility, access level, owner, and the user and team grants. The state is empty when the object has no control.

- A control changed since the page loaded: nothing is changed. The message is `The access settings changed since this page was loaded. Review them and save again.` The page then shows the current control.
- The check runs before any typed name is looked up. An owner other than the one the page showed gets the same refusal.
- The refusal is recorded as a failure with reason `changed_since_review`.

## Bulk ownership in onboarding

`Adopt everything on this host` gives the ticked stacks and objects one owner and one team grant in a single confirmation ([Ownership](Usage-Environments-Adopt-Everything#ownership)). The `Access` tab of each object remains the way to give each object its own.

| Field | Accepted values | Default |
|---|---|---|
| `Owner` | A username. Names are stripped and matching ignores ASCII case. An unknown name is refused beside the field: `No user is named “x”. Check the spelling.` | Empty: no owner |
| `Team` | A team name. An unknown name is refused beside the field | Empty: no team |
| `Team access` | `read` or `write`. Anything else: `Choose read or write.` | `write` |

A name of more than 128 characters matches nobody.

| Typed | Control written |
|---|---|
| Owner only | A control owned by the owner, access level `write`, granting nothing to anyone else |
| Team only | A control granting the team the chosen level, with no owner, except a volume with a candidate owner |
| Owner and team | A control owned by the owner that grants the team the chosen level. The control's one access level is the chosen level, so the owner holds it too |
| Neither | No control, except a volume with a candidate owner. The object stays visible to administrators only |

| Rule | Value |
|---|---|
| Public | Never |
| Applies to | Every ticked object and every ticked stack. A stack's control covers its members |
| Stack | The control is claimed in the same operation that adopts the stack. A control the stack's name already has is kept |
| Volume candidate | A volume with a candidate owner ([Volumes](Usage-Volumes)) is owned by the owner typed. With none typed, it is owned by the candidate, and a typed team is granted as well |
| Left alone | A ticked object with no owner, no team and no candidate gets no control. The confirmation and the result page count it as `visible to administrators only` |
| Existing control | An object that gained a control after the review is skipped and not changed |
| Recorded | One `resource_control_created` row for each object, with `onboarding` `true`. A stack's row is `stack_adopted` ([Adopt everything](Reference-Activity-Events-Usage#adopt-everything)) |

## What a standard user cannot do

| Area | Restricted | Detail |
|---|---|---|
| Environments | Add, edit, delete, test, refresh; see endpoints, failed stages, counts and certificate details | [Environments](Usage-Environments) |
| Containers | Open the environment and access tabs; see commands, entrypoints, environment variables and bind mount sources; set options that give host access | [Visibility](Usage-Containers#visibility), [Options restricted to administrators](Usage-Containers-Create#options-restricted-to-administrators) |
| Stacks | See [Stack restrictions](#stack-restrictions) | [Access and ownership](Usage-Stacks#access-and-ownership) |
| Swarm | List nodes; set service options that give host access; open access tabs | [Swarm restrictions](#swarm-restrictions), [Access and ownership](Usage-Swarm#access-and-ownership) |
| Images | Tag, untag, remove (one or several), prune; change which credential set an image uses; see commands and environment variables | [Images](Usage-Images) |
| Networks | Prune; use drivers and options beyond the allowed set | [Access](Usage-Networks#access) |
| Volumes | Prune; use drivers and driver options; see mount points | [Access](Usage-Volumes#access) |
| Registries | Every page and action | [Registries](Administration-Registries) |
| Object storage, backups, restore | Every page and action | [Object storage](Administration-Object-Storage), [Backups](Administration-Backups) |
| Encryption | Every page and action | [Encryption](Administration-Encryption) |
| Certificate, Instance | Every page and action | [Certificate](Administration-Certificate), [Instance](Administration-Instance) |
| Notifications | Every page and action: channels, subscriptions and the link base URL. The pages are not found | [Notifications](Administration-Notifications) |
| Jobs, activity log | Every page and action, including a job page, a run page and the subsystem switches | [Jobs](Administration-Jobs), [Activity](Administration-Activity) |
| Automation | Rules of other users; rules without an environment; rules in a local socket environment | [Automation restrictions](#automation-restrictions), [Automation](Operations-Automation) |
| Users, groups, tags | Manage users, groups and tags | [Teams and users](Usage-Teams-and-Users), [Groups](Usage-Environments#groups), [Tags](Usage-Environments#tags) |
| Teams | Manage teams, except the membership of a team they lead | [Teams](Usage-Teams-and-Users#teams) |
| Local socket environments | Any change | [Local socket read ceiling](#local-socket-read-ceiling) |
| Template catalogues | Every catalogue page and action. Templates marked administrator-only are also hidden | [Template catalogues](Administration-Template-Catalogues), [Templates](Operations-Templates) |

- `Jobs` and `Notifications` are listed under `Administration` in the sidebar. Standard users do not see them.
- A standard user manages their own automations, and sees their runs and dry runs, on the Automation pages ([Automation](Operations-Automation)).

## Stack restrictions

### Compose and Swarm stacks

A standard user cannot:

- Forget or adopt a stack.
- Read a project's files from its host.
- Reconstruct a namespace from the cluster.
- Open the access tab.
- Reveal a secret variable.
- Dismiss or restore a project or namespace that is not managed.
- Change a stack unless every container of the project is writable to them.
- Use Compose options that give host access.

### Refused for every user

- `DOCKER_HOST`, `DOCKER_TLS_VERIFY`, `DOCKER_CERT_PATH`, `DOCKER_CONFIG`, `HOME` and `TMPDIR` cannot be interpolated, or passed through a valueless `environment` entry, into a stack file or a companion file.
- No user can make a stack read a file of the server. `env_file`, `label_file`, `extends.file`, `include` paths and the `file` of a config or secret take only the name of a file added to the stack, as `name` or `./name`.
- A value holding `$`, an absolute path, `..`, a subdirectory, `~`, a URL, `oci://` or a Git reference is refused in those places.
- `develop`, `provider` and `models` are refused.

### Builds

`build` is refused for everyone but an administrator on a stored Compose stack. A standard user cannot save, deploy or redeploy a stack that builds images, and cannot add a build context.

Details: [Standard user restrictions](Usage-Stacks-Compose-File#standard-user-restrictions), [The reference rule](Usage-Stacks-Variables-and-Files#the-reference-rule), [Reveal a secret variable](Usage-Stacks-Variables-and-Files#reveal-a-secret-variable), [Builds](Usage-Stacks-Builds).

## Swarm restrictions

| Swarm action | Administrators | Standard users |
|---|---|---|
| Node list, node page, availability | Yes | Never. A standard user sees the host name of the node each visible task runs on, and nothing else about nodes |
| Create a service, config or secret; edit, scale, force update, roll back or remove a service; remove a config or secret | Yes | Create access in the environment, or write access to the object. Refused on the local socket environment |
| Attach a config to a service | Yes | Read access to the config |
| Attach a secret to a service | Yes | Write access to the secret |
| Swarm stack forget, adopt, reconstruct from the cluster | Yes | Refused |
| Access tab of a service, config, secret or stack | Yes | Refused |

- A standard user with write access to a service can read the secrets already attached to it.
- Standard users hold read access at most on a Swarm manager that is the local socket host ([Local socket read ceiling](#local-socket-read-ceiling)).
- A service, config or secret with no control of its own inherits the control of its Swarm stack, named by the label `com.docker.stack.namespace`. `com.docker.compose.project` is read first when both labels are present.

## Automation restrictions

| Action | Administrators | Standard users |
|---|---|---|
| Open the `Automation` page | Yes | Yes |
| See an automation, its runs and dry runs | Every automation | Their own automations. Another user's automation is not found |
| Create an automation | In any environment | In an environment where they have create access, never the local socket environment |
| Edit, enable, resume | Any automation | Their own automations; create access and the target check apply again |
| Disable, pause, delete | Any automation | Their own automations |
| Run now, dry run | Any automation | Their own automations |
| Release a held container | Any automation, with write access to the container | Their own automations, with write access to the container |
| Rotate a webhook URL | Their own automations only | Their own automations |
| Revoke a webhook URL | Any automation | Their own automations |
| Add an object to an enabled automation from the object's page | Any enabled automation in the object's environment | Their own enabled automations; create access in the environment and write access to the object |

- A standard user needs write access to each container, stack or Swarm service the automation names that the user can see, when saving, enabling or resuming it. A name the user cannot see is handled as a name that does not exist.
- The local socket environment is read-only for standard users. They cannot create an automation there, and an existing automation there stops at every run with `owner_access_lost`; the run page shows `The automation's owner no longer has access to run it.`
- An automation with no environment (`activity-log-exporter`, `backup-syncer`) is visible and manageable to administrators only, whoever owns it. A standard user is not offered those types.
- A standard user is not offered `container-log-exporter`, and creating or saving one is refused. A run whose owner is no longer an administrator fails with `owner_access_lost`, with the same message.
- Editing another user's automation as an administrator keeps the owner. The automation runs with its owner's authority, not the editor's.
- Administrators see every automation's `Owner` column and every webhook; standard users see their own.

## Local socket read ceiling

A local socket environment is the Docker host dockmin runs on. Write access to it is write access to that host, including this instance's data volume and key.

| Role | Reach in a local socket environment |
|---|---|
| Administrators | Read and write |
| Standard users with a grant | Read at most. A control, an inherited stack control or the default that would give write is capped at read; the reason is `local_socket_read_only` |

| Operation | Standard user |
|---|---|
| List, inspect, stats, logs | Allowed |
| Every change, create, duplicate, recreate, terminal, attach, prune | Refused |

- The cap applies to every object type in the environment.
- The cap applies to environments reached over the local Unix socket only. When the same host is also added as an environment over TCP, standard users are not capped there: grant them no access to the volumes `dockmin-data` and `dockmin-key` in that environment.
- The Access section of a local socket environment repeats the notice ([Local socket environment](Usage-Environments-Local-Socket)).

## Related settings

None. The default for objects no control covers is fixed: administrators only.

## See also

- [Teams and users](Usage-Teams-and-Users)
- [Environments](Usage-Environments#access)
- [Containers](Usage-Containers)
- [Stacks](Usage-Stacks)
- [Swarm](Usage-Swarm)
- [Activity events: users and access](Reference-Activity-Events-Usage#users-and-access)
- [Security](Reference-Security)
