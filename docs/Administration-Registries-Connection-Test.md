The connection test checks a saved registry credential set stage by stage. The steps to run it are on [Registries](Administration-Registries#connection-test).

## Rules

| Rule | Value |
|---|---|
| Runs from | The dockmin server. It does not test what a Docker host can reach |
| What is tested | The saved settings and the stored secret only. A secret is never sent to an address that was not saved |
| Request | One request to the registry's API version endpoint over HTTPS. No redirects are followed |
| Credentials go to | The registry address and, for a bearer challenge, an `https` token service. Never to a plain-HTTP address. Never without a verified certificate |
| Saving | Saving never runs a test and does not require one to pass. A failed test blocks nothing |
| Result | Shown on the page and not stored. The page reads `Not tested since saved.` until a test runs. An activity entry records the outcome |
| Overlapping tests | Tests of an identical connection that overlap share one run |
| Derived set | Performs a fresh token exchange. The token is discarded and not cached |
| Unreadable secret | The test is refused until the secret is entered again |

## Stages

A stage ends as `Passed`, `Failed`, `Skipped` or `Not run`. The first failure stops the test. Later stages are `Not run`.

| Stage | Runs |
|---|---|
| Token exchange | Amazon ECR only |
| DNS lookup | Always. `Skipped` when the host is an IP address |
| TCP connection | Always. Up to 3 resolved addresses are tried |
| TLS handshake | Always |
| Server certificate | Checked during the handshake. `Skipped` when verification is off: `The certificate was not checked: verification is turned off for this set.` |
| Registry API | Always |
| Authentication | Always. `Skipped` for an anonymous set |

- A handshake that completes with an untrusted certificate reports `Passed` for the TLS handshake and `Failed` for the server certificate.
- A stage that exceeds its time limit reports that it did not finish within the limit. A stage cut short by the whole-test limit of 30 seconds reports `The test reached its overall time limit of 30 seconds.` A stage that never ran reads `Not run.`
- Stage details can include the count of resolved addresses, the address and attempts, the TLS version, the certificate expiry date, the HTTP status, the method (`basic` or `bearer`) and the token service host.

Failures by stage: [Registry connection test](Troubleshooting-Images-and-Registries#registry-connection-test).

## Authentication stage

| Registry reply to the API version request | Behaviour |
|---|---|
| No challenge: the registry asks for no credentials | `Skipped`: `The registry did not ask for credentials.` |
| `Bearer` challenge | Credentials go to the token service named by `realm`, with its `service` and no `scope`. The token is then presented to the registry. `Bearer` is preferred when both are offered |
| `Basic` challenge | Credentials go to the registry |
| Another scheme, or none | `Failed` |
| Anonymous set | `Skipped`: `Anonymous access is decided per repository at pull time, so no credentials were tested.` |

The token service must be an `https` address. It may be on another host or port. A redirect from it is not followed and fails the stage.

## See also

- [Registries](Administration-Registries)
- [Providers](Administration-Registries-Providers)
- [Registry connection test troubleshooting](Troubleshooting-Images-and-Registries#registry-connection-test)
- [Address policy](Reference-Security#address-policy)
