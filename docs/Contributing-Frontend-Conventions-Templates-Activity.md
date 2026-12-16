Templates, macros and swap rules of the Activity pages in `templates/activity/`, and the activity panel on object pages. Their macros take event view objects, so they sit beside the pages ([Macros that take view objects](Contributing-Frontend-Conventions-Templates#macros-that-take-view-objects)).

## Templates

| Template | Renders | Macros |
|---|---|---|
| `list.html` | Retention line, filter form and results | Imports `filter_form`, `activity_results` |
| `_filters.html` | The filter form | `filter_form(f, oob=false)`, `moment_field(name, label, value, error)`; imports `choice_select`, `form_field` |
| `_table.html` | The results area and its table | `activity_table(rows, columns, pager)`, `activity_results(rows, columns, pager, export_href, errors)`, `activity_failed(errors, filters)` |
| `detail.html` | One event | Imports from `_parts.html` |
| `_parts.html` | Event vocabulary, imported with context | `state_badge`, `summary_text`, `when`, `actor_cell`, `target_cell`, `environment_cell`, `detail_value` |

| Element | Id |
|---|---|
| Results area: download link and table, or the error summary | `#activity-results` |
| The table, swapped in place by the pager | `#activity-table` |
| The filter form | `#activity-filters` |
| Its submit button | `#activity-apply` |

## Swap rules

The route picks the answer to an HTMX request from the `HX-Target` header:

| `HX-Target` | No field error | A field error |
|---|---|---|
| `activity-table` (the pager) | `activity_table` | `error_summary` |
| Anything else (the filter form) | `activity_results` | `activity_failed` |

- `activity_failed` renders `#activity-results` holding the error summary, then the filter form with `oob` true. The form carries `hx-swap-oob="true"`, so HTMX replaces the form on the page by its id, and the field errors and the values typed appear beside the fields. The results area is swapped by the form's own `hx-target` and `hx-swap="outerHTML"`.
- `oob` is true only in this answer. The form on a full page, and in `activity_results`, renders without it.
- The filter form is a `GET` form with `action` and `hx-get` set to the list. Without script the browser loads the page. `hx-sync="this:replace"` drops a request still running when the form is submitted again.

## Context and classes

- The `filters` context entry holds `values`, `errors`, `size_options`, `size_text`, `more_open`, `categories`, `actor_types`, `results`, `subsystems`, `environment_options` and `list_href`.
- Every cell that shows stored text goes through `visible_text`.
- `.cell-wrap`, `.visible-char`, `.filters__group`, `.activity-list`, `.activity-list__item` and `.activity-list__actor` in `components.css` lay out the pages and the panel.

## Activity panel

- A page route builds the panel for administrators and passes it as `activity_log`: an `ActivityPanel` with `events` and `all_href`, or none. The template includes `activity_panel("Recent activity", activity_log)` when `activity_log` is defined and not none.
- The panel is in the full page of the container, Compose stack, managed Swarm stack and environment pages. A tab swap does not carry it.

## See also

- [Partials by feature area](Contributing-Frontend-Conventions-Templates-Partials)
- [Templates](Contributing-Frontend-Conventions-Templates)
- [Frontend conventions](Contributing-Frontend-Conventions)
