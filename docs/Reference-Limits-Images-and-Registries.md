Limits on image references, the image list and page, pull and push jobs, credential bindings, update checks and registry entries.

Image list reply limits are on [Engine replies](Reference-Limits-Requests-and-Engine-Replies#engine-replies).

## Image references and lists

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| Image reference length | 512 characters | Every image reference | The reference is refused with its message |
| Image name length | 255 characters, host and path together | Every image reference | The reference is refused with its message |
| Image tag length | 128 characters | Every image reference | The reference is refused with its message |
| `Reference contains` filter | 128 characters | Image list | The field is refused with its message |
| Engine disk usage reply for the image total | 16 MiB | Image list | The count shows without a total and no message is shown |
| Labels, environment variables and exposed ports read | 500 each | Image page | `Only the first entries are shown.` |
| Images in a bulk removal | 1 to 25 | Image list | `Select at least one image.` or `Select at most 25 images.` |
| Images in a prune | 100, largest first | Image list | `{N} more images are not in this prune. Run it again afterwards for the rest.` |

## Pull and push jobs

Running pull and push jobs count toward the limits in [Transfer jobs](Reference-Limits-Automation-and-Jobs#transfer-jobs).

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| Finished jobs kept | 15 minutes, at most 64 | Pull and push jobs | The job page is gone |
| Overall time of a job | 3,600 seconds | Pull and push jobs | The job ends as `outcome_unknown` |
| Progress streams | One live view for each job page; the pools are those of live stats | Image pull and push progress | `Too many live views are open` (`429`) |
| Layers tracked in a job | 128 | Pull and push jobs | `and N more layers` |

## Credential bindings

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| Credential sets offered for a reference | 200 | Pull and push credential choice; the credential picker on a registry address | `Too many credential sets fit this registry to choose between.` |
| References checked for each review | 200, not counting pinned references and references with no local digest | Bindings without a pull, Bind unbound images, adoption reviews | The rest are `not checked` |
| Sets tried for a reference | 10; more than 200 sets at the address | Bindings without a pull, Bind unbound images | More than 10 give `ambiguous` when one matched; more than 200 give `not checked` |
| Containers created by image id read | 100 | Bindings without a pull, orphaned bindings | The review shows that an image in use may be missing; no orphaned binding is offered |
| Registry requests in flight | 5 | Bindings without a pull, Bind unbound images, adoption reviews | The rest wait |
| One registry request | 10 seconds, or the time left of the whole check | Bindings without a pull, Bind unbound images | The candidate is `did not answer in time` |
| Whole check | 120 seconds | Bindings without a pull, Bind unbound images | A request not started by then is `not checked` |
| Running review jobs | 2 for each user, 8 in the process, shared with pull, push and container jobs | Bind unbound images | `Too many jobs are running` |
| Held reviews | 30 minutes; 2 for each user and 16 in all, the oldest dropped first | Bind unbound images | `The review has expired` |
| Not-checked and not-offered rows listed | 200 for each list, with the total | Bind unbound images | The list is cut and the total shown |
| Orphaned bindings listed | 200 | Orphaned bindings | `Showing the first 200. Run this again for the rest.` |

## Update checks

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| References in an update check | 25 | Update check | `Check between 1 and 25 references at once.` |
| Update-check requests running for each user | 2 | Update check, including the check of dockmin's own image | `You have update checks running. Wait for them to finish.` |
| Update checks against registries | 4 for the instance, shared by users and `container-updater` runs | Update check | Users' checks go first and wait up to 10 seconds, then read `busy`. Runs wait within the run's time limit, use at most 3 and get the next free one when they hold none. Automation owners take turns |
| Registry request time | 5 seconds name lookup, 5 seconds for each connection, 10 seconds for each exchange, 30 seconds in all | Update check | The result is `Unknown` with the connection stage or `timeout` |
| Tag list of dockmin's own image | 200 tags for each page, 10 pages, 256 KiB for each page | Update check of dockmin's own image | `Newer tags could not be listed:` and the reason; no partial list is shown |
| Update targets offered | 10, newest first | Update check of dockmin's own image | Older release tags are not offered |

## Registry entries

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| Registry set name | 64 characters | Add and edit | Refused |
| Registry user name | 256 characters | Add and edit | Refused |
| Registry secret | 16,384 characters | Add and edit | Refused |
| Registry address | 262 characters stored, 253 for the host name, 63 per label | Add and edit | Refused |
| CA bundle | 10 certificates, 64 KiB | Add and edit | Refused |
| GitLab instance URL | 256 characters | Add and edit | Refused |
| GitLab project path | 512 characters, 255 per segment | Add and edit | Refused |
| GitHub organisation | 39 characters | Add and edit | Refused |
| AWS region | 32 characters | Add and edit | Refused |
| Environments on a registry page | 500, with `Showing N of M` | Grants | The list is cut |
| Users, teams on a registry page | 500 each | Grants | The list is cut |
| Pickers on one stack page | 50 | Stack pages | The rest are not shown |
| Duplicate sets named on a set's page | 50 | Registry page | The list is cut |

## Registry connection test

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| Whole test | 30 seconds | Connection test | `The test reached its overall time limit of 30 seconds.` |
| Stages | Token exchange 10 s, DNS lookup 5 s, TCP connection 5 s per address and up to 3 addresses, TLS handshake 10 s, registry API 10 s, authentication 10 s | Connection test | The stage fails with its subject and the limit |
| Reply size | Header 64 KiB. Token service body 64 KiB | Connection test | The stage fails |
| Amazon ECR token exchange | 10 s. Reply at most 64 KiB. Token lifetime capped at 12 hours | Amazon ECR sets | The exchange fails |
| Failed ECR exchange retry | Not repeated for 60 seconds | Amazon ECR sets | Requests in the window fail at once |

## See also

- [Limits](Reference-Limits)
- [Requests and Engine replies](Reference-Limits-Requests-and-Engine-Replies)
- [Images](Usage-Images)
- [Registries](Administration-Registries)
