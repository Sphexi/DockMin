Messages shown by the registry connection test, grouped by the stage that failed, with their usual causes. Certificate and connection messages name the subject that failed: `registry` or `token service`. A certificate or connection fault on the token service is reported in the Authentication stage. The stages are described on [Connection test](Administration-Registries-Connection-Test).

## Token exchange

| Message | Usual cause | Fix |
|---|---|---|
| The messages in [Amazon ECR](Troubleshooting-Images-and-Registries#amazon-ecr) | See that table | [Amazon ECR](Troubleshooting-Images-and-Registries#amazon-ecr) |
| `No credential exchange is configured for this provider.` / `The credential exchange could not be completed.` | Internal fault | [Stages](Administration-Registries-Connection-Test#stages) |

## Name lookup

| Message | Usual cause | Fix |
|---|---|---|
| `The name does not exist. Check the spelling, or use the host's IP address.` | Misspelt host, or no DNS record | As the message says |
| `The DNS server did not answer. Check this server's DNS configuration.` | The resolver configured on the dockmin server is down or unreachable | As the message says |
| `The DNS server reported a permanent failure for this name.` | The authoritative server refuses the name | [Stages](Administration-Registries-Connection-Test#stages) |
| `The name resolved, but to no usable address.` | Record without an IPv4 or IPv6 address | [Stages](Administration-Registries-Connection-Test#stages) |
| `The name lookup failed.` | Any other resolver error | [Stages](Administration-Registries-Connection-Test#stages) |

## TCP connection

| Message | Usual cause | Fix |
|---|---|---|
| `The connection was refused. Nothing is listening on this port, or a firewall is rejecting it.` | Nothing listens on the port, or a firewall rejects it | [Stages](Administration-Registries-Connection-Test#stages) |
| `There is no route to the host. Check the address and the network path.` | Wrong address or no network path | As the message says |
| `This server's network policy blocked the connection.` | Egress policy on the dockmin server | [Stages](Administration-Registries-Connection-Test#stages) |
| `This address is on this server or a link-local network. Set DOCKMIN_PERMITTED_INTERNAL_NETWORKS to allow it.` | The registry resolves only to internal addresses that no permit covers | [Address policy](Reference-Security#address-policy) |
| `The connection timed out after 5 seconds. The host is down or a firewall is dropping the packets.` | Host down, or a firewall drops packets | [Stages](Administration-Registries-Connection-Test#stages) |
| `The connection could not be established.` | Any other connect error | [Stages](Administration-Registries-Connection-Test#stages) |

## TLS handshake

| Message | Usual cause | Fix |
|---|---|---|
| `This server has no operating system root certificates to verify the registry with. Install them in the image this server runs from.` | The image has no root certificate store | As the message says ([Registry connections](Administration-Registries#registry-connections)) |
| `The stored CA bundle could not be loaded. Replace it.` | Stored bundle unreadable | As the message says |
| `The server does not speak TLS on this port. Registries are served over https; check the port.` | Plain-HTTP port or another service | [Stages](Administration-Registries-Connection-Test#stages) |
| `The server does not offer TLS 1.2 or later, which is the minimum this product uses.` | Registry or proxy restricted to older protocols | [Stages](Administration-Registries-Connection-Test#stages) |
| `The server rejected the handshake; it shares no cipher suite with this server.` | No cipher in common | [Stages](Administration-Registries-Connection-Test#stages) |
| `The server ended the handshake with a TLS alert.` | Server refused the connection | [Stages](Administration-Registries-Connection-Test#stages) |
| `The server closed the connection during the TLS handshake. It may not support TLS 1.2 or later.` | Wrong service, or protocol restriction | [Stages](Administration-Registries-Connection-Test#stages) |
| `The TLS handshake failed.` / `The TLS connection failed.` | Any other handshake or socket error | [Stages](Administration-Registries-Connection-Test#stages) |

## Server certificate

| Message | Usual cause | Fix |
|---|---|---|
| `The registry's certificate was not issued by a trusted authority. If it uses a private CA, add that CA certificate to this set's CA bundle.` | Private CA: add its certificate to the set's CA bundle (GitLab and custom) or to the image's root store | Add the private CA's certificate to the set's CA bundle (GitLab and custom) or to the image's root store ([TLS and CA bundle](Administration-Registries-Providers#tls-and-ca-bundle)) |
| `The registry's certificate has expired.` | Registry certificate past its end date | [Stages](Administration-Registries-Connection-Test#stages) |
| `The registry's certificate is not valid yet. Check the clocks on its host and on this server.` | Clock skew between the registry host and the dockmin server | As the message says |
| `The registry's certificate does not cover the host name or IP address used to reach it.` | The certificate's Subject Alternative Names lack the exact address entered | [Stages](Administration-Registries-Connection-Test#stages) |
| `The registry's certificate is not valid for server authentication.` | Certificate lacks `serverAuth` | [Stages](Administration-Registries-Connection-Test#stages) |
| `The registry's certificate, or its issuer, uses a key or digest that is too weak.` | Weak key or signature in the chain | [Stages](Administration-Registries-Connection-Test#stages) |
| `The registry's certificate could not be verified.` | Any other verification error | [Stages](Administration-Registries-Connection-Test#stages) |

## Registry API

| Message | Usual cause | Fix |
|---|---|---|
| `The address answered with a redirect (HTTP <code>). Redirects are not followed; use the address the registry is served from.` | Address is a front page or an alias | As the message says |
| `The address answered HTTP <code>, which is not a Docker registry API response.` | Address and port belong to another service | [Stages](Administration-Registries-Connection-Test#stages) |
| `The address answered, but not like a Docker registry: it sent no registry API header.` | Not a registry. A registry sends `Docker-Distribution-Api-Version: registry/2.0`, or answers `401` with a `Basic` or `Bearer` challenge | [Stages](Administration-Registries-Connection-Test#stages) |
| `The registry closed the connection without answering.`, `The registry's reply was not valid HTTP.`, `The registry's reply was far larger than a registry sends.` | Proxy fault, wrong service, network fault | [Stages](Administration-Registries-Connection-Test#stages) |
| `The connection to the registry was lost.`, `The TLS connection to the registry failed: <reason>` | Proxy fault, wrong service, network fault | [Stages](Administration-Registries-Connection-Test#stages) |

## Authentication

| Message | Usual cause | Fix |
|---|---|---|
| `The registry's authentication challenge is malformed or too large.` | Challenge over 4 KiB, more than 8 challenges or 16 parameters, or invalid syntax | [Authentication stage](Administration-Registries-Connection-Test#authentication-stage) |
| `The registry asked for credentials without naming an authentication method.` | Empty challenge | [Authentication stage](Administration-Registries-Connection-Test#authentication-stage) |
| `The registry asks for an authentication method this product does not support.` | Challenge is neither `Basic` nor `Bearer` | [Authentication stage](Administration-Registries-Connection-Test#authentication-stage) |
| `The user name cannot be sent with Basic authentication.` | User name contains a colon | [Authentication stage](Administration-Registries-Connection-Test#authentication-stage) |
| `The registry's challenge does not name a token service.` / `The token service address in the registry's challenge is not usable.` | Registry misconfigured | [Authentication stage](Administration-Registries-Connection-Test#authentication-stage) |
| `The registry's token service uses plain HTTP, so the credentials were not sent to it.` | Token service configured with an `http` realm | [Authentication stage](Administration-Registries-Connection-Test#authentication-stage) |
| `The token service is not used. This address is on this server or a link-local network. Set DOCKMIN_PERMITTED_INTERNAL_NETWORKS to allow it.` | The realm names an internal host that no permit covers | [Address policy](Reference-Security#address-policy) |
| `The token service name could not be resolved: <reason>` / `The token service name could not be resolved.` / `The token service name resolved, but to no usable address.` / `The token service could not be reached: <reason>` | DNS or network fault between this server and the token service | [Authentication stage](Administration-Registries-Connection-Test#authentication-stage) |
| `The token service's certificate …` / `The token service closed the connection without answering.` / `The connection to the token service was lost.` | The same faults as the registry's, on the token service | [Authentication stage](Administration-Registries-Connection-Test#authentication-stage) |
| `The token service rejected the credentials.` | Wrong user name or secret, expired token, missing scope | [Authentication stage](Administration-Registries-Connection-Test#authentication-stage) |
| `The registry rejected the credentials.` | Same, on a `Basic` registry | [Authentication stage](Administration-Registries-Connection-Test#authentication-stage) |
| `The token service answered HTTP <code> to the credentials.` / `The registry answered HTTP <code> to the credentials.` | Token service fault, or a redirect | [Authentication stage](Administration-Registries-Connection-Test#authentication-stage) |
| `The token service's reply held no usable token.` | Reply without `token` or `access_token`, over 8,192 characters, or with disallowed characters | [Authentication stage](Administration-Registries-Connection-Test#authentication-stage) |
| `The registry rejected the token the token service issued.` / `The registry answered HTTP <code> to the token.` | Token lacks access to the registry API | [Authentication stage](Administration-Registries-Connection-Test#authentication-stage) |

## Any stage

| Message | Usual cause | Fix |
|---|---|---|
| `The connection test could not be completed.` | Internal fault | [Stages](Administration-Registries-Connection-Test#stages) |
| `The stored secret cannot be read with the current encryption key. Enter it again.` | The test is refused | Enter the secret again |
| `<Subject> did not finish within N seconds.` The subject is `The credential exchange`, `The name lookup`, `The TLS handshake`, `The registry API request` or `The authentication check` | The stage exceeded its time limit | [Connection test](Administration-Registries-Connection-Test) |
| `The test reached its overall time limit of 30 seconds.` | An earlier stage used the time | [Connection test](Administration-Registries-Connection-Test) |

## See also

- [Troubleshooting images and registries](Troubleshooting-Images-and-Registries#registry-connection-test)
- [Connection test](Administration-Registries-Connection-Test)
- [Registries](Administration-Registries#connection-test)
- [Registry providers](Administration-Registries-Providers)
