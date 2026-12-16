Templates and macros of each feature area, and the conventions they share.

## Stack pages

Compose and Swarm stack pages share their form, validation and job parts. A Swarm template imports the Compose macro; it does not copy it.

| Shared | Where | Used by |
|---|---|---|
| Compose file box, variable rows, file rows | `stacks/_form.html` (`compose_block`, `variables_block`, `files_block`, `file_row`) | `swarm/stacks/_form.html` (`swarm_stack_form`) |
| Code editor around a stack file textarea | `data-code-editor` in `compose_block`, `file_row` and `stacks/file_form.html`; `.code-editor` in `components.css` | Both kinds |
| Files tab, use list | `stacks/_files.html` (`files_tab`, `file_uses`) | `stacks/_detail.html`, `swarm/stacks/_managed.html` |
| Build contexts section | `stacks/_contexts.html` (`contexts_section`); `stacks/context_remove_confirm.html` | `stacks/_detail.html` |
| Add, edit and remove one file | `stacks/file_form.html`, `stacks/file_remove_confirm.html`, rendered with `swarm` true or false | Both kinds |
| Restart confirmation | `stacks/restart_confirm.html` with `restart_form` in `stacks/_confirm.html` | Compose stacks |
| File form reading, refusal state | `app/web/stack_file_pages.py` | The Compose and Swarm stack routers |
| Service table, validation result | `stacks/_validation.html` (`service_table`, `validation_result`, `goto_line`) | `swarm/stacks/_validation.html` (`swarm_validation_result`) |
| Status chips, banners, credential selects, Compose output block | `stacks/_parts.html` (`changed_chip`, `last_operation`, `origin_text`, `compose_banner`, `busy_note`, `credential_choices`, `stderr_block`) | Both kinds |
| Leftovers and dismissal: summary line, linked object lists, `Dismissed` state, `Dismiss` and `Restore` forms, the line that counts hidden entries | `stacks/_parts.html` (`leftover_summary`, `leftover_links`, `dismissal_state`, `dismiss_form`, `restore_form`, `dismissed_line`) | `stacks/_tables.html` (`unmanaged_section`), `swarm/stacks/list.html`, `swarm/stacks/_detail.html` |
| Secret variable rows | `partials/stack_variable_row.html`, `partials/stack_variable_reveal_form.html`, `partials/stack_variable_revealed.html`; the no-script page `stacks/variable_reveal.html` | `stacks/_detail.html` and `swarm/stacks/_managed.html` (the Variables tab), `app/web/stack_variable_routes.py` |
| Reveal and dismissal routes | `app/web/stack_variable_routes.py`, `app/web/stack_dismissal_routes.py` | Both kinds |
| Job page | `stacks/job.html` with `stack_job_progress`; `swarm/stacks/job.html` with `swarm_job_progress` in `swarm/stacks/_job.html` | One per kind; each reads only the job and route names, because it is also rendered as each stream event. `job_problems` in `stacks/_parts.html` lists a refusal's reasons for both |
| Form reading, variable rows, problem mapping, credential offers, job stream frames | `app/web/stack_pages.py` | The Compose and Swarm stack routers |


- A variable row of the editor never carries the value of a secret variable. A stored secret renders an empty field with the placeholder `Set. Leave empty to keep it.` No stack template context carries a secret variable's value. The Variables tab shows a secret as its mask and carries a value only in the answer to a reveal.
- A file row never carries the content of a secret file. A stored secret file renders an empty field with the same placeholder.
- A job stream belongs to one kind of stack; its page and stream are not found on the other kind's path.
- A file name in a path is constrained to the file name grammar; a name outside it is not found, for every role, before anything is read. `-` cannot begin a name, so `files/-/new` never matches a file.
- The Files tab (`?tab=files`) lists each file with where the documents name it. A reader sees the content of a plain file and `Set` for a secret file. Add, Edit and Remove are shown to writers only.
- The Restart action (a link to `…/restart`) is shown to writers while the stack's recorded status is Running or Partly running, and not on the stack dockmin runs in.

## Import reviews

| Macro | Where | Renders |
|---|---|---|
| `integrity_fact(review)` | `partials/archive_integrity.html` | The `Integrity` value of the archive facts |
| `integrity_alerts(review, contents, advice="")` | `partials/archive_integrity.html` | The alerts for an archive that is unprotected, not yet verified, or whose volume data its passphrase does not cover. `contents` lists what is not verified |

The stack and container import reviews use both. `review` carries `integrity`, `volume_data_covered` and `format_version`.

## Revealed values

A secret variable's value reaches the page only in the answer to one reveal request ([Reveal a secret variable](Usage-Stacks-Variables-and-Files#reveal-a-secret-variable)).

| Rule | Value |
|---|---|
| One row per answer | Every answer to a reveal or masked-row request is one `<tr id="variable-row-{id}">`: the masked row, the password form or the revealed row. It replaces the row it came from (`hx-target="#variable-row-{id}"`, `hx-swap="outerHTML"`, `hx-push-url="false"`) |
| Refusals are rows | An htmx refusal is the masked row, its message in a `.field__error` with `role="alert"`, at the real status; `app.js` swaps an HTML error answer (400 or more). Without htmx it is the problem page, or the reveal page |
| Fields | The form posts `csrf_token`, `expected_name` and, on the password form, `password`. `hx-sync="this:drop"` and `hx-disabled-elt` stop a second submit |
| No cache | Every answer is sent with `Cache-Control: no-store` (`fragment_response`, `page_response`) |
| Timed hide, server | The revealed row holds an element with `hx-trigger="load delay:60s"` that requests the masked row |
| Timed hide, client | The value is the text of an element carrying `data-revealed`. `app.js` replaces it with 16 `•` characters 60 seconds after it appears, and on `pagehide`. Nothing else holds the value |
| History | `base.html` sets `historyCacheSize` to `0` in its `htmx-config`, so no snapshot of a page that shows a value is kept for back navigation. `historyRestoreAsHxRequest` is `false` |
| Focus | The password field and `Hide` carry `data-autofocus`; `Reveal` carries `data-focus-return`. When a swap replaces the row that held focus, the first element in the replacement with either attribute takes focus |
| Template context | Only the object the reveal route passes: a `RevealedValue`, read with `reveal()` in the revealed row. It prints as `<redacted>` anywhere else |
| Without script | The form posts to the same route and the answer is the page `stacks/variable_reveal.html`. `Cancel` and the masked-row route redirect to the Variables tab |

## Code editor

| Element | Behaviour |
|---|---|
| `textarea[data-code-editor]` | Stays the form field. Script wraps it in `.code-editor`, sets `wrap="off"`, and adds an `aria-hidden` gutter (`.code-editor__gutter`, one number per line, no pointer events, Tab not captured) and a non-live status line (`.code-editor__status`) reading `Line N, column M` |
| `a[data-goto-line]` | Emitted by `goto_line` in `stacks/_validation.html`: `href` is `#` and the textarea's id, the attribute the 1-based line. Script puts the caret at that line and focuses the field; without script the link goes to the field |
| Without script | The textarea is rendered and posted as before, with no gutter and no status line |

A refusal found by the pre-check (a YAML syntax error, a repeated key or a refused construct) carries a line. A restricted option of the resolved file carries one when its path is spelled out in the text.

## Access panel

`access/_panel.html` is the ownership and access panel every controlled object page embeds. It takes a control and a resource key, never a container-shaped object, and is imported with context.

```jinja
{{ access_panel(panel.control, panel.key, panel.names, panel.digest, save_action, remove_action, values=values, fields=fields) }}
```

| Argument | Content |
|---|---|
| `control` | A `ControlView`, or none when the object has no control |
| `resource` (`panel.key`) | The `ResourceKey`; for a stack, `resource_id` is its name |
| `names` | `GranteeNames`: the names of the users and teams the control grants, by id |
| `digest` | `control_digest` of the control as shown. A refused form re-renders under the digest it submitted |
| `save_action`, `remove_action` | The URLs the forms post to |
| `values` | The refused submission to show again, or none to show the saved control. Keys: `visibility`, `access_level`, `owner_name`, `owner_user_id`, `owner_name_shown`, `keep_user_ids`, `keep_team_ids`, `add_users`, `add_teams` |
| `fields` | Field name to message from a `ValidationFailed`. The key `resource` carries a refusal that belongs to no field and renders as `That change was refused` |

- Posted fields: `csrf_token` and `expected_digest` (save form and remove dialog); `visibility` (`restricted`, `public` or `administrators_only`); `access_level` (`read` or `write`); `owner_name` (a username, empty for no owner); hidden `owner_user_id` and `owner_name_shown` (what the page showed); repeated `keep_user_ids` and `keep_team_ids`, one checked box per existing grant; `add_users` (usernames separated by commas or new lines, at most 50); `add_teams` (team names separated by new lines, at most 50).
- Behaviour of the fields: [Access control](Usage-Access-Control#access-panel).
- Every save and remove route fetches its panel through its own query service, then calls `apply_access` or `remove_access` in [`app/web/object_pages.py`](https://github.com/Sphexi/DockMin/blob/main/app/web/object_pages.py). Both return an `AccessRefusal` for a `ValidationFailed` and none on success; the route renders the refusal or redirects with `ACCESS_SAVED` or `ACCESS_REMOVED`.

## Stack logs tab

`partials/stack_logs.html` renders the Logs tab of a Compose stack, a managed Swarm stack and a Swarm namespace. Its context comes from `logs_tab_context` in `app/web/stack_log_routes.py`; the three stack routes pass it as `logs` when `tab=logs`. Behaviour of the tab: [Stack logs](Usage-Stacks-Deploy#stack-logs).

| Element | Behaviour |
|---|---|
| Root | `[data-log-view]` with `data-log-labelled`, `data-log-subject="stack"`, `data-log-stream` and `data-log-download`. Script binds the same log view as the container Logs tab |
| Form | A GET form (`[data-log-form]`) to the stack page with hidden `tab=logs` and `recent=1`. Without script the browser loads the page |
| Services group | `<fieldset class="choice-group">`, legend `Services`, one `checkbox_field("services", name, name, checked)` per service. Rendered only when there is more than one service. The boxes share the name `services` |
| Script and `services` | The stream and download URLs carry one `services` parameter per ticked box, and none when every box is ticked |
| Member lines | `.log-members` holds `Reading N containers.`, `N containers not shown.` (hidden), `N more containers are not shown; filter by service.` (over the cap) and `N containers could not be read.` Swarm stacks say services |
| Notices | `[data-log-notice]`: the text of each `notice` event, joined, hidden until one arrives. A notice is also written to `[data-log-announce]` |
| Recent lines | `[data-log-static]`: `Show recent lines`, or the tail read for `recent=1`, in `.log-output--static`. Hidden by script |
| Downloads | `Download text` (`[data-log-download-link]`) and `Download NDJSON` (`[data-log-download-ndjson]`), each with the form's values and `format` |
| States | No members: `This stack has no container to read logs from.` None readable: `You can read the logs of none of this stack's containers.` A host failure: `error_state` with the failure's title and a retry link |

The page status follows `logs_status`: a form error, the failure's own status for a refused read, else success.

## Scheduled job pages

The Jobs pages are in `templates/jobs/`. Their macros take job and run view objects, so they sit beside the pages.

| Template | Renders | Macros |
|---|---|---|
| `list.html`, `_table.html` | Job list with the subsystem filter; table swapped in place (`#jobs-table`) | `jobs_table(rows, columns, pager, filtered)` |
| `detail.html`, `_runs.html` | Job facts, actions, run history (`#runs-table`) | `runs_table(rows, columns, pager)` |
| `run.html`, `_run_region.html` | One run. The region (`#run-region`) polls itself every 2 seconds while the run is unfinished, with `aria-busy` and a hidden `role="status"` line | `run_region(view, row, detail, finished, region_href)` |
| `run_confirm.html`, `enable_confirm.html`, `subsystem_confirm.html` | Confirmations for run now, enable and the subsystem switch. They change nothing | — |

- `job_state` wraps `job_state_badge`, adds the `until <time>` and `N failures` details and shows `unscheduled` as a `warn` badge, `Nothing scheduled`.
- `trigger_label` maps `schedule` to `On schedule`, `catch_up` to `Catch-up`, `queued` to `Queued`, `manual` to `Run now`, `dry_run` to `Dry run` and `webhook` to `Webhook call`.
- `outcome_badge` tones: `success` `ok`, `partial` and `interrupted` `warn`, `failure` `danger`, `skipped` `neutral`, in progress `info`. `_parts.html` also holds `trigger_label`, `job_state`, `job_name`, `job_target` and `held_badges`.
- `JOB_COLUMNS` in `app/web/job_routes.py` sets the job list widths and optional columns. Run history uses `RUN_COLUMNS` ([Automation pages](Contributing-Frontend-Conventions-Templates-Automation#list-and-run-columns)).
- Every action is a form post with `csrf_token` and `data-submit-once`. `.job-actions` in `components.css` lays out the action blocks.

## Backup, restore and object storage pages

The pages are in `templates/backups/`, `templates/object_storage/` and `templates/restore/`. Their macros take view objects, so they sit beside the pages.

| Template | Renders | Macros |
|---|---|---|
| `backups/list.html`, `_table.html` | Download form, link to the scheduled-backup rules, records (`#backups-table`) | `backups_table(rows, columns, pager, targets)` |
| `object_storage/list.html`, `_table.html` | Target list (`#targets-table`) | `targets_table(rows, columns, pager)` |
| `object_storage/form.html` | Create and edit. Multipart, for the CA file | Imports `form_field`, `checkbox_field`, `pem_field` |
| `object_storage/detail.html`, `_checks.html` | Settings, warnings, connection test (swapped into `#object-storage-test`), rules | `target_test_result(checks, error, note)` |
| `restore/index.html` | Begin form, or the state of the restore in progress with upload and cancel forms | — |
| `restore/remote.html` | `Archives in object storage`, newest first, with `Refresh list` and `Back to the restore`; error state `The archives could not be listed` | — |
| `restore/fetching.html`, `_fetch.html` | `Fetching the archive`: a progress panel (`#restore-fetch`) polling `restore_review` every 2 seconds, with `Refresh status` and `Cancel the restore` | `fetch_progress(status)` |
| `restore/progress.html`, `_progress.html` | Steps and outcome (`#restore-progress`) | `restore_progress(progress, labels, paused, can_resume, page=false)` |
| `restore/_banner.html`, `restore/offline.html` | The banner for the gate's current state (import with context); the offline page | `gate_banner(live=false)` |

- `base.html` wraps `gate_banner()` in `<div id="restore-banner">` on every page. The banner comes from `request.app.state.runtime.restore_gate`: `engaged` links administrators to the restore page, `swapping` to the progress page, `failed` shows no link and the `danger` tone, and an open gate with automation paused shows a `Resume automation` form.
- `restore_progress` polls itself with `hx-trigger="every 2s"` while the outcome is `running`; a finished restore renders without `hx-get`, which stops the poll.
- The polled fragment of a finished restore also carries `<div id="restore-banner" hx-swap-oob="true">` holding `gate_banner(true)`, so the banner changes without navigation. `restore/progress.html` passes `page=true`, which omits that copy from the full page.
- The upload form on `restore/index.html` is `multipart/form-data`. The hidden `csrf_token` input comes before the file input; the route reads the token from the first part ([Upload](Administration-Backups-Restore#upload)).
- The key field on `restore/review.html` is `type="password"`, `autocomplete="off"`, and is never rendered back.
- The target form never renders the secret or the certificate text. CSS shows a `tls-warning` panel while `verify_tls` is unchecked.
- Forms carry `data-submit-once`.

## Notification pages

The pages are in `templates/notifications/`. They are for administrators; a standard user does not find any of them.

| Template | Renders | Macros |
|---|---|---|
| `list.html` | Channel table (name, kind, state, event types, last success, last error) and the `Link base URL` form | Imports `badge`, `empty_state`, `form_field` |
| `new.html` | The kinds, as a list of links to `?kind=` | — |
| `form.html` | Create and edit. Hidden `kind`, and on edit `expected_updated_at`. Carries `data-submit-once` | Imports `channel_field` |
| `_fields.html` | One input of the form from a `FieldSpec` | `channel_field(item, state, errors, stored)`, `choice_input`, `text_area` |
| `detail.html`, `_test.html` | Settings, delivery state, the test and its result | `channel_test_result(result)` |
| `subscriptions.html` | Event type checkboxes (`event_type`), scope radios (`environment_scope`), environment checkboxes (`environment_id`) | Imports `checkbox_field`, `radio_field` |

- A secret field is `type="password"` with `autocomplete="new-password"` and never carries a value. Help text: `Set. Leave blank to keep it.` or `Not set. It is stored encrypted and never shown again.` An optional stored secret adds the checkbox `clear_<field>` (`Remove the stored <field>`).
- The channel page reports a set secret as its mask with the note `Set. Shown masked only.`, or `Not set.` When the key cannot open the secrets, there is no mask and the page reads `Set. It is never shown.` ([Secrets](Administration-Notifications#secrets)).
- The test form carries `hx-post`, `hx-target="#notification-test"`, `hx-swap="outerHTML"`, `hx-sync="this:drop"` and `hx-disabled-elt`. `channel_test_result` always renders `#notification-test` and a `check_status` line `notification-test-status`, so a swap and the first load share one target.
- Warnings about a channel (`http`, internal address) render as `.panel--notice` with `role="note"`.

## Template pages

The pages are in `templates/app_templates/`. Every signed-in user can open them; a template marked administrator-only is offered to administrators only.

| Template | Renders | Macros |
|---|---|---|
| `list.html`, `_table.html` | Search (`q`, at most 200 characters), `Category` and `Catalogue` filters, `Apply filter`, `Reset`, a `Template catalogues` link for administrators; table `#templates-table` | `templates_table(rows, columns, pager, filtered)`; imports `list_bar`, `list_count` |
| `detail.html` | One template: description, `Note`, `What it sets`, ports, volumes, environment variables, labels, administrator-only settings, and the environments where the viewer can create from it, with `Create container` and `Create stack` links carrying `?template=` | — |
| `_panel.html` | The `From the template` notice on the container and stack create forms | `template_panel(panel, intro)` |

- Catalogue text reaches a page only through `catalogue_markup` (description and note) and `catalogue_text` (the one-line summary).
- `catalogue_markup` keeps `b`, `strong`, `i`, `em`, `p`, `ul`, `ol`, `li`, `code` and `pre`; renders `h1` to `h6` as bold text followed by a line break; keeps an `a` whose `href` is an absolute `http` or `https` URL of at most 2048 characters, with `target="_blank" rel="noopener noreferrer nofollow"`; drops every other attribute and tag. `script`, `style`, `iframe`, `object`, `embed`, `template`, `noscript`, `svg`, `math`, `form`, `select` and `textarea` are dropped with their content.
- Both filters remove control, format, surrogate and line-separator characters other than newline, carriage return and tab, and cut the input at 10,000 characters. `catalogue_markup` also caps the output at 40,000 characters and the nesting at 16 levels. `catalogue_text` returns the text with tags removed, entities decoded and whitespace collapsed.

## Environment pages

| Macro | Arguments |
|---|---|
| `connection_test_result(report, level)` | `level` is the heading element, `h2` or `h3` (default `h3`). `environments/form.html` passes `h2` |
| `environment_overview(overview, environment)` | `environments/_overview.html`, imported with context. The cards, then the stack grid and container table when the host was read; otherwise a `Stacks and containers` panel with a `role="status"` line. `overview` is an `OverviewData` from [`app/services/environment_overview.py`](https://github.com/Sphexi/DockMin/blob/main/app/services/environment_overview.py) |
| `stat_cards(cards)` | `<ul class="stat-cards" aria-label="Environment summary">`. Each card is `<li class="stat-card" data-card="{key}">`; `stat-card--single` when it has one figure |
| `stat_figure(card, figure, headline)` | One `<a class="stat-figure">` per figure: a hidden `{card label}: `, the value and the label. The first figure is the headline. A count reads `N`, `N / M` or `—`; a time reads the time or `Never` |
| `stack_grid(overview, environment_id)`, `container_table(overview, environment_id)` | The two sections under the cards |
| `stack_state(state)`, `card_href(link)` | A stack's state badge (`running` `ok`, `partly running` `warn`, `stopped` `neutral`, `Unknown` `warn`); the path and query of a `CardLink` built from its route name |

A macro that draws a heading on pages of different depth takes `level`, so a page never skips a heading level.

- The environment page lays out `Host`, `Status` and `Engine` in `.facts-row`, then `environment_overview`, then the sections that follow.
- Cards have the keys `stacks`, `containers`, `health`, `updates` and `automation`. Each figure links by route name and query, so no template builds a URL.
- `container_table` is a `table table--fixed` with `data-min="40"` and `data-optional="2 3"`, no sort links and no pager. `Stack` and `Image` are hidden below `40rem`.
- The environment list shows the `Add your first environment` panel while no environment exists. Its state is `present` (a `Test and add` form for the local Docker socket), `no_access` (the socket is mounted and cannot be opened; the panel shows the `--group-add` argument), `absent` (no socket is mounted; the panel shows the `-v` argument) or a path that is not a socket. `Add another kind of environment` follows in every state.

## Image pages

The image list templates are in the `templates/images` directory; their macros are in `_parts.html`.

| Macro | Renders |
|---|---|
| `reference_list(references, hidden, environment_id, empty, href)` | One item per reference: the text, linked to `href` when given, the binding state, then `stored_update` |
| `stored_update(reference)` | The stored update status: `update_badge(reference.update_state)` and `checked <time>`; `Not checked` when `update_state` is empty or `not_bound` |
| `update_badge(state)` | The badge for an update state |
| `transfer_progress(progress, running, label)` | The bar, the `role="status"` summary line and the layer table of one pull or push. Used by the image transfer page and, per image, by the stack job pages |
| `results_summary(total, filtered, oob=false, disk_href=none)` (`_tables.html`) | The `#results-summary` line. On a full page `disk_href` adds an empty `<span id="image-disk-total">` that loads the total with `hx-get`. With `oob` the line carries `<span id="image-disk-total" hx-preserve>` instead, so a table swap keeps the loaded figure and issues no request |
| `image_disk_total(total)` (`_tables.html`) | The fragment the disk-usage route returns: `<span id="image-disk-total">{size} for all images on this host.</span>`, or nothing when `total` is none |

- `update_state` and `update_checked_at` come from the stored status ([Results](Usage-Images-Update-Checks#results)).
- The disk-usage route answers `Cache-Control: no-store`, and an empty fragment on any read failure.

## Subpages

| Page | Covers |
|---|---|
| [Automation pages](Contributing-Frontend-Conventions-Templates-Automation) | `templates/automation/`: templates, settings partials, target section, confirmations, panel, columns |
| [Activity pages](Contributing-Frontend-Conventions-Templates-Activity) | `templates/activity/`: templates, swap rules, filter context, activity panel |

## See also

- [Templates](Contributing-Frontend-Conventions-Templates)
- [Frontend conventions](Contributing-Frontend-Conventions)
- [Accessibility conventions](Contributing-Frontend-Conventions-Accessibility)
