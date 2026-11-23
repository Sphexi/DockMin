A remote TLS environment manages a Docker daemon on another host over TCP with mutual TLS. Only administrators add one.

## Add a remote TLS environment

Prerequisites: a Docker daemon listening on TCP with mutual TLS, and a CA certificate, a client certificate and a client key that the daemon accepts. [Generate TLS material](#generate-tls-material) and [Configure the daemon](#configure-the-daemon) produce both. Plain TCP (port 2375) is refused.

1. Verify the files against the daemon from any machine that reaches it ([Verify the daemon](#verify-the-daemon)).
2. Sign in as an administrator, open the environment list and choose `Add environment`.
3. Enter a `Name`.
4. Under `Connection type`, choose `Remote host over TLS`.
5. Enter `Host` exactly as one of the names or addresses in the server certificate's Subject Alternative Name list ([Host field](Usage-Environments#connection-fields)).
6. Enter `Port`. An empty field means `2376`.
7. Choose `Preview endpoint`. The preview reads `tcp://<host>:<port>`.
8. Paste or choose the files for `CA certificate` (`ca.pem`), `Client certificate` (`client-cert.pem`) and `Client key` (`client-key.pem`). All three are required together ([TLS material in dockmin](#tls-material-in-dockmin)).
9. Choose `Test and add environment`. The test runs `DNS lookup`, `TCP connection`, `TLS handshake`, `Server certificate` and `Docker Engine` in order ([Connection test](Usage-Environments#connection-test)).
10. On success the environment page opens with the status `Reachable`. Warnings about the certificates appear on that page.
11. On failure the form shows the failed stage and its message. Fix the cause and submit again. The TLS fields must be supplied again. Messages, causes and fixes: [Remote host over TLS](Troubleshooting-Environments#remote-host-over-tls).

- A host on this server or a link-local network is refused unless `DOCKMIN_PERMITTED_INTERNAL_NETWORKS` permits it ([Internal addresses](Usage-Environments#connection-fields)).
- A remote environment submitted with none of the three items is refused on the field `tls`: `Refusing to connect to a Docker Engine over plain TCP.` The refusal explains that an unauthenticated Docker socket grants root on the host and that a CA certificate, a client certificate and a client key are required.
- A certificate nearing expiry is replaced by editing the environment ([Replace TLS material](#replace-tls-material)).

![Add environment form with Remote host over TLS selected](images/Usage-Environments-1.png)

## Generate TLS material

Run these commands in an empty directory on a trusted machine. They need `openssl` and bash.

| File | Content | Goes to |
|---|---|---|
| `ca-key.pem` | CA private key | Nowhere. Keep it offline; it signs every other file |
| `ca.pem` | CA certificate | The daemon (`tlscacert`) and the `CA certificate` field |
| `server-key.pem`, `server-cert.pem` | The daemon's identity | The Docker host |
| `client-key.pem`, `client-cert.pem` | dockmin's identity | The `Client key` and `Client certificate` fields |

1. Create the CA key and certificate:

```bash
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:4096 -out ca-key.pem
openssl req -x509 -new -key ca-key.pem -sha256 -days 3650 -subj "/CN=docker-host-ca" -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign,cRLSign" -out ca.pem
```

2. Create the daemon's key and certificate. Replace `<host-name>` with the DNS name and `<host-address>` with the IP address dockmin will use. The value entered in the `Host` field must equal one of them:

```bash
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:4096 -out server-key.pem
openssl req -new -key server-key.pem -subj "/CN=<host-name>" -out server.csr
openssl x509 -req -in server.csr -CA ca.pem -CAkey ca-key.pem -CAcreateserial -days 825 -sha256 -extfile <(printf 'subjectAltName=DNS:<host-name>,IP:<host-address>\nextendedKeyUsage=serverAuth\n') -out server-cert.pem
```

3. Create dockmin's key and certificate:

```bash
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:4096 -out client-key.pem
openssl req -new -key client-key.pem -subj "/CN=dockmin" -out client.csr
openssl x509 -req -in client.csr -CA ca.pem -CAkey ca-key.pem -CAcreateserial -days 825 -sha256 -extfile <(printf 'extendedKeyUsage=clientAuth\n') -out client-cert.pem
```

4. Restrict the keys and remove the requests:

```bash
chmod 0400 ca-key.pem server-key.pem client-key.pem
rm server.csr client.csr
```

Success: the directory holds `ca.pem`, `server-cert.pem`, `server-key.pem`, `client-cert.pem` and `client-key.pem`, plus `ca-key.pem` and `ca.srl`.

| Requirement | Detail |
|---|---|
| Server certificate names | The Subject Alternative Name list holds the exact host name or IP address entered in dockmin. The common name is not used |
| Server certificate usage | Extended Key Usage, if present, includes `serverAuth` |
| Client certificate usage | Extended Key Usage, if present, includes `clientAuth` |
| Key format | `genpkey` writes an unencrypted PKCS#8 key (`PRIVATE KEY`). Do not add a passphrase option. dockmin refuses passphrase-protected keys |
| Key size | RSA 2048 bits or more. Elliptic-curve keys (P-256, P-384, P-521) and Ed25519 also work |
| Validity | Both certificates must be currently valid. dockmin warns 30 days before expiry |
| Names that change | A new host name or address needs a new server certificate |

## Configure the daemon

Run on the Docker host, as root.

1. Create `/etc/docker/tls/`, copy `ca.pem`, `server-cert.pem` and `server-key.pem` into it, and restrict the key to root:

```bash
mkdir -p /etc/docker/tls
cp ca.pem server-cert.pem server-key.pem /etc/docker/tls/
chmod 0600 /etc/docker/tls/server-key.pem
```

2. Set the daemon's listeners and TLS files in `/etc/docker/daemon.json`:

```json
{
  "hosts": ["unix:///var/run/docker.sock", "tcp://0.0.0.0:2376"],
  "tlsverify": true,
  "tlscacert": "/etc/docker/tls/ca.pem",
  "tlscert": "/etc/docker/tls/server-cert.pem",
  "tlskey": "/etc/docker/tls/server-key.pem"
}
```

3. On a host where systemd starts `dockerd` with `-H fd://`, create `/etc/systemd/system/docker.service.d/override.conf`. A `hosts` entry in `daemon.json` together with that flag makes `dockerd` refuse to start. The drop-in repeats the packaged unit's `--containerd` flag, so `dockerd` keeps using the host's containerd instead of starting its own.

```bash
mkdir -p /etc/systemd/system/docker.service.d
```

```ini
[Service]
ExecStart=
ExecStart=/usr/bin/dockerd --containerd=/run/containerd/containerd.sock
```

4. Restart the daemon:

```bash
systemctl daemon-reload
systemctl restart docker
```

Success: `systemctl is-active docker` prints `active`. [Verify the daemon](#verify-the-daemon) confirms the TLS listener.

| `daemon.json` key | `dockerd` flag | Meaning |
|---|---|---|
| `hosts` | `-H` | Listeners. Keep the Unix socket so local tools work |
| `tlsverify` | `--tlsverify` | Require a client certificate signed by `tlscacert` |
| `tlscacert` | `--tlscacert` | CA that verifies clients |
| `tlscert` | `--tlscert` | The daemon's certificate |
| `tlskey` | `--tlskey` | The daemon's key |

| Requirement | Detail |
|---|---|
| Port | `2376`. dockmin refuses plain TCP (`2375`) |
| Network | Open TCP to the port from the dockmin server only |
| Trust | Any client holding a certificate signed by `tlscacert` has root-equivalent control of the host |
| CA roles | `tlscacert` verifies clients. The CA certificate given to dockmin verifies the daemon. One CA may serve both |

## Verify the daemon

Run from any machine that reaches the daemon, with the files dockmin will receive:

```bash
docker --tlsverify --tlscacert=ca.pem --tlscert=client-cert.pem --tlskey=client-key.pem -H tcp://<host-name>:2376 version
```

Success: the command prints a `Client` and a `Server` section. A TLS error here appears in dockmin's connection test at the same stage ([Remote host over TLS](Troubleshooting-Environments#remote-host-over-tls)).

## TLS material in dockmin

A remote environment requires three items, supplied together.

| Item | Accepted | Checks |
|---|---|---|
| CA certificate | PEM `CERTIFICATE` blocks, at most 10 | Each is currently valid and has Basic Constraints `CA` set |
| Client certificate | PEM `CERTIFICATE` blocks, leaf first then intermediates, at most 5 | Each is currently valid. If Extended Key Usage is present it includes `clientAuth` or `anyExtendedKeyUsage` |
| Client key | One unencrypted PEM private key: PKCS#1 (`RSA PRIVATE KEY`), PKCS#8 (`PRIVATE KEY`) or SEC1 (`EC PRIVATE KEY`) | Public key equals the leaf client certificate's |

| Key type | Accepted sizes |
|---|---|
| RSA | 2048 bits or more |
| Elliptic curve | P-256, P-384, P-521 |
| Ed25519 | Yes |

- Each item is at most 64 KiB. Paste the PEM text or choose a file (`.pem`, `.crt`, `.cer`, `.key`). A chosen file replaces pasted text for that item. A file that is not UTF-8 text is refused.
- A private key in a certificate field, or a certificate in the key field, is refused.
- An expired certificate, or one not yet valid, is refused. The message names the date, and for a bundle the position in it.
- The three items must also load together as a TLS client identity.
- A passphrase-protected key (`ENCRYPTED PRIVATE KEY`, or a legacy `Proc-Type: ... ENCRYPTED` header) is refused.
- A key that does not belong to the leaf certificate is refused.
- Messages: [Troubleshooting](Troubleshooting-Environments).

Remove a passphrase before uploading:

```bash
openssl pkey -in client-key-encrypted.pem -out client-key.pem
```

The command prompts for the passphrase and writes an unencrypted PKCS#8 key. Restrict the output file's permissions and delete it after uploading.

### Conditions that do not block saving

| Condition | Where it appears |
|---|---|
| No supplied CA certificate directly issued the client certificate | A warning after the save. The CA verifies the daemon's certificate, so confirm the daemon trusts the client certificate's issuer |
| A certificate expires within 30 days | A warning after the save. The environment page also marks the client certificate `Expires soon`, or `Expired` after expiry |

- The warnings appear after create and after save, on the environment page, as one notice. The notice carries the first two warnings and ends `and N more.` when there are more.
- Only TLS material supplied in that request is checked. A save that leaves the TLS fields empty keeps the stored material and shows no warning.

### Storage and display

| Item | Stored | Shown |
|---|---|---|
| CA certificate | As supplied, normalised to its PEM blocks | Never |
| Client certificate | As supplied, normalised to its PEM blocks | Subject and issuer (common names), expiry, key type (`RSA <bits>`, `EC <curve>`, `Ed25519`), SHA-256 fingerprint (administrators only) |
| Client key | Encrypted at rest | Never |

- No form field is given a value for the TLS items. They are never sent back to the browser.
- Text outside PEM blocks in an upload is discarded.
- An environment with no readable stored certificate shows `No readable client certificate is stored. Edit the environment and upload the certificates again.`

## Replace TLS material

| Action | Result |
|---|---|
| Edit with all three items empty | Stored material is kept |
| Edit with all three items supplied | Stored material is replaced. The connection is tested again |
| Edit with one or two items supplied | Refused. Supply all three together |
| Edit from local to remote | All three items are required |
| Edit from remote to local | Stored TLS material is deleted. Supplying TLS items with the local kind is refused |

## See also

- [Usage-Environments](Usage-Environments)
- [Usage-Environments-Local-Socket](Usage-Environments-Local-Socket)
- [Troubleshooting-Environments](Troubleshooting-Environments)
- [Reference-Security](Reference-Security)
