Messages shown beside the fields of the object storage target form. The fields are described on [Object storage](Administration-Object-Storage#fields).

## Field errors

| Field | Message |
|---|---|
| Name | `Enter a name.`, `The name is at most 64 characters.`, `The name may not contain control characters.`, `An object storage target with this name already exists.` |
| Endpoint address | `Enter an http or https address with a host name and no user name, path, query or fragment.`; the internal-address text ([Internal addresses](Administration-Object-Storage#internal-addresses)) |
| Region | `Use letters, digits, '.', '_' and '-', starting with a letter or digit.` |
| Bucket | Path-style: `Use letters, digits, '.', '_' and '-', starting with a letter or digit.` Virtual-host: `Virtual-host addressing needs a single lower-case DNS label.` |
| Use path-style addressing | `Virtual-host addressing needs a host name, not an IP address. Use path-style addressing for this endpoint.` |
| Access key ID | `Use 1 to 128 letters, digits and . _ @ + = -.` |
| Secret access key | `Enter the secret access key.`, `The secret is at most 1024 characters.`, `The secret may not contain control characters.` |
| Secret access key, on an edit that needs it again | `The endpoint, bucket, addressing style or certificate settings changed, so enter the secret access key again.` |
| Backup folder, Activity log folder | `Use letters, digits, '.', '_', '-' and '/', with no empty or dot-only segment.` |
| Activity log folder | `The backup and activity log prefixes must differ.`, `Neither prefix may be a folder inside the other.` |
| Archives to keep | `Enter a whole number from 1 to 1000, or leave it blank to keep every archive.` |
| Delete older backup archives in this bucket | `Confirm that older backup archives in this bucket will be deleted.` |
| Additional CA certificates | The [CA bundle](Administration-Object-Storage#tls) messages |

## CA bundle messages

Shown beside `Additional CA certificates` ([TLS](Administration-Object-Storage#tls)).

| CA bundle message | Cause |
|---|---|
| `The certificate bundle is larger than 64 KiB.`, `That file is larger than 64 KiB.`, `That text is longer than 64 KiB.` | Over the size limit |
| `That file is not text. Upload a PEM file.` | An uploaded file that is not UTF-8 |
| `The certificate bundle is not in PEM format.` | No PEM block |
| `The certificate bundle contains a private key. Provide only certificates.` | A `PRIVATE KEY` block |
| `The certificate bundle must contain only CERTIFICATE blocks.` | Another block type |
| `The certificate bundle could not be read as PEM certificates.` | A block that does not parse |
| `The certificate bundle contains more than 10 certificates.` | More than 10 |
| `Certificate <n> of the bundle is not valid until <date>.`, `Certificate <n> of the bundle expired on <date>.`, `Certificate <n> of the bundle has an unreadable validity period.` | A certificate outside its validity period |

## See also

- [Administration-Object-Storage](Administration-Object-Storage)
- [Reference-Security](Reference-Security)
