import httpx
import pytest

from app.git_remote import pktline
from app.git_remote.client import GitRemote
from app.git_remote.errors import GitFailure
from app.git_remote.spec import GitSourceSpec
from tests.git_remote.transcripts import (
    OID_OTHER,
    REPO_URL,
    TRUST,
    V0_CAPABILITIES,
    V0_CAPABILITIES_NO_REACHABLE,
    Script,
    advertisement_response,
    advertisement_v0,
    advertisement_v2,
    build_repo,
    fetch_reply_v0,
    fetch_reply_v2,
    not_our_ref_reply,
    result_response,
)

FILES = {"compose.yaml": b"services: {}\n"}
REPO = build_repo(FILES)
PIN = REPO.commit
SPEC = GitSourceSpec(REPO_URL, "commit", PIN)
V2_ADVERT = advertisement_response(advertisement_v2())


def v0_advert(capabilities: str, refs: dict[str, str] | None = None) -> httpx.Response:
    return advertisement_response(
        advertisement_v0(refs or {"refs/heads/main": OID_OTHER}, capabilities=capabilities)
    )


def remote(script: Script) -> GitRemote:
    return GitRemote(trust=TRUST, transport_factory=script.factory())


async def failure_of(script: Script) -> str:
    with pytest.raises(GitFailure) as raised:
        await remote(script).read_files(SPEC, PIN, ["compose.yaml"])
    return raised.value.code


async def test_resolving_a_pinned_commit_returns_the_pin_without_a_request() -> None:
    script = Script([])

    assert await remote(script).resolve_ref(SPEC) == PIN
    assert script.requests == []


async def test_a_version_two_pinned_fetch_sends_no_ls_refs_and_wants_the_pin() -> None:
    script = Script([V2_ADVERT, result_response(fetch_reply_v2(PIN, REPO.pack))])

    fetched = await remote(script).read_files(SPEC, PIN, ["compose.yaml"])

    assert [r.method for r in script.requests] == ["GET", "POST"]
    assert b"ls-refs" not in script.requests[1].content
    assert f"want {PIN}\n".encode() in script.requests[1].content
    assert fetched.files == {"compose.yaml": FILES["compose.yaml"]}
    assert fetched.commit == PIN


async def test_a_version_two_pinned_fetch_wants_the_pin_whatever_the_server_advertises() -> None:
    bare = advertisement_response(advertisement_v2(["ls-refs", "fetch=shallow"]))
    script = Script([bare, result_response(fetch_reply_v2(PIN, REPO.pack))])

    await remote(script).read_files(SPEC, PIN, [])

    assert len(script.requests) == 2


@pytest.mark.parametrize(
    "body",
    [
        not_our_ref_reply(PIN),
        pktline.encode_line("shallow-info") + pktline.DELIM_PACKET + not_our_ref_reply(PIN),
        pktline.encode_line("packfile") + not_our_ref_reply(PIN),
        pktline.encode_line("shallow-info")
        + pktline.encode_line("shallow x")
        + not_our_ref_reply(PIN),
        pktline.encode(b"ERR upload-pack: not our ref") + pktline.FLUSH_PACKET,
        pktline.encode_line("packfile") + pktline.encode(b"\x03refused"),
    ],
    ids=[
        "whole-body",
        "after-shallow-info",
        "after-header",
        "after-lines",
        "with-flush",
        "channel-three",
    ],
)
async def test_a_refusal_before_the_first_pack_byte_is_commit_not_fetchable(body: bytes) -> None:
    script = Script([V2_ADVERT, result_response(body)])

    assert await failure_of(script) == "git_commit_not_fetchable"


async def test_the_observed_refusal_body_is_one_pkt_line_with_no_flush_or_newline() -> None:
    body = not_our_ref_reply(PIN)

    assert body == f"0049ERR upload-pack: not our ref {PIN}".encode()
    assert len(body) == 0x49


async def test_a_channel_three_message_after_pack_data_stays_a_remote_error() -> None:
    body = pktline.encode_line("packfile") + pktline.encode(b"\x01PACK") + pktline.encode(b"\x03x")
    script = Script([V2_ADVERT, result_response(body)])

    assert await failure_of(script) == "git_remote_error"


@pytest.mark.parametrize("status", [404, 500, 502])
async def test_a_non_success_status_on_the_fetch_request_is_commit_not_fetchable(
    status: int,
) -> None:
    script = Script([V2_ADVERT, httpx.Response(status)])

    assert await failure_of(script) == "git_commit_not_fetchable"


async def test_an_authentication_failure_on_the_fetch_request_is_not_hidden() -> None:
    script = Script([V2_ADVERT, httpx.Response(401)])

    assert await failure_of(script) == "git_auth_failed"


async def test_a_pack_whose_commit_is_not_the_pin_is_an_invalid_response() -> None:
    other = build_repo({"compose.yaml": b"services: {x: {}}\n"})
    script = Script([V2_ADVERT, result_response(fetch_reply_v2(PIN, other.pack))])

    assert await failure_of(script) == "git_invalid_response"


async def test_a_version_zero_server_is_asked_when_the_pin_is_an_advertised_ref() -> None:
    script = Script(
        [
            v0_advert(V0_CAPABILITIES_NO_REACHABLE, {"refs/heads/main": PIN}),
            result_response(fetch_reply_v0(PIN, REPO.pack)),
        ]
    )

    fetched = await remote(script).read_files(SPEC, PIN, ["compose.yaml"])

    assert fetched.files["compose.yaml"] == FILES["compose.yaml"]
    assert len(script.requests) == 2


async def test_a_version_zero_server_allowing_reachable_wants_takes_an_unadvertised_pin() -> None:
    script = Script([v0_advert(V0_CAPABILITIES), result_response(fetch_reply_v0(PIN, REPO.pack))])

    await remote(script).read_files(SPEC, PIN, ["compose.yaml"])

    assert f"want {PIN} ".encode() in script.requests[1].content


async def test_a_version_zero_server_without_reachable_wants_is_refused_before_any_fetch() -> None:
    script = Script([v0_advert(V0_CAPABILITIES_NO_REACHABLE)])

    assert await failure_of(script) == "git_commit_not_fetchable"
    assert len(script.requests) == 1


async def test_a_version_zero_server_with_only_tip_wants_is_refused_for_an_unadvertised_pin() -> (
    None
):
    script = Script([v0_advert("side-band-64k shallow allow-tip-sha1-in-want")])

    assert await failure_of(script) == "git_commit_not_fetchable"
    assert len(script.requests) == 1
