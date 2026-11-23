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
