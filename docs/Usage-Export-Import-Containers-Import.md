The container import reads a container export archive, shows what it needs, creates and fills the networks and volumes, and opens the create form filled from the archive. Administrators only. Overview: [Containers](Usage-Export-Import-Containers#import-a-container).

## Upload and archive checks

Choose `Import container` beside `Create container` on the container list, then the archive.

| Item | Value |
|---|---|
| Field `Archive` | Required file, `.gz`, `.tgz` or `application/gzip`. A `.tar.gz` file written by a container export, up to 7 GiB as uploaded |
| Member rules | The same as a volume import: devices, FIFOs, sockets, absolute names, names containing `..` and entries below a symbolic link are refused ([Accepted and refused entries](Usage-Export-Import-Volumes-Import#accepted-and-refused-entries)) |
| Result | A valid archive opens the review. A refused archive shows the message beside `Archive` and is removed from disk at once |
| Buttons | `Upload and check`, `Cancel` |

The whole archive is read once before the review is shown. The checks:

| Check | Rule |
|---|---|
| Kind | The manifest kind is `container`. A Compose or Swarm stack archive is refused |
| Documents | A container manifest declares none. The first member after `manifest.json` is under `volumes/`, or is `integrity.json` |
| Volumes | Each `volumes/{index}/` comes in the manifest's order. It holds a `manifest.json` equal to the same volume's section of the top-level manifest, then its entries, then `skipped.json` when present |
| Empty volume | Accepted |
| Integrity record | Format version 2: each volume's data matches its digest in `integrity.json`, the last member ([Integrity record](Reference-Archive-Formats#integrity-record)) |
| Format version | A version newer than this build reads is refused |
| Size | 2,000,000 entries and 64 GiB of file data across every volume together ([Limits](Reference-Limits-Export-and-Import#import-limits)) |
| Free space | At least 256 MiB must remain free on the data volume after the upload |

- The entry named in a message is shown with unprintable characters replaced by `?`, cut to 80 characters.
- Messages: [Container import](Troubleshooting-Export-Import#import-refusals).
- Format: [Container export archive](Reference-Archive-Formats#container-export-archive).

## Import review

The review page creates and records nothing. It carries the heading `Review the import` and the subtitle `Nothing has been created yet. Check what the archive needs, then continue to the create form.`

| Section | Content |
|---|---|
| `The archive` | Environment, format version and the dockmin version that wrote it, export time, source container, size as uploaded, volume data size and count, `Integrity`, SHA-256 of the uploaded file |
| Alert `This archive has no integrity protection` | Shown when secrets were left out or none were marked. Nothing in the archive can be verified as unmodified |
| Alert `This archive has not been verified` | Shown when the archive is sealed and the passphrase has not opened it, also when the secrets are entered by hand |
| Alert `The passphrase does not cover the volume data` | Shown for a sealed archive of format version 1 with a volume. Export it again to cover the data |
| `Sealed values` | Shown when the archive is sealed. See [Secret values](#secret-values) |
| `Networks` | See [Networks](#networks) |
| `Volumes and their data` | See [Volumes and data](#volumes-and-data) |
| `Host paths` | Shown when the form binds a host path. See [Host paths](#host-paths) |
| `Environment variables` | Names only. See [Secret values](#secret-values) |
| `Image` | See [Image](#image) |
| `Not in the archive` | One line for each group of settings the archive could not carry |
| `What happens` | The two statements below |
| Buttons | `Create networks and volumes, then open the form`, `Check the choices`, `Back to containers`, `Discard the upload` |

The main button is absent while the plan has a problem, or when volume data is to be written and the host has no image.

`Integrity` reads `Verified with the passphrase`, `Verified with the passphrase, except the volume data`, `Not verified: the passphrase has not opened the archive` or `None: the archive has no passphrase`.

`What happens` states:

- `The networks and volumes this import creates become yours; no team or other access is carried from the archive.`
- `The container is not created yet. The create form opens filled from the archive; every restriction, the credential picker and the start option apply there as for any container`, then `, and a container of the archive's name already exists on this host, so the form needs another name` when the name is in use, then `.`

## Networks

| Item | Value |
|---|---|
| Table | `Network`, `Driver`, `What happens`, `The archive's settings`, one row for each user-defined network. With none: `The container joins no user-defined network.` |
| Settings shown | The flags that are on (`internal`, `attachable`, `IPv6`), each address pool, option and label, or `—`. Shown for a network that is created and for one that exists |
| Setting texts | `Pool {subnet}`, with `gateway {gateway}` and `range {range}` when set; `Option {key}={value}`; `Label {key}={value}` |
| Missing on the host | `Created from the archive's options` |
| Present on the host | `Exists and is used as it is.` When its driver, `internal`, IPv6 or subnets differ from the archive: `Exists and is used as it is. It differs from the archive in: {aspects}.` The aspects are `driver`, `internal`, `IPv6` and `subnets` |
| Created with | The archive's driver, flags, address pool, options and labels, and the default address management driver, as the [network create form](Usage-Networks#create) sends them |
| Checks | The network create rules ([Addressing](Usage-Networks#addressing), [Options](Usage-Networks#options)), no reserved label, and no address pool overlapping a network on the host |
| Plugin drivers | A network whose driver is not a built-in one is not created, whatever plugins the host has. The row reads `Cannot be created: Choose one of the offered drivers.` An existing network of that name is used as it is |
| Cannot be created | The row reads `Cannot be created: {problem}` and the import is not offered |
| Problems | `Only the default address management driver is created.`, `More than one address pool per family.`, `its subnet overlaps the existing network {name}.`, and any message of the network form |
| Existing network | Never changed. The container joins it by name |
| Order | In the archive's order, before any volume |
| On failure | Each network this import created is removed |

## Volumes and data

| Item | Value |
|---|---|
| Table | `Archived volume`, `Created as`, `Mounted at`, `Entries`, `Size`. `Created as` is a text field that defaults to the archived name |
| Volumes written | Archived volumes of driver `local` that a `volume` mount of the form uses |
| Not written | `Archived volumes that are not written:` lists volumes of another driver (`Only volumes of the local driver are written.`) and volumes no mount uses (`No mount of the container uses this volume.`) |
| Created with | Driver `local`, no driver options, and one label, `dockmin.import`, unique to the import. Archived options and labels are not applied, so an archive cannot create a volume backed by a host path |
| Written | Before the form opens, through a helper container created from an image already on the host. The helper mounts the volume read-write, is never started, has no network and no capabilities, and is removed when its volume has been written |
| File attributes | Owner ids and modes are kept numerically, setuid and setgid bits are cleared, owner names are emptied, the volume root keeps Docker's defaults, and only `user.` extended attributes are applied ([Modes and owners](Usage-Export-Import-Volumes-Import#modes-and-owners)) |
| Empty volume | Created empty. No helper is needed |
| No volume | `The archive carries no volume data.` Nothing is written and no helper image is needed |
| Name in use | The row reads `A volume with this name already exists and is never written to. Use another name, such as {suggestion}, then choose Check.` The suggestion is the name with the smallest free numeric suffix from `-2` |
| Invalid or repeated name | The rules of the [volume create form](Usage-Volumes#create) apply. Two volumes of one import cannot share a name: `another volume of this import uses this name.` |
| Re-validation | Each volume is read from the held file again as it is sent, under the same rules |
| Rename | Post the new name with `Check the choices`. `volume` mounts that used the archived name use the new one |
| Helper image | The review states the helper text below. With none on the host: alert `The host has no image to use`, the import is not offered |

Statements on the page:

- `dockmin creates a helper container from the image {first 12 digits of the image id}, which is already on the host, once for each volume. It is never started, has no network and no capabilities, and is removed when its volume has been written.`
- Alert text: `The helper container is created from an image that is already on the host, and nothing is pulled. Pull or load an image on the host, then check the import again.`
- `Each volume is created with the local driver, without the archive's driver options or labels (it carries one label that identifies this import), and written as archived: numeric owner ids and modes are kept, except that setuid and setgid bits are cleared. A container that mounts the volume runs with whatever the files contain.`
- `If anything cannot be created or written, everything this import created is removed and nothing else changes.`

Each volume is checked absent under its lock when its turn comes. A volume that exists, or that Docker returns without this import's label, refuses the import and is left untouched.

## Host paths

A host path is the source of a `bind` mount of the form. The review states: `The container binds these paths on the host. Choose what happens to each. Keeping a path leaves the bind mount as it is; the create form still restricts bind mounts to administrators. Replacing it mounts a new, empty named volume instead, created when the container is.`

| Item | Value |
|---|---|
| Listed | For each distinct source: `Mounted at {targets}.` and a required choice. None is preselected |
| `Keep the path` | The form holds the bind mount as archived. The import creates no directory and reads no content. The create form still restricts bind mounts to administrators |
| `Replace it with a new named volume` | Every mount of that source becomes a `volume` mount. The create form creates the new, empty volume when the container is created |
| Name field | Defaults to `{container name}-hostpath-{N}`, `{N}` counting from 1 in source order. It must be free on the host and unique within the import |
| Name in use | `A volume with this name already exists. Use another name, such as {suggestion}, then choose Check.` The import is not offered |
| Contents | Not in the archive and not read |

An undecided host path refuses the import with `Choose what to do with each host path the container binds.`

## Image

| Item | Value |
|---|---|
| Fields | `Reference`, `Archive digest` (`not recorded` when the archive holds none), `On this host` |
| `On this host` | One of the four lines below |

- `The same digest`.
- `A different digest: {digest}. The form keeps the tag, so a pull resolves whatever the tag names.`
- `Not on this host. A pull resolves the tag when it runs, and can return a different digest.`
- `The archive recorded no digest.`

| Item | Value |
|---|---|
| Pull | Done by the create form through the set chosen in `Credential set for the pull`. The import pulls nothing and binds nothing |

`The image is not in the archive. The credential set for a pull is chosen on the create form.`

## Secret values

| Archive secrets | Review shows |
|---|---|
| None marked | No `Sealed values` panel. Every value is plain |
| Sealed | Panel `Sealed values` with `Passphrase` and `Open the sealed values`. A value can instead be entered in the table |
| Left out | No panel. The table asks for each secret value |

- The table `Environment variables` lists `Variable` and `Value`. A value not marked secret reads `Written to the form as plain text`. With no variable: `The archive carries no environment variable.`
- Panel text before opening: `The archive's secret environment values are sealed under a passphrase. Enter it to open them, or enter each value by hand in the form below. The passphrase is used once and is not stored or shown again. {N} attempts left in this session.` One attempt reads `1 attempt left in this session.`
- Panel text after opening: `The sealed environment values were opened with the passphrase. They are held until the create form has been opened, you discard the upload or it expires, and are never shown on this page.`
- Success shows the notice `The sealed values were opened.`
- A wrong passphrase, an altered sealed value or a modified manifest shows `The passphrase did not open the archive. {N} attempts left in this session.` (`1 attempt left in this session.` for one) beside `Passphrase`. The sealed values stay unopened.
- With the right passphrase and changed volume data, the page `The archive was changed` is shown and the upload is discarded ([Secret value messages](Troubleshooting-Export-Import#secret-value-messages)).
- Attempts are limited for each sign-in and shared with stack import ([Limits](Reference-Limits-Export-and-Import#held-uploads)). A success returns the attempt. A failure and a cancelled request keep it. After the last attempt: `Too many wrong passphrases in this session. Sign in again to try more, or enter the secret values by hand.`
- An empty passphrase shows `Enter the passphrase.` and is not counted. A passphrase on an archive with no sealed values shows `This archive holds no sealed values.`

Entering values by hand:

| Item | Value |
|---|---|
| Field | A password field `Value of {name}` for each secret not opened |
| Help | Sealed archive: `Not opened. Open the archive above, or enter the value.` Values left out: `The archive carries only the name. Enter the value.` |
| Opened value | Reads `Opened from the archive`. An opened value is used in place of an entered one |
| Whitespace | A value of only whitespace counts as not entered |
| After a check | The field reads `Entered. Enter it again to keep it through another check.` |
| Required | The import is refused while a secret is neither opened nor entered |
| Encoding | An opened value must be UTF-8 text |

- Values are held in memory on the server until the create form has been opened and are filled into the form's own fields.
- No passphrase, name or value is logged or recorded.
- Algorithm: [Export sealing](Reference-Security-Archives#export-sealing).

## Confirmation

`Create networks and volumes, then open the form` runs these steps in order:

1. The upload must be held for this user and environment, else `The upload is gone`.
2. The plan is made again from the held archive and the host, and must equal the plan reviewed.
3. The plan must have no problem, every secret must be opened or entered, and every host path decided.
4. The create form's values are built from the archive.
5. The helper image is chosen, when volume data is to be written.
6. Each archived volume and each replacing volume is locked, without waiting.
7. Each missing network is created, in the archive's order.
8. Each replacing volume is checked absent. Each archived volume is then checked absent, created and written, one at a time.
9. An access control is saved for each created network and volume, owned by the importing administrator. A control left by an earlier volume of the same name is replaced.
10. The form's values are held and the held upload is removed.
11. The create form opens with the notice `Created {N} networks and {N} volumes. Review every value, then create the container.`

| Item | Value |
|---|---|
| Plan | Bound to the archive digest, the container name, the image reference and status, whether the name is in use, each network, each volume, the host path sources and mount targets, the environment names and secret flags, and the helper image |
| Not in the plan | The choice and name for each host path, and the secret values |
| Rename | A volume's name is in the plan. Confirming after a rename without `Check the choices` refuses with `The plan changed since you reviewed it; nothing was changed.` |
| Restart | A restart of dockmin between the review and the confirmation refuses the same way |
| Access control | When a control cannot be saved, the import continues and the object has no control. An administrator can assign access later |
| Held upload | Removed once any object has been created, whether the import succeeds or fails. Kept after a refusal that created nothing |

## Create form

The create form opens filled from the archive. The import holds the form's values in memory under an identifier in the address.

| Item | Value |
|---|---|
| Contents | The archive's form fields and the environment rows at their archived positions. Only fields the form knows are kept |
| Mounts | Each `volume` mount uses the name its volume was created under. Each replaced host path is a `volume` mount of the new volume |
| `Name` | From the archive when the archived form has none |
| Usable by | The user, the sign-in session and the environment that made it |
| Lifetime | 30 minutes from the import, not extended by use |
| Held | One for each user and environment. A newer import replaces the earlier one. Eight in all; the oldest is dropped past eight |
| Gone | At a restart of dockmin, at expiry, when replaced, and when the create starts |
| Hidden field | `imported_ref` carries the identifier on the form and the review. A refused review or create shows the form again with every posted value and keeps the held state |
| Checked by the import | Nothing. The form's validation, [restrictions](Usage-Containers-Create#options-restricted-to-administrators), the self-protection checks, the credential choice and the `Start` option run when the form is submitted |
| `Start` | The archive's value, editable |
| `Name` in use | The create is refused beside `Name` with `A container with this name already exists.` The review states it beforehand |
| Precedence | Values of the import replace those of a template or a duplicate |

| Panel | Text |
|---|---|
| Held, heading | `Imported from the archive of {name}` |
| Held, text | `Exported {time}. Review every value before you create the container. Host restrictions, the credential choice for the image and the start option apply as for any container.` |
| Held, lines | `{N} networks created: {names}.`, `{N} volumes created and filled: {names}.`, `{N} environment variables filled in, {N} of them secret.`, one line for each group of settings not exported, as `{reason}: {items}`. Singular nouns stand when the count is 1 |
| Not held | `The imported values are no longer held`. `The form is blank. Import the archive again to fill it; networks and volumes the earlier import created stay on the host.` |

| Group | Line begins |
|---|---|
| Stack labels | `Not exported, stack labels are not carried: ` |
| Restricted settings | `Not exported, only administrators may set them: ` |
| Withheld settings | `Not exported, withheld from the exporting user: ` |
| Settings the form cannot set | `Not exported, the create form cannot set them: ` |
| Invalid values | `Not exported, the values were not valid in the form: ` |
| Anonymous volumes | `Anonymous volumes are created new and empty at: ` |
| Converted settings | `Converted to the form's own terms: ` |
| Any other | `Not exported: ` |

- The panel lists only the networks and volumes this import created. A network that existed is not listed.
- Importing the archive again finds the volumes of the first import in use. Rename them on the review or remove them first.
- A blank form follows an identifier that is unknown, expired, not 32 hexadecimal characters, or from another session, user or environment.

## Refusals

A refused confirmation shows the review again with the error summarised at the top. A refusal that created nothing keeps the upload held. Messages, causes and fixes: [Import refusals](Troubleshooting-Export-Import#import-refusals) and [Import failure](Troubleshooting-Export-Import#import-failure).

- A network that cannot be created, or a volume name in use, invalid or repeated, lists up to ten problems as `Network {name}: {problem}; Volume {name}: {problem}; Host path {path}: {problem}`.
- Another action holding an archived or replacing volume shows the busy message with the action `import`.
- Docker refusing a network or volume create removes the objects created before it.
- A cancelled request or a client that leaves removes the objects created.

## See also

- [Containers export and import](Usage-Export-Import-Containers)
- [Volume import](Usage-Export-Import-Volumes-Import)
- [Create a container](Usage-Containers-Create)
- [Networks](Usage-Networks)
- [Troubleshooting export and import](Troubleshooting-Export-Import)
- [Container export archive](Reference-Archive-Formats#container-export-archive)
