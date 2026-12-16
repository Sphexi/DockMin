Export downloads an object's configuration, and for some kinds its data, as one gzip archive. Import prepares an object of the same kind from such an archive. Administrators only.

## Comparison of object kinds

| | Container | Compose stack | Swarm stack | Volume |
|---|---|---|---|---|
| Export starts at | `Export` on the container page | `Export` on the stack page | `Export` on the stack page of a Swarm manager | `Export` on the volume page |
| File name | `container-{name}-{YYYYMMDDTHHMMSSZ}.tar.gz` | `stack-{name}-{YYYYMMDDTHHMMSSZ}.tar.gz` | `stack-{namespace}-{YYYYMMDDTHHMMSSZ}.tar.gz` | `volume-{name}-{YYYYMMDDTHHMMSSZ}.tar.gz` |
| Archive holds | Create form state, environment variables, user-defined networks, image reference with digest | Stack file, variables, companion files, build contexts | Stack file, variables, companion files, build contexts | The volume's files, a manifest, `skipped.json` when entries were left out |
| Volume data | Named volumes the container mounts, chosen one by one | Volumes chosen one by one | Volumes visible on the manager, chosen one by one | Always, all files |
| Secret values | Environment variables marked secret: sealed or left out | Secret values: sealed or left out | Stored secret variables and secret companion files: sealed or left out | None. The archive is not encrypted |
| Driver of exported volumes | `local` only | `local` only | `local` only | `local` only |
| Import creates | The user-defined networks and volumes the archive needs, then opens the create form filled from the archive | See [Compose stack export and import](Usage-Export-Import-Stacks) | See [Swarm stack export and import](Usage-Export-Import-Stacks-Swarm) | One new, empty volume, then writes the files into it |
| Page | [Containers](Usage-Export-Import-Containers) | [Stacks](Usage-Export-Import-Stacks) | [Swarm stacks](Usage-Export-Import-Stacks-Swarm) | [Volumes](Usage-Export-Import-Volumes) |

Facts that hold for all four exports:

| Item | Value |
|---|---|
| Who | Administrators |
| Running objects | Nothing is stopped or started. When running containers mount a chosen volume, the confirmation states that volume data can be inconsistent |
| Written on the host | Only a helper container for each volume whose data is read, created and removed |
| Written on dockmin's disk | Nothing. The archive is produced while it is sent |
| Download | A file download that is not cached |
| Lock | Each chosen volume, from the confirmed download until it ends. A stack export also locks the stack |
| Concurrency | One export at a time on an environment, two in all, across containers, stacks and volumes |
| Not exported | Resource controls and team grants, automation rules and webhooks, image bindings and credential sets, activity rows, dismissals, the image itself, data of volumes not chosen, data of anonymous volumes and of bind mounts |

An export that fails after the download started ends without the gzip trailer, so the file does not decompress cleanly. The activity row records that the export did not complete and the reason.

Facts that hold for imports of containers and volumes:

| Item | Value |
|---|---|
| Upload | `Upload and check` reads the whole archive. Nothing is created |
| Archive limits | At most 7 GiB as uploaded; the same entry rules for every member ([Accepted and refused entries](Usage-Export-Import-Volumes-Import#accepted-and-refused-entries)) |
| Held upload | The upload stays on the server until the import ends, expires or is discarded. A user holds one upload at a time |
| Discard | `Discard the upload` removes a held upload and changes nothing else |
| Overwrites | Nothing. A volume that exists is never written to, replaced or adopted |
| Owner | The importing administrator owns every object the import creates. No team or other grant is carried |
| Helper image | Volume data is written through a helper container created from an image already on the host. Nothing is pulled. A host with no image cannot write volume data |
| Failure | Every object the import created is removed. Only objects the import created are removed |

## Sealing

Sealing encrypts secret values in an export under a passphrase.

| Item | Value |
|---|---|
| Choice | `Seal under a passphrase` or `Leave the values out`, on the export confirmation. Sealing is the default |
| Cipher | Argon2id derives the key; AES-256-GCM seals each value. Parameters: [Export sealing](Reference-Security-Archives#export-sealing) |
| Passphrase | 12 to 1024 characters, entered twice |
| Storage | The passphrase is not stored, logged or recorded, and no page shows it again |
| Lost passphrase | The sealed values cannot be recovered. The rest of the archive is readable and importable |
| No secret marked | Nothing is sealed. No passphrase is used or checked |
| Integrity | The passphrase of a sealed archive also verifies that its manifest, documents and volume data are unmodified. An archive whose secrets are left out, or that has none, has no passphrase, and nothing in it can be verified as unmodified |
| Volume data | Never encrypted, whichever choice is made |

## Secret values

| Choice on export | Archive holds |
|---|---|
| Sealed | Each marked value encrypted. The names stay readable |
| Left out | The name of each marked variable. No value |
| Nothing marked | Every value as plain text |

- Only the values the administrator marks are treated as secret. Every other value is written as plain text, whatever its name suggests.
- The export confirmation shows variable names, never values.
- The command, entrypoint, labels, healthcheck command, log options and every environment value not marked secret are written as they are.

| Choice on import | Result |
|---|---|
| Sealed values | Opened with the passphrase on the review page, or entered by hand one by one |
| Left out | Each value is entered by hand |
| Opened and entered both | The opened value is used |
| Neither | The import is refused until every secret is opened or entered |

- A wrong passphrase, a sealed value that was altered and a modified manifest all read as a wrong passphrase. Changed volume data is refused with its own message, and the upload is discarded.
- Values entered by hand do not verify the archive. The review shows `This archive has not been verified` until the passphrase opens it.
- Opened and entered values are held in memory on the server and filled into the create form. They are not logged or recorded.
- Wrong-passphrase attempts are limited for each sign-in: [Limits](Reference-Limits-Export-and-Import#held-uploads). Signing in again starts a new count. Entering the values by hand is always possible.

## Confirmation

| Step | Export | Import |
|---|---|---|
| 1 | Open `Export` on the object | Open `Import container` or `Import volume` on the list |
| 2 | Read the confirmation. Nothing is read, created or locked | Choose the archive and `Upload and check`. Nothing is created |
| 3 | Mark secrets, choose how they are handled, choose volumes | Read the review, then decide names, host paths and secret values |
| 4 | `Download archive` | `Check the choices`, then the confirming button |

- The confirmation applies the checks that do not depend on a lock or a limit. A refusal can still follow when the download starts.
- A change to the object between the confirmation and the download refuses the export, and nothing is exported. The confirmation is reviewed again.
- A change to the host between the review and the import refuses the import, and nothing is created.
- Restarting dockmin between the confirmation or review and the action refuses it for the same reason.
- Refusal messages: [Troubleshooting](Troubleshooting-Export-Import).

## Who may export and import

- Only administrators export or import. A standard user does not see the buttons, and every export and import page answers as if it did not exist. Nothing is recorded.
- Each action is recorded with the acting administrator: [Activity events](Reference-Activity-Events-Export-and-Import).
- The roles: [Access control](Usage-Access-Control#roles).
- An import makes the importing administrator the owner of the networks and volumes it creates.

## Subpages

| Page | Content |
|---|---|
| [Containers](Usage-Export-Import-Containers) | Export a container, export confirmation, refusals |
| [Container import](Usage-Export-Import-Containers-Import) | Upload, review, secret values, create form |
| [Volumes](Usage-Export-Import-Volumes) | Export a volume, what is left out, helper container |
| [Volume import](Usage-Export-Import-Volumes-Import) | Upload, accepted entries, modes, labels, driver, held uploads |
| [Compose stacks](Usage-Export-Import-Stacks) | Export and import of Compose stacks |
| [Swarm stacks](Usage-Export-Import-Stacks-Swarm) | Export and import of Swarm stacks |
| [Troubleshooting](Troubleshooting-Export-Import) | Export and import messages |
| [Archive formats](Reference-Archive-Formats) | Member layout and format versions |

## See also

- [Archive formats](Reference-Archive-Formats)
- [Export and import limits](Reference-Limits-Export-and-Import)
- [Archive security notes](Reference-Security-Archives)
- [Export and import activity events](Reference-Activity-Events-Export-and-Import)
- [Access control](Usage-Access-Control)
- [Troubleshooting export and import](Troubleshooting-Export-Import)
