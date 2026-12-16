Limits on volume, stack and container export, and on volume, stack and container import: upload size and time, archive contents, validation, held uploads and unlock attempts.

## Export limits

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Archive size|None|Volume, stack and container export|—|
|Total time|None. The download lasts as long as data flows|Volume, stack and container export|—|
|Stall|60 s without a byte from the host|Volume read of an export|The read fails|
|Concurrent exports|1 for each environment, 2 in the instance, counted in the process|Volume, stack and container export, which draw from the same limits|A refusal message, listed below the table|
|Volumes chosen|At most 64. The form takes at most 65 values|Compose stack export|`Choose at most 64 volumes.`|
|Volumes offered|At most 64 volumes visible on the manager. A volume that exists only on another node is not offered|Swarm stack export|Further volumes are counted and cannot be chosen|
|Container manifest|16 user-defined networks; 65,536 characters in one environment value|Container export|`This container's configuration cannot be written to an export archive.`|
|Stack file|At most 128 KiB|Stack export|—|
|Companion files|At most 20, each at most 64 KiB|Stack export|—|
|Build contexts|At most 32, each at most 16 MiB, at most 64 MiB in all|Stack export|—|
|`skipped.json`|Lists at most 10,000 entries|Volume export|—|

Concurrent export refusals:

- Container export: `Another export is running, or the instance is at its export limit. Try again when one has finished.`
- Volume export: `A volume export is already running on this environment. Try again when it has finished.` or `Too many volume exports are running. Try again shortly.`

The stack export limits and the export format version apply to a container export ([Archive formats](Reference-Archive-Formats)).

## Import limits

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Upload|7 GiB as uploaded, with 64 KiB of multipart framing|Volume, stack and container import|`The archive is larger than the upload limit.`|
|Upload time|3,600 s for the whole body; 15 s without a body message|Volume, stack and container import|The upload ends. Every other route keeps its 256 KiB body cap and 30 s deadline|
|Free space|At least 256 MiB free on the data volume before the first byte, plus the declared length when the request has one, and after every write|Volume, stack and container import|`There is not enough free space on the data volume for this upload.`|
|Entries|2,000,000, counting each extension header as one. Stack and container import: across every volume|Volume, stack and container import|`The archive holds more entries than the limit allows.`|
|File data|64 GiB in all. Stack and container import: across every volume|Volume, stack and container import|`The archive extracts to more than the size limit.`|
|Decompressed bytes read|The file data limit, plus 8 KiB for each allowed entry, plus 2 MiB|Volume import|`The archive extracts to more than the size limit.` No entry is named|
|Decompressed bytes read, stack|The file data limit plus the allowances listed below the table|Stack import|The archive is refused and no entry is named|
|Volumes|At most 64, the limit of the manifest|Stack and container import|—|
|Stack file, companion files, build contexts|As in [Export limits](#export-limits) and [Stacks](Reference-Limits-Stacks)|Stack import|—|
|Validation at once|2 archives across the process, shared by volume, stack and container import and build context validation|Volume, stack and container import|The validation waits|
|Write stall|60 s without a byte accepted by the host; the host's reply is waited for 600 s|Volume, stack and container import|The import fails. A volume import removes the volume it created|
|Write time|No total limit|Volume, stack and container import|—|

- Decompressed bytes read, stack import: the file data limit, plus the volume allowance (8 KiB for each allowed entry and 2 MiB), plus 128 KiB, 20 files of 64 KiB and 64 MiB for the documents, plus the 16 MiB manifest and 17 MiB for each volume's manifest and `skipped.json`, plus 64 KiB for `integrity.json`.
- Reverse proxy limits for imports: [Reverse proxy](Getting-Started-Installation-Reverse-Proxy).

## Archive entry limits

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Path, component|4,096 bytes, 255 bytes|Volume and container import|`The archive holds an entry with a name that is too long.`|
|`manifest.json`|1 MiB|Volume import|`The archive's manifest.json is not a valid volume manifest.`|
|`skipped.json`|16 MiB|Volume import|`The file is not a readable volume export archive.`|
|`manifest.json`|16 MiB|Stack import|`The archive's manifest.json is too large.`|
|`integrity.json`|64 KiB|Stack and container import|`The archive holds a document that is not usable.`|
|Extension headers|16 and 1 MiB for one entry. Each counts toward the 2,000,000 entries|Volume and container import|`The file is not a readable volume export archive.`|
|Path depth|128 components below `data/`|Volume and container import|`The archive holds an entry nested too deeply.`|
|Entry names held|64 MiB of name space, each component counting its length plus 32 bytes|Volume and container import|`The archive's entry names take more space than allowed.`|
|Driver options on the review|32 rows|Volume import|Refused|

## Sealed archives

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Export passphrase|12 to 1024 characters after Unicode NFKC normalisation, entered twice|Container and stack export, when values are sealed|`The passphrase must be 12 to 1024 characters.`|
|Key derivation parameters accepted when reading|8192 to 262144 KiB of memory, 1 to 8 iterations, 1 to 16 lanes|Opening a sealed archive|The archive is refused|
|Key derivations at once|1 in the instance|Opening a sealed archive|—|

Wrong passphrase attempts are limited under [Held uploads](#held-uploads).

## Held uploads

|Limit|Value|Applies to|What happens at the limit|
|---|---|---|---|
|Held uploads, stack and container|1 for each user and kind, 4 in all, 30 minutes. A stack upload and a container upload by the same user are held together|Stack and container import|A newer upload by the same user of the same kind replaces the earlier one; the oldest is dropped past four. An upload whose import is running is never dropped and does not expire|
|Held uploads, volume|1 for each user, 4 in all, 30 minutes|Volume import|A full store refuses a new upload and evicts none: `Other uploads are waiting for review. Try again when one has been imported or discarded.`|
|Unlock|5 wrong passphrases for each sign-in, counted for the life of the process, whatever the upload. Shared by stack and container import|Stack and container import|A refusal message, listed below the table|
|Held form state|8 in all, 1 for each user and environment, 30 minutes, in memory|Container import|The create form is blank and shows `The imported values are no longer held`|

- Unlock refusal, stack and container import: `Too many wrong passphrases in this session. Sign in again to try more, or enter the secret values by hand.`
- A held stack or container upload is removed on a refused archive, a failed upload, a newer upload by the same user, discard, expiry, shutdown, and at start, when the whole directory is deleted. It is also removed when any object has been created, and when the import succeeds.
- A held upload is usable by the user, the session and the environment that uploaded it.

## See also

- [Limits](Reference-Limits)
- [Requests and Engine replies](Reference-Limits-Requests-and-Engine-Replies)
- [Archive formats](Reference-Archive-Formats)
- [Export and import](Usage-Export-Import)
