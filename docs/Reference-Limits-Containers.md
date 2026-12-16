Limits on the container list, container page, create form, logs, stats, batch actions, restart chains, terminals and container files.

Container create and recreate jobs count toward the running-job limits in [Automation and jobs](Reference-Limits-Automation-and-Jobs#transfer-jobs). Container export and import limits are on [Export and import](Reference-Limits-Export-and-Import).

## Create form

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| Environment variable rows | 100 | Create form | `At most {limit} {group} are allowed.` |
| Label rows | 64 | Create form | `At most {limit} {group} are allowed.` |
| Port rows | 32 | Create form | `At most {limit} {group} are allowed.` |
| Mount rows | 32 | Create form | `At most {limit} {group} are allowed.` |
| Network rows | 8 | Create form | `At most {limit} {group} are allowed.` |
| Device rows | 16 | Create form | `At most {limit} {group} are allowed.` |
| Extra host rows | 32 | Create form | `At most {limit} {group} are allowed.` |
| Log option rows | 16 | Create form | `At most {limit} {group} are allowed.` |
| Ports covered by port mappings, ranges expanded | 4096 | Create form | `Port mappings may cover at most 4096 ports in total.` |
| Environment variable name and value characters | 64 KiB | Create form | `Environment variables must total at most 64 KiB.` |
| Label key and value characters | 64 KiB | Create form | `Labels must total at most 64 KiB.` |
| Suggested volume names, suggested network names | 200 each | Create form | The list is cut at 200 names. A name that is not suggested can still be typed |

## Container list and page

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| Container name filter | 64 characters | Container list | The field is refused with its message |
| Container image filter | 128 characters | Container list | The field is refused with its message |
| Container stack filter | 128 characters | Container list | The field is refused with its message |
| Container label filters | 5 labels, each 256 characters | Container list | The field is refused with its message |
| Label keys and values kept per container | 65,536 characters | Container list and page | `com.docker.compose.project` and `com.docker.stack.namespace` are always kept; other labels are kept in document order and the rest are dropped. The Stack column reads `Labels truncated`, and a label filter cannot match a dropped label |
| Labels, mounts, networks, environment variables shown | First 500 each | Container page tabs | The tab reads `Only the first entries are shown.` |
| Ports shown | First 20 | Container list and page | The rest are counted as `and N more` |
| Aliases per network shown | First 10 | Networks tab | The rest are not shown |
| Command and entrypoint shown | 2048 characters | Container page, administrators | The text is cut |

Engine reply limits for the container list and container detail are on [Engine replies](Reference-Limits-Requests-and-Engine-Replies#engine-replies).

## Logs and stats

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| Newest lines | 0 to 10000 | Log tab; the download accepts `all` | The field is refused with its message |
| Since and until value | 40 characters | Log tab and download | The field is refused with its message |
| Log filter | 128 characters | Log tab and download | The field is refused with its message |
| Lines held in the page | 1000, 5000 or 20000 as chosen | Log tab | The oldest lines are discarded |
| Log stream lifetime | 300 seconds | Log tab | The browser reconnects and resumes after the last line shown |
| Log line length | 16 KiB | Log tab | The line is cut and ends with `…[line truncated]` |
| Recent lines without JavaScript | 200 by default, 1000 at most | Log tab | A larger value reads 1000 and the page says `Without script this page shows at most 1000 lines.` |
| Recent-lines output | 1 MiB | Log tab without JavaScript | The newest complete lines that fit are kept: `The output was cut at 1 MiB, so only the newest complete lines that fit are shown.` |
| Recent-lines read time | 30 seconds | Log tab without JavaScript | A read still running then ends and the lines read so far are shown as cut |
| Log download lines | 100,000 | Log download | The file ends with `[output stopped at the 100000-line limit]` |
| Log download size | 32 MiB | Log download | The file ends with `[output stopped at the 32 MiB limit]` |
| Log download time | 120 seconds | Log download | The file ends with `[output stopped at the 120-second limit]` |
| Live views per user | 4, shared by stats streams, log streams, log downloads and recent-lines reads. Swarm service log streams count toward the same limit | Stats and Logs tabs, Swarm service logs | `Too many live views are open` |
| Live view of a log download | Held until the response ends or the client leaves | Container, service and stack log downloads | Counted in the limits above and below |
| Live views per instance | 64, of which standard users together may hold 48. Swarm service log streams count toward it | Stats and Logs tabs, Swarm service logs | `Too many live views are open` |
| Stats reading interval | One reading every 2 seconds at most | Stats tab | Readings arrive no faster |
| Stats stream lifetime | 300 seconds | Stats tab | The browser reconnects and takes a view again |
| Stats chart history | Newest 90 readings | Stats tab | Older readings are dropped |

## Batch actions

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| Containers in one batch | 1 to 25 distinct containers | Batch actions and batch remove | A selection outside the limit is refused |
| Volumes listed in a remove confirmation | First 20 | Remove, batch remove | The rest read `and N more not listed` |

## Restart chains and recreate

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| Joiners followed on a restart or recreate | 50 containers, 8 levels deep | Restart, recreate | The rest are counted as omitted and not restarted or changed |
| Wait for a container in a restart chain | 90 seconds each | Restart | The container is not restarted |
| Wait budget of one restart | 90 seconds for a request, batch or API call; 600 seconds for an automation run | Restart | Containers still waiting are not restarted |
| Wait for the container a joiner follows | 90 seconds for a web request or API call; 600 seconds for an automation run | Recreate | The joiner is not changed |

## Interrupted recreates

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| Reading a host after a step it did not answer | 60 seconds, every 2 seconds | Recreate, a start of dockmin | Nothing more is changed. The containers left are named in the activity log |
| Confirming a step of the recovery | At least 15 seconds | Recreate, a start of dockmin | As above |
| Trying an open recreate again | Every 5 minutes, for reachable environments | Recreate | It is tried again |
| One more look after a step that got no answer | The stop timeout plus 2 minutes after the recreate began | Recreate | A changed state is reported |
| A stop by hand taken for the recreate's own | The stop timeout plus 10 seconds after it | A start of dockmin, every 5 minutes | The original is started again |
| Age of a recreate that is still put back later | 6 days | Recreate | It is reported and left |
| Recreates settled in one pass | 500, in 8 environments at once | Recreate | The rest wait for the next pass |

## Terminals

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| Terminals per user | 2 | Terminal and attach | `You have 2 terminals open. Close one, then try again.` |
| Terminals per instance | 16 | Terminal and attach | `This server has reached its limit of open terminals. Try again shortly.` |
| Idle | 15 minutes without input; a warning at 14 minutes | Terminal and attach | The terminal closes. Output does not count as input |
| Session length | 4 hours | Terminal and attach | The terminal closes |
| Access re-check | Every 60 seconds; three failed checks in a row end the session | Terminal and attach | The terminal closes |
| Command | 1024 characters, 64 words | Terminal form | The form is refused |
| Working directory | 1024 characters | Terminal form | The form is refused |
| User | 256 characters | Terminal form | The form is refused |
| Terminal scrollback | 5000 lines | Terminal and attach | The oldest lines are discarded |
| Terminal input and WebSocket message | 64 KiB input, 65,536 bytes per message | Terminal and attach | A larger message closes the terminal |
| Output in flight | 512 KiB unacknowledged by the browser | Terminal and attach | dockmin stops reading the container's output until the browser catches up |
| Terminals and the instance request limit | A terminal counts toward `DOCKMIN_MAX_CONCURRENT_REQUESTS` while it is open, and toward the process total of live views: 64, and 48 for standard users together | Terminal and attach | A new terminal is refused |

## Container files

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Entries kept in a listing|1,000|Container files|`The listing stopped at its limit of entries after <n> entries. More may exist in this directory.`|
|Archive read for a listing|64 MiB|Container files|`The listing stopped at its size limit after <n> entries. More may exist in this directory.`|
|Time for a listing|30 seconds|Container files|`The listing stopped at its time limit after <n> entries. More may exist in this directory.`|
|Long name or link header|64 KiB|Container files listing|`malformed`|
|Path|4,096 bytes|Container files|The request is refused|
|Listings at once|2 for each user and 8 across the instance|Container files|`429` with `Retry-After`|
|Downloads at once|1 for each environment and 2 across the instance|Container file download|`429` with `Retry-After`|
|Silence from the host|60 seconds without a byte|Container file download|The download ends, `unreachable`|
|Size of a download|None|Container file download|—|

Details: [Container files](Usage-Containers-Files).

## See also

- [Limits](Reference-Limits)
- [Requests and Engine replies](Reference-Limits-Requests-and-Engine-Replies)
- [Containers](Usage-Containers)
- [Configuration](Reference-Configuration)
