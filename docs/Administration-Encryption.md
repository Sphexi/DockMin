`Administration > Encryption` shows the key in use and how many stored secrets each key version holds, checks that the stored secrets open, and re-encrypts them under the current key. Administrators only. Secret values are never shown: pages name locations (table, column, row) and counts.

![Encryption overview with every stored secret at key version 1](images/Administration-Encryption-1.webp)

## Overview

| Section | Content |
|---|---|
| Key | `Held in`, `Key version`, `Fingerprint` (16 hexadecimal digits), `Previous key` |
| Stored secrets by key version | One row per secret column, one column per key version, the current version marked `(current)` |
| Status | `Below the current key` with the number of secrets sealed under an older key version, or `Current` when every stored secret is at the current version |
| Check stored secrets | The button that starts a check |
| Re-encrypt stored secrets | `Review and re-encrypt` while any secret is below the current version, otherwise `Nothing to re-encrypt.` |
| Latest run | A link to the newest check or re-encryption still kept (`Check of stored secrets` or `Re-encryption of stored secrets`), and whether it is running or finished |

| `Held in` reads | Key source |
|---|---|
| `the configured DOCKMIN_SECRET_KEY` | The variable |
| `the key in <path> (DOCKMIN_SECRET_KEY_FILE)` | The file |
| `the key in <key-directory>/secret.key` | The generated key |

| `Previous key` reads | Meaning |
|---|---|
| `the configured DOCKMIN_PREVIOUS_SECRET_KEY, fingerprint <digits>` | Supplied by variable |
| `the key in <path> (DOCKMIN_PREVIOUS_SECRET_KEY_FILE), fingerprint <digits>` | Supplied by file |
| `None configured` | No previous key is loaded |

Columns counted:

| Column |
|---|
| `registry_credential.secret_ciphertext` |
| `registry_credential.derived_secret_ciphertext` |
| `environment_tls_material.client_key_ciphertext` |
| `object_storage_target.secret_access_key_ciphertext` |
| `stack_variable.value_ciphertext` |
| `stack_file.content_ciphertext` |
| `notification_channel.secrets_ciphertext` |

- Counts cover well-formed values only. A value that is not shaped like ciphertext is reported by a check.
- The fingerprint of a key identifies it and reveals no part of it. The Backups page shows the fingerprint of the key an archive was made with ([Backups](Administration-Backups#the-key-is-not-in-the-archive)).

## Check stored secrets

`Check stored secrets` starts a check at once. There is no confirmation.

| Item | Fact |
|---|---|
| Effect | Opens each well-formed stored secret sealed at the current key version and lists the ones that do not open, and the values not shaped like ciphertext, by table, column and row. Nothing is changed and the instance stays online |
| Not opened | Secrets below the current key version. The overview counts them. A re-encryption opens and rewrites them |
| Result | The browser opens the run page ([Run page](Administration-Encryption-Re-key#run-page)) |
| Refused | While another check or re-encryption runs, while a restore is in progress, and while the instance is shutting down. The overview reloads with the message under `The check did not start` ([Re-encryption failures](Troubleshooting-Encryption#re-encryption-failures)) |
| Recorded | An activity event when a check ends ([Encryption events](Reference-Activity-Events-Administration#encryption)). A check refused before it starts writes none |

## Encryption at rest

Secret values are encrypted one field at a time before they are written to the database. The key is never stored in the database.

| Item | Value |
|---|---|
| Encrypted fields | Registry credential secret and derived secret. Environment TLS client key. Object storage secret access key. The value of a secret stack variable. The content of a secret stack file. The secret fields of a notification channel |
| Git access token | The token of a stack's Git source and of a custom template's Git source. Never shown or logged ([Token rules](Usage-Stacks-Git#token-rules)) |
| Notification channel secrets | The webhook signing key and secret header value, the ntfy and Gotify tokens, the Discord, Slack and Teams webhook addresses, and the email password |
| Cipher | AES-256-GCM with a random 96-bit nonce per value |
| Key | 32 bytes, base64 text, supplied or generated ([Key sources](#key-sources)) |
| Stored form | `v<key version>:<nonce>:<ciphertext and tag>`, base64 |
| Binding | Each value is authenticated against its table, column, row id and the instance id. A ciphertext copied to another row or another database does not decrypt |
| Instance id | 32 hexadecimal digits, created at the first start and stored in the database |
| Key version | A whole number starting at 1, stored with every value. It rises by one at each rotation ([Re-key](Administration-Encryption-Re-key)) |
| Canary | An encrypted check value, stored in the database and opened at every start |
| Not encrypted | Password hashes (Argon2id), API token hashes, webhook token hashes, usernames, endpoints, access key ids, CA certificates, client certificates, Compose files, plain companion files and non-secret variable values ([Sensitive content](Reference-Security-Archives#sensitive-content)) |
| Logs | Every spelling of the loaded keys is registered with the log scrubber. Log lines name findings and locations, never values |

## Key sources

| Configuration | Key source |
|---|---|
| `DOCKMIN_SECRET_KEY` set | The variable |
| `DOCKMIN_SECRET_KEY_FILE` set | The file it names |
| Both set | Refused: the start ends with status `2` |
| Neither set | The generated key: `secret.key` in `DOCKMIN_SECRET_KEY_DIR` (`/key` in the image) |

- A value that is not base64 of 32 bytes, or an unreadable `DOCKMIN_SECRET_KEY_FILE`, ends the start with status `2` ([Startup failures](Troubleshooting-Encryption#startup-failures)).
- Variables, format and defaults: [Configuration](Reference-Configuration#encryption-key).
- The key file for the shipped `compose.yaml`, with its owner and mode: [Create the encryption key](Getting-Started-Installation-Compose#create-the-encryption-key).

Generate a key to supply:

```bash
openssl rand -base64 32
```

Result: one line of 44 characters ending in `=`.

## Generated key

| Item | Fact |
|---|---|
| Created | At the first start, when no key variable is set, `secret.key` does not exist and the database is new. The full rule: [Key directory](#key-directory) |
| Never over existing data | With no `secret.key`, a start is refused when the database holds encrypted data or any `crypto.*` setting row, when `<DOCKMIN_DATA_DIR>/restore/<restore-id>/previous` or `rejected` exists, or when a previous key is set. No key is generated and no file is written |
| Never replaced | An existing `secret.key` is read as it is. A damaged file is refused, not replaced |
| Never with a supplied key | No key is generated while `DOCKMIN_SECRET_KEY` or `DOCKMIN_SECRET_KEY_FILE` is set |
| Mode and owner | `0400`, owned by the user the process runs as (uid 10001 in the image). A key written by a re-key or a key volume restore is `0600` |
| Volume | To create the key: a mounted volume or bind mount at the key directory, outside the data directory, and not a `tmpfs` or `ramfs`. Creating the key without one is refused. An anonymous volume (`-v /key`) passes |
| Existing key | An existing `secret.key` is read without the volume checks |
| Apart from the data | The key volume and the data volume are separate. The data volume and every backup archive hold ciphertext and no key |
| Who can read it | Anyone who can read the key volume: a user who can run Docker commands on the host, which includes an administrator's write access in a local socket environment ([Local socket read ceiling](Usage-Access-Control#local-socket-read-ceiling)) |
| Identified by | The key fingerprint: 16 hexadecimal digits in the startup log and on the Backups page |

- The key file is created without following a symbolic link and flushed to disk before the database holds anything sealed with it. Every spelling of the key is registered with the log scrubber before the file is written.
- Creation logs `encryption_key_generated` at warning level with `key_file`, `key_fingerprint` and a note. It writes no activity event. `encryption_key_loaded` is logged at every start, once for each key version held, with `key_version` and `key_fingerprint`.

Copy the key off the host after the first start, apart from every archive: [Copy the key](Getting-Started-Quick-Start#copy-the-key). To put a copy back into a key volume: [Restoring the key volume](Administration-Backups#restoring-the-key-volume).

## Key directory

With neither `DOCKMIN_SECRET_KEY` nor `DOCKMIN_SECRET_KEY_FILE` set, the encryption key is the file `secret.key` in `DOCKMIN_SECRET_KEY_DIR` (`/key` in the image). With either variable set, nothing is generated and the directory is not read.

| Item | Value |
|---|---|
| Setting | `DOCKMIN_SECRET_KEY_DIR` ([Configuration](Reference-Configuration#encryption-key)) |
| Setting rule | Absolute, and not equal to, inside or containing `DOCKMIN_DATA_DIR`, compared after symbolic links are resolved. Checked only when the key is generated. A violation ends the start with status `2` |
| File | `<DOCKMIN_SECRET_KEY_DIR>/secret.key`: the base64 text of 32 random bytes and a newline. The same format as `DOCKMIN_SECRET_KEY`, so its text pastes into the restore page |
| Mode and owner | `0400` when generated, `0600` when written by a re-key or a key volume restore. Owned by the user the process runs as |
| Existing file | Read, never replaced, truncated or rewritten. A file that is a symbolic link, is not a regular file, cannot be read or does not hold base64 of 32 bytes is refused |
| Group or other permission bits | The file is read. `encryption_key_file_permissions` is logged at warning level with `key_file` and `mode`, and the start continues |
| Two starts at once | The file is created exclusively. The start that did not create it reads the file the other wrote |

The file is created only when all of these hold, checked in this order after the database is migrated:

| # | Condition |
|---|---|
| 1 | `DOCKMIN_SECRET_KEY` and `DOCKMIN_SECRET_KEY_FILE` are both unset |
| 2 | `secret.key` does not exist |
| 3 | Neither `DOCKMIN_PREVIOUS_SECRET_KEY` nor `DOCKMIN_PREVIOUS_SECRET_KEY_FILE` is set |
| 4 | The database is new: no crypto state row, no `crypto.*` setting row and no encrypted value |
| 5 | `<DOCKMIN_DATA_DIR>/restore/<restore-id>/previous` and `rejected` do not exist |
| 6 | The key directory passes the checks below |

When `secret.key` does not exist and condition 3, 4, 5 or 6 fails, the start is refused ([Generated key startup failures](Troubleshooting-Encryption#startup-failures)). No key file is written. The database and `server-tls/` may already exist in the data directory from the same start.

- The directory checks run only when `secret.key` does not exist.
- A leftover of a restore is removed by deleting the directory the refusal names, when that data is no longer needed.

| Key directory check, in order | Refused when |
|---|---|
| Exists | Missing |
| Type | Not a directory, or a symbolic link |
| Data directory | The same directory as `DOCKMIN_DATA_DIR`, or inside it |
| Mount point | Not a mount point: a volume or bind mount is required |
| Filesystem | `tmpfs` or `ramfs`, read from the process's mount table. Not checked when the table cannot be read |
| Owner | Not owned by the user the process runs as |
| Permissions | Writable by its group or others, or not writable by the process user |

| Mount | Result |
|---|---|
| Named volume | Takes the owner and mode of `/key` in the image (uid 10001, `0700`) when it is first mounted |
| Bind mount | Keeps its host owner and mode. The host directory must be owned by uid 10001 with mode `0700` |
| Anonymous volume (`-v /key`) | Passes the mount point check, and the key is not reachable from a replacement container. Mount a named volume |
| `tmpfs` | Refused as `tmpfs`. A mount the process user cannot open, such as mode `0700` owned by root, is refused with the owner text |
| A volume also mounted at `/data` | Refused: the key directory is the same directory as the data directory |
| A bind mount of a subdirectory of the data volume | Not detected |
| No mount | Refused |

- A start with a generated key and a data directory that is not a mount point logs a warning once per process start. Data kept in the container's writable layer is lost when the container is replaced.
- The key file is published by creating a temporary file in the key directory, then linking it to `secret.key`, so `secret.key` never exists half written. A temporary file left by a crash is removed at the next key creation and never read as the key. A filesystem without hard links refuses the creation.
- A crash between flushing the file and writing the first encrypted check value leaves a readable key and a new database, which the next start completes.
- A restore's restart resolves the key through the same code and reads the existing file.
- `secret.key` is in no backup archive ([Backups](Administration-Backups#the-key-is-not-in-the-archive)).

## Check at every start

| Situation | Result |
|---|---|
| First start with a generated key | `secret.key` is created and flushed to disk. Then the instance id and the canary are created at key version 1 |
| First start with a supplied key | The instance id and the canary are created at key version 1 |
| The key opens the canary | The start continues. Stored values at another version need the previous key ([Re-key](Administration-Encryption-Re-key)) |
| The previous key opens the canary, the current key does not | A rotation. It needs `DOCKMIN_ALLOW_KEY_ROTATION` ([Re-key](Administration-Encryption-Re-key)) |
| No configured key opens the canary | The start is refused with status `3` |
| The crypto state rows are missing but encrypted values exist | The start is refused |
| The database cannot be read while the key is checked | The start is refused with status `3` |
| A secret column holds a value that is not ciphertext | Logged at error level as `unreadable_secret_values` with `locations` (table and row). The start continues. A check lists such values |
| Generated key refused at start | Status `3`. Rules: [Key directory](#key-directory). Texts: [Generated key startup failures](Troubleshooting-Encryption#startup-failures). No file is written, and an existing `secret.key` is never replaced |
| Every start that passes | One log line for each key version held, with the key version and the fingerprint |

The exact texts: [Startup failures](Troubleshooting-Encryption#startup-failures). The startup self-check as a whole: [Startup self-check](Reference-Deployment-Startup#startup-self-check).

## Key loss

| Situation | Result | Action |
|---|---|---|
| The key is lost, the database and archives remain | The instance refuses to start. No archive made with that key can be restored. The encrypted fields cannot be decrypted by any means | Find a copy of the key. Otherwise start a new instance with a new data directory and key, and enter every credential again |
| The key is lost, a copy exists | The instance starts once the copy is supplied | Supply it as `DOCKMIN_SECRET_KEY` or `DOCKMIN_SECRET_KEY_FILE`, or put it back into the key volume ([Restoring the key volume](Administration-Backups#restoring-the-key-volume)) |
| Generated key: the key volume is lost or not mounted, the data volume remains, no copy exists | The instance refuses to start and generates no new key. The stored credentials, and every archive made with the key, cannot be read by any means | Mount the key volume the instance was created with. Otherwise start a new instance with new volumes and enter every credential again |
| Generated key: the key volume is lost, a copy exists | The same refusal until the copy is back | [Restoring the key volume](Administration-Backups#restoring-the-key-volume) |
| Generated key: the data volume is lost, the key volume remains | A start with the key volume and a new data volume reads the existing key and seals a new database with it. An archive made with that key restores with it ([Restoring into a fresh instance](Administration-Backups-Restore#restoring-into-a-fresh-instance)) | Restore the latest archive |
| The key is exposed | Anyone with the key and a copy of the database or an archive reads every stored secret in it | [Re-key](Administration-Encryption-Re-key), re-encrypt the stored secrets, and replace the credentials the database held |

- After an exposure, stored values stay sealed under the exposed key until a re-encryption finishes. Copies of the database and archives made before the re-key stay readable with the exposed key.
- Each archive records the fingerprint of its key ([Backups](Administration-Backups#the-key-is-not-in-the-archive)).

## Related settings

| Variable | Use |
|---|---|
| `DOCKMIN_SECRET_KEY`, `DOCKMIN_SECRET_KEY_FILE`, `DOCKMIN_SECRET_KEY_DIR` | The current key ([Configuration](Reference-Configuration#encryption-key)) |
| `DOCKMIN_PREVIOUS_SECRET_KEY`, `DOCKMIN_PREVIOUS_SECRET_KEY_FILE` | The previous key during a re-key |
| `DOCKMIN_ALLOW_KEY_ROTATION` | Allows the start that rotates the check value |

## Subpages

| Page | Content |
|---|---|
| [Re-key](Administration-Encryption-Re-key) | Re-encrypt stored secrets, supply the previous key, replace the key |

## See also

- [Backups](Administration-Backups)
- [Restore](Administration-Backups-Restore)
- [Encryption messages](Troubleshooting-Encryption)
- [Configuration](Reference-Configuration#encryption-key)
