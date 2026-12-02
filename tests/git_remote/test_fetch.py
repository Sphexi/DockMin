import random

import httpx
import pytest

from app.git_remote import pktline, smart_http
from app.git_remote.errors import GitFailure
from app.git_remote.smart_http import Advertisement, extract_pack, fetch_pack, parse_advertisement
from app.git_remote.spec import GitSourceSpec
from app.git_remote.transport import GitHttp
from tests.git_remote.transcripts import (
    OID_MAIN,
    REPO_URL,
    TRUST,
    V0_CAPABILITIES,
    Script,
    advertisement_v0,
    advertisement_v2,
    build_repo,
    fetch_reply_v0,
    fetch_reply_v2,
    result_response,
    sideband,
)

SPEC = GitSourceSpec(REPO_URL, "branch", "main")
REPO = build_repo({"compose.yaml": b"services: {}\n"})
V2_FETCH_REQUEST = (
    b"0012command=fetch\n0016agent=git/dockmin\n0001"
    b"0032want 1111111111111111111111111111111111111111\n"
    b"000ddeepen 1\n0010no-progress\n000eofs-delta\n"
    b"001dfilter blob:limit=262144\n0009done\n0000"
)
V0_FETCH_REQUEST = (
    b"006fwant 1111111111111111111111111111111111111111 "
    b"side-band-64k no-progress ofs-delta agent=git/dockmin filter\n"
    b"000ddeepen 1\n001dfilter blob:limit=262144\n00000009done\n"
)
LIMIT = 1024
SEED = 7
PACK_NOISE_BYTES = 200_000


def code_of(action: object) -> str:
    with pytest.raises(GitFailure) as raised:
        action()  # type: ignore[operator]
    return raised.value.code


async def run_fetch(
    advertisement: Advertisement, reply: httpx.Response, *, pinned: bool = False
) -> tuple[bytes, Script]:
    script = Script([reply])
    async with GitHttp(SPEC, trust=TRUST, transport_factory=script.factory()) as http:
        pack = await fetch_pack(http, advertisement, OID_MAIN, pinned=pinned)
    return pack, script


def v2() -> Advertisement:
    return parse_advertisement(advertisement_v2())


def v0(capabilities: str = V0_CAPABILITIES) -> Advertisement:
    return parse_advertisement(
        advertisement_v0({"refs/heads/main": OID_MAIN}, capabilities=capabilities)
    )


async def test_a_version_two_fetch_sends_the_depth_one_blob_limited_request() -> None:
    pack, script = await run_fetch(v2(), result_response(fetch_reply_v2(OID_MAIN, REPO.pack)))

    [request] = script.requests
    assert request.content == V2_FETCH_REQUEST
    assert request.headers["git-protocol"] == "version=2"
    assert pack == REPO.pack


async def test_the_blob_filter_is_left_out_when_the_server_does_not_advertise_it() -> None:
    advertisement = parse_advertisement(
        advertisement_v2(["ls-refs", "fetch=shallow", "object-format=sha1"])
    )

    _, script = await run_fetch(advertisement, result_response(fetch_reply_v2(OID_MAIN, REPO.pack)))

    assert b"filter" not in script.requests[0].content


async def test_a_version_zero_fetch_sends_the_advertised_capabilities_and_no_protocol_header() -> (
    None
):
    pack, script = await run_fetch(v0(), result_response(fetch_reply_v0(OID_MAIN, REPO.pack)))

    [request] = script.requests
    assert request.content == V0_FETCH_REQUEST
    assert "git-protocol" not in request.headers
    assert pack == REPO.pack


async def test_a_pack_larger_than_one_band_packet_is_joined_in_order() -> None:
    noise = random.Random(SEED).randbytes(PACK_NOISE_BYTES)
    big = build_repo({"a.txt": noise})

    pack, _ = await run_fetch(v2(), result_response(fetch_reply_v2(OID_MAIN, big.pack)))

    assert pack == big.pack
    assert len(pack) > 2 * pktline.MAX_PAYLOAD


@pytest.mark.parametrize(
    "advertisement",
    [
        parse_advertisement(advertisement_v2(["ls-refs", "fetch=filter"])),
        v0("side-band-64k ofs-delta"),
        v0("shallow ofs-delta"),
    ],
    ids=["v2-without-shallow", "v0-without-shallow", "v0-without-side-band"],
)
async def test_a_server_that_cannot_serve_a_shallow_side_band_fetch_is_unsupported(
    advertisement: Advertisement,
) -> None:
    script = Script([])
    async with GitHttp(SPEC, trust=TRUST, transport_factory=script.factory()) as http:
        with pytest.raises(GitFailure) as raised:
            await fetch_pack(http, advertisement, OID_MAIN, pinned=False)

    assert raised.value.code == "git_protocol_unsupported"
    assert script.requests == []


def test_progress_on_channel_two_is_dropped_and_channel_one_is_the_pack() -> None:
    body = sideband(b"PACKdata") + pktline.FLUSH_PACKET

    assert extract_pack(body, refusal="git_remote_error", limit=LIMIT) == b"PACKdata"


@pytest.mark.parametrize(
    ("body", "code"),
    [
        (pktline.encode(b"\x03denied"), "git_remote_error"),
        (pktline.encode(b"\x01PACK") + pktline.encode(b"\x03late"), "git_remote_error"),
        (pktline.encode(b"ERR some text"), "git_remote_error"),
        (pktline.encode(b"ERR"), "git_remote_error"),
        (pktline.encode_line("packfile") + pktline.encode(b"\x03x"), "git_remote_error"),
        (pktline.encode_line("NAK") + pktline.FLUSH_PACKET, "git_invalid_response"),
        (b"", "git_invalid_response"),
        (pktline.encode(b"\x01PACK")[:-2], "git_invalid_response"),
        (pktline.encode(b"\x01PACK") + pktline.encode(b"text"), "git_invalid_response"),
        (pktline.encode(b"\x05x"), "git_invalid_response"),
        (pktline.encode(b"\x01" + b"x" * (LIMIT + 1)), "git_too_large"),
    ],
    ids=[
        "channel-three",
        "channel-three-after-pack",
        "err-line",
        "bare-err",
        "channel-three-after-header",
        "no-pack",
        "empty",
        "truncated",
        "text-after-pack",
        "unknown-channel",
        "over-limit",
    ],
)
def test_a_fetch_reply_that_carries_no_usable_pack_maps_to_a_fixed_code(
    body: bytes, code: str
) -> None:
    assert code_of(lambda: extract_pack(body, refusal="git_remote_error", limit=LIMIT)) == code


def test_a_reply_of_more_packets_than_the_cap_is_refused_before_framing_completes() -> None:
    cap = 8
    body = pktline.encode(b"\x02") * cap + sideband(b"PACK", progress=False)

    assert (
        code_of(
            lambda: extract_pack(body, refusal="git_remote_error", limit=LIMIT, max_packets=cap)
        )
        == "git_invalid_response"
    )


def test_a_reply_at_the_packet_cap_is_framed() -> None:
    body = sideband(b"PACK", progress=False) + pktline.FLUSH_PACKET

    assert extract_pack(body, refusal="git_remote_error", limit=LIMIT, max_packets=2) == b"PACK"


async def test_a_failing_status_on_a_fetch_is_the_status_code() -> None:
    script = Script([httpx.Response(500)])
    async with GitHttp(SPEC, trust=TRUST, transport_factory=script.factory()) as http:
        with pytest.raises(GitFailure) as raised:
            await fetch_pack(http, v2(), OID_MAIN, pinned=False)

    assert raised.value.code == "git_status"


async def test_a_fetch_reply_over_the_wire_cap_is_too_large() -> None:
    script = Script([httpx.Response(200, content=b"0" * (smart_http.FETCH_REPLY_BYTES + 1))])
    async with GitHttp(SPEC, trust=TRUST, transport_factory=script.factory()) as http:
        with pytest.raises(GitFailure) as raised:
            await fetch_pack(http, v2(), OID_MAIN, pinned=False)

    assert raised.value.code == "git_too_large"
