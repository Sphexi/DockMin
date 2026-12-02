An administrator's Compose stack can build images from build contexts stored with the stack. dockmin builds each image on the stack's host before `up`. Compose never builds.

## Who may build

| Item | Value |
|---|---|
| Who | Administrators only |
| Stacks | Compose stacks. Swarm stacks refuse `build` ([Swarm stack Compose file](Usage-Stacks-Swarm-Compose-File#refused-keys)) |
| Source | A [build context](#build-contexts): an archive uploaded to the stack. No Git, URL or server path |
| Builder | `docker-buildx`, run directly with an argument list dockmin builds from checked fields. `DOCKMIN_BUILDX_BINARY` sets its path ([Configuration](Reference-Configuration)) |
| Base images | Pulled by dockmin through the bound credential set before the build. buildx pulls nothing and holds no credentials |
| Compose | `up --detach --pull never --no-build` |
| Order of work | Create the stack without `build`, add the context, edit the file to build from it, then redeploy. Create and adopt refuse `build`, because a context belongs to a stored stack |
| Not supported | Git and URL contexts, `additional_contexts`, build secrets, SSH forwarding, multi-platform builds, cache import and export, `dockerfile_inline`, pushing the built image, builds on Swarm stacks, builds from the JSON API, builds by automation |

| Action | Administrators | Standard users |
|---|---|---|
| Add, replace or remove a context | Yes | Refused. The Build contexts section is not shown |
| Save a file with `build`, or add, edit or remove a file of a stack whose file has `build` | Yes | Refused: `dockmin cannot build images for a stack.` |
| Deploy or redeploy a stack whose file has `build` | Yes | Refused: `Only an administrator can deploy a stack that builds images.` The redeploy confirmation lists the message and disables its button |
| Start, stop, restart, remove, forget | As for any stack | As for any stack |
| JSON API create and redeploy of a stack that builds | Refused: `The JSON interface cannot deploy a stack that builds images.` | Same |
| Automation | Never builds | Same |

A build can use any image on the host as a base, and every build shares the host's build cache. Neither is covered by the access rules of images or stacks. What a build can do on the host: [Security](Reference-Security-Stacks#residual-risk-of-builds).

## Build contexts

| Item | Value |
|---|---|
| Stored | In the database, as uploaded: `.tar`, or `.tar.gz` (one gzip member). Deleted with the stack. In every [backup](Administration-Backups) |
| Secret | No. A context is not encrypted and the Files tab shows its digest. Keep credentials in [secret variables](Usage-Stacks-Variables-and-Files#secret-variables) |
| Name | The file name grammar of [companion files](Usage-Stacks-Variables-and-Files#companion-files), reserved Compose names included. Compared ignoring case; a replacement under another case keeps the name first stored. A name cannot be changed |
| Added | The Build contexts section of the Files tab, for administrators: `Name`, `Archive`, `Upload build context`. An existing name is replaced |
| Listed | `Name`, `Used by`, `Archive` (size), `Extracted` (size and entry count), `Digest`, `Actions` (`Remove`). An empty section reads `The stack has no build contexts.` |
| Digest | SHA-256 of the stored archive. It is part of the stack's inputs digest, so a changed archive reads `Changed since the last deploy`. Uploading identical bytes changes nothing; a different archive of the same files does |
| Effect | An upload or a removal changes no host. The stack keeps running as it is until it is redeployed |
| Notice | `Build context saved. Redeploy the stack to apply it.` |

| Limit | Value |
|---|---|
| Contexts per stack | 32 |
| One archive as uploaded | 16 MiB |
| All archives of a stack | 64 MiB |
| Entries in one archive | 10,000 |
| Metadata headers (pax, GNU long name) of one entry | 16 headers, 1 MiB together |
| Extracted size | 256 MiB, one file or all files together |
| Entry name | At most 255 bytes of UTF-8 |

The reverse proxy must allow a body of 16 MiB and 64 KiB on the upload ([Reverse proxy](Getting-Started-Installation-Reverse-Proxy)).

### Archive rules

An archive is refused when:

- It is not a readable `.tar` or `.tar.gz`: a second gzip member, bytes after the gzip member, a directory entry with data, damaged data.
- It holds no file content: no entries, only directories, or only empty files.
- It has more than 10,000 entries, a file over 256 MiB, or files together over 256 MiB.
- An entry carries more than 16 metadata headers or more than 1 MiB of them (refused as `header_too_large`).
- A global pax header sets `path`, `linkpath` or `size`.
- An entry is not a regular file or a directory: a symbolic link, a hard link, a device, a FIFO, a sparse file.
- An entry name starts with a slash, has a `..` component, is over 255 bytes, is not valid UTF-8 or holds a control character.
- The same name appears twice, or a file name is used as a directory by another entry (`a` and `a/b`).
- The upload is over 16 MiB.

- A refusal names the entry at fault: `Entry: {name}`. Messages: [Stack troubleshooting](Troubleshooting-Stacks#deploy-errors).
- Leading `./` and empty components are removed from entry names. The root entry `.` is not counted.
- Every archive is validated again, and checked against its stored digest, each time a deploy reads or extracts it.
- Extraction writes each file with mode `0644` (`0755` when the archive set any execute bit) into a new directory that is deleted when the build ends. Owner, time and other mode bits are not kept.

### Remove a context

1. Open the Files tab and choose `Remove` on the context.
2. Read `Remove build context {name} from {stack}?`. It names the context and `Where it is used`, every Compose path that builds from it. Images already built are kept.
3. Choose `Remove build context`. The notice reads `Build context removed.`

- A context is refused while a service builds from it: `app is still used at services.web.build.` The confirmation lists the uses with `Edit the Compose file` and `Back to the files`.
- A service uses a context when its `build`, written as text, or its `build.context` equals `name` or `./name`, ignoring case, in the stored Compose text.
- If the stack changed since the confirmation: `This stack changed since you reviewed it; nothing was changed.`

## Build section

A service's `build` is admitted for an administrator on a stored stack, with the keys below. `build: name` is the same as `build: {context: name}`.

| Key | Rule |
|---|---|
| `context` | Required. `name` or `./name`, the name of a context of this stack in exact case, with no `$` |
| `dockerfile` | A relative path inside the context, at most 255 characters. Default `Dockerfile`. A leading `./` is removed. No `..`, empty or `.` segment, no `$`, backslash or control character |
| `target` | A stage name: `[A-Za-z0-9][A-Za-z0-9_.-]{0,127}`, no `$` |
| `no_cache` | `true` or `false` (boolean or text), no `$` |
| `args` | A mapping, or a list of `NAME=value` |
| `labels` | A mapping, or a list of `key=value` |

| Build arguments | Rule |
|---|---|
| Count | At most 100 |
| Name | `[A-Za-z_][A-Za-z0-9_]{0,127}`, unique |
| Reserved names | The [reserved variable names](Usage-Stacks-Variables-and-Files#variables) |
| Value | Required, as text, a boolean or a number. At most 8 KiB, one line. `NAME` alone, `NAME:` with no value and a list item without `=` are refused |
| Interpolation | Compose fills `$NAME` and `${NAME}` from the stack's variables. The resolved value is checked |
| Secrets | A resolved value that contains the value of a secret variable, or a term dockmin scrubs from a secret file, is refused. Build arguments are recorded in the image's history |

| Build labels | Rule |
|---|---|
| Count | At most 100 |
| Key | `[A-Za-z0-9][A-Za-z0-9._:/-]{0,254}`, unique. Keys starting `com.docker.compose.` or `com.docker.stack.` are refused in any case |
| Value | Required. At most 8 KiB, one line |

Refused for everyone:

- `additional_contexts`, `secrets`, `ssh`, `cache_from`, `cache_to`, `pull`, `platforms`, `tags`, `dockerfile_inline`
- `network`, `extra_hosts`, `privileged`, `entitlements`, `isolation`, `shm_size`, `ulimits`
- Any other key
- `image` on the same service: dockmin names the built image
- A `build` that is neither text nor a mapping
- `pull_policy: build`, `develop`, `provider`

Each refusal names the Compose path, such as `services.web.build.network`. Keys are compared after the YAML is decoded, trimmed and case-folded. The same rules run on the model Compose resolves. The build digest excludes `no_cache`; the other admitted keys are part of it.

## Dockerfile rules

The Dockerfile is read from the context when a stack is deployed and when its redeploy confirmation is built. A save checks the `build` keys and the context name only. A refusal names `services.{service}.build.dockerfile` and the line: `Dockerfile line {N}: {message}`.

| Construct | Rule |
|---|---|
| File | At most 1 MiB; strict UTF-8; a leading byte order mark is removed; no control character other than tab. The path must be a file of the context |
| Instructions | `ADD`, `ARG`, `CMD`, `COPY`, `ENTRYPOINT`, `ENV`, `EXPOSE`, `FROM`, `HEALTHCHECK`, `LABEL`, `MAINTAINER`, `RUN`, `SHELL`, `STOPSIGNAL`, `USER`, `VOLUME`, `WORKDIR`, in any case. Another word, and `ONBUILD`, is refused. Only `ARG` may come before the first `FROM`. At least one `FROM` |
| Parser directive `syntax` | Refused wherever it appears, including a comment that looks like one |
| Parser directive `escape` | Only in the leading directive block, as a backslash or a backtick |
| Parser directive `check` | Allowed |
| A directive given twice | Refused |
| `FROM` | `FROM [--platform=…] image [AS stage]`. The `--platform` value is not read. Another flag is refused |
| `FROM` reference | `$NAME` and `${NAME}` are replaced from the global `ARG` defaults and the build's `args`, which take precedence. Any other `$` form, a name with no value, quotes, escapes and white space are refused |
| Stage names | Lower-cased; `[a-z][a-z0-9_.-]*`; each once |
| `COPY --from`, `ADD --from` | The name or index of an earlier stage, otherwise an image reference. No `$` |
| `RUN --mount` | Types `bind`, `cache` and `tmpfs`. `from=` is a stage name or an image reference. No `$` in `type` or `from`. `ssh` and `secret` are refused |
| `RUN --network` | `default` or `none` |
| `RUN --security`, another `RUN` flag | Refused |
| Flags of `RUN`, `COPY`, `ADD` and `FROM` | A quote, a backslash or a backtick in a flag is refused |
| `ADD` of a URL or a Git repository | Refused unless `--checksum=` has a value. A source holding `://`, written `user@host:path`, or holding `$` counts as remote |
| Heredocs | A delimiter holding `$`, or a body with no terminator, is refused |
| Quotes | An unclosed quote in `ARG` is refused |

- Comment lines, empty lines inside a continuation and the escape character at the end of a line are read as the builder reads them.
- The image references of the `FROM` and `--from` lines are the Dockerfile's base images, each once, bases first.

## Deploy with a build

Deploy and redeploy run these steps for a stack with `build`. The first refusal ends the operation before any change to the host.

| Step | Detail |
|---|---|
| 1 | The user is an administrator and the stack lock is taken ([Deploy](Usage-Stacks-Deploy#deploy-and-redeploy)) |
| 2 | The [Checks](Usage-Stacks-Compose-File-Checks#checks) run with `build` admitted, and the resolved build arguments are checked for secrets |
| 3 | At most 16 services build. Each tag is planned and each Dockerfile read and checked |
| 4 | The image at each tag is inspected: reused, rebuilt or refused ([Rebuild and image names](#rebuild-and-image-names)) |
| 5 | buildx must be available when any service will build. A deploy that reuses every image proceeds without it |
| 6 | Credentials for each base image are resolved with the credential picker |
| 7 | Each base image absent from the host, or every base when `Pull the images again` is ticked, is pulled through the Engine API with the bound set |
| 8 | Each base of each service that will build is inspected on the host. An absent base, or one with `ONBUILD` triggers, is refused. The image id of each base is recorded |
| 9 | For each service that will build, in file order, one at a time: the context is extracted and buildx runs. Afterwards each base is inspected again; a missing base or another image id fails the build |
| 10 | `up --detach --pull never --no-build` runs with the override below |
| 11 | One transaction records the state, the image bindings and the Compose version |

- Only the bases of services that will build are pulled and checked.
- A failed build fails the operation before `up`. Images built earlier in the run stay on the host, and the stack's status becomes `error` once the first pull or build has begun.
- One time limit covers pulls, builds and Compose: `DOCKMIN_COMPOSE_TIMEOUT_SECONDS` plus 30 minutes for each build that will run. A build is also stopped 30 minutes after it starts: `The image build did not finish in time.`
- At most 2 builds run at once across the server; others wait, which counts against the operation's time limit.

### Base images and credentials

| Rule | Value |
|---|---|
| Picker | The redeploy confirmation shows one picker for each base of a service that will build, in addition to those for the images the stored file names. The check of an edited file does not read Dockerfiles |
| Binding | Every base pulled is bound to the credential set used. A failed deploy binds the pulls that finished |
| Automation | Uses the bound set of each reference, or none; never builds |
| buildx | Runs with `--pull=false` and an empty Docker config. It holds no credential and reaches no registry for a base |

### buildx invocation

| Item | Value |
|---|---|
| Binary | `docker-buildx`, found as in [Buildx binary](Reference-Deployment#buildx-binary), run by its absolute path with an argument list. No shell, no `docker` binary |
| Working directory | The extracted context |
| Arguments | `build --progress rawjson --pull=false --provenance=false --sbom=false --tag {tag} --file {context}/{dockerfile}`, then `--target` and `--no-cache` when set, then `--build-arg` and `--label` sorted by name, then the context directory |
| Environment | Built from nothing: a minimal set of process variables and the Docker target of the environment. No stack variable, no proxy variable |
| Host | A TCP environment's host passes the address policy first ([Address policy](Reference-Security#address-policy)) |
| Output | Scrubbed of secret values and of the data directory path, cut to the last 1 MiB, shown on the job page and, on failure, in the result |
| Platforms | The host's own platform. No provenance or SBOM attestation is added |

### Compose override

For the `up` of the deployment, dockmin passes a second Compose file after the stack's own. For each built service it sets `build: !reset null` and `image: {tag}`. The same file carries the config and secret sources ([Config and secret files](Usage-Stacks-Variables-and-Files#companion-files)). `config`, `ps` and the lifecycle commands read the stored file.

## Rebuild and image names

| Item | Value |
|---|---|
| Tag | `{stack}-{service}`, lower-cased, at most 255 characters |
| Labels on the image | The build's own `labels`, then `com.docker.compose.project`, `com.docker.compose.service` and `dockmin.build.digest`, which the product sets last |
| Build digest | SHA-256 over the context's digest, the Dockerfile path, the resolved arguments, the target and the labels |
| No image at the tag | Built |
| Image with this stack's project label and the same build digest | Reused: no build, no base pulled |
| Same project label, another digest | Built, and the tag moves to the new image |
| `Rebuild the images` ticked | Every service that builds is built, whatever the digest |
| Image with no project label of this stack | Refused: `An image with this name exists on the host and does not belong to this stack.` Nothing is moved. When its label is a valid project name, the message ends `It belongs to the Compose project {name}.` |
| Two stacks mapping to one tag | `a` with `b-c`, and `a-b` with `c`, both give `a-b-c`. The second to deploy is refused as above |
| Old image | Kept on the host, untagged, until it is removed or pruned ([Images](Usage-Images)) |

- Reuse compares the image labelled on the host, so an image removed from the host is built again.
- Removing a stack keeps its built images.

## Redeploy confirmation

The redeploy confirmation for a stack with `build` adds a panel `Images built on {environment}` and an option.

| Shown | Content |
|---|---|
| Statement | `The RUN steps of each Dockerfile below execute on {environment} while its image builds. A RUN step can do anything an unprivileged container with the default capabilities and the default network can do on that host.` |
| Table | Per service: `Service`, `Image that is replaced`, `Base images`, and the result `Built`, or `Reused` with the note `The image on the host was built from the same inputs.` |
| `Rebuild the images` | Builds every service listed, even when the host has an image built from the same inputs |
| `Pull the images again` | Also pulls every base image of a service that will build |
| Pickers | One for each base image of a service that will build |
| Conflicts | A standard user, a file that cannot be resolved and a refused plan are listed under `Resolve these before redeploying`, and the button is disabled |

The confirmation is bound to each service, tag, build digest and bases. A difference after the confirmation, or a changed context, is refused as a change since review. The `Rebuild` box does not change the binding.

## Builds and automation

| Automation | Behaviour |
|---|---|
| Container updater, webhook receiver with action `update` | Skips a Compose stack whose file has `build` |
| Webhook receiver with action `redeploy` | Redeploys the stored file without building. A service whose image on the host carries the build digest of the stored inputs is reused. Otherwise the redeploy is refused ([Stack troubleshooting](Troubleshooting-Stacks#deploy-errors)) |
| Stack restarter | Unchanged |

Automation rules: [Automation](Operations-Automation).

## Build refusals

| Refusal | Cause |
|---|---|
| Refused `build` key, build argument, label or Dockerfile construct | See [Build section](#build-section) and [Dockerfile rules](#dockerfile-rules) |
| More than 16 services build, a service name cannot make an image name, or a base is not a valid image reference | The plan is refused |
| A build argument holds a secret | `this argument holds the value of a secret and would be recorded in the image.` |
| A standard user deploys or redeploys a stack that builds | Refused |
| JSON API create or redeploy of a stack that builds | Refused |
| No trusted buildx binary was found | `Docker buildx was not found on this server.` |
| The image at a service's tag is not this stack's | Refused. Nothing is moved |
| An automated redeploy found no image built from the stored inputs | Refused |
| A base image is not on the host when the build starts | `The base image {reference} is not on the host.` |
| A base image has `ONBUILD` triggers | `The base image {reference} has ONBUILD triggers, which would run steps that were not checked.` |
| A base image has another image id after a build than when it was checked | `The base image {reference} changed while {service} was building.` |
| buildx exited with a status other than 0, or ran past its limit | The result shows `Build output` |
| Removal of a context a service builds from | Refused until the service no longer builds from it |

Messages, causes and fixes: [Stack troubleshooting](Troubleshooting-Stacks#deploy-errors).

## See also

- [Stacks](Usage-Stacks)
- [Compose file checks](Usage-Stacks-Compose-File-Checks)
- [Variables and files](Usage-Stacks-Variables-and-Files)
- [Deploy](Usage-Stacks-Deploy)
- [Build security](Reference-Security-Stacks#stack-builds)
- [Stack troubleshooting](Troubleshooting-Stacks)
