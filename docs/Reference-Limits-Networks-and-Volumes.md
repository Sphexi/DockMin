Limits on network create, attach and prune, and on volume lists, create, removal, prune and owner assignment.

## Networks

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| Network name | 255 characters | Network create | `Use letters, digits, underscore, period and hyphen, starting with a letter or digit, up to 255 characters.` |
| Network driver option rows, with IPAM driver option rows | 32 together; key 128 characters, value 256 characters | Network create | `Driver and IPAM options total at most 32.` Key: `Use letters, digits, period, underscore and hyphen, starting with a letter or digit, up to 128 characters.` Value: `Use at most 256 characters without control characters.` |
| Network labels | 64 rows, 64 KiB in all, key 255 characters | Network create | `At most 64 labels are allowed.` `Labels must total at most 64 KiB.` `Label key must be at most 255 characters without control characters.` |
| Aliases on an attachment | 16, each at most 63 characters | Network attach | `Use at most 16 aliases, each made of letters, digits and hyphens.` |
| Networks in one prune | 100 | Network prune | — |

A network list over 16 MiB from one host shows no partial list. The container list read beside it has a 32 MiB limit ([Engine replies](Reference-Limits-Requests-and-Engine-Replies#engine-replies)).

## Volumes

Volume export and import limits are on [Export and import](Reference-Limits-Export-and-Import).

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
| Volumes in one bulk removal | 25 | Bulk removal | `Select at most 25 volumes.` |
| Containers in a forced removal | 25 | Remove with its containers | The run is refused |
| Volumes in one prune | 100 | Prune | The list shows the first 100 by name and a notice gives the rest |
| Volumes on the assign owners review | 500 | Assign owners | The review lists the first 500 by name and states the total |
| Containers named in `Used by` | 10 | Volume list and volume page | The rest are counted and not named |
| Volume name | 2 to 255 characters | Create | Refused |
| Driver | 128 characters | Create | Refused |
| Driver options | 32 rows. Key 128 characters, value 1024 characters | Create | Refused |
| Labels | 64 rows, 64 KiB in all. Key 255 characters | Create | Refused |
| Label values shown | 4096 characters | Volume page | Cut. The page reads `Only the first labels are shown.` |
| Name and stack filters | 128 characters | Volume list | Refused |

- A volume list over 16 MiB from the host is replaced by an error. No partial list is shown. The container list read beside the volume list has a 32 MiB limit; over it the read fails.

## See also

- [Limits](Reference-Limits)
- [Requests and Engine replies](Reference-Limits-Requests-and-Engine-Replies)
- [Networks](Usage-Networks)
- [Volumes](Usage-Volumes)
