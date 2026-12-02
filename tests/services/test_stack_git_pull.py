"""Pulling a Git-backed stack's files: store only, bound to the commit the page showed."""

import logging
from datetime import timedelta

import pytest

from app.git_remote.spec import GitSourceSpec
from app.services.git_source import GitSourceUnavailable, Snapshot
from app.services.stack_deploy import ChangedSinceReview, StackRejected
from app.services.stack_document import CompanionFile
from tests.access_support import ADMIN, ENV_A
from tests.git_support import FakeGitSnapshots
from tests.stack_git_support import (
    COMMIT_A,
    COMMIT_B,
    FILE_BODY,
    NEXT,
    OLD_PLAIN_FILE,
    PIN,
    PLAIN_FILE,
    SECRET_BODY,
    SECRET_FILE,
    SHOP,
    SIMPLE,
    TOKEN,
    every_row_text,
    fields,
    git_service,
    make_git_backed,
    snapshot,
    source_of,
    sources,
    stacks,
    stored,
)
from tests.stack_support import Rig


async def git_stack(rig: Rig, *, ref_kind: str = "branch", ref: str = "main") -> int:
    created = await rig.services.actions.create(ADMIN, ENV_A, name=SHOP, compose_text=SIMPLE)
    await make_git_backed(rig, ref_kind=ref_kind, ref=ref)
    files = stacks(rig).files
    await files.put_file(created.stack_id, OLD_PLAIN_FILE, content=FILE_BODY, secret=False)
    await files.put_file(created.stack_id, SECRET_FILE, content=SECRET_BODY, secret=True)
    return created.stack_id


async def held_files(rig: Rig, stack_id: int) -> dict[str, bool]:
    return {f.name: f.is_secret for f in await stacks(rig).files.files(stack_id)}


async def test_a_pull_stores_the_next_commit_without_deploying(stack_rig: Rig) -> None:
    stack_id = await git_stack(stack_rig)
    fake = FakeGitSnapshots(snapshot(COMMIT_B, NEXT, (CompanionFile(PLAIN_FILE, FILE_BODY),)))

    outcome = await git_service(stack_rig, fake).pull_from_git(
        ADMIN, ENV_A, SHOP, expected_commit=COMMIT_A
    )

    row = await stored(stack_rig)
    source = await source_of(stack_rig)
    event = (await stack_rig.rows("stack_updated"))[-1]
    assert (outcome.changed, outcome.commit) == (True, COMMIT_B)
    assert row.compose_file == NEXT and row.deployed_file_digest is None
    assert await held_files(stack_rig, stack_id) == {PLAIN_FILE: False, SECRET_FILE: True}
    assert (source.stored_commit, source.remote_commit, source.deployed_commit) == (
        COMMIT_B,
        COMMIT_B,
        None,
    )
    assert source.last_check_code is None and source.last_checked_at is not None
    assert event["result"] == "success"
    assert event["detail"]["trigger"] == "git" and event["detail"]["ref"] == "main"
    assert (event["detail"]["commit_before"], event["detail"]["commit_after"]) == (
        COMMIT_A,
        COMMIT_B,
    )
    assert (event["detail"]["files_written"], event["detail"]["files_removed"]) == (1, 1)


async def test_a_pull_of_unchanged_files_writes_no_row_and_reports_the_commit(
    stack_rig: Rig,
) -> None:
    await git_stack(stack_rig)
    stack_rig.clock.advance(timedelta(seconds=60))
    fake = FakeGitSnapshots(snapshot(COMMIT_A, SIMPLE, (CompanionFile(OLD_PLAIN_FILE, FILE_BODY),)))
    before = await source_of(stack_rig)

    outcome = await git_service(stack_rig, fake).pull_from_git(
        ADMIN, ENV_A, SHOP, expected_commit=COMMIT_A
    )

    after = await source_of(stack_rig)
    assert (outcome.changed, outcome.commit) == (False, COMMIT_A)
    assert await stack_rig.rows("stack_updated") == []
    assert after.remote_commit == COMMIT_A and after.last_checked_at != before.last_checked_at


async def test_a_pull_with_a_stale_expected_commit_changes_nothing(stack_rig: Rig) -> None:
    stack_id = await git_stack(stack_rig)
    fake = FakeGitSnapshots(snapshot(COMMIT_B, NEXT))

    with pytest.raises(ChangedSinceReview):
        await git_service(stack_rig, fake).pull_from_git(
            ADMIN, ENV_A, SHOP, expected_commit=COMMIT_B
        )

    failure = (await stack_rig.rows("stack_updated"))[-1]
    assert (await stored(stack_rig)).compose_file == SIMPLE
    assert await held_files(stack_rig, stack_id) == {OLD_PLAIN_FILE: False, SECRET_FILE: True}
    assert (await source_of(stack_rig)).stored_commit == COMMIT_A
    assert (failure["result"], failure["detail"]["reason"]) == ("failure", "changed_since_review")


class EditingSnapshots(FakeGitSnapshots):
    """Edits the stack's source while the fetch is in flight."""

    def __init__(self, rig: Rig, stack_id: int, taken: Snapshot) -> None:
        super().__init__(taken)
        self._rig = rig
        self._stack_id = stack_id

    async def take(self, spec: GitSourceSpec, *, user_id: int, compose_path: str) -> Snapshot:
        taken = await super().take(spec, user_id=user_id, compose_path=compose_path)
        self._rig.clock.advance(timedelta(seconds=5))
        await sources(self._rig).update(self._stack_id, fields(ref="elsewhere"))
        return taken


async def test_a_pull_of_a_snapshot_fetched_from_a_source_edited_meanwhile_stores_nothing(
    stack_rig: Rig,
) -> None:
    stack_id = await git_stack(stack_rig)
    edited = EditingSnapshots(stack_rig, stack_id, snapshot(COMMIT_B, NEXT))

    with pytest.raises(ChangedSinceReview):
        await git_service(stack_rig, edited).pull_from_git(
            ADMIN, ENV_A, SHOP, expected_commit=COMMIT_A
        )

    failure = (await stack_rig.rows("stack_updated"))[-1]
    assert (await stored(stack_rig)).compose_file == SIMPLE
    assert (await source_of(stack_rig)).stored_commit == COMMIT_A
    assert (failure["result"], failure["detail"]["reason"]) == ("failure", "changed_since_review")


async def test_a_pull_on_a_pinned_source_always_fetches_and_stores_the_moved_pin(
    stack_rig: Rig,
) -> None:
    await git_stack(stack_rig, ref_kind="commit", ref=COMMIT_A)
    fake = FakeGitSnapshots(snapshot(COMMIT_A, SIMPLE, (CompanionFile(OLD_PLAIN_FILE, FILE_BODY),)))
    service = git_service(stack_rig, fake)

    unchanged = await service.pull_from_git(ADMIN, ENV_A, SHOP, expected_commit=COMMIT_A)
    fake.snapshot = snapshot(PIN, NEXT, (CompanionFile(OLD_PLAIN_FILE, FILE_BODY),))
    moved = await service.pull_from_git(ADMIN, ENV_A, SHOP, expected_commit=COMMIT_A)

    event = (await stack_rig.rows("stack_updated"))[-1]
    assert [call[0] for call in fake.calls] == ["take", "take"]
    assert (unchanged.changed, moved.changed, moved.commit) == (False, True, PIN)
    assert (event["detail"]["ref_kind"], event["detail"]["commit_after"]) == ("commit", PIN)
    assert (await source_of(stack_rig)).stored_commit == PIN


async def test_a_pull_refuses_a_file_that_collides_with_a_local_secret_file(
    stack_rig: Rig,
) -> None:
    stack_id = await git_stack(stack_rig)
    fake = FakeGitSnapshots(
        snapshot(COMMIT_B, NEXT, (CompanionFile(SECRET_FILE.upper(), FILE_BODY),))
    )

    with pytest.raises(StackRejected) as raised:
        await git_service(stack_rig, fake).pull_from_git(
            ADMIN, ENV_A, SHOP, expected_commit=COMMIT_A
        )

    assert raised.value.reason == "git_file_conflict"
    assert (await stored(stack_rig)).compose_file == SIMPLE
    assert await held_files(stack_rig, stack_id) == {OLD_PLAIN_FILE: False, SECRET_FILE: True}


async def test_a_pull_of_a_stack_without_a_source_is_refused_before_any_fetch(
    stack_rig: Rig,
) -> None:
    await stack_rig.services.actions.create(ADMIN, ENV_A, name=SHOP, compose_text=SIMPLE)
    fake = FakeGitSnapshots(snapshot())

    with pytest.raises(StackRejected) as raised:
        await git_service(stack_rig, fake).pull_from_git(ADMIN, ENV_A, SHOP, expected_commit="")

    assert raised.value.reason == "not_git_backed" and fake.calls == []


async def test_the_token_reaches_the_client_and_no_row_page_model_exception_or_log(
    stack_rig: Rig, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    stack_id = await git_stack(stack_rig)
    await sources(stack_rig).update(stack_id, fields(), token=TOKEN)
    await sources(stack_rig).record_store(stack_id, commit=COMMIT_A)
    fake = FakeGitSnapshots(snapshot(COMMIT_B, NEXT), failure="git_remote_error")
    service = git_service(stack_rig, fake)

    with pytest.raises(GitSourceUnavailable) as failed:
        await service.pull_from_git(ADMIN, ENV_A, SHOP, expected_commit=COMMIT_A)
    after_failure = await source_of(stack_rig)
    fake.failure = None
    await service.pull_from_git(ADMIN, ENV_A, SHOP, expected_commit=COMMIT_A)

    detail = await stack_rig.fresh().queries.detail(ADMIN, ENV_A, SHOP)
    assert [call[1].token for call in fake.calls] == [TOKEN, TOKEN]
    failure_row = (await stack_rig.rows("stack_updated"))[0]
    assert after_failure.last_check_code == "git_remote_error"
    assert (failure_row["result"], failure_row["detail"]["reason"]) == (
        "failure",
        "git_remote_error",
    )
    assert (await stored(stack_rig)).compose_file == NEXT
    assert TOKEN not in (
        await every_row_text(stack_rig) + caplog.text + str(failed.value) + repr(detail)
    )
