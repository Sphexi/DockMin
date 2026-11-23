Messages shown by the registry credential set form: fields, provider settings, address, secret, TLS certificate bundle and certificate verification, with their causes and fixes. The connection test messages are on [Registry connection test messages](Troubleshooting-Images-and-Registries-Connection-Test).

## Name, authentication and secret

| Message | Cause | Fix |
|---|---|---|
| `Enter a name.` | The name is empty | [Fields](Administration-Registries#fields) |
| `The name is at most 64 characters.` | The name is longer than 64 characters after trimming | [Fields](Administration-Registries#fields) |
| `The name may not contain control characters.` | The name contains a control or format character | [Fields](Administration-Registries#fields) |
| `A registry credential set with this name already exists.` | Another set has the name, ignoring case | [Fields](Administration-Registries#fields) |
| `Choose a registry provider.` | The form was submitted with no provider | [Fields](Administration-Registries#fields) |
| `This provider always needs credentials.` | Authentication is off for Amazon ECR | [Fields](Administration-Registries#fields) |
| `Enter the user name.` | Authentication is on and the user name is empty | [Fields](Administration-Registries#fields) |
| `The user name is at most 256 characters.` | The user name is too long | [Fields](Administration-Registries#fields) |
| `The user name may not contain a colon.` | The user name has a colon | [Fields](Administration-Registries#fields) |
| `The user name may not contain control characters.` | The user name has a control or format character | [Fields](Administration-Registries#fields) |
| `Enter the secret.` | Authentication is on and no secret is stored and none was entered, or authentication was off and is now on | Enter the secret |
| `The secret is at most 16384 characters.` | The secret is too long | [Fields](Administration-Registries#fields) |
| `The secret may not contain control characters.` | The secret has a control character other than tab, carriage return or line feed | [Fields](Administration-Registries#fields) |
| `These settings are not valid for this provider.` | A setting does not belong to the chosen provider | [Fields](Administration-Registries#fields) |
| `The stored secret cannot be read with the current encryption key. Enter it again.` | The stored secret cannot be decrypted with the current key. The connection test is refused | Enter the secret again |
| `The stored secret of that registry credential set cannot be read. An administrator needs to enter it again.` | The same condition on a pull | An administrator enters the secret again |
| `Enter the secret again. Changing the provider, address, region, GitLab instance URL, certificate bundle or certificate verification requires it.` | The edit changed one of those and the secret is blank | Enter the secret again |

## Provider settings

| Message | Cause | Fix |
|---|---|---|
| `The organisation is not a valid GitHub organisation or user name.` | `GitHub organisation` is not a valid GitHub name | [Providers](Administration-Registries-Providers) |
| `Use organisation needs an organisation name.` | `Pull images under the organisation` is checked with no organisation | [Providers](Administration-Registries-Providers) |
| `The instance URL is not a valid https address.` | `GitLab instance URL` is not a valid address | [Providers](Administration-Registries-Providers) |
| `The instance URL must be an https address without credentials, query or fragment.` | The URL has a credential, query or fragment, or is not `https` | [Providers](Administration-Registries-Providers) |
| `The instance URL does not have a valid host.` | The host of the URL is not valid | [Providers](Administration-Registries-Providers) |
| `The project ID is not valid.` or `The value is not valid.` | `Project ID` is not a positive integer within range | [Providers](Administration-Registries-Providers) |
| `The project path must look like group/project.` | `Project path` has fewer than two segments or invalid characters | [Providers](Administration-Registries-Providers) |
| `The region is required.` | `AWS region` is empty | [Providers](Administration-Registries-Providers) |
| `The region is not an AWS region such as eu-west-2.` | `AWS region` does not match the region form | [Providers](Administration-Registries-Providers) |
| `<label> <reason>.` | General form of a provider setting refusal, with the setting's label | [Providers](Administration-Registries-Providers) |

## Registry address

| Message | Cause | Fix |
|---|---|---|
| `Enter the registry's host name or IP address.` | The address is empty | [Address rules](Administration-Registries#address-rules) |
| `The registry address must not contain spaces or control characters.` | The address has a space, control or invisible character | [Address rules](Administration-Registries#address-rules) |
| `An IPv6 address must be written in square brackets.` | A bare IPv6 address | [Address rules](Administration-Registries#address-rules) |
| `Plain-HTTP registries are not supported. Credentials would cross the network unencrypted; use an https address.` | The address starts with `http://` | [Address rules](Administration-Registries#address-rules) |
| `The port must be a number from 1 to 65535.` | The port is `0`, above 65535 or empty | [Address rules](Administration-Registries#address-rules) |
| `The host looks like a number but is not a dotted IPv4 address.` | A numeric host such as `127.1` or `2130706433` | [Address rules](Administration-Registries#address-rules) |
| `The address for this provider is always docker.io.` | A fixed-address provider has another address | [Address rules](Administration-Registries#address-rules) |
| `This address is on this server or a link-local network. Set DOCKMIN_PERMITTED_INTERNAL_NETWORKS to allow it.` | The registry is on this server or a link-local network | [Address policy](Reference-Security#address-policy) |

Update checks of an address the policy refuses report `Unknown` with reason `address_refused`.

## TLS certificate bundle

| Message | Cause | Fix |
|---|---|---|
| `The certificate bundle is larger than 64 KiB.`, `That file is larger than 64 KiB.` or `That text is longer than 64 KiB.` | The pasted text or file exceeds 64 KiB | [TLS and CA bundle](Administration-Registries-Providers#tls-and-ca-bundle) |
| `That file is not text. Upload a PEM file.` | The file is not UTF-8 text | [TLS and CA bundle](Administration-Registries-Providers#tls-and-ca-bundle) |
| `The certificate bundle is not in PEM format.` | No PEM block | [TLS and CA bundle](Administration-Registries-Providers#tls-and-ca-bundle) |
| `The certificate bundle contains a private key. Provide only certificates.` | The bundle has a private key | [TLS and CA bundle](Administration-Registries-Providers#tls-and-ca-bundle) |
| `The certificate bundle must contain only CERTIFICATE blocks.` | Another block type | [TLS and CA bundle](Administration-Registries-Providers#tls-and-ca-bundle) |
| `The certificate bundle could not be read as PEM certificates.` | A block is unreadable | [TLS and CA bundle](Administration-Registries-Providers#tls-and-ca-bundle) |
| `The certificate bundle contains more than 10 certificates.` | More than 10 certificates | [TLS and CA bundle](Administration-Registries-Providers#tls-and-ca-bundle) |
| `Certificate <n> of the bundle expired on <date>.` | A certificate has expired | [TLS and CA bundle](Administration-Registries-Providers#tls-and-ca-bundle) |
| `Certificate <n> of the bundle is not valid until <date>.` | A certificate is not yet valid | [TLS and CA bundle](Administration-Registries-Providers#tls-and-ca-bundle) |
| `The connection layer could not load this certificate bundle.` | The bundle does not load with the system roots | [TLS and CA bundle](Administration-Registries-Providers#tls-and-ca-bundle) |
| `A certificate bundle is used only when certificates are verified.` | A bundle with verification off | [TLS and CA bundle](Administration-Registries-Providers#tls-and-ca-bundle) |
| `Certificate verification can be turned off only for a registry without authentication. Supply the registry's certificate as a bundle instead.` | Verification is off and authentication is on | Supply the registry's certificate as a bundle instead |

## See also

- [Troubleshooting images and registries](Troubleshooting-Images-and-Registries)
- [Registries](Administration-Registries)
- [Registry providers](Administration-Registries-Providers)
