Conventions of the activity log: stored fields, actors, categories, what is not recorded, and the detail keys and failure reasons that recur across actions. The recorded actions of each feature are on the subpages.

## Stored fields

| Field | Content |
|---|---|
| `id` | Increases with every row. Never reused, including after rows are removed |
| `occurred_at` | UTC, `YYYY-MM-DDTHH:MM:SSZ` |
| `category` | `authentication`, `user_action` or `automation` |
| `actor_type` | `user`, `subsystem` or `anonymous` |
| `actor_user_id` | The user, for `user`. Null otherwise |
| `actor_subsystem` | The subsystem name, for `subsystem` ([Subsystems](Reference-Subsystems)). Null otherwise |
| `rule_id` | The automation that fired, for a subsystem that takes automations. Null after the automation is deleted |
| `job_run_id` | The run that wrote the row. Null after the run is deleted |
| `request_id` | The id of the HTTP request or WebSocket connection that wrote the row ([Request id](Administration-Activity#request-id)). Null for a subsystem row and for a row written outside a request |
| `environment_id` | The environment. Null for an event that is not about one host, and after the environment is deleted |
| `target_type`, `target_id` | The object acted on. `target_id` is null when no object is named |
| `action` | Lower-case words joined by underscores, such as `container_restarted` |
| `result` | `success` or `failure` |
| `detail` | Flat object. Secrets are redacted before storage |

- An event is never changed after it is written.
- Rows written under an automation carry `rule_id` and `rule_name` in `detail`. They stay after the automation is deleted.
- A failure row carries `reason` and, when the product wrote the text, `message` in `detail`.
- The Activity pages show a deleted user as `User <id>` and a deleted environment as `Environment <id>`. CSV and NDJSON leave `actor_username` and `environment_name` empty or `null` for them.
- A success row whose environment, automation or run was deleted before the row was written is stored with `environment_id`, `rule_id` and `job_run_id` null and the ids in `detail` as text under the same names. A row that cannot be written at all logs `activity_event_write_failed`.

## Actors

| Actor type | Meaning | Shown as |
|---|---|---|
| `user` | A signed-in user | The current username; `User <id>` when the user no longer exists |
| `subsystem` | A subsystem, named by `actor_subsystem`, with its automation and run where it has them. The scheduler is never the actor ([Attribution](Reference-Subsystems#attribution)) | The subsystem name, with `Automation: <name>` beneath |
| `anonymous` | No account. Used for `login`, `bootstrap` and `lockout_cleared` when no user is signed in | `Anonymous`, with `Tried: <username>` for a failed sign-in |

## Categories

| Category | Written for |
|---|---|
| `authentication` | Sign-in and sign-out, bootstrap, password changes and resets, session revocation, API token creation and revocation, webhook URL rotation and revocation, a lockout cleared with the `clear-lockout` command, reveal windows opened |
| `user_action` | A signed-in user changing something, `Lift the lock` included |
| `automation` | A subsystem acting. Always a `subsystem` actor |

- A failed sign-in is `login`, result `failure`, actor `anonymous`, target type `user`. The target id is the user's id when the name exists. `detail` holds `address`, `reason`, `method` and, for a password sign-in, the attempted `username` (cut to 128 characters).
- A refused access platform sign-in is the same row with `method` `jwt` and the token's `identity` in place of `username`. The target id is the user's id when an account is linked. Reasons: [Security](Reference-Security#access-platform-tokens).
- A successful sign-in is `login`, result `success`, actor the user. `detail` holds `address` and `method`: `password` or `jwt`.
- An access platform session that ends because its token stopped arriving or changed is `logout`, actor the user, with `reason`, `method` and `address`.

## Not recorded

| Not recorded | Note |
|---|---|
| Reads | Opening the log, an event, a panel, a download or the JSON route. A download writes the log line `activity_exported` |
| Refused requests | A request refused as forbidden or not found writes no row. The log line `access_refused` carries it |
| Refusals on access | An object the user may not see; an access level that is too low; a malformed id; a request whose access could not be decided because the host could not be read. Every other failure writes a row |
| Skipped runs, and successful runs of subsystems with event policy `failures_only` or `none` | The run record is the record ([Jobs](Administration-Jobs)) |
| Dry runs | A dry run writes no event ([Jobs](Administration-Jobs)) |
| Environment refreshes | The snapshot refresher writes a row only when an environment's status moves between `reachable` and `unreachable` ([Subsystems](Reference-Subsystems)) |
| Host-side container changes | Only unrequested non-zero exits, unhealthy turns and recoveries ([Host-side container changes](Reference-Activity-Events-Host-Changes#host-side-container-changes)). A stop, restart or kill through the Engine, a start and a destroy write nothing |
| A successful export | `activity-log-exporter` writes a row only on failure |
| Changes that change nothing | A save, edit, pause, enable or assignment that alters nothing writes no row. Exceptions, which always write one: `user_updated` (username and role), `user_enabled`, `user_disabled`, `profile_updated`, `lockout_cleared`, `team_renamed` |

## Common detail keys

| Key | Content |
|---|---|
| `reason`, `message` | Failure rows: the reason and the product-written text |
| `holder_action` | Failure row for a busy object: the action that holds it |
| `interrupted` | The request ended before the operation settled. The row is written when the Engine call settles, or as `outcome_unknown` if it does not settle |
| `settled_late` | A second row, written when an operation recorded as `outcome_unknown` ends afterwards |
| `batch` | `true` when the action ran inside a batch or bulk removal. The batch writes one row for each object and none for the run |
| `pruned` | `true` when the removal ran from a prune. A prune writes one row for each object and none for the run |
| `control_created` | Whether the access control of a created object was saved |
| `control_released` | Whether the access control of a removed object was deleted |
| `fields` | Reasons `invalid` and `restricted`: the names of the refused fields, comma-separated |
| `restricted` | An administrator used options a standard user would be refused: their ids, comma-separated |
| `refused` | Failure rows with reason `restricted` or `restricted_option`: the option ids refused |
| `rule_id`, `rule_name` | The automation that fired. On any row written by an automation |
| `trigger` | What started an automation action, such as `update`, `unhealthy` or `schedule` |
| `cause_event_id` | The id of the event that led to this one. The [event page](Administration-Activity#event-page) links both |
| `credential_set_id`, `anonymous`, `credential_source` | The registry credential set used by a pull or push (`null` for none), whether it was anonymous, and how the set was decided: `choice`, `binding`, `only_match` or `no_match` |
| `binding` | The image binding result of a pull: `created`, `rebound`, `kept`, `skipped`, `removed` or `not_recorded` |

- No row holds a secret, a password, a credential, a variable value, file content, a path beneath the data directory, or text from a remote server.
- Text written by a container or by Docker is on these keys only: `health_output`, `health_command`, `start_error`, `progress` and `log_excerpt`. It is redacted and cut, and only administrators read it.

## Common failure reasons

| Reason | Cause |
|---|---|
| `invalid` | A field failed validation |
| `restricted`, `restricted_option` | A standard user used an administrator-only option |
| `name_in_use` | An object with the name exists |
| `changed_since_review` | The object differs from what the confirmation showed |
| `object_busy` | Another action holds the object |
| `self_protected` | The action would stop the container dockmin runs in, or take away what it runs on |
| `self_identity_incomplete` | dockmin cannot yet tell whether the Swarm service, stack or node is its own ([Unknown service](Usage-Swarm-Services#while-dockmins-own-service-is-unknown)) |
| `engine_rejected` | Docker refused the request or configuration |
| `engine_error`, `conflict` | Docker refused the call |
| `not_found` | The object no longer exists |
| `interrupted` | The request ended before the operation finished |
| `unreachable` | The Docker host could not be reached: the connection failed or timed out. A change was not sent |
| `unsupported` | The Docker host runs an Engine API version dockmin does not support |
| `credentials` | The TLS material stored for the environment cannot be used |
| `engine` | Any other Engine failure |
| `outcome_unknown` | A change was sent and no usable answer came back: the host did not answer in time, or the connection was lost. The action may still complete |
| `too_large` | A reply from the host exceeded the read limit |

A failure of an unexpected kind during an import or export records the name of its class as the reason.

## Subpages

| Page | Content |
|---|---|
| [Usage events](Reference-Activity-Events-Usage) | Environments, adopt everything, images, networks, volumes, sign-in, users, teams and access controls |
| [Container events](Reference-Activity-Events-Containers) | Lifecycle, create, duplicate, recreate and terminal actions |
| [Host changes](Reference-Activity-Events-Host-Changes) | Containers that exit, turn unhealthy or recover on a host, and the health check result on a row |
| [Stack events](Reference-Activity-Events-Stacks) | Compose stacks, Swarm stacks, reveal and dismissal |
| [Swarm events](Reference-Activity-Events-Swarm) | Swarm services, nodes, configs and secrets |
| [Export and import events](Reference-Activity-Events-Export-and-Import) | Export and import of containers, volumes and stacks |
| [Operations events](Reference-Activity-Events-Operations) | Automation, container updater, health checker, webhooks, templates, jobs |
| [Administration events](Reference-Activity-Events-Administration) | Registries, catalogues, object storage, backups, encryption, instance, notifications |

## See also

- [Activity log](Administration-Activity)
- [Subsystems](Reference-Subsystems)
- [Jobs](Administration-Jobs)
- [Security](Reference-Security)
