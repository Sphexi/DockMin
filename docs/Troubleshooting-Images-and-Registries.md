Messages shown by image references, the image list, pulls, pushes, update checks, registry credential sets and image bindings, with their causes and fixes. Messages from the Docker Engine and the registry are never shown.

## Image references

| Message | Cause | Fix |
|---|---|---|
| `Image is required.` | The reference is blank | [Image references](Usage-Images#image-references) |
| `Image is not a valid image reference.` | The reference is too long, not ASCII, contains whitespace or control characters, or is otherwise malformed | [Image references](Usage-Images#image-references) |
| `Image digest must be sha256: followed by 64 hexadecimal digits.` | The digest is not `sha256:` and 64 hexadecimal digits | [Image references](Usage-Images#image-references) |
| `Image tag may use letters, digits, underscores, periods and hyphens.` | The tag is invalid | [Image references](Usage-Images#image-references) |
| `Image name must be between 1 and 255 characters.` | The name is empty or over 255 characters | [Image references](Usage-Images#image-references) |
| `Image registry host is not valid.` | The host is invalid | [Address rules](Administration-Registries#address-rules) |
| `Image name must use lower-case letters, digits, periods and hyphens.` | A path component is invalid | [Image references](Usage-Images#image-references) |
| `Push a tag, not a digest.` | A push names a digest | As the message says ([Push](Usage-Images#push)) |
| `That reference is not on this image.` | A push names a tag the image does not carry | [Push](Usage-Images#push) |
| `A tag is needed; a digest cannot be assigned.` | The target of a tag names a digest | [Tag](Usage-Images#tag) |

## Image list and image page

| Message | Cause | Fix |
|---|---|---|
| `This host reports more image data than can be listed here (limit 16 MiB).` | The host's image list exceeds 16 MiB. No partial list is shown | [Limits](Reference-Limits-Images-and-Registries#image-references-and-lists) |
| `This image's configuration is too large to show.` | The image's configuration exceeds 4 MiB, or its history exceeds 1 MiB | [Limits](Reference-Limits-Images-and-Registries#image-references-and-lists) |
| `Only the first entries are shown.` | The image has more than 500 labels, variables or exposed ports | [Image page](Usage-Images#image-page) |
| The list or the image page is replaced by an error | The Docker host cannot be reached or refuses the read | [Troubleshooting environments](Troubleshooting-Environments) |

## Pull and push

### Start

| Message | Cause | Fix |
|---|---|---|
| `Choose which credential set to pull with.` | Several sets fit the registry and none was chosen | Choose a set in the picker ([Which set a pull uses](Usage-Images-Credential-Bindings#which-set-a-pull-uses)) |
| `Too many credential sets fit this registry to choose between.` | More than 200 sets fit the registry | [Which set a pull uses](Usage-Images-Credential-Bindings#which-set-a-pull-uses) |
| `Only an administrator can change which credential set this image uses.` | A standard user chose a set that differs from the binding | An administrator makes the change ([Credential bindings](Usage-Images-Credential-Bindings)) |
| `This image is bound to a credential set you cannot use.` followed by `Only an administrator can change which credential set this image uses.` | A standard user holds no grant on the set the image is bound to | An administrator pulls the image, or grants the set ([Registry access](Administration-Registries-Access#rules)) |
| `That registry credential set is not available here.` | The chosen set is not offered for this environment and user | [Registry access](Administration-Registries-Access#rules) |
| `That credential set is for a different registry.` | The chosen set's address differs from the reference's registry address | [Registry access](Administration-Registries-Access#rules) |
| `You have 2 transfers running. Wait for one to finish.` | The user has 2 running pulls, pushes or creates that pull | As the message says |
| `This server is running as many transfers as it allows. Try again shortly.` | 8 transfers run in the process; standard users fill at most 7 | As the message says |
| `Too many live views are open` | The progress streams are in use | [Limits](Reference-Limits-Images-and-Registries#image-references-and-lists) |
| `This image has no tag to push.` | The image carries no tag | An administrator adds one with `Tag image` ([Tag](Usage-Images#tag)) |
| `This image changed since you reviewed it; nothing was changed.` | A tag moved to another image before the push, tag or untag ran, or the references or the number of containers changed after the confirmation | [Push](Usage-Images#push), [Tag](Usage-Images#tag), [Untag](Usage-Images#untag) |
| The form is headed `The image was not pulled` or `The image was not pushed` | The start was refused | Match the message on the form |

### Outcome

| Message | Cause | Fix |
|---|---|---|
| `The registry has no such image, or refused access to it.` (pull); `The registry refused the push, or the repository does not exist.` (push) | Reason `not_found_or_denied` | [Credential bindings](Usage-Images-Credential-Bindings) |
| `The image could not be pulled.`; `The image could not be pushed.` | Reason `pull_failed` or `push_failed` | [Registry connection test](#registry-connection-test) |
| The host message, or after a cancel `The transfer was cancelled. What it left on the host is not known.` | Reason `outcome_unknown`, or the job reached its 3600-second limit | `Check the image list before trying again. Layers or the tag may have changed on the host.` ([Image list](Usage-Images#image-list)) |
| Host messages | Reasons `unreachable`, `unsupported`, `credentials` and `engine` | [Troubleshooting environments](Troubleshooting-Environments) |
| `You no longer have permission for this action.` | Reason `forbidden` | [Access control](Usage-Access-Control) |
| `The image or environment was not found.` | Reason `not_found` | [Image list](Usage-Images#image-list) |
| `The image no longer exists.` | Reason `image_gone` | [Image list](Usage-Images#image-list) |
| `The image is used by one or more containers.` | Reason `image_in_use` | [Remove an image](Usage-Images-Remove-and-Prune#remove-an-image) |
| `Other images are built on this one. Remove them first.` | Reason `image_has_dependents` | As the message says |
| `This object's configuration is too large to read.` | Reason `too_large` | [Limits](Reference-Limits-Images-and-Registries#image-references-and-lists) |
| `The transfer failed.` | An unexpected error | [Pull and push jobs](Usage-Images#pull-and-push-jobs) |
| `{Who} started a {action} on this image {N} seconds ago and it has not finished. Wait for it to complete, then try again.` | Another action holds the image. `{Who}` is `You`, `Another user` or, for administrators, the holder's name | As the message says |
| `Live updates stopped. Use Refresh to see the current state.` | The progress stream was refused or lost | As the message says |

The reasons `credential_missing`, `credential_unavailable`, `credential_choice_required` and `credential_mismatch` show the messages of [Start](#start).

## Update checks

| Message | Cause | Fix |
|---|---|---|
| `Check between 1 and 25 references at once.` | The request names no reference or more than 25 | As the message says |
| `You have update checks running. Wait for them to finish.` | The user has 2 update-check requests running | As the message says |
| `The registry is on a private network. Add a registry entry for its address, with authentication off if it needs none.` | Reason `private_address` | [Credential bindings](#credential-bindings) |
| `The registry or its token service is on this server or a link-local network. Set DOCKMIN_PERMITTED_INTERNAL_NETWORKS to allow it.` | Reason `address_refused` | [Address policy](Reference-Security#address-policy) |
| `Checked anonymously; the bound set was deleted.` | The reference's binding is `credential_missing` | [Deleted or re-addressed sets](Usage-Images-Credential-Bindings#deleted-or-re-addressed-sets) |
| An update check reports `rate_limited` | The registry answered with a rate limit. The check is not retried | [Entries a new instance starts with](Administration-Registries#entries-a-new-instance-starts-with) |
| `Unknown` with another reason | The check could not decide | [Results](Usage-Images-Update-Checks#results) |
| `The registry's name could not be resolved from this server.` | Name lookup failed (`dns`); shown as the failed-request reason of a bulk binding check | [Results](Usage-Images-Update-Checks#results) |
| `This server could not connect to the registry.` | TCP connection failed (`tcp`); shown as the failed-request reason of a bulk binding check | [Results](Usage-Images-Update-Checks#results) |
| `The TLS handshake with the registry failed.` | TLS handshake failed (`tls`); shown as the failed-request reason of a bulk binding check | [Results](Usage-Images-Update-Checks#results) |
| `The registry's certificate could not be verified.` | Certificate check failed (`certificate`); shown as the failed-request reason of a bulk binding check | [Results](Usage-Images-Update-Checks#results) |
| `The registry refused access, or asks for an authentication method this product does not support.` | `authentication`; shown as the failed-request reason of a bulk binding check | [Results](Usage-Images-Update-Checks#results) |
| `The registry has no such tag.` | `not_found`; shown as the failed-request reason of a bulk binding check | [Results](Usage-Images-Update-Checks#results) |
| `The registry is limiting how often it answers.` | `rate_limited`; shown as the failed-request reason of a bulk binding check | [Results](Usage-Images-Update-Checks#results) |
| `The registry did not report a digest for this tag.` | `no_digest`; shown as the failed-request reason of a bulk binding check | [Results](Usage-Images-Update-Checks#results) |
| `The registry's reply was not a valid registry response.` | `protocol`; shown as the failed-request reason of a bulk binding check | [Results](Usage-Images-Update-Checks#results) |
| `The registry did not answer in time.` | `timeout`; shown as the failed-request reason of a bulk binding check | [Results](Usage-Images-Update-Checks#results) |
| `The registry or its token service is on a private network. Add a registry entry for its address, with authentication off if it needs none, to check it.` | `private_address`, as shown for a bulk binding check; shown as the failed-request reason of a bulk binding check | [Results](Usage-Images-Update-Checks#results) |

## Registry connection test

The messages of each stage of the connection test are on [Registry connection test messages](Troubleshooting-Images-and-Registries-Connection-Test). The test is described under [Connection test](Administration-Registries-Connection-Test).

| Message | Cause | Fix |
|---|---|---|
| `The connection test could not be completed.` | Internal fault | [Connection test](Administration-Registries-Connection-Test#stages) |

## Amazon ECR

A failed token exchange is not repeated for 60 seconds. Requests inside that window fail at once with the earlier failure. A cached token that is still valid is used when a refresh fails. With no valid cached token the set cannot be used: `A registry token could not be obtained for that credential set.`, or one of the messages below. A success clears the failure. The window is held in memory and is lost at a restart.

| Message | Cause | Fix |
|---|---|---|
| `AWS could not be reached. Check this server's outbound access to the ECR endpoint for the region.` | No outbound path to the endpoint, TLS failure, timeout, throttling, an AWS server error, or no root certificates in the image. A warning `registry_system_trust_missing` is logged at start when there are none | As the message says |
| `AWS rejected the access key. Check the access key ID and the secret access key.` | Wrong or deleted key, wrong secret, expired key | As the message says |
| `The access key is valid but is not allowed to request an ECR authorisation token. Grant it ecr:GetAuthorizationToken.` | Missing IAM permission | As the message says |
| `AWS rejected the request because this server's clock differs from AWS's by more than five minutes. Correct the clock on this server.` | Clock skew on the dockmin server | As the message says |
| `AWS answered, but not in the form a token exchange returns.` | A proxy or other service answering at the endpoint; content encoding other than `identity`; a reply with no usable token, or a token already expired | [Amazon ECR tokens](Administration-Registries-Providers#amazon-ecr-tokens) |
| `AWS answered with far more data than a token exchange returns.` | The reply is over 64 KiB | [Amazon ECR tokens](Administration-Registries-Providers#amazon-ecr-tokens) |
| `This address is on this server or a link-local network. Set DOCKMIN_PERMITTED_INTERNAL_NETWORKS to allow it.` | The ECR endpoint resolves only to internal addresses that no permit covers | [Address policy](Reference-Security#address-policy) |
| `The credential exchange returned a token that cannot be used.` | The token expired on arrival or is not in `user:password` form | [Amazon ECR tokens](Administration-Registries-Providers#amazon-ecr-tokens) |
| `An ECR address looks like 123456789012.dkr.ecr.eu-west-2.amazonaws.com.` | The address is not 12 digits, `.dkr.ecr.`, a region and `.amazonaws.com` | Enter the address in that form |
| `The region in the ECR address must match the region setting.` | The region in the address differs from `AWS region` | [Amazon ECR](Administration-Registries-Providers#amazon-ecr) |
| `An access key ID looks like AKIAIOSFODNN7EXAMPLE. Temporary keys are not supported.` | The user name is not a long-lived key ID | [Amazon ECR](Administration-Registries-Providers#amazon-ecr) |

## Credential bindings

| Message | Cause | Fix |
|---|---|---|
| An image reference shows `Bound set deleted` or `Registry address changed`, with `was {set name}; updates use anonymous access`. The binding filter `credential_missing` lists it | The credential set the image was bound to was deleted, or its registry address was edited | None needed for a public image: checks and updates are anonymous. For a private image, pull it again and choose a set, or use `Repair` ([Deleted or re-addressed sets](Usage-Images-Credential-Bindings#deleted-or-re-addressed-sets)) |
| The update check reports `Unknown` with reason `authentication_required` | The registry refused the anonymous check: the image is private, or the registry requires a login for it | An administrator binds the image to a credential set by pulling it with the set chosen ([Results](Usage-Images-Update-Checks#results)) |
| A `container-updater` run is `partial` or `failure` with reason `authentication_required` and the automation notifies | The same, for an image the automation checks | The same. In update mode the first run refuses the image and later runs hold it, without a failure, until the image is bound or the reason changes. Report mode fails the object on every run ([Refusals and holds](Operations-Automation-Container-Updater-Holds-and-Cleanup#refusals-and-holds)) |
| The update check reports `Unknown` with reason `private_address` | The image's registry, or its token service, is on a private network and no registry entry is granted to the environment at the registry address | An administrator adds a registry entry for the address, with authentication off if it needs none, and grants it to the environment ([Anonymous entries](Administration-Registries#anonymous-entries)) |
| A `container-updater` run is `partial` or `failure` with reason `private_address` | The same, for an image the automation checks. In update mode the first run refuses the image and later runs hold it until an entry is granted or the reason changes | The same ([Refusals and holds](Operations-Automation-Container-Updater-Holds-and-Cleanup#refusals-and-holds)) |

### Registry access grants

| Message | Cause | Fix |
|---|---|---|
| `Enter an environment name.` | The field is empty | [Registry access](Administration-Registries-Access#grant-a-set-to-an-environment) |
| `No environment has that name.` | No environment has that name | [Registry access](Administration-Registries-Access#grant-a-set-to-an-environment) |
| `That environment already has this credential set.` | The grant exists | [Registry access](Administration-Registries-Access#grant-a-set-to-an-environment) |
| `Choose whether the grant is for a user or a team.` | Neither `A user` nor `A team` is chosen | [Registry access](Administration-Registries-Access#grant-a-set-to-a-user-or-team) |
| `Enter a username.` or `Enter a team name.` | The field is empty | [Registry access](Administration-Registries-Access#grant-a-set-to-a-user-or-team) |
| `No user has that username.` or `No team has that name.` | No match | [Registry access](Administration-Registries-Access#grant-a-set-to-a-user-or-team) |
| `That user is disabled.` | The user is disabled | [Registry access](Administration-Registries-Access#grant-a-set-to-a-user-or-team) |
| `Administrators reach every environment and need no grant.` | The user is an administrator | [Registry access](Administration-Registries-Access#grant-a-set-to-a-user-or-team) |
| `That grant already exists.` | The grant exists | [Registry access](Administration-Registries-Access#grant-a-set-to-a-user-or-team) |

### Deleting a credential set

| Message | Cause | Fix |
|---|---|---|
| `Changed since it was reviewed; nothing was deleted.` | The name or the number of bound images changed since the confirmation | [Deleting](Administration-Registries#deleting) |
| `The confirmation was incomplete. Review it again.` | The confirmation lacked its values | Review the confirmation again |

## Rebind without a pull

| Message | Cause | Fix |
|---|---|---|
| `A reference pinned by digest is rebound by pulling it.` | The reference names a digest | Pull the image ([Pull](Usage-Images#pull)) |
| `Pull the image to bind it.` | The reference is not bound | Pull the image ([Pull](Usage-Images#pull)) |
| `Choose one of the listed credential sets.` | No set was chosen | As the message says ([Rebind without a pull](Usage-Images-Credential-Bindings-Bulk#rebind-without-a-pull)) |
| The product message of the failed check, beside the credential picker | The registry refuses the choice, or cannot be reached. The binding is unchanged | [Registry connection test](#registry-connection-test) |
| The messages on [Registry access](Administration-Registries-Access#rules), on the page | The set is not available to the environment, or is for another registry | [Registry access](Administration-Registries-Access#rules) |
| `The binding changed since you reviewed it. Review it again.` with a `Review again` link | The binding changed after the page was shown | As the message says ([Rebind without a pull](Usage-Images-Credential-Bindings-Bulk#rebind-without-a-pull)) |

## Bind unbound images

| Message | Cause | Fix |
|---|---|---|
| `The environment is not reachable`, `Test the connection, then start the review again.` | The stored status of the environment is not `reachable` | As the message says |
| `Too many jobs are running` | 2 jobs run for the user or 8 in the process | [Pull and push jobs](Usage-Images#pull-and-push-jobs) |
| `The review was cancelled. Nothing was written.` | The review was cancelled | [Bind unbound images](Usage-Images-Credential-Bindings-Bulk#bind-unbound-images) |
| `The review failed.` | An unexpected failure | [Bind unbound images](Usage-Images-Credential-Bindings-Bulk#bind-unbound-images) |
| `The review has expired` | The held review is older than 30 minutes | [Bind unbound images](Usage-Images-Credential-Bindings-Bulk#bind-unbound-images) |
| `Already being applied` | An apply of the review is running | As the message says |
| `Confirm at least one registry.` | No registry was confirmed | As the message says |
| `That registry is not in the review.` | The address is not in the review | [Bind unbound images](Usage-Images-Credential-Bindings-Bulk#bind-unbound-images) |
| `The confirmed plan is not the one the review offered. Reload the review.` | The plan differs from the one offered | As the message says |
| `That credential set is not one the review offered for the image.` | The choice is for another set, for an image with no picker, or for a reference the review does not hold | [Bind unbound images](Usage-Images-Credential-Bindings-Bulk#bind-unbound-images) |
| `A credential set choice is malformed.` or `An image was chosen twice.` | The choice is malformed or repeated | [Bind unbound images](Usage-Images-Credential-Bindings-Bulk#bind-unbound-images) |
| `Changed since the review; nothing was bound at this address. Start a new review to see the current images.` | A registry's images, bindings or granted sets changed after the review | As the message says |
| `It was bound in the meantime.` | The reference gained a binding before it was written | None. The image leaves the review |
| `No credential set was chosen; it stays in the review.` | A picker image had no set chosen | Choose a set and apply again |
| `Some containers or services could not be read, so an image in use may be missing.` | A container or service could not be read, or more than 100 containers were created by image id | [Bind unbound images](Usage-Images-Credential-Bindings-Bulk#bind-unbound-images) |

## Orphaned bindings

| Message | Cause | Fix |
|---|---|---|
| `Some containers could not be checked, so no binding was removed.` | A container could not be read, or more than 100 were created by image id | [Orphaned bindings](Usage-Images-Credential-Bindings#orphaned-bindings) |

## Subpages

| Page | Content |
|---|---|
| [Registry form messages](Troubleshooting-Images-and-Registries-Registry-Fields) | Name, authentication and secret, provider settings, registry address, TLS certificate bundle |
| [Registry connection test messages](Troubleshooting-Images-and-Registries-Connection-Test) | Messages of each stage of the connection test |

## See also

- [Images](Usage-Images)
- [Credential bindings](Usage-Images-Credential-Bindings)
- [Update checks](Usage-Images-Update-Checks)
- [Registries](Administration-Registries)
- [Registry access](Administration-Registries-Access)
- [Troubleshooting environments](Troubleshooting-Environments)
- [Troubleshooting](Troubleshooting#images-and-registries)
