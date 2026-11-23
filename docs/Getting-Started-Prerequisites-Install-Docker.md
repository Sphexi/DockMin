Steps to install Docker Engine and the Docker Compose plugin from Docker's repository on Ubuntu, Debian, Fedora and Red Hat Enterprise Linux. Supported releases and shared behaviour: [Install Docker](Getting-Started-Prerequisites#install-docker).

## Ubuntu

1. Remove conflicting packages; the removal behaviour is in [Install Docker](Getting-Started-Prerequisites#install-docker).

```bash
sudo apt remove $(dpkg --get-selections docker.io docker-compose docker-compose-v2 docker-doc docker-buildx podman-docker containerd runc | cut -f1)
```

2. Add Docker's signing key. This installs the dependencies `ca-certificates` and `curl`.

```bash
sudo apt update
sudo apt install ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
```

3. Add Docker's repository.

```bash
sudo tee /etc/apt/sources.list.d/docker.sources <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF

sudo apt update
```

Success: `apt update` lists `download.docker.com` without an error. Failure: `The repository ... does not have a Release file` means the release is not in Docker's list above.

4. Install the packages.

```bash
sudo apt install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
```

5. Start the service when it is not running.

```bash
sudo systemctl start docker
```

6. Check the versions.

```bash
sudo docker version
sudo docker compose version
```

Success and failure: [Install Docker](Getting-Started-Prerequisites#install-docker).

Source: [docs.docker.com/engine/install/ubuntu](https://docs.docker.com/engine/install/ubuntu/).


## Debian

1. Remove the conflicting packages. Removal behaviour: [Install Docker](Getting-Started-Prerequisites#install-docker).

```bash
sudo apt remove $(dpkg --get-selections docker.io docker-compose docker-doc docker-buildx podman-docker containerd runc | cut -f1)
```

2. Add Docker's signing key and install the dependencies `ca-certificates` and `curl`.

```bash
sudo apt update
sudo apt install ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
```

3. Add Docker's repository.

```bash
sudo tee /etc/apt/sources.list.d/docker.sources <<EOF
Types: deb
URIs: https://download.docker.com/linux/debian
Suites: $(. /etc/os-release && echo "$VERSION_CODENAME")
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF

sudo apt update
```

Success: `apt update` lists `download.docker.com` without an error.

4. Install the packages.

```bash
sudo apt install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
```

5. Start the service when it is not running.

```bash
sudo systemctl start docker
```

6. Check the versions.

```bash
sudo docker version
sudo docker compose version
```

Success and failure: [Install Docker](Getting-Started-Prerequisites#install-docker).

Source: [docs.docker.com/engine/install/debian](https://docs.docker.com/engine/install/debian/).


## Fedora

1. Remove conflicting packages with `dnf`. Removal behaviour: [Install Docker](Getting-Started-Prerequisites#install-docker).

```bash
sudo dnf remove docker \
                docker-client \
                docker-client-latest \
                docker-common \
                docker-latest \
                docker-latest-logrotate \
                docker-logrotate \
                docker-selinux \
                docker-engine-selinux \
                docker-engine \
                moby-engine \
                docker-cli \
                docker-compose
```

2. Add Docker's repository. Fedora's `dnf` provides `config-manager`, so no extra package is installed.

```bash
sudo dnf config-manager addrepo --from-repofile https://download.docker.com/linux/fedora/docker-ce.repo
```

3. Install the packages. The GPG key fingerprint to accept is in [Install Docker](Getting-Started-Prerequisites#install-docker).

```bash
sudo dnf install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
```

4. Start the service and start it at boot. The install does not start Docker.

```bash
sudo systemctl enable --now docker
```

5. Check the versions.

```bash
sudo docker version
sudo docker compose version
```

Success and failure: [Install Docker](Getting-Started-Prerequisites#install-docker).

Source: [docs.docker.com/engine/install/fedora](https://docs.docker.com/engine/install/fedora/).


## Red Hat Enterprise Linux

The steps are for Red Hat Enterprise Linux. Docker's page does not cover CentOS.

1. Remove conflicting packages. The command also removes `podman`. Removal behaviour: [Install Docker](Getting-Started-Prerequisites#install-docker).

```bash
sudo dnf remove docker \
                docker-client \
                docker-client-latest \
                docker-common \
                docker-latest \
                docker-latest-logrotate \
                docker-logrotate \
                docker-engine \
                podman \
                runc
```

2. Install the dependency `dnf-plugins-core` and add Docker's repository.

```bash
sudo dnf -y install dnf-plugins-core
sudo dnf config-manager --add-repo https://download.docker.com/linux/rhel/docker-ce.repo
```

3. Install the packages and accept the GPG key by the fingerprint given in [Install Docker](Getting-Started-Prerequisites#install-docker).

```bash
sudo dnf install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
```

4. Start the service and start it at boot.

```bash
sudo systemctl enable --now docker
```

5. Check the versions.

```bash
sudo docker version
sudo docker compose version
```

Success and failure: [Install Docker](Getting-Started-Prerequisites#install-docker).

Source: [docs.docker.com/engine/install/rhel](https://docs.docker.com/engine/install/rhel/).


## After installing

| Item | Detail |
|---|---|
| Versions dockmin needs | [Requirements](Getting-Started-Prerequisites#requirements). The packages above install the current Engine and the Docker Compose plugin |
| `sudo` | Every `docker` command in these pages also runs as `sudo docker`, including the [Quick start](Getting-Started-Quick-Start) command. A file that `sudo docker cp` writes belongs to root: give it to the current user before a command reads it ([Copy the key](Getting-Started-Quick-Start#copy-the-key)) |
| Running `docker` without `sudo` | Optional: add the user to the `docker` group, below |
| `docker` group | Membership grants root-level privileges on the host. Docker's warning is on the [post-installation page](https://docs.docker.com/engine/install/linux-postinstall/) |
| Start at boot | Ubuntu and Debian start Docker at boot. The Fedora and Red Hat Enterprise Linux steps above enable it |

Optional. Add the current user to the `docker` group. The change applies to new login sessions, and `newgrp` applies it to the current shell.

```bash
getent group docker >/dev/null || sudo groupadd docker
sudo usermod -aG docker $USER
newgrp docker
```

Success: `docker ps` runs without `sudo` and prints a table header. Failure: `permission denied while trying to connect to the Docker daemon socket` means the shell has not picked up the group. Log in again.

## Official pages

| Page | Covers |
|---|---|
| [Ubuntu](https://docs.docker.com/engine/install/ubuntu/) | Supported releases, apt repository, other install methods |
| [Debian](https://docs.docker.com/engine/install/debian/) | Supported releases, apt repository, other install methods |
| [Fedora](https://docs.docker.com/engine/install/fedora/) | Supported releases, rpm repository, other install methods |
| [Red Hat Enterprise Linux](https://docs.docker.com/engine/install/rhel/) | Supported releases, rpm repository, other install methods |
| [Linux post-installation steps](https://docs.docker.com/engine/install/linux-postinstall/) | Non-root use, start at boot |

## See also

- [Prerequisites](Getting-Started-Prerequisites)
- [Quick start](Getting-Started-Quick-Start)
- [Installation](Getting-Started-Installation)
