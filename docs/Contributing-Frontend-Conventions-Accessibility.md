Conventions for error output, notices, confirmations, empty and loading states, live regions, focus, narrow viewports and wording.

## Errors

An error response is a rendered fragment or a rendered page, never a bare status code. The status code is preserved. `_error_response()` in [`app/main.py`](https://github.com/Sphexi/DockMin/blob/main/app/main.py) picks the form:

| Request | Response body |
|---|---|
| Path under `/api` | JSON `{"error": {"status", "message", "fields"?}}`. `message` is the `HTTPStatus` phrase |
| HTMX request | The `error_state` partial with `title`, `message` and `request_id`, at the error status, with `HX-Reswap: none` |
| Anything else | `error.html` with `status_code`, `title`, `message`, `request_id`, `back_href` (the start page) and `back_label` (`Return to the start page`), at the error status |

- HTMX discards the body of an error response by default. `app.js` swaps in an error fragment that carries the id of its region, or that targets a region with `innerHTML`. Every other failure leaves the region as it is ([Failed requests](#failed-requests)).
- `problem_page` follows the same rule: a full page for a navigation, the `error_state` partial alone for an HTMX request, with a retry link for conflict, bad gateway and unavailable answers when the page has somewhere to retry. It fills an empty title or message from `error_copy`.
- Validation errors return the field location and message only. Submitted input is never echoed back.

### Failed requests

A region keeps its id, its polling attributes and its controls when a request for it fails, so the same control works again.

| Failure | Shown as |
|---|---|
| HTML error with `HX-Reswap: none`, or without the id of an `outerHTML` region | The error panel before the region, outside any table, list or paragraph. In an open dialog, above its buttons |
| Any failure of a request the user did not ask for: a poll, a `load` or `from:body` trigger, a name suggestion | One `role="status"` line before the region: `Not updated.` and the reason, with `Trying again.` for a poll, or `Refreshing has stopped. Reload the page.` |
| No HTML body, no connection or a timeout | A notification |
| The target is not in the page (`htmx:targetError`) | A notification that asks for a reload |
| Restart and update pages | Nothing; the server is expected to be away |

- The notice goes when a later request for the region succeeds.
- A poll never replaces its region with an error, whatever the fragment carries. After `403`, `404` or `410` it stops for that element; after any other failure it keeps trying. The restart and update pages keep trying after any answer.
- A notification replaces one that has the same text.

### Retry region

`Try again` in a fragment error reloads the region that failed, not the page.

| Rule | Value |
|---|---|
| Declaring a region | `problem_page` and `unavailable_page` take the required keyword `region`: a `Region(id, swap)` from [`app/web/object_pages.py`](https://github.com/Sphexi/DockMin/blob/main/app/web/object_pages.py), or `None`. `id` matches `[A-Za-z][A-Za-z0-9_-]{0,63}`; `swap` is `outerHTML` or `innerHTML` |
| `None` | The failure is never a fragment: a POST action answered with the full problem page, a confirmation, a list or overview page with no results element |
| When it applies | The request is an htmx fragment request and its `HX-Target` header equals `region.id`. Any other request gets the plain link, which reloads the page |
| Link | `href` stays the page URL. With a region the link also carries `hx-get` (the same URL), `hx-target="#<region id>"` and `hx-swap` |
| Element ids | With `outerHTML` the error root carries `id="<region id>"`, so the next request has the same target. With `innerHTML` the region element stays in the page and the root has no id |
| In a template | `error_state(..., retry_href=<URL>, region_id=<id of an element in the page>, swap=...)`. `region_root=false` when the error renders inside the region element. The URL must answer a request that targets that element with the region's content |
| Route modules | Each detail route declares `TABS_REGION = Region("<kind>-tabs", "outerHTML")` and passes it as `region=` to every call in its `_detail_response`. A route answering a request that targets no page element passes `region=None`. A test fails on a call without `region` |

Regions in use: the tabs element of each detail page (`<kind>-tabs`; `outerHTML`), the list results element (`<kind>s-results`; `innerHTML`), `service-tasks` (`outerHTML`) and `environment-overview` (`innerHTML`).

## Error copy

`error_copy(status)` in [`app/web/problems.py`](https://github.com/Sphexi/DockMin/blob/main/app/web/problems.py) holds the title and message of each status. Pages, fragments and the fallback of `problem_page` use it. JSON keeps the `HTTPStatus` phrases.

| Status | Title | Message |
|---|---|---|
| 400 | The request could not be read | Reload the page and try again. |
| 403 | Your role does not allow this | Ask an administrator if you need it. |
| 403, CSRF token | This page is out of date | Nothing was changed. Reload the page and try again. |
| 403, CSRF origin | This address is not accepted | Nothing was changed. The address your browser used does not match the one dockmin expects. Ask an administrator to check the reverse proxy and the trusted origins. |
| 404 | Not found | It does not exist, or you do not have access to it. Check the address, or go back to the list. |
| 405 | Not available here | Use the page's own controls. |
| 408 | The request took too long | Try again. |
| 409 | Something changed | Reload the page to see the current state, then try again. |
| 413 | Too large | Send a smaller file or form. |
| 422 | Check the form | Correct the fields shown, then submit again. |
| 429 | Too many requests | Wait a few seconds, then try again. |
| 500 | Something went wrong | Try again. If it keeps failing, give an administrator the reference below. |
| 502 | Docker answered with an error | Try again. If it keeps failing, check the Docker host. |
| 503 | Not available right now | Try again shortly. |

- A status not in the table uses its `HTTPStatus` phrase as the title and the 500 message.
- `unreachable_copy(error)` is the copy for a host that cannot be reached or read. For an `EnvironmentUnavailable` the title is `The environment is not reachable` and the message is the error's text followed by `Check that the Docker host is running and reachable, then try again.` Any other error uses the 503 title and its own message.
- An object the caller cannot see answers the 404 copy, identical to a missing object's apart from the reference id. 403 is a role refusal on a page whose existence is not secret, or a CSRF refusal.
- The full page of a stale token (`STALE_FORM`) asks the user to go back, and says that typed text may have to be entered again: form pages are sent with `Cache-Control: no-store`, so the browser loads them anew.

## Product errors

An error a service raises on purpose extends `ProductError` in [`app/auth/errors.py`](https://github.com/Sphexi/DockMin/blob/main/app/auth/errors.py) and declares a `category`. `answer_of` in [`app/web/problems.py`](https://github.com/Sphexi/DockMin/blob/main/app/web/problems.py) turns the category into a status, a title and a text.

| Category | Status | Title unless one is given | Text |
|---|---|---|---|
| `INVALID` | 400 | Check the request | The field messages |
| `DENIED` | 403 | From the error copy | From the error copy, never the error's own |
| `MISSING` | 404 | From the error copy | From the error copy, never the error's own |
| `CONFLICT` | 409 | From the error copy | The error's own |
| `PROTECTED` | 409 | Protected | The error's own |
| `GONE` | 404 | It no longer exists | The error's own |
| `REFUSED` | 502 | Docker refused the action | The error's own |
| `UNAVAILABLE` | 503 | From the error copy, or `The environment is not reachable` | The error's own |
| `LIMITED` | 429 | From the error copy | The error's own |
| None | 500 | From the error copy | From the error copy; the error is logged with its traceback |

- A category shows the error's text to the caller. The text is written by the product and never quotes Docker, a registry or a remote server.
- A subclass inherits the category of its base. A new error needs no change in a route. An error that never reaches a route has no category and is named in `tests/test_error_categories.py`.
- The application answers an error no route handles: the error page, a fragment that leaves its region in place, or JSON. JSON carries the error's text as `message`; a denied or missing one carries the `HTTPStatus` phrase.

A route handles an error only to show it differently:

| Need | Use |
|---|---|
| Titles of one page or action | A `TITLES` table from error class to title, passed to `failure_of` in [`app/web/object_pages.py`](https://github.com/Sphexi/DockMin/blob/main/app/web/object_pages.py). The nearest class wins. A title the shared table already gives is left out |
| Any error of an action | `except ProductError`, then `failure_of`. It raises again a denied or missing error, one without a category, and a `SelfProtected` that `TITLES` does not name |
| A host that cannot be read | `except HOST_FAILURES`, then `unavailable_page`. `HOST_FAILURES` is `EnvironmentUnavailable` and `ObjectTooLarge`, which every list over its limit extends |
| A form shown again, a list with a failure row, a stream | The classes it names. Every other error is left to the application |

## Engine text

| Item | Value |
|---|---|
| Carried by | `Failure.detail`, the form banners and `engine_detail` in the page context, set through `administrator_detail(error, actor)` |
| Shown | In the `Docker said` block (`engine_detail_block`), under the message, to administrators only |
| Text | Scrubbed of secrets, control characters removed, reduced to one line, cut to 300 characters |
| Source | The Engine's reply to a request it answered with a bad-request or not-found status |
| Not stored | Not part of `str(error)`, any log line, or the activity row |

## Flash messages

A form post that succeeds answers with a redirect and a notice. The page the redirect lands on shows the notice as a toast.

```python
return redirect(request, "/teams/3", flashes=[Flash("ok", "Team created.")])
```

| Item | Value |
|---|---|
| Helper | `redirect(request, location, flashes=())` in [`app/web/navigation.py`](https://github.com/Sphexi/DockMin/blob/main/app/web/navigation.py). `Flash(level, message)` is in [`app/web/flash.py`](https://github.com/Sphexi/DockMin/blob/main/app/web/flash.py); `level` is `info`, `ok`, `warn` or `danger` |
| Response | A redirect to `location`. For an HTMX request: no content with `HX-Redirect: location` |
| Cookie | The notice cookie ([Cookies](Reference-Security#cookies)): base64url JSON, a dot, and an HMAC-SHA-256 signature. The JSON holds the issue time, the binding and the notices |
| Key | 32 random bytes generated at process start (`app.state.runtime.flash_key`) |
| Binding | The first 16 hex digits of the SHA-256 of the session cookie value; empty before sign-in |
| Limits | 3 notices of at most 500 characters; the value at most 3500 characters. The oldest notices are dropped, then the last message is halved, until it fits |
| Accepted when | The signature, the shape and the limits are valid, the age is at most 120 seconds, and the binding equals the current sign-in's. Anything else is ignored |
| Read | `template_context` puts the verified notices in `flashes`; `base.html` renders each as a toast. A new write replaces a pending notice |
| Cleared | By `render_page` on the response that displayed them, and by login and logout. A fragment, a JSON response or a redirect neither reads nor clears them |

- A post that fails renders its form with the errors and writes no notice.
- Environment create and save with TLS warnings write one folded `warn` notice.
- The page that creates an API token renders the token once and does not redirect.

## Result pages

A post whose outcome is a list of per-target results stores the page and answers with a redirect to it. Reloading the page repeats nothing.

| Item | Value |
|---|---|
| Helper | `show_result(request, template, context)` in [`app/web/results.py`](https://github.com/Sphexi/DockMin/blob/main/app/web/results.py). The context holds view objects ready for the template and never a secret |
| Response | A redirect to the result page (`action_result`), `Cache-Control: no-store` |
| Token | 32 characters of `A-Za-z0-9_-`, random, bound to the user id |
| Life | 10 minutes. At most 20 results per user and 200 in the process; the oldest is dropped first. Held in process memory, lost on restart |
| Read | The page is rendered again on each request; the entry is not consumed |
| Not found | A malformed, unknown, expired or another user's token gives the same not-found copy |
| Dropped | A user's results are dropped on sign-out, on the user's own password change, and on an administrator's password reset or role change |

| Template | Posted by |
|---|---|
| `containers/action_result.html` | A container action sent without htmx |
| `containers/batch_result.html` | A container batch |
| `containers/create/recreate_result.html` | A recreate that failed |
| `prune_result.html` in the `networks`, `volumes` and `images` template directories | A prune |
| `volumes/force_result.html` | A forced volume removal |
| `environments/delete_result.html`, `registries/delete_result.html` | A delete of environments, a delete of a registry credential set |

## Confirmations

Every action that removes, overwrites or changes something for others is confirmed first. The confirmation changes nothing.

| Rule | Value |
|---|---|
| Targets | Rendered through `confirm_targets(targets, noun, more=0, plural=none)`: a count line (`3 containers`), then each name in `.mono` with an optional detail, then `and N more not shown` when `more` is above zero |
| `noun` | Singular. The plural adds `s`, or replaces a final `y` after a consonant with `ies`; `plural` overrides it |
| `targets` | A string is one target. Otherwise a list of strings, or of objects with `name` and an optional `detail` |
| Button | Repeats the verb and the count or object: `Remove container`, `Delete 2 environments`, `Revoke token` |
| Force | A separate page or dialog headed `Force remove …`, never a checkbox on the ordinary confirmation |
| Force marker | A force page posts a hidden `confirm_force=yes`. A post that carries `force` or `volumes` (containers) or `remove_orphans` (Compose stacks) without it is refused as a bad request and changes nothing |
| Batch names | A batch form posts a hidden `display_name` beside `expected_name` for each container. The result names a container by the name its action read, else by `display_name`, else by short id. `display_name` is never used to find an object |
| Reviewed state | A confirmation that binds to what was reviewed posts it back (`expected_name`, `expected_digest`, `expected_version` and the like) |

### Dialogs

| Kind | With script | Without script |
|---|---|---|
| Modal (`confirm_button`, `confirmation_dialog`) | The opener click is cancelled and the dialog opens with `showModal()`. On `close`, Escape and Cancel included, focus returns to the opener; if the opener is gone, to `#main`. A click on the backdrop closes it | `nojs.css` hides `.dialog` and shows `.dialog:target`: following the opener link shows that dialog alone, and Cancel returns to the opener |
| Inline (an htmx-fetched `<dialog open data-confirm-dialog>`, such as `containers/_confirm.html` and `networks/_attach.html`) | On `htmx:afterSettle` the element that issued the request is recorded. Escape and Cancel remove the dialog, empty its region and focus the recorded element | The link's `href` is a confirmation page |

- The opener is `<a class="btn btn--danger" href="#<dialog_id>" id="<dialog_id>-opener" data-dialog-open="<dialog_id>" aria-haspopup="dialog">`. Cancel is `<a class="btn" href="#<opener id>" data-dialog-close>`.
- `opener_id` names an opener whose id is not `<dialog_id>-opener`, such as a button written by hand in a table row. Pass it to `confirm_button` and `confirmation_dialog` both.
- `data-dialog-return="<id>"` on an inline dialog sets the element that takes focus when it closes, in place of the recorded one. Container action links have stable ids, `act-<container id>-<action>`.
- `hidden` on `confirmation_dialog` maps names to values of extra hidden inputs, such as `expected_name`.
- A dialog keeps `aria-labelledby` (its title) and `aria-describedby` (its body).

## Empty, loading and error states

| State | Rule |
|---|---|
| Empty list | `data_table` shows `empty_title` and `empty_body`. An administrator is told the action and given its link (`empty_action_label`, `empty_action_href`). A standard user is told `Ask an administrator for access to more …` where nothing is visible to them |
| Filtered and empty | `filtered=true` shows `Nothing matches these filters` and a `Clear filters` link to `clear_href`, or to `pager.base_path` |
| Empty page after the first | The table shows `Back to the first page` |
| Loading | A region that is the target of an htmx request carries `<p class="loading" role="status">Loading…</p>` |
| Error | [Errors](#errors) |
| Host not reachable | `unreachable_copy` ([Error copy](#error-copy)) |

- `app.js` sets `aria-busy="true"` on `detail.target` at `htmx:beforeRequest` and restores the previous value at `htmx:afterRequest`. Polls (`hx-trigger` with `every`) and requests that target `<body>` are left alone.
- The stylesheet shows `.loading` inside a busy region, or as its next sibling, and sets `cursor: progress`. A busy region is not dimmed.

## Live regions

| Element | Rule |
|---|---|
| `#toasts` | `role="region"`, `aria-label="Notifications"`, no `aria-live`. Each toast carries its own role: `alert` for `warn` and `danger`, `status` for `info` and `ok` |
| Server-rendered toast | Stays until dismissed. `app.js` removes it and appends it again 100 ms after load, so its role is announced |
| Toast raised by script (`showToast`) | `ok` and `info` dismiss after 20 seconds; the timer stops while the pointer or focus is on the toast. `warn` and `danger` stay until dismissed |
| Dismissal | The close button, or `Escape` outside a dialog, which dismisses every toast |
| Without script | Toasts are static, in the page flow, and the close buttons are hidden |
| Asynchronous check | The connection test, endpoint preview, file validation, update check and the registry and object storage tests each keep a hidden `role="status"` line, replaced out of band by `check_status`. The visible result has no live role |
| Log view | `data-log-output` is `role="log"` with `aria-live="off"`. A hidden `role="status"` line (`data-log-announce`) is written with the line count when a filter is applied and when the stream ends |
| Tables, panels | Never `aria-live` |
| Static notices | A confirmation, certificate or review panel is `role="note"`, not `role="alert"` |

## Focus and keyboard

| Rule | Value |
|---|---|
| Focus style | One rule in `base.css`: `:focus-visible`, and `:focus-within` on `date`, `datetime-local`, `month`, `time` and `week` inputs, take `outline: var(--focus-width) solid var(--color-focus)` and `outline-offset: var(--focus-width)` |
| Removed outline | Only `main:focus`; `#main` takes focus from script and the skip link. No other rule removes an outline |
| Tab order | Document order. No positive `tabindex`. `tabindex="-1"` only on elements script focuses (`#main`) |
| Scrollable regions | `.data-table__scroll`, the log output and `<pre>` content views have `tabindex="0"` and a label, so they scroll by keyboard |
| Skip link | `base.html` has a link to `#main` |
| Terminal | Tab goes to the terminal. `Ctrl+Shift+F6` moves focus to `Back to the container`; the terminal page states this above the screen ([Leave the terminal](Usage-Containers-Terminal#leave-the-terminal)) |

## Narrow viewports

| Rule | Value |
|---|---|
| Breakpoint | `40rem`; the sidebar becomes a drawer below `48rem`, and stacks above the page without script |
| Optional columns | `Column(key, label, optional=True)`. `data_table` lists their 1-based positions in `data-optional="2 4"` on the `<table>` and puts `.col-optional` on their `<th>`. Below the breakpoint those positions are hidden in the head and every row, so cells need no class |
| Wide-only columns | `Column(key, label, wide_only=True)`. `data_table` lists their positions in `data-wide`. At a viewport of `90rem` or narrower those positions are hidden in the head, the `<colgroup>` and every row |
| Hand-written table | Sets `data-optional` and `.col-optional` itself |
| Never optional | The name, the status and the actions column. The value of an optional column is on the linked page |
| Overflow | Every table sits in `.data-table__scroll` (`position: relative`), which scrolls inside the page. The document never scrolls sideways |
| Names | A name cell (`<th scope="row">`) wraps with `overflow-wrap: anywhere` |
| Forms | `.form` and `.field` grids use `minmax(0, 1fr)`; `.form-pair` is one column; the page's side padding is `--space-4` |
| Select column | The header text of the `select` column is visually hidden |

## Copy

| Term | Use | Not |
|---|---|---|
| Environment | The managed entity | Endpoint, host (for the entity) |
| Docker host | The machine an environment reaches | — |
| Stack | Either kind; `Compose stack` or `Swarm stack` where the kind matters | Project, except `Compose project` for an unmanaged one |
| Service | A Swarm service only. A Compose service is a `service in the stack file` | — |
| Automation | One configured automation. Its kind is its `Type`, such as `container-health-checker` | Rule, job. A job is the scheduler's |

| Verb | Use |
|---|---|
| `Create` | A new object |
| `Save` | An edit |
| `Remove` | Docker objects, access controls and grants |
| `Delete` | dockmin's own records: users, teams, automations, environments, registries, targets |
| `Revoke` | An API token, a webhook URL |
| `Cancel` | Leaves without changing anything |
| `Back to <page>` | Returns to a named page |

- Times: `<time datetime="{{ value|timestamp_iso }}">{{ value|timestamp }}</time>` everywhere. Durations go through `duration`. Templates contain no `strftime` and render no raw datetime.
- A refusal or validation message names the next step.
- Product strings in services are copy where they reach a page. Activity reason codes are not copy.

## See also

- [Frontend conventions](Contributing-Frontend-Conventions)
- [Templates](Contributing-Frontend-Conventions-Templates)
- [Styling](Contributing-Frontend-Conventions-Styling)
