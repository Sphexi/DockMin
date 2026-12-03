import asyncio
import base64
import ssl
from typing import Any

import httpx
import pytest

from app.git_remote.errors import GitFailure
from app.git_remote.spec import GitSourceSpec
from app.git_remote.transport import MAX_REDIRECTS, GitHttp
from app.net_transport import policy_transport
from tests.git_remote.transcripts import (
    OTHER_ORIGIN_URL,
    REPO_URL,
    TOKEN,
    TRUST,
    Script,
    advertisement_response,
    redirect_response,
    result_response,
)
from tests.test_netpolicy import resolving_to

DISCOVERY = "https://git.example.test/team/project.git/info/refs?service=git-upload-pack"
MOVED_DISCOVERY = "https://git.example.test/moved/project.git/info/refs?service=git-upload-pack"
OTHER_DISCOVERY = "https://mirror.example.test/team/project.git/info/refs?service=git-upload-pack"
CAP = 64
TIMEOUT = 5.0
SHORT_TIMEOUT = 0.05


def spec(url: str = REPO_URL, *, username: str | None = None, token: str | None = None) -> Any:
    return GitSourceSpec(url, "branch", "main", username, token)


async def discover(script: Script, source: GitSourceSpec, *, cap: int = CAP) -> tuple[GitHttp, Any]:
    async with GitHttp(source, trust=TRUST, transport_factory=script.factory()) as http:
        reply = await http.discover(headers={"Accept": "x"}, max_bytes=cap, timeout=TIMEOUT)
        return http, reply


async def refused_with(script: Script, source: GitSourceSpec, **kwargs: Any) -> str:
    with pytest.raises(GitFailure) as raised:
        await discover(script, source, **kwargs)
    return raised.value.code


def ok(body: bytes = b"ok") -> httpx.Response:
    return advertisement_response(body)


async def test_discovery_requests_the_service_document_with_the_fixed_headers() -> None:
    script = Script([ok()])

    _, reply = await discover(script, spec())

    [request] = script.requests
    assert str(request.url) == DISCOVERY
    assert request.headers["user-agent"] == "git/dockmin"
    assert request.headers["accept-encoding"] == "identity"
    assert request.headers["accept"] == "x"
    assert "authorization" not in request.headers
    assert reply.body == b"ok"


async def test_a_trailing_slash_on_the_repository_address_is_dropped() -> None:
    script = Script([ok()])

    await discover(script, spec(REPO_URL + "/"))

    assert str(script.requests[0].url) == DISCOVERY


@pytest.mark.parametrize(
    ("username", "user_sent"), [(None, "git"), ("deploy", "deploy")], ids=["token-only", "named"]
)
async def test_a_token_is_sent_as_basic_auth_to_the_sources_origin(
    username: str | None, user_sent: str
) -> None:
    script = Script([ok()])

    await discover(script, spec(username=username, token=TOKEN))

    expected = base64.b64encode(f"{user_sent}:{TOKEN}".encode()).decode()
    assert script.requests[0].headers["authorization"] == f"Basic {expected}"


async def test_a_user_name_without_a_token_sends_no_credential() -> None:
    script = Script([ok()])

    await discover(script, spec(username="deploy"))

    assert "authorization" not in script.requests[0].headers


@pytest.mark.parametrize(
    ("url", "code"),
    [
        ("http://git.example.test/a.git", "git_not_https"),
        ("ssh://git.example.test/a.git", "git_not_https"),
        ("https:///a.git", "git_not_https"),
        ("https://git.example.test:99999/a.git", "git_not_https"),
        ("https://user@git.example.test/a.git", "git_userinfo_refused"),
        ("https://user:pw@git.example.test/a.git", "git_userinfo_refused"),
    ],
)
def test_an_address_that_is_not_plain_https_is_refused_before_any_request(
    url: str, code: str
) -> None:
    with pytest.raises(GitFailure) as raised:
        GitHttp(spec(url), trust=TRUST)

    assert raised.value.code == code


async def test_a_same_origin_redirect_is_followed_and_moves_the_repository_address() -> None:
    script = Script([redirect_response(MOVED_DISCOVERY), ok()])

    http, _ = await discover(script, spec(token=TOKEN))

    assert [str(r.url) for r in script.requests] == [DISCOVERY, MOVED_DISCOVERY]
    assert http.base_url == "https://git.example.test/moved/project.git"
    assert all("authorization" in r.headers for r in script.requests)


async def test_exactly_three_redirects_are_followed() -> None:
    hops = [redirect_response(MOVED_DISCOVERY) for _ in range(MAX_REDIRECTS)]
    script = Script([*hops, ok()])

    await discover(script, spec())

    assert len(script.requests) == MAX_REDIRECTS + 1


async def test_a_fourth_redirect_is_refused() -> None:
    script = Script([redirect_response(MOVED_DISCOVERY) for _ in range(MAX_REDIRECTS + 1)])

    assert await refused_with(script, spec()) == "git_too_many_redirects"


async def test_a_cross_origin_redirect_is_followed_without_a_credential() -> None:
    script = Script([redirect_response(OTHER_DISCOVERY), ok()])

    http, _ = await discover(script, spec())

    assert str(script.requests[1].url) == OTHER_DISCOVERY
    assert http.base_url == OTHER_ORIGIN_URL


async def test_a_cross_origin_redirect_is_refused_while_a_credential_is_set() -> None:
    script = Script([redirect_response(OTHER_DISCOVERY), ok()])

    assert await refused_with(script, spec(token=TOKEN)) == "git_redirect_refused"
    assert len(script.requests) == 1


@pytest.mark.parametrize(
    "location",
    [
        "http://git.example.test/moved/project.git/info/refs?service=git-upload-pack",
        "https://user@git.example.test/moved/project.git/info/refs?service=git-upload-pack",
        "https://git.example.test/elsewhere",
        "https://git.example.test/moved/project.git/info/refs?service=git-receive-pack",
        "https://git.example.test/moved/project.git/info/refs?x=service=git-upload-pack",
        "",
    ],
    ids=[
        "downgrade",
        "userinfo",
        "not-the-service-document",
        "receive-pack",
        "no-service",
        "empty",
    ],
)
async def test_a_redirect_that_leaves_https_or_the_service_document_is_refused(
    location: str,
) -> None:
    script = Script([redirect_response(location)])

    assert await refused_with(script, spec()) == "git_redirect_refused"


@pytest.mark.parametrize(
    "location",
    [
        f"{MOVED_DISCOVERY}&extra=1",
        "https://git.example.test/moved/project.git/info/refs?extra=1&service=git-upload-pack",
    ],
    ids=["extra-after", "extra-before"],
)
async def test_a_redirect_with_more_query_parameters_moves_the_address_without_them(
    location: str,
) -> None:
    script = Script([redirect_response(location), ok()])

    http, _ = await discover(script, spec())

    assert http.base_url == "https://git.example.test/moved/project.git"


async def test_a_post_that_is_redirected_is_refused() -> None:
    script = Script([redirect_response(MOVED_DISCOVERY, 307)])

    async with GitHttp(spec(), trust=TRUST, transport_factory=script.factory()) as http:
        with pytest.raises(GitFailure) as raised:
            await http.post(b"x", headers={}, max_bytes=CAP, timeout=TIMEOUT)

    assert raised.value.code == "git_redirect_refused"


async def test_a_post_goes_to_the_upload_pack_service_of_the_moved_address() -> None:
    script = Script([redirect_response(MOVED_DISCOVERY), ok(), result_response(b"done")])

    async with GitHttp(spec(), trust=TRUST, transport_factory=script.factory()) as http:
        await http.discover(headers={}, max_bytes=CAP, timeout=TIMEOUT)
        reply = await http.post(b"body", headers={"X": "y"}, max_bytes=CAP, timeout=TIMEOUT)

    post = script.requests[-1]
    assert (post.method, str(post.url)) == (
        "POST",
        "https://git.example.test/moved/project.git/git-upload-pack",
    )
    assert post.content == b"body"
    assert reply.content_type == "application/x-git-upload-pack-result"


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (401, "git_auth_failed"),
        (403, "git_auth_failed"),
        (404, "git_repository_not_found"),
        (500, "git_status"),
        (204, "git_status"),
    ],
)
async def test_a_failing_status_maps_to_a_fixed_code(status: int, code: str) -> None:
    script = Script([httpx.Response(status)])

    assert await refused_with(script, spec()) == code


async def test_a_reply_declaring_more_than_the_cap_is_refused() -> None:
    script = Script([httpx.Response(200, content=b"x" * (CAP + 1))])

    assert await refused_with(script, spec()) == "git_too_large"


async def test_a_reply_that_streams_past_the_cap_without_declaring_it_is_refused() -> None:
    async def chunks() -> Any:
        for _ in range(CAP // 8 + 2):
            yield b"x" * 8

    script = Script([httpx.Response(200, content=chunks())])

    assert await refused_with(script, spec()) == "git_too_large"


async def test_a_reply_exactly_at_the_cap_is_accepted() -> None:
    script = Script([ok(b"x" * CAP)])

    _, reply = await discover(script, spec())

    assert len(reply.body) == CAP


async def test_a_compressed_reply_is_refused() -> None:
    script = Script([httpx.Response(200, content=b"x", headers={"content-encoding": "gzip"})])

    assert await refused_with(script, spec()) == "git_invalid_response"


async def test_a_server_that_does_not_answer_in_time_is_a_timeout() -> None:
    async def never(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(10)
        return httpx.Response(200)

    async with GitHttp(
        spec(), trust=TRUST, transport_factory=lambda: httpx.MockTransport(never)
    ) as http:
        with pytest.raises(GitFailure) as raised:
            await http.discover(headers={}, max_bytes=CAP, timeout=SHORT_TIMEOUT)

    assert raised.value.code == "git_timeout"


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (httpx.ConnectError("refused"), "git_network"),
        (httpx.ReadError("reset"), "git_network"),
        (OSError("unreachable"), "git_network"),
    ],
)
async def test_a_transport_error_maps_to_the_network_code(error: Exception, code: str) -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        raise error

    script = Script([fail])

    assert await refused_with(script, spec()) == code


async def test_a_certificate_failure_maps_to_the_tls_code_through_the_cause_chain() -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("handshake") from ssl.SSLCertVerificationError("bad")

    script = Script([fail])

    assert await refused_with(script, spec()) == "git_tls"


async def test_a_name_that_resolves_to_an_internal_address_is_an_address_refusal() -> None:
    def factory() -> httpx.AsyncBaseTransport:
        return policy_transport(verify=False, resolver=resolving_to("127.0.0.1"))

    with pytest.raises(GitFailure) as raised:
        async with GitHttp(spec(), trust=TRUST, transport_factory=factory) as http:
            await http.discover(headers={}, max_bytes=CAP, timeout=TIMEOUT)

    assert raised.value.code == "git_address_refused"


async def test_a_failure_never_carries_the_token_or_the_remote_text() -> None:
    script = Script([httpx.Response(500, content=b"remote says " + TOKEN.encode())])

    with pytest.raises(GitFailure) as raised:
        await discover(script, spec(token=TOKEN))

    assert TOKEN not in str(raised.value) + repr(raised.value)
    assert "remote says" not in str(raised.value)


def test_the_spec_repr_never_shows_the_token() -> None:
    assert TOKEN not in repr(spec(token=TOKEN))
