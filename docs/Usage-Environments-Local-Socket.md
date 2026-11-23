A local socket environment manages the Docker daemon of the host dockmin runs on, through its Unix socket. Only administrators add it.

## Add a local socket environment

Prerequisite: the account dockmin runs as can read and write the socket of the Docker daemon.

| Deployment | How the socket reaches dockmin |
|---|---|
| `docker run` | The command mounts `/var/run/docker.sock` and adds the socket's group with `--group-add "$(stat -c %g /var/run/docker.sock)"` ([Start dockmin](Getting-Started-Quick-Start#start-dockmin)) |
| Compose | `compose.yaml` mounts the socket and adds the group named by `DOCKER_GID` ([Compose installation](Getting-Started-Installation-Compose)) |

1. Sign in as an administrator.
2. Open the environment list and choose `Add environment`.
3. Enter a `Name`.
4. Under `Connection type`, choose `Local Docker socket`.
5. Leave `Socket path` as `/var/run/docker.sock`, or enter the path the socket is mounted at.
6. Choose `Preview endpoint`. The preview reads `unix:///var/run/docker.sock` for the default path.
7. Choose `Test and add environment`. The test runs the stages `Socket` and `Docker Engine` ([Connection test](Usage-Environments#connection-test)).
8. On success the environment page opens with the status `Reachable`.
9. On failure the form shows the report `The connection test failed` with the failed stage and its message. Fix the cause and submit again, or tick `Save even though the connection failed` to save the environment as unreachable. Messages, causes and fixes: [Local socket](Troubleshooting-Environments#local-socket).

- One environment exists per endpoint. A second local socket environment with the same path is refused.
- Standard users reach a local socket environment at read level at most ([Local socket read ceiling](Usage-Access-Control#local-socket-read-ceiling)).
- Field rules for the name and the socket path: [Connection fields](Usage-Environments#connection-fields).

## First-run panel

While no environment exists, the environment list shows an administrator the panel `Add your first environment` in place of the filters and the table. Standard users never see the panel.

The panel checks `/var/run/docker.sock` on each load. The check opens no connection.

| State | Panel text | Fix |
|---|---|---|
| Socket present and openable | `The Docker socket of the host dockmin runs on is available. Add it as the first environment.` The panel holds a form: `Name` (default `local`), the endpoint `unix:///var/run/docker.sock`, and `Test and add` | Choose `Test and add`. The connection test runs before the environment is saved. On failure the form shows the failed stage |
| Socket present, the process user lacks read or write access | `The Docker socket is mounted, but dockmin cannot open it.` | Add the socket's group to the container: `--group-add "$(stat -c %g /var/run/docker.sock)"`. With Compose, set `DOCKER_GID` to the socket's group id. Recreate the container |
| Nothing at the path | `The Docker socket is not available to dockmin.` | Mount the socket: `-v /var/run/docker.sock:/var/run/docker.sock`. Recreate the container |
| The path is not a socket | `The path /var/run/docker.sock is not a socket.` | The same mount |

- A path that cannot be read for any reason other than a missing entry counts as not openable. A missing entry, or a path component that is not a directory, counts as nothing at the path.
- The two failure states end with `The documentation page Usage-Environments-Local-Socket, section "Add a local socket environment", has the details.`
- Every state offers `Add another kind of environment`.
- The panel disappears when the first environment exists. With a filter set, it shows only while no environment exists at all.
- A socket at another path is added through `Add environment` (steps above).

## See also

- [Usage-Environments](Usage-Environments)
- [Usage-Environments-Remote-TLS](Usage-Environments-Remote-TLS)
- [Troubleshooting-Environments](Troubleshooting-Environments)
- [Getting-Started-Quick-Start](Getting-Started-Quick-Start)
- [Usage-Access-Control](Usage-Access-Control)
