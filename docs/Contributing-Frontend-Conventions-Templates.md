Template layout, shared partials, form conventions, autoescaping, and the context and filters every template receives.

## Partials

Partials are in [`app/templates/partials/`](https://github.com/Sphexi/DockMin/tree/main/app/templates/partials) and are named for what they render, never for the route that returns them. Each file defines one macro of the same name, plus any helper macros listed below. Arguments in the table are required unless marked `optional`.

### Page structure and state

| Partial | Renders | Arguments |
|---|---|---|
| `page_header` | `<h1>`, subtitle, action area | `title`; optional `subtitle`. The `{% call %}` body is the actions |
| `data_table` | Scrollable table with sortable headers, loading line, pagination, empty state | `table_id`, `caption`, `columns`, `pager`; the `{% call %}` body supplies the `<tr>` rows. Optional `empty_title`, `empty_body`, `empty_action_label`, `empty_action_href`, `filtered`, `clear_href`, `region_id` |
| `pagination` | First-page and next-page links with a count summary | `pager`, `table_id`; optional `label`, `region_id` |
| `back_actions` | The back button, then `Back to <kind> <name>` or `Back to <list>` when the page was reached from another object or a list ([Origin](Contributing-Frontend-Conventions-Styling#origin)) | `back_href`, `back_label`; optional `origin` |
| `empty_state` | "Nothing here" panel with an optional call to action | `title`; optional `body`, `action_label`, `action_href` |
| `error_state` | Error panel with `role="alert"`, the `Docker said` block, reference id, retry link | `title`, `message`; optional `request_id`, `retry_href`, `region_id`, `swap` (`outerHTML` default, or `innerHTML`), `region_root` (default true), `engine_detail` |
| `engine_detail` | The `Docker said` block: Engine text in a labelled, focusable `<pre>`; nothing for an empty value. Defines `engine_detail_block(detail)` | `detail` |
| `confirm_targets` | The exact targets of a confirmation: a count line, the names in `.mono` with an optional detail, `and N more not shown` | `targets`, `noun`; optional `more`, `plural` |
| `confirmation_dialog` | `<dialog>` holding a POST form, plus `confirm_button(dialog_id, label, opener_id)`, the link that opens it | `dialog_id`, `title`, `message`, `action`, `confirm_label`; optional `subject`, `hx_target`, `targets`, `noun`, `hidden`, `opener_id` |
| `check_status` | A hidden live status line for an asynchronous check, replaced out of band (`role="status"`, `hx-swap-oob="innerHTML"`) | `status_id`, `text` |
| `toast` | One dismissible notification. `role="alert"` for `warn` and `danger`, `role="status"` for `info` and `ok` | `level`, `message` |
| `list_bar` | The row above a list: results line left, page actions right. Also defines `list_count(total, singular, plural, filtered, oob)` | `summary`; the `{% call %}` body holds the actions |
| `progress_panel` | Long-operation panel that polls itself until a terminal state, with a hidden `role="status"` line for title, state and percentage | `panel_id`, `title`, `state`, `href`; optional `percent`, `detail`, `steps`, `poll_seconds` (default 2) |
| `disclosure` | A collapsed `<details class="panel disclosure">` whose `<summary>` holds the heading. Import with context | `id`, `title`; optional `open`, `level` (`h2` default, `h3` or `h4`) |
| `icon` | One Lucide icon from the vendored sprite, hidden from assistive technology | `name`; optional `extra` (classes such as `icon--sm`) |
| `error_summary` | Alert panel listing form errors | `errors`: a field-to-message mapping, or one message |
| `navigation_counts` | The sidebar list of one environment's pages with counts; re-fetches itself for an administrator. Defines `nav_link(key, icon_name, label, href, active, count)` | `environment`, `active`; optional `pending` |
| `restore_banner` | Notice above the page while the restore gate is not open. `live` gives `role="alert"` for a banner inserted after load | `message`; optional `tone` (default `warn`), `href`, `link_label`, `resume_action`, `csrf_token`, `live` |
| `offline_notice` | The offline answer to an HTMX request: `Offline for a restore`, or `Offline while stored secrets are re-encrypted` when `purpose` is `rekey` | `message`; optional `detail`, `purpose` |

- `progress_panel` carries its polling attributes only while `state` is `queued` or `running`. A terminal state renders no `hx-get`, which stops the poll.
- `disclosure` is closed unless `open` is true or the request's `open` query parameter equals `id`. A route passes `open=true` when the content holds an error or a refusal.
- `data_table` renders the empty and filtered states described under [Empty, loading and error states](Contributing-Frontend-Conventions-Accessibility#empty-loading-and-error-states).
- `ui_kit_table` is the worked example behind the component sample page, not shared vocabulary. The page is served only when `DOCKMIN_DEVELOPMENT_CHECKS` is `true` ([Development checks](Contributing-Code-Standards#development-checks)).
- Feature-area macros are in [Partials by feature area](Contributing-Frontend-Conventions-Templates-Partials).

## Form partials

| Partial | Renders | Arguments |
|---|---|---|
| `form_field` | Label, input, help text, error text, wired `aria-describedby` | `name`, `label`; optional `value`, `error`, `type`, `help`, `required`, `autocomplete` |
| `select_field` | Label and `<select>` over a list of option strings, each shown capitalised | `name`, `label`, `options`; optional `value`, `error`, `help`, `required` |
| `default_submit` | An unseen first submit button that repeats the main action ([Default button](#default-button)) | `label`; optional `name`, `value`, `formaction`, `disabled` |
| `pem_field` | A `<textarea>` for PEM text and a file input `<name>_file` (`.pem`, `.crt`, `.cer`, `.key`) | `name`, `label`, `help`; optional `error` |
| `name_field` | A text input whose `<datalist>` fills with existing object names ([Name suggestions](#name-suggestions)). Also defines `name_cell(name, label, subject, suggest_href, …)`, the same input as one cell of a repeated row | `name`, `label`, `suggest_href`; optional `value`, `error`, `help`, `required`, `placeholder`, `type` (`text` or `search`), `include`, `choices_href` |
| `name_options` | The `<option>` elements of a suggestion answer. Defines `name_options(options)` | `options`: one name, or a list of names and objects with `value` and optional `label` |
| `checkbox_field` | One checkbox with label and help; the value is part of the id, so boxes may share a name | `name`, `label`; optional `value` (default `on`), `checked`, `help`, `error`, `group_error` |
| `radio_field` | One option of a radio group; wrap the group in a `<fieldset>` with a `<legend>` | `name`, `label`, `value`; optional `checked`, `help`, `group_error` |
| `key_value_rows` | Repeatable key and value rows with a blank row in a `<template>`; `Add rows` posts the form back without script. Also defines `cell` and `row`. Import with context | `prefix` (`option` or `label`), `legend`, `subject`, `help`, `count`, `cap`, `values`, `errors`, `submit_href`; optional `key_list` |

## Object and status partials

| Partial | Renders | Arguments |
|---|---|---|
| `badge` | Inline status pill. An empty `label` renders the tone word | `label`; optional `tone` |
| `container_state_badge` | A container's state as a `badge`, then a health badge (`Unhealthy` `danger`, `Health starting` `info`, `Healthy` `ok`). Tones: `running` `ok`, `paused` `info`, `restarting` and `removing` `warn`, `dead` `danger`, other `neutral` | `status`; optional `health` |
| `container_state_label` | The label of a container state: `Created`, `Running`, `Paused`, `Restarting`, `Removing`, `Exited`, `Dead`, `Stopped`; any other value as given | `status` |
| `job_state_badge` | Badge for a scheduled job's state. The label names the state; the tone never carries it alone. An unknown `status` renders as its own text, `neutral` | `status`: `running`, `scheduled`, `on_call`, `paused`, `rule_disabled`, `auto_disabled`, `subsystem_disabled` or `unavailable`; optional `detail`, appended to the label, such as `5 failures` |
| `network_badge` | Badge for a predefined or system network | `label`; optional `kind` (`predefined` or `system`) |
| `users_table` | The user list table (`#users-table`) with `You` on the signed-in user's row | `rows`, `columns`, `pager`, `current_user_id` |
| `object_users` | Containers that use a network or volume, linked, with a note for the remainder. Also defines `users_overflow(more, hidden, noun)` | `rows`, `more`, `hidden`, `total`, `link_base`; optional `empty` (default `Not used`), `suffix`, `origin` |
| `object_links` | `stack_link`, `user_link` and `environment_link` ([Object links](Contributing-Frontend-Conventions-Styling#object-links)). Import with context | `stack_link`: `environment_id`, `kind`, `name`, `links`, `filter_href`. `user_link`: `user_id`, `username`. `environment_link`: `environment_id`, `name`. Optional `origin` |
| `port_list` | Ports as outlined chips (`<ul class="port-list">`), or `empty` as a `.cell-note`. Accepts a string, a sequence of strings, objects with `text`, or Swarm ports. Also defines `port_text(port)` | `items`; optional `empty` (default `None`, the text) |
| `resource_tiles` | A grid of count tiles. Defines `resource_tile(label, count, href=none)` (`—` for a count of `none`) and `resource_links(label, links)` | `label`; the `{% call %}` body holds the tiles |

- `job_state_badge` labels: `Running`, `Scheduled`, `Waits for calls` (`on_call`), `Paused`, `Automation disabled` (`rule_disabled`), `Disabled after` (`Disabled after failures` without `detail`), `Subsystem disabled`, `Not available`.

## Panel partials

| Partial | Renders | Arguments |
|---|---|---|
| `automation_panel` | The automation acting on one object: each rule's schedule, state, next run, last outcome, `Pause` or `Resume`, and add forms where allowed. No heading: the Automation tab supplies it. Import with context | `panel`, `add_href`, `return_to`; optional `environment_id` |
| `activity_panel` | The newest events of one object: time (linked), action, actor, result, and an `All activity` link. Heading id `activity-heading`. Import with context | `title`, `panel` (`events`, `all_href`) |
| `stack_logs` | The Logs tab of a Compose stack, a managed Swarm stack and a Swarm namespace ([Stack logs tab](Contributing-Frontend-Conventions-Templates-Partials#stack-logs-tab)). Also defines `log_error(message, field_id)` and `member_count(count, noun)` | `logs`, built by `logs_tab_context` |
| `stack_variable_row`, `stack_variable_reveal_form`, `stack_variable_revealed` | The masked, password-form and revealed states of one secret variable row ([Revealed values](Contributing-Frontend-Conventions-Templates-Partials#revealed-values)) | `variable`, `environment_id`, `stack_kind`, `stack_name`, `row_id`, `reveal_href`, `row_href`, `back_href`; optional `error`, `revealed`, `window_expires_at`, `reveals_left` |

- `automation_panel` reads `rules`, `more`, `can_add`, `pause_options`, `quick_add` and `quick_add_help` from `panel`. A rule of another user renders without name, target or link.
- When `quick_add` is not empty the panel renders a `GET` form `Add this <object> to an existing automation` to `automation_rule_quick_add_confirm`, with its button below the list; then `Add this <object> to a new automation` with `Add to new automation`, where `can_add` allows. Both blocks use `.automation-panel__add`.
- `return_to` is `container:<id>`, `stack:<name>`, `service:<id>` or `swarm_stack:<name>`; the quick add form posts it as `object`. `environment_id` builds the links to a stack's or a service's Automation tab in the help lines; without it the Compose line carries no link and the Swarm task line is not shown.

## Macros that take view objects

The partials directory is exercised with plain strings, so a macro that needs a `ControlView`, a `TeamView` or a `TokenView` cannot live there. It sits beside its page instead, in a file whose name starts with an underscore:

- `auth/_forms.html`, `access/_panel.html`, `teams/_tables.html`, `tokens/_table.html`
- `swarm/_parts.html`, `swarm/services/_detail.html`
- `jobs/_parts.html`, `jobs/_table.html`, `jobs/_runs.html`, `jobs/_subsystems.html`
- `automation/_parts.html`, `automation/_table.html`, `automation/_runs.html`, `automation/_fields.html`
- `containers/_confirm.html`, `containers/_batch.html`, `stacks/_confirm.html`, `networks/_attach.html`
- `restore/_banner.html`, `app_templates/_table.html`, `app_templates/_panel.html`

A route answers an htmx request for one of these macros with `render_fragment(request, template_name, macro_name, **arguments)`, which is `render_partial` with the template named explicitly. `render_partial` is `render_fragment` for `partials/<name>.html`.

## Forms

### Form pages

| Rule | Value |
|---|---|
| Columns | A `.create-form` page is one column. Sections are never laid side by side |
| Section width | At most `--size-form-column` (`60rem`) |
| Wide sections | A section holding `.field--wide`, `.field__input--code`, a repeat group for mounts, ports, stack variables or service files, or a `.data-table__scroll` takes the width of the page |
| Section order | New automation: Name, Schedule, Target, Settings, then the buttons |
| Other forms | `.form` is at most `30rem` wide; `.form--wide` at most `--size-form` (`48rem`) |

### Default button

Enter in a field presses the first submit button of the form.

- A form whose first submit button is not its main action starts with `default_submit`, after the hidden inputs. `Add rows` is a submit button, so every form with repeat rows needs it.
- It takes the label, `name`, `value`, `formaction` and disabled state of the main button. It is hidden from sight, from `Tab` and from screen readers, and works without script.
- The main button carries `btn--primary` or `btn--danger`. `tests/web/test_default_submit.py` checks every rendered form and every template.

### Name suggestions

A name field fills its `<datalist>` with names of existing objects while the user types. The input stays a plain text input: without script, or when no suggestion arrives, the user types the whole name.

| Element | Value |
|---|---|
| Wrapper | `.suggest` on `name_field` and `name_cell`, holding the input (`list="suggest-<name>"`) and an empty `<datalist id="suggest-<name>">` |
| Request | `hx-get` to the suggestion route with `field=<input name>` appended, `hx-trigger="keyup changed delay:250ms from:find input"`, `hx-include="find input"` plus the selectors in `include`, `hx-target="find datalist"`, `hx-swap="innerHTML"`, `hx-sync="this:replace"`, `hx-push-url="false"` |
| Answer | `<option>` elements from `name_options`, `Cache-Control: no-store` |

| Kind | Scope |
|---|---|
| `containers`, `images`, `volumes`, `networks`, `stacks`, `services`, `configs`, `secrets`, `rule-targets` | One environment |
| `users`, `grantees` | Instance-wide; an empty answer to a standard user |

| Query parameter | Behaviour |
|---|---|
| `field` | The name of the query parameter that holds the typed text, matching `[A-Za-z0-9_-]{1,64}`. The typed parameter must appear exactly once; otherwise the answer is empty |
| `stack_kind` | `stacks` only: `compose`, `swarm` or `any` (default). Any other value suggests no stack |
| `subsystem`, `target_kind` | `rule-targets` only: the automation type and the target kind (`container`, `stack` or `service`). The type must offer the kind; otherwise the answer is empty |

| Item | Behaviour |
|---|---|
| Who | Any signed-in user |
| Matching | The typed text, trimmed, is a case-insensitive prefix. Empty text, or text over 512 characters, answers empty |
| Size | At most 20 options, sorted ignoring case, each name once. A Compose and a Swarm stack whose names differ only in case appear once |
| Source | The names the caller's own list page shows. An object the caller cannot see, a missing object, an unreachable host and a refused read all answer empty, so no answer tells them apart |
| Labels | `volumes`: `read-only` for a volume the caller cannot write. `grantees`: `user` or `team`, users first |
| In flight | One read per user and kind. A later request cancels the earlier one, which answers empty |

### Disclosures

A `<details>` section opened and closed by its heading. It works without script.

| Rule | Value |
|---|---|
| Macro | `disclosure(id, title, open, level)` |
| Closed on load | Unless the content holds an error or a refusal, or the request carries `?open={id}` |
| After an action | A redirect that must leave one open appends `?open={id}#{id}` |
| Content | The form is unchanged inside it. A hidden field, such as `expected_digest`, is still submitted |
| Used for | The Access section of an environment and of a group; the save form and the remove control of every Access tab; `Effective access` on the container list and the container Access tab |

## Form rows

A field is `.field` holding, in this order, `.field__head` (the label, then the help text), the control, and `.field__error`. The `form_field`, `select_field`, `pem_field` and `key_value_rows` macros emit this structure; a hand-written field follows it.

| Container | Layout |
|---|---|
| `.create-section__body`, `.filters`, `.filters__group`, `.filters__labels`, `.form-pair`, `.address-grid` | A grid with several fields to a row. Each `.field` spans three rows of the container's grid (`grid-row: span 3`, `grid-template-rows: subgrid`): head, control, error |

The controls of one row share a top edge, whatever help or error text sits above them.

| Rule | Value |
|---|---|
| First child | In a multi-column container, the first child of a `.field` is `.field__head` |
| Row gap | `--field-row-gap` (`--space-4`) is the padding below each field. Other children of `.create-section__body` and `.filters` take it as a bottom margin |
| Actions | `.filters > .form__actions` ends the grid, on the control row of the last column |
| Error | `.field__error` below the control; `data-invalid` on the `.field` |

## Autoescaping

Autoescaping is on and `|safe` appears nowhere in the templates. Undefined names are an error: the environment uses `StrictUndefined`, so a typo in a variable name fails the render rather than rendering an empty string.

**Do not apply `|safe` to any of these.** All are attacker-influenced and contain whatever the Docker host, a remote daemon or a template catalogue returns:

- Container, image, network, volume, stack, and service names
- Image tags, digests, and registry references
- Environment names, labels, and Compose project names
- Daemon error text, Compose CLI output, and container logs
- Template catalogue text
- Anything from a user-submitted form

Where HTML must be built into an attribute, it is serialised and escaped rather than trusted. `base.html` writes its `hx-headers` value as `{{ {csrf_header: csrf_token}|tojson|forceescape }}`.

A value that ends up in a class name or a `data-` attribute passes through the `choice()` global, which fails the render on anything outside its allowlist. This keeps free text out of those positions even if escaping were bypassed.

| Argument | Allowed values |
|---|---|
| `badge(tone=…)`, `restore_banner(tone=…)` | `neutral`, `ok`, `warn`, `danger`, `info` |
| `toast(level=…)` | `info`, `ok`, `warn`, `danger` |
| `form_field(type=…)` | `text`, `email`, `url`, `number`, `search`, `tel`, `password` |
| `name_field(type=…)` | `text`, `search` |
| `error_state(swap=…)` | `outerHTML`, `innerHTML` |
| `progress_panel(state=…)` | `queued`, `running`, `succeeded`, `failed` |

`confirmation_dialog` is imported with context, because the form inside it reads `csrf_token` from the template context.

```jinja
{% from "partials/confirmation_dialog.html" import confirm_button, confirmation_dialog with context %}
```

## Template context and filters

Every template receives these, derived from the request alone, without any route passing them:

| Name | Value |
|---|---|
| `request` | The Starlette request |
| `principal` | The authenticated user, or `None` |
| `csrf_token` | This request's token |
| `theme` | `light`, `dark`, or `None` |
| `flashes` | The verified `Flash` objects (`level`, `message`) this request carries; at most 3 |
| `product_version` | Installed package version, or `dev` |
| `compose_version` | Detected Compose CLI version, or `None` |
| `nav_environments`, `nav_environment`, `nav_environment_remembered`, `nav_counts_pending`, `nav_key` | The sidebar data ([Page shell](Contributing-Frontend-Conventions-Styling#page-shell)) |
| `origin`, `origin_ref` | The resolved origin of the page, or `None`; its canonical reference, or `None` |

Globals: `static_path(path)`, `route_path(name, **params)`, `with_origin(href, ref)`, `require_pager(value)`, `choice(value, allowed)`, `csrf_header`.

Filters are defined in [`app/web/filters.py`](https://github.com/Sphexi/DockMin/blob/main/app/web/filters.py) and [`app/services/template_markup.py`](https://github.com/Sphexi/DockMin/blob/main/app/services/template_markup.py):

| Filter | Input | Output |
|---|---|---|
| `timestamp` | `datetime`, epoch seconds, ISO 8601 string, `None`; `seconds=true` adds seconds | `2026-01-30 14:05 UTC`; `—` for `None` or an unparseable value |
| `timestamp_iso` | The same | ISO 8601 for a `<time datetime>` attribute; empty string on failure |
| `filesize` | Byte count or `None` | Binary units, e.g. `4.7 MiB`; `—` for `None` or a negative value |
| `duration` | `timedelta`, seconds, or `None` | Largest two non-zero units, e.g. `2h 5m`; `—` for `None` |
| `relative_age` | The same as `timestamp` | How long ago, e.g. `2 min ago`; `just now` under a minute; `—` for `None` or an unparseable value |
| `visible_text` | Any value; `None` is empty text | Escaped markup in which each character of category `Cc`, `Cf`, `Cs`, `Zl` or `Zp` is a `<span class="visible-char">U+XXXX</span>`, so a bidirectional override, line break or control character in stored text cannot reorder or hide what follows it |
| `catalogue_markup` | Template catalogue text, or `None` | The allowed formatting as safe markup ([Template pages](Contributing-Frontend-Conventions-Templates-Partials#template-pages)) |
| `catalogue_text` | Template catalogue text, or `None` | Plain text with tags removed and whitespace collapsed |

- `visible_text` and `catalogue_markup` are the only filters that return markup. `visible_text` builds it from escaped text and a fixed span; `catalogue_markup` builds it from escaped text and a fixed set of tags.
- A filter in `filters.py` never raises on a malformed value. One bad timestamp renders a dash rather than failing the page.

## Subpages

| Page | Covers |
|---|---|
| [Partials by feature area](Contributing-Frontend-Conventions-Templates-Partials) | Stack, job, backup, notification, template, environment and image pages; the Automation and Activity pages are on their own subpages |

## See also

- [Frontend conventions](Contributing-Frontend-Conventions)
- [Accessibility conventions](Contributing-Frontend-Conventions-Accessibility)
- [Styling conventions](Contributing-Frontend-Conventions-Styling)
