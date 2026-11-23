The page shell, navigation context, design tokens, theme, pagination, sorting and column layout.

## Page shell

`base.html` renders the top bar, the sidebar ([`_sidebar.html`](https://github.com/Sphexi/DockMin/blob/main/app/templates/_sidebar.html)) and the page. Signed out, there is no sidebar and no user menu.

| Part | Contents |
|---|---|
| Top bar | Menu button (narrow viewports), brand, breadcrumbs, theme toggle, user menu (`Account`, `API tokens`, `Sign out`) |
| Sidebar | `Environments` group (`All environments`, and `Groups` and `Tags` for administrators); the environment switcher and the current environment's pages; `Operations` (`Automation`, `Templates`); `Teams and users`; `Administration`; `UI kit` when development checks are on |
| Footer | Product version and Compose CLI version, below the page |

| Sidebar item | Shown to |
|---|---|
| `All environments`, the environment pages, `Automation`, `Templates`, `Teams` | Every signed-in user |
| `Groups`, `Tags`, `Users`, Swarm `Nodes`, and the `Administration` group: `Jobs`, `Activity`, `Registries`, `Template catalogues`, `Object storage`, `Backups`, `Certificate`, `Notifications`, `Encryption`, `Instance` (in that order) | Administrators |
| `Swarm` section | An environment of type `swarm` |

Sidebar data:

| Name | Value |
|---|---|
| `nav_environments` | The environments the caller may see, by name, at most 100: `id`, `name`, `status`, `connection` |
| `nav_environment` | The environment named by the route's `environment_id`, when the caller may see it. On a page with no `environment_id`, the [remembered environment](#remembered-environment) when there is one. Otherwise `None`. Adds `engine_version`, `is_swarm` and `counts` |
| `nav_environment_remembered` | `True` when `nav_environment` is the remembered environment, not the page's own. No sidebar item of the environment is marked current then |
| `nav_counts_pending` | `True` when a snapshot refresh is pending for the environment; the counts list then also reloads on `load` ([Sidebar counts](#sidebar-counts)) |
| `counts` | `containers`, `images`, `volumes`, `networks`, `stacks`, `services`, `nodes` from the stored snapshot; any may be `None`. `None` for a standard user |
| `nav_key` | The current sidebar item, from the route name by `navigation_key()` in [`app/web/nav_keys.py`](https://github.com/Sphexi/DockMin/blob/main/app/web/nav_keys.py); the first matching prefix wins. Empty for a page outside the sidebar |

- `resolve_navigation()` in [`app/web/sidebar.py`](https://github.com/Sphexi/DockMin/blob/main/app/web/sidebar.py) loads the sidebar data for a full page from stored records only. An htmx fragment, an API request, a bearer request and a WebSocket load none. No host is contacted.
- Groups are `<details>` elements; the server opens the group that holds the current page. `nav.js` remembers the groups a user opens or closes in `localStorage` (`dockmin.nav.open`), opens the sidebar as a drawer below `48rem`, shows the switcher's filter box, and closes open menus on Escape or an outside click.

## Remembered environment

The sidebar keeps showing the last environment on pages that belong to none.

| Item | Value |
|---|---|
| Stored | With the user's sign-in, as `nav_environment_id`. A second sign-in of the same user has its own |
| Written | By `resolve_navigation()` after a full page whose route has an `environment_id` the caller may see, when it differs from the stored one. Fragments, API, bearer and WebSocket requests write nothing; a failed write is dropped |
| Shown | On a full page whose route has no `environment_id`: the switcher names the remembered environment, with its status and links. Administrators see its counts. The links carry no current marker |
| Visibility | The caller must still be able to see it, by the rule of the environment gate ([Access](Usage-Environments#access)) |
| Forgotten | On a page with no `environment_id`, when the caller can no longer see it: the stored value is cleared. When the environment is deleted: the database clears it. When the sign-in ends: it goes with it |
| Replaced | By the environment of any later page that names one the caller may see |
| Not remembered | An environment the caller cannot see, or that does not exist |

## Breadcrumbs

`base.html` builds the crumbs from the sidebar key (`nav_key`) and three variables a page template sets at its top level. The resource name and the link to its list come from the maps beside `nav_labels` in `base.html`.

| Variable | Value |
|---|---|
| `crumb_object` | The object's name. Rendered as text, escaped |
| `crumb_object_href` | The object's page. Without it the object crumb is plain text |
| `crumb_page` | The page title, for a page under an object or a create page |

| Page | Crumbs, in order |
|---|---|
| List | Environments, the environment, the resource (current). Outside an environment: the resource alone |
| Object page | The list's crumbs with the resource linked to its list, then the object (current) |
| Page under an object | Resource (link), object (link to `crumb_object_href`), `crumb_page` (current) |
| Create page | Resource (link), `crumb_page` (current) |
| Environment page | Environments, the environment (current). With `crumb_page`: the environment (link), `crumb_page` (current) |

## Origin

An object page reached from another object's page, or from a list, shows a second button beside its own back button: `Back to <kind> <name>` for an object, `Back to <list>` for a list.

| Rule | Value |
|---|---|
| Parameter | `from=<kind>:<environment id>:<key>`, at most 320 characters. Anything else is no origin |
| Object kinds | `stack`, `container`, `service`, `config`, `secret`, `network`, `volume` and `image`, keyed by environment id. `automation`, `activity`, `environment` and `team` use `-` for the environment and a row id for the key |
| List kind | `list:<environment id>:<list>` for `containers`, `images`, `volumes`, `networks`, `services`, `configs` and `secrets`; `list:-:<list>` for `automation`, `templates`, `jobs`, `activity` and `backups`. Resolves when the viewer may see the environment; Swarm lists need a Swarm environment; `jobs`, `activity` and `backups` need an administrator |
| Same target | No second button when the origin's `href` equals the page's own back button |
| Resolution | Per request, under the viewer's access, by [`app/services/origins.py`](https://github.com/Sphexi/DockMin/blob/main/app/services/origins.py). An object the viewer cannot read, a missing one, an unparseable value, a failed host read and a read over 2 seconds give no button |
| Rendering | The label and `href` come from the object that was read. The parameter is never rendered or echoed, and no value of it can produce an off-site or arbitrary path |
| Route | Adds `dependencies=[RequestOrigin]` from [`app/web/origins.py`](https://github.com/Sphexi/DockMin/blob/main/app/web/origins.py) to a detail route. Templates receive `origin` and `origin_ref` ([Template context and filters](Contributing-Frontend-Conventions-Templates#template-context-and-filters)) |
| Button | The page header calls `back_actions(back_href, back_label, origin)` |
| Carrying it on a link | `with_origin(href, ref)` appends `from` to an internal path. `ref` is the page's own `'<kind>:<environment id>:<key>'`, `list_origin(list, environment_id)` on a list page, or `origin_ref` for a tab link. An unusable `ref` or a non-internal `href` returns `href` unchanged |
| Tabs, forms, chain | Tab links and tab refresh triggers carry `origin_ref`, never the received text. A form does not post `from`, and a redirect after a post does not carry it. Only the immediate origin is kept |
| Links that carry it | Only links to a page that shows `back_actions` |

## Object links

A table cell or fact whose value names an object links to that object's page when one exists and the viewer may open it, and carries the page it sits on as `from`.

| Value | Target | Otherwise |
|---|---|---|
| Stack of a container, volume or network | Compose stack page when the project is a managed stack the viewer may read; Swarm stack page on a Swarm environment when the viewer may read the namespace | The list filtered by `stack` |
| Stack of a service, config or secret | Swarm stack page when the viewer may read the namespace | The service list filtered by `stack` |
| Image of a container | Image page, by the container's image id | The image list filtered by the reference; a bare id is text |
| Volume mounted by a container | Volume page, when the viewer may open it through its own control or as an administrator | Text |
| User: automation owner, activity actor, team member, environment grantee | User page, administrators only | Text; a deleted actor is `User <id>` |
| Environment: automation, job, activity | Environment page, when the viewer may see it | Text |
| Activity target | The target's page, by the rules of the event page, without the existence check; a stack only when it is managed, looked up once per environment | Text |
| Object storage target of a backup | Target page | `Target deleted` |
| Catalogue of a template | Catalogue page, administrators only | Text |

| Item | Value |
|---|---|
| Macros | `stack_link`, `user_link` and `environment_link` in `partials/object_links.html`; import with context |
| Stack links | The route passes `stack_links`, from `stack_links(request, actor, environment_id, refs)` in [`app/web/stack_links.py`](https://github.com/Sphexi/DockMin/blob/main/app/web/stack_links.py), keyed `<kind>:<name>`. Rows carry `stack` and `stack_kind`; Compose is read before Swarm. Nothing is read from the host, and at most 500 names are looked up per page |
| Macro arguments | A row or table macro takes `stack_links=none`; with none every stack cell is the filter link |

## Sidebar counts

The navigation counts route renders the `navigation_counts` partial for one environment, taking `active` (a nav key; an unknown key is treated as empty).

| Item | Value |
|---|---|
| Shown to | Administrators. Anyone else receives an empty answer; a standard user's sidebar carries no counts |
| Unknown environment | Not found |
| Wait | Up to 10 s for a refresh already pending for the environment; the route never starts one. `Cache-Control: no-store` |
| Reload triggers | The browser event `counts-changed` on `body`; the `load` event when the page is rendered while a refresh is pending |
| Swap | The list replaces itself (`outerHTML`); a newer request replaces one in flight (`hx-sync="this:replace"`) |

| Source of `counts-changed` | When |
|---|---|
| Response header `HX-Trigger` | A non-GET htmx request answered successfully after an audited mutation of the environment committed during the request. Merged with any trigger the response already carries. Not added to an `HX-Redirect` answer |
| Script | An image transfer or stack operation page, when the job ends |

## Icons

| Item | Value |
|---|---|
| Set | Lucide, as one SVG sprite: `static/vendor/lucide/sprite.svg`, symbol ids `i-<name>` |
| Macro | `icon(name, extra="")` in `partials/icon.html`; import it with context. The icon is `aria-hidden`; the control carries the name |
| Adding an icon | Copy the `<symbol>` of `icons/<name>.svg` from the `lucide-static` package of the same version into the sprite, with the attributes of the existing symbols |

## Favicon

| Item | Value |
|---|---|
| File | `static/icons/favicon.svg`: the Lucide `container` glyph, stroked in the accent colour. A `prefers-color-scheme: dark` rule inside the file switches to the dark accent. The file holds its own colour values, outside `tokens.css` |
| Link | `<link rel="icon">` in `base.html` |
| Legacy address | A request for `favicon.ico` is redirected to the SVG. No sign-in is needed, and the setup gate does not redirect it |

## Design tokens

[`app/static/css/tokens.css`](https://github.com/Sphexi/DockMin/blob/main/app/static/css/tokens.css) is the only stylesheet containing a colour value. Component rules in `base.css` and `components.css` reference custom properties and nothing else: no hex literal, no `rgb()`, no `hsl()`, and no `prefers-color-scheme` branch.

Tokens cover colour, spacing (`--space-1` … `--space-8`), radius, font stacks, the type scale, weights, line heights, sizes, border and focus widths, motion duration, and two elevation shadows.

Three blocks define the palette, and adding a colour means adding it to all three:

| Block | Applies when |
|---|---|
| `:root` | Always: the light values |
| `[data-theme="dark"]` | The user chose dark |
| `@media (prefers-color-scheme: dark) { :root:not([data-theme]) }` | No choice stored, OS prefers dark |

The second and third blocks hold identical values. A token present in only one of them gives a theme that is correct in one path and broken in the other. Non-colour tokens are theme-independent and are declared once, in the second `:root` block.

- The terminal's ANSI colours are tokens in all three blocks (`--color-terminal-*`). `.terminal-frame` maps them to `--terminal-*`, which `terminal.js` reads through `getComputedStyle`.
- Chart colours are `--color-chart-1` to `--color-chart-4` and the plot grid `--color-chart-grid`, in all three blocks. `.stats-slot--1` to `.stats-slot--4` set `color` to a series colour; the SVG strokes and fills use `currentcolor`. `.stats-slot--0`, the memory limit, uses `--color-border-strong`.

| Pair | Minimum contrast |
|---|---|
| Body, muted, link, field and table text on the surface it sits on | 4.5:1 |
| Button and badge text on its fill, every tone | 4.5:1 |
| Terminal text colours on the terminal background, both themes | 4.5:1 |
| Input borders, control outlines and the focus ring against the adjacent surface | 3:1 |
| A status fill that carries no text of its own | 3:1 |
| A chart series colour against the surface | 3:1 |

## Theme

The server decides the theme; script only changes it afterwards.

1. `requested_theme()` in [`app/web/theme.py`](https://github.com/Sphexi/DockMin/blob/main/app/web/theme.py) reads the `dockmin_theme` cookie and returns `light`, `dark`, or `None`. Any other value is treated as `None`.
2. `base.html` emits `data-theme="…"` on `<html>` when a choice is stored, and no attribute when it is not.
3. With no attribute, the `prefers-color-scheme` block supplies the dark palette. The OS default is resolved in CSS, not on the server, and needs no script.
4. The toggle button is `hidden` in the markup and unhidden by `app.js`. Its text is constant (`Dark theme`) and `aria-pressed` carries the state. Clicking it rewrites `data-theme` on `<html>`, updates `aria-pressed` and stores the choice in the cookie for a year.

First paint is correct: the attribute is in the HTML the server sent. Nothing about the theme runs before paint.

## Pagination

`data_table` and `pagination` pass their `pager` argument through the `require_pager()` global, which raises `TypeError` unless the value is a `PageView`; the render fails rather than producing an unpaginated table.

`PageView` is defined in [`app/web/pagination.py`](https://github.com/Sphexi/DockMin/blob/main/app/web/pagination.py) and built from a repository `Page`:

```python
pager = PageView.of(
    page, base_path="/containers", limit=limit, cursor=cursor, sort=sort, direction=direction
)
```

| Field | Meaning |
|---|---|
| `base_path` | Same-origin absolute path every link is built from |
| `limit` | Page size, 1 to `MAX_PAGE_SIZE` (500) |
| `item_count` | Rows on this page |
| `cursor` / `next_cursor` | Opaque keyset tokens; `next_cursor` is `None` on the last page |
| `sort`, `direction` | Active column key and `asc` or `desc` |
| `params` | Filter pairs reattached to every link, so paging never drops a filter |

- Construction validates the limit range, that `base_path` is absolute and not protocol-relative, that `item_count` is not negative, that `direction` is one of the two values, and that both cursors decode. An invalid pager fails at construction, not in the template.
- Templates read links and ARIA state off the object (`first_href`, `next_href`, `sort_href(key)`, `aria_sort(key)`, `is_empty`, `has_next`, `is_first_page`) and build no URL themselves. `sort_href` drops the cursor; a cursor encodes a position in the previous ordering.
- Columns are `Column(key, label, sortable=False, numeric=False, optional=False, width=None, wide_only=False)`. Mark a column sortable only when the list's service declares a sort key of that name ([Sortable columns](#sortable-columns)). `optional` and `wide_only` are described under [Narrow viewports](Contributing-Frontend-Conventions-Accessibility#narrow-viewports). `width` is one of the names in [Column widths](#column-widths).
- A route over a repository `Page` that accepts a cursor catches `InvalidCursorError` and `TypeError` and refuses the request; a cursor minted under a different ordering compares a string against a number. Sortable object lists refuse it through `Ordering`.

## Sortable columns

A sortable column header is a link; the ordering is applied by the service, never by the template or the router.

| Item | Convention |
|---|---|
| Key table | Each list's service declares `LIST_ORDER`, a `ListOrder` (`app/services/list_order.py`), beside its default `_order`: `keys` maps a column key to `text_key(...)` or `number_key(...)`; `default` names a text key; `unsorted_empty` is the value for an entry with none under the default key |
| Tie-break | `name`, `row_id` and `entry_id` of the `ListOrder` |
| Ties | Case-folded name, then `row_id`, then `entry_id`, all in the sort direction |
| Key helpers | `text_key` (case-folded text), `number_key` (whole numbers), `moment_key` (a time as microseconds for `number_key`), `rank_key(order)` (a value's place in `order`; None for any other) |
| Empty values | A key function returns None for no value. It sorts below every other value: first ascending, last descending |
| Request | `Ordering.resolve(LIST_ORDER, sort, direction)` raises `ValidationFailed` keyed `sort` or `dir`. `ordering.position(cursor)` raises it keyed `cursor` |
| Where it runs | After the visibility filter and the list's own filters, before the page cap: `ordering.window(entries, position, size)` returns the page, the number of entries and the next cursor |
| Cursor | A named sort mints `[{key}.{dir}:{value}, row id]`; an unsorted request mints `[{folded name}, row id]`. A cursor of the other form, with another key or direction, or of the wrong type is `ValidationFailed` keyed `cursor` |
| Route | Takes `sort: SortParam` and `direction: DirectionParam` (query name `dir`) from `app/web/sorting.py`, passes them to the service, and builds `PageView(sort=..., direction=...)` from `view_sort(sort, direction, refused)`, which drops a refused value |
| Columns | `Column(key, label, sortable=True)` with `key` equal to a key of `LIST_ORDER` |
| Refusal | A refused `sort`, `dir` or cursor renders the list's own error as a bad request, as a refused filter does |
| Compose stacks | The repository sorts in SQL on a plain `NOT NULL` column and takes `descending`; the service retags the cursor at its boundary. Only the name column is sortable |
| Swarm stacks | No cursor; the service orders the one page of at most 500 rows |

- `sort_href(key)` opens page one and toggles direction on the active column; `aria_sort(key)` reads `none`, `ascending` or `descending`. The mark is `.sort-link__mark`.
- The `Clear filters` link of an empty filtered table keeps `sort` and `dir`.

### The `sort_fields` partial

`partials/sort_fields.html` defines `sort_fields(sort, direction, oob=false)`: a `<div id="sort-fields" hidden>` holding hidden inputs `sort` and `dir` while a sort is active, empty otherwise.

- It sits inside the list's filter form, so submitting a filter sends the active sort and opens page one.
- With `oob=true` it adds `hx-swap-oob="true"`. The results macro of each list renders it out of band, so the form follows the sort after a header click.

### Swarm stack results region

`swarm/stacks/list.html` wraps `stacks_results(...)` from `swarm/stacks/_tables.html` in `<div id="stacks-results">`.

| Item | Behaviour |
|---|---|
| htmx request | `fragment_response(request, LIST_TABLES, "stacks_results", ..., oob=True)`. The macro renders the count (`list_count`) and `sort_fields` out of band, then the notices and the table |
| Full page | The same macro without `oob`, inside the div |
| Table | `data_table(..., region_id="stacks-results")`, so sort links carry `hx-target="#stacks-results"` and `hx-swap="innerHTML"` |
| Failure | `error_state(..., region_id="stacks-results", swap="innerHTML")` |
| Filter form | `hx-get` to the list, `hx-target="#stacks-results"`, `hx-swap="innerHTML"`, `hx-push-url="true"` |

## Range selection

`app/static/js/app.js` registers `initRangeSelection()`: one delegated `click` listener and one `mousedown` listener on `document`. No markup carries a hook.

| Item | Behaviour |
|---|---|
| Boxes in scope | An `<input type="checkbox">` that has a form owner (`input.form`, set by nesting or by the `form` attribute), sits inside a `<td>`, and is named `container`, `image`, `volume`, `id`, `stack` or `object` |
| Adding a list | Add its checkbox name to `RANGE_NAMES` and give the box a form owner. Nothing else responds |
| Group | The checkboxes of the form owner with the same `name`, in document order |
| Anchor | The last in-scope box clicked, kept per form owner and name. Used only while it is in the document and has the same form owner |
| Range | A click with `event.shiftKey` and `event.detail > 0` on a box other than the anchor. A keyboard click has `detail` 0, so it never starts a range |
| Effect | Every enabled box from the anchor to the clicked box, both included, takes the clicked box's `checked`. Disabled boxes are skipped. Each changed box dispatches bubbling `input` and `change` events |
| Label and text | A click on a box's label counts as a click on the box. `mousedown` calls `preventDefault()` for a Shift-click on a box or its label, so the text between the rows is not selected |
| Swaps | A swap that replaces the table removes the anchor, so the next Shift-click is a plain click and a range never spans pages |
| Without script | Each box is an ordinary checkbox |

## Column widths

A column with a width keeps it in every render of the table; a column without one takes the remaining space.

| `width` | Class on `<col>` | Token | Value |
|---|---|---|---|
| `select` | `col--select` | `--col-select` | `2.75rem` |
| `badge` | `col--badge` | `--col-badge` | `8rem` |
| `time` | `col--time` | `--col-time` | `9.75rem` |
| `count` | `col--count` | `--col-count` | `6rem` |
| `short` | `col--short` | `--col-short` | `7rem` |
| `medium` | `col--medium` | `--col-medium` | `12rem` |
| `names` | `col--names` | `--col-names` | `16rem` |
| `actions` | `col--actions` | `--col-actions` | `8.5rem` |
| `actions-wide` | `col--actions-wide` | `--col-actions-wide` | `15rem` |
| `actions-row` | `col--actions-row` | `--col-actions-row` | `26rem`; `28rem` with a coarse pointer |

| Item | Behaviour |
|---|---|
| Fixed table | `data_table` renders `table--fixed` when any column has a width. A column keyed `select` takes `select` without declaring it |
| `<colgroup>` | One `<col>` per column, with the class of its width, or none |
| `data-min` | The widths added up (7.5rem for a column without one, nothing for `wide_only`), rounded up to a multiple of 4. The stylesheet sets `min-inline-size` for each multiple from 28 to 100, between `40rem` and `90rem`; below it the table scrolls |
| Wider than `40rem` | `table-layout: fixed`, the `.col--*` widths apply and a cell breaks anywhere in a long word (`overflow-wrap: anywhere`) |
| `40rem` and narrower | The table lays out automatically and its optional columns are hidden |
| Headers | Never wrap: `.table thead th` is `white-space: nowrap` at every width |
| Row actions | `actions-row` holds the container list's full set of row buttons on one line. In other fixed tables `.row-actions` wraps inside its column |
| Listed names | A cell holding several object names or values is `<ul class="chip-list">` (`mono` for references); each `<li>` is an outlined chip like `port-chip`. A chip breaks only when its name is longer than the whole cell |
| Medium and names | `medium` caps a single-name column such as `Stack` or `Subnets`; `names` sizes a `Used by` column of chips |
| Invalid width | `Column` raises `ValueError` |
| Tokens | `--col-*` are in `tokens.css`; the `rem` values in `data_table.html` mirror them and only size `data-min` |

A hand-written table uses the same classes and `data-min`.

## List bar

`list_bar` lays out the row above a list: the results line, then the page's actions.

| Item | Behaviour |
|---|---|
| Markup | `<div class="list-bar">` holding the summary and `<div class="list-bar__actions">` with the `{% call %}` body. The actions are right-aligned and wrap with the summary |
| `list_count` | The results line for a list whose page keeps none: `<p id="results-summary" class="results-summary" role="status">`, reading `N <singular>` or `N <plural>` (singular plus `s` by default), then `match these filters` when `filtered`. Ends with a full stop; empty for no total |
| Out-of-band update | `oob=true` adds `hx-swap-oob="innerHTML"`, so a table fragment also replaces the text of the line on the page |
| Lists with their own line | Containers, images, volumes, networks, stacks and the Swarm service and object lists render `results_summary(…)` with the same id and class |

## See also

- [Frontend conventions](Contributing-Frontend-Conventions)
- [Templates](Contributing-Frontend-Conventions-Templates)
- [Accessibility conventions](Contributing-Frontend-Conventions-Accessibility)
