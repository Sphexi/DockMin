Server-rendered Jinja2 templates, HTMX for in-place updates, plain CSS and JavaScript. No build step, no bundler, no framework.

## Full page or fragment

A route returns a full page or a fragment, chosen by `is_htmx_request()` in [`app/web/templating.py`](https://github.com/Sphexi/DockMin/blob/main/app/web/templating.py).

| Caller | Request headers | Helper | Returns |
|---|---|---|---|
| HTMX element request | `HX-Request: true`, neither `HX-Boosted: true` nor `HX-History-Restore-Request: true` | `render_partial()` | A bare fragment |
| Browser navigation | Neither `HX-Request` nor the two headers above | `render_page()` | A full page extending `base.html` |
| HTMX boosted navigation | `HX-Request: true` and `HX-Boosted: true` | `render_page()` | A full page |
| HTMX history restore | `HX-Request: true` and `HX-History-Restore-Request: true` | `render_page()` | A full page |

A boosted navigation is a whole-page load whose body HTMX extracts, so it takes the page branch. Both forms share one URL, so both carry `Vary: HX-Request`.

```python
if is_htmx_request(request):
    return render_partial(request, "progress_panel", panel_id="pull", title=title, ...)
return render_page(request, "stacks.html", {"stacks": stacks})
```

| Helper | Context is passed as | Template resolved |
|---|---|---|
| `render_page(request, name, context)` | A dict | `templates/<name>` |
| `render_partial(request, name, **arguments)` | Keyword arguments to the macro | The macro `name` in `templates/partials/<name>.html` |
| `render_fragment(request, template_name, macro_name, **arguments)` | Keyword arguments to the macro | The macro `macro_name` in `templates/<template_name>`; `template_name` is a constant of the calling route |

- `render_partial` requires the macro name and the file stem to match, and the name to match `[a-z][a-z0-9_]*`. A file defining several macros can be rendered through `render_partial` only by the one that shares its file name; the others are imported from a template.
- With `DOCKMIN_DEVELOPMENT_CHECKS` on, templates are recompiled and static file versions are re-read as files change. Otherwise both are read once at startup.

## Targets and swaps

`hx-get`, `hx-post`, `hx-target`, `hx-swap`, `hx-trigger` and `hx-push-url` are written in the template. JavaScript sets no HTMX attribute, and issues an HTMX request only to repeat a poll that a hidden tab skipped ([Polls](#polls)); [`app/static/js/app.js`](https://github.com/Sphexi/DockMin/blob/main/app/static/js/app.js) otherwise only reads them: `hx-trigger` to tell a poll (`every …`) or a background refresh from what the user asked for, and `hx-swap` to tell whether an error would replace its region.

- Script opens the stats, log, job and image transfer event streams (`EventSource`) and the terminal WebSocket, and makes one `fetch` to read why a log stream was refused. Every other request is made by HTMX or by the browser.
- A response may carry an element with `hx-swap-oob="true"`. HTMX replaces the element with the same id on the page, in addition to the swap into the request's target. The Activity filter form uses this to show field errors.
- Filter forms have an id and trigger on a submit and on a change of a select or checkbox, never on a change of a text field, so Enter issues one request. The Activity filter form triggers on submit only.
- `hx-sync="this:replace"` drops a request still running when the form is submitted again.

```jinja
<form id="container-filters" method="get" action="{{ list_href }}" hx-get="{{ list_href }}" hx-target="#containers-results" hx-swap="innerHTML"
      hx-push-url="true" hx-trigger="submit, change from:(#container-filters select, #container-filters input[type=checkbox])" hx-sync="this:replace">
```

Every element carrying an HTMX attribute also carries the plain equivalent: `href` on a link, `method` and `action` on a form. The same control works with JavaScript disabled.

```jinja
<a class="sort-link" href="{{ pager.sort_href(column.key) }}"
   hx-get="{{ pager.sort_href(column.key) }}" hx-target="#{{ table_id }}"
   hx-swap="outerHTML" hx-push-url="true">{{ column.label }}</a>
```

- A list whose HTMX answer is its whole results element (`<kind>s-results`: notices, the table and the controls below it) passes `region_id` to `data_table`. Its sort and page links then carry `hx-target="#<kind>s-results"` and `hx-swap="innerHTML"`, so each answer replaces the region instead of nesting inside it.
- URLs come from the `route_path()` global for routes and the `static_path()` global for assets. `static_path()` appends the file's modification time as a `?v=` query, so a changed asset is not served from cache.
- Files under `/static` of 1 KiB or more are sent with gzip to a client that accepts it. Pages, fragments and event streams are never compressed.

## Polls

- A region polls with `hx-trigger="every <n>s"` on the region itself. Its final state renders without `hx-get`, which stops the poll.
- `app.js` skips a poll that comes due while the tab is hidden, and makes each skipped poll once when the tab is shown. A stopped poll stays stopped.
- The give-up time of the restart and update pages is extended to 10 seconds after the tab is shown.
- A failed poll: [Failed requests](Contributing-Frontend-Conventions-Accessibility#failed-requests).

## CSRF

| Request | Carrier | Declared in |
|---|---|---|
| Any HTMX request | `X-CSRF-Token` header | `hx-headers` on `<body>` in [`base.html`](https://github.com/Sphexi/DockMin/blob/main/app/templates/base.html), inherited by every descendant |
| A plain form POST | Hidden input named `csrf_token` | The form itself |

A form that can be submitted without JavaScript needs the hidden input as well as the inherited header.

```jinja
<form method="post" action="{{ route_path('<route-name>') }}">
  <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
```

- The token is a 256-bit URL-safe string in the CSRF cookie ([Cookies](Reference-Security#cookies)). Script never reads it; it reaches the page through the template context. The cookie is set only on a request that minted a token.
- Names and the header constant are in [`app/web/csrf.py`](https://github.com/Sphexi/DockMin/blob/main/app/web/csrf.py). `enforce_csrf` is an application-wide dependency. A mutating request without the cookie's token, or from another origin, is refused with `403` (`StalePage` or `OriginRefused`), each with [its own copy](Contributing-Frontend-Conventions-Accessibility#error-copy).

| Exemption | Reason |
|---|---|
| A bearer request to the JSON surface | It carries no cookie |
| The restore archive upload | Streamed body. The route verifies the token from the first multipart part, with the same cookie and Origin checks, before it stores the first file byte. Exempt from the request body cap. Keyed on the exact method and path (`STREAMED_UPLOAD_ROUTES`) |
| The stack build-context upload | Streamed body, verified as the restore upload is. Has its own body cap and total deadline in place of the request body cap and timeout. Keyed on the path pattern |

## No inline code

| Prohibited | Where behaviour goes instead |
|---|---|
| `<script>` with a body | `app/static/js/app.js`, loaded with `defer`; page-specific script in its own file, loaded from [`head_extra`](#page-specific-assets) |
| `onclick=`, `onsubmit=`, any `on*` attribute | A delegated listener in `app.js`, keyed on a `data-` attribute |
| `style=` | A class in `components.css` |

- Elements are addressed from script by `data-` attribute, never by a selector that encodes layout. The hooks are listed in [Data hooks](#data-hooks) and the sections after it.
- The HTMX configuration in `base.html` sets `allowEval: false`, `allowScriptTags: false`, `selfRequestsOnly: true` and `includeIndicatorStyles: false`, so HTMX neither evaluates strings, nor runs script arriving in swapped content, nor generates inline style.
- Every response carries a `Content-Security-Policy` header ([Security headers](Reference-Deployment#security-headers)). Its `script-src` and `style-src` are `'self'`, with no `unsafe-inline`, `unsafe-eval`, nonce or hash. A template or script that adds an inline handler, an inline script, a `style` attribute or a `<style>` element is blocked by the browser and logs a console violation.
- The terminal page is sent with a second policy, the default plus one allowance: `style-src-elem` adds `'unsafe-inline'`, for the `<style>` elements xterm.js creates at run time. `connect-src 'self'` in the default policy admits the same-origin terminal WebSocket.
- A route selects the terminal policy with `use_policy(request, "terminal")`. No other page loads xterm.js.

## Page-specific assets

`base.html` defines an empty `head_extra` block at the end of `<head>`, after `app.js` and `nav.js`. A page loads assets that no other page needs by overriding it.

```jinja
{% block head_extra %}
<script src="{{ static_path('js/terminal.js') }}" defer></script>
{% endblock %}
```

| Page | Loads from `head_extra` |
|---|---|
| `containers/terminal.html` | `vendor/xterm/xterm.css`, `vendor/xterm/xterm.js`, `vendor/xterm/addon-fit.js`, `js/terminal.js` |
| `containers/terminal_form.html` | `js/terminal.js` |

Scripts load with `defer`, so they run in document order after parsing and after `app.js`.

## Vendored libraries

Third-party files are served from `app/static/vendor/`. Each script and stylesheet is loaded with a Subresource Integrity hash (`integrity="sha384-…"`) of the vendored file itself. Update the hash in the template whenever the file changes.

| Library | Version | Directory | Loaded on |
|---|---|---|---|
| htmx | 2.0.11 | `vendor/htmx/` | Every page, from `base.html` |
| xterm.js | 5.5.0 | `vendor/xterm/` | The terminal page only |
| xterm.js fit addon (`addon-fit`) | 0.10.0 | `vendor/xterm/` | The terminal page only |
| Lucide icons | 1.66.0 | `vendor/lucide/` | Every page, referenced by `<use>` from `partials/icon.html` |

- The licence files of xterm.js and its fit addon are in `vendor/xterm/`.
- The Lucide sprite is an SVG image, not a script, so it has no integrity hash. Its licence is `vendor/lucide/LICENSE`.
- The comments above the tags in `base.html` and `containers/terminal.html` record the npm tarball integrity the files were taken from.

## Data hooks

Script finds elements by `data-` attribute. A hook marked "CSS" is read by the stylesheet, not by script.

| Hook | Element | Behaviour |
|---|---|---|
| `data-theme-toggle` | Theme button | Unhidden by script; switches the theme and sets `aria-pressed` |
| `data-dialog-open`, `data-dialog-close`, `data-confirm-dialog` | Dialog opener link, closer, dialog | Opens and closes the native `<dialog>`; returns focus to the opener |
| `data-dialog-return` | Inline dialog; the id of an element | That element takes focus when the dialog closes |
| `data-toast`, `data-toast-close`, `data-toast-message` | Notification, dismiss button, text | The button dismisses the notification |
| `data-autofocus` | Any focusable element | The first one inside a swapped element takes focus after the swap settles |
| `data-focus-return` | The control that opens a swapped-in state, such as `Reveal` | After a swap replaces the focused element, the first element in the replacement with `data-autofocus` or `data-focus-return` takes focus |
| `data-revealed` | Element holding a revealed secret value | Its text becomes 16 `•` characters after 60 seconds and on `pagehide` |
| `data-optional`, `data-wide`, `data-min` | `<table>`; column positions or minimum width | CSS: hides optional columns below `40rem`, wide-only columns at `90rem` and narrower; sets the minimum width |
| `data-target-form`, `data-target-section` | The automation form's `Target` section and each group of fields; the kinds that use it | Shows the sections of the chosen `target_kind`, hides and disables the others |
| `data-code-editor` | `<textarea>` of a stack file | Adds a line-number gutter and a line and column status |
| `data-goto-line` | `<a>` whose `href` is `#` and a textarea id; a 1-based line | Puts the caret at that line, scrolls it into view and focuses the field |
| `data-submit-once` | `<form>` | Disables the submit buttons after submission; restored on return from the back-forward cache |
| `data-command-fill` | Terminal form button; a command | Copies the value into the command field |
| `data-quick-commands` | Container of those buttons | Hidden until script runs |
| `data-nojs-only` | Wrapper of a control that works only without script. Never put it on a `.btn` | Hidden once `html[data-enhanced]` is set ([Progressive enhancement](#progressive-enhancement)) |

## Job page hooks

Used by the image transfer page and the Compose and Swarm stack operation pages. The page carries `data-job-stream` and the controls only while the job runs.

| Hook | Element | Behaviour |
|---|---|---|
| `data-job-stream` | Running job panel; the event stream URL | Script opens the stream while the page is visible and removes the attribute when the job ends |
| `data-job-body` | Rendered state | Replaced by each event |
| `data-job-status` | Status line | Set from the stream state; hidden when the job ends |
| `data-job-refresh` | `Refresh status` link | Hidden while the stream is open; shown when it stops for good; hidden when the job ends |
| `data-job-cancel` | Cancel form, image transfer pages only | Hidden when the job ends |

## Logs tab hooks

| Hook | Element | Behaviour |
|---|---|---|
| `data-log-view` | Root | Binds the log view |
| `data-log-stream`, `data-log-download` | Root | Event stream and download URLs |
| `data-log-running` | Root | `true` or `false`: whether the container ran, or whether the service has desired tasks |
| `data-log-labelled` | Root | Each line begins with a label (task or service); script shows the first word as a label |
| `data-log-subject` | Root | `container` (default), `service` or `stack`: the noun in the status line when a followed stream ends |
| `data-log-invalid` | Root | Form failed validation; no stream is opened |
| `data-log-form` | Selection form | Submitting reads again instead of navigating |
| `data-log-controls` | Follow, line budget, `Jump to latest` | Hidden until script runs |
| `data-log-follow`, `data-log-budget`, `data-log-jump` | Follow checkbox, budget select, jump button | — |
| `data-log-status`, `data-log-count` | Status line, line count | Hidden until script writes |
| `data-log-notice` | Paragraph below the status line | Hidden until a `notice` event arrives; holds every notice since the last read; cleared on the next read |
| `data-log-announce` | Hidden `role="status"` line | Written with the line count when a filter is applied and when the stream ends |
| `data-log-output` | Live output region | Hidden until script runs; receives the lines |
| `data-log-static` | Server-rendered recent lines | Hidden by script |
| `data-log-download-link`, `data-log-download-ndjson` | `Download text`, `Download NDJSON` | `href` follows the form values, with `format=text` or `format=ndjson` |
| `data-timestamps` | Output region; `on` or `off` | CSS hides each line's time when `off` |

## Terminal hooks

| Hook | Element | Behaviour |
|---|---|---|
| `data-terminal` | Terminal section | Hidden until script starts the terminal |
| `data-terminal-ws`, `data-terminal-mode` | Section | WebSocket path; `exec` or `attach` |
| `data-terminal-ticket` | Section | One-time ticket; script reads it and removes the attribute |
| `data-terminal-screen` | Element xterm.js renders into | — |
| `data-terminal-status` | Status line | Text and `data-state` follow the terminal |
| `data-terminal-actions` | `Open a new terminal` and `Back to the container` | Hidden until the terminal ends |
| `data-terminal-back` | `Back to the container` link in the header | Takes focus on `Ctrl+Shift+F6` |
| `data-terminal-form` | Terminal form | Script fills the size fields and shows the quick choices |
| `data-terminal-rows`, `data-terminal-cols` | Hidden inputs | Receive the estimated size |
| `data-terminal-probe` | Hidden frame | The size is measured from it |

## Stats tab hooks

| Hook | Element | Behaviour |
|---|---|---|
| `data-stats-stream` | Root; the event stream URL | Opened while the tab and the browser tab are visible |
| `data-stats-body` | Latest reading | Replaced by each event |
| `data-stats-sample` | The reading's `<dl>`, with `data-cpu`, `data-mem-used`, `data-mem-limit`, `data-net-rx`, `data-net-tx`, `data-blk-read`, `data-blk-write` and `data-read-microsecond` | Read to draw the charts. The text of the `<dl>` is the only rendering of the values |
| `data-stats-charts` | Container of the four charts | Carries `hidden`; script removes it when the stream opens |
| `data-chart` | One chart's `<figure>`: `cpu`, `mem`, `net` or `blk` | Script draws an SVG into `[data-chart-plot]`, the ceiling into `[data-chart-scale]`, each series' latest value into `[data-chart-value]` |
| `data-stats-status` | Status line | `Reconnecting.` or `Stats are no longer available.` |
| `data-stats-refresh` | `Take another reading` link | Hidden while the stream is open |

## Restart and update page hooks

| Hook | Element | Behaviour |
|---|---|---|
| `data-restart-poll` | Status panel, with `data-boot-id` and, on the restart page, `data-give-up` (seconds) | Polls the instance boot route every 2 s through htmx. Sets `data-restart-state` to `done` when the identifier differs, `failed` when `data-give-up` passes |
| `data-restart-message` | Progress line | Hidden when the state is set |
| `data-restart-boot` | Hidden poll target | Receives the current run identifier |
| `data-restart-done`, `data-restart-failed` | Outcome lines | Shown for their state |
| `data-update-poll` | Update progress panel, with `data-give-up` and `data-give-up-phase` | Starts the give-up clock when `[data-phase]` first equals `data-give-up-phase`. Sets `data-update-state` |
| `data-phase` | The polled status fragment | `pulling_target`, `pulling_helper`, `preparing`, `starting_helper`, `handed_over`, `abandoned` or `finished`. The fragment polls itself every 2 s until a terminal phase |
| `data-terminal` | The status fragment | Present for `abandoned` and `finished`; the fragment then carries no `hx-get` and the poll stops |
| `data-update-failed` | Alert paragraph | Shown when the give-up time passes before a terminal phase; hidden if one arrives later |
| `data-update-state` | Update progress panel | `terminal`, or `failed` when the give-up time passed first; once set, the timer does not set `failed` |

- On a terminal status the script sets `data-restart-state="settled"` on the `[data-restart-poll]` panel and hides its `[data-restart-message]`. `settled` is a third state beside `done` and `failed`: the boot poll stops without claiming that dockmin restarted.
- Without script the page opens the Instance page after the refresh time.

## Progressive enhancement

HTMX enhances pages that already work. Every page renders and navigates with JavaScript disabled. No action on a Docker host is reachable only through script.

The terminal is the one exception. The form that opens it renders and submits without script; the terminal page needs a WebSocket and xterm.js, says `JavaScript is required` and links back to the form.

Checks before a page is done, with JavaScript turned off in the browser:

- The page renders, and its content is in the HTML the server sent.
- Every link navigates, including sort links and pagination links.
- Every form submits and the POST handler redirects to a sensible page with a notice ([Flash messages](Contributing-Frontend-Conventions-Accessibility#flash-messages)).
- Every destructive action is reachable. `nojs.css` is loaded inside `<noscript>`: it hides the controls that need script, and shows a `<dialog>` in the page when the link to it is followed (`:target`), so a confirmation form can still be submitted ([Confirmations](Contributing-Frontend-Conventions-Accessibility#confirmations)).
- Nothing that only script can reach is the sole route to an action.

Controls that exist only to drive script (the theme toggle, dialog open and close buttons, toast dismiss buttons) are hidden by `nojs.css` or by a `hidden` attribute that script removes. Dialog openers and Cancel are links, so they work without it.

Controls that exist only to replace script (a `Refresh` link, a `Continue` button, the no-script refresh note) carry `data-nojs-only` on their wrapper.

| State | Result |
|---|---|
| Script off, or htmx did not load | `<html>` has no `data-enhanced`. The wrapper is displayed |
| Script on and htmx loaded | `app.js` sets `data-enhanced` on `<html>` after its setup. `html[data-enhanced] [data-nojs-only]` is `display: none` |

A page that replaces such a control with an htmx trigger keeps the control's own `href` or `action` working. The image pull `Continue` stays visible with script and fetches the credential choices in place (`hx-post` to the choices route).

## Conventions checklist

- [ ] The route returns a partial for an HTMX request and a page otherwise.
- [ ] New partials are in `templates/partials/`, named for what they render, one macro per file matching the file name.
- [ ] Targets and swaps are in the template; no HTMX attribute is built in JavaScript.
- [ ] Every HTMX control has a working `href` or `action` fallback.
- [ ] Mutating forms carry the hidden `csrf_token` input.
- [ ] Errors return a fragment or a page, at the real status code.
- [ ] No colour literal outside `tokens.css`; a new colour is added to all three palette blocks.
- [ ] Lists are rendered from a `PageView`.
- [ ] A sortable column's key is a key of the service's `ListOrder`, the filter form carries `sort_fields`, and a refused `sort`, `dir` or cursor is a refused request.
- [ ] No inline `<script>`, no `on*` attribute, no `style=`.
- [ ] Page-specific assets load from `head_extra`; a vendored file carries a Subresource Integrity hash.
- [ ] The page works with JavaScript disabled.
- [ ] No `|safe`.
- [ ] The page has one `<h1>` (from `page_header`) and no skipped heading level.
- [ ] Every form control has a `<label>`, `aria-label` or `aria-labelledby`. An accessible name starts with the visible text. A control that shows only an icon or symbol has a name.
- [ ] Every table has a `<caption>`, `<th scope="col">` headers and the name cell as `<th scope="row">`.
- [ ] Every state shown in colour also shows text; every `.badge` has text.
- [ ] Nothing removes the focus outline; every focusable element shows it; no positive `tabindex`.
- [ ] Every confirmation renders its targets through `confirm_targets`, and a force variant is a separate confirmation that posts `confirm_force=yes`.
- [ ] A dialog opener is a link to the dialog and Cancel is a link to the opener, so both work without script, and focus returns to the opener.
- [ ] Every list passes an empty state by role; every htmx target carries a `.loading` line; an asynchronous check keeps its `check_status` line.
- [ ] No `aria-live` on a table, a panel or a log; toasts carry their own role.
- [ ] A successful non-htmx post redirects with a `Flash`, or to a result page; a failed post renders the form at its real status.
- [ ] Times are `<time datetime>` through `timestamp`; durations go through `duration`.
- [ ] Text meets 4.5:1 and borders and the focus ring meet 3:1, in both themes.
- [ ] Nothing widens the document at 375 px; columns that can go are `optional`.
- [ ] Copy uses the glossary and verbs of [Copy](Contributing-Frontend-Conventions-Accessibility#copy).

## Subpages

| Page | Covers |
|---|---|
| [Templates](Contributing-Frontend-Conventions-Templates) | Partials, macros, forms, autoescaping, template context and filters |
| [Accessibility](Contributing-Frontend-Conventions-Accessibility) | Errors, flash messages, confirmations, states, live regions, focus, narrow viewports, copy |
| [Styling](Contributing-Frontend-Conventions-Styling) | Page shell, tokens, theme, pagination, column widths |

## See also

- [Code standards](Contributing-Code-Standards)
- [Content security policy](Reference-Deployment#security-headers)
- [Security reference](Reference-Security)
