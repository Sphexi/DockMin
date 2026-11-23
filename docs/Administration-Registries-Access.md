A registry credential set is offered for a pull on an environment only when it has an environment grant for that environment. A set with no environment grant is offered nowhere. Grants are managed by administrators on the set's page.

## Grant a set to an environment

1. Open the set's page and find the `Environments` section.
2. Under `Grant to an environment`, enter the exact `Environment name`.
3. Choose `Grant to environment`.

Result: the environment appears in the table and the page reads `Environment granted.`

## Grant a set to a user or team

1. Open the set's page and find the `Users and teams` section.
2. Under `Grant to a user or team`, choose `A user` or `A team` and enter the exact `Username or team name`.
3. Choose `Grant to user or team`.

Result: the name appears in the table and the page reads `Access granted.`

Administrators and disabled users cannot be named for a user grant. Administrators reach every environment and need no grant.

## Remove a grant

1. In the environment table or the users and teams table, choose `Remove <name>`.
2. Review the dialog and choose `Remove environment` or `Remove access`.

| Dialog | Text |
|---|---|
| Environment | `Remove this environment?` `The credential set will no longer be offered for pulls on this environment.` |
| User or team | `Remove this access?` `This removes the direct access to this credential set held by this user. Access held through another grant is not affected.` |

Result: the page reads `Environment removed.` or `Access removed.` Removing one grant leaves access held through another.

## Rules

| Grant | Meaning |
|---|---|
| Environment grant | The set may be used for a pull on that environment |
| User grant | The user may use the set |
| Team grant | Members of the team may use the set |

| Caller | Needs |
|---|---|
| Administrator | Environment grant on the set |
| Standard user | Sight of the environment, the environment grant on the set, and a user grant or a team grant on the set |
| Automation (no user) | Environment grant on the set |

- Environment grants apply to administrators too.
- Grants are added by exact environment name, username or team name.
- The page lists at most 500 environments, 500 users and 500 teams, with `Showing N of M` when cut.
- Offered sets are listed by name, at most 200 for one registry address. An offer carries the name, provider, address, whether authentication is on, whether certificates are verified and the secret kind. It carries no user name and no secret.
- A standard user who cannot see the environment is answered as if it did not exist.
- Grants are checked again each time a set's login is resolved, not only when the set is offered. A set that is missing, not granted to the environment, or not granted to the user is refused as not available. A set at another address than the image's is refused as being for a different registry.
- Removing an environment grant changes no image binding. A bound set that is no longer granted to the environment is refused with `credential_unavailable`. Only a deleted set or a changed address (`credential_missing`) falls back to anonymous access ([Deleted or re-addressed sets](Usage-Images-Credential-Bindings#deleted-or-re-addressed-sets)).
- Deleting an environment, a user or a team removes its grants on registry sets.
- A set is offered for a pull, a push, a container create or a recreate only when its address equals the registry address of the image reference.
- The image's binding decides which offered set a pull uses ([Which set a pull uses](Usage-Images-Credential-Bindings#which-set-a-pull-uses)). Container create and recreate follow the same rules ([Create](Usage-Containers-Create)).

Messages: [Credential bindings](Troubleshooting-Images-and-Registries#credential-bindings).

## The credential picker

A pull form offers `Anonymous (no credentials)` or one credential set, under the legend `Credential set`. The value chosen decides the pull. Nothing is tried automatically. When the pull fails, the failure is reported with the registry's reason, no other set is used, and the user chooses again.

| Item | Value |
|---|---|
| Options | `Anonymous (no credentials)`, then every set offered for the reference's registry address, by name, at most 200. Each shows its provider, its address, `no authentication` when it has none, and `Default for this registry.` |
| Left out | An entry that [reads as anonymous](Administration-Registries#anonymous-entries), unless the reference is bound to it |
| No set offered | `Anonymous (no credentials)` as text with `No credential set is available for this registry.`, and no control |
| Submitted value | `Anonymous` or a set. A set that is not offered to the user for the reference is refused |
| Binding | A pull with a set binds the reference to it ([Credential bindings](Usage-Images-Credential-Bindings)). A pull with `Anonymous` binds nothing. An administrator choosing a set other than the current binding rebinds it, and choosing `Anonymous` removes the binding |
| Standard user, reference already bound | The option is fixed to the binding and its name is shown. The form says `Only an administrator can change which credential set this image uses.` |

| Binding of the reference | Preselected |
|---|---|
| Bound to a set the user may use | That set |
| Bound to a set the user may not use | Nothing. A standard user sees `This image is bound to a credential set you cannot use.` and no control |
| None or `credential_missing`, and a set is the [default for the address](Administration-Registries#default-for-an-address) | That set |
| None or `credential_missing`, and no default | `Anonymous` |

| Page | Where the picker appears |
|---|---|
| Image pull | After `Continue` ([Pull](Usage-Images#pull)) |
| Container create | The Image section, once an image is named, and the review when the image will be pulled ([Create](Usage-Containers-Create)) |
| Compose stack create, edit, adopt, redeploy | One picker for each image the check reports it will pull. On the redeploy confirmation, one for each image the stored file names outright ([Stacks](Usage-Stacks)) |
| Swarm stack create, edit, adopt, redeploy | One picker for each image of the file ([Swarm stacks](Usage-Stacks-Swarm)) |
| Swarm service create and edit | The Image section of the form and the review of an edit that changes the image ([Swarm services](Usage-Swarm-Services)) |

- Push, the recreate confirmation, the JSON routes and automation do not use the picker. Push and recreate preselect as set out in [Which set a pull uses](Usage-Images-Credential-Bindings#which-set-a-pull-uses). The JSON routes and automation follow the same rules without a form.
- At most 50 pickers are shown on one stack page.

## See also

- [Registries](Administration-Registries)
- [Providers](Administration-Registries-Providers)
- [Image credential bindings](Usage-Images-Credential-Bindings)
- [Images](Usage-Images)
- [Access control](Usage-Access-Control)
