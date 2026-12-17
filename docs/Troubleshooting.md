Find the page for a symptom. Each page lists the message, its cause and the fix.

Messages from the Docker Engine are shown to administrators only, under `Docker said`.

## Pages

| Message | Cause | Fix |
|---|---|---|
| `This page is out of date` | The page was opened before the last sign-in in this browser | Reload the page and try again |
| `This address is not accepted` | The address in the browser is neither the `Host` dockmin receives nor a trusted origin | Preserve the public host at the reverse proxy or list the public origin in `DOCKMIN_TRUSTED_ORIGINS` ([Reverse proxy](Getting-Started-Installation-Reverse-Proxy)) |
| `Not updated.` beside part of a page | The last refresh of that part failed; the reason follows | `Trying again.`: none, the line goes when a refresh succeeds. `Refreshing has stopped.`: reload the page; the object is gone or no longer visible to you |

## Startup

| Symptom | Page |
|---|---|
| Container restarts or exits repeatedly | [Container exits or restarts](Troubleshooting-Startup#container-exits-or-restarts) |
| Log line `startup_check_failed` | [Self-check failures](Troubleshooting-Startup#self-check-failures) |
| Database schema or database open check fails at start | [Database](Troubleshooting-Startup#database) |
| Data directory check fails at start | [Data directory](Troubleshooting-Startup#data-directory) |
| Configured Docker Compose binary is refused at start | [Compose CLI](Troubleshooting-Startup#compose-cli) |
| Buildx binary not found or not trusted | [Buildx](Troubleshooting-Startup#buildx) |
| Certificate and key settings refused at start | [TLS material](Troubleshooting-Startup#tls-material) |
| JWT identity settings refused at start | [JWT settings](Troubleshooting-Startup#jwt-settings) |
| Browser warns about the certificate on the first visit | [Certificate warning](Troubleshooting-Startup#certificate-warning) |
| A reverse proxy or health check receives `308` | [Proxy receives a redirect](Troubleshooting-Startup#proxy-receives-a-redirect) |
| The Instance page cannot identify dockmin's own container | [Container not identified](Troubleshooting-Startup#container-not-identified) |
| Restart is refused or did not happen | [Restart did not happen](Troubleshooting-Startup#restart-did-not-happen) |
| Compose binary missing or below the required version | [Compose requirement](Troubleshooting-Stacks-Compose-CLI#compose-requirement) |

## Environments

| Symptom | Page |
|---|---|
| Local socket test fails: path, permission or Docker Engine reply | [Local socket](Troubleshooting-Environments#local-socket) |
| Remote host test fails: name, connection or reply | [Remote host over TLS](Troubleshooting-Environments#remote-host-over-tls) |
| Test fails at the TLS handshake stage | [TLS handshake stage](Troubleshooting-Environments#tls-handshake-stage) |
| Test fails at the server certificate stage | [Server certificate stage](Troubleshooting-Environments#server-certificate-stage) |
| Test fails at the Docker Engine stage, including an unsupported API version | [Docker Engine stage](Troubleshooting-Environments#docker-engine-stage) |
| The Instance page lists environments that could not be read | [Environments that could not be read](Troubleshooting-Environments#environments-that-could-not-be-read) |
| Snapshot or refresh does not complete | [Snapshot and refresh messages](Troubleshooting-Environments#snapshot-and-refresh-messages) |
| Connection form field refused | [Connection field refusals](Troubleshooting-Environments#connection-field-refusals) |
| TLS material refused or warned about | [TLS material refusals and warnings](Troubleshooting-Environments#tls-material-refusals-and-warnings) |
| Access, group, tag or environment deletion refused | [Access, group, tag and deletion refusals](Troubleshooting-Environments#access-group-tag-and-deletion-refusals) |
| Adopt everything review or apply refused | [Adopt everything messages](Troubleshooting-Environments#adopt-everything-messages) |

## Containers

| Symptom | Page |
|---|---|
| Start, stop, restart, remove or another lifecycle action fails | [Lifecycle action failures](Troubleshooting-Containers#lifecycle-action-failures) |
| Action refused because of the container's state | [State messages](Troubleshooting-Containers#state-messages) |
| Batch action reports skipped or failed containers | [Batch results](Troubleshooting-Containers#batch-results) |
| Container list unavailable | [Container list unavailable](Troubleshooting-Containers#container-list-unavailable) |
| Create or recreate refused or failed | [Create and recreate failures](Troubleshooting-Containers#create-and-recreate-failures) |
| Container has only a loopback interface or lost its network | [Network problems](Troubleshooting-Containers#network-problems) |
| Terminal or attach cannot be opened | [Terminal and attach](Troubleshooting-Containers#terminal-and-attach) |
| Terminal form refused | [Terminal form errors](Troubleshooting-Containers#terminal-form-errors) |
| Attach refused | [Attach refusals](Troubleshooting-Containers#attach-refusals) |
| Terminal session ended | [Terminal session endings](Troubleshooting-Containers#terminal-session-endings) |
| Stats or logs not shown | [Stats and logs](Troubleshooting-Containers#stats-and-logs) |
| Image pull before create fails | [Pull](Troubleshooting-Containers-Create-and-Recreate#pull) |
| Create form or create job refused | [Create results](Troubleshooting-Containers-Create-and-Recreate#create-results) |
| Recreate blocked | [Recreate blockers](Troubleshooting-Containers-Create-and-Recreate#recreate-blockers) |
| Recreate failed and rolled back | [Recreate failures and rollback](Troubleshooting-Containers-Create-and-Recreate#recreate-failures-and-rollback) |
| Containers that share a recreated container's network | [Joiners of a recreated container](Troubleshooting-Containers-Create-and-Recreate#joiners-of-a-recreated-container) |
| Network list or create fails | [Network list and create](Troubleshooting-Containers-Networks#network-list-and-create) |
| Attach or detach a network fails | [Attach and detach](Troubleshooting-Containers-Networks#attach-and-detach) |
| Network cannot be removed, or prune refused | [Remove, busy and prune](Troubleshooting-Containers-Networks#remove-busy-and-prune) |
| Volume list or create fails | [Volume list and create](Troubleshooting-Containers-Volumes#volume-list-and-create) |
| Volume cannot be removed | [Remove](Troubleshooting-Containers-Volumes#remove) |
| Bulk volume removal or prune refused | [Bulk removal and prune](Troubleshooting-Containers-Volumes#bulk-removal-and-prune) |
| Volume owner assignment refused | [Assign owners](Troubleshooting-Containers-Volumes#assign-owners) |

## Images and registries

| Symptom | Page |
|---|---|
| Image reference refused | [Image references](Troubleshooting-Images-and-Registries#image-references) |
| Image list or image page not shown | [Image list and image page](Troubleshooting-Images-and-Registries#image-list-and-image-page) |
| Pull or push fails | [Pull and push](Troubleshooting-Images-and-Registries#pull-and-push) |
| Update check refused or not run | [Update checks](Troubleshooting-Images-and-Registries#update-checks) |
| Registry connection test fails | [Registry connection test](Troubleshooting-Images-and-Registries#registry-connection-test) |
| Test fails at token exchange | [Token exchange](Troubleshooting-Images-and-Registries-Connection-Test#token-exchange) |
| Test fails at name lookup | [Name lookup](Troubleshooting-Images-and-Registries-Connection-Test#name-lookup) |
| Test fails at the TCP connection | [TCP connection](Troubleshooting-Images-and-Registries-Connection-Test#tcp-connection) |
| Test fails at the TLS handshake | [TLS handshake](Troubleshooting-Images-and-Registries-Connection-Test#tls-handshake) |
| Test fails at the server certificate | [Server certificate](Troubleshooting-Images-and-Registries-Connection-Test#server-certificate) |
| Test fails at the registry API | [Registry API](Troubleshooting-Images-and-Registries-Connection-Test#registry-api) |
| Test fails at authentication | [Authentication](Troubleshooting-Images-and-Registries-Connection-Test#authentication) |
| Test reports that it could not be completed | [Any stage](Troubleshooting-Images-and-Registries-Connection-Test#any-stage) |
| Amazon ECR credentials or token refresh fail | [Amazon ECR](Troubleshooting-Images-and-Registries#amazon-ecr) |
| Registry form: name, authentication or secret refused | [Name, authentication and secret](Troubleshooting-Images-and-Registries-Registry-Fields#name-authentication-and-secret) |
| Registry form: provider setting refused | [Provider settings](Troubleshooting-Images-and-Registries-Registry-Fields#provider-settings) |
| Registry form: address refused | [Registry address](Troubleshooting-Images-and-Registries-Registry-Fields#registry-address) |
| Registry form: TLS certificate bundle refused | [TLS certificate bundle](Troubleshooting-Images-and-Registries-Registry-Fields#tls-certificate-bundle) |
| Image shows `Bound set deleted` or `Registry address changed` | [Credential bindings](Troubleshooting-Images-and-Registries#credential-bindings) |
| Rebind without a pull refused | [Rebind without a pull](Troubleshooting-Images-and-Registries#rebind-without-a-pull) |
| Bind unbound images review refused | [Bind unbound images](Troubleshooting-Images-and-Registries#bind-unbound-images) |
| Orphaned bindings not removed | [Orphaned bindings](Troubleshooting-Images-and-Registries#orphaned-bindings) |

## Stacks

| Symptom | Page |
|---|---|
| Compose binary, version or process limit | [Compose requirement](Troubleshooting-Stacks-Compose-CLI#compose-requirement) |
| Arguments and time limits of a Compose command | [Compose invocation](Troubleshooting-Stacks-Compose-CLI#compose-invocation) |
| Where a stack's files are kept on the server | [Files on the server](Troubleshooting-Stacks-Compose-CLI#files-on-the-server) |
| Deploy, redeploy, save, start, stop or restart refused | [Deploy errors](Troubleshooting-Stacks-Deploy#deploy-errors) |
| Stack logs or reads fail, or too many live views | [Logs and reads](Troubleshooting-Stacks-Deploy#logs-and-reads) |
| Compose operation fails | [Compose operation failures](Troubleshooting-Stacks-Deploy#compose-operation-failures) |
| Stack remove or dismiss refused | [Remove and dismiss](Troubleshooting-Stacks-Deploy#remove-and-dismiss) |
| Stack name or create form refused | [Names and the create form](Troubleshooting-Stacks-Compose-File#names-and-the-create-form) |
| Compose file check fails | [File checks](Troubleshooting-Stacks-Compose-File#file-checks) |
| Compose file construct refused | [Refused constructs and product limits](Troubleshooting-Stacks-Compose-File#refused-constructs-and-product-limits) |
| Objects named in the file already exist | [Objects that already exist](Troubleshooting-Stacks-Compose-File#objects-that-already-exist) |
| Container name or port already in use | [Name and port collisions](Troubleshooting-Stacks-Compose-File#name-and-port-collisions) |
| Stack variable or secret refused, or a stored secret cannot be read | [Variables and secrets](Troubleshooting-Stacks-Variables-and-Files#variables-and-secrets) |
| Companion file missing or refused | [Companion files](Troubleshooting-Stacks-Variables-and-Files#companion-files) |
| Image credential choice required or unavailable | [Images and credentials](Troubleshooting-Stacks-Variables-and-Files#images-and-credentials) |
| Build refused | [Build refusals](Troubleshooting-Stacks-Builds#build-refusals) |
| Build context missing or in use | [Build contexts](Troubleshooting-Stacks-Builds#build-contexts) |
| Build section value refused | [Build section](Troubleshooting-Stacks-Builds#build-section) |
| Dockerfile rule refused | [Dockerfile rules](Troubleshooting-Stacks-Builds#dockerfile-rules) |
| Swarm stack operation refused | [Swarm stack errors](Troubleshooting-Stacks-Swarm#swarm-stack-errors) |
| Swarm stack name or adopt refused | [Names and adopt](Troubleshooting-Stacks-Swarm#names-and-adopt) |
| Swarm stack check or standard user restriction | [Checks and standard user restrictions](Troubleshooting-Stacks-Swarm#checks-and-standard-user-restrictions) |
| Swarm stack create, deploy, remove or dismiss fails | [Create, deploy, remove and dismiss](Troubleshooting-Stacks-Swarm#create-deploy-remove-and-dismiss) |
| Swarm stack object name or label refused | [Object names and labels](Troubleshooting-Stacks-Swarm-File#object-names-and-labels) |
| Compose file does not translate to a Swarm service | [Translation of the Compose file](Troubleshooting-Stacks-Swarm-File#translation-of-the-compose-file) |
| Compose key has no Swarm form | [Refused keys](Troubleshooting-Stacks-Swarm-File#refused-keys) |
| Swarm config or secret in a stack file refused | [Configs and secrets](Troubleshooting-Stacks-Swarm-File#configs-and-secrets) |
| Swarm stack network or volume refused | [Networks and volumes](Troubleshooting-Stacks-Swarm-File#networks-and-volumes) |
| Swarm stack object exists, or a port collides | [Existing objects and port collisions](Troubleshooting-Stacks-Swarm-File#existing-objects-and-port-collisions) |

## Swarm

| Symptom | Page |
|---|---|
| Service action refused or busy | [Service errors](Troubleshooting-Swarm#service-errors) |
| Restricted Swarm option refused, or a credential problem | [Restrictions and credentials](Troubleshooting-Swarm#restrictions-and-credentials) |
| Service logs refused | [Service logs](Troubleshooting-Swarm#service-logs) |
| Swarm config or secret refused | [Config and secret errors](Troubleshooting-Swarm#config-and-secret-errors) |
| Node or task action refused | [Node and task errors](Troubleshooting-Swarm#node-and-task-errors) |
| Environment is not an active Swarm manager, or the swarm is locked | [Host messages](Troubleshooting-Swarm#host-messages) |

## Export and import

| Symptom | Page |
|---|---|
| Container export refused | [Export refusals](Troubleshooting-Export-Import#export-refusals) |
| Container import archive refused | [Import refusals](Troubleshooting-Export-Import#import-refusals) |
| Container import confirmation refused | [Container import confirmation](Troubleshooting-Export-Import#container-import-confirmation) |
| Passphrase did not open the archive, or a secret value message | [Secret value messages](Troubleshooting-Export-Import#secret-value-messages) |
| Container import failed and was rolled back | [Import failure](Troubleshooting-Export-Import#import-failure) |
| Volume export refused | [Volume export refusals](Troubleshooting-Export-Import-Volumes#volume-export-refusals) |
| Volume archive upload refused | [Volume import archive](Troubleshooting-Export-Import-Volumes#volume-import-archive) |
| Volume import confirmation refused | [Volume import confirmation](Troubleshooting-Export-Import-Volumes#volume-import-confirmation) |
| Volume import failed | [Volume import failure](Troubleshooting-Export-Import-Volumes#volume-import-failure) |
| Compose stack export refused | [Stack export refusals](Troubleshooting-Export-Import-Stacks#stack-export-refusals) |
| Swarm stack export refused | [Swarm stack export refusals](Troubleshooting-Export-Import-Stacks#swarm-stack-export-refusals) |
| Stack archive upload refused | [Stack import archive](Troubleshooting-Export-Import-Stacks#stack-import-archive) |
| Stack import confirmation refused | [Stack import confirmation](Troubleshooting-Export-Import-Stacks-Import#stack-import-confirmation) |
| Stack import name, check or busy object refusal | [Names, checks and busy objects](Troubleshooting-Export-Import-Stacks-Import#names-checks-and-busy-objects) |
| Stack import failed | [Stack import failure](Troubleshooting-Export-Import-Stacks-Import#stack-import-failure) |

## Automation

| Symptom | Page |
|---|---|
| A container changed and the cause is unknown | [Changed with an unknown cause](Troubleshooting-Automation#changed-with-an-unknown-cause) |
| A container was not changed when expected | [Not changed when expected](Troubleshooting-Automation#not-changed-when-expected) |
| Job failed, or `Disabled after N failures` | [Job failures](Troubleshooting-Automation#job-failures) |
| Container counted `held`, or a health checker or updater result | [Updater and health checker](Troubleshooting-Automation#updater-and-health-checker) |
| Swarm stack redeploy by `container-updater` did not apply | [Swarm stack redeploy by container-updater](Troubleshooting-Automation#swarm-stack-redeploy-by-container-updater) |
| Automation form refused on save | [Messages when saving a form](Troubleshooting-Automation-Forms#messages-when-saving-a-form) |
| Automation target refused | [Target messages](Troubleshooting-Automation-Forms#target-messages) |
| Template catalogue form refused | [Catalogue form messages](Troubleshooting-Automation-Forms#catalogue-form-messages) |
| Enable, run, delete or add refused | [Messages when enabling, running, deleting or adding](Troubleshooting-Automation-Forms#messages-when-enabling-running-deleting-or-adding) |
| Run now or dry run refused | [Run now and dry run](Troubleshooting-Automation-Forms#run-now-and-dry-run) |
| Template catalogue fetch fails | [Catalogue fetch failures](Troubleshooting-Automation-Forms#catalogue-fetch-failures) |
| Notification test or delivery fails | [Notification delivery](Troubleshooting-Automation-Notifications#notification-delivery) |
| Notification delivery error text | [Delivery error texts](Troubleshooting-Automation-Notifications#delivery-error-texts) |
| Notification channel form refused | [Channel form messages](Troubleshooting-Automation-Notifications#channel-form-messages) |

## Backups and restore

| Symptom | Page |
|---|---|
| Backup refused, or a scheduled backup failed | [Backup refused](Troubleshooting-Backups-and-Restore#backup-refused) |
| Backup download fails | [Download failures](Troubleshooting-Backups-and-Restore#download-failures) |
| Restore page refused before the key step | [Restore before the key](Troubleshooting-Backups-and-Restore#restore-before-the-key) |
| Restore refuses the key | [The key step](Troubleshooting-Backups-and-Restore#the-key-step) |
| Restore fails after the key was accepted | [After the key](Troubleshooting-Backups-and-Restore#after-the-key) |
| Every page answers `503` after a failed restore | [Failed gate](Troubleshooting-Backups-and-Restore#failed-gate) |
| Command-line restore exits with a non-zero status | [Command-line exit statuses](Troubleshooting-Backups-and-Restore#command-line-exit-statuses) |
| Backup syncer run fails | [Backup syncer failures](Troubleshooting-Backups-and-Restore-Object-Storage#backup-syncer-failures) |
| Restore from object storage lists nothing or fails | [Restore from object storage](Troubleshooting-Backups-and-Restore-Object-Storage#restore-from-object-storage) |

## Encryption

| Symptom | Page |
|---|---|
| Container refuses to start over key settings | [Startup failures](Troubleshooting-Encryption#startup-failures) |
| Configured key does not match the database | [Key and database disagree](Troubleshooting-Encryption#key-and-database-disagree) |
| Generated key cannot be used at start | [Generated key startup failures](Troubleshooting-Encryption#generated-key-startup-failures) |
| Key directory missing, not a directory or not usable | [Generated key directory failures](Troubleshooting-Encryption#generated-key-directory-failures) |
| Requests that change something answer `503` during re-encryption | [Re-encryption failures](Troubleshooting-Encryption#re-encryption-failures) |
| Stored values could not be re-encrypted | [Failed values](Troubleshooting-Encryption#failed-values) |
| Start or run refused during a re-key | [Refusals during a re-key](Troubleshooting-Encryption#refusals-during-a-re-key) |
| Re-key page answers `403` or shows a failure state | [Failure states](Troubleshooting-Encryption#failure-states) |

## Questions

| Question | Page |
|---|---|
| Browser certificate warning, setup token, repeated restarts, reverse proxy, shared data volume | [Installation and first start](Troubleshooting-FAQ#installation-and-first-start) |
| Where the encryption key is, key loss, refusal after a key change | [Encryption key](Troubleshooting-FAQ#encryption-key) |
| Socket permission, remote TLS hosts, Docker versions, Standalone and Swarm, hidden or read-only containers | [Environments and objects](Troubleshooting-FAQ#environments-and-objects) |
| Updates, backups, forgotten passwords, locked accounts | [Operation](Troubleshooting-FAQ#operation) |
| Kubernetes, outbound connections | [Scope](Troubleshooting-FAQ#scope) |

## See also

- [Troubleshooting FAQ](Troubleshooting-FAQ)
- [Reference configuration](Reference-Configuration)
- [Startup self-check](Reference-Deployment-Startup#startup-self-check)
- [Activity log](Administration-Activity)
