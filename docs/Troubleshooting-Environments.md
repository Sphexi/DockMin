Messages shown by the environment connection test, the snapshot refresh, the environment forms and adopt everything, with the cause and the fix. An administrator's environment page shows the status and, for `unreachable`, the stage that failed. Run `Test connection` for the current result ([Connection test](Usage-Environments#connection-test)).

## Local socket

Stage `Socket`.

| Message | Cause | Fix |
|---|---|---|
| `Nothing exists at this path. Check the path, and that the Docker socket is mounted into this container if this product runs in one.` | The socket is not mounted at that path | Mount `/var/run/docker.sock` into the container, or enter the mounted path |
| `Permission denied. The account this product runs as cannot open the socket; check its owner, group and mode.` | The process user (uid 10001) is not in the socket's group | Recreate the container with the socket's group: add `--group-add "$(stat -c %g /var/run/docker.sock)"` to the `docker run` command. With Compose, set `DOCKER_GID` to the socket's group id and recreate the container |
| `The socket exists but nothing is listening on it. Check that the Docker daemon is running.` | The Docker daemon is not running | Start the daemon |
| `The path exists but is not a Unix socket.` | The path names a file or directory | Enter the socket's path |
| `The path is too long to be a Unix socket address.` | The path is over 107 bytes | Enter a shorter path |
| `The socket could not be opened.` | Any other open error | [Local socket](Usage-Environments-Local-Socket) |

The environment list reads `Failed at Socket` for these, and the `Docker Engine` stage reads `Not run.` Any failure at the `Docker Engine` stage: [Docker Engine stage](#docker-engine-stage).

```bash
docker exec dockmin ls -l /var/run/docker.sock
docker exec dockmin id
stat -c %g /var/run/docker.sock
```

The first two commands show the socket's owner and group and the container user's groups. The third, run on the Docker host, prints the group id for `--group-add` or `DOCKER_GID`. With Compose, run the first two as:

```bash
docker compose exec dockmin ls -l /var/run/docker.sock
docker compose exec dockmin id
```

## Remote host over TLS

Stages `DNS lookup` and `TCP connection`. The later stages follow in [TLS handshake stage](#tls-handshake-stage) and [Server certificate stage](#server-certificate-stage).

### DNS lookup

| Message | Cause | Fix |
|---|---|---|
| `The name does not exist. Check the spelling, or use the host's IP address.` | Misspelt host, or no DNS record | Check the name. Resolve it from the container with the first command below. Enter the IP address instead if DNS is the problem |
| `The DNS server did not answer. Check this server's DNS configuration.` | The resolver configured on the dockmin server is down or unreachable | Fix the resolver, or enter the IP address |
| `The DNS server reported a permanent failure for this name.` | The authoritative server refuses the name | Correct the record, or enter the IP address |
| `The name resolved, but to no usable address.` | The record has no IPv4 or IPv6 address | Add an address record |
| `The name lookup failed.` | Any other resolver error | Resolve the name from the container with the first command below |

### TCP connection

| Message | Cause | Fix |
|---|---|---|
| `The connection was refused. Nothing is listening on this port, or a firewall is rejecting it.` | Nothing listens on the port, or a firewall rejects it | Check that `dockerd` listens on the port and that the firewall admits the dockmin server |
| `There is no route to the host. Check the address and the network path.` | Wrong address or no network path | Correct the address. Check the route from the dockmin server |
| `This server's network policy blocked the connection.` | An egress policy on the dockmin server | Allow the connection |
| `This address is on this server or a link-local network. Set DOCKMIN_PERMITTED_INTERNAL_NETWORKS to allow it.` | Every address the name resolves to is internal | Use an address that is not internal, or permit it with `DOCKMIN_PERMITTED_INTERNAL_NETWORKS` ([Address policy](Reference-Security#address-policy)) |
| `The connection timed out after 5 seconds. The host is down or a firewall is dropping the packets.` | Host down, or a firewall drops packets | Check the host and the firewall |
| `The connection could not be established.` | Any other connect error | [Connection test](Usage-Environments#connection-test) |

```bash
docker compose exec dockmin getent hosts <host-name>
```

The command resolves the name from the container. For a container started with `docker run`, write `docker exec dockmin` in place of `docker compose exec dockmin`.

## TLS handshake stage

| Message | Cause | Fix |
|---|---|---|
| `The server does not speak TLS on this port. Docker's TLS port is normally 2376; 2375 is the unencrypted port.` | The port is plain TCP (`2375`) or another service | Use the TLS port, normally `2376` ([Configure the daemon](Usage-Environments-Remote-TLS#configure-the-daemon)) |
| `The server does not offer TLS 1.2 or later, which is the minimum this product uses.` | The daemon or a proxy is limited to older protocols | Allow TLS 1.2 or later |
| `The server rejected the client certificate. Check that the daemon trusts the CA that issued it and that the certificate has not expired.` | The daemon's CA does not trust the issuer of the client certificate, or the certificate is expired | Check the client certificate against the daemon's `tlscacert` with the second command below |
| `The server rejected the handshake. It may not accept the client certificate, or it shares no cipher suite with this server.` | The client certificate is not accepted, or no cipher suite is shared | Check the client certificate as above, and the cipher suites the daemon accepts |
| `The server closed the connection during the TLS handshake. It may have rejected the client certificate or may not support TLS 1.2 or later.` | The client certificate is rejected, or the TLS version is old | Check the client certificate as above. Allow TLS 1.2 or later |
| `The server closed the connection after the handshake without answering. A daemon that requires client certificates may have rejected this one.` | The client certificate is rejected, or the service is not a Docker daemon | Check the client certificate as above. Check that the port belongs to the daemon |
| `The TLS handshake completed, but the server did not answer a request within 10 seconds. It may be rejecting the client certificate or may not be a Docker daemon.` | The client certificate is rejected, or the service is not a Docker daemon | Check the client certificate as above. Check that the port belongs to the daemon |
| `The server ended the handshake with a TLS alert.`, `The TLS handshake failed.`, `The TLS connection failed after the handshake.`, `The TLS connection failed.` | Other TLS errors | [Verify the daemon](Usage-Environments-Remote-TLS#verify-the-daemon) |
| `The stored TLS material could not be loaded. Replace the CA certificate, client certificate and client key.` | The stored material is unreadable | Edit the environment and supply all three items again |

```bash
openssl s_client -connect <host-name>:2376 -CAfile ca.pem -cert client-cert.pem -key client-key.pem -verify_hostname <host-name> < /dev/null
openssl x509 -in server-cert.pem -noout -dates -ext subjectAltName
```

The first command, run from any machine that reaches the daemon, prints `Verify return code: 0 (ok)` when the daemon's certificate chain and name verify, and `Verify return code: 62 (hostname mismatch)` when the name is missing from the certificate. An `alert` line after the handshake means the daemon rejected the client certificate. For a host given as an IP address, replace `-verify_hostname <host-name>` with `-verify_ip <host-address>`. The second prints the server certificate's dates and names.

## Server certificate stage

A TLS handshake that completes with an unverifiable server certificate reports `Passed` for the handshake (`The server speaks TLS and a protocol version was agreed.`) and `Failed` for this stage.

| Message | Cause | Fix |
|---|---|---|
| `The server's certificate was not issued by the supplied CA certificate. Upload the CA certificate the daemon's certificate was signed with.` | The CA certificate given to dockmin did not sign the daemon's certificate | Supply the CA that signed it |
| `The server's certificate has expired.` | The daemon certificate is past its end date | Renew the certificate |
| `The server's certificate is not valid yet. Check the clocks on the daemon's host and on this server.` | Clock skew between the daemon's host and the dockmin server | Correct the clocks |
| `The server's certificate does not cover the host name or IP address used to reach it. It must list that name or address as a Subject Alternative Name.` | The Subject Alternative Name list lacks the exact value in `Host` | Issue a server certificate with that name ([Generate TLS material](Usage-Environments-Remote-TLS#generate-tls-material)), or enter a name the certificate holds |
| `The server's certificate is not valid for server authentication.` | The certificate lacks `serverAuth` | Issue a new certificate |
| `The server's certificate, or its issuer, uses a key or digest that is too weak.` | A weak key or signature in the daemon's chain | Issue a new certificate |
| `The server's certificate could not be verified against the supplied CA certificate.` | Any other verification error | [Verify the daemon](Usage-Environments-Remote-TLS#verify-the-daemon) |

## Docker Engine stage

Both stage names apply to a local socket and a remote host. The two API version messages set the status `version_unsupported`. Every other failure sets `unreachable`.

| Message | Cause | Fix |
|---|---|---|
| `The daemon's API version is <version>; this product supports 1.44 to 1.51. Upgrade Docker on that host.` | Docker is too old | Upgrade the daemon to API 1.44 or later ([Supported Engine API versions](Usage-Environments-Status#supported-engine-api-versions)) |
| `The daemon only accepts API versions newer than the 1.44 to 1.51 this product supports. Use a newer release of this product.` | dockmin is older than the daemon requires | Upgrade dockmin |
| `The Engine refused the request as unauthorised or forbidden (HTTP <code>).` | An authorisation plugin or gateway sits in front of the daemon | Allow dockmin's requests through it |
| `A gateway in front of the Engine answered HTTP <code>.` | A reverse proxy error | Check the proxy in front of the daemon |
| `The connection to the Engine was lost or timed out.` | A network fault or an overloaded daemon | Retry. Check the daemon's load and the network |
| `The endpoint answered, but not like a Docker Engine API (HTTP <code>). Check that the address and port belong to the Docker daemon.` | The address and port belong to another service | Correct the host and port |
| `The endpoint sent far more data than a Docker Engine API replies with.` | The reply is over 1 MiB, from another service | Correct the host and port |
| `The Engine could not be queried.` | Any other error | [Status](Usage-Environments-Status#status) |

## Environments that could not be read

| Message | Cause | Fix |
|---|---|---|
| The Instance page lists environments under the notice `Some environments could not be read, so the protection …` | When dockmin looked for its own container, those environments did not answer within 8 s, and none had been read before | Fix the environment ([Local socket](#local-socket), [Remote host over TLS](#remote-host-over-tls)). dockmin looks again after 5 s, then 10 s, doubling up to 5 minutes, until every environment has answered. For a Swarm manager that answers and stays listed, see [Unknown service](Usage-Swarm-Services#while-dockmins-own-service-is-unknown) |

Creating, deleting or testing an environment, or changing its connection, looks again at once.

Until every environment has answered, a volume, a Compose project or a Swarm service of dockmin's container may be removable from those environments. The container's own id is protected everywhere.

## Snapshot and refresh messages

A stage that exceeds its own limit reports `<Subject> did not finish within <N> seconds.` The subject is `The name lookup`, `The connection attempt`, `Opening the socket`, `The TLS handshake`, `The certificate check` or `The Engine`. A stage cut short by the whole-test limit reports `The test reached its overall time limit of 30 seconds.` The limits are in [Connection test](Usage-Environments#connection-test).

| Message | Cause | Fix |
|---|---|---|
| `The host did not answer within the refresh time limit.` | The host exceeded the per-host limit of a refresh. Status `unreachable` at the Engine stage. Counts are unknown | [Refresh on demand](Usage-Environments-Status#snapshot-cache) |
| `Too many objects to count.` | A listing reply is larger than 4 MiB. The status stays `reachable` and all counts are unknown | None. The counts stay unknown until the host lists fewer objects |
| `The host answered but its object counts could not be read.` | The host answered the status check but the count reads failed | [Refresh on demand](Usage-Environments-Status#snapshot-cache) |
| `Counts unavailable: the last refresh failed` | The environment list shows this under the name when the last refresh failed | [Environment page](Usage-Environments-Status#environment-page) |
| `Refresh requested. The counts update shortly.` | `Refresh counts` was accepted | None |

## Connection field refusals

| Message | Cause | Fix |
|---|---|---|
| `Use 1 to 64 printable characters.` | The name is empty, longer than 64 characters or holds non-printable characters | As the message says |
| `An environment with this name already exists.` | A name is unique, ignoring case | [Connection fields](Usage-Environments#connection-fields) |
| `An environment already uses this endpoint: <name>.` | One environment exists per endpoint | [Environment list](Usage-Environments#environment-list) |
| `Enter a port number between 1 and 65535.` | The port is not 1 to 65535 in ASCII digits | As the message says |
| `This address is on this server or a link-local network. Set DOCKMIN_PERMITTED_INTERNAL_NETWORKS to allow it.` | The host is internal. Shown as a field error at save and at the TCP stage of the connection test. Engine requests make the environment unreachable with the same text | Permit the network, or use another address. [Address policy](Reference-Security#address-policy) lists the internal ranges; [Configuration](Reference-Configuration#listeners-and-network) gives the format of `DOCKMIN_PERMITTED_INTERNAL_NETWORKS` |
| `The environment's host name could not be resolved from this server.` | A stack operation on a TCP environment: the host name did not resolve within 5 seconds | [Address policy](Reference-Security#address-policy) |
| `Refusing to connect to a Docker Engine over plain TCP.` | A remote environment was submitted with none of the three TLS items. The message continues that an unauthenticated Docker socket grants root on the host and that a CA certificate, a client certificate and a client key are required | Supply all three items |
| `Review the endpoint before saving; the one you were shown no longer matches.` | The previewed endpoint differs from the endpoint of the submitted fields | Preview again, then save |
| `This environment was changed by someone else. Reload and try again.` | The connection was changed while the form was open | Reload the form |

## TLS material refusals and warnings

| Message | Cause | Fix |
|---|---|---|
| `That text is longer than 64 KiB.`, `That file is larger than 64 KiB.` | An item exceeds 64 KiB | [TLS material in dockmin](Usage-Environments-Remote-TLS#tls-material-in-dockmin) |
| `That file is not text. Upload a PEM file.` | The file is not UTF-8 text | Upload a PEM file |
| `The client certificate expired on YYYY-MM-DD.`, `The CA certificate is not valid until YYYY-MM-DD.`, `Certificate 2 of the CA certificate expired on YYYY-MM-DD.` | A certificate is expired or not yet valid. A bundle names the position | [Replace TLS material](Usage-Environments-Remote-TLS#replace-tls-material) |
| `The connection layer could not load these three items together.` | The items do not form a TLS client identity | [TLS material in dockmin](Usage-Environments-Remote-TLS#tls-material-in-dockmin) |
| `The client key is passphrase-protected. Remove the passphrase and upload it again.` | The key is encrypted | Remove the passphrase ([TLS material in dockmin](Usage-Environments-Remote-TLS#tls-material-in-dockmin)) |
| `The client key does not match the client certificate.` | The key does not belong to the leaf certificate | [TLS material in dockmin](Usage-Environments-Remote-TLS#tls-material-in-dockmin) |
| `Upload the CA certificate, the client certificate and the client key together.` | One or two items were supplied on edit | Supply all three, or none |
| `TLS material applies only to a remote environment.` | TLS items were supplied with the local kind | [Add a remote TLS environment](Usage-Environments-Remote-TLS#add-a-remote-tls-environment) |
| `No readable client certificate is stored. Edit the environment and upload the certificates again.` | The stored certificate cannot be read | Upload all three items again |

Warnings that do not block saving appear on the environment page after the save:

| Warning | Cause | Fix |
|---|---|---|
| `The client certificate is not issued by any supplied CA certificate. The CA verifies the daemon's certificate; confirm the daemon trusts the client certificate's issuer.` | No supplied CA certificate directly issued the client certificate | Confirm the daemon trusts the issuer |
| `<Certificate> expires on YYYY-MM-DD, within 30 days.` | A certificate expires within 30 days | Replace it ([Replace TLS material](Usage-Environments-Remote-TLS#replace-tls-material)) |

## Access, group, tag and deletion refusals

| Message | Cause | Fix |
|---|---|---|
| `Choose one user or one team.` | Neither or both were chosen | Choose one |
| `Enter a username.`, `Enter a team name.` | The name is empty | Enter the name |
| `No user has that username.`, `No team has that name.` | The name is unknown | [Access](Usage-Environments#access) |
| `Administrators reach every environment and need no grant.` | An administrator was named | None |
| `That user is disabled.` | A disabled user was named | [Access](Usage-Environments#access) |
| `That grant already exists.`, `That grant does not exist.` | The grant exists, or does not exist on revoke | None |
| `That group name is taken.` | Group names are unique, ignoring case | [Groups](Usage-Environments#groups) |
| `Changed since it was reviewed; nothing was deleted.` | The group was renamed after the review | Open the confirmation again |
| `That tag already exists.` | Tag names are unique, ignoring case | [Tags](Usage-Environments#tags) |
| `Select at least one environment.`, `Select at most 50 environments.` | The deletion selection is empty or over 50 | Select 1 to 50 environments |
| `An automation is running against this environment. Try again when it ends.` | A run of one of the environment's jobs is in progress | Wait for the run to end |
| `It is already being deleted.` | Another deletion of the environment has not ended | Wait for its result |
| `Your account may no longer delete it.` | The account was disabled or lost the administrator role during the deletion | Sign in as an administrator and delete it again |
| `dockmin is shutting down, so it was not deleted.` | dockmin stopped during the deletion | Delete it again after the start |
| `N activity entries are already detached from it. Delete it again to finish.` | Ends a message above when the deletion was refused after its history was detached | Delete it again |
| `Too many jobs are running` | A deletion with a long activity history exceeds the job limits | Wait for a job to end |
| `It could not be deleted.` | An environment failed to delete for another reason | [Deleting an environment](Usage-Environments#deleting-an-environment). The server log carries the line `environment_delete_failed` with the environment id and the error type |

## Adopt everything messages

| Message | Cause | Fix |
|---|---|---|
| `The environment is not reachable`: `Test the connection, then start the review again.` | The host is not reachable | Run `Test connection`, then start again |
| `Too many jobs are running` | A review job exceeds the job limits | Wait for a job to end |
| `The review failed.` | An unexpected failure, or a host that cannot be read in full | Start a new review |
| `The review has expired`: `A review is held for 30 minutes for the person who started it and is dropped once applied. Start a new review.` | The review was applied, is older than 30 minutes, or dockmin restarted | Start a new review |
| `Already being applied`: `This review is already being applied. Its result is shown to the request that started it.` | A second apply of the same review | Wait for the first apply |
| `Confirm the selection first`: `The selection was not confirmed, or the review was replaced. Review and confirm again.` | Apply without a confirmed selection | Confirm the selection |
| `The host changed`: `The host or the access settings changed since you reviewed it; nothing was changed.` | The plan at apply time differs from the confirmed plan | Start a new review |
| `Check the selection`: `A ticked target is not part of this review.` | A posted value is not part of the review | Reload the review |
| `Check the selection`: `That target cannot be selected.` | A stack needs a file, or an image has no verified set | [Review page](Usage-Environments-Adopt-Everything#review-page) |
| `Check the selection`: `Choose a credential set for {reference}.` | An `ambiguous` image is ticked with no set chosen | Choose a set |
| `Check the selection`: `{set} did not read {reference}.` | The chosen set did not read the image | Choose a set that read it |
| `Check the selection` with the message of a field | An unknown owner or team, or an access level other than `read` or `write` | [Review page](Usage-Environments-Adopt-Everything#review-page) |

## See also

- [Usage-Environments](Usage-Environments)
- [Usage-Environments-Local-Socket](Usage-Environments-Local-Socket)
- [Usage-Environments-Remote-TLS](Usage-Environments-Remote-TLS)
- [Usage-Environments-Adopt-Everything](Usage-Environments-Adopt-Everything)
- [Troubleshooting-Startup](Troubleshooting-Startup)
- [Reference-Security](Reference-Security)
