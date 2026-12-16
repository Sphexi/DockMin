Security properties of volume, stack and container export, of export sealing, and of backup archives. Import: [Archive import security](Reference-Security-Archives-Import). Procedures: [Export and import](Usage-Export-Import). Member layouts: [Archive formats](Reference-Archive-Formats). Other security notes: [Security](Reference-Security).

## Volume export

An administrator can download a volume's files as one archive ([Volume export](Usage-Export-Import-Volumes#export-a-volume)).

| Item | Value |
|---|---|
| Who | Administrators only. Any other user is answered as if the page did not exist, on the confirmation and on the download, and nothing is recorded |
| Contents | Plaintext: every file of the volume as stored, unencrypted and without a passphrase |
| Exposure | Anyone who holds the file can read everything in the volume, including files whose mode allows the owner only |
| Where the plaintext goes | The response to the administrator's browser. dockmin writes nothing to its own disk and does not log or parse file content |
| dockmin's own volumes | Refused: a volume mounted in the container dockmin runs in, and a `local` volume bound to a path that container mounts. The data volume holds the database and the key volume holds the encryption key |
| Mounts unknown | While dockmin's mounts on a host are unknown, every volume of that host is refused |
| Plugin drivers | Refused. Only the `local` driver is exported |
| Driver options | An option whose key names a credential, or whose value carries one, is removed whole from the manifest and listed by key |
| Credential match | On key names and on the forms `user%password` and `user:password@host` inside a value. An option that holds a credential in another form is written as found |
| Labels | `com.docker.compose.*`, `com.docker.stack.namespace` and `dockmin.*` are not written |
| Host access | A helper container created from an image already on the host, never started, with the volume read-only, no network, a read-only root file system and all capabilities dropped |
| Helper image | An image that declares a volume at or below the helper's mount point is never used |
| Image used | The image the confirmation showed is the one used, and it is checked again when the download starts |
| Helper removed | With its anonymous volumes, when the export ends |
| Recorded | `volume_export_started` and `volume_exported`, naming the volume and never an option value, a label value or a path ([Activity events](Reference-Activity-Events-Usage#volumes)) |

## Stack and container export

An administrator can download a managed stack or a container as one archive ([Compose stacks](Usage-Export-Import-Stacks#export-a-compose-stack), [Containers](Usage-Export-Import-Containers#export-a-container)).

| Item | Value |
|---|---|
| Who | Administrators only. Every other user gets the same answer as for a page that does not exist, and nothing is recorded |
| Where the archive goes | The response to the administrator's browser. dockmin writes nothing to its own disk |
| dockmin's own objects | Refused: a stack that holds the container dockmin runs in, that container, and a volume it has mounted or whose `device` path it mounts |
| Mounts unknown | While dockmin's mounts on a host are unknown, every stack and container export on that host is refused |
| Not in the archive | dockmin's encryption key, registry credential sets, image bindings, resource controls, automation rules and webhooks, activity rows, dismissals, and images |
| Secret values | Sealed under a passphrase, or left out ([Export sealing](#export-sealing)). A value that is left out is never decrypted |
| Integrity | The manifest records the size and SHA-256 of the stack file, each plain companion file and each build context. The [integrity record](Reference-Archive-Formats#integrity-record) that ends the archive records the SHA-256 of the manifest and of each volume's members |
| Sealed archive | Carries an HMAC-SHA-256 over the whole manifest except `sealed.mac`, checked on unlock. A modified manifest is refused with the message of a wrong passphrase. Each sealed value is also authenticated |
| Sealed volume data | A second HMAC-SHA-256, under its own key, covers the integrity record, and through it every volume |
| Format version 1 | Its volume data has no digest and is not covered by the passphrase. Changing the version of a sealed version 2 archive breaks the manifest's MAC, so the passphrase does not open it |
| Unsealed archive | An archive whose secret mode is `omitted` or `none` has no MAC and no integrity protection: the digests detect damage and do not detect tampering |
| Volumes | Only `local` volumes, each chosen by the administrator, read through a helper container as for a [volume export](#volume-export). A driver option that holds a credential is removed and listed by key |
| Bind mounts | A bind source is written as it is. The directory's contents are not read |
| Network options | A user-defined network's driver options that name a credential, and credential entries inside option values, are removed and listed by key. Labels `com.docker.compose.*`, `com.docker.stack.namespace` and `dockmin.*` are not written |
| Recorded | `stack_export_started`, `stack_exported`, `container_export_started` and `container_exported`, with counts and the secret mode, and never a name, a value, a path or a passphrase ([Activity events](Reference-Activity-Events-Stacks#compose-stacks)) |

| Plain part of the archive | Content |
|---|---|
| `manifest.json` | The object's name, the names of its secret variables, files and environment variables, the size of each secret file, and the values of every variable that is not secret |
| `manifest.json`, container and network data | The container's create form (command, entrypoint, labels, healthcheck command, log options), network options, image references and digests, and each volume's name, driver, labels and options |
| `stack/compose.yaml` | The stack file as stored |
| `stack/files/{name}` | Each plain companion file |
| `stack/contexts/{index}` | Each build context archive as uploaded |
| `volumes/{index}/data/...` | The files of each chosen volume, including files whose mode allows the owner only |
| Container environment values | Every value not marked secret on the confirmation |

- A container's environment has no secret marking of its own. A value the administrator does not mark is written as plain text, whatever the variable's name suggests.
- Volume data is never encrypted.
- A credential in a container's command, entrypoint, label value, healthcheck command or log option is written as it is.
- A stack's secret variables and secret companion files are the only stack values the archive seals.
- The confirmation states which values are written as plain text, and names every variable and file by name, before anything is read.
- Build contexts are stored unencrypted ([Stack builds](Reference-Security-Stacks#stack-builds)), and are exported as stored.

## Export sealing

Secret values of a stack export and the environment values marked secret in a container export are encrypted with AES-256-GCM under a key derived from a passphrase the administrator enters.

| Item | Value |
|---|---|
| Passphrase | 12 to 1024 characters after Unicode NFKC normalisation, entered twice. It is held in memory for the request. It is not stored, logged, recorded or put back into a page |
| Key derivation | Argon2id, version 19, 64 MiB of memory, 3 iterations, 4 lanes, a 32-byte key |
| Keys | The Argon2id output is expanded with HKDF-SHA-256 into separate keys: AES-256, the manifest's MAC and the integrity record's MAC. The last is held in memory until the export ends |
| Salt | 16 random bytes for each archive |
| Cipher | AES-256-GCM, a random 12-byte nonce for each value |
| Bound to | The archive's id and the value's name. A value moved to another name, a record taken from another archive, and an altered nonce, ciphertext or salt are refused |
| Sealed names | `variable:{NAME}`, `file:{name}` and `environment:{position}` |
| Recorded in the manifest | `sealed.cipher`, `sealed.kdf` (`algorithm`, `version`, `memory_kib`, `iterations`, `lanes`, `salt`), `sealed.records` (`name`, `nonce`, `ciphertext`), sorted by name, and `sealed.mac` |
| Accepted when reading | 8192 to 262144 KiB of memory, 1 to 8 iterations, 1 to 16 lanes. Anything else is refused, so a damaged manifest cannot ask for more |
| Failure | A wrong passphrase, an altered value, a modified manifest, and a name that is not sealed give one message, `The sealed values could not be opened.`, and name neither the value nor the cause |
| Lost passphrase | The sealed values cannot be recovered by any other means. The rest of the archive is readable and importable without it |
| Secret values in memory | Decrypted in a worker thread and sealed in the same call, then discarded. They are never logged or recorded |
| Passphrase with no secrets | An object with no secret entries seals nothing. The passphrase is not used |

| What a holder of the archive can read without the passphrase | Detail |
|---|---|
| Names | Every secret variable, file and environment variable by name |
| Sizes | The stored size of each secret file |
| Counts | The number of sealed values |

| Residual | Detail |
|---|---|
| Sealing removed | An altered archive can pass as an unsealed one. An archive exported with a passphrase whose review does not ask for it is not the original |
| Version lowered | A sealed version 2 archive can be edited to read as version 1. Only entering the passphrase detects it |
| A weak passphrase | Anyone who holds the archive can try passphrases offline. Each try costs one Argon2id derivation at the recorded parameters |
| A passphrase kept beside the archive | Opens every sealed value |
| Plain values | Not sealed. They are readable by anyone who holds the archive ([Stack and container export](#stack-and-container-export)) |

## Contents never in an archive

Applies to a backup archive ([Backups](Administration-Backups#the-key-is-not-in-the-archive)).

| Item | How it is kept out |
|---|---|
| The encryption key, current or previous | Member names come from a fixed list. The database holds ciphertext and an encrypted check value, never a key. Nothing reads the environment, the key file or settings during production |
| Environment variables, `.env`, the key file, `secret.key` in the key volume, the self-signed certificate and its key | Not members |
| Browser sessions, sign-in throttle rows | Deleted from the snapshot |

- Every uncompressed byte written to the archive is scanned for every loaded key (current and previous) in raw, base64, URL-safe base64 and hexadecimal form.
- A hit refuses the archive, deletes it, and logs `backup_key_material_found` with the member name ([Activity events](Reference-Activity-Events-Administration#backups-and-restore)).
- Anyone holding both the key and an archive reads every stored secret in it. Without the key, the secrets in an archive cannot be decrypted by any means.
- The key fingerprint, 16 hexadecimal digits, identifies the key and reveals no part of it.
- A restore accepts the archive's key only as typed text or, on the command line, from a file or standard input. The running instance's key is never offered.
- The restore run holds the key and overwrites it when the run ends. It is registered with the log scrubber. Copies of the typed text may remain in process memory until the process ends.

## Sensitive content

A backup archive holds the following ([Archive formats](Reference-Archive-Formats#backup-archive)).

| Content | Form in the archive |
|---|---|
| Users | Usernames, roles, enabled flags, password hashes |
| API tokens | Prefix, hash, label, expiry, revocation time. Never the token |
| Registry, object storage and TLS secrets, secret stack variables, secret stack files | Ciphertext |
| Registry and object storage usernames and access key ids, endpoints, CA certificates, environment addresses | Plain text |
| Compose files, non-secret stack variable values, plain companion files | Plain text |
| Activity log | Plain text, including the usernames attempted in failed sign-ins and client addresses |
| Automation rules, groups, teams, grants | Plain text |

- Anyone who can read an archive can attempt to guess password hashes offline, and learns the environments, endpoints and compose files of the instance. The key is the only protection of the ciphertext.
- Keep the key apart from the archives. Restrict who can read the bucket.
- A restore accepts any genuine archive. Restoring an older archive restores the accounts, tokens and passwords as they were in that archive, including accounts removed and tokens revoked since.

## See also

- [Security](Reference-Security)
- [Archive import security](Reference-Security-Archives-Import)
- [Stack security](Reference-Security-Stacks)
- [Export and import](Usage-Export-Import)
- [Archive formats](Reference-Archive-Formats)
- [Backups](Administration-Backups)
- [Encryption](Administration-Encryption)
