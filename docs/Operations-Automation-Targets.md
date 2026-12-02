The target of an automation names the objects each run acts on. Names are resolved again at every run.

## Automations without an environment

`activity-log-exporter` and `backup-syncer` act on this instance and on a bucket, not on a Docker host. Administrators only.

| Item | Behaviour |
|---|---|
| Step 1 | Choosing one of these types hides `Environment` and notes that none is needed. `Continue` opens step 2 without an environment |
| Step 2 | No `Target` section. `Settings` holds `Object storage target`, then for `activity-log-exporter` `File format` (`CSV` or `NDJSON`, default `CSV`), then `Disable the automation after failed runs in a row` |
| `Object storage target` | Required. With no target the form reads `No object storage target exists yet. Add one first, then create the automation.` and links `Add a target` ([Object storage](Administration-Object-Storage)) |
| Automation list | `Environment` reads `All`; `Target` reads `This instance` |
| Automation page | `Environment` reads `None. This automation is not tied to an environment.` `Object storage target` links to the target, or reads `Deleted. Edit the automation to choose another target.` |

- A standard user is not offered these types, and creating one is refused.
- The leave-alone window (`suppression_seconds`) is not offered.
- A run whose owner is no longer an administrator fails with `owner_access_lost`.
- Schedule, time zone, enabling, pausing, run now, dry run and deletion work as for any automation ([Automation](Operations-Automation)).

## Targets

| Target | Matches | Health checker | Restarter | Updater | Log exporter | Webhook receiver |
|---|---|---|---|---|---|---|
| Container | The containers with these names | Yes | Yes | Yes | Yes | Yes |
| Compose stack | The containers of the Compose projects with these names | Yes | Yes | Yes | Yes | Yes |
| Swarm stack | The services of the Swarm stacks with these names | No | Yes (managed stacks) | Yes | Yes (managed stacks) | Yes |
| Swarm service | The Swarm services with these names | No | Yes | Yes | Yes | Yes |
| Containers with labels | Every container carrying all the label terms | Yes | No | Yes | Yes | No |
| Services with labels | Every Swarm service whose own labels carry all the terms | No | No | No | Yes | No |
| Every container in the environment | Every container | Yes | No | No | Yes | No |
| Container name patterns | The containers whose names match | Yes | Yes | Yes | Yes | No |
| Stack name patterns | The stacks dockmin manages whose names match | Yes (Compose) | Yes | Yes | Yes | No |
| Swarm service name patterns | The Swarm services whose names match | No | Yes | Yes | Yes | No |

| Target | Value |
|---|---|
| Container | 1 to 20 names, up to 128 characters: letters, digits, underscore, period, hyphen, starting with a letter or digit. No leading slash. Matched exactly |
| Compose stack | 1 to 20 stack names: letters, digits, underscore and hyphen, up to 63 characters, starting with a letter or digit ([Stacks](Usage-Stacks)). Matched ignoring case |
| Swarm stack | 1 to 20 Swarm stack names, the same form. Matched ignoring case |
| Swarm service | 1 to 20 exact names, up to 63 characters: letters, digits, underscore, hyphen, starting and ending with a letter or digit, such as `shop_web` |
| Labels | 1 to 8 terms, one per line. `key` matches a container that carries the key; `key=value` matches the exact value. A key is 1 to 128 characters without `=`, once per automation. A value is up to 256 characters |
| Services with labels | The same terms, matched against each Swarm service's own labels, not the labels of its containers |
| Name patterns | 1 to 8 patterns of one kind ([Name patterns](#name-patterns)) |

The stored target is at most 4 KiB. Refusal messages: [Troubleshooting](Troubleshooting-Automation#not-changed-when-expected).

- Names are stored sorted, each once.
- A container is found by its name on every run. A recreated container keeps its name, so the automation keeps working.
- Containers carrying the label `com.docker.swarm.service.id` are never acted on and are counted `swarm_managed`. `container-updater` reaches them through the Swarm service or Swarm stack target.
- A stack target may name Compose and Swarm stacks together for `container-updater`. The kind of a named stack is read from the stored stack at each run.
- The form offers one stack target: `Compose stack` for `container-health-checker`, and `Stack` for `stack-restarter`, `container-updater`, `container-log-exporter` and `webhook-receiver`, whose list holds the Compose and Swarm stacks dockmin manages.
- `container-health-checker` refuses a Swarm stack on save, to a user who may write the stack. A stored Swarm stack found at a run is reported as not found.
- `stack-restarter` reads the kind of a named stack from the stored stack at each run: a Compose stack is restarted, a Swarm stack has its services force-updated ([Swarm](Operations-Automation-Health-Checker#stack-restarter-on-swarm)).
- A service target is offered by `stack-restarter`, `container-updater`, `container-log-exporter` and `webhook-receiver`. `container-log-exporter` offers it in Swarm manager environments.
- `Services with labels` is offered by `container-log-exporter` only, in Swarm manager environments. `com.docker.stack.namespace=<name>` selects the services of a Swarm stack that dockmin does not manage. A service whose labels were cut when read is not matched. Such an automation is not listed on a service's `Automation` tab.
- A container that carries `com.docker.compose.project` is counted `compose_managed` by `container-updater` and `webhook-receiver` under a container or labels target. It is updated through the automation for its stack.
- A container whose full id or labels could not be read is counted `unaddressable` and not acted on.
- A service of a Swarm stack is a valid service target. An update then changes only the service's image. The next redeploy of the stack pins the same reference again.

## Name patterns

A pattern target names objects by a pattern and is resolved again at every run, so objects created later are included. `stack-git-syncer` takes stack name patterns for Compose stacks.

| Type | Containers | Stacks | Swarm services |
|---|---|---|---|
| `container-health-checker` | Yes | Compose | No |
| `stack-restarter` | Yes | Compose and Swarm | Yes |
| `container-updater` | Yes | Compose and Swarm | Yes |
| `container-log-exporter` | Yes | Compose and Swarm | Yes |
| `stack-git-syncer` | No | Compose | No |
| `webhook-receiver` | No | No | No |

| Rule | Value |
|---|---|
| Patterns | 1 to 8 for each target, of one kind. Stored sorted, each once. A run of `*` is stored as one `*` |
| Length | 1 to 128 characters each |
| Characters | Container: letters, digits, `_`, `.`, `-`. Stack and service: letters, digits, `_`, `-`. Every kind adds `*` and `?` |
| `*` | Any run of characters, including none |
| `?` | Exactly one character |
| Match | The whole name: `web-*` matches `web-1` and not `my-web-1` |
| Case | Container and service names are case-sensitive. Stack names are compared ignoring case, and two patterns that differ only in case are one |
| A literal character | Each pattern needs a character besides `*` and `?`. A container pattern of only those is refused: `Use Every container in the environment instead.` Other kinds: `Name at least one character.` |
| Other refusals | `Use 1 to 8 patterns.`, `Name each pattern once.`, and the characters message of the kind |
| Target size | 4 KiB, as for every target |

| Kind | Matched against |
|---|---|
| Container | Every name of every container of the environment, in any state, without its leading slash |
| Stack | The names of the stacks dockmin manages in the environment. A Compose project or Swarm namespace on the host that no stack row manages is never matched |
| Swarm service | The names of the Swarm services. An environment that is not a Swarm manager matches nothing, and saving is refused: `This environment is not a Swarm manager.` |

Run rules:

| Case | Result |
|---|---|
| An object the owner cannot read | Not matched and not counted |
| A match | Handled as the same object named as a target would be, with the same checks of the owner's access, the suppression window and locks. A failure of one match does not stop the rest |
| More matches than the run's cap | The first of them are handled, from a starting point that moves with each run. The others are counted `deferred` ([Run caps](Reference-Limits-Automation-and-Jobs#run-caps-of-subsystems)) |
| No match, or none the owner can read | `skipped`, reason `no_match`, detail `matched` `0`: `The target matches nothing the automation can see.` |
| `matched` | In the run detail: the number of objects the pattern matched that the owner can read. `0` for a run skipped as `no_match` |
| An object that disappears during the run | Dropped without a record |
| Save, enable, resume | Nothing further is checked for a container or stack pattern, as for a label target. The editor needs create access to the environment |

- `Matches now` on the enable and run-now confirmations lists what the target matches that the viewer can read, 20 names at most, then `and N more.` With nothing matching it reads `Nothing matches the target now. Anything that matches later is included.` ([Per-object panel](Operations-Automation-Per-Object-Panel#visibility)).
- The `Automation` tab of an object lists a pattern automation that matches the object ([Per-object panel](Operations-Automation-Per-Object-Panel#per-object-panel)). `Add this <object> to an existing automation` never offers one.

## Target field

| Element | Behaviour |
|---|---|
| `Acts on` | The kinds the type offers: `Container`, `Compose stack` (`Stack` for `container-updater`, `container-log-exporter` and `webhook-receiver`), `Swarm service`, `Containers with labels`, `Services with labels`, `Every container in the environment` |
| Pattern kinds | `Containers matching patterns`, `Compose stacks matching patterns` (`Stacks matching patterns` where the list holds Compose and Swarm stacks), `Swarm services matching patterns` |
| `Name` rows | For the container, stack and service kinds, one input per target, announced as `Target N: Name`. A new form opens with one row; an edit opens with the stored names |
| `Add another target` | Adds a row, up to 20 |
| `Remove` | On every row when there is more than one |
| Blank rows | Ignored |
| Suggestions | Each row suggests names of existing objects of the chosen kind while typing. Any name can be typed |
| `Labels` | A text area, one term per line, up to 8 |
| `Name patterns` | A text field for the pattern kinds. Patterns are separated by spaces or commas |
| `Every container in the environment` | No further field |

A value in a field the chosen kind does not use is refused beside `Acts on`. Clear the field or choose the matching kind.

| Chosen kind | Field with a value | Message |
|---|---|---|
| Container, stack or service | `Labels` | `Labels is only used when the automation acts on containers with labels. Clear it, or choose that target.` |
| Labels, service labels, environment or a pattern kind | `Name` | `Target name is not used when the automation acts on containers with labels. Clear it, or choose a target that takes names.` |

For service labels and environment targets, the words after `acts on` read `Swarm services with labels` and `every container in the environment`.

## Names

Each name is resolved on its own at every run.

| Case | Save, enable, resume | Run |
|---|---|---|
| The name exists and the owner can see it | The editor needs write access: read-only is refused | The owner needs write access, otherwise that name fails with `permission_denied` |
| The name does not exist | Accepted | Reported as not found |
| The name exists and the owner cannot see it | Accepted, as a name that does not exist. Nothing tells the two apart | Reported as not found |
| A container that Compose manages, `container-updater` | Refused to a user who may write it: `<name> is managed by the Compose project <project>. Choose the stack <project> as the target instead.` | Counted `compose_managed`, listed in `acts_on_nothing` |

| Run | One name | Several names |
|---|---|---|
| A name is not found | `failure`, reason `target_missing` | Reported in `not_found` and `not_found_names`; the other names are processed. `failure`, `target_missing`, when none is found |
| The owner may read but not change it | `failure`, `permission_denied` | That name fails. The run is `partial`, or `failure` with `all_objects_failed` when nothing succeeded |
| A user acted on the object inside the suppression window | `skipped`, `suppressed` | Counted `suppressed`; the other names are processed |
| The object stays locked for the whole lock wait | `skipped`, `object_busy` | Counted `busy`; the other names are processed |

A named target adds these keys to the run detail:

| Key | Content |
|---|---|
| `targets` | The names that resolved to an object the owner can see, comma-separated, in name order |
| `target_outcomes` | One entry per name in `targets`: `name: outcome`, or `name: outcome (reason)` |
| `not_found` | How many names were not found, when above zero |
| `not_found_names` | Those names |
| `acts_on_nothing` | `container-updater`, container target: `<name> is managed by the Compose project <project>` for each such container, separated by `; ` |

- The outcome of a name is the most significant status among its objects, in this order: `failed`, `exhausted`, `not_permitted`, `busy`, `suppressed`, `deferred`, `held`, `released`, `skipped`, `done`. `unchanged` stands for a name for which the run recorded nothing, such as an image that is up to date.
- A list in these keys is cut to 3,072 characters, ending `and N more` ([Limits](Reference-Limits-Automation-and-Jobs#jobs)).
- `skipped` carries the skip reason, such as `not_running`. `failed` carries the failure reason.
- A label or environment target adds none of these keys.

What a check does when the host is involved:

| When | Result |
|---|---|
| Save, enable, resume: a named service target, a `Services with labels` target, or a stack target naming a stored Swarm stack, in an environment that is not a Swarm manager | Refused: `This environment is not a Swarm manager.` The host is not called |
| Save, enable, resume: the host cannot say whether a container or service exists | Refused: `The environment is unreachable; the target could not be checked.` |
| Save, enable, resume: a named stack of a kind the type does not act on | Refused: `This automation works on Compose stacks.` The editor needs write access to the stack to be told |
| Save: a container label or environment target | Nothing further is checked |
| Run: no named container, stack or service is found, or the environment's stored type is not Swarm for a service target, a `Services with labels` target or a stack target naming a Swarm stack | `failure`, reason `target_missing`: `The automation's target was not found.` Counts toward the failure threshold |
| Run: the host answers the service lookup as a node that is not a usable manager (demoted, left the swarm, or locked) | `skipped`, reason `environment_unreachable`, `kind` `not_swarm_manager`. Not counted toward the failure threshold. A fresh snapshot of the host is requested |
| Run: a label or environment target matches nothing | `success` with zero counts |
| Run: the stored target cannot be read | `failure`, reason `target_invalid` or `selector_invalid` |

## See also

- [Automation](Operations-Automation)
- [Runs](Operations-Automation-Runs)
- [Per-object panel](Operations-Automation-Per-Object-Panel)
- [Access control](Usage-Access-Control)
