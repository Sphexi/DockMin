Messages and reasons for stack builds: who may build, refusals, build contexts, the build section and the supported Dockerfile rules.

## Build refusals

### Reasons

| Message | Cause | Fix |
|---|---|---|
| Reason `context_in_use` | A build context cannot be removed while a service builds from it | See [Build contexts](Usage-Stacks-Builds#build-contexts) |
| `Only an administrator can deploy a stack that builds images` (reason `build_administrator_only`) | A standard user deployed a stack with `build` | See [Build refusals](Usage-Stacks-Builds#build-refusals) |
| `Builds are not available here` (reason `build_not_available`) | Builds are refused for this environment or stack | See [Build refusals](Usage-Stacks-Builds#build-refusals) |
| `Docker buildx is not available` (reason `buildx_unavailable`) | No usable buildx | See [Build refusals](Usage-Stacks-Builds#build-refusals) |
| `A build argument holds a secret` (reason `secret_in_build_arg`) | A build argument carries a secret value | See [Build refusals](Usage-Stacks-Builds#build-refusals) |
| `An image name is already in use` (reason `tag_in_use`) | A built image's name is taken | See [Build refusals](Usage-Stacks-Builds#build-refusals) |
| `The built image is missing` (reason `built_image_missing`) | A redeploy that reuses a built image found none | See [Build refusals](Usage-Stacks-Builds#build-refusals) |
| Reasons `base_missing`, `base_onbuild`, `build_failed` | A base image is missing or has `ONBUILD`, or the build failed. The `Build output` block shows the build output | See [Build refusals](Usage-Stacks-Builds#build-refusals) |

### Messages

| Message | Cause | Fix |
|---|---|---|
| `The JSON interface cannot deploy a stack that builds images.` | JSON API create or redeploy of a stack that builds | Deploy from the stack page |
| `Docker buildx was not found on this server.` | A service will build and no trusted buildx binary exists | Install buildx or set `DOCKMIN_BUILDX_BINARY` |
| `An image with this name exists on the host and does not belong to this stack.` | The image at `{stack}-{service}` has no label of this stack. May end `It belongs to the Compose project {name}.` | See [Build refusals](Usage-Stacks-Builds#build-refusals) |
| `The image built for this service is not on the host, or was built from other inputs. Deploy the stack from its page to build it again.` | An automated redeploy found no matching image | Deploy from the stack page |
| `The base image {reference} is not on the host.` | A base is missing when the build starts | Tick `Pull the images again` on the redeploy confirmation. See [Redeploy confirmation](Usage-Stacks-Builds#redeploy-confirmation) |
| `The base image {reference} has ONBUILD triggers, which would run steps that were not checked.` | A base has `ONBUILD` triggers | Use another base |
| `The base image {reference} changed while {service} was building.` | The base's image id changed during the build | Retry |
| `The image build did not finish in time.` | A build ran 30 minutes | The limit is fixed. See [Limits](Reference-Limits-Stacks#build-contexts-and-builds) |
| `A stack can build at most 16 services.` | Over 16 services build | See [Limits](Reference-Limits-Stacks#build-contexts-and-builds) |
| `The service name cannot make an image name.` | The service name cannot form a tag | Rename the service |
| `this argument holds the value of a secret and would be recorded in the image.` | A build argument contains a secret value | See [Build refusals](Usage-Stacks-Builds#build-refusals) |
| `build secrets are not supported.` / `SSH forwarding is not supported.` / `importing a build cache is not supported.` / `exporting a build cache is not supported.` / `multi-platform builds are not supported.` / `additional build contexts are not supported.` | Unsupported `build` keys | Remove the key |
| `dockmin pulls the base images itself.` / `dockmin names the built image.` | `build.pull` or `build.tags` is set | Remove the key |
| `an inline Dockerfile is not supported; add a Dockerfile to the context.` | `dockerfile_inline` | Add a Dockerfile to the context |
| `an image name cannot be set beside `build`; dockmin names the built image.` | `image` beside `build` | Remove `image` |
| `this build option changes how the build runs and is not supported.` / `this build option is not supported.` | A refused or unknown build key | Remove it |
| `Dockerfile line {N}: {message}` | A refused Dockerfile construct, for example `this instruction is not recognised.`, `ONBUILD is not supported.`, `the `syntax` parser directive is not supported.`, `a Dockerfile needs a FROM instruction.` | Correct the line |

## Build contexts

| Message | Cause | Fix |
|---|---|---|
| `No build context named `{name}` is added to this stack.` / `Name a build context added to this stack, as `name` or `./name`.` | `build.context` names no stored context, or is not a reference | Upload the context or correct the name |
| `The file is not a readable .tar or .tar.gz archive.` / `The archive holds no files.` | Malformed or empty context upload | Upload a valid archive |
| `The archive holds more entries than the limit allows.` / `A file in the archive is larger than the extracted size limit.` | Upload over a limit | Reduce the archive |
| `The archive holds an entry header larger than the limit allows.` | One entry carries more than 16 pax or GNU long name headers, or those headers total more than 1 MiB. Refusal code `header_too_large` | Rebuild the archive with shorter names and fewer extended attributes |
| `The archive extracts to more than the extracted size limit.` / `The archive is larger than 16 MiB.` | Upload over a limit | Reduce the archive |
| `The archive holds an entry that is not a regular file or a directory.` / `The archive holds an entry with an absolute name.` / ``The archive holds an entry whose name contains `..`.`` | Archive rule broken. `Entry: {name}` follows | Rebuild the archive |
| `The archive holds an entry with a name that is too long.` / `The archive holds an entry with an unusable name.` | Archive rule broken. `Entry: {name}` follows | Rebuild the archive |
| `The archive holds the same name twice.` / `The archive uses a file name as a directory.` | Archive rule broken. `Entry: {name}` follows | Rebuild the archive |
| `A stack holds at most 32 build contexts and 64 MiB of archives in total.` | Context count or total size | Remove a context |
| `app is still used at services.web.build.` | Remove of a context a service builds from | Edit the Compose file first |

## Build section

Each message follows the Compose path, such as `services.web.build.args`.

| Message | Cause | Fix |
|---|---|---|
| `use a relative path inside the context, without `..` or `$`.` | `build.dockerfile` is absolute, empty, has `..`, `$`, a backslash or a control character | Use a relative path inside the context |
| `name a stage of the Dockerfile, without `$`.` | `build.target` is not a valid stage name | Use a stage name |
| `name a build context, or give a mapping with a `context`.` | `build` is neither text nor a mapping | Write `build: name` or a mapping with `context` |
| `a build can have at most 100 arguments.` | Over 100 build arguments | Remove some |
| `use letters, digits and '_', starting with a letter or '_'.` | A build argument name breaks the grammar | Rename it |
| `this argument is already set.` | A build argument name is repeated | Remove the repeat |
| `this name is reserved because it changes how the build runs.` | A build argument has a reserved name | Rename it |
| `give the argument a value, as NAME=value.` | A build argument has no value | Give it a value |
| `a build can set at most 100 labels.` | Over 100 build labels | Remove some |
| `this label is already set.` | A build label key is repeated | Remove the repeat |
| `the stack membership labels are set by the product.` | A build label key starts `com.docker.compose.` or `com.docker.stack.` | Remove the label |

## Dockerfile rules

Each message reads `Dockerfile line {N}: {message}`, or `Dockerfile: {message}` when it concerns the whole file.

| Message | Cause | Fix |
|---|---|---|
| `a Dockerfile can be at most 1 MiB.` | The Dockerfile is over 1 MiB | Shorten it |
| `a Dockerfile must be UTF-8.` | Not valid UTF-8 | Save as UTF-8 |
| `a Dockerfile cannot contain control characters.` | A control character other than tab | Remove it |
| `` `{path}` is not a file in the build context. `` | `build.dockerfile` names no file of the context | Correct the path or the archive |
| `this instruction is not recognised.` | An instruction outside the supported set | Remove it |
| `only ARG can come before the first FROM.` | Another instruction precedes the first `FROM` | Move it |
| `a Dockerfile needs a FROM instruction.` | No `FROM` | Add one |
| `the `syntax` parser directive is not supported.` | A `syntax` directive, or a comment that looks like one | Remove it |
| `the `escape` parser directive must be the first line, and a backslash or backtick.` | `escape` is misplaced or has another value | Move it to the leading block |
| `the `{name}` parser directive can be given once.` | A directive repeated | Remove the repeat |
| `FROM takes an image, and optionally AS and a stage name.` | Malformed `FROM` | Correct it |
| `this FROM flag is not supported.` | A `FROM` flag other than `--platform` | Remove it |
| `only $NAME and ${NAME} can be used in a FROM reference.` | Another `$` form | Use `$NAME` or `${NAME}` |
| `the variable {name} in this FROM reference has no value.` | No `ARG` default and no build argument | Set one |
| `quotes and escapes are not supported in a FROM reference.` | Quotes or escapes in the reference | Remove them |
| `this FROM reference is not a plain image reference.` | White space or other forms | Write a plain reference |
| `` `{reference}` is not a valid image reference. `` | The resolved reference does not parse | Correct it |
| `this stage name is not valid.` / `this stage name is already used.` | Bad or repeated stage name | Rename |
| `--from takes a stage name or an image, without variables.` | `$` in a `--from` value | Write it out |
| `this --from value names a stage that does not exist yet.` / `this --from value is not a stage or a plain image reference.` | `--from` names a later stage or something else | Correct it |
| `RUN --mount=type=ssh is not supported.` / `RUN --mount=type=secret is not supported.` | Unsupported mount types | Remove the mount |
| `this RUN --mount type is not supported.` | A type other than `bind`, `cache`, `tmpfs` | Use a supported type |
| `a variable cannot be used for the type or source of a mount.` | `$` in `type` or `from` | Write it out |
| `RUN --mount needs a value.` / `this RUN --mount value cannot be read.` | Malformed mount | Correct it |
| `RUN --network can be default or none.` | Another network value | Use `default` or `none` |
| `RUN --security is not supported.` / `this RUN flag is not supported.` | Unsupported `RUN` flag | Remove it |
| `ONBUILD is not supported.` | `ONBUILD` anywhere | Remove it |
| `quotes, backslashes and backticks are not supported in flags.` | A quote, backslash or backtick in a flag | Remove it |
| `ADD from a URL or a Git repository needs --checksum, and a variable cannot name its source.` | Remote `ADD` without a checksum, or `$` in a source | Add `--checksum=` and write the source out |
| `this heredoc delimiter is not supported.` / `this heredoc is not terminated.` | `$` in a delimiter, or no terminator | Correct it |
| `a quote is not closed.` | Unclosed quote in `ARG` | Close it |

## See also

- [Stack troubleshooting](Troubleshooting-Stacks)
- [Builds](Usage-Stacks-Builds)
- [Compose file](Usage-Stacks-Compose-File)
