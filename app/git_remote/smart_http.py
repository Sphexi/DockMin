"""Smart-HTTP discovery and ls-refs for protocol versions 2 and 0."""

import asyncio
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, Literal

from app.git_remote import pktline
from app.git_remote.errors import GitCode, GitFailure
from app.git_remote.pack import PackLimits
from app.git_remote.pktline import Data, Marker, Packet
from app.git_remote.transport import USER_AGENT, GitHttp, Reply

MAX_REPLY_BYTES: Final = 1024 * 1024
# A ref line is over 45 bytes, so the largest ref list within the byte limit is far below this.
MAX_REPLY_PACKETS: Final = 32_768
DISCOVERY_TIMEOUT: Final = 20.0
LS_REFS_TIMEOUT: Final = 20.0
FETCH_TIMEOUT: Final = 60.0
FETCH_REPLY_BYTES: Final = PackLimits().max_pack_bytes + 1024 * 1024
MAX_FETCH_PACKETS: Final = 131_072
BLOB_FILTER: Final = "blob:limit=262144"
_ERR_PREFIX: Final = b"ERR"
ADVERTISEMENT_TYPE: Final = "application/x-git-upload-pack-advertisement"
RESULT_TYPE: Final = "application/x-git-upload-pack-result"
REQUEST_TYPE: Final = "application/x-git-upload-pack-request"
SERVICE_LINE: Final = b"# service=git-upload-pack"
_OID: Final = re.compile(r"[0-9a-f]{40}")
_PEELED_SUFFIX: Final = "^{}"
_NULL_OID: Final = "0" * 40
_REF_PREFIX_KINDS: Final = {"branch": "refs/heads/", "tag": "refs/tags/"}


@dataclass(frozen=True, slots=True)
class RemoteRef:
    name: str
    oid: str
    peeled: str | None = None
    symref_target: str | None = None

    @property
    def target(self) -> str:
        """Return the object an annotated tag points at, or the ref's own object."""
        return self.peeled or self.oid


@dataclass(frozen=True, slots=True)
class Advertisement:
    version: Literal[0, 2]
    capabilities: Mapping[str, str]
    refs: tuple[RemoteRef, ...]

    def supports(self, capability: str) -> bool:
        return capability in self.capabilities


async def discover(http: GitHttp) -> Advertisement:
    """Fetch and parse the discovery document, preferring protocol version 2."""
    reply = await http.discover(
        headers={"Git-Protocol": "version=2", "Accept": ADVERTISEMENT_TYPE},
        max_bytes=MAX_REPLY_BYTES,
        timeout=DISCOVERY_TIMEOUT,
    )
    if reply.content_type != ADVERTISEMENT_TYPE:
        raise GitFailure("git_protocol_unsupported")
    return await asyncio.to_thread(parse_advertisement, reply.body)


async def ls_refs(http: GitHttp, *, prefix: str) -> tuple[RemoteRef, ...]:
    """Ask a version 2 server for the refs under one prefix, peeled, with symref targets."""
    if not prefix or any(ord(c) < 0x20 or c == "\x7f" for c in prefix):
        raise ValueError("a ref prefix is printable and not empty")
    body = (
        pktline.encode_line("command=ls-refs")
        + pktline.encode_line(f"agent={USER_AGENT}")
        + pktline.DELIM_PACKET
        + pktline.encode_line("peel")
        + pktline.encode_line("symrefs")
        + pktline.encode_line(f"ref-prefix {prefix}")
        + pktline.FLUSH_PACKET
    )
    reply = await http.post(
        body,
        headers={
            "Git-Protocol": "version=2",
            "Content-Type": REQUEST_TYPE,
            "Accept": RESULT_TYPE,
        },
        max_bytes=MAX_REPLY_BYTES,
        timeout=LS_REFS_TIMEOUT,
    )
    return await asyncio.to_thread(parse_ls_refs, reply)


def parse_ls_refs(reply: Reply) -> tuple[RemoteRef, ...]:
    """Parse an ls-refs reply: one ref per line up to the flush packet."""
    if reply.content_type != RESULT_TYPE:
        raise GitFailure("git_invalid_response")
    packets = pktline.parse_packets(reply.body, max_packets=MAX_REPLY_PACKETS)
    if not packets or packets[-1] is not Marker.FLUSH:
        raise GitFailure("git_invalid_response")
    refs: list[RemoteRef] = []
    for packet in packets[:-1]:
        if not isinstance(packet, Data):
            raise GitFailure("git_invalid_response")
        refs.append(_ls_refs_line(_text(packet.payload)))
    return tuple(refs)


def select_ref(refs: tuple[RemoteRef, ...], ref_kind: str, name: str) -> RemoteRef | None:
    """Return the branch or tag called name, or None when the server has no such ref."""
    full = _REF_PREFIX_KINDS[ref_kind] + name
    return next((ref for ref in refs if ref.name == full), None)


def ref_prefix(ref_kind: str, name: str) -> str:
    """Return the ls-refs prefix for a branch or tag."""
    return _REF_PREFIX_KINDS[ref_kind] + name


def parse_advertisement(body: bytes) -> Advertisement:
    """Parse a version 2 capability list or a version 0 ref advertisement."""
    packets = pktline.parse_packets(body, max_packets=MAX_REPLY_PACKETS)
    lines = _data_lines(packets)
    if not lines:
        raise GitFailure("git_invalid_response")
    if lines[0] == SERVICE_LINE:
        if len(packets) < 2 or packets[1] is not Marker.FLUSH:
            raise GitFailure("git_invalid_response")
        packets = packets[2:]
        lines = _data_lines(packets)
        if not lines:
            raise GitFailure("git_invalid_response")
    if lines[0] == b"version 2":
        return _parse_v2(packets)
    if lines[0] == b"version 1":
        packets = packets[1:]
    return _parse_v0(packets)


def _data_lines(packets: list[Packet]) -> list[bytes]:
    return [p.payload.removesuffix(b"\n") for p in packets if isinstance(p, Data)]


def _parse_v2(packets: list[Packet]) -> Advertisement:
    if not packets or packets[-1] is not Marker.FLUSH:
        raise GitFailure("git_invalid_response")
    capabilities: dict[str, str] = {}
    for packet in packets[1:-1]:
        if not isinstance(packet, Data):
            raise GitFailure("git_invalid_response")
        name, _, value = _text(packet.payload).partition("=")
        capabilities[name] = value
    if "ls-refs" not in capabilities or "fetch" not in capabilities:
        raise GitFailure("git_protocol_unsupported")
    _check_object_format(capabilities)
    return Advertisement(2, capabilities, ())


def _parse_v0(packets: list[Packet]) -> Advertisement:
    if not packets or packets[-1] is not Marker.FLUSH:
        raise GitFailure("git_invalid_response")
    capabilities: dict[str, str] = {}
    symrefs: dict[str, str] = {}
    oids: dict[str, str] = {}
    peeled: dict[str, str] = {}
    for index, packet in enumerate(packets[:-1]):
        if not isinstance(packet, Data):
            raise GitFailure("git_invalid_response")
        line = packet.payload.removesuffix(b"\n")
        if index == 0:
            line, _, advertised = line.partition(b"\0")
            capabilities, symrefs = _v0_capabilities(_text(advertised))
        oid, _, name = _text(line).partition(" ")
        if not _OID.fullmatch(oid) or not name or any(ord(c) < 0x20 for c in name):
            raise GitFailure("git_invalid_response")
        if name == f"capabilities{_PEELED_SUFFIX}":
            if oid != _NULL_OID:
                raise GitFailure("git_invalid_response")
        elif name.endswith(_PEELED_SUFFIX):
            peeled[name.removesuffix(_PEELED_SUFFIX)] = oid
        else:
            oids[name] = oid
    _check_object_format(capabilities)
    refs = tuple(
        RemoteRef(name, oid, peeled.get(name), symrefs.get(name)) for name, oid in oids.items()
    )
    return Advertisement(0, capabilities, refs)


def _v0_capabilities(text: str) -> tuple[dict[str, str], dict[str, str]]:
    capabilities: dict[str, str] = {}
    symrefs: dict[str, str] = {}
    for token in text.split():
        name, _, value = token.partition("=")
        if name == "symref":
            source, _, target = value.partition(":")
            symrefs[source] = target
        else:
            capabilities[name] = value
    return capabilities, symrefs


def _check_object_format(capabilities: Mapping[str, str]) -> None:
    if capabilities.get("object-format", "sha1") != "sha1":
        raise GitFailure("git_object_format_unsupported")


def _ls_refs_line(line: str) -> RemoteRef:
    oid, _, rest = line.partition(" ")
    name, *attributes = rest.split(" ")
    if not _OID.fullmatch(oid) or not name:
        raise GitFailure("git_invalid_response")
    peeled: str | None = None
    target: str | None = None
    for attribute in attributes:
        key, _, value = attribute.partition(":")
        if key == "peeled":
            if not _OID.fullmatch(value):
                raise GitFailure("git_invalid_response")
            peeled = value
        elif key == "symref-target":
            target = value
    return RemoteRef(name, oid, peeled, target)


def _text(raw: bytes) -> str:
    try:
        return raw.removesuffix(b"\n").decode("utf-8")
    except UnicodeDecodeError:
        raise GitFailure("git_invalid_response") from None


def fetch_capabilities_ok(advertisement: Advertisement) -> bool:
    """Report whether the server can serve a depth-1 fetch with side-band framing."""
    if advertisement.version == 2:
        return "shallow" in advertisement.capabilities["fetch"].split()
    return advertisement.supports("shallow") and advertisement.supports("side-band-64k")


def pin_is_requestable(advertisement: Advertisement, commit: str) -> bool:
    """Report whether a version 0 server will take a want for this commit."""
    if advertisement.version == 2:
        return True
    if advertisement.supports("allow-reachable-sha1-in-want"):
        return True
    return any(commit in (ref.oid, ref.peeled) for ref in advertisement.refs)


def fetch_request(advertisement: Advertisement, commit: str) -> bytes:
    """Build the depth-1, blob-limited fetch request for one commit."""
    if advertisement.version == 2:
        lines = [pktline.encode_line("command=fetch"), pktline.encode_line(f"agent={USER_AGENT}")]
        lines.append(pktline.DELIM_PACKET)
        lines.append(pktline.encode_line(f"want {commit}"))
        lines.append(pktline.encode_line("deepen 1"))
        lines.append(pktline.encode_line("no-progress"))
        lines.append(pktline.encode_line("ofs-delta"))
        if "filter" in advertisement.capabilities["fetch"].split():
            lines.append(pktline.encode_line(f"filter {BLOB_FILTER}"))
        lines.append(pktline.encode_line("done"))
        lines.append(pktline.FLUSH_PACKET)
        return b"".join(lines)
    wanted = [c for c in ("side-band-64k", "no-progress", "ofs-delta") if advertisement.supports(c)]
    wanted.append(f"agent={USER_AGENT}")
    filtered = advertisement.supports("filter")
    if filtered:
        wanted.append("filter")
    body = pktline.encode_line(f"want {commit} {' '.join(wanted)}") + pktline.encode_line(
        "deepen 1"
    )
    if filtered:
        body += pktline.encode_line(f"filter {BLOB_FILTER}")
    return body + pktline.FLUSH_PACKET + pktline.encode_line("done")


def extract_pack(
    body: bytes, *, refusal: GitCode, limit: int, max_packets: int = MAX_FETCH_PACKETS
) -> bytes:
    """Return the pack bytes of a fetch reply.

    An ERR line or a side-band error channel before the first pack byte raises `refusal`; one
    after it is `git_remote_error`. Side-band channel 2 is dropped unread. A reply of more than
    `max_packets` packets is `git_invalid_response`, raised while framing.
    """
    reader = pktline.PacketReader()
    pack = bytearray()
    for count, packet in enumerate(reader.feed(body), start=1):
        if count > max_packets:
            raise GitFailure("git_invalid_response")
        if not isinstance(packet, Data):
            continue
        payload = packet.payload
        if payload[:1] in (b"\x01", b"\x02", b"\x03"):
            band, chunk = pktline.split_sideband(payload)
            if band == pktline.BAND_ERROR:
                raise GitFailure("git_remote_error" if pack else refusal)
            if band == pktline.BAND_DATA:
                pack += chunk
                if len(pack) > limit:
                    raise GitFailure("git_too_large")
        elif not pack and (payload == _ERR_PREFIX or payload.startswith(_ERR_PREFIX + b" ")):
            raise GitFailure(refusal)
        elif pack:
            raise GitFailure("git_invalid_response")
    if reader.pending or not pack:
        raise GitFailure("git_invalid_response")
    return bytes(pack)


async def fetch_pack(
    http: GitHttp, advertisement: Advertisement, commit: str, *, pinned: bool
) -> bytes:
    """Fetch the depth-1 pack of one commit and return its bytes."""
    refusal: GitCode = "git_commit_not_fetchable" if pinned else "git_remote_error"
    if not fetch_capabilities_ok(advertisement):
        raise GitFailure("git_protocol_unsupported")
    if not pin_is_requestable(advertisement, commit):
        raise GitFailure(refusal)
    try:
        headers = {"Content-Type": REQUEST_TYPE, "Accept": RESULT_TYPE}
        if advertisement.version == 2:
            headers["Git-Protocol"] = "version=2"
        reply = await http.post(
            fetch_request(advertisement, commit),
            headers=headers,
            max_bytes=FETCH_REPLY_BYTES,
            timeout=FETCH_TIMEOUT,
        )
    except GitFailure as failure:
        if pinned and failure.code in ("git_status", "git_repository_not_found"):
            raise GitFailure(refusal) from None
        raise
    return await asyncio.to_thread(
        extract_pack, reply.body, refusal=refusal, limit=PackLimits().max_pack_bytes
    )
