import asyncio
from collections.abc import Awaitable

import httpx
import pytest

from app.git_remote.client import GitRemote
from app.git_remote.errors import GitCode, GitFailure
from app.git_remote.slots import GitFetchSlots
from app.git_remote.spec import GitSourceSpec
from app.services.git_snapshot import GitSnapshots
from app.services.git_source import Snapshot
from app.services.stack_document import ComposeDocumentRejected
from tests.git_remote.transcripts import (
    REPO_URL,
    TRUST,
    Script,
    advertisement_response,
    advertisement_v2,
    build_repo,
    fetch_reply_v2,
    ls_refs_reply,
    result_response,
)
from tests.git_support import FakeGitRemote, FakeGitSnapshots, RepoFiles, conformance_drift

USER_ID = 7
OTHER_USER_ID = 8
COMPOSE_PATH = "stacks/web/compose.yaml"
SPEC = GitSourceSpec(REPO_URL, "branch", "main", None, "secret-token-value")
EMPTY_SERVICES = b"services: {}\n"
WEB_ENV = b"A=1\n"
COMPOSE_WITH_ENV = b"services:\n  web:\n    image: busybox\n    env_file: web.env\n"
LFS_POINTER = b"version https://git-lfs.github.com/spec/v1\noid sha256:00\nsize 1\n"
SUBMODULE_OID = "5" * 40
MAX_COMPANION_BYTES = 64 * 1024
MAX_COMPOSE_BYTES = 128 * 1024
MAX_COMPANIONS = 20


def snapshots(files: RepoFiles, **options: object) -> tuple[GitSnapshots, FakeGitRemote]:
    remote = FakeGitRemote(files, **options)  # type: ignore[arg-type]
    return GitSnapshots(remote, GitFetchSlots()), remote  # type: ignore[arg-type]


def include_chain(length: int) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    names = [f"stacks/web/level{index}.yaml" for index in range(1, length + 1)]
    sources = [COMPOSE_PATH, *names]
    for source, target in zip(sources[:-1], names, strict=True):
        files[source] = f"include:\n  - {target.rpartition('/')[2]}\n".encode()
    files[names[-1]] = EMPTY_SERVICES
    return files


async def code_of(awaitable: Awaitable[object]) -> str:
    with pytest.raises(GitFailure) as raised:
        await awaitable
    return raised.value.code


async def rejection_of(awaitable: Awaitable[object]) -> ComposeDocumentRejected:
    with pytest.raises(ComposeDocumentRejected) as raised:
        await awaitable
    return raised.value


async def test_take_reads_the_compose_file_and_its_companions_from_one_fetch() -> None:
    service, remote = snapshots(
        {COMPOSE_PATH: COMPOSE_WITH_ENV, "stacks/web/web.env": WEB_ENV, "other.env": b"B=2\n"}
    )

    snapshot = await service.take(SPEC, user_id=USER_ID, compose_path=COMPOSE_PATH)

    assert snapshot.commit == remote.commit
    assert snapshot.compose_text == COMPOSE_WITH_ENV.decode()
    assert [(item.name, item.content, item.secret) for item in snapshot.files] == [
        ("web.env", "A=1\n", False)
    ]
    assert [paths for _, _, paths in remote.read_calls] == [(COMPOSE_PATH,)]


async def test_take_through_the_real_client_makes_one_discovery_and_one_fetch_per_step() -> None:
    repo = build_repo({"compose.yaml": COMPOSE_WITH_ENV, "web.env": WEB_ENV})
    advert = advertisement_response(advertisement_v2())
    script = Script(
        [
            advert,
            result_response(ls_refs_reply([f"{repo.commit} refs/heads/main"])),
            advert,
            result_response(fetch_reply_v2(repo.commit, repo.pack)),
        ]
    )
    remote = GitRemote(trust=TRUST, transport_factory=script.factory())

    snapshot = await GitSnapshots(remote, GitFetchSlots()).take(
        SPEC, user_id=USER_ID, compose_path="compose.yaml"
    )

    assert snapshot == Snapshot(repo.commit, COMPOSE_WITH_ENV.decode(), snapshot.files)
    assert [item.name for item in snapshot.files] == ["web.env"]
    assert len(script.requests) == 4


async def test_a_failing_fetch_through_the_real_client_never_shows_the_token() -> None:
    script = Script([httpx.Response(401)])
    remote = GitRemote(trust=TRUST, transport_factory=script.factory())

    with pytest.raises(GitFailure) as raised:
        await GitSnapshots(remote, GitFetchSlots()).take(
            SPEC, user_id=USER_ID, compose_path="compose.yaml"
        )

    assert raised.value.code == "git_auth_failed"
    assert str(SPEC.token) not in repr(raised.value)


async def test_a_pinned_commit_resolves_without_a_request() -> None:
    script = Script([])
    remote = GitRemote(trust=TRUST, transport_factory=script.factory())
    pinned = GitSourceSpec(REPO_URL, "commit", "a" * 40)

    commit = await GitSnapshots(remote, GitFetchSlots()).resolve(pinned, user_id=USER_ID)

    assert commit == "a" * 40
    assert script.requests == []


async def test_resolve_returns_the_commit_the_ref_names() -> None:
    service, remote = snapshots({"compose.yaml": EMPTY_SERVICES})

    assert await service.resolve(SPEC, user_id=USER_ID) == remote.commit


@pytest.mark.parametrize("length", [1, 4])
async def test_an_include_chain_up_to_four_levels_is_read_in_full(length: int) -> None:
    service, _ = snapshots(include_chain(length))

    snapshot = await service.take(SPEC, user_id=USER_ID, compose_path=COMPOSE_PATH)

    assert [item.name for item in snapshot.files] == [
        f"level{index}.yaml" for index in range(1, length + 1)
    ]


async def test_an_include_chain_of_five_levels_is_refused() -> None:
    service, _ = snapshots(include_chain(5))

    rejected = await rejection_of(service.take(SPEC, user_id=USER_ID, compose_path=COMPOSE_PATH))

    assert rejected.reason == "refused_construct"


@pytest.mark.parametrize(
    ("files", "code"),
    [
        ({COMPOSE_PATH: ("120000", b"elsewhere.yaml")}, "git_symlink_refused"),
        ({COMPOSE_PATH: ("160000", SUBMODULE_OID)}, "git_submodule_refused"),
        ({COMPOSE_PATH: LFS_POINTER}, "git_lfs_refused"),
        ({"stacks/web": b"x"}, "git_path_not_found"),
        ({"stacks/web/other.yaml": EMPTY_SERVICES}, "git_path_not_found"),
        ({COMPOSE_PATH + "/inner": EMPTY_SERVICES}, "git_not_a_file"),
        (
            {COMPOSE_PATH: COMPOSE_WITH_ENV, "stacks/web/web.env": ("120000", b"../x.env")},
            "git_symlink_refused",
        ),
        (
            {COMPOSE_PATH: COMPOSE_WITH_ENV, "stacks/web/web.env": ("160000", SUBMODULE_OID)},
            "git_submodule_refused",
        ),
        (
            {COMPOSE_PATH: COMPOSE_WITH_ENV, "stacks/web/web.env": LFS_POINTER},
            "git_lfs_refused",
        ),
        ({COMPOSE_PATH: COMPOSE_WITH_ENV, "web.env": WEB_ENV}, "git_path_not_found"),
    ],
)
async def test_take_refuses_what_the_tree_holds_that_is_not_a_plain_file(
    files: RepoFiles, code: str
) -> None:
    service, _ = snapshots(files)

    assert await code_of(service.take(SPEC, user_id=USER_ID, compose_path=COMPOSE_PATH)) == code


@pytest.mark.parametrize("code", ["git_ref_not_found", "git_auth_failed", "git_network"])
async def test_a_resolve_failure_is_raised_and_nothing_is_fetched(code: GitCode) -> None:
    service, remote = snapshots({COMPOSE_PATH: EMPTY_SERVICES}, resolve_failure=code)

    assert await code_of(service.take(SPEC, user_id=USER_ID, compose_path=COMPOSE_PATH)) == code
    assert remote.read_calls == []


@pytest.mark.parametrize("code", ["git_too_large", "git_timeout", "git_commit_not_fetchable"])
async def test_a_fetch_failure_is_raised_as_the_clients_code(code: GitCode) -> None:
    service, _ = snapshots({COMPOSE_PATH: EMPTY_SERVICES}, read_failure=code)

    assert await code_of(service.take(SPEC, user_id=USER_ID, compose_path=COMPOSE_PATH)) == code


@pytest.mark.parametrize(
    ("files", "reason", "field"),
    [
        ({COMPOSE_PATH: b"x" * (MAX_COMPOSE_BYTES + 1)}, "too_large", "compose_file"),
        ({COMPOSE_PATH: b"\xff\xfe"}, "invalid", "compose_file"),
        ({COMPOSE_PATH: b"services: {}\n\x01"}, "invalid", "compose_file"),
        ({COMPOSE_PATH: b"services: [\n"}, "invalid_compose", "compose_file"),
        (
            {COMPOSE_PATH: b"services:\n  web:\n    build: .\n"},
            "refused_construct",
            "compose_file",
        ),
        (
            {
                COMPOSE_PATH: COMPOSE_WITH_ENV,
                "stacks/web/web.env": b"x" * (MAX_COMPANION_BYTES + 1),
            },
            "too_large",
            "files",
        ),
        (
            {COMPOSE_PATH: COMPOSE_WITH_ENV, "stacks/web/web.env": b"\xff\xfe"},
            "invalid",
            "files",
        ),
        (
            {COMPOSE_PATH: COMPOSE_WITH_ENV, "stacks/web/web.env": b"A=\x01\n"},
            "invalid",
            "files",
        ),
    ],
)
async def test_take_applies_the_stack_intake_rules_to_every_fetched_file(
    files: RepoFiles, reason: str, field: str
) -> None:
    service, _ = snapshots(files)

    rejected = await rejection_of(service.take(SPEC, user_id=USER_ID, compose_path=COMPOSE_PATH))

    assert rejected.reason == reason
    assert field in rejected.fields


async def test_a_refused_companion_is_named_in_the_rejection() -> None:
    service, _ = snapshots(
        {COMPOSE_PATH: COMPOSE_WITH_ENV, "stacks/web/web.env": b"x" * (MAX_COMPANION_BYTES + 1)}
    )

    rejected = await rejection_of(service.take(SPEC, user_id=USER_ID, compose_path=COMPOSE_PATH))

    assert rejected.file == "web.env"
    assert rejected.fields["files"].startswith("web.env: ")


async def test_more_than_twenty_companions_are_refused() -> None:
    names = [f"f{index}.env" for index in range(MAX_COMPANIONS + 1)]
    services = "".join(
        f"  s{n}:\n    image: busybox\n    env_file: {name}\n" for n, name in enumerate(names)
    )
    files: dict[str, bytes] = {COMPOSE_PATH: f"services:\n{services}".encode()}
    files.update({f"stacks/web/{name}": WEB_ENV for name in names})
    service, _ = snapshots(files)

    rejected = await rejection_of(service.take(SPEC, user_id=USER_ID, compose_path=COMPOSE_PATH))

    assert rejected.reason == "too_large"


async def test_compose_only_returns_the_checked_text_and_reads_no_second_path() -> None:
    service, remote = snapshots({COMPOSE_PATH: EMPTY_SERVICES, "stacks/web/web.env": WEB_ENV})

    commit, text = await service.compose_only(SPEC, user_id=USER_ID, compose_path=COMPOSE_PATH)

    assert (commit, text) == (remote.commit, EMPTY_SERVICES.decode())
    assert [paths for _, _, paths in remote.read_calls] == [(COMPOSE_PATH,)]


async def test_compose_only_refuses_a_file_that_names_a_companion_without_following_it() -> None:
    service, remote = snapshots({COMPOSE_PATH: COMPOSE_WITH_ENV, "stacks/web/web.env": WEB_ENV})

    rejected = await rejection_of(
        service.compose_only(SPEC, user_id=USER_ID, compose_path=COMPOSE_PATH)
    )

    assert rejected.reason == "file_missing"
    assert [paths for _, _, paths in remote.read_calls] == [(COMPOSE_PATH,)]


async def test_compose_only_applies_the_compose_file_intake_and_precheck() -> None:
    service, _ = snapshots({COMPOSE_PATH: b"services:\n  web:\n    build: .\n"})

    rejected = await rejection_of(
        service.compose_only(SPEC, user_id=USER_ID, compose_path=COMPOSE_PATH)
    )

    assert rejected.reason == "refused_construct"


async def test_a_second_fetch_for_the_same_user_is_refused_while_one_runs_and_allowed_after() -> (
    None
):
    gate = asyncio.Event()
    remote = FakeGitRemote({COMPOSE_PATH: EMPTY_SERVICES}, gate=gate)
    service = GitSnapshots(remote, GitFetchSlots(per_user=1, per_instance=4))  # type: ignore[arg-type]

    async with asyncio.timeout(5):
        first = asyncio.create_task(service.take(SPEC, user_id=USER_ID, compose_path=COMPOSE_PATH))
        await asyncio.sleep(0)
        busy = await code_of(service.resolve(SPEC, user_id=USER_ID))
        gate.set()
        await first
        after = await service.resolve(SPEC, user_id=USER_ID)

    assert busy == "git_busy"
    assert after == remote.commit
    assert len(remote.resolve_calls) == 2


async def test_a_failed_fetch_releases_its_slot() -> None:
    remote = FakeGitRemote({COMPOSE_PATH: EMPTY_SERVICES}, resolve_failure="git_network")
    service = GitSnapshots(remote, GitFetchSlots(per_user=1, per_instance=1))  # type: ignore[arg-type]

    first = await code_of(service.resolve(SPEC, user_id=USER_ID))
    second = await code_of(service.resolve(SPEC, user_id=OTHER_USER_ID))

    assert (first, second) == ("git_network", "git_network")


def test_the_fake_remote_matches_the_real_clients_public_signatures() -> None:
    assert conformance_drift(FakeGitRemote, GitRemote) == []


def test_the_fake_snapshots_match_the_real_services_public_signatures() -> None:
    assert conformance_drift(FakeGitSnapshots, GitSnapshots) == []


def test_the_conformance_check_reports_a_renamed_parameter_and_a_missing_method() -> None:
    class Drifted:
        async def resolve(self, spec: GitSourceSpec, *, owner: int) -> str:
            return ""

        async def take(self, spec: GitSourceSpec, *, user_id: int, compose_path: str) -> Snapshot:
            raise NotImplementedError

    drift = conformance_drift(Drifted, GitSnapshots)

    assert drift == ["compose_only: missing", "resolve: parameters differ"]
