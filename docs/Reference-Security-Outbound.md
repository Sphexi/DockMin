Security properties of connections dockmin makes to registries, remote Docker hosts and object storage, and of the credentials it holds for them. Which destinations are contacted and which addresses are refused: [Security](Reference-Security#outbound-contacts).

## Registry connections

| Item | Fact |
|---|---|
| Registry secret | Stored encrypted and never returned to the browser. The secret input is never given a value |
| Derived registry token | Stored encrypted and never shown |
| CA bundle | Stored as PEM certificates and never shown. The set's page shows the subject, issuer, expiry and SHA-256 fingerprint of each certificate. It may hold only certificates, never a private key |
| After a refused submission | The form is rendered again without the secret and without the certificates |
| Logs and errors | Log lines and error messages never contain the secret, the registry token or certificate text |
| Provider settings | Stored unencrypted. A setting whose name contains `secret`, `password`, `token`, `credential` or `private` is refused |
| Trust | The operating system's root certificates plus the set's CA bundle. The minimum TLS version is 1.2. `SSL_CERT_FILE`, `SSL_CERT_DIR` and the proxy variables are not read |
| Verification off | Allowed only for a set with authentication off. Credentials are never sent to a registry whose certificate is not checked. The database and the connection test enforce this |
| Connection test | Sends credentials only to the saved registry address and to an `https` token service named in the registry's challenge |
| Update check | Never sends credentials without a verified certificate. Does not read proxy variables |

Connection test:

- Credentials are never sent to a plain-HTTP address and never without a verified certificate.
- A redirect from the token service is not followed.
- A secret is never sent to an address that was not saved.

Reviews that contact registries:

- An adopt everything review sends manifest `HEAD` requests to the address of every credential set granted to the environment, entries with authentication off included. With none granted, no registry is contacted.
- A held adoption review is kept in process memory only, never on disk. It holds the text and secret values of the files each stack would store. No page shows a secret value.

Swarm services:

- Swarm keeps a registry credential with the service and hands it to the nodes that pull the image. Docker does not return it, and dockmin never shows it, stores it in a row, or writes it to a log.
- Deleting a registry credential set does not remove the credential Swarm holds for a service.
- A credential stored with a service is renewed only by `container-updater`, and only for a service bound to an Amazon ECR set. Without a renewal the credential can expire. A service bound to any other provider is never renewed.

## Remote Docker hosts

| Item | Fact |
|---|---|
| Transport | Mutual TLS only. Plain TCP (port 2375) is refused. An unauthenticated Docker socket grants root on the host |
| Server certificate | Verified against the supplied CA certificate only. System roots are not trusted. The minimum TLS version is 1.2 |
| Client key | Encrypted at rest and never shown |
| CA certificate | Never shown |
| Forms | No form field is given a value for the TLS items, and they are never sent back to the browser |
| Upload | Text outside PEM blocks is discarded |
| Daemon trust | Any client holding a certificate signed by the daemon's `tlscacert` has root-equivalent control of the host |
| Events connection | One long-lived Engine events connection per watched environment, at most 128, over the environment's own client. `DOCKMIN_ENGINE_EVENTS=health` limits it to environments with a health automation: [Engine events](Reference-Limits-Environments#engine-events) |
| Local socket environment | Access is access to the Docker host dockmin runs on. A standard user granted it can see its objects but cannot change anything on it. Only administrators can |

Compose invocations against a remote environment:

- The environment's CA, client certificate and decrypted client key are written to the invocation's work directory (directory `0700`, files `0600`).
- The directory is removed when the invocation ends, whether it succeeded, failed or timed out. Anything left by a crash is removed at start.
- The host's certificate is verified against the environment's CA only.
- The Compose process does not inherit the server's environment, receives no proxy variables and receives no registry credentials or credential helper.

## Object storage and exports

| Item | Fact |
|---|---|
| Secret access key | Stored encrypted and never shown |
| CA certificates | Never shown. Only subject, issuer, expiry and fingerprint are. A bundle that holds a private key is refused |
| Client behaviour | Does not follow redirects and does not read proxy environment variables |
| Restore | Reads through the credential of the target the administrator chooses and uses no other credential |
| `activity-log-exporter` | Connects to the configured endpoint of its object storage target only, and only at an address the [address policy](Reference-Security#address-policy) allows |
| Exported log content | Everything the log holds, including attempted usernames, addresses and `detail`. Read access to the bucket gives access to all of it |
| Container and service logs | Exported by `container-log-exporter` without scrubbing. A secret a container prints is in the bucket |

- An `http` endpoint carries the exported log in clear text, and a target with certificate verification off accepts any server at the address. Each client build for either logs `object_storage_plaintext` or `object_storage_tls_unverified`.
- Use a bucket credential that is not an administrator of the storage server. Some servers create a missing bucket when an administrator credential writes to it, so a wrong bucket name goes unnoticed.

## See also

- [Security](Reference-Security)
- [Registries](Administration-Registries)
- [Object storage](Administration-Object-Storage)
- [Environments](Usage-Environments)
- [Activity](Administration-Activity)
