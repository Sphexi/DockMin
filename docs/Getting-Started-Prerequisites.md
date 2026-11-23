Host requirements for dockmin and Docker Engine installation.

## Requirements

| Component | Requirement | Needed for |
|---|---|---|
| Server | Linux with Docker Engine. The image is published for `linux/amd64` and `linux/arm64` | Every install |
| Docker Engine on every managed host | API v1.44 or later | Every install |
| Access to the Docker socket | `/var/run/docker.sock` on the dockmin server, to manage the server itself. Remote hosts: [Environments](Usage-Environments) | Managing the server itself |
| GNU coreutils | `stat -c`, and `install` for the Compose path | The commands on [Quick start](Getting-Started-Quick-Start) and [Installation](Getting-Started-Installation) |
| Network access to `ghcr.io` | Pulls the image | Every install except a build from source |
| TCP port 8443 | Open from the browser to the server, including any cloud security group or host firewall | `docker run` install |
| Docker Compose plugin | v2.32.0 or later. Tested with v2.33.0 and v5.5.1 | Compose path: runs `compose.yaml` and the examples |
| `git`, GNU `sed`, `openssl` | `openssl` generates the encryption key and, for a trial, a certificate | Compose path |
| Root on the dockmin server | Changes the owner of the key and certificate files | Compose path |
| Docker with BuildKit, network access to Docker Hub and the Python package index | Builds the image | Build from source |
| Compose binary for stacks | v2.32.0 or later. The image carries one; versions: [Image contents](Reference-Deployment#the-image) | Stack deployments |

## Check the server

1. Check the Docker Engine version and its API version on the dockmin server.

```bash
sudo docker version --format '{{.Server.Version}} (API {{.Server.APIVersion}})'
```

Success: one line such as `<version> (API 1.<minor>)`. The API version is 1.44 or later. Failure: `Cannot connect to the Docker daemon` means Docker is not running or is not installed. Install it ([Install Docker](#install-docker)) or start it with `sudo systemctl start docker`.

2. Find the group that owns the Docker socket. The quick start passes it to the container.

```bash
stat -c %g /var/run/docker.sock
```

Success: a number, for example `999`. Failure: `No such file or directory` means the daemon is not running or listens elsewhere.

3. Check that nothing listens on port 8443.

```bash
sudo ss -ltn 'sport = :8443'
```

Success: only the header line. A listener row means another program holds the port, and the container cannot publish it.

4. Compose path only. Check the Compose plugin version.

```bash
docker compose version
```

Success: `Docker Compose version v2.32.0` or later. Failure: `docker: 'compose' is not a docker command` means the plugin is missing ([Install Docker](#install-docker) installs it).

5. Open port 8443 on any cloud security group between the browser and the server.

## Install Docker

Skip this section when the server already runs a supported Docker Engine ([Requirements](#requirements)). The commands install Docker Engine, the Docker CLI, containerd, Buildx and the Docker Compose plugin from Docker's own repository. They run as an administrator with `sudo`. Steps per distribution: [Install Docker on Ubuntu, Debian, Fedora and Red Hat Enterprise Linux](Getting-Started-Prerequisites-Install-Docker).

| Item | Detail |
|---|---|
| Confirmation prompts | `apt install` and `dnf install` ask for confirmation. Add `-y` to run them without a terminal |
| `dnf install -y` | Imports Docker's GPG key without the fingerprint prompt |
| Published ports | Ports Docker publishes bypass `ufw` and `firewalld` rules. Port 8443 of the quick start is reachable on every interface whatever those rules say |
| Firewall backend | Docker supports `iptables-nft` and `iptables-legacy` only |

| Distribution | Releases Docker lists | Architectures Docker lists |
|---|---|---|
| Ubuntu | 26.10, 26.04, 24.04, 22.04 (64-bit) | amd64, armhf, arm64, s390x, ppc64el |
| Debian | 13 (Trixie), 12 (Bookworm) | amd64, armhf, arm64, ppc64el |
| Fedora | 45, 44, 43 | Not listed |
| Red Hat Enterprise Linux | 8, 9, 10 (maintained releases) | x86_64, aarch64, s390x |

The dockmin image is published for `linux/amd64` and `linux/arm64` only. Docker does not officially support Ubuntu derivatives such as Linux Mint. Current lists: [Official pages](Getting-Started-Prerequisites-Install-Docker#official-pages).

### Behaviour shared by every distribution

- **Removing conflicting packages.** Removes only the packages that are installed. Removing an installed Docker package stops its daemon and the containers it runs. Images, containers, volumes and networks in `/var/lib/docker` are kept.
  - `apt` prints `dpkg: no packages found matching <package>` for each package that is not installed.
  - `dnf` prints `No packages to remove for argument: <package>` or `No match for argument: <package>`.
- **Docker GPG key (Fedora, Red Hat Enterprise Linux).** When `dnf` prompts to accept the key, accept it only if the fingerprint is `060A 61C5 1B55 8A7F 742B 77AA C52F EB6B 621E 9F35`. `dnf` on Fedora prints it without spaces, and `dnf` on Red Hat Enterprise Linux in groups of four.
- **Checking the versions.** Run `sudo docker version` and `sudo docker compose version`.
  - Success: `docker version` prints a `Client` section and a `Server` section, and `docker compose version` prints `Docker Compose version v<version>`.
  - Failure: no `Server` section, with `Cannot connect to the Docker daemon`, means the service is not running. Run `sudo systemctl status docker`.

## See also

- [Install Docker on Ubuntu, Debian, Fedora and Red Hat Enterprise Linux](Getting-Started-Prerequisites-Install-Docker)
- [Quick start](Getting-Started-Quick-Start): install dockmin with one command
- [Installation](Getting-Started-Installation): the other install paths
- [Environments](Usage-Environments)
