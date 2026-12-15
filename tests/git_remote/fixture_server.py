"""Loopback HTTPS smart-HTTP version 2 upload-pack server answering from built packs."""

import ssl
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
from pathlib import Path
from typing import Any, Final, Self
from urllib.parse import urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from app.git_remote import pktline
from app.git_remote.pktline import Data
from tests.git_remote.pack_builder import commit_data, object_id, pack_of, tree_data
from tests.git_remote.transcripts import (
    ADVERTISEMENT_TYPE,
    RESULT_TYPE,
    advertisement_v2,
    fetch_reply_v2,
    ls_refs_reply,
    not_our_ref_reply,
)

LOOPBACK: Final = "127.0.0.1"
FILE_MODE: Final = "100644"
TREE_MODE: Final = "40000"
SERVICE_QUERY: Final = "service=git-upload-pack"
VALID_DAYS: Final = 2


@dataclass(frozen=True, slots=True)
class FixtureCommit:
    id: str
    pack: bytes


@dataclass(frozen=True, slots=True)
class Certificate:
    ca_pem: bytes
    chain_pem: bytes
    key_pem: bytes


def _name(common_name: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])


def make_certificate() -> Certificate:
    """Build a CA and a leaf for 127.0.0.1, both valid around now, signed with P-256."""
    now = datetime.now(UTC)
    ca_key, leaf_key = (
        ec.generate_private_key(ec.SECP256R1()),
        ec.generate_private_key(ec.SECP256R1()),
    )
    ca_name = _name("fixture git CA")
    ca = (
        x509.CertificateBuilder()
        .subject_name(ca_name)
        .issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=VALID_DAYS))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False
        )
        .sign(ca_key, hashes.SHA256())
    )
    leaf = (
        x509.CertificateBuilder()
        .subject_name(_name(LOOPBACK))
        .issuer_name(ca_name)
        .public_key(leaf_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=VALID_DAYS))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ip_address(LOOPBACK))]), critical=False
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False
        )
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(leaf_key.public_key()), critical=False
        )
        .sign(ca_key, hashes.SHA256())
    )
    pem = serialization.Encoding.PEM
    return Certificate(
        ca_pem=ca.public_bytes(pem),
        chain_pem=leaf.public_bytes(pem),
        key_pem=leaf_key.private_bytes(
            pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        ),
    )


def build_commit(
    files: Mapping[str, bytes], parents: Sequence[str] = (), message: str = "commit"
) -> FixtureCommit:
    """Build one commit and the pack of its tree and blobs, as a depth-one fetch returns them."""
    objects: list[tuple[str, bytes]] = []

    def tree_of(prefix: str) -> str:
        entries: dict[str, tuple[str, str]] = {}
        for path, content in files.items():
            if not path.startswith(prefix):
                continue
            name, _, rest = path[len(prefix) :].partition("/")
            if rest:
                entries[name] = (TREE_MODE, tree_of(f"{prefix}{name}/"))
            else:
                objects.append(("blob", content))
                entries[name] = (FILE_MODE, object_id("blob", content))
        data = tree_data(sorted((mode, name, oid) for name, (mode, oid) in entries.items()))
        objects.append(("tree", data))
        return object_id("tree", data)

    data = commit_data(tree_of(""), parents, message)
    objects.append(("commit", data))
    return FixtureCommit(object_id("commit", data), pack_of(objects))


@dataclass
class RepositoryState:
    commits: dict[str, FixtureCommit] = field(default_factory=dict)
    branches: dict[str, str] = field(default_factory=dict)
    requests: list[tuple[str, str]] = field(default_factory=list)


class _Handler(BaseHTTPRequestHandler):
    server: "_Server"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send(self, status: int, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parts = urlsplit(self.path)
        state = self.server.state
        state.requests.append(("GET", parts.path))
        if (
            not parts.path.endswith("/info/refs")
            or parts.query != SERVICE_QUERY
            or self.headers.get("Git-Protocol") != "version=2"
        ):
            self._send(404, "text/plain", b"")
            return
        self._send(200, ADVERTISEMENT_TYPE, advertisement_v2())

    def do_POST(self) -> None:
        state = self.server.state
        state.requests.append(("POST", urlsplit(self.path).path))
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        lines = [
            packet.payload.decode().removesuffix("\n")
            for packet in pktline.parse_packets(body, max_packets=1000)
            if isinstance(packet, Data)
        ]
        if "command=ls-refs" in lines:
            prefixes = [
                line.removeprefix("ref-prefix ") for line in lines if line.startswith("ref-prefix ")
            ]
            refs = [
                f"{commit} refs/heads/{name}"
                for name, commit in state.branches.items()
                if any(f"refs/heads/{name}".startswith(prefix) for prefix in prefixes)
            ]
            self._send(200, RESULT_TYPE, ls_refs_reply(refs))
            return
        wanted = next(
            (line.removeprefix("want ") for line in lines if line.startswith("want ")), ""
        )
        commit = state.commits.get(wanted)
        reply = (
            not_our_ref_reply(wanted) if commit is None else fetch_reply_v2(commit.id, commit.pack)
        )
        self._send(200, RESULT_TYPE, reply)


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, state: RepositoryState, context: ssl.SSLContext) -> None:
        super().__init__((LOOPBACK, 0), _Handler)
        self.state = state
        self.socket = context.wrap_socket(self.socket, server_side=True)


class GitFixtureServer:
    """An HTTPS Git server on a loopback port; `trust` accepts its certificate."""

    def __init__(self, directory: Path) -> None:
        certificate = make_certificate()
        chain, key = directory / "git-fixture.pem", directory / "git-fixture.key"
        chain.write_bytes(certificate.chain_pem)
        key.write_bytes(certificate.key_pem)
        key.chmod(0o600)
        server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        server_context.load_cert_chain(chain, key)
        self.state = RepositoryState()
        self.trust = ssl.create_default_context(cadata=certificate.ca_pem.decode("ascii"))
        self._server = _Server(self.state, server_context)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def port(self) -> int:
        return int(self._server.server_address[1])

    def url(self, repository: str = "team/project.git") -> str:
        return f"https://{LOOPBACK}:{self.port}/{repository}"

    def commit(
        self, files: Mapping[str, bytes], *, parents: Sequence[str] = (), message: str = "commit"
    ) -> str:
        built = build_commit(files, parents, message)
        self.state.commits[built.id] = built
        return built.id

    def point_branch(self, name: str, commit: str) -> None:
        self.state.branches[name] = commit

    def start(self) -> Self:
        self._thread.start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=10)
