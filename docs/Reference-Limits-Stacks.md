Limits on Compose stacks: the Compose file, variables, companion files, builds, operations, logs, adoption and removal. Swarm stack limits are on [Swarm](Reference-Limits-Swarm).

## Compose stack limits

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Services|50|Compose stack|`A stack can have at most 50 services.`|
|Networks the project creates|50|Compose stack|`A stack can create at most 50 networks.`|
|Volumes the project creates|50|Compose stack|`A stack can create at most 50 volumes.`|
|`scale`, `deploy.replicas` per service|20|Compose stack|`A service can run at most 20 replicas.`|
|`container_name`|Not 64 hexadecimal digits|Compose stack|`A container name cannot look like a container id.`|
|Compose file|131,072 bytes (128 KiB)|Each stack Compose file|Refused by the route|
|YAML aliases|64|Compose file|`The Compose file uses more than 64 YAML aliases.`|
|YAML nesting|64 levels|Compose file|`The Compose file nests more than 64 levels deep.`|
|Values after alias and merge expansion|200,000|Compose file|`The Compose file expands to more than 200,000 values once aliases and merge keys are resolved.`|
|Compose check time|30 seconds|Compose check|—|
|Companion Compose file nesting|4 levels below the stack's file|Companion Compose files|`Compose files nest more than 4 levels deep.`|
|Image tag|255 characters|Stack build|—|

The limits apply to everyone. The field is the Compose path.

### Collision check

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Host ports|1024 per file|Collision check|—|
|Refusals or warnings listed|20|Collision check|`and N more.`|
|Stopped or restarting containers read|50|Collision check|—|
|Port bindings of one stopped or restarting container|512|Collision check|—|

## Variables and companion files

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Variables per stack|100|Stack variables|`At most 100 variables are allowed.`|
|Variable value|8 KiB, one line|Stack variables|`A value can be at most 8 KiB.`|
|Variable names and values together|64 KiB|Stack variables|`Variables can total at most 64 KiB.`|
|Companion files per stack|20|Stack files|`At most 20 files are allowed.`|
|File name|128 characters|Companion file|—|
|One companion file|1 byte to 64 KiB (65,536 bytes)|Companion file|`A file can be at most 64 KiB.`|
|All companion files of a stack|128 KiB (131,072 bytes)|Stack files|`Files can total at most 128 KiB.`|
|Create or adopt form|256 KiB in all|Create and adopt forms|Add further files one at a time on the Files tab|

### Reveal a secret variable

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Reveal window|5 minutes from the password, covering every secret variable of every stack the administrator can open|Reveal of a secret variable|The window ends. Entering the password again opens a new one|
|Reveals per window|20|Reveal of a secret variable|Further reveals are refused until a new window is opened|
|A revealed value stays visible|60 seconds|Revealed value|The value is hidden|

## Build contexts and builds

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Build contexts per stack|32|Stack|`A stack holds at most 32 build contexts and 64 MiB of archives in total.`|
|One archive as uploaded|16 MiB|Build context upload|—|
|All archives of a stack|64 MiB|Stack|`A stack holds at most 32 build contexts and 64 MiB of archives in total.`|
|Entries in one archive|10,000|Build context|The context is refused|
|Metadata headers of one entry (pax and GNU long name)|16 headers and 1 MiB together|Build context|`The archive holds an entry header larger than the limit allows.`|
|Extracted size|256 MiB, one file or all files together|Build context|The context is refused|
|Entry name|255 bytes of UTF-8|Build context|—|
|Upload request time|No body data for 15 seconds, or a body that takes over 300 seconds|Build context upload|`408`|
|Archives validated, extracted or read at once|2, server-wide|Build context validation|The validation waits|
|Build arguments per build|100|Stack build|`a build can have at most 100 arguments.`|
|Build labels per build|100|Stack build|`a build can set at most 100 labels.`|
|Build argument or label value|8 KiB, one line|Stack build|`a value can be at most 8 KiB.`|
|Dockerfile|1 MiB|Stack build|—|
|Services that build in one deploy|16|Stack deploy|`A stack can build at most 16 services.`|
|Builds at once|2, server-wide, apart from the Compose process slots|Stack build|—|
|One build|30 minutes|Stack build|The operation limit is `DOCKMIN_COMPOSE_TIMEOUT_SECONDS` plus 30 minutes for each build that will run|
|Build output kept|The last 1 MiB|Stack build|The output is cut|

## Deploy and operations

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Running stack operations per user|2|Compose and Swarm stack operations|`You have 2 stack operations running. Wait for one to finish.`|
|Running stack operations per instance|4. Compose and Swarm stack jobs share the limit, and JSON operations count while they run|Compose and Swarm stack operations|`This server is running as many stack operations as it allows. Try again shortly.`|
|Problems listed on a stack job page|50, each with a path of 256 characters and a reason of 1024|A refused stack job|`and {n} more problems not listed.` Longer text is cut|
|Finished stack jobs kept|15 minutes, at most 64. Jobs are held in memory and lost on restart|Stack jobs|The job page is not found|
|Containers named on a redeploy, restart or forced-redeploy confirmation|200|Confirmations|`and N more containers not listed`|
|Compose file checks at once|2|Compose `config`, `version`|Separate from the slots of commands that act on a host. A check waits up to 5 seconds. Then `The server is busy. Try again shortly.`|
|Compose commands on hosts at once|4|Compose invocation|An operation waits up to 30 seconds. Then `The server is busy. Try again shortly.`|
|Compose operation time|`DOCKMIN_COMPOSE_TIMEOUT_SECONDS` (default 600, 60 to 3600), plus 30 minutes for each image built. Version 10 seconds, check and container list 30 seconds|Compose invocation|The process is stopped and the outcome is unknown|
|Compose standard output|8 MiB|Compose invocation|`Docker Compose produced more output than dockmin accepts.`|

## Stack logs

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Containers read in one stack log view|20 after the service filter|Stack logs|`N more containers are not shown; filter by service.`|
|Stack log views per environment|3, streams, downloads and recent-lines reads together. A download counts until it ends. 1 per standard user, and 2 of the 3 for standard users together|Stack logs|`Too many live views are open`, or for a standard user `You already have a stack log view open in this environment. Close it, then try again.`|
|Newest lines per container|At most 500 in the live stream. 0 to 10000 or `all` in a download. A download without a count reads 500 per container|Stack logs|The value is limited|
|Merged stack log output|At most containers × newest lines and 4 MiB of line text|Stack logs|The oldest lines are dropped: `[older lines were left out of the merged output]`|
|Initial read of a stack log|30 seconds|Stack logs|`[older lines may be missing: reading stopped at the 30-second limit]`|
|Download with a newest-lines count|100,000 lines and 32 MiB kept, merged in memory|Stack log download|Older lines are dropped and the file begins `[older output was left out: the download is limited to 100000 lines and 32 MiB]`|
|Download written|100,000 lines, 32 MiB, 120 seconds|Stack log download|The file ends `[output stopped at the 100000-line limit]`, `[output stopped at the 32 MiB limit]` or `[output stopped at the 120-second limit]`|
|Read without JavaScript|1000 lines per container, 1 MiB of output, 30 seconds|Stack log page|`Without script this page shows at most 1000 lines from each container.`, `Older lines were left out: the output is cut at 1 MiB.`|

## Git fetches

Limits of a stack's Git source and of the fetches that read it. A custom template from a repository uses the same fetch limits ([Custom templates](Operations-Templates-Custom)).

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Repository address|400 characters|Git source form|`Use at most 400 characters.`|
|Branch or tag name|255 characters|Git source form|The form is refused|
|Compose file path|256 characters, at most 16 segments|Git source form|The form is refused|
|User name|256 characters|Git source form|The form is refused|
|Access token|8 to 1,024 printable characters|Git source form|`The token is 8 to 1024 printable characters without spaces.`|
|Fetches at once|2 for each user and 4 across the instance, shared by create, Pull, template create and Refresh, `stack-git-syncer` and webhook `sync`|Git fetch|`git_busy`: `Too many repository fetches are running. Try again shortly.` A page answers `429`|
|Discovery and `ls-refs` reply|1 MiB each|Git fetch|`git_too_large`|
|Discovery and `ls-refs` time|20 seconds each|Git fetch|`git_timeout`|
|One fetch|60 seconds for the whole of one fetch|Git fetch|`git_timeout`|
|Pack on the wire|32 MiB|Git fetch|`git_too_large`|
|Content after inflating|64 MiB in all|Git fetch|`git_too_large`|
|One file|1 MiB inflated. A server that supports object filters holds back files over 256 KiB|Git fetch|`git_too_large`, or `git_file_too_large` for a held-back file|
|One directory listing|4 MiB inflated|Git fetch|`git_too_large`|
|Objects in a pack|50,000|Git fetch|`git_too_large`|
|Delta chain|50 deep|Git fetch|`git_too_large`|
|Redirects|3, on the first request only|Git fetch|`git_too_many_redirects`|
|Compose file read|128 KiB|Git fetch|Refused as a pasted file is|
|Companion files read|20 files, 64 KiB each, 128 KiB in all|Git fetch|Refused as pasted files are|
|Stacks examined for a pattern|200 for each run|`stack-git-syncer`|The rest are counted `deferred`|

## Adopt

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Projects listed as not managed|200|Adopt list|The list shows the first 200|
|Compose files read from a project|8|Adopt|The project needs a file|
|Compose file read from a host|128 KiB each|Adopt|The file is refused|
|Referenced file or environment file read from a host|64 KiB each|Adopt|The file is refused|
|Referenced files of an adopted project|20 files and 128 KiB in total. `include` and `extends` nest at most 4 levels|Adopt|The project needs a file|
|Working directory of a project|1,024 bytes|Adopt|The project needs a file|
|Services in a generated file|64|Adopt|The project needs a file|
|Secret value written as a variable in a generated file|One line, at most 8 KiB|Adopt|The file is refused|
|Held results of a read from the host|15 minutes. 32 in all and 8 per user, oldest dropped first|Adopt|`The read has expired`|

## Remove and projects not managed here

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Containers listed on the remove confirmation|200|Stack remove|`and N more containers not listed`|
|Leftover volumes or networks listed per project|20 of each|Projects not managed here|—|
|Objects of a project that can be dismissed|500|Projects not managed here|—|
|Images pulled with a picker on a check|50|Stack check|—|

## See also

- [Limits](Reference-Limits)
- [Git sources](Usage-Stacks-Git)
- [Swarm](Reference-Limits-Swarm)
- [Stacks](Usage-Stacks)
- [Requests and Engine replies](Reference-Limits-Requests-and-Engine-Replies)
