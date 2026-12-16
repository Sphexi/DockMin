Messages shown when an automation or a template catalogue is saved, enabled, run, deleted or fetched, with the cause and what to do. Notification messages are on [Troubleshooting automation notifications](Troubleshooting-Automation-Notifications).

## Messages when saving a form

| Message | Cause | Fix |
|---|---|---|
| `Choose one of the listed automations.` | Step 1 received an unknown type | Choose a type from the list |
| `Choose one of the listed environments.` | The environment is not one the user can see | Choose a listed environment |
| `Use 1 to 64 printable characters.` | The name is empty, too long or has a non-printable character | [Fields](Operations-Automation#fields) |
| `You already have an automation with that name.` | The owner has an automation of that type with the same name, ignoring case | [Fields](Operations-Automation#fields) |
| `You can have at most 50 automations.` | The owner has 50 automations | [Limits](Reference-Limits-Automation-and-Jobs#automations) |
| `This automation does not support that schedule type.` | The schedule type is not allowed for the type | [Fields](Operations-Automation#fields) |
| `These parameters are not valid: <names>.` | A setting is unknown or out of range | [Fields](Operations-Automation#fields) |
| `Removing replaced images needs an automation that updates.` | `prune_replaced` is on and `action` is `report` | See [Removal of replaced images](Operations-Automation-Container-Updater-Holds-and-Cleanup#removal-of-replaced-images) |
| `Replaced images are not removed for a Swarm service target.` | `prune_replaced` is on for a Swarm service target | See [Removal of replaced images](Operations-Automation-Container-Updater-Holds-and-Cleanup#removal-of-replaced-images) |
| `Only an administrator's automation can remove images.` | The automation's owner is not an administrator, whoever saves | See [Removal of replaced images](Operations-Automation-Container-Updater-Holds-and-Cleanup#removal-of-replaced-images) |

## Target messages

| Message | Cause | Fix |
|---|---|---|
| `Use at most 4 KiB.` | The target is larger than 4 KiB | [Targets](Operations-Automation-Targets#targets) |
| `Name 1 to 20 targets.` | No name, or more than 20 | [Targets](Operations-Automation-Targets#targets) |
| `Name each stack once.` | Two stack names differ only in case | Name each stack once |
| `Use 1 to 8 label terms.` | No label term, or more than 8 | [Targets](Operations-Automation-Targets#targets) |
| `A label key is 1 to 128 printable characters without '='.` | A key is outside its limits | [Targets](Operations-Automation-Targets#targets) |
| `A label value is at most 256 printable characters.` | A value is over its limit | [Targets](Operations-Automation-Targets#targets) |
| `Each label key may appear once.` | A label key is repeated | [Targets](Operations-Automation-Targets#targets) |
| `This automation cannot target that.` | The type does not offer the chosen kind | [Targets](Operations-Automation-Targets#targets) |
| `Choose what the automation acts on.` | Nothing is chosen under `Acts on` | [Target field](Operations-Automation-Targets#target-field) |
| `Use a container name: letters, digits, underscores, periods and hyphens, up to 128 characters.` | A container name has a character the kind does not allow | Correct the name |
| `Use a stack name: letters, digits, underscores and hyphens, up to 63 characters.` | A stack name has a character the kind does not allow | Correct the name |
| `Use a service name: letters, digits, underscores and hyphens, up to 63 characters, starting and ending with a letter or digit.` | A service name has a character the kind does not allow | Correct the name |
| `Labels is only used when the automation acts on containers with labels. Clear it, or choose that target.` | `Labels` has a value but a name kind is chosen | Clear `Labels` or choose `Containers with labels` |
| `Target name is not used when the automation acts on containers with labels. Clear it, or choose a target that takes names.` | A name row has a value but a labels or environment kind is chosen | Clear the names or choose a name kind |
| `<name> is managed by the Compose project <project>. Choose the stack <project> as the target instead.` | A `container-updater` target names a container Compose manages | Choose the stack |
| `This automation works on Compose stacks.` | A health checker target names a Swarm stack | [Names](Operations-Automation-Targets#names) |
| `This environment is not a Swarm manager.` | A service, `Services with labels` or Swarm stack target in an environment that is not a Swarm manager | [Names](Operations-Automation-Targets#names) |
| `The environment is unreachable; the target could not be checked.` | The host did not answer when the target was checked | [Environments](Troubleshooting-Environments) |
| `This environment is not an active Swarm manager, or its swarm is locked.` | The host answered as a node that is not a usable manager | Use an active manager, or unlock the swarm |
| `That object storage target no longer exists.` | The chosen target was deleted | [Automations without an environment](Operations-Automation-Targets#automations-without-an-environment) |
| `No object storage target exists yet. Add one first, then create the automation.` | No target is defined | Add a target ([Object storage](Administration-Object-Storage)) |

## Catalogue form messages

| Message | Cause | Fix |
|---|---|---|
| `Enter a name.` | The catalogue name is empty | See [Catalogue fields](Administration-Template-Catalogues#catalogue-fields) |
| `The name is at most 64 characters.` | The name is longer than 64 characters | See [Catalogue fields](Administration-Template-Catalogues#catalogue-fields) |
| `The name may not contain control characters.` | The name has a control character | See [Catalogue fields](Administration-Template-Catalogues#catalogue-fields) |
| `A catalogue with this name already exists.` | Another catalogue has the name, ignoring case | See [Catalogue fields](Administration-Template-Catalogues#catalogue-fields) |
| `Choose a catalogue kind.` | No kind is chosen | See [Catalogue fields](Administration-Template-Catalogues#catalogue-fields) |
| `Enter an https address of at most 2,048 printable ASCII characters.` | The address is empty, longer than 2,048 characters or not printable ASCII | See [Catalogue fields](Administration-Template-Catalogues#catalogue-fields) |
| `Enter an https address.` | The address does not use `https` | See [Catalogue fields](Administration-Template-Catalogues#catalogue-fields) |
| `The address may not have a fragment.` | The address has a fragment | See [Catalogue fields](Administration-Template-Catalogues#catalogue-fields) |
| `Enter a valid https address.` | The address does not parse | See [Catalogue fields](Administration-Template-Catalogues#catalogue-fields) |
| `Enter an https address with a host name.` | The address has no host name | See [Catalogue fields](Administration-Template-Catalogues#catalogue-fields) |
| `The address may not carry a user name or password.` | The address has user information | See [Catalogue fields](Administration-Template-Catalogues#catalogue-fields) |
| `The address may not have a query string.` | The address has a query string and is not the linuxserver.io preset | See [Catalogue fields](Administration-Template-Catalogues#catalogue-fields) |
| `This address is on this server or a link-local network. Set DOCKMIN_PERMITTED_INTERNAL_NETWORKS to allow it.` | An internal address that no permit covers | Add a permit ([Address policy](Reference-Security#address-policy)) |
| `At most 20 catalogues can be added. Delete one first.` | 20 catalogues exist | Delete a catalogue |

## Messages when enabling, running, deleting or adding

| Message | Cause | Fix |
|---|---|---|
| `The automation changed since you reviewed it; review it again to enable it.` | A write to the automation after the page was opened | Open the page again and repeat |
| `The automation changed since you reviewed it; review it again to run it.` | The same, for run now | Open the page again and repeat |
| `The automation changed since you reviewed it; nothing was deleted.` | The automation was renamed after the page was opened | Open the page again and repeat |
| `Type the automation's name exactly as shown to confirm.` | The typed name differs | Type the name as shown |
| `This automation is running. Try again when the run ends.` | A delete while a run is in progress | Wait for the run to end |
| `It is already being deleted.` | Another deletion of the automation has not ended | Wait for it to end |
| `N activity entries are already detached from it. Delete it again to finish.` | Ends a message above when the deletion was refused after its events were detached | Delete it again |
| `Cannot run now.` | The automation is disabled, auto-disabled, switched off, running, or no run slot is free | Read the reason beside it; see [Run now](Operations-Automation#run-now) |
| `This container is not held by this automation.` | A release for a container that is not held | None needed |
| `The webhook changed since you reviewed it; nothing was changed.` | The token changed after the page was opened | Open the page again and repeat |
| `The webhook URL is already revoked.` | A revoke of a revoked URL | Rotate it to issue a new URL |
| `The automation changed since you reviewed it; review it again to add to it.` | A write to the automation after the add page was opened | Open the object's `Automation` tab again |
| `The name changed since you reviewed it; review it again to add it.` | The object was renamed after the page was opened | Open the object's `Automation` tab again |
| `You cannot create automations in this environment.` | No create access in the environment | [Access control](Usage-Access-Control) |
| `You do not have write access to everything this automation would act on.` | No write access to the object or its targets | [Access control](Usage-Access-Control) |
| `The catalogue is already enabled.` | `Enable and fetch` on an enabled catalogue | None needed |
| `Enable the catalogue first. A disabled catalogue is never contacted.` | `Refresh` on a disabled catalogue | Choose `Enable and fetch` |
| `Changed since it was reviewed; nothing was saved.` | The catalogue changed after the form was loaded, or while Disable, `Enable and fetch`, `Refresh` or a fetch ran | Open the catalogue page again and repeat |
| `Changed since it was reviewed; nothing was deleted.` | The catalogue name changed after the confirmation page loaded. The name is compared exactly, including case | Open the confirmation page again and repeat |

## Run now and dry run

A refused `Run now` renders `The job was not started`.

| Message | Cause | Fix |
|---|---|---|
| `This automation is not available.` | The subsystem has no implementation in this build | [States](Administration-Jobs#states) |
| `The subsystem is disabled.` | The subsystem is off | [Pause, resume and switches](Administration-Jobs#pause-resume-and-switches) |
| `The job was disabled after repeated failures. Enable it first.` | The job is disabled after failures | [Failures](Administration-Jobs-Runs#failures) |
| `The automation is disabled.` | The automation is switched off | [Enable](Operations-Automation#enable) |
| `The job is already running.`, `This job is already running.` | A run of the job is in progress | [Run now](Administration-Jobs#run-now) |
| `No run slot is free right now. Try again shortly.` | All run slots are taken | [Limits](Reference-Limits-Automation-and-Jobs#jobs) |
| `The automation's owner already has the most runs allowed at once.` | The owner already has 2 runs | [Limits](Reference-Limits-Automation-and-Jobs#jobs) |
| `This subsystem already has the most runs allowed at once.` | The subsystem's cap is reached; `webhook-receiver` allows 3 | [Limits](Reference-Limits-Automation-and-Jobs#jobs) |
| `The scheduler is not accepting runs right now.` | The scheduler is stopping or suspended | [Restore and the scheduler](Administration-Jobs-Runs#restore-and-the-scheduler) |
| `The job changed since you reviewed it; nothing was run.` | The job or its automation was written to after the confirmation page opened. A dry run is not bound | [Run now](Administration-Jobs#run-now) |
| `This job does not support a dry run.` | The subsystem does not support a dry run | [Dry run](Administration-Jobs#dry-run) |

## Catalogue fetch failures

A failed fetch stores a code on the catalogue and shows its text in a banner and in `The last fetch failed.` The text never quotes the remote server.

| Message | Cause | Fix |
|---|---|---|
| `The address, or a redirect it followed, is not an https address without user information.` | Code `not_https` | [Fetch](Administration-Template-Catalogues#fetch) |
| `The server redirected more than 3 times.` | Code `too_many_redirects` | [Fetch](Administration-Template-Catalogues#fetch) |
| `This address is on this server or a link-local network. Set DOCKMIN_PERMITTED_INTERNAL_NETWORKS to allow it.` | Code `address_refused`. The host resolves to an internal address | Add a permit ([Address policy](Reference-Security#address-policy)) |
| `The server did not answer within 20 seconds.` | Code `timeout` | [Fetch](Administration-Template-Catalogues#fetch) |
| `The server's certificate could not be verified.` | Code `tls`. Verification uses the operating system roots of the dockmin image; an image with none fails every fetch with this code | [Fetch](Administration-Template-Catalogues#fetch) |
| `The server could not be reached.` | Code `network` | [Fetch](Administration-Template-Catalogues#fetch) |
| `The server did not answer with a document.` | Code `status`. The server answered something other than `200`, or a redirect with no `Location` or one over 2,048 characters | [Fetch](Administration-Template-Catalogues#fetch) |
| `The document is larger than 8 MiB.` | Code `too_large` | [Fetch](Administration-Template-Catalogues#fetch) |
| `The server answered with an encoding that is not supported.` | Code `unsupported_encoding`. Only `identity` and `gzip` are read | [Fetch](Administration-Template-Catalogues#fetch) |
| `The document is not a catalogue of the chosen kind.` | Code `invalid_document`. A `NaN` or `Infinity` value, or a gzip body that does not decode, counts as invalid | [What is read](Administration-Template-Catalogues#what-is-read) |

## See also

- [Automation](Operations-Automation)
- [Webhooks](Operations-Webhooks)
- [Jobs](Administration-Jobs)
- [Template catalogues](Administration-Template-Catalogues)
- [Troubleshooting automation](Troubleshooting-Automation)
