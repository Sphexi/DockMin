Templates, macros and form conventions of the Automation pages in `templates/automation/`. Their macros take automation and run view objects, so they sit beside the pages ([Macros that take view objects](Contributing-Frontend-Conventions-Templates#macros-that-take-view-objects)).

## Templates

| Template | Renders | Macros |
|---|---|---|
| `overview.html` | List with the type and environment filters. The results line and `New automation` sit in a `list_bar`. The `Type` select posts `subsystem` | Imports `rules_table`, `list_bar`, `list_count` |
| `_table.html` | Table `#rules-table`, swapped in place by the filters and pagination. A request from the filters also carries the results line as an out-of-band `list_count` | `rules_table(rows, columns, pager, filtered, total, oob)` |
| `new_choose.html` | Step 1: type and environment. The radio of a type that takes no environment carries `data-environment="none"`; `.automation-choice:has(…)` in `components.css` hides the `Environment` field while it is checked | — |
| `form.html` | Step 2, and edit. Sections in order: `Name`; `Schedule`; `Target`; `Settings` | Includes the settings partials; imports `choice_select`, `number_param`, `storage_target_param`, `target_rows` |
| `_target_rows.html` | The name rows of the target field, inside `fieldset#target-names`. The route answers the htmx buttons with this fragment | `target_rows(names, target_kind, subsystem, environment_id, error, max_names)` |
| `_params_<subsystem>.html`, `_params_default.html`, `_params_common.html` | The type's own settings, the fallback when it has no partial, and the settings every automation has. `form.html` includes the first that exists, then the common one | — |
| `webhook_token.html`, `webhook_rotate_confirm.html`, `webhook_revoke_confirm.html` | The one-time webhook URL page (`Copy the webhook URL now`, the URL in a read-only textarea and the `Authorization: Bearer` form) and the confirmations for rotating and revoking the URL | — |
| `_target_preview.html` | What an automation's target matches now, for the viewer. Imported by `enable_confirm.html` and `run_confirm.html`. Renders nothing when `target` is none | `target_preview(target)`; `target` is a `TargetPreview` with `names`, `others` and `note`, or none |
| `_fields.html` | Form fields shared by the settings partials | `number_param`, `choice_select`, `storage_target_param` |
| `detail.html` | Facts, the `Held containers` section of a `container-health-checker` automation, actions, run history | Imports `rule_runs_table` |
| `_runs.html` | Run history table, swapped in place by pagination (`#runs-table`) | `rule_runs_table(rule_id, rows, columns, pager)` |
| `run.html`, `_run_region.html` | One run. The region (`#run-region`) polls itself every 2 seconds while the run is unfinished | `run_region(view, row, detail, finished, region_href)` |
| `enable_confirm.html`, `run_confirm.html`, `delete_confirm.html` | Confirmations for enable, run now and delete. They change nothing | — |
| `_parts.html` | Automation vocabulary, imported with context | `rule_state`, `run_marker`, `environment_link`, `rule_facts`, `updates_summary`, `what_runs_do`, `what_is`, `detail_label(subsystem, key)` |

- `webhook_token.html` is the only template that reads the webhook token; the token is never placed in a link. The revoke form posts `expected_prefix`.
- `form.html` omits `Schedule` for a type whose only schedule kind is `webhook`, which posts hidden `schedule_kind=webhook`. A type whose only schedule kind is `webhook` shows the note `The webhook URL is shown once, when you create the automation.` above the form on create.
- The `Target` section holds the `Acts on` select (`target_kind`), the name rows, the `Labels` text area (`target_labels`) and a note for the environment kind.
- The stack label (`stack_label`) reads `Stack name` when the type acts on Compose and Swarm stacks and `Compose stack name` otherwise.
- The create page offers a type with `administrators_only` to administrators only.
- `number_param(key, label, state, help, minimum, maximum, placeholder)` renders a number input posting `param_<key>`. `choice_select(name, label, options, selected, help, error)` renders a select. `storage_target_param(state, errors, storage_targets, help)` renders the required `param_object_storage_target_id` select of target names, or a notice with an `Add a target` link when there are none.
- `detail_label(subsystem, key)` returns the plain-language name of a key in a run's detail, or an empty string. `_run_region.html` shows it with the key as a `.cell-note.mono` beside it, and shows the bare key when the label is empty. `container-log-exporter` has labels; the other types do not.
- `outcome_badge` and `job_state_badge` are shared with the [Scheduled job pages](Contributing-Frontend-Conventions-Templates-Partials#scheduled-job-pages). A dry run is shown with the `Dry run` badge, `neutral`, in place of an outcome.

## Settings partials

Settings fields post as `param_<name>`. The route keeps only names in the type's parameter model and drops empty values, so an empty field takes the default. A boolean posts a hidden `param_<name>` of `false`, then the checkbox with `true`; the route keeps the last value posted under a name, so an unticked box posts `false`.

| Partial | Fields |
|---|---|
| `_params_container-health-checker.html` | `param_max_restarts` (1 to 20), `param_window_seconds` (300 to 86400), `param_grace_seconds` (0 to 3600), checkbox `param_auto_release`. Imports `number_param`, `checkbox_field` |
| `_params_container-updater.html` | Radio buttons `param_action` (`report` first), number input `param_verify_seconds` (0 to 300), checkbox `param_require_healthy`. For an administrator, also checkbox `param_prune_replaced` and number input `param_prune_after_hours` (1 to 720). Imports `number_param`, `checkbox_field`, `radio_field` |
| `_params_webhook-receiver.html` | Radio buttons `param_action` (`update` or `redeploy`), `param_verify_seconds`, `param_require_healthy`. Imports `number_param`, `checkbox_field`, `radio_field` |
| `_params_container-log-exporter.html` | The `param_object_storage_target_id` select through `storage_target_param`, with help naming `container-logs/` and `service-logs/` in the target's activity log folder. Imports `storage_target_param` |
| `_params_common.html` | `param_max_consecutive_failures` (1 to 100; empty takes the type's default) |

- Types with their own settings partial: `container-health-checker`, `container-log-exporter`, `container-updater`, `stack-restarter`, `webhook-receiver`. A new type adds `_params_<subsystem>.html` and one branch in each of `what_runs_do` and `what_is`.
- The log exporter takes an environment, so `form.html` includes its partial and the common settings, and keeps the `Target` section.
- For a type that takes no environment (`requires_environment` false), `form.html` omits the `Target` section and renders `param_object_storage_target_id` as a `<select>` of the targets passed as `storage_targets` (pairs of id and name), or an `Add a target` notice when there are none. `storage_targets` is filled for every type in `TARGETED_SUBSYSTEMS`, including `container-log-exporter`. `detail.html` shows the target by name from `storage_target`.
- `activity-log-exporter` adds the `File format` select `param_format` (`csv` or `ndjson`, CSV selected unless the stored value is `ndjson`) through `choice_select`, and `param_max_consecutive_failures`.

## Target section

- The `Target` section is a `[data-target-form]` wrapper. Each kind's fields sit in an element with `data-target-section="<kinds>"`, the kinds that use it separated by spaces. `app.js` shows the sections of the chosen `target_kind` and hides and disables the others, so a hidden field is not posted.
- Target names post as repeated `target_name` fields, one per row. Blank rows are dropped; the stored target holds at most 20 names. The rows are `name_cell` inputs inside `fieldset#target-names`, with `Remove` on each row when there is more than one and `Add another target` below the last. Without an `environment_id` the rows are plain inputs with no suggestions.
- `Add another target` and `Remove` are submit buttons named `target_rows` with the value `add` or `remove-<row index>`, with `formnovalidate` and `hx-post` to `automation_rule_targets`, `hx-target="#target-names"`, `hx-swap="outerHTML"` and `hx-include="closest form"`. Without script they post the whole form to the create or save route, which shows the form again with the rows changed and saves nothing.
- Each name row includes `#field-target_kind` and `#field-subsystem` in its suggestion request, so the suggestions follow the chosen kind and type ([Name suggestions](Contributing-Frontend-Conventions-Templates#forms)).
- `.target-preview` in `components.css` lays out the names listed by `target_preview`.

## Confirmations and held containers

- The enable confirmation posts `expected_digest` (hidden, the digest of the automation as shown) and `expected_updated_at`, the automation's last-changed time as shown. A missing or different digest refuses the action. The Run now confirmation posts both.
- The delete confirmation posts the automation's name twice: `expected_name` (hidden, the name shown) and `typed_name` (typed).
- The enable and Run now confirmations render `target_preview(target)` before the `What changes` list. The route supplies `target`, `target_kind` and `stack_kind`; it reads the stack's kind from the stored stack behind the viewer's read access, only for a type that acts on Swarm stacks.
- `run_confirm.html` adds a `Dry run instead` form for a `container-updater` automation whose `action` is `update`. Its help text depends on `target_kind` and `stack_kind`: a service, a Swarm stack, a stack of unknown kind, a Compose stack, or containers.
- `what_runs_do(view, parameters, target_kind, stack_kind)` takes the kind of target the automation names (`container`, `stack`, `service` or `labels`) and, for a stack target, the kind of stack (`compose` or `swarm`; none when the stack is not known). The `container-updater` branch reads `action` from `parameters`:
  - `report` lists the compare-only line and drops the activity-events line.
  - `update` with `target_kind` `service` lists the rolling update, rollback, credential renewal and no-removal lines.
  - `update` with a Swarm stack lists the redeploy, refusal and no-removal lines.
  - Any other `update` lists the recreate, rollback and no-removal lines, and adds the Compose redeploy line when `target_kind` is `stack`. When `stack_kind` is none it also adds the line for a Swarm stack of that name.
- `updates_summary(view)` renders the `Updates` column from the last real run's detail (`mode`, `updated`, `rolled_back`, `refreshed`, `unknown`, `update_available`). It renders `—` for any other type. The column key is `updates` in `RULE_COLUMNS`.
- `Held containers` renders in `detail.html` for a `container-health-checker` automation when the route supplies `holds`. Each row holds a `Release` form posting `csrf_token` to `automation_rule_hold_release`; the button carries the container name as visually hidden text. A held count shows as the `warn` badge `Held N`, and a release count as the `ok` badge `Released N`, from `held_badges(detail)` in `jobs/_parts.html`. The list table shows `Held N` from the rule's held count.

## Automation panel

- Panel forms post `return_to`. The route maps `container:<id>`, `stack:<name>`, `service:<id>` and `swarm_stack:<name>` to the object's page and ignores any other value. `service:<id>` takes a canonical 25-character service id; `swarm_stack:<name>` a Swarm stack name. The quick add form posts it as `object`.
- The panel kind passed to `for_object` is `container`, `stack`, `swarm_stack` or `service`. `swarm_stack` matches automations by the stack's name only, and only for types that act on Swarm stacks; `service` matches an automation by the service's exact name or by the Swarm stack the service belongs to. Environment-wide automations are listed on the container and Compose stack panels only.
- The service and managed Swarm stack pages render the panel after the tab wrapper, so a tab swap does not carry it.
- The panel reads `rules`, `more`, `can_add`, `pause_options`, `quick_add` and `quick_add_help`. When `quick_add` is not empty it renders a `GET` form `Add this <object> to an existing automation` to `automation_rule_quick_add_confirm`, with its button below the list; then `Add this <object> to a new automation` with `Add to new automation`, where `can_add` allows. Both blocks use `.automation-panel__add`.
- `.automation-panel`, `.automation-list`, `.automation-list__item` and `.automation-list__facts` in `components.css` lay out the panel.

## List and run columns

- `RULE_COLUMNS` in `app/web/automation_routes.py` sets the widths of the list: `State` `badge`; `Next run` and `Last run` `time`; `Updates` and `Recent runs` `count`. `Name`, `Environment`, `Target` and `Schedule` have none and share the remaining width, as does `Owner`, which administrators get after `Name`. `Environment`, `Schedule`, `Next run`, `Updates`, `Recent runs` and `Owner` are `optional`; `Updates` and `Recent runs` are also `wide_only` ([Column widths](Contributing-Frontend-Conventions-Styling#column-widths)).
- `RUN_COLUMNS` in `app/web/job_routes.py`, shared by the run history of an automation and of a job, sets `Started` `time`, `Trigger` `short`, `Outcome` `badge` and `Duration` `count`; `Result` has no width. `Trigger` and `Duration` are `optional`.

## See also

- [Partials by feature area](Contributing-Frontend-Conventions-Templates-Partials)
- [Templates](Contributing-Frontend-Conventions-Templates)
- [Frontend conventions](Contributing-Frontend-Conventions)
