# dockmin

> [!NOTE]
> dockmin is provided as-is, without warranty, under the [MIT licence](LICENSE). It was built with LLM assistance.

## Summary

dockmin is a free and open-source web interface for managing Docker Standalone and Docker Swarm hosts: containers, images, networks, volumes, Compose stacks and Swarm stacks, across many environments. Pages are rendered on the server. It runs as one container with one process and one SQLite database.

## Quick start

Starts dockmin on the local Docker host with HTTPS. The encryption key and a self-signed certificate are generated at the first start.

```bash
docker run -d --name dockmin --restart unless-stopped \
  -p 8443:8443 \
  --group-add "$(stat -c %g /var/run/docker.sock)" \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v dockmin-data:/data \
  -v dockmin-key:/key \
  ghcr.io/sphexi/dockmin:latest
```

The written-out procedure, with the first-run setup and the encryption key copy: [Quick start](https://github.com/Sphexi/DockMin/wiki/Getting-Started-Quick-Start).

## Documentation

| Document | Contents |
|---|---|
| [Home](https://github.com/Sphexi/DockMin/wiki/Home) | Overview |
| [Changelog](https://github.com/Sphexi/DockMin/wiki/Changelog) | Release notes |
| [Introduction](https://github.com/Sphexi/DockMin/wiki/Getting-Started-Introduction) | What dockmin manages, supported environments, components |
| [Prerequisites](https://github.com/Sphexi/DockMin/wiki/Getting-Started-Prerequisites) | Host requirements and Docker installation |
| [Install Docker](https://github.com/Sphexi/DockMin/wiki/Getting-Started-Prerequisites-Install-Docker) | Docker Engine installation steps for Ubuntu, Debian, Fedora and Red Hat Enterprise Linux |
| [Quick start](https://github.com/Sphexi/DockMin/wiki/Getting-Started-Quick-Start) | First start with docker run and first administrator |
| [Installation](https://github.com/Sphexi/DockMin/wiki/Getting-Started-Installation) | Installation overview: docker run, own certificate, hardened variant |
| [Compose](https://github.com/Sphexi/DockMin/wiki/Getting-Started-Installation-Compose) | Installation with Docker Compose |
| [Reverse proxy](https://github.com/Sphexi/DockMin/wiki/Getting-Started-Installation-Reverse-Proxy) | Running behind a reverse proxy |
| [Upgrading and removing](https://github.com/Sphexi/DockMin/wiki/Getting-Started-Upgrading-and-Removing) | Upgrade and removal for docker run and Compose installations |
| [Environments](https://github.com/Sphexi/DockMin/wiki/Usage-Environments) | Environment kinds, list, groups, tags, access and deletion |
| [Local socket](https://github.com/Sphexi/DockMin/wiki/Usage-Environments-Local-Socket) | Add an environment over the local Docker socket |
| [Remote TLS](https://github.com/Sphexi/DockMin/wiki/Usage-Environments-Remote-TLS) | Add a remote host over TCP with TLS |
| [Adopt everything](https://github.com/Sphexi/DockMin/wiki/Usage-Environments-Adopt-Everything) | Adopt every object on a host in one review |
| [Status](https://github.com/Sphexi/DockMin/wiki/Usage-Environments-Status) | Environment status, supported versions and the environment page |
| [Containers](https://github.com/Sphexi/DockMin/wiki/Usage-Containers) | Container list, container page, ownership |
| [Lifecycle](https://github.com/Sphexi/DockMin/wiki/Usage-Containers-Lifecycle) | Start, stop, restart, remove, batch actions and busy containers |
| [Files](https://github.com/Sphexi/DockMin/wiki/Usage-Containers-Files) | Browse a container's files and download a file or directory |
| [Logs and stats](https://github.com/Sphexi/DockMin/wiki/Usage-Containers-Logs-and-Stats) | Container logs and statistics |
| [Terminal](https://github.com/Sphexi/DockMin/wiki/Usage-Containers-Terminal) | Terminal and attach to a container |
| [Create](https://github.com/Sphexi/DockMin/wiki/Usage-Containers-Create) | Create a container: form fields and restrictions |
| [Jobs](https://github.com/Sphexi/DockMin/wiki/Usage-Containers-Create-Jobs) | Image pull, review and create jobs |
| [Recreate and duplicate](https://github.com/Sphexi/DockMin/wiki/Usage-Containers-Recreate-and-Duplicate) | Duplicate and recreate a container |
| [Images](https://github.com/Sphexi/DockMin/wiki/Usage-Images) | Image list, pull, push, tag and untag |
| [Remove and prune](https://github.com/Sphexi/DockMin/wiki/Usage-Images-Remove-and-Prune) | Remove, bulk removal and prune of images |
| [Update checks](https://github.com/Sphexi/DockMin/wiki/Usage-Images-Update-Checks) | Check images for newer versions |
| [Credential bindings](https://github.com/Sphexi/DockMin/wiki/Usage-Images-Credential-Bindings) | Bind images to registry credential sets |
| [Bulk](https://github.com/Sphexi/DockMin/wiki/Usage-Images-Credential-Bindings-Bulk) | Rebind and bind unbound images in bulk |
| [Stacks](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks) | Compose stack list, statuses, remove, forget, unmanaged projects |
| [Compose file](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Compose-File) | Compose requirement, stack names, creating and editing the file |
| [Checks](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Compose-File-Checks) | Compose file checks, refused constructs, collisions |
| [Variables and files](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Variables-and-Files) | Stack variables, secret variables and companion files |
| [Builds](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Builds) | Image builds in a stack |
| [Deploy](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Deploy) | Deploy, redeploy, restart, logs and operation progress |
| [Git](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Git) | Compose stacks from a Git repository: ref kinds, pull, source, sync |
| [Adopt](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Adopt) | Adopt a Compose project started outside dockmin |
| [Swarm](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Swarm) | Swarm stacks: list, access, logs, reconstruct from the cluster |
| [Lifecycle](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Swarm-Lifecycle) | Create, deploy, redeploy, remove, forget and adopt a Swarm stack |
| [Compose file](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Swarm-Compose-File) | Swarm stack Compose translation, refused keys and checks |
| [Resources](https://github.com/Sphexi/DockMin/wiki/Usage-Stacks-Swarm-Compose-File-Resources) | Swarm stack networks, volumes, configs, secrets, files, existing objects and port collisions |
| [Swarm](https://github.com/Sphexi/DockMin/wiki/Usage-Swarm) | Swarm environments, overview, access, busy objects |
| [Services](https://github.com/Sphexi/DockMin/wiki/Usage-Swarm-Services) | Swarm service list, tasks, logs, scale, roll back |
| [Create](https://github.com/Sphexi/DockMin/wiki/Usage-Swarm-Services-Create) | Create and edit a Swarm service |
| [Restrictions](https://github.com/Sphexi/DockMin/wiki/Usage-Swarm-Services-Create-Restrictions) | What a standard user cannot set on a Swarm service |
| [Fields](https://github.com/Sphexi/DockMin/wiki/Usage-Swarm-Services-Create-Fields) | Swarm service form fields and host, security and logging settings |
| [Nodes](https://github.com/Sphexi/DockMin/wiki/Usage-Swarm-Nodes) | Swarm node availability, role, labels and removal |
| [Configs and secrets](https://github.com/Sphexi/DockMin/wiki/Usage-Swarm-Configs-and-Secrets) | Swarm configs and secrets |
| [Networks](https://github.com/Sphexi/DockMin/wiki/Usage-Networks) | Network list, create, attach, detach, remove, prune |
| [Volumes](https://github.com/Sphexi/DockMin/wiki/Usage-Volumes) | Volume list, create, remove, prune |
| [Owners](https://github.com/Sphexi/DockMin/wiki/Usage-Volumes-Owners) | Assign owners to volumes and volume ownership |
| [Export import](https://github.com/Sphexi/DockMin/wiki/Usage-Export-Import) | Export and import of containers, stacks and volumes |
| [Containers](https://github.com/Sphexi/DockMin/wiki/Usage-Export-Import-Containers) | Export a container and the import entry points |
| [Import](https://github.com/Sphexi/DockMin/wiki/Usage-Export-Import-Containers-Import) | Import a container archive |
| [Volumes](https://github.com/Sphexi/DockMin/wiki/Usage-Export-Import-Volumes) | Export a volume |
| [Import](https://github.com/Sphexi/DockMin/wiki/Usage-Export-Import-Volumes-Import) | Import a volume archive |
| [Stacks](https://github.com/Sphexi/DockMin/wiki/Usage-Export-Import-Stacks) | Export a Compose stack and the import entry point |
| [Import](https://github.com/Sphexi/DockMin/wiki/Usage-Export-Import-Stacks-Import) | Import a Compose stack archive |
| [Resources](https://github.com/Sphexi/DockMin/wiki/Usage-Export-Import-Stacks-Import-Resources) | Host paths, volumes, deploy and refusals of a stack import |
| [Swarm](https://github.com/Sphexi/DockMin/wiki/Usage-Export-Import-Stacks-Swarm) | Export and import a Swarm stack |
| [Automation](https://github.com/Sphexi/DockMin/wiki/Operations-Automation) | Automations: create, schedule, run, dry run, delete |
| [Targets](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Targets) | Automation targets and name matching |
| [Runs](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Runs) | Automation runs: authority, checks, outcomes, reasons |
| [Per object panel](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Per-Object-Panel) | The per-object automation panel |
| [Health checker](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Health-Checker) | container-health-checker and stack-restarter |
| [Container updater](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Container-Updater) | container-updater: detection, standalone and Compose updates |
| [Swarm](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Container-Updater-Swarm) | container-updater for Swarm services and stacks |
| [Confirmations](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Container-Updater-Confirmations) | container-updater list column and update mode confirmations |
| [Holds and cleanup](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Container-Updater-Holds-and-Cleanup) | container-updater refusals, holds and image removal |
| [Log exporter](https://github.com/Sphexi/DockMin/wiki/Operations-Automation-Log-Exporter) | container-log-exporter |
| [Webhooks](https://github.com/Sphexi/DockMin/wiki/Operations-Webhooks) | Webhook triggers for automations |
| [Templates](https://github.com/Sphexi/DockMin/wiki/Operations-Templates) | Application templates and creating objects from them |
| [Custom](https://github.com/Sphexi/DockMin/wiki/Operations-Templates-Custom) | Custom stack templates, sharing and templates from a repository |
| [Teams and users](https://github.com/Sphexi/DockMin/wiki/Usage-Teams-and-Users) | Users, accounts, tokens, sign-in lock, teams |
| [Access platform](https://github.com/Sphexi/DockMin/wiki/Usage-Teams-and-Users-Access-Platform) | Sign-in through a trusted access platform |
| [Access control](https://github.com/Sphexi/DockMin/wiki/Usage-Access-Control) | Roles, ownership and access rules in one place |
| [Registries](https://github.com/Sphexi/DockMin/wiki/Administration-Registries) | Registry entries: fields, anonymous entries, editing, deleting |
| [Providers](https://github.com/Sphexi/DockMin/wiki/Administration-Registries-Providers) | Registry providers, TLS and Amazon ECR tokens |
| [Access](https://github.com/Sphexi/DockMin/wiki/Administration-Registries-Access) | Grants of registry credential sets and the credential picker |
| [Connection test](https://github.com/Sphexi/DockMin/wiki/Administration-Registries-Connection-Test) | Registry connection test rules and stages |
| [Template catalogues](https://github.com/Sphexi/DockMin/wiki/Administration-Template-Catalogues) | Template catalogues: add, fetch, what is read |
| [Object storage](https://github.com/Sphexi/DockMin/wiki/Administration-Object-Storage) | S3-compatible object storage targets |
| [Field errors](https://github.com/Sphexi/DockMin/wiki/Administration-Object-Storage-Field-Errors) | Object storage field error and CA bundle messages |
| [Backups](https://github.com/Sphexi/DockMin/wiki/Administration-Backups) | Backup archives, download, backup-syncer |
| [Restore](https://github.com/Sphexi/DockMin/wiki/Administration-Backups-Restore) | Restore from the web interface |
| [Command line](https://github.com/Sphexi/DockMin/wiki/Administration-Backups-Restore-Command-Line) | Restore with python -m app restore |
| [Certificate](https://github.com/Sphexi/DockMin/wiki/Administration-Certificate) | HTTPS certificate source, supplied and self-signed |
| [Notifications](https://github.com/Sphexi/DockMin/wiki/Administration-Notifications) | Notification channels and event delivery |
| [Event types](https://github.com/Sphexi/DockMin/wiki/Administration-Notifications-Event-Types) | Notification event types, what raises each and which are limited |
| [Message bodies](https://github.com/Sphexi/DockMin/wiki/Administration-Notifications-Messages) | Notification message content, webhook body and per-kind limits |
| [Encryption](https://github.com/Sphexi/DockMin/wiki/Administration-Encryption) | Encryption at rest, key sources, key loss |
| [Re-key](https://github.com/Sphexi/DockMin/wiki/Administration-Encryption-Re-key) | Re-encrypt stored secrets and re-key |
| [Instance](https://github.com/Sphexi/DockMin/wiki/Administration-Instance) | Instance page, restart, manual recovery |
| [Self update](https://github.com/Sphexi/DockMin/wiki/Administration-Instance-Self-Update) | Self-update of a docker run instance |
| [Update helper](https://github.com/Sphexi/DockMin/wiki/Administration-Instance-Self-Update-Helper) | The helper container of an update, its steps, rollback and files |
| [Jobs](https://github.com/Sphexi/DockMin/wiki/Administration-Jobs) | Scheduled jobs, schedules, run now, pause and resume |
| [Runs](https://github.com/Sphexi/DockMin/wiki/Administration-Jobs-Runs) | Job runs, history, locks and suppression |
| [Cron and time zones](https://github.com/Sphexi/DockMin/wiki/Administration-Jobs-Cron-and-Time-Zones) | Cron expressions and time zones of job schedules |
| [Activity](https://github.com/Sphexi/DockMin/wiki/Administration-Activity) | Activity log, filters, event page, CSV download |
| [Targets](https://github.com/Sphexi/DockMin/wiki/Administration-Activity-Targets) | Links to event targets and the check for deleted targets |
| [Retention and export](https://github.com/Sphexi/DockMin/wiki/Administration-Activity-Retention-and-Export) | Activity retention and export to a bucket |
| [Log ingestion](https://github.com/Sphexi/DockMin/wiki/Administration-Activity-Log-Ingestion) | Ingesting dockmin logs from a bucket |
| [Configuration](https://github.com/Sphexi/DockMin/wiki/Reference-Configuration) | Environment variables |
| [JSON API](https://github.com/Sphexi/DockMin/wiki/Reference-JSON-API) | JSON API authentication, tokens, request id, pagination, schema files |
| [Deployment](https://github.com/Sphexi/DockMin/wiki/Reference-Deployment) | Serving modes, headers, image and Compose binary |
| [Startup](https://github.com/Sphexi/DockMin/wiki/Reference-Deployment-Startup) | Single instance, startup and shutdown order, self-check |
| [Security](https://github.com/Sphexi/DockMin/wiki/Reference-Security) | Trust boundaries, authentication, address policy, own container |
| [Archives](https://github.com/Sphexi/DockMin/wiki/Reference-Security-Archives) | Security of export and import archives |
| [Import](https://github.com/Sphexi/DockMin/wiki/Reference-Security-Archives-Import) | Security of volume, stack and container import |
| [Stacks](https://github.com/Sphexi/DockMin/wiki/Reference-Security-Stacks) | Security of stack builds and variables |
| [Outbound](https://github.com/Sphexi/DockMin/wiki/Reference-Security-Outbound) | Security of registry, remote host and object storage connections |
| [Exposure](https://github.com/Sphexi/DockMin/wiki/Reference-Security-Exposure) | What webhook tokens, terminals, Swarm secrets and automation records expose |
| [Subsystems](https://github.com/Sphexi/DockMin/wiki/Reference-Subsystems) | Registered subsystems |
| [Automation](https://github.com/Sphexi/DockMin/wiki/Reference-Subsystems-Automation) | Updater, webhook, health checker and stack restarter subsystems |
| [Exports and housekeeping](https://github.com/Sphexi/DockMin/wiki/Reference-Subsystems-Exports-and-Housekeeping) | Exporter, backup, notification, snapshot and pruner subsystems |
| [Activity events](https://github.com/Sphexi/DockMin/wiki/Reference-Activity-Events) | Activity event conventions and catalogue |
| [Usage](https://github.com/Sphexi/DockMin/wiki/Reference-Activity-Events-Usage) | Activity events of usage features |
| [Containers](https://github.com/Sphexi/DockMin/wiki/Reference-Activity-Events-Containers) | Activity events of containers: lifecycle, create, recreate, terminal |
| [Host changes](https://github.com/Sphexi/DockMin/wiki/Reference-Activity-Events-Host-Changes) | Activity actions of containers that exit, turn unhealthy or recover, and health check results |
| [Stacks](https://github.com/Sphexi/DockMin/wiki/Reference-Activity-Events-Stacks) | Activity events of Compose and Swarm stacks |
| [Swarm](https://github.com/Sphexi/DockMin/wiki/Reference-Activity-Events-Swarm) | Activity events of Swarm services, nodes, configs and secrets |
| [Export and import](https://github.com/Sphexi/DockMin/wiki/Reference-Activity-Events-Export-and-Import) | Activity events of export and import |
| [Operations](https://github.com/Sphexi/DockMin/wiki/Reference-Activity-Events-Operations) | Activity events of automation, webhooks, templates |
| [Administration](https://github.com/Sphexi/DockMin/wiki/Reference-Activity-Events-Administration) | Activity events of administration features |
| [Limits](https://github.com/Sphexi/DockMin/wiki/Reference-Limits) | Limits and what happens at each |
| [Requests and engine replies](https://github.com/Sphexi/DockMin/wiki/Reference-Limits-Requests-and-Engine-Replies) | Limits: Requests and Engine Replies |
| [Environments](https://github.com/Sphexi/DockMin/wiki/Reference-Limits-Environments) | Limits: Environments |
| [Containers](https://github.com/Sphexi/DockMin/wiki/Reference-Limits-Containers) | Limits: Containers |
| [Images and registries](https://github.com/Sphexi/DockMin/wiki/Reference-Limits-Images-and-Registries) | Limits: Images and Registries |
| [Networks and volumes](https://github.com/Sphexi/DockMin/wiki/Reference-Limits-Networks-and-Volumes) | Limits: Networks and Volumes |
| [Stacks](https://github.com/Sphexi/DockMin/wiki/Reference-Limits-Stacks) | Limits: Stacks |
| [Swarm](https://github.com/Sphexi/DockMin/wiki/Reference-Limits-Swarm) | Limits: Swarm |
| [Export and import](https://github.com/Sphexi/DockMin/wiki/Reference-Limits-Export-and-Import) | Limits: Export and Import |
| [Automation and jobs](https://github.com/Sphexi/DockMin/wiki/Reference-Limits-Automation-and-Jobs) | Limits: Automation and Jobs |
| [Automation known limits](https://github.com/Sphexi/DockMin/wiki/Reference-Limits-Automation-Known-Limits) | Limits: Automation Known Limits |
| [Administration](https://github.com/Sphexi/DockMin/wiki/Reference-Limits-Administration) | Limits: Administration |
| [Log format](https://github.com/Sphexi/DockMin/wiki/Reference-Log-Format) | Log record and log line formats |
| [Events](https://github.com/Sphexi/DockMin/wiki/Reference-Log-Format-Events) | Application log events by area |
| [Container records](https://github.com/Sphexi/DockMin/wiki/Reference-Log-Format-Container-Records) | Container log record classification, level rule, notice objects, text download lines |
| [Archive formats](https://github.com/Sphexi/DockMin/wiki/Reference-Archive-Formats) | Export and backup archive formats |
| [Volume archive](https://github.com/Sphexi/DockMin/wiki/Reference-Archive-Formats-Volume-Archive) | Volume archive reader rules and skipped.json |
| [Troubleshooting](https://github.com/Sphexi/DockMin/wiki/Troubleshooting) | Symptom index to the area troubleshooting pages |
| [Startup](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Startup) | Startup and self-check messages |
| [Environments](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Environments) | Environment connection messages |
| [Containers](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Containers) | Container action messages |
| [Create and recreate](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Containers-Create-and-Recreate) | Container create, recreate and joiner messages |
| [Networks](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Containers-Networks) | Network action messages |
| [Volumes](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Containers-Volumes) | Volume action messages |
| [Images and registries](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Images-and-Registries) | Image and registry messages |
| [Connection test](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Images-and-Registries-Connection-Test) | Registry connection test messages by stage |
| [Registry fields](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Images-and-Registries-Registry-Fields) | Registry form field messages |
| [Stacks](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Stacks) | Stack messages |
| [Compose CLI](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Stacks-Compose-CLI) | Compose requirement, invocation and files on the server |
| [Deploy](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Stacks-Deploy) | Deploy, read, operation and remove messages |
| [Compose file](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Stacks-Compose-File) | Compose file names, checks, refusals and collisions |
| [Variables and files](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Stacks-Variables-and-Files) | Variables, secrets, companion files and image credentials |
| [Builds](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Stacks-Builds) | Build refusals, contexts and Dockerfile rules |
| [Git](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Stacks-Git) | Git source fetch failures, `git_*` codes and stack rules |
| [Swarm](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Stacks-Swarm) | Swarm stack errors, names, checks and lifecycle |
| [Swarm file](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Stacks-Swarm-File) | Swarm stack file translation, refused keys and objects |
| [Swarm](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Swarm) | Swarm messages |
| [Export import](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Export-Import) | Export and import messages |
| [Volumes](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Export-Import-Volumes) | Volume export and import messages |
| [Stacks](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Export-Import-Stacks) | Stack export refusals and stack import archive messages |
| [Import](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Export-Import-Stacks-Import) | Stack import confirmation, checks and failure messages |
| [Automation](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Automation) | Automation, job and notification messages |
| [Forms](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Automation-Forms) | Automation, target and catalogue form and action messages |
| [Notifications](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Automation-Notifications) | Notification delivery and channel form messages |
| [Backups and restore](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Backups-and-Restore) | Backup and restore messages |
| [Object storage](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Backups-and-Restore-Object-Storage) | Backup syncer and restore from object storage messages |
| [Encryption](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-Encryption) | Encryption messages |
| [FAQ](https://github.com/Sphexi/DockMin/wiki/Troubleshooting-FAQ) | Frequently asked questions |
| [Contributing](https://github.com/Sphexi/DockMin/wiki/Contributing) | Development setup and submitting changes |
| [Code standards](https://github.com/Sphexi/DockMin/wiki/Contributing-Code-Standards) | Comment standard, build from source, development checks |
| [Frontend conventions](https://github.com/Sphexi/DockMin/wiki/Contributing-Frontend-Conventions) | Frontend conventions overview |
| [Templates](https://github.com/Sphexi/DockMin/wiki/Contributing-Frontend-Conventions-Templates) | Template, partial and form conventions |
| [Partials](https://github.com/Sphexi/DockMin/wiki/Contributing-Frontend-Conventions-Templates-Partials) | Partials by feature area |
| [Automation templates](https://github.com/Sphexi/DockMin/wiki/Contributing-Frontend-Conventions-Templates-Automation) | Automation page templates, settings partials, panel and columns |
| [Activity templates](https://github.com/Sphexi/DockMin/wiki/Contributing-Frontend-Conventions-Templates-Activity) | Activity page templates, swap rules, context and classes |
| [Accessibility](https://github.com/Sphexi/DockMin/wiki/Contributing-Frontend-Conventions-Accessibility) | Errors, messages, confirmations, focus and live regions |
| [Styling](https://github.com/Sphexi/DockMin/wiki/Contributing-Frontend-Conventions-Styling) | Page shell, tokens, theme and pagination |

## Licence

MIT. See [LICENSE](LICENSE).

- The browser libraries under `app/static/vendor/` keep their own licences, in their directories: htmx (Zero-Clause BSD), Lucide icons (ISC, with MIT for the icons derived from Feather) and xterm.js with its fit addon (MIT).
- The image bundles the Docker Compose binary, licensed Apache-2.0. Its licence and notice are in the image at `/usr/share/licenses/docker-compose/`.
- The image bundles the Docker Buildx binary, licensed Apache-2.0. Its licence is in the image at `/usr/share/licenses/buildx/`.
