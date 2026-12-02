import asyncio
import base64
import io

import httpx
import pytest

from app.git_remote import client as client_module
from app.git_remote.client import GitRemote
from app.git_remote.errors import GitFailure
from app.git_remote.spec import GitSourceSpec
from app.logging import REDACTED, Scrubber
from tests.git_remote.pack_builder import object_id, pack_of, tag_data
from tests.git_remote.transcripts import (
    OID_MAIN,
    OID_TAG_COMMIT,
    OID_TAG_OBJECT,
    OTHER_ORIGIN_URL,
    REPO_URL,
    TOKEN,
    TRUST,
    V0_CAPABILITIES,
    Script,
    advertisement_response,
    advertisement_v0,
    advertisement_v2,
    build_repo,
    fetch_reply_v2,
    ls_refs_reply,
    redirect_response,
    result_response,
)

LFS_POINTER = b"version https://git-lfs.github.com/spec/v1\noid sha256:00\nsize 1\n"
SUBMODULE_OID = "5" * 40
REPO = build_repo(
    {
        "compose.yaml": b"services: {}\n",
        "app/extra.env": b"A=1\n",
        "app/run.sh": ("100755", b"#!/bin/sh\n"),
        "link": ("120000", b"compose.yaml"),
        "app/link": ("120000", b"../compose.yaml"),
        "sub": ("160000", SUBMODULE_OID),
        "big.bin": b"x" * 10,
        "model.bin": LFS_POINTER,
    },
    omit=["big.bin"],
)
BRANCH = GitSourceSpec(REPO_URL, "branch", "main")
TAG = GitSourceSpec(REPO_URL, "tag", "v1")
V2_ADVERT = advertisement_response(advertisement_v2())
TIMEOUT_FOR_TEST = 0.05
OTHER_DISCOVERY = "https://mirror.example.test/team/project.git/info/refs?service=git-upload-pack"


def remote(script: Script, scrubber: Scrubber | None = None) -> GitRemote:
    return GitRemote(trust=TRUST, transport_factory=script.factory(), scrubber=scrubber)


async def code_of(awaitable: object) -> str:
    with pytest.raises(GitFailure) as raised:
        await awaitable  # type: ignore[misc]
    return raised.value.code


async def test_a_branch_resolves_through_ls_refs_with_one_prefix() -> None:
    reply = ls_refs_reply([f"{OID_MAIN} refs/heads/main", f"{OID_TAG_COMMIT} refs/heads/main2"])
    script = Script([V2_ADVERT, result_response(reply)])

    assert await remote(script).resolve_ref(BRANCH) == OID_MAIN
    assert b"ref-prefix refs/heads/main\n" in script.requests[1].content


async def test_an_annotated_tag_resolves_to_the_commit_it_peels_to() -> None:
    reply = ls_refs_reply([f"{OID_TAG_OBJECT} refs/tags/v1 peeled:{OID_TAG_COMMIT}"])
    script = Script([V2_ADVERT, result_response(reply)])

    assert await remote(script).resolve_ref(TAG) == OID_TAG_COMMIT


async def test_a_lightweight_tag_resolves_to_its_own_object() -> None:
    script = Script([V2_ADVERT, result_response(ls_refs_reply([f"{OID_MAIN} refs/tags/v1"]))])

    assert await remote(script).resolve_ref(TAG) == OID_MAIN


async def test_a_ref_the_server_does_not_have_is_not_found() -> None:
    script = Script([V2_ADVERT, result_response(ls_refs_reply([f"{OID_MAIN} refs/heads/main2"]))])

    assert await code_of(remote(script).resolve_ref(BRANCH)) == "git_ref_not_found"


async def test_a_version_zero_server_resolves_from_the_advertisement_alone() -> None:
    refs = {
        "refs/heads/main": OID_MAIN,
        "refs/tags/v1": OID_TAG_OBJECT,
        "refs/tags/v1^{}": OID_TAG_COMMIT,
    }
    script = Script([advertisement_response(advertisement_v0(refs, capabilities=V0_CAPABILITIES))])

    assert await remote(script).resolve_ref(TAG) == OID_TAG_COMMIT
    assert len(script.requests) == 1


TAGGED_REPO = build_repo({"compose.yaml": b"services: {}\n"}, tagged=True)


def fetch_script() -> Script:
    return Script([V2_ADVERT, result_response(fetch_reply_v2(REPO.commit, REPO.pack))])


async def test_read_files_returns_the_requested_files_of_the_commit() -> None:
    script = fetch_script()

    fetched = await remote(script).read_files(BRANCH, REPO.commit, ["compose.yaml", "app/run.sh"])

    assert fetched.commit == REPO.commit
    assert fetched.files == {"compose.yaml": b"services: {}\n", "app/run.sh": b"#!/bin/sh\n"}


async def test_read_files_peels_an_unpeeled_annotated_tag_to_its_commit() -> None:
    assert TAGGED_REPO.tag is not None
    reply = fetch_reply_v2(TAGGED_REPO.tag, TAGGED_REPO.pack)
    script = Script([V2_ADVERT, result_response(reply)])

    fetched = await remote(script).read_files(TAG, TAGGED_REPO.tag, ["compose.yaml"])

    assert fetched.files == {"compose.yaml": b"services: {}\n"}


async def test_read_files_refuses_a_tag_that_does_not_point_at_a_commit() -> None:
    tag = tag_data(REPO.tree, "tree")
    pack = pack_of([("tag", tag), ("commit", b"x")])
    reply = fetch_reply_v2(object_id("tag", tag), pack)
    script = Script([V2_ADVERT, result_response(reply)])

    assert await code_of(remote(script).read_files(TAG, object_id("tag", tag), [])) == (
        "git_invalid_response"
    )


async def test_read_reads_a_further_path_from_the_same_objects_with_no_request() -> None:
    script = fetch_script()
    fetched = await remote(script).read_files(BRANCH, REPO.commit, ["compose.yaml"])
    sent = len(script.requests)

    assert fetched.read("app/extra.env") == b"A=1\n"
    assert len(script.requests) == sent


@pytest.mark.parametrize(
    ("path", "code"),
    [
        ("link", "git_symlink_refused"),
        ("app/link", "git_symlink_refused"),
        ("sub", "git_submodule_refused"),
        ("sub/inner.txt", "git_submodule_refused"),
        ("model.bin", "git_lfs_refused"),
        ("big.bin", "git_file_too_large"),
        ("app", "git_not_a_file"),
        ("missing.yaml", "git_path_not_found"),
        ("app/missing.env", "git_path_not_found"),
        ("compose.yaml/inner", "git_path_not_found"),
        ("../compose.yaml", "git_path_not_found"),
        ("app//extra.env", "git_path_not_found"),
        ("./compose.yaml", "git_path_not_found"),
        ("", "git_path_not_found"),
    ],
)
async def test_read_refuses_everything_that_is_not_a_regular_file_in_the_tree(
    path: str, code: str
) -> None:
    fetched = await remote(fetch_script()).read_files(BRANCH, REPO.commit, [])

    with pytest.raises(GitFailure) as raised:
        fetched.read(path)

    assert raised.value.code == code


async def test_a_requested_path_that_cannot_be_read_fails_the_fetch() -> None:
    assert (
        await code_of(remote(fetch_script()).read_files(BRANCH, REPO.commit, ["link"]))
        == "git_symlink_refused"
    )


async def test_a_pack_without_the_wanted_commit_is_an_invalid_response() -> None:
    other = build_repo({"compose.yaml": b"x"})
    script = Script([V2_ADVERT, result_response(fetch_reply_v2(OID_MAIN, other.pack))])

    assert await code_of(remote(script).read_files(BRANCH, OID_MAIN, [])) == "git_invalid_response"


async def test_a_pack_that_fails_verification_is_an_invalid_response() -> None:
    corrupt = REPO.pack[:-1] + bytes([REPO.pack[-1] ^ 0xFF])
    script = Script([V2_ADVERT, result_response(fetch_reply_v2(REPO.commit, corrupt))])

    assert (
        await code_of(remote(script).read_files(BRANCH, REPO.commit, [])) == "git_invalid_response"
    )


async def test_a_tag_object_is_not_taken_for_a_commit() -> None:
    blob = object_id("blob", b"x")
    tag = tag_data(blob, "blob")
    pack = build_repo({"a": b"x"}).pack
    script = Script([V2_ADVERT, result_response(fetch_reply_v2(object_id("tag", tag), pack))])

    assert (
        await code_of(remote(script).read_files(BRANCH, object_id("tag", tag), []))
        == "git_invalid_response"
    )


async def test_a_credential_is_never_sent_to_another_host() -> None:
    script = Script(
        [redirect_response(OTHER_DISCOVERY), advertisement_response(advertisement_v2())]
    )
    source = GitSourceSpec(REPO_URL, "branch", "main", None, TOKEN)

    assert await code_of(remote(script).resolve_ref(source)) == "git_redirect_refused"

    assert [r.url.host for r in script.requests] == ["git.example.test"]
    assert OTHER_ORIGIN_URL not in str([r.url for r in script.requests])


async def test_the_token_is_a_scrubber_term_only_while_the_call_runs() -> None:
    scrubber = Scrubber()
    seen: list[str] = []
    expected_header = "Basic " + base64.b64encode(f"git:{TOKEN}".encode()).decode()

    def watch(request: httpx.Request) -> httpx.Response:
        seen.append(scrubber.scrub_text(f"{TOKEN} {expected_header}"))
        return V2_ADVERT

    script = Script([watch, result_response(ls_refs_reply([f"{OID_MAIN} refs/heads/main"]))])
    source = GitSourceSpec(REPO_URL, "branch", "main", None, TOKEN)

    await remote(script, scrubber).resolve_ref(source)

    assert seen == [f"{REDACTED} {REDACTED}"]
    assert scrubber.scrub_text(TOKEN) == TOKEN


async def test_the_token_term_is_removed_after_a_failed_call() -> None:
    scrubber = Scrubber()
    script = Script([httpx.Response(500)])
    source = GitSourceSpec(REPO_URL, "branch", "main", None, TOKEN)

    assert await code_of(remote(script, scrubber).resolve_ref(source)) == "git_status"

    assert scrubber.scrub_text(TOKEN) == TOKEN


async def test_logs_across_a_failed_and_a_successful_fetch_hold_no_token_or_remote_text(
    log_stream: io.StringIO,
) -> None:
    header = "Basic " + base64.b64encode(f"git:{TOKEN}".encode()).decode()
    source = GitSourceSpec(REPO_URL, "branch", "main", None, TOKEN)
    failing = Script([httpx.Response(500, content=f"remote says {TOKEN} {header}".encode())])
    working = Script([V2_ADVERT, result_response(ls_refs_reply([f"{OID_MAIN} refs/heads/main"]))])

    assert await code_of(remote(failing).resolve_ref(source)) == "git_status"
    await remote(working).resolve_ref(source)

    text = log_stream.getvalue()
    assert "git_status" in text
    assert not any(secret in text for secret in (TOKEN, header, "remote says"))


async def test_a_call_that_outlasts_the_fetch_limit_is_a_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def never(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(10)
        return httpx.Response(200)

    monkeypatch.setattr(client_module, "FETCH_TIMEOUT", TIMEOUT_FOR_TEST)
    remote_under_test = GitRemote(trust=TRUST, transport_factory=lambda: httpx.MockTransport(never))

    assert await code_of(remote_under_test.resolve_ref(BRANCH)) == "git_timeout"
