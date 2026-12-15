A service is created from one form and edited through the same form followed by a review step. This page covers the form, its fields, the review, image pinning and registry credentials, and the restrictions on standard users.

## Create a service

The form is one page with no review step. Standard users are not offered the `bind` mount type, `Added capabilities`, `Kernel parameters` or log drivers outside the allowed set, and a submission that contains administrator-only options is refused ([Standard user restrictions](#standard-user-restrictions)).

1. Open `Create service` on the service list or the Overview page.
2. Fill `Name`, `Image` and `Mode`. Fill the other sections as needed; each section opens when it holds a value ([Form fields](Usage-Swarm-Services-Create-Fields#form-fields)).
3. For an image that fits more than one credential set, choose the set in the credential picker ([Images and registry credentials](#images-and-registry-credentials)).
4. Choose `Create service`. The service page opens with a notice, and the Tasks tab shows the tasks starting. When a field is refused, the form returns with `Check the form` and every submitted value kept.

- Creation sends the service to the manager and returns when the manager has accepted it. Tasks start afterwards; the Tasks tab shows their progress.
- A create that cannot pin the image to a digest still creates the service. The page reads `Created. The image could not be pinned to a digest, so nodes may run different images of this tag.`
- A name already used is refused: `A service with this name already exists.`
- Every problem is reported at once in a `Check the form` summary, each beside its field, and every submitted value is kept.
- Container settings the form has no field for, such as `Privileges.Seccomp`, `Secrets` runtime fields and `GenericResources`, are not on the form. They are kept as they are when an existing service is edited.

## Container settings

Each section is a disclosure on the create and edit forms, open when it holds a value. Every field is optional; a blank field leaves the setting out. Specification paths are under `TaskTemplate.ContainerSpec` unless stated. The Health check and Process sections are below; Host and DNS, Security, Resource limits and Logging are on [Form fields](Usage-Swarm-Services-Create-Fields#host-security-and-logging-settings).

| Section | Field | Specification path | Rule |
|---|---|---|---|
| Health check | Test | `Healthcheck.Test` | `Inherit from the image` (default; no test stored), `Disabled` (`NONE`), `CMD (exec form)`, `CMD-SHELL (shell form)`. An edit also offers `Keep the stored test` when the stored test has none of these shapes |
| Health check | Command | `Healthcheck.Test` | `CMD`: split like a POSIX shell, stored as an argument list. `CMD-SHELL`: one command line. At most 4096 characters, no NUL |
| Health check | Command, by mode | `Healthcheck.Test` | Required in those two modes: `A command is required.` Any other mode refuses one: `Choose CMD or CMD-SHELL to give a command.` |
| Health check | Interval, Timeout, Start interval | `Healthcheck.Interval`, `Timeout`, `StartInterval` | [Duration](Usage-Containers-Create#value-syntax), `1ms` to `24h` |
| Health check | Start period | `Healthcheck.StartPeriod` | `0`, `0s`, or a duration |
| Health check | Retries | `Healthcheck.Retries` | Whole number from 0 to 100 |
| Process | User | `User` | `name` or `uid`, optionally `:group` or `:gid`. At most 128 characters of letters, digits, `_`, `.`, `-` |
| Process | Groups | `Groups` | At most 32, separated by spaces or commas. Each is 1 to 64 characters of letters, digits, `_`, `.`, `-` |
| Process | Working directory | `Dir` | [Absolute path](Usage-Containers-Create#value-syntax) |
| Process | Init | `Init` | `Default` (not set), `On`, `Off` |
| Process | Stop signal | `StopSignal` | A signal name of letters and digits, such as `SIGTERM`, or a number from 1 to 64 |
| Process | Stop grace period | `StopGracePeriod` | `0`, `0s`, or a duration |
| Process | Allocate a terminal, Keep standard input open | `TTY`, `OpenStdin` | Checkboxes |

- A list field removes repeated entries.
- A section writes only the fields it lists. Other keys of the specification, including others under `Privileges`, are kept as stored.
- Clearing every field of a section removes its keys.
- A disabled test with timings is accepted and stored as given.
- Docker omits health check values of zero when it returns a specification, so a zero equals an absent value in comparisons.

## Edit and review

The edit form is filled from the stored configuration and offers the same fields as create, except the name and the mode.

1. Open `Edit` on the service page.
2. Change the fields and choose `Review changes`. The review page opens; nothing is sent to Docker.
3. Read `Changes`, `Running tasks` and, when the image changed, `Image now` and `Image after`. When the image changed, choose the credential set for the pull.
4. Choose `Update service`. The service page opens with the notice `Service updated. Its tasks are replaced as the update rolls out.` When the review shows a conflict, choose `Back to edit`.

| Rule | Value |
|---|---|
| Needs | Write access to the service |
| Kept | Every setting the form does not show is sent back as stored: unknown fields, mounts of a type the form does not model, reserved labels, extra settings of a kept network or port |
| Job mode | A service in job mode is shown and edited with its mode kept |
| Mode switch | `A service cannot change between replicated and global mode. Create a new one.` |
| Environment values | Administrators see every value except names that look like secrets. Standard users see names only |
| Label values | Administrators see every value. Standard users see values except secret-named keys and values that look like secrets |
| Value not shown | The replacement field is empty and the stored value is kept unless a new value is typed or the row is removed |
| Number, duration, list and name fields | A field left exactly as the form showed it keeps the stored value, even when the value is outside the rules of the create form |
| Comparison | A review compares the stored and the new value as Docker holds them |

| Review shows | Content |
|---|---|
| Changes | The settings that differ, as names only and never values |
| Image now, Image after | Shown when the image changed |
| Running tasks, replaced | `All N running tasks are replaced as the update rolls out, according to the service's update configuration.` (`task is` for one) |
| Running tasks, when replaced | The change touches the image, command, environment, placement, resources, restart policy, networks, mounts, configs, secrets or a container settings section |
| Running tasks, not replaced | `Running tasks are not replaced by this change.` for mode and replicas, labels, published ports, update configuration and rollback configuration |
| Administrator options in use | For administrators: the [restricted options](#options-refused) the configuration uses |
| Credential set for the pull | When the image changed: the sets that fit the reference and `Anonymous`, with the bound or only fitting set preselected ([Images and registry credentials](#images-and-registry-credentials)) |
| No difference | `No setting differs from the stored configuration. Confirming changes nothing.` |

- Values outside the create rules that an edit keeps: a `fs.*` kernel parameter, a duration with sub-millisecond precision, a limit name not in the list.
- A review compares durations exactly in nanoseconds. An empty list equals an absent one. A health check with no test and no timings equals `Inherit from the image`. Capability names are compared without `CAP_`, order and repeats. A value that means the same as the stored one is sent in the stored spelling.
- `Changes` names: Image, Mode and replicas, Command, Environment variables, Labels, Placement, Resources, Restart policy, Update configuration, Rollback configuration, Networks, Published ports, Mounts, Configs, Secrets, Health check, Process, Host and DNS, Security, Resource limits, Logging, Other settings the form does not show.

| Buttons | Effect |
|---|---|
| `Update service` | Applies the edit to exactly the version that was reviewed |
| `Back to edit` | Returns to the form with every value kept |
| `Cancel` | Returns to the service |

## Version binding

| Step | Binding |
|---|---|
| Edit form | Carries the service's version |
| Review | Refused when the service's version differs: `This service changed since you reviewed it; nothing was changed.` The form is shown again with the entered values and the current version |
| Confirmation | Carries the version that was reviewed |
| Apply | The service is read again under its lock. A different version is refused with the same message |
| Docker refuses the update | The version is read again. A different version gives the same message; the same version gives `Docker refused this service configuration.` |
| Nothing differs | `Nothing changed: the service already has this configuration.` No activity row is recorded |

## Images and registry credentials

A create, or an edit that changes the image, resolves the credentials for the image and pins it before anything is sent to Docker.

| Step | Behaviour |
|---|---|
| 1. Credentials | The set is chosen by the rules of [Which set a pull uses](Usage-Images-Credential-Bindings#which-set-a-pull-uses). A set the user or environment cannot use is refused |
| 1. Picker | The create form and the review of an edit that changes the image show the [credential picker](Administration-Registries-Access#the-credential-picker), which sends an explicit choice. With JavaScript, changing the image field fetches it |
| 1. No choice | With several fitting sets and no choice, the form is rendered again with the picker |
| 1. Standard user | A choice that differs from the existing binding is refused beside the image field: `Only an administrator can change which credential set this image uses.` |
| 2. Digest | dockmin asks the registry, with the same credentials, for the digest of the reference |
| 2. Digest stored | The service is stored with the reference followed by `@sha256:` and the digest, so every node runs one image. The service page shows `Pinned to a digest` |
| 2. No digest | When the lookup fails, the service is created or updated with the image as typed. The page warns `The image could not be pinned to a digest, so nodes may run different images of this tag.` |
| 2. Digest given | A reference that already names a digest is not looked up |
| 2. Image id | An image id is neither resolved nor pinned, and binds nothing |
| 3. Binding | The reference is bound to the set used, in the transaction that settles the service's access control ([Bindings](Usage-Images-Credential-Bindings#bindings)) |

| Operation | Registry credentials sent to Docker |
|---|---|
| Create | A non-anonymous set is sent as the registry credential of the service. An anonymous create sends none |
| Edit that changes the image | Always sent explicitly. An anonymous pull sends the empty credential, so credentials stored with the earlier image are not reused for the new one |
| Edit that keeps the image | None. Swarm reuses the credentials stored with the service |
| Scale, force update | None. Swarm reuses the stored credentials |
| Roll back | None. Swarm uses the credentials stored with the previous configuration |
| Image update by `container-updater` | Always sent explicitly: the bound set's credential, or the empty credential for an image with no binding or a `credential_missing` binding |
| Credential renewal by `container-updater` | Always sent explicitly: the bound set's credential |

- Swarm keeps the credential with the service and hands it to the nodes that pull the image. Docker does not return it, and dockmin never shows it, stores it in a row, or writes it to a log.
- dockmin refreshes a credential stored with a service only through `container-updater`, and only for a service whose image is bound to an Amazon ECR credential set ([Credential renewal by container-updater](Usage-Swarm-Services#updates-by-container-updater)). An Amazon ECR token is valid for at most 12 hours ([Amazon ECR tokens](Administration-Registries-Providers#amazon-ecr-tokens)). Without a renewal, a task scheduled onto a node that does not hold the image fails to pull once the token expires, until an edit changes the image, which sends the credential again.
- A service bound to any other provider's set is never renewed.
- Deleting a credential set does not remove the credential Swarm holds for a service.
- A binding is not written by scale, force update or roll back.
- A Swarm stack chooses credentials for each image reference of its file and sends them by the same header rules ([Images and credentials](Usage-Stacks-Swarm-Compose-File#images-and-credentials)).

## Standard user restrictions

Administrators are not restricted. The restrictions apply to the final service specification sent to Docker on create, edit and roll back, and on an update or rollback by `container-updater` whose rule owner is a standard user. They are enforced on the specification, whatever the form offers.

A level of the specification has a fixed set of known keys, spelled exactly. A key outside the set is refused as unrecognised whatever its value, including a key spelled in another case. A `null` counts as absent. A specification as Docker returns it passes unchanged.

A refusal names the form field, or the specification path (`TaskTemplate.ContainerSpec.CapabilityAdd`), and reads `Only administrators may use {restricted use}.` For an unrecognised key: `This Docker option is not recognised, so only administrators may use it.` A refusal writes a failure row; an administrator's use of these options is recorded.

### Options refused

The option ids are those of [Options restricted to administrators](Usage-Containers-Create#options-restricted-to-administrators), plus `swarm_volume_placement`, and `secret_driver` for a secret that takes its value from a driver (`SecretSpec.Driver`, [Secret drivers](Usage-Swarm-Configs-and-Secrets#secret-drivers)).

| Specification path | Option id | Standard user |
|---|---|---|
| `TaskTemplate.ContainerSpec.Mounts[].Type` `bind` | `bind_mount` | Refused |
| `TaskTemplate.ContainerSpec.Ulimits[]` `rtprio`, not zero | `realtime_cpu` | Refused |
| `TaskTemplate.ContainerSpec.Mounts[].Type` other than `volume`, `tmpfs`, `bind` (`npipe`, `cluster`, `image`, any other) | `mount_type` | Refused |
| `…Mounts[].Source` of a `volume` mount that is not a volume name | `bind_mount` | Refused |
| `…Mounts[].BindOptions` | `bind_mount` | Refused |
| `…Mounts[].VolumeOptions.DriverConfig` | `volume_driver` | Refused |
| `…Mounts[].Source` naming a volume, when the service is not pinned to the connected manager or to a node whose environment the user can reach | `swarm_volume_placement` | Refused ([Named volumes](Usage-Swarm-Services-Create-Restrictions#named-volumes)) |
| An existing volume whose driver is not `local` or that has driver options | `host_backed_volume` | Refused |
| `…ContainerSpec.CapabilityAdd` | `cap_add` | Refused when not empty |
| `…ContainerSpec.Privileges.SELinuxContext`, `Seccomp` other than mode `default`, `AppArmor` other than mode `default` | `security_opt` | Refused |
| `…ContainerSpec.Privileges.CredentialSpec` | `unknown_option` | Refused |
| `…ContainerSpec.Sysctls` | `sysctls` | Refused when not empty |
| `…ContainerSpec.OomScoreAdj` | `oom_score_adj` | Refused when negative |
| `…ContainerSpec.Isolation` | `isolation` | `default` or absent only |
| `…ContainerSpec.Configs[].Runtime`, `Secrets[].Runtime` | `unknown_option` | Refused |
| `TaskTemplate.Resources.Reservations.GenericResources` | `devices` | Refused when not empty |
| `TaskTemplate.LogDriver` | `log_driver` | Driver `json-file`, `local` or `none`; options `max-size`, `max-file`, `compress`, `mode`, `max-buffer-size` |
| `TaskTemplate.Runtime` other than absent or `container`; `PluginSpec`; `NetworkAttachmentSpec` | `runtime` | Refused |
| `TaskTemplate.Networks[].DriverOpts` | `endpoint_driver_opts` | Refused when not empty |
| `TaskTemplate.Networks[].Target` naming a network with the `host` driver, or named `host` | `network_host` | Refused |
| Top-level `Networks` (the deprecated form) | `unknown_option` | Refused |
| Any key outside the known set of its level | `unknown_option` | Refused |

| Allowed for standard users |
|---|
| Mount types `volume` and `tmpfs`, with `ReadOnly`, `Consistency`, `VolumeOptions.NoCopy`, `VolumeOptions.Labels`, `VolumeOptions.Subpath`, and `TmpfsOptions.SizeBytes`, `Mode`, `Options` |
| `NoNewPrivileges`; `CapabilityDrop`, `Ulimits` (except a non-zero `rtprio`), `Init`, `ReadOnly`, `Hosts`, `DNSConfig`, `Groups`, `User`, `Hostname`, `Dir`, `Env`, `Command`, `Args`, `Image`, `StopSignal`, `StopGracePeriod`, `Healthcheck`, `TTY`, `OpenStdin` |
| Limits `NanoCPUs`, `MemoryBytes`, `Pids` and reservations `NanoCPUs`, `MemoryBytes` |
| `Placement` (managers included), `RestartPolicy`, `ForceUpdate`, `Mode` (replicated, global, and the job modes), `UpdateConfig`, `RollbackConfig` |
| `EndpointSpec.Mode` (`vip`, `dnsrr`) and `EndpointSpec.Ports[]` in any publish mode |
| Labels, other than the reserved labels, which are refused for everyone |

- Scale and force update change only the replica count or the force counter and run no restriction check.
- A Swarm stack's services are checked by these rules on the specification as it is sent, together with the Compose-level rules of [Swarm stack restrictions for standard users](Usage-Stacks-Swarm-Compose-File#standard-user-restrictions).
- A roll back checks the previous configuration, which may hold settings the user could not set.
- The Swarm specification has no field for PID, IPC or UTS namespaces or device mappings. A key that tries to set one is refused as unrecognised.
- Stored values a standard user cannot edit, named volumes, and networks, configs and secrets: [Restrictions on stored values, volumes and references](Usage-Swarm-Services-Create-Restrictions).

## Subpages

- [Form fields and host, security and logging settings](Usage-Swarm-Services-Create-Fields): every field of the form with its rule.
- [Restrictions on stored values, volumes and references](Usage-Swarm-Services-Create-Restrictions): stored values a standard user cannot edit, named volumes, networks, configs and secrets.

## See also

- [Swarm services](Usage-Swarm-Services)
- [Swarm](Usage-Swarm)
- [Create a container](Usage-Containers-Create)
- [Credential bindings](Usage-Images-Credential-Bindings)
- [Swarm stack Compose file](Usage-Stacks-Swarm-Compose-File)
- [Swarm messages](Troubleshooting-Swarm)
