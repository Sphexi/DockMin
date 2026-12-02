"""Recorded smart-HTTP exchanges as pure builders, replayed through httpx.MockTransport."""

import ssl
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

import httpx

from app.git_remote import pktline
from app.git_remote.transport import TransportFactory
from tests.git_remote.pack_builder import commit_data, object_id, pack_of, tag_data, tree_data

ADVERTISEMENT_TYPE = "application/x-git-upload-pack-advertisement"
RESULT_TYPE = "application/x-git-upload-pack-result"

OID_MAIN = "1" * 40
OID_TAG_OBJECT = "2" * 40
OID_TAG_COMMIT = "3" * 40
OID_OTHER = "4" * 40

REPO_URL = "https://git.example.test/team/project.git"
OTHER_ORIGIN_URL = "https://mirror.example.test/team/project.git"
TOKEN = "tok-secret-value"

TRUST = ssl.create_default_context()

type Handler = Callable[[httpx.Request], httpx.Response | None]


def advertisement_v2(capabilities: Sequence[str] | None = None) -> bytes:
    lines = capabilities or [
        "agent=git/2.45.0",
        "ls-refs=unborn",
        "fetch=shallow wait-for-done filter",
        "server-option",
        "object-format=sha1",
    ]
    return (
        pktline.encode_line("version 2")
        + b"".join(pktline.encode_line(line) for line in lines)
        + pktline.FLUSH_PACKET
    )


def advertisement_v0(
    refs: Mapping[str, str],
    *,
    capabilities: str = "multi_ack side-band-64k ofs-delta object-format=sha1 agent=git/2.45.0",
    symrefs: Mapping[str, str] | None = None,
    service_header: bool = True,
) -> bytes:
    head = [pktline.encode_line("# service=git-upload-pack"), pktline.FLUSH_PACKET]
    advertised = " ".join(
        [capabilities, *(f"symref={source}:{target}" for source, target in (symrefs or {}).items())]
    )
    entries = list(refs.items()) or [("capabilities^{}", "0" * 40)]
    body: list[bytes] = []
    for index, (name, oid) in enumerate(entries):
        suffix = f"\0{advertised}" if index == 0 else ""
        body.append(pktline.encode(f"{oid} {name}{suffix}\n".encode()))
    return (b"".join(head) if service_header else b"") + b"".join(body) + pktline.FLUSH_PACKET


def ls_refs_reply(lines: Sequence[str]) -> bytes:
    return b"".join(pktline.encode_line(line) for line in lines) + pktline.FLUSH_PACKET


def advertisement_response(body: bytes, content_type: str = ADVERTISEMENT_TYPE) -> httpx.Response:
    return httpx.Response(200, content=body, headers={"content-type": content_type})


def result_response(body: bytes, content_type: str = RESULT_TYPE) -> httpx.Response:
    return httpx.Response(200, content=body, headers={"content-type": content_type})


def redirect_response(location: str, status: int = 301) -> httpx.Response:
    return httpx.Response(status, headers={"location": location})


@dataclass
class Script:
    """Answers each request from a queue and records every request it saw."""

    responses: list[httpx.Response | Handler]
    requests: list[httpx.Request] = field(default_factory=list)

    def factory(self) -> TransportFactory:
        return lambda: httpx.MockTransport(self._answer)

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        step = self.responses.pop(0)
        if isinstance(step, httpx.Response):
            return unread(step)
        answer = step(request)
        assert answer is not None
        return unread(answer)


def unread(response: httpx.Response) -> httpx.Response:
    """Return the response with its body still unread, as a network transport delivers it."""
    try:
        content = response.content
    except httpx.ResponseNotRead:
        return response
    return httpx.Response(
        response.status_code, headers=response.headers, stream=httpx.ByteStream(content)
    )


V0_CAPABILITIES = (
    "multi_ack side-band-64k ofs-delta no-progress shallow filter "
    "allow-tip-sha1-in-want allow-reachable-sha1-in-want object-format=sha1 agent=git/2.45.0"
)
V0_CAPABILITIES_NO_REACHABLE = V0_CAPABILITIES.replace("allow-reachable-sha1-in-want ", "")
MAX_BAND_DATA = pktline.MAX_PAYLOAD - 1
FILE_MODE = "100644"
TREE_MODE = "40000"


@dataclass(frozen=True)
class Repo:
    commit: str
    tree: str
    pack: bytes
    tag: str | None = None


def build_repo(
    files: Mapping[str, bytes | tuple[str, bytes | str]],
    *,
    omit: Sequence[str] = (),
    tagged: bool = False,
) -> Repo:
    """Build a one-commit repository; a tuple value is (mode, content or submodule id).

    With `tagged`, the pack also holds an annotated tag object pointing at the commit.
    """
    objects: list[tuple[str, bytes]] = []

    def blob(content: bytes, path: str) -> str:
        oid = object_id("blob", content)
        if path not in omit:
            objects.append(("blob", content))
        return oid

    def tree_of(prefix: str) -> str:
        entries: dict[str, tuple[str, str]] = {}
        for path, value in files.items():
            if not path.startswith(prefix):
                continue
            name, _, rest = path[len(prefix) :].partition("/")
            if rest:
                entries[name] = (TREE_MODE, tree_of(f"{prefix}{name}/"))
            elif isinstance(value, tuple) and value[0] == "160000":
                assert isinstance(value[1], str)
                entries[name] = ("160000", value[1])
            else:
                mode, content = value if isinstance(value, tuple) else (FILE_MODE, value)
                assert isinstance(content, bytes)
                entries[name] = (mode, blob(content, path))
        data = tree_data(sorted((mode, name, oid) for name, (mode, oid) in entries.items()))
        objects.append(("tree", data))
        return object_id("tree", data)

    root = tree_of("")
    commit = commit_data(root)
    objects.append(("commit", commit))
    commit_oid = object_id("commit", commit)
    tag_oid = None
    if tagged:
        tag = tag_data(commit_oid, "commit")
        objects.append(("tag", tag))
        tag_oid = object_id("tag", tag)
    return Repo(commit_oid, root, pack_of(objects), tag_oid)


def sideband(pack: bytes, *, progress: bool = True) -> bytes:
    out = pktline.encode(b"\x02Enumerating objects") if progress else b""
    for start in range(0, len(pack), MAX_BAND_DATA):
        out += pktline.encode(b"\x01" + pack[start : start + MAX_BAND_DATA])
    return out


def fetch_reply_v2(commit: str, pack: bytes) -> bytes:
    return (
        pktline.encode_line("shallow-info")
        + pktline.encode_line(f"shallow {commit}")
        + pktline.DELIM_PACKET
        + pktline.encode_line("packfile")
        + sideband(pack)
        + pktline.FLUSH_PACKET
    )


def fetch_reply_v0(commit: str, pack: bytes) -> bytes:
    return (
        pktline.encode_line(f"shallow {commit}")
        + pktline.FLUSH_PACKET
        + pktline.encode_line("NAK")
        + sideband(pack)
        + pktline.FLUSH_PACKET
    )


def not_our_ref_reply(oid: str) -> bytes:
    """The observed refusal: one ERR line as the whole body, with no flush and no newline."""
    return pktline.encode(f"ERR upload-pack: not our ref {oid}".encode())
