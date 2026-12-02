"""A Git-backed stack: the guards on its files, the snapshot redeploy and the deployed commit."""

import asyncio
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from app.db.repositories.stack import StackRepository, StoredStack
from app.db.repositories.stack_git_source import (
    GitSourceFields,
    StackGitSourceRepository,
    StoredStackGitSource,
)
from app.services.acting import AutomationAuthority
from app.services.git_source import GIT_MESSAGES, Snapshot
from app.services.stack_deploy import ChangedSinceReview, StackOperationFailed, StackRejected
from app.services.stack_document import CompanionFile, VariableInput
from app.services.stack_views import NotRunning
from tests.access_support import ADMIN, ENV_A
from tests.automation_support import authority_context, event_rows
from tests.stack_support import (
    Rig,
    create_then_deploy,
    read_records,
    seed_stack_row,
    stored_file_digest,
)

SHOP = "shop"
SYNCER = "stack-git-syncer"
REPOSITORY = "https://git.example.test/team/shop.git"
COMPOSE_PATH = "deploy/compose.yaml"
COMMIT_A = "a" * 40
COMMIT_B = "b" * 40
PIN = "c" * 40
TRIGGER = {"trigger": "git"}
SIMPLE = "services:\n  web:\n    image: nginx:1\n"
PLAIN_FILE = "app.env"
OLD_PLAIN_FILE = "old.env"
SECRET_FILE = "local.key"
FILE_BODY = "KEY=1\n"
SECRET_BODY = "local-secret-content\n"
MANAGED = GIT_MESSAGES["git_managed"]
MAX_FILES = 20


def stack_file(record: Path, *, extra: str = "", up: str = "") -> str:
    script = f"  up: {up}\n" if up else ""
    return f"services:\n  web:\n    image: nginx:1\n{extra}x-fake:\n  record: {record}\n{script}"


def up_calls(record: Path) -> list[str]:
    return [call["cmd"] for call in read_records(record) if call["cmd"] == "up"]


@pytest.fixture
def record(tmp_path: Path) -> Path:
    return tmp_path / "compose-record.jsonl"


def stacks(rig: Rig) -> StackRepository:
    return StackRepository(rig.db, rig.registry.vault, rig.clock)


def sources(rig: Rig) -> StackGitSourceRepository:
    return StackGitSourceRepository(rig.db, rig.registry.vault, rig.clock)


async def stored(rig: Rig) -> StoredStack:
    row = await stacks(rig).get(ENV_A, SHOP)
    assert row is not None
    return row


async def source_of(rig: Rig) -> StoredStackGitSource:
    found = await sources(rig).get((await stored(rig)).id)
    assert found is not None
    return found


def fields(ref_kind: str = "branch", ref: str = "main") -> GitSourceFields:
    return GitSourceFields(
        repository_url=REPOSITORY,
        ref_kind=ref_kind,  # type: ignore[arg-type]
        ref=ref,
        compose_path=COMPOSE_PATH,
        username=None,
    )


async def make_git_backed(rig: Rig, *, stored_commit: str | None = COMMIT_A) -> int:
    stack_id = (await stored(rig)).id
    await sources(rig).insert(stack_id, fields(), token=None)
    if stored_commit is not None:
        await sources(rig).record_store(stack_id, commit=stored_commit)
    return stack_id


async def settle(rig: Rig) -> None:
    """Record whatever is stored as what runs, so the stack reads unchanged."""
    row = await stored(rig)
    await stacks(rig).record_running_state(
        row.id, file_digest=str(row.deployed_file_digest), resolved_digest=str(row.resolved_digest)
    )


async def deployed(rig: Rig, record: Path) -> int:
    await create_then_deploy(
        rig.services.actions, ADMIN, ENV_A, name=SHOP, compose_text=stack_file(record)
    )
    stack_id = await make_git_backed(rig)
    files = stacks(rig).files
    await files.put_file(stack_id, OLD_PLAIN_FILE, content=FILE_BODY, secret=False)
    await files.put_file(stack_id, SECRET_FILE, content=SECRET_BODY, secret=True)
    await settle(rig)
    await asyncio.to_thread(record.unlink, missing_ok=True)
    return stack_id


async def authority(rig: Rig) -> AutomationAuthority:
    context = await authority_context(
        rig.db, rig.clock, rig.engine.locks, environment_id=ENV_A, subsystem=SYNCER
    )
    return context.authority()


def snapshot(
    record: Path, *, commit: str = COMMIT_B, files: tuple[CompanionFile, ...] = (), up: str = ""
) -> Snapshot:
    return Snapshot(commit, stack_file(record, extra="# next\n", up=up), files)


async def reasons(rig: Rig, action: str) -> list[str | None]:
    return [
        row["detail"].get("reason")
        for row in await event_rows(rig.db, action)
        if row["result"] == "failure"
    ]


async def test_a_sync_stores_the_snapshot_after_up_and_records_the_commit_as_deployed(
    stack_rig: Rig, record: Path
) -> None:
    stack_id = await deployed(stack_rig, record)
    next_files = (CompanionFile(PLAIN_FILE, FILE_BODY),)

    outcome = await stack_rig.fresh().actions.sync_from_git(
        await authority(stack_rig), ENV_A, SHOP, snapshot(record, files=next_files), TRIGGER
    )

    row = await stored(stack_rig)
    held = {f.name: f.is_secret for f in await stacks(stack_rig).files.files(stack_id)}
    source = await source_of(stack_rig)
    event = (await event_rows(stack_rig.db, "stack_redeployed"))[-1]
    assert outcome.operation == "redeploy" and up_calls(record) == ["up"]
    assert row.compose_file.endswith(f"# next\nx-fake:\n  record: {record}\n")
    assert held == {PLAIN_FILE: False, SECRET_FILE: True}
    assert (source.stored_commit, source.deployed_commit) == (COMMIT_B, COMMIT_B)
    assert row.inputs_digest == row.deployed_inputs_digest
    assert (event["result"], event["actor_subsystem"]) == ("success", SYNCER)
    assert (event["detail"]["trigger"], event["detail"]["commit_before"]) == ("git", COMMIT_A)
    assert event["detail"]["commit_after"] == COMMIT_B


async def test_a_sync_of_a_snapshot_fetched_from_an_edited_source_is_refused_before_compose_runs(
    stack_rig: Rig, record: Path
) -> None:
    await deployed(stack_rig, record)
    acting = await authority(stack_rig)
    stale = replace(snapshot(record), source_updated_at="2000-01-01T00:00:00Z")

    with pytest.raises(ChangedSinceReview):
        await stack_rig.fresh().actions.sync_from_git(acting, ENV_A, SHOP, stale, TRIGGER)
    current = replace(snapshot(record), source_updated_at=(await source_of(stack_rig)).updated_at)
    await stack_rig.fresh().actions.sync_from_git(acting, ENV_A, SHOP, current, TRIGGER)

    assert up_calls(record) == ["up"]
    assert (await source_of(stack_rig)).deployed_commit == COMMIT_B
    assert await reasons(stack_rig, "stack_redeployed") == ["changed_since_review"]


async def test_a_failed_up_leaves_the_stored_file_files_and_commits_as_they_were(
    stack_rig: Rig, record: Path
) -> None:
    stack_id = await deployed(stack_rig, record)
    before = await stored(stack_rig)
    next_files = (CompanionFile(PLAIN_FILE, FILE_BODY),)

    with pytest.raises(StackOperationFailed):
        await stack_rig.fresh().actions.sync_from_git(
            await authority(stack_rig),
            ENV_A,
            SHOP,
            snapshot(record, files=next_files, up="fail"),
            TRIGGER,
        )

    after = await stored(stack_rig)
    held = {f.name for f in await stacks(stack_rig).files.files(stack_id)}
    source = await source_of(stack_rig)
    assert after.compose_file == before.compose_file
    assert held == {OLD_PLAIN_FILE, SECRET_FILE}
    assert (source.stored_commit, source.deployed_commit) == (COMMIT_A, None)
    assert (await event_rows(stack_rig.db, "stack_redeployed"))[-1]["result"] == "failure"


async def test_a_sync_is_refused_before_compose_runs_for_each_unmet_condition(
    stack_rig: Rig, record: Path
) -> None:
    await create_then_deploy(
        stack_rig.services.actions, ADMIN, ENV_A, name=SHOP, compose_text=stack_file(record)
    )
    stack_id = (await stored(stack_rig)).id
    acting = await authority(stack_rig)
    plain = snapshot(record)
    conflicting = snapshot(record, files=(CompanionFile(SECRET_FILE.upper(), FILE_BODY),))
    crowded = snapshot(
        record, files=tuple(CompanionFile(f"f{n}.env", FILE_BODY) for n in range(MAX_FILES + 1))
    )
    refused: list[str] = []

    async def attempt(candidate: Snapshot, note: dict[str, Any] = TRIGGER) -> None:
        try:
            await stack_rig.fresh().actions.sync_from_git(acting, ENV_A, SHOP, candidate, note)
        except StackRejected as error:
            refused.append(error.reason)

    await attempt(plain)
    await sources(stack_rig).insert(stack_id, fields(), token=None)
    await sources(stack_rig).record_store(stack_id, commit=COMMIT_A)
    await stacks(stack_rig).files.put_file(stack_id, SECRET_FILE, content=SECRET_BODY, secret=True)
    await settle(stack_rig)
    await attempt(conflicting)
    await attempt(crowded)
    await stacks(stack_rig).files.put_file(stack_id, "extra.key", content="x\n", secret=True)
    await attempt(plain)
    await settle(stack_rig)
    await sources(stack_rig).update(stack_id, fields("commit", PIN))
    await attempt(plain)
    seen = await reasons(stack_rig, "stack_redeployed")
    with pytest.raises(ValueError, match="automated Git sync"):
        await stack_rig.fresh().actions.sync_from_git(acting, ENV_A, SHOP, plain, {})
    with pytest.raises(ValueError, match="automated Git sync"):
        await stack_rig.fresh().actions.sync_from_git(ADMIN, ENV_A, SHOP, plain, TRIGGER)  # type: ignore[arg-type]

    assert refused == [
        "not_git_backed",
        "git_file_conflict",
        "too_large",
        "pending_changes",
        "commit_pinned",
    ]
    assert up_calls(record) == ["up"]
    assert seen == refused
    assert (await source_of(stack_rig)).stored_commit == COMMIT_A


async def test_a_sync_of_a_stack_that_is_not_running_is_refused_as_an_automated_redeploy_is(
    stack_rig: Rig, record: Path
) -> None:
    await deployed(stack_rig, record)
    for box in stack_rig.host.boxes.values():
        box.state = "exited"
    acting = await authority(stack_rig)

    with pytest.raises(NotRunning):
        await stack_rig.fresh().actions.sync_from_git(
            acting, ENV_A, SHOP, snapshot(record), TRIGGER
        )

    assert up_calls(record) == []
    assert (await source_of(stack_rig)).stored_commit == COMMIT_A


async def test_a_git_backed_stack_refuses_a_file_edit_and_a_plain_file_write_and_removal(
    stack_rig: Rig,
) -> None:
    seeded = await seed_stack_row(stack_rig, ENV_A, SHOP, SIMPLE)
    stack_id = await make_git_backed(stack_rig)
    await stacks(stack_rig).files.put_file(stack_id, PLAIN_FILE, content=FILE_BODY, secret=False)
    digest = await stored_file_digest(stack_rig, ADMIN, ENV_A, SHOP)
    managed: list[str] = []

    async def refuse(call: Any) -> None:
        with pytest.raises(StackRejected) as error:
            await call
        assert list(error.value.fields.values()) == [MANAGED]
        managed.append(error.value.reason)

    def actions() -> Any:
        return stack_rig.fresh().actions

    await refuse(
        actions().update(
            ADMIN, ENV_A, SHOP, expected_file_digest=digest, compose_text=SIMPLE + "# edit\n"
        )
    )
    await refuse(
        actions().write_file(ADMIN, ENV_A, SHOP, "new.env", content=FILE_BODY, secret=False)
    )
    await refuse(
        actions().write_file(ADMIN, ENV_A, SHOP, PLAIN_FILE, content="K=2\n", secret=False)
    )
    await refuse(actions().write_file(ADMIN, ENV_A, SHOP, PLAIN_FILE, content="K=3\n", secret=True))
    await refuse(actions().remove_file(ADMIN, ENV_A, SHOP, PLAIN_FILE))
    await actions().update(
        ADMIN,
        ENV_A,
        SHOP,
        expected_file_digest=digest,
        compose_text=SIMPLE,
        variables=[VariableInput(name="LEVEL", value="debug", secret=False, remove=False)],
    )
    written = await actions().write_file(
        ADMIN, ENV_A, SHOP, SECRET_FILE, content=SECRET_BODY, secret=True
    )
    await actions().remove_file(ADMIN, ENV_A, SHOP, SECRET_FILE)

    held = {f.name: f.content for f in await stacks(stack_rig).files.files(stack_id)}
    variables = {v.name for v in await stacks(stack_rig).variables(stack_id)}
    assert seeded.stack_id == stack_id and managed == ["git_managed"] * 5
    assert written.secret and held == {PLAIN_FILE: FILE_BODY} and variables == {"LEVEL"}
    assert (await stored(stack_rig)).compose_file == SIMPLE
    assert await reasons(stack_rig, "stack_updated") == ["git_managed"] * 5


async def test_a_user_deploy_and_redeploy_record_the_stored_commit_as_deployed(
    stack_rig: Rig, record: Path
) -> None:
    actions = stack_rig.fresh().actions
    await create_then_deploy(actions, ADMIN, ENV_A, name=SHOP, compose_text=stack_file(record))
    stack_id = await make_git_backed(stack_rig)
    assert (await source_of(stack_rig)).deployed_commit is None

    await stack_rig.fresh().actions.redeploy(ADMIN, ENV_A, SHOP)
    first = (await source_of(stack_rig)).deployed_commit
    await sources(stack_rig).record_store(stack_id, commit=COMMIT_B)
    with pytest.raises(StackRejected) as edited:
        await stack_rig.fresh().actions.redeploy(
            ADMIN, ENV_A, SHOP, compose_text=stack_file(record, extra="# edit\n")
        )
    await stack_rig.fresh().actions.redeploy(ADMIN, ENV_A, SHOP)

    assert first == COMMIT_A and edited.value.reason == "git_managed"
    assert (await source_of(stack_rig)).deployed_commit == COMMIT_B
    assert await reasons(stack_rig, "stack_redeployed") == ["git_managed"]
