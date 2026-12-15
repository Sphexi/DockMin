"""Creating a stack from a repository: one transaction for the stack and its source."""

import logging

import pytest

from app.services.git_source import GitSourceUnavailable
from app.services.stack_deploy import StackRejected
from app.services.stack_document import CompanionFile
from tests.access_support import ADMIN, ENV_A, STANDARD
from tests.git_support import FakeGitSnapshots
from tests.stack_git_support import (
    COMMIT_A,
    COMPOSE_PATH,
    FILE_BODY,
    PIN,
    PLAIN_FILE,
    REPOSITORY,
    SHOP,
    TOKEN,
    USERNAME,
    every_row_text,
    form,
    git_service,
    snapshot,
    source_of,
    sources,
    stacks,
    stored,
)
from tests.stack_support import Rig

PRIVILEGED = "services:\n  web:\n    image: nginx:1\n    privileged: true\n"


async def stack_count(rig: Rig) -> int:
    return len(await rig.db.fetch_limited("SELECT id FROM stack", (), limit=100))


async def test_creating_from_a_branch_stores_the_stack_files_and_source_without_deploying(
    stack_rig: Rig, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    fake = FakeGitSnapshots(snapshot(files=(CompanionFile(PLAIN_FILE, FILE_BODY),)))
    submitted = form(username=USERNAME, token=TOKEN)

    created = await git_service(stack_rig, fake).create_from_git(
        ADMIN, ENV_A, name=SHOP, form=submitted
    )

    row = await stored(stack_rig)
    source = await source_of(stack_rig)
    held = {f.name: f.is_secret for f in await stacks(stack_rig).files.files(row.id)}
    event = (await stack_rig.rows("stack_created"))[-1]
    ((call, spec, user_id, path),) = fake.calls
    assert created.stack_id == row.id and row.deployed_file_digest is None
    assert row.compose_file == snapshot().compose_text and held == {PLAIN_FILE: False}
    assert (source.repository_url, source.ref_kind, source.ref) == (REPOSITORY, "branch", "main")
    assert source.set_by_user_id == ADMIN.user_id
    assert (source.stored_commit, source.remote_commit, source.deployed_commit) == (
        COMMIT_A,
        COMMIT_A,
        None,
    )
    assert sources(stack_rig).open_credential(source) == TOKEN and source.username == USERNAME
    assert (call, user_id, path) == ("take", ADMIN.user_id, COMPOSE_PATH)
    assert (spec.username, spec.token) == (USERNAME, TOKEN)
    assert event["result"] == "success" and event["detail"]["source"] == "git"
    assert event["detail"]["commit"] == COMMIT_A and event["detail"]["ref_kind"] == "branch"
    assert TOKEN not in await every_row_text(stack_rig) + caplog.text


async def test_creating_at_a_pinned_commit_records_the_pin_as_ref_and_commit(
    stack_rig: Rig,
) -> None:
    fake = FakeGitSnapshots(snapshot(commit=PIN))

    await git_service(stack_rig, fake).create_from_git(
        ADMIN, ENV_A, name=SHOP, form=form(ref_kind="commit", ref=PIN.upper())
    )

    source = await source_of(stack_rig)
    detail = (await stack_rig.rows("stack_created"))[-1]["detail"]
    assert (source.ref_kind, source.ref, source.stored_commit) == ("commit", PIN, PIN)
    assert (detail["ref"], detail["commit"]) == (PIN, PIN)


async def test_a_fetch_failure_stores_nothing_and_records_the_code_as_the_reason(
    stack_rig: Rig,
) -> None:
    fake = FakeGitSnapshots(snapshot(), failure="git_auth_failed")

    with pytest.raises(GitSourceUnavailable) as raised:
        await git_service(stack_rig, fake).create_from_git(
            ADMIN, ENV_A, name=SHOP, form=form(token=TOKEN)
        )

    assert raised.value.code == "git_auth_failed" and TOKEN not in str(raised.value)
    ((row,)) = await stack_rig.rows("stack_created")
    assert await stack_count(stack_rig) == 0
    assert (row["result"], row["detail"]["reason"]) == ("failure", "git_auth_failed")
    assert TOKEN not in await every_row_text(stack_rig)


async def test_a_refused_file_rolls_back_the_source_and_leaves_the_service_usable(
    stack_rig: Rig,
) -> None:
    fake = FakeGitSnapshots(snapshot(text=PRIVILEGED))
    service = git_service(stack_rig, fake)

    with pytest.raises(StackRejected) as raised:
        await service.create_from_git(STANDARD, ENV_A, name=SHOP, form=form(token=TOKEN))
    fake.snapshot = snapshot()
    await service.create_from_git(ADMIN, ENV_A, name="second", form=form())

    sources_left = await stack_rig.db.fetch_limited(
        "SELECT stack_id FROM stack_git_source", (), limit=10
    )
    refused = (await stack_rig.rows("stack_created"))[0]
    assert raised.value.reason == "restricted" and refused["result"] == "failure"
    assert [row["stack_id"] for row in sources_left] == [(await stored(stack_rig, "second")).id]
    assert TOKEN not in await every_row_text(stack_rig)
