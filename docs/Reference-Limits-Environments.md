Limits on environment connection tests, snapshot refresh, TLS material, environment names and lists, and the adoption review.

## Connection test

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| DNS lookup | 5 s | Environment connection test | `The name lookup did not finish within 5 seconds.` |
| TCP connection | 5 s per address; up to 3 resolved addresses are tried | Environment connection test | `The connection timed out after 5 seconds. The host is down or a firewall is dropping the packets.` |
| Socket | 5 s | Environment connection test | `Opening the socket did not finish within 5 seconds.` |
| TLS handshake | 10 s, including the wait for the first reply to a ping request | Environment connection test | `The TLS handshake did not finish within 10 seconds.` After the handshake: `The TLS handshake completed, but the server did not answer a request within 10 seconds.` |
| Docker Engine | 10 s | Environment connection test | `The Engine did not finish within 10 seconds.` |
| Whole test | 30 s | Environment connection test | `The test reached its overall time limit of 30 seconds.` |
| Engine reply read | 1 MiB | Environment connection test | `The endpoint sent far more data than a Docker Engine API replies with.` |

## Snapshot refresh

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| Unhealthy-container read and stack-name reads | 4 s each | Snapshot refresh | Counts become unknown |
| Listing reply | 4 MiB | Snapshot refresh | All counts become unknown |
| Read of one host | 8 s | Snapshot refresh | — |
| One host, read and classification together | 20 s | Snapshot refresh | `The host did not answer within the refresh time limit.` |
| One pass | 10 minutes | Snapshot refresh | — |
| Concurrency | 8 hosts at once, at most 4 of them remote | Snapshot refresh | — |
| Interval (`DOCKMIN_SNAPSHOT_INTERVAL_SECONDS`) | 15 to 3600 s, default 60 | Snapshot refresh | — |

## Engine events

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| Watched environments | 128. Environments with an open health automation first, then the rest by id (mode `all` only) | Engine events streams | The rest are not watched and `engine_events_capacity` is logged once. They are refreshed by the interval only, record no host-change rows and run health automations on schedule |
| Streams per watched environment | 1, shared by the snapshot, host-change and health consumers | Engine events streams | — |
| Watched set re-read | Every 60 s | Engine events streams | — |
| Replay on connect | The last 60 s | Engine events streams | — |
| Reconnect delay | 1 s doubling to 60 s, with jitter. Resets only after a connection lasted 30 s | A lost stream | — |
| Restart delay | 60 s doubling to 15 minutes. Resets after the watcher ran 10 minutes | A watcher that failed | `engine_events_failed` is logged |
| Event line | 256 KiB | Engine events streams | The stream fails and restarts |
| Refresh after events | 2 s after the last relevant event, at most 15 s after the first, at least 15 s after the previous event refresh | Snapshot refresh | Events in between are covered by the next refresh |
| Unrequested-exit memory | A stop, restart, kill or removal is remembered for 15 minutes | `container_exited` | A later `die` inside that time is read as requested |
| Recording window | One row for each container, or Swarm service, and action in 10 minutes | Host-change rows | Later events are counted in `suppressed` on the next row |
| Recording rate | 30 rows per environment per minute | Host-change rows | The row is not written; `host_change_recording_capped` is logged at most once a minute |
| Recording queue | 64 rows per environment | Host-change rows | The row is not written and is counted as above |
| Health queue | 64 events per environment | Early health runs | The event is dropped; `engine_events_health_queue_full` is logged at most once a minute. The next scheduled run covers it |
| Replay de-duplication | Rows recorded in the last 180 s, at most 512 per environment | Host-change rows | — |
| Recovery memory | 4,096 containers per environment, oldest dropped first | `container_health_recovered` | A recovery for a dropped container is not recorded |

## TLS material

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| TLS item | 64 KiB each | CA certificate, client certificate, client key | `The CA certificate is larger than 64 KiB.` The same for the client certificate |
| CA certificate blocks | At most 10 | CA certificate | `The CA certificate contains more than 10 certificates.` |
| Client certificate blocks | At most 5 | Client certificate | `The client certificate contains more than 5 certificates.` |

## Names and lists

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| Environment name | 1 to 64 characters | Environment | `Use 1 to 64 printable characters.` |
| Local socket path | 256 characters; 107 UTF-8 bytes at the socket stage | Local socket environment | `The socket path must be at most 256 characters.` At the socket stage: `The path is too long to be a Unix socket address.` |
| Host name | 253 characters; labels 1 to 63 characters | Remote environment | `The host is not a valid host name.` |
| Tags in a filter | 10 | Environment list | `Filter on at most 10 tags.` |
| Environments deleted at once | 50 | Environment delete | `Select at most 50 environments.` |
| Activity entries detached in one transaction | 2,000 | Environment delete | A longer history is detached in several transactions, by a background job |
| Deletion jobs running | 2 per user and 8 in the process, shared with pull, push, container and review jobs | Environment delete with a longer history | The page `Too many jobs are running`. Nothing is changed |
| Finished deletion job kept | 15 minutes; its result 10 minutes | Environment delete with a longer history | — |
| Group name, tag name | 64 characters | Environment groups and tags | Group: `Use 1 to 64 printable characters.` Tag: `Use 1 to 64 letters, digits, spaces, dots, underscores or hyphens.` |
| Group description | 256 characters | Environment group | `Use at most 256 printable characters.` |
| Environments added to a group at once | 50 | Environment group | `Select at most 50 environments.` |
| Tags per environment | 20 | Environment | `An environment carries at most 20 tags.` |

## Adoption review

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| Review jobs running | 2 per user and 8 in the process, shared with pull, push and container jobs | Adopt everything on this host | The page `Too many jobs are running` |
| Finished review job kept | 15 minutes | Adopt everything on this host | — |
| Held review | 30 minutes from the end of the review; 2 per user and 16 in all | Adopt everything on this host | The oldest is dropped first |
| Objects listed in the review | 2,000, or fewer when the form would pass 940 fields (932 less one for each stack offered, each image offered and each `ambiguous` image) | Adopt everything on this host | — |

Transfer job limits are on [Automation and jobs](Reference-Limits-Automation-and-Jobs#transfer-jobs).

## See also

- [Limits](Reference-Limits)
- [Requests and Engine replies](Reference-Limits-Requests-and-Engine-Replies)
- [Environments](Usage-Environments)
- [Configuration](Reference-Configuration)
