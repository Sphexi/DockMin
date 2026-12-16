Limits on Swarm stacks, services, service logs, tasks, configs and secrets. Compose stack limits are on [Stacks](Reference-Limits-Stacks).

## Swarm stacks

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Services|50|Swarm stack|`A stack can have at most 50 services.`|
|Networks the stack creates|50|Swarm stack|`A stack can create at most 50 networks.`|
|Volumes the stack uses|50|Swarm stack|`A stack can use at most 50 volumes.`|
|Configs, secrets|50 each|Swarm stack|`A stack can have at most 50 configs.`, `A stack can have at most 50 secrets.`|
|Replicas per service|100 standard, 1000 administrators|Swarm stack|`A service can run at most {N} replicas.`|
|Config content, config file|1 byte to 128 KiB|Swarm stack|`Content must be from 1 byte to 128 KiB.`|
|Secret value, secret file|1 byte to 64 KiB|Swarm stack|`A secret must be from 1 byte to 64 KiB.`|
|Secret value searched for in configs and service strings|8 characters or more|Swarm stack|A shorter value is refused only where the file refers to its variable ([Secret values](Usage-Stacks-Swarm-Compose-File-Resources#secret-values))|
|Compose file|128 KiB|Swarm stack|Refused|
|File of a Swarm stack|64 KiB|Swarm stack files|Refused|

## Swarm stack list and dismissal

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Swarm stack list|500 rows|Swarm stack list|The list names the count and the first 500 by name, and says to narrow the filter. Under a sort, the sort applies only to the entries shown|
|`Name contains` filter|128 characters|Swarm stack list|Refused|
|Leftover objects listed per kind (configs, secrets, networks, volumes)|20|Swarm stack page|`and {N} more not listed`|
|Objects named by one dismissal of a namespace|500 in all|Dismiss a namespace|The dismissal names no more|
|Services shown in the logs of a stack|20|Swarm stack logs|`N more services are not shown; filter by service.`|

The form of a Swarm stack page is limited to 256 KiB in total ([Configs and secrets](#configs-and-secrets)).

## Compose translation

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Placement constraints per service|32, each at most 256 characters|Swarm stack file|Refused|
|Placement preferences per service|8|Swarm stack file|Refused|
|Network attachments per service|32|Swarm stack file|Refused|
|Aliases per network of a service|16, including the service key added as an alias|Swarm stack file|Refused|
|Service, container and mount-volume labels of one service|64 KiB together|Swarm stack file|Refused|
|Service and network name|63 characters|Swarm stack file|The key is refused at its path|
|Config and secret name|64 characters, leaving 13 for the suffix|Swarm stack file|The key is refused at its path|
|Healthcheck duration|0, or 1ms to 24h|Swarm stack file|Refused|
|Published ports in one file|1024|Swarm stack file|The file is refused and nothing else is compared|

## Reads of one Swarm stack

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Objects one plan reads from a host at once|8|Check, create, redeploy confirmation, deploy, redeploy|The next read waits|
|Digest lookups one plan runs at once|4 per registry, 8 in all|Redeploy confirmation, deploy, redeploy|The next lookup waits|
|Config list of one stack|32 MiB per spelling of the stack's name|Stack page, plans, stack logs, restart, automation|`This host reports more config data than can be listed here (limit 32 MiB).`|
|Config lists of one stack|8, one per spelling of its name|The same|The configs of every stack are read in one list of 32 MiB|
|Config list of all stacks|32 MiB|Swarm stack list, create, import, remove, forget, adopt, dismiss|The same message|

Docker sends the full content of each config it lists.

## Deploy and remove timing

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Time for the Engine calls of one deploy, redeploy or remove|`DOCKMIN_COMPOSE_TIMEOUT_SECONDS`, counted from the start of the sequence|Swarm stack operation|The operation reports that what it did on the host is not known|
|Settling time after that deadline|30 seconds|Swarm stack operation|The row records an unknown outcome and a second row follows when the operation ends|
|Retry of a network still in use on remove|One retry after 2 seconds|Swarm stack remove|The network is kept and reported|

Running stack operations, finished stack jobs and Compose process limits are shared with Compose stacks ([Stacks](Reference-Limits-Stacks)).

## Swarm services

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| Replicas per service | 0 to 1000 for administrators, 0 to 100 for standard users | Service create, edit and scale | Refused: `Replicas must be between 0 and {maximum}.` |
| Service name | 63 characters | Service create | Refused |
| Command | 4096 characters | Service create and edit | Refused |
| Environment variables per service | 100 rows; names and values together 64 KiB | Service create and edit | Refused |
| Labels per service | 64 rows; service, container and mount-volume labels together 64 KiB | Service create and edit | Refused |
| Published ports per service | 64 rows | Service create and edit | Refused |
| Networks per service | 32 rows, each with up to 16 aliases | Service create and edit | Refused |
| Mounts per service | 64 rows | Service create and edit | Refused |
| Configs, secrets per service | 64 rows each | Service create and edit | Refused |
| Placement constraints per service | 32, each at most 256 characters | Service create and edit | Refused |
| Placement preferences per service | 8 | Service create and edit | Refused |
| Health check command | 4096 characters | Service create and edit | Refused |
| Host entries | 32 | Service create and edit | Refused |
| Name servers, search domains, resolver options | 8 each | Service create and edit | Refused |
| Dropped or added capabilities | 64 each | Service create and edit | Refused |
| Kernel parameters | 64 | Service create and edit | Refused |
| Resource limit rows | 32 | Service create and edit | Refused |
| Log options | 16 rows | Service create and edit | Refused |
| Name suggestions on the form | 200 of each kind | Service form | The list is cut |
| Nodes named in a force update confirmation | 50 | Force update | `and N more nodes` |
| Services named in a node drain or pause confirmation | 50 | Node drain, node pause | `and N more services` |
| Node labels | 64 rows; keys 255 characters; values 4,096 characters; 64 KiB together | Node label edit | Refused. Stored labels over these limits: `labels_truncated` |
| Services named in a node label confirmation | 20 | Node label edit | `and N more` |
| Candidate environments probed for a node | 16; 4 seconds each | Named volume on a service pinned to another node | No node resolves |
| Services in a Swarm stack restart | 200 | `stack-restarter` | The stack is counted `deferred` |
| Tasks listed | 500 | A service's Tasks tab, a node page, the JSON task route | `Only the newest N tasks are shown.` and `and N older tasks not listed.` |
| Task and update message length | 512 characters | Task and update messages | Cut with `…` |

Docker error text shown to administrators is cut at 300 characters ([Engine replies](Reference-Limits-Requests-and-Engine-Replies#engine-replies)). Lists read from the host over their size limit (16 MiB for tasks and services, 4 MiB for nodes, 32 MiB for configs, 16 MiB for secrets) read:

- Task or node list: `This host reports more Swarm data than can be listed here.`
- Service list: `This host reports more service data than can be listed here (limit 16 MiB).`
- Config list: `This host reports more config data than can be listed here (limit 32 MiB).`
- Secret list: `This host reports more secret data than can be listed here (limit 16 MiB).`

## Service logs

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| Newest lines (`tail`) | 0 to 5000, default 200; the download also accepts `all` | Service logs | `Choose a number of lines from 0 to 5000.` |
| Recent lines without JavaScript | 1000 lines, 1 MiB, 30 seconds | Service logs | Older lines are left out and the page says so |
| Download with a tail | 32 MiB | Service log download | Older lines are left out |
| Download | 100,000 lines, 32 MiB, 120 seconds | Service log download | The file ends with `[output stopped at the …]` |
| Live log views | Count toward the shared live view limits: [Live views](Reference-Limits-Containers#logs-and-stats) | Service logs | `Too many live views are open` |

## Configs and secrets

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| Config name, secret name | 64 characters | Config and secret create | Refused |
| Config content | 1 byte to 128 KiB | Config create | `Content must be at most 128 KiB.` |
| Config content shown | The first 64 KiB | Config page | `Only the start is shown.` |
| Secret value | 1 byte to 64 KiB | Secret create | `The value must be at most 64 KiB.` |
| Config or secret labels | 64 rows; keys 255 characters; 64 KiB together | Config and secret create and label edit | Refused |
| Secret driver options | 16 rows; keys 64 characters; values 1,024 characters | Secret create, Swarm stack secret | Refused |
| Secret drivers listed | 100 | Secret create form | The list is cut |
| Secret driver name | 128 characters | Secret create, Swarm stack secret | Refused |
| Config or secret list filters | 128 characters | Config and secret lists | Refused |
| Services listed in a config or secret removal confirmation | 10 | Config and secret removal | A count of the others |
| Service list filters | 128 characters | Service list | Refused |
| Form of a Swarm page | 256 KiB in total | Every Swarm page form | Refused |

## See also

- [Limits](Reference-Limits)
- [Stacks](Reference-Limits-Stacks)
- [Requests and Engine replies](Reference-Limits-Requests-and-Engine-Replies)
- [Swarm](Usage-Swarm)
