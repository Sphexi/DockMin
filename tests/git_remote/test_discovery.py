import pytest

from app.git_remote import pktline, smart_http
from app.git_remote.errors import GitFailure
from app.git_remote.smart_http import RemoteRef, discover, ls_refs, parse_advertisement, select_ref
from app.git_remote.spec import GitSourceSpec
from app.git_remote.transport import GitHttp, Reply
from tests.git_remote.transcripts import (
    OID_MAIN,
    OID_OTHER,
    OID_TAG_COMMIT,
    OID_TAG_OBJECT,
    REPO_URL,
    TRUST,
    Script,
    advertisement_response,
    advertisement_v0,
    advertisement_v2,
    ls_refs_reply,
    redirect_response,
    result_response,
)

SPEC = GitSourceSpec(REPO_URL, "branch", "main")
LS_REFS_REQUEST = (
    b"0014command=ls-refs\n"
    b"0016agent=git/dockmin\n"
    b"0001"
    b"0009peel\n"
    b"000csymrefs\n"
    b"001fref-prefix refs/heads/main\n"
    b"0000"
)
UPPER_CASE_OID = "A" * 40
MOVED = "https://git.example.test/moved/project.git/info/refs?service=git-upload-pack"
V0_REFS = {
    "HEAD": OID_MAIN,
    "refs/heads/main": OID_MAIN,
    "refs/tags/v1": OID_TAG_OBJECT,
    "refs/tags/v1^{}": OID_TAG_COMMIT,
}


def failure_code(action: object) -> str:
    with pytest.raises(GitFailure) as raised:
        action()  # type: ignore[operator]
    return raised.value.code


async def run_discover(script: Script) -> smart_http.Advertisement:
    async with GitHttp(SPEC, trust=TRUST, transport_factory=script.factory()) as http:
        return await discover(http)


def test_a_version_two_advertisement_lists_its_capabilities() -> None:
    advertisement = parse_advertisement(advertisement_v2())

    assert advertisement.version == 2
    assert advertisement.supports("ls-refs")
    assert advertisement.capabilities["fetch"] == "shallow wait-for-done filter"
    assert advertisement.capabilities["object-format"] == "sha1"
    assert advertisement.refs == ()


def test_a_version_two_advertisement_may_follow_the_service_header() -> None:
    body = (
        pktline.encode_line("# service=git-upload-pack") + pktline.FLUSH_PACKET + advertisement_v2()
    )

    assert parse_advertisement(body).version == 2


def test_a_version_two_advertisement_without_ls_refs_is_unsupported() -> None:
    body = advertisement_v2(["agent=x", "fetch=shallow"])

    assert failure_code(lambda: parse_advertisement(body)) == "git_protocol_unsupported"


def test_a_version_zero_advertisement_lists_refs_peeled_tags_and_symrefs() -> None:
    body = advertisement_v0(V0_REFS, symrefs={"HEAD": "refs/heads/main"})

    advertisement = parse_advertisement(body)

    assert advertisement.version == 0
    assert advertisement.supports("side-band-64k")
    assert advertisement.refs == (
        RemoteRef("HEAD", OID_MAIN, None, "refs/heads/main"),
        RemoteRef("refs/heads/main", OID_MAIN),
        RemoteRef("refs/tags/v1", OID_TAG_OBJECT, OID_TAG_COMMIT),
    )
    assert advertisement.refs[2].target == OID_TAG_COMMIT
    assert advertisement.refs[1].target == OID_MAIN


def test_a_version_zero_advertisement_of_an_empty_repository_has_no_refs() -> None:
    advertisement = parse_advertisement(advertisement_v0({}))

    assert (advertisement.version, advertisement.refs) == (0, ())
    assert advertisement.supports("ofs-delta")


def test_a_version_zero_advertisement_keeps_capability_values() -> None:
    body = advertisement_v0(
        {"refs/heads/main": OID_MAIN}, capabilities="allow-reachable-sha1-in-want agent=x"
    )

    assert parse_advertisement(body).supports("allow-reachable-sha1-in-want")


@pytest.mark.parametrize(
    "body",
    [
        advertisement_v0({"refs/heads/main": OID_MAIN}, capabilities="object-format=sha256"),
        advertisement_v2(["ls-refs", "fetch", "object-format=sha256"]),
    ],
    ids=["v0", "v2"],
)
def test_an_object_format_other_than_sha1_is_refused(body: bytes) -> None:
    assert failure_code(lambda: parse_advertisement(body)) == "git_object_format_unsupported"


@pytest.mark.parametrize(
    "body",
    [
        b"",
        pktline.FLUSH_PACKET,
        pktline.encode_line("# service=git-upload-pack"),
        pktline.encode_line("version 2") + pktline.encode_line("ls-refs"),
        pktline.encode_line(f"{OID_MAIN} refs/heads/main"),
        pktline.encode_line("not-an-oid refs/heads/main") + pktline.FLUSH_PACKET,
        pktline.encode_line(f"{UPPER_CASE_OID} refs/heads/main") + pktline.FLUSH_PACKET,
        pktline.encode_line(f"{OID_MAIN} ") + pktline.FLUSH_PACKET,
        pktline.encode_line(f"{OID_MAIN} capabilities^{{}}") + pktline.FLUSH_PACKET,
    ],
    ids=[
        "empty",
        "flush-only",
        "header-only",
        "v2-unterminated",
        "v0-unterminated",
        "bad-oid",
        "upper-case-oid",
        "no-name",
        "capabilities-line-with-an-oid",
    ],
)
def test_a_malformed_advertisement_is_an_invalid_response(body: bytes) -> None:
    assert failure_code(lambda: parse_advertisement(body)) == "git_invalid_response"


async def test_discovery_asks_for_protocol_two_and_parses_the_answer() -> None:
    script = Script([advertisement_response(advertisement_v2())])

    advertisement = await run_discover(script)

    [request] = script.requests
    assert request.headers["git-protocol"] == "version=2"
    assert request.headers["accept"] == smart_http.ADVERTISEMENT_TYPE
    assert advertisement.version == 2


async def test_a_server_that_ignores_protocol_two_is_read_as_version_zero() -> None:
    script = Script([advertisement_response(advertisement_v0(V0_REFS))])

    assert (await run_discover(script)).version == 0


@pytest.mark.parametrize("content_type", ["text/plain", "application/octet-stream", ""])
async def test_a_dumb_http_reply_is_refused_as_an_unsupported_protocol(content_type: str) -> None:
    script = Script([advertisement_response(b"ref: refs/heads/main\n", content_type)])

    with pytest.raises(GitFailure) as raised:
        await run_discover(script)

    assert raised.value.code == "git_protocol_unsupported"


async def test_an_advertisement_over_one_mebibyte_is_refused() -> None:
    script = Script([advertisement_response(b"0" * (smart_http.MAX_REPLY_BYTES + 1))])

    with pytest.raises(GitFailure) as raised:
        await run_discover(script)

    assert raised.value.code == "git_too_large"


async def test_ls_refs_posts_the_exact_request_and_parses_peeled_and_symref_lines() -> None:
    reply = ls_refs_reply(
        [
            f"{OID_MAIN} refs/heads/main",
            f"{OID_TAG_OBJECT} refs/tags/v1 peeled:{OID_TAG_COMMIT}",
            f"{OID_OTHER} HEAD symref-target:refs/heads/main",
        ]
    )
    script = Script([advertisement_response(advertisement_v2()), result_response(reply)])

    async with GitHttp(SPEC, trust=TRUST, transport_factory=script.factory()) as http:
        await discover(http)
        refs = await ls_refs(http, prefix="refs/heads/main")

    post = script.requests[1]
    assert str(post.url) == REPO_URL + "/git-upload-pack"
    assert post.content == LS_REFS_REQUEST
    assert post.headers["git-protocol"] == "version=2"
    assert post.headers["content-type"] == smart_http.REQUEST_TYPE
    assert refs == (
        RemoteRef("refs/heads/main", OID_MAIN),
        RemoteRef("refs/tags/v1", OID_TAG_OBJECT, OID_TAG_COMMIT),
        RemoteRef("HEAD", OID_OTHER, None, "refs/heads/main"),
    )


async def test_ls_refs_follows_the_address_that_discovery_was_redirected_to() -> None:
    script = Script(
        [
            redirect_response(MOVED),
            advertisement_response(advertisement_v2()),
            result_response(ls_refs_reply([])),
        ]
    )

    async with GitHttp(SPEC, trust=TRUST, transport_factory=script.factory()) as http:
        await discover(http)
        refs = await ls_refs(http, prefix="refs/tags/v1")

    assert refs == ()
    assert (
        str(script.requests[-1].url) == "https://git.example.test/moved/project.git/git-upload-pack"
    )


@pytest.mark.parametrize(
    ("body", "content_type"),
    [
        (ls_refs_reply([f"{OID_MAIN} refs/heads/main"])[:-4], smart_http.RESULT_TYPE),
        (b"", smart_http.RESULT_TYPE),
        (ls_refs_reply(["not-an-oid refs/heads/main"]), smart_http.RESULT_TYPE),
        (ls_refs_reply([f"{OID_MAIN} refs/heads/main peeled:xyz"]), smart_http.RESULT_TYPE),
        (ls_refs_reply([f"{OID_MAIN}"]), smart_http.RESULT_TYPE),
        (pktline.DELIM_PACKET + pktline.FLUSH_PACKET, smart_http.RESULT_TYPE),
        (ls_refs_reply([]), "text/html"),
    ],
    ids=["unterminated", "empty", "bad-oid", "bad-peeled", "no-name", "delim-inside", "wrong-type"],
)
def test_a_malformed_ls_refs_reply_is_an_invalid_response(body: bytes, content_type: str) -> None:
    reply = Reply("u", content_type, body)

    assert failure_code(lambda: smart_http.parse_ls_refs(reply)) == "git_invalid_response"


@pytest.mark.parametrize("prefix", ["", "refs/heads/a\nb", "refs/heads/\x00"])
async def test_ls_refs_refuses_a_prefix_that_is_empty_or_has_control_characters(
    prefix: str,
) -> None:
    script = Script([])
    async with GitHttp(SPEC, trust=TRUST, transport_factory=script.factory()) as http:
        with pytest.raises(ValueError, match="ref prefix"):
            await ls_refs(http, prefix=prefix)

    assert script.requests == []


def test_select_ref_matches_the_full_name_of_a_branch_or_tag_exactly() -> None:
    refs = (
        RemoteRef("refs/heads/main2", OID_OTHER),
        RemoteRef("refs/heads/main", OID_MAIN),
        RemoteRef("refs/tags/main", OID_TAG_OBJECT, OID_TAG_COMMIT),
    )

    assert select_ref(refs, "branch", "main") == refs[1]
    assert select_ref(refs, "tag", "main") == refs[2]
    assert select_ref(refs, "branch", "mai") is None
    assert smart_http.ref_prefix("tag", "v1") == "refs/tags/v1"


def test_the_largest_reference_list_within_the_byte_limit_parses_and_tiny_packets_do_not() -> None:
    first = pktline.encode(b"0" * 40 + b" refs/heads/0\0agent=x\n")
    line = pktline.encode(b"0" * 40 + b" refs/a\n")
    count = (smart_http.MAX_REPLY_BYTES - len(first) - 4) // len(line)
    lines = [pktline.encode(b"0" * 40 + b" refs/%06d\n" % n) for n in range(count * 9 // 10)]

    parsed = parse_advertisement(first + b"".join(lines) + pktline.FLUSH_PACKET)

    assert len(parsed.refs) == len(lines) + 1
    with pytest.raises(GitFailure):
        parse_advertisement(b"0004" * (smart_http.MAX_REPLY_PACKETS + 1))
