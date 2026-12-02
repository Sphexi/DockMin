A template is an application a catalogue offers. Opening one fills the container create form or the Compose stack create form. Nothing is created until the form is submitted. Catalogues are managed on [Template catalogues](Administration-Template-Catalogues).

## Access

| Surface | Administrators | Standard users |
|---|---|---|
| Template list and template page | Every template of every enabled catalogue | Every template except administrator-only ones |
| Container create form from a template | Where they may create containers | Where they may create containers |
| Stack create form from a template | Where they may create stacks | Where they may create stacks |

- The sidebar shows `Templates`, under Operations, to every user, and `Template catalogues`, under Administration, to administrators.
- An administrator-only template is not listed and not counted for a standard user, and its page is not found. A create form opened with its reference is blank.
- A disabled catalogue, and one that has never been fetched, contributes nothing to any user.
- Creating from a template applies the rules of the create form unchanged: the user's right to create in the environment, the [options restricted to administrators](Usage-Containers-Create#options-restricted-to-administrators), the credential choice for the image, the image binding ([Images](Usage-Images)) and the create job ([Containers](Usage-Containers-Create-Jobs)).

## Template list

The list shows the templates of the enabled catalogues, ordered by title, then catalogue name, then key.

| Filter | Rule |
|---|---|
| `Search` | Every word must appear in the title, the description or the categories, ignoring case. The description is searched as stored, markup included |
| `Category` | A category of the template, ignoring case. `All categories` lists every template. The menu holds the categories of the templates the viewer can see |
| `Catalogue` | One catalogue. `All catalogues` lists every catalogue. The menu holds the enabled catalogues that hold templates the viewer may see |

| Item | Value |
|---|---|
| Filter form | `Search`, `Category`, `Catalogue`, `Apply filter`, `Reset` |
| Columns | `Application`, `Catalogue`, `Categories`, `Image` |
| Application cell | The title as a link to the template page, and under it the description as plain text, shortened with `...` when long |
| Administrators | A `Template catalogues` button |
| Empty list | `No templates` |

The description in the list is plain text: tags are removed, character references are decoded, whitespace is collapsed, and the content of the elements that [Description and note markup](#description-and-note-markup) drops with their content is removed.

## Template page

The page shows what a template sets. An unknown template, a disabled catalogue and an administrator-only template for a standard user are not found.

![Template page of a Portainer-format container template](images/Operations-Templates-1.webp)

| Section | Content |
|---|---|
| Header | Title, `Template from {catalogue name}`, `Back to templates`. A note `This template is offered to administrators only.` when the template is administrator-only |
| Description, Note | The description under the header, and `Note`, when the template has one ([Description and note markup](#description-and-note-markup)) |
| What it sets | Image, container name, categories, `Published for` (the architectures the catalogue lists), restart policy, command, host name, shared memory, `Interactive` (`Keeps standard input open and allocates a terminal.`), setup guide link |
| Ports, Volumes, Environment variables | One row each, ending with `Filled in` or `Optional`. Rows are described below the table |
| Labels | Name and value |
| Settings only an administrator can set | Added capabilities, devices, kernel parameters, security options, host networking, privileged mode, host bind mounts. The notice is described below the table |
| Create | One row for each environment where the viewer may create, with `Create container` and `Create stack`, and the architecture note. The first 50 environments are listed |

- Port rows show the container port and protocol, the suggested host port (`Docker assigns one` when none) and the description.
- Volume rows show the path in the container (`(read-only)` when so), the host path (`A named volume` unless the template binds one) and the description.
- Variable rows show the name, the value with `(one of …)` for its choices, and the description.
- Administrators read `These are filled in on the create form, except privileged mode and host bind mounts, which you set yourself.` Standard users read `The create form leaves these out for your role.`
- Past 50 environments the page reads `Only the first environments are listed. Open the create form from an environment's own page for the others.`
- A viewer who may create nowhere reads `You cannot create containers or stacks in any environment, so there is nowhere to create this template. Ask an administrator for access.`
- The text of the template, except the description and the note, is shown as text.
- No logo or other resource of the catalogue is loaded.
- The Create table gains an `Architecture` column when at least one listed environment has a note. A row reads `not published for <architecture>` when the architecture the environment's Engine reports is not among `Published for`, and `Published` otherwise. The column is absent when no row has a note.
- No note is shown for an environment whose architecture is not yet stored, or for a template that lists no architecture. The architecture is stored by the first connection test and each snapshot refresh ([Snapshot cache](Usage-Environments-Status#snapshot-cache)); an unreachable refresh keeps the last value. The reported name is read as Docker's platform name: `x86_64` as `amd64`, `aarch64` as `arm64`, `armv7l` and `armhf` as `arm`.
- Under the table, `A Swarm stack may run on nodes of other architectures.` appears when a Swarm environment has a note.
- The note is informational. The template is never hidden or blocked for an architecture.
- The setup guide is a link to the address the catalogue gave. It opens without passing the referrer.

## Description and note markup

The template page renders the description and the note through an allow-list. Everything not listed is removed. Stored text keeps the markup the catalogue sent ([What is read](Administration-Template-Catalogues#what-is-read)). The same text is plain text in the list.

| Element | Result |
|---|---|
| `b`, `strong`, `i`, `em`, `p`, `ul`, `ol`, `li`, `code`, `pre`, `br` | Kept, without attributes |
| `h1` to `h6` | Shown as bold text followed by a line break |
| `a` | Kept only when `href` is an `http` or `https` address with a host. The link opens in a new tab. Otherwise the element is dropped and its text is kept |
| `script`, `style`, `iframe`, `object`, `embed`, `template`, `noscript`, `svg`, `math`, `form`, `select`, `textarea` | Dropped with everything inside them |
| Every other element, including `img`, `div`, `span` and `table` | The tags are dropped; text inside is kept. An image is not shown and is not requested |
| Attributes | All dropped, except `href` on a kept link |

- Text with no tag keeps its line breaks. Text with any tag treats a newline as a space; `br` and `p` break lines.
- Unclosed elements are closed at the end of the text.
- A very long text is cut and deeply nested elements are dropped with their text kept.

## Create a container from a template

1. Open `Templates` under Operations.
2. Enter words in `Search`, or choose a `Category` or a `Catalogue`, and choose `Apply filter`.
3. Open a template by its title and read what it sets.
4. In `Create`, choose `Create container` on the row of an environment.
   Result: the create form opens filled in, with a panel `From the template {title}`. Nothing is created yet.
5. Review every value, change what is needed and submit the form as any other create form.

When the form is blank and the panel reads `That template is not available to you, so the form is blank.`, the template is unknown, its catalogue is disabled or it is administrator-only and the viewer is a standard user. Failures of the submission are those of the [create form](Usage-Containers-Create#validation).

| Rule | Behaviour |
|---|---|
| What travels | The template's reference only. Every value comes from the stored template |
| Unknown, disabled or administrator-only for a standard user | The blank form with the notice above |
| Duplicating a container | The duplicate wins and the template is ignored |
| Panel on the form | The title with a link to its page, `Catalogue {name}.`, `Review every value before you create the container.`, the notices below, and the choices an environment variable offers |
| Submit | The form posts as it does without a template, through the same validation, restrictions, credential choice, image binding and create job |
| Recorded | The template is named in the activity row of the creation ([Activity events](Reference-Activity-Events-Operations#templates)) |

![Container create form opened from a template: notices, Image and Command](images/Operations-Templates-2.webp)

![Container create form opened from a template: Environment variables, Labels and Ports](images/Operations-Templates-3.png)

![Container create form opened from a template: Restart policy and Review](images/Operations-Templates-4.png)

## Container form values

| Template | Container form |
|---|---|
| Image | `Image` |
| Name | `Name`: the template's container name, else its title in lower case. Runs of characters outside `A-Za-z0-9_.-` become `-`, and `-`, `_` and `.` at either end are removed. Left blank when no valid name of at least 2 characters results |
| Restart policy | `Restart policy` |
| Command | `Command` |
| Shared memory | `Shared memory size` |
| Labels | `Labels` rows |
| Environment variables, not optional | `Environment variables` rows with the template's value, preset values included. A variable with choices is listed in the panel as `NAME: value, value` |
| Ports, not optional | `Ports` rows (`Published ports`). The suggested host port is filled in when the template has one |
| Volumes, not optional, no host path | `Volumes and mounts` rows of type volume, named `{container name}-{last path segment}`. The prefix is the template key when there is no container name. A repeated name gets `-2`, `-3`. A path with no segment uses `data` |
| Volumes with a host path (Portainer) | No mount row for any user. Named in the notice |
| Privileged | `Privileged mode` is left unticked for any user. Named in the notice |
| Capabilities, devices, host networking | Administrators: `Added capabilities`, `Devices`, `Network mode` `Host`. Standard users: named in the notice |
| Host networking, for an administrator | `Ports` rows are left out; the form refuses ports in host network mode |
| Host name, interactive mode | No field exists. Named in the notice as not carried over, for every user |
| Kernel parameters, security options | No field exists. Administrators: named in the notice as not carried over. Standard users: named in the notice of settings only an administrator can set |
| More rows than the form holds | The first rows that fit are filled. The notice reads `{N} {rows} were not carried over: the form holds {M}.` with `environment variables`, `labels`, `ports`, `mounts` or `devices`. The limits are those of [Create](Usage-Containers-Create#form-fields) |
| Optional ports, volumes and variables | Not filled |

The panel carries one `NAME: value, value` line for each variable with choices, under `Values the template offers for an environment variable:`. Notices on the container form:

| Reader | Notice |
|---|---|
| Standard user | `This template asks for {list}, which only an administrator can set.` The list names the added capabilities, device mappings, kernel parameters, security options, host networking, privileged mode and host bind mounts, with their values |
| Administrator | `This template sets elevated options: {list}. Review them before you create it.` The list holds host networking, added capabilities, device mappings and security options |
| Administrator, privileged mode or host bind mounts | Adds `It also asks for {list}, which are not filled in. Set them yourself if you want them.` When nothing else is elevated: `This template asks for {list}, which are not filled in. Set them yourself if you want them.` |
| Every user, settings with no field | `The create form has no field for {list}, so they were not carried over.` The list holds the host name, interactive mode, kernel parameters and security options |

## Create a stack from a template

1. Open the template and, in `Create`, choose `Create stack` on the row of an environment.
   Result: the stack create form opens with a Compose file generated from the template, and the same panel as the container form. Nothing is created yet.
2. Review the file, change what is needed and submit the form as any other stack create form.

| Template | Stack form |
|---|---|
| Name | `Name`: the template's container name, else its title, else its key, made lower case, with runs of characters outside `a-z0-9_-` as `-`. Left blank when none fits the [stack name](Usage-Stacks-Compose-File#stack-names) rules |
| Compose file | A one-service file, written with a safe YAML writer. The service is named after the stack, or `app` when the name is blank |

| Service key | From |
|---|---|
| `image` | Image |
| `restart` | Restart policy |
| `hostname` | Host name |
| `tty`, `stdin_open` | Interactive mode |
| `command` | Command |
| `shm_size` | Shared memory |
| `network_mode: host` | Host networking, administrators only |
| `ports` | Ports, not optional, as `{host}:{container}/{protocol}`; `{container}/{protocol}` without a suggested host port. Left out with host networking, which only administrators get |
| `volumes` | Volumes, not optional. Named volumes are also declared under the top-level `volumes`. Host binds are never written |
| `environment` | Variables, not optional |
| `labels` | Labels |
| `cap_add`, `devices`, `sysctls`, `security_opt` | Administrators only |

- The stack name is at most 63 characters, and `-` and `_` at either end are removed.
- A `$` in a command, variable value, label value, mount, kernel parameter or security option is written as `$$`. Catalogue text is never interpolated from the stack's variables.
- The file is an ordinary Compose file in the form. Editing it, the checks, the restrictions for standard users and deploy are those of [Create a stack](Usage-Stacks-Compose-File#create-a-stack).
- No file carries `privileged` or a host bind, whoever generates it. A standard user's file also omits the administrator-only keys, and the notice names them. Adding them back is refused by the [restrictions for standard users](Usage-Stacks-Compose-File#standard-user-restrictions).
- The panel on the stack form carries the notice for the settings left out and the choices an environment variable offers. It has no notice for host name or interactive mode, which the file carries.

## Custom templates

A custom template is a stack file that a user keeps in dockmin, stored here or read from a Git repository. It is listed apart from the catalogue templates.

| Item | Value |
|---|---|
| Opened from | `Custom templates` on this page |
| Kinds | Compose stack and Swarm stack. No container templates |
| Visibility | Private to its owner and administrators until an administrator shares it |
| Details | [Custom templates](Operations-Templates-Custom) |

## See also

- [Custom templates](Operations-Templates-Custom)
- [Template catalogues](Administration-Template-Catalogues)
- [Create a container](Usage-Containers-Create)
- [Create a stack](Usage-Stacks-Compose-File#create-a-stack)
- [Images](Usage-Images)
- [Access control](Usage-Access-Control)
