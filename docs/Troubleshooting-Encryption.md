Messages of the encryption key check at start, of a re-encryption and of a re-key, as `Message | Cause | Fix`. Encryption at rest: [Encryption](Administration-Encryption).

## Startup failures

The self-check `encryption_key` ends the start with the exit status shown. The message is the `problem` of the `startup_check_failed` log line.

| Message | Cause | Fix | Exit |
|---|---|---|---|
| `at most one of DOCKMIN_SECRET_KEY or DOCKMIN_SECRET_KEY_FILE may be set` | Both variables are set | Unset one. With neither set, the key is generated in `DOCKMIN_SECRET_KEY_DIR` ([Key sources](Administration-Encryption#key-sources)) | `2` |
| `at most one of DOCKMIN_PREVIOUS_SECRET_KEY or DOCKMIN_PREVIOUS_SECRET_KEY_FILE may be set` | Both previous-key variables are set | Unset one ([Supplying the previous key](Administration-Encryption-Re-key#supplying-the-previous-key)) | `2` |
| `DOCKMIN_SECRET_KEY_DIR must be an absolute path` | The variable holds a relative path, and no key variable is set | Set an absolute path | `2` |
| `DOCKMIN_SECRET_KEY_DIR must be a different directory from DOCKMIN_DATA_DIR, neither inside it nor containing it` | The key directory is the data directory, inside it or above it, after symbolic links are resolved | Mount the key volume at a path outside the data directory. The default is `/key` | `2` |
| `DOCKMIN_SECRET_KEY is not valid base64`, `DOCKMIN_SECRET_KEY must be base64 of exactly 32 bytes`, and the same for `DOCKMIN_SECRET_KEY_FILE`, `DOCKMIN_PREVIOUS_SECRET_KEY` and `DOCKMIN_PREVIOUS_SECRET_KEY_FILE` | The value, or the content of the file, is not the base64 text of 32 bytes | Generate a key ([Key sources](Administration-Encryption#key-sources)), or supply the key the stored data was sealed with. Whitespace around the value is ignored | `2` |
| `DOCKMIN_SECRET_KEY_FILE does not point to a readable file`, `DOCKMIN_PREVIOUS_SECRET_KEY_FILE does not point to a readable file` | The file is missing, is not UTF-8 text or is unreadable by uid 10001, or the Docker secret or bind mount is not in place | Check the path, the mount and the file's mode ([Create the encryption key](Getting-Started-Installation-Compose#create-the-encryption-key)) | `2` |
| `DOCKMIN_PREVIOUS_SECRET_KEY must differ from DOCKMIN_SECRET_KEY`, or the same with `DOCKMIN_PREVIOUS_SECRET_KEY_FILE` as the first name | The previous key equals the supplied current key | Unset the previous-key variable, or give it the key being replaced | `2` |
- The `remedy` of a configuration error in this check reads: `Set at most one of DOCKMIN_SECRET_KEY or DOCKMIN_SECRET_KEY_FILE, or set neither and mount a volume at DOCKMIN_SECRET_KEY_DIR; a supplied key is base64 of 32 random bytes, for example the output of ` followed by the command `openssl rand -base64 32`.

## Key and database disagree

The self-check `encryption_key` ends the start with the exit status shown.

| Message | Cause | Fix | Exit |
|---|---|---|---|
| `<source> does not match this database, which expects key version N; if the key was rotated, supply the old one as DOCKMIN_PREVIOUS_SECRET_KEY or DOCKMIN_PREVIOUS_SECRET_KEY_FILE` | The key named is not the one the database was created with. `<source>` is `the configured DOCKMIN_SECRET_KEY`, `the key in <path> (DOCKMIN_SECRET_KEY_FILE)` or, for a generated key, `the key in <file>` | Start with the original key. After a rotation, supply the old key as the previous key and recreate the container ([Re-key](Administration-Encryption-Re-key)). Otherwise restore a backup taken with the current key | `3` |
| `The previous key, from <previous source>, opens this database at key version N but <source> does not.` and the text under the table | A rotation was started without permission | Set `DOCKMIN_ALLOW_KEY_ROTATION` to `true` for this start and recreate the container ([Re-key](Administration-Encryption-Re-key)), or restore the original key | `3` |
| `stored values exist at key version N (M values) that no configured key can read; supply the key that reads them as DOCKMIN_PREVIOUS_SECRET_KEY or DOCKMIN_PREVIOUS_SECRET_KEY_FILE` | Values from an earlier version remain and their key is not supplied. More than one version is listed as `N (M values), N2 (M2 values)` | Supply that key as the previous key (Compose: through an override file; `docker run`: `-v` and `-e`) and recreate the container ([Re-key](Administration-Encryption-Re-key)) | `3` |
| `cannot rotate to a new key while values remain at key version N; restart with the key that reads them as DOCKMIN_PREVIOUS_SECRET_KEY or DOCKMIN_PREVIOUS_SECRET_KEY_FILE and finish the re-key` | A rotation was started before the values of an earlier one were re-encrypted | Start with the key that reads those values as the previous key, and re-encrypt them ([Re-encrypt stored secrets](Administration-Encryption-Re-key#re-encrypt-stored-secrets)) | `3` |
| `cannot rotate to a new key while secret columns hold values that are not valid ciphertext, which no key can read: <table> row <id>, ...; clear or re-enter them first` | A secret column is damaged | Clear or re-enter the values the message names. The Encryption page lists them ([Failed values](#failed-values)) | `3` |
| `the crypto state rows are missing from the setting table while encrypted values exist; restore the database rather than starting with a new key` | The database is damaged | Restore a backup ([Restore](Administration-Backups-Restore)) | `3` |
| `the stored database instance id is malformed` | The database is damaged | Restore a backup | `3` |

Full text of the rotation message: `The previous key, from <previous source>, opens this database at key version N but <source> does not. Starting would rotate the database to key version M and rewrite its canary under <source>; stored values would stay at version N until a re-key runs, and restarting with the old key as the current key would no longer work. Set DOCKMIN_ALLOW_KEY_ROTATION=1 to proceed`. `<previous source>` is `the configured DOCKMIN_PREVIOUS_SECRET_KEY` or `the key in <path> (DOCKMIN_PREVIOUS_SECRET_KEY_FILE)`.

- The `remedy` of every row with exit `3` reads: `Start with the key this database was created with, or restore a backup taken with the current key`.

## Generated key startup failures

Neither key variable is set and the key is read from `secret.key` in `DOCKMIN_SECRET_KEY_DIR` (`/key`). These refusals are found at start with exit `3`. None writes a key file. The data directory may already hold the database and `server-tls/` from the same start. `<file>` is `<dir>/secret.key`, `<data>` is the data directory and `<n>` is the uid the process runs as. The directory refusals apply only while `secret.key` does not exist.

| Message | Cause and fix |
|---|---|
| `No encryption key is configured and <file> does not exist, but the database already holds encrypted data` | The key volume is missing, empty, or not the one the instance was created with. Mount the original volume, `-v dockmin-key:/key`, or put the key back from its copy ([Restoring the key volume](Administration-Backups#restoring-the-key-volume)). Without a copy: [Key loss](Administration-Encryption#key-loss) |
| `No encryption key is configured and <file> does not exist, but <data>/restore/<id>/previous holds data kept by an earlier restore`, or `…<data>/restore/<id>/rejected holds…` | A restore left its previous or rejected data, sealed with the original key, and the key volume is missing or empty. Mount the original key volume. When that data is no longer needed, remove the directory the remedy names |
| `The previous key, from <previous source>, is set but <file> does not exist` | A re-key was started without the key volume that holds the new key. Mount it ([Re-key](Administration-Encryption-Re-key)) |
| `The key file <file> is a symbolic link`, `The key file <file> is not a regular file`, `The key file <file> cannot be read`, `The key file <file> does not hold base64 of 32 bytes` | The file is damaged, replaced, or unreadable by uid 10001. Put the copy back ([Restoring the key volume](Administration-Backups#restoring-the-key-volume)). dockmin never replaces an existing key file |
| `The key file <file> could not be used: <strerror>` | The operating system refused a read, the create or the hard link that publishes the key. Check the volume's free space, that it is not mounted read-only, and that it supports hard links |
| `The previous key, from <previous source>, must differ from the key in <file>` | The previous key equals the key in `secret.key`. Remove the previous-key variable that is set, or give it the key the stored data was sealed with before the current one |

## Generated key directory failures

The directory refusals, found while `secret.key` does not exist.

| Message | Cause and fix |
|---|---|
| `The key directory <dir> does not exist`, `The key directory <dir> is not a directory`, `The key directory <dir> is a symbolic link` | `DOCKMIN_SECRET_KEY_DIR` names a path that is not a directory. Mount a volume at it |
| `The key directory <dir> cannot be opened`, `The key directory <dir> changed while opening` | The directory could not be opened, or was replaced while the start opened it. Check its owner and mode, and that nothing replaces it |
| `The key directory <dir> is the same directory as the data directory <data>`, `The key directory <dir> is inside the data directory <data>` | One volume is mounted at both paths, or the key directory is inside the data directory. Mount a separate volume at the key directory |
| `The key directory <dir> is not a mounted volume; a key written there is lost when the container is replaced` | The command mounts no volume at the key directory, also with a read-only root filesystem. Add `-v dockmin-key:/key` and recreate the container |
| `The key directory <dir> is a tmpfs mount; a key written there is lost when the container stops` (`ramfs` for that type) | The key directory is a `--tmpfs` mount that the process user can open. Mount a volume instead |
| `The key directory <dir> must be owned by uid <n> and writable only by it` | A bind mount with another owner, a directory writable by its group or others, or one the process user cannot open or write, such as an unreadable `--tmpfs` mount. Fix the bind mount as root (commands below) |

Remedy texts of the generated key failures:

- The first row's `remedy`: `Mount the key volume this instance was created with at <dir>, or supply its key with DOCKMIN_SECRET_KEY_FILE. A new key cannot read the stored credentials`.
- The second row's `remedy`: `Mount the key volume this instance was created with at <dir>, or supply its key with DOCKMIN_SECRET_KEY_FILE. A new key cannot read the stored credentials; if that data is no longer needed, remove <data>/restore/<id>/previous` (`rejected` when that is the directory).
- The third row has the same `remedy` as the first.
- Directory rows: `Mount a volume at <dir>, for example -v <volume-name>:<dir>, or set DOCKMIN_SECRET_KEY_FILE`. The same-directory row: `Give <dir> its own volume, for example -v <volume-name>:<dir>`. The ownership row: `A named volume takes this from the image, which runs as uid 10001. For a bind mount, give the host directory to uid <n>, the user this process runs as, with mode 0700`.
- Key file rows: `Restore the key file from its copy. dockmin never replaces an existing key file`. The `could not be used` row: `Check the permissions and free space of <dir>`.
- The previous-key row: `Remove <variable>, or set it to the key the stored data was sealed with before the current one`.

Give a bind-mounted host directory to uid 10001, as root:

```bash
chown 10001:10001 <host-directory>
chmod 0700 <host-directory>
```

A key file with group or other permission bits is read, and the start continues with a warning ([Key directory](Administration-Encryption#key-directory)). A key that cannot be found is not recoverable: [Key loss](Administration-Encryption#key-loss).

## Re-encryption failures

The steps and the refusals: [Re-encrypt stored secrets](Administration-Encryption-Re-key#re-encrypt-stored-secrets).

| Symptom | Cause | Fix |
|---|---|---|
| Every request that changes something answers `503` with `This instance is re-encrypting stored secrets. Changes are refused until it finishes.` The page reads `Offline while stored secrets are re-encrypted` | A re-encryption holds the offline gate | Reload in a few seconds. Pages can still be read. An administrator follows the run from `Administration > Encryption`, `Latest run`. The gate reopens when the run ends |
| `A check or re-encryption is already running.` | Another run holds the claim | Wait for it to end |
| `N jobs are running; wait for them to finish.` | Image or stack jobs are running | Wait for them to end, then review again |
| `Every stored secret is already at key version N.` | Nothing is below the current key version | None. The re-key is complete. Remove the previous key ([After the re-encryption](Administration-Encryption-Re-key#after-the-re-encryption)) |
| `Changed since it was reviewed; nothing was rewritten.` | A secret was added, changed or removed after the review page was loaded | Review again |
| `A restore is in progress. Try again when it has finished.`, `A backup is still being produced. Try again shortly.` or `An update is in progress. Restore is unavailable until it finishes.` | A restore, a backup download or scheduled backup (for more than 30 s), or an update holds the instance | Wait for it to end, then review again |
| `The instance is shutting down.` | The application is stopping | Start the re-encryption after the restart |
| `Confirm that stored secrets will be re-encrypted.` | The box is unticked | Tick `Re-encrypt the stored secrets listed above` |
| The run ends `Finished with values that did not open` | Values remain that no loaded key opens, that do not open with the current key, or that are not shaped like ciphertext | Enter each listed value again on the page named, then re-encrypt again ([Failed values](#failed-values)) |
| A re-encryption ends `Interrupted`. The log line `encryption_rekey_failed` names the error class when an error ended it | The application was stopping, or an error ended the run. A re-encryption never ends `Failed` | Every stored secret is still readable. Start the re-encryption again. It resumes |
| A check ends `Interrupted` or `Failed`. The log line `encryption_check_failed` names the error class for `Failed` | The application was stopping (`Interrupted`), or an error ended the check (`Failed`). Nothing was changed | Start the check again. Read the server log when it fails again |
| The run page is not found | A finished run is kept for 30 minutes, and a restart of the process drops it | Open `Administration > Encryption` |
| A check is refused: `A restore is in progress. Try again when it has finished.` | A restore is engaged | Wait for the restore to end |

## Failed values

A check and a re-encryption list the values that did not open, at most 100 locations, with `Showing the first N of M locations.` beyond that.

| Column | Content |
|---|---|
| Location | `<table>.<column> row <id>` |
| Problem | `No key opens it`: no loaded key opens a value below the current version. `Does not open with the current key`: a value at the current version does not open. `Not a well-formed stored secret`: not shaped like ciphertext |
| Page | A link to the page that owns the value: `Open the credential set`, `Open the object storage target`, `Open the notification channel`, `Open the environments`. `No page of its own` for stack variables and files |

- Fix a value by entering the secret again on the page named. The new value is sealed at the current version. For a stack variable or a stack file, edit the stack.
- A value that no key opens stays below the current version after a re-encryption.

## Refusals during a re-key

| Message | Cause | Fix |
|---|---|---|
| A start with the previous key but without `DOCKMIN_ALLOW_KEY_ROTATION`: the message names the previous key's source, the version the rotation would create, and `DOCKMIN_ALLOW_KEY_ROTATION=1` | The rotation was not allowed | Set `DOCKMIN_ALLOW_KEY_ROTATION` to `true` for this start |
| Values at a version no configured key reads: the message names the version and the count | The key that reads them is not supplied | Supply it as `DOCKMIN_PREVIOUS_SECRET_KEY` or `DOCKMIN_PREVIOUS_SECRET_KEY_FILE` |
| A rotation while values remain at a version other than the stored one, or while a secret column holds a value that is not ciphertext | An earlier re-key is unfinished, or a value is damaged | Finish the earlier re-key, or clear or re-enter the values first |
| The previous key equals the current key | The same key is set twice | The start ends with status `2` for a supplied key and `3` for a generated key. Remove the previous key |

The exact texts are in [Startup failures](#startup-failures).

## Failure states

| Symptom | Cause | Fix |
|---|---|---|
| The page is refused | The user is not an administrator | Sign in as an administrator |
| The overview reads `A check or re-encryption is already running.` | Another run holds the claim | Wait for it to end |
| The review reads `N jobs are running; wait for them to finish.` | Image or stack jobs are running | Wait for them, then review again |
| The start reads `Changed since it was reviewed; nothing was rewritten.` | A secret was added, changed or removed after the review loaded | Review again |
| A run ends `Finished with values that did not open` | Values no key opens, that do not open, or are not ciphertext | [Failed values](#failed-values) |
| A run ends `Interrupted` or `Failed` | The process stopped, or an error ended the run | Every stored secret is still readable. Read the server log, then start again |
| The run page is not found | The run ended more than 30 minutes ago, or the process restarted | Open the overview |
| A backup is refused because a stored secret cannot be read | A value does not open | Check stored secrets, then enter the listed values again ([A stored secret cannot be read](Troubleshooting-Backups-and-Restore#backup-refused)) |
| The instance does not start after a key change | The configured keys do not open the database | [Startup failures](#startup-failures) |

## See also

- [Encryption](Administration-Encryption)
- [Re-key](Administration-Encryption-Re-key)
- [Backups](Administration-Backups)
- [Backup and restore messages](Troubleshooting-Backups-and-Restore)
- [Startup messages](Troubleshooting-Startup)
