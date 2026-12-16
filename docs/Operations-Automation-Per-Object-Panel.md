The `Automation` tab of a container, Compose stack, Swarm service or managed Swarm stack lists the automations that act on the object and adds the object to one.

## Visibility

| Item | Who sees it |
|---|---|
| Automation pages, runs, dry runs | The owner and administrators |
| Automation name and target | The owner and administrators |
| Names in `would_restart`, `would_update` and `would_refresh`, the typed names in `targets`, `target_outcomes`, `not_found_names` and `acts_on_nothing`, references in `would_pull` and `update_available_refs` | The owner and administrators |
| `Matches now` on the enable and run-now confirmations | The viewer, limited to what the viewer can read |
| Counts in run detail | The owner and administrators |
| Holder in `object_busy` detail | A user holder is shown to a standard user as `you` or `another user`, to administrators by user name. A subsystem holder is shown by name to both |

- Counts exclude objects the owner cannot read. Such an object is not matched and not counted in `matched`, `unhealthy`, `not_permitted` or any other key. `not_permitted` counts objects the owner can read but not change.
- Run detail holds counts. Names appear only in a dry run's `would_restart`, `would_update` and `would_refresh`, and in the keys that report the names the owner typed as targets.
- No activity event holds a label value from a target or a container's environment. Health check output and Docker's start error are on events, which only administrators read, and never in run detail, which the owner reads.
- No `container-updater` event or run detail holds text from a registry, a Swarm update message or task error, a registry credential or the header it travels in.
- Counts, previews and the panel list only what the owner or the viewer can read. A Swarm stack's preview counts only the services the viewer can read.

## Per-object panel

The container page, Compose stack page, Swarm service page and managed Swarm stack page have an `Automation` tab. A Swarm stack that is not managed has no such tab.

| Page | Automations listed |
|---|---|
| Container | In the container's environment, whose target names the container, its Compose stack, a label it carries, a name pattern that matches the container's name or its stack's name, or the whole environment |
| Compose stack | In the stack's environment, whose target names the stack, a name pattern that matches it, or the whole environment |
| Swarm service | In the service's environment, whose target names the service or the Swarm stack it belongs to, or a name pattern that matches either. A `Services with labels` target is not listed |
| Swarm stack | In the stack's environment, whose target names the stack or a name pattern that matches it, for types that act on Swarm stacks. Environment-wide automations are not listed |

| Item | Content |
|---|---|
| Shown to | Anyone who can read the object |
| Automations shown | 10, then `and N more automations not listed here` |
| Every viewer sees | Type, schedule, state, next run, last outcome |
| Owner and administrators also see | Automation name, linked, with the type and target beneath; the last-run link; `Pause` (with a duration) or `Resume` |
| Other users' automations | `An automation of another user`, with its type |
| Empty | `Nothing acts on this yet.` |
| `Add to new automation` | Under `Add this <object> to a new automation`, below the list. Shown when the viewer has create access in the environment. Opens the new-automation form with the environment and the object filled in |
| `Add this <object> to an existing automation` | A list of existing automations with `Add to automation` below it. Shown when at least one automation qualifies |

- `Pause` and `Resume` on the panel return to the object's `Automation` tab. They are offered for an automation that is scheduled, running, waiting for calls, without a next run, or paused.
- On a container page, an automation that matches a label is listed only when the viewer can see that label.
- For administrators, the tab also lists the events that subsystems wrote on the object, under `Automated actions` ([Activity](Administration-Activity)).

## Add to an automation

Choosing an automation opens a confirmation page. Confirming appends the object's name to the automation's target and leaves the automation enabled.

| Item | Content |
|---|---|
| Control | `Add this <object> to an existing automation`: a list with options `<automation name> (<type>: <target>)`, and `Add to automation` |
| Shown when | The viewer has create access in the environment and write access to the object, and at least one automation qualifies. Otherwise the control is absent and `Add to new automation` is unchanged |

An automation is listed when all of these hold:

- It is enabled. A paused automation and one that turned itself off after failed runs are listed; their state is on the confirmation page.
- It is in the object's environment.
- The viewer owns it, or is an administrator. `container-log-exporter` is listed to administrators only.
- Its target lists names of the page's kind, and its type offers that kind:

  | Page | Target kind | Types listed |
  |---|---|---|
  | Container | Container names | `container-health-checker`, `stack-restarter`, `container-updater`, `container-log-exporter`, `webhook-receiver` |
  | Compose stack | Stack names | The same five types |
  | Swarm stack | Stack names | `stack-restarter`, `container-updater`, `container-log-exporter`, `webhook-receiver` |
  | Swarm service | Service names | `stack-restarter`, `container-updater`, `container-log-exporter`, `webhook-receiver` |

- It does not already name the object. Stack names are compared ignoring case.
- It names fewer than 20 targets, and the object's name passes the name rules of the target kind ([Targets](Operations-Automation-Targets#targets)).

Automations that target labels or the whole environment are never listed.

| Case | Behaviour |
|---|---|
| A container that belongs to a Compose stack | `container-updater` and `webhook-receiver` automations are not listed. A line points to the stack's `Automation` tab, linked when the stack is managed and the viewer can read it |
| A Swarm task container | No list. A line points to the `Automation` tab of the container's service, because Swarm replaces a task container under a new name |

### Confirmation page

The confirmation changes nothing. A refusal shows the reason and links back to the tab.

| Section | Content |
|---|---|
| Facts | Name, type, environment, target, schedule, parameters, state, owner (administrators only), next run, last run |
| Targets | The names now and after, the added name marked `Added` |
| Matches now | `container-updater` and `webhook-receiver`: what the target matches, narrowed to the added object |
| What changes | That the automation stays enabled and acts on the object from its next run, with destructive parameters named |
| `webhook-receiver` | `The automation stays enabled, and anyone holding its webhook token can act on this <object> from now on.` |
| `container-health-checker` with held containers | The number of held containers released. A confirmed add is a write to the automation, which ends its restart holds |

When the owner is another user, the page states that runs act with the owner's access, and adds one of these:

| Owner's access to the object | Page states |
|---|---|
| Write | Nothing further |
| Read only | Each run fails for the object. After the failure threshold the automation turns itself off, and its owner cannot enable or resume it until the name is removed |
| Cannot see it | Runs skip it, and the name is shown to the owner on the automation's page |
| Account disabled or removed, or the owner can no longer use the type or create in the environment | Every run is refused |

### Confirm

| Step | Behaviour |
|---|---|
| Success | The name is appended. Enabled state, pause, schedule and next run are unchanged. The browser returns to the `Automation` tab with `<name> is added to <automation>. The automation stays enabled.` |
| Automation changed since the page opened | Refused: `The automation changed since you reviewed it; review it again to add to it.` A save, pause, resume, enable or disable counts |
| Object renamed since the page opened | Refused: `The name changed since you reviewed it; review it again to add it.` |
| Automation no longer qualifies | Refused with the reason from the list above |
| No create access in the environment | `You cannot create automations in this environment.` |
| No write access to the object or its targets | `You do not have write access to everything this automation would act on.` |
| Prune rule | Refused as on save when the new target makes `prune_replaced` invalid ([Removal of replaced images](Operations-Automation-Container-Updater-Holds-and-Cleanup#removal-of-replaced-images)) |

- Adding to an automation of another user as an administrator keeps the owner. The checks use the viewer's access; runs use the owner's.

## See also

- [Automation](Operations-Automation)
- [Targets](Operations-Automation-Targets)
- [Containers](Usage-Containers)
- [Access control](Usage-Access-Control)
