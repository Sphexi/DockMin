Security properties of stack builds, of revealing secret stack variables, and of what a Swarm stack discloses. Other security notes: [Security](Reference-Security).

## Stack builds

An administrator's Compose stack can build images on its host ([Builds](Usage-Stacks-Builds)). A `RUN` step of a Dockerfile executes on that host while the image builds.

| Item | Value |
|---|---|
| Who | Administrators only |
| Shared resources | A build can use any image on the host as a base, and every build shares the host's build cache. Neither is covered by the access rules of images or stacks |
| Residual | A `RUN` step can do anything an unprivileged container with default capabilities and the default network can do on that host, while it runs |
| Confirmation | The redeploy confirmation names each service that builds, the image tag that is replaced and the base images, and states that the `RUN` steps execute on the host |
| Automation | Never builds ([Builds](Usage-Stacks-Builds#builds-and-automation)) |
| Contexts at rest | Not encrypted. They are in the database and in every backup. Keep credentials in secret variables |
| Concurrency | At most 2 builds run at once across the server, apart from the Compose process slots |

Context:

- Only an archive uploaded to the stack. It is read as a stream that accepts regular files and directories, at most 10,000 entries and 256 MiB.
- It is written to a private directory under the data directory and deleted when the build ends.
- Symbolic links, hard links, devices, absolute names, `..` and a name used as both a file and a directory are refused.
- At most 2 archives are processed at once.

Dockerfile and build keys:

| Item | Rule |
|---|---|
| Reading | The Dockerfile is read statically before any build |
| `ONBUILD` | Refused |
| `ADD` of a URL or a Git repository | Needs `--checksum` |
| Flags | A quote, a backslash or a backtick in the flags of `RUN`, `COPY`, `ADD` and `FROM` is refused, so that no `--mount from=` is hidden from the check |
| Server files | No `build` key names a path on the server: `context` names a stored archive and `dockerfile` a path inside it |
| Refused keys | `additional_contexts`, `secrets`, `ssh`, `cache_from`, `cache_to` and `dockerfile_inline` |
| Refused mounts | `RUN --mount=type=ssh` and `RUN --mount=type=secret` |
| Frontend | `# syntax=` is refused. A frontend image would be pulled outside the binding and its code would run as the parser |
| Sandbox | `RUN --network=host`, `RUN --security`, `build.network`, `build.privileged`, `build.entitlements` and `build.extra_hosts` are refused |
| Network | Builds run in BuildKit's default sandbox with the daemon's default network |

Credentials, bases and output:

| Item | Rule |
|---|---|
| Credentials | buildx holds none: its `DOCKER_CONFIG` holds `{}`, no stack variable and no proxy variable is in its environment, and `--pull=false` is set |
| Base pulls | dockmin pulls each base through the credential set the image is bound to, then checks that the base is on the host |
| Bases with triggers | A base image with `ONBUILD` triggers is refused, because its instructions are not read |
| Bases replaced | The image id of each base is recorded when it is checked and compared after each build. A different id fails the build before `up` |
| Build arguments | A resolved argument that holds a secret variable's value or a secret file's scrubbed term is refused. Build arguments are recorded in the image history |
| Image names | A tag owned by another project is refused, never moved |
| Binary | The buildx binary is held to the trust check of the Compose binary: owned by root or the dockmin user, writable by neither group nor others ([Buildx binary](Reference-Deployment#buildx-binary)) |
| Output | Build output is scrubbed of secret values and of the data directory path, cut to 1 MiB, and never interpreted |

## Git sources

A Git-backed stack reads its Compose file and plain companion files from a repository ([Stacks from a repository](Usage-Stacks-Git)).

| Item | Fact |
|---|---|
| Validation | The fetched file and files are checked as if pasted: the intake rules, the refused constructs, the collision checks and, for a standard user, the [restrictions for standard users](Usage-Stacks-Compose-File#standard-user-restrictions). A refusal stores nothing |
| Who | Anyone who may create the stack. A fetch by a standard user runs under the same address policy as an administrator's |
| Not followed | Symbolic links, submodules, Git LFS pointers and directories. A path outside the Compose file's directory is never read: a file is named by the reference rule |
| Never read | Secret files and variable values. They stay in dockmin |
| Automation | Redeploys only after the fetched file passes the same checks with the owner's authority. A refused file leaves the previous file stored |
| Deploy | Nothing is deployed by a Pull or an edit of the source. A redeploy needs the user or an automation |
| Token | One token for each stack source, sent only to the repository's own host and removed when the address changes ([Token rules](Usage-Stacks-Git#token-rules)) |
| Remote text | Never stored or shown |

## Residual risk of builds

A `RUN` step can do anything an unprivileged container with default capabilities and the default network can do on that host, while it runs. The controls below limit what else a build reaches.

| Concern | Control |
|---|---|
| Reading the server's files | The only context is an uploaded archive, and `dockerfile` is a path inside it. `additional_contexts`, `secrets`, `ssh`, `cache_from` and `cache_to` are refused, as is every other key outside the admitted list. `RUN --mount=type=ssh` and `type=secret` are refused |
| Pulling with credentials Compose is never given | Bases are pulled by dockmin through the binding. buildx holds no credentials. `# syntax=` is refused |
| Running outside BuildKit's sandbox | `RUN --network=host`, `RUN --security`, `build.network`, `build.privileged`, `build.entitlements` and `build.extra_hosts` are refused. Builds use the default sandbox and the daemon's default network |
| A base that runs steps nobody read | A base with `ONBUILD` triggers is refused, and so is `ONBUILD` in an uploaded Dockerfile. A base whose image id changes while its service builds fails the build |
| Compose delegating the build | Compose never builds |

A frontend image named by `# syntax=` would be pulled outside the binding and run as the parser.

## Revealing stack variables

An administrator can show the value of a secret stack variable on the Variables tab of a Compose or a Swarm stack ([Variables and files](Usage-Stacks-Variables-and-Files#reveal-a-secret-variable)).

| Item | Value |
|---|---|
| Who | Administrators on a session sign-in, password or access platform |
| Not allowed | A standard user and an API token cannot reveal. No JSON route returns a secret value ([JSON API](Reference-JSON-API#not-exposed)) |
| Credential | The administrator's own dockmin password, entered again. A miss counts toward the sign-in lock ([Teams and users](Usage-Teams-and-Users#sign-in-lock)) |
| Window | 5 minutes, held on the session, covering every secret variable of every stack the administrator can open |
| Reveals | 20 for each window. Entering the password again opens a new window with none spent |
| Display | The value is shown for 60 seconds. The page script hides it sooner when the page is left |
| Caching | Every answer is sent with `Cache-Control: no-store` and the page's history cache is off |
| Standard users | See 16 `•` characters for every secret variable |
| Access platform accounts | An account created at access platform sign-in has no dockmin password, so it cannot open a window until an administrator sets one ([Teams and users](Usage-Teams-and-Users)) |

A window ends at the first of:

| Cause | Mechanism |
|---|---|
| 5 minutes pass | The window carries its own end time |
| The 20th reveal is spent | The count is kept on the session and the check refuses past 20 |
| The session ends | Expiry, idle timeout, sign-out and revocation each remove the session from use |
| The user's stored password hash changes | A password change, an administrator's reset, or a rehash of the password at sign-in |
| The user's role changes | The same database trigger as the password hash |
| The account is disabled or enabled | The same database trigger |

The trigger closes the window of every session of the user in the same transaction that changes the user.

| What the mask discloses | To whom |
|---|---|
| Whether a value has at least 24 printable characters on one line, with no leading or trailing whitespace | Administrators, on the Variables tab and on a notification channel's page ([Notifications](Administration-Notifications)) |
| Its first 4 and last 4 characters, when it qualifies | The same administrators. A value that does not qualify shows only 16 `•` characters |

Compose output:

- Secret values are scrubbed from Compose output before it is shown or stored.
- A short secret can also remove the same characters from unrelated output.

| What is recorded | Detail |
|---|---|
| `reveal_window_opened` | The user, the sign-in method and when the window ends. A refused password is a failure row with its reason |
| `stack_variable_revealed` | The user, the stack, the variable's name, a random token that identifies the stored value, when the window ends and the reveals left. Never the value, and never the password ([Activity events](Reference-Activity-Events-Stacks#reveal-and-dismissal)) |
| Notification | The event type `stack_variable_revealed` ([Notifications](Administration-Notifications-Event-Types#event-types)) |

| Residual | Detail |
|---|---|
| An administrator's password and session | Together they read every secret stack variable. Each window allows 20, a further window needs the password, and every reveal is recorded |
| A standard user with write access to a stack | They can deploy a file that copies a secret variable into a label, a readable service field or a Compose error, where they can read it ([Variables and files](Usage-Stacks-Variables-and-Files#secret-variables)) |
| A standard user who can write and deploy a stack | They can run a container that prints its own environment. A secret variable or secret file is not a boundary between users who can write the same stack |
| A browser without script | The reveal form posts to a page that holds the answer, not to a redirect. The value stays on the page until it is left |
| Posted password in a browser without script | The browser keeps the posted password with that page so that it can offer to resend it |
| Anyone with access to the host's Engine API | A value interpolated into a container's configuration is readable there ([Variables and files](Usage-Stacks-Variables-and-Files#secret-variables)) |

## What a Swarm stack discloses

| Disclosure | To whom | How |
|---|---|---|
| Whether a string equals or contains the value of a secret variable | Users who may write the stack | The refusal of a config, readable service field or object setting that holds a secret variable's value. A user who can change a stack's file or variables can try candidate strings there |
| That a name is in use on the host, and for a pre-existing object its kind and name | Users who may create stacks | The refusal for a name in use or a pre-existing object. Docker names are host-wide, so the refusal can name an object the user cannot see. Compose stacks and volume creates answer the same way |
| A secret variable's value, or a value from a secret environment file, in a service's environment | Anyone with access to the host's Engine API | The value is part of the service's configuration. dockmin shows environment values to no standard user and redacts names that look like secrets for administrators |
| The Compose file, the values of plain variables and the content of plain files | Everyone who can read the stack | Shown on the stack's pages. Credentials belong in secret variables or secret files |

Secrets and configs:

- A string of a config, of a service specification field other than environment values, or of a setting of a network, config or secret, that contains the value of a secret variable or the whole content of a secret file is refused, because every reader of the object would see it. Put such values in a secret. A Swarm stack's file that refers to a secret variable in such a place is refused at any length ([Secret values](Usage-Stacks-Swarm-Compose-File-Resources#secret-values)). A value shorter than 8 characters that the file holds as plain text is not searched for.
- A secret value is decrypted for one operation, held in memory from the variable to the Engine call, and dropped. It is in no activity row, log line, progress page, plan digest or exception.
- A secret's name carries a random token, not a digest of the value.

Registry credentials and bind mounts:

- Docker keeps the registry credential with the service. It appears in no response, activity row, log line, progress page or job result. Check results, confirmations and job pages hold no credential.
- A bind mount is available to administrators only. A path inside the stack's own directory or the dockmin server's data directory is refused for everyone, because it names a path on the dockmin server rather than on a Swarm node.

## See also

- [Security](Reference-Security)
- [Archive security](Reference-Security-Archives)
- [Builds](Usage-Stacks-Builds)
- [Variables and files](Usage-Stacks-Variables-and-Files)
- [Swarm stacks](Usage-Stacks-Swarm)
