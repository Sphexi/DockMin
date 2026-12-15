"""A sync deploys only what the rule's owner and whoever set the stack's source may both deploy."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from app.auth.errors import PermissionDenied, ResourceNotFound
from app.db.repositories.resource_control import ResourceControlRepository
from app.db.repositories.stack import StackRepository
from app.db.repositories.stack_git_source import StackGitSourceRepository
from app.services.access import ResourceKey
from app.services.acting import AutomationAuthority
from app.services.git_source import Snapshot
from app.services.resource_controls import ControlSpec
from app.services.stack_deploy import StackRejected
from tests.access_support import ADMIN, ENV_A, PEER, STANDARD
from tests.automation_support import authority_context, event_rows
from tests.git_support import FakeGitSnapshots
from tests.stack_git_support import (
    COMMIT_B,
    NEW_TOKEN,
    SHOP,
    fields,
    form,
    git_service,
    make_git_backed,
    snapshot,
    source_of,
)
from tests.stack_support import Rig, create_then_deploy, form_variables, read_records

PRIVILEGED = "    privileged: true\n"
BUILD = "    build: .\n"
LEDGER = "ledger"
WITH_LEDGER = f"    volumes: ['{LEDGER}:/data']\nvolumes:\n  {LEDGER}:\n    external: true\n"
TRIGGER = {"trigger": "git"}


@pytest.fixture
def record(tmp_path: Path) -> Path:
    return tmp_path / "compose-record.jsonl"


def compose(record: Path, extra: str = "") -> str:
    return f"services:\n  web:\n    image: nginx:1\n{extra}x-fake:\n  record: {record}\n"


def ups(record: Path) -> int:
    return sum(call["cmd"] == "up" for call in read_records(record)) if record.exists() else 0


async def git_stack(rig: Rig, record: Path, setter: int | None) -> None:
    """Deploy a Git-backed stack whose source the user with this id set; None when not recorded."""
    await create_then_deploy(
        rig.services.actions, STANDARD, ENV_A, name=SHOP, compose_text=compose(record)
    )
    await make_git_backed(rig)
    stack = await StackRepository(rig.db, rig.registry.vault, rig.clock).get(ENV_A, SHOP)
    assert stack is not None
    if setter is not None:
        sources = StackGitSourceRepository(rig.db, rig.registry.vault, rig.clock)
        await sources.record_setter(stack.id, setter)
    await asyncio.to_thread(record.unlink, missing_ok=True)


async def owner_authority(rig: Rig) -> AutomationAuthority:
    context = await authority_context(
        rig.db, rig.clock, rig.engine.locks, environment_id=ENV_A, subsystem="stack-git-syncer"
    )
    return context.authority()


async def sync(rig: Rig, text: str, acting: AutomationAuthority | None = None) -> None:
    await rig.fresh().actions.sync_from_git(
        acting or await owner_authority(rig), ENV_A, SHOP, Snapshot(COMMIT_B, text, ()), TRIGGER
    )


async def last_event(rig: Rig) -> dict[str, Any]:
    detail: dict[str, Any] = (await event_rows(rig.db, "stack_redeployed"))[-1]["detail"]
    return detail


@pytest.mark.parametrize(
    ("setter", "recorded"), [(STANDARD.user_id, "standard"), (None, "unknown")]
)
async def test_an_administrators_rule_refuses_restricted_options_from_a_source_no_administrator_set(
    stack_rig: Rig, record: Path, setter: int | None, recorded: str
) -> None:
    await git_stack(stack_rig, record, setter)

    with pytest.raises(StackRejected) as refused:
        await sync(stack_rig, compose(record, PRIVILEGED))

    assert (refused.value.reason, refused.value.restricted) == ("restricted", ("privileged",))
    assert ups(record) == 0
    assert (await last_event(stack_rig))["source_set_by"] == recorded


async def test_a_source_nobody_is_recorded_for_reaches_no_external_volume(
    stack_rig: Rig, record: Path
) -> None:
    await git_stack(stack_rig, record, None)
    stack_rig.host.add_volume(LEDGER)

    with pytest.raises(StackRejected) as refused:
        await sync(stack_rig, compose(record, WITH_LEDGER))

    assert (refused.value.reason, ups(record)) == ("restricted", 0)


async def test_a_sync_stops_when_the_setter_may_no_longer_write_the_stack(
    stack_rig: Rig, record: Path
) -> None:
    await git_stack(stack_rig, record, PEER.user_id)

    with pytest.raises((PermissionDenied, ResourceNotFound)):
        await sync(stack_rig, compose(record, "    tty: true\n"))

    assert ups(record) == 0


async def test_a_standard_user_who_changes_the_variables_becomes_the_setter(
    stack_rig: Rig, record: Path
) -> None:
    rig = stack_rig
    await git_stack(rig, record, ADMIN.user_id)
    edit = await rig.fresh().queries.edit_context(STANDARD, ENV_A, SHOP)

    await rig.fresh().actions.update(
        STANDARD,
        ENV_A,
        SHOP,
        expected_file_digest=edit.compose_file_digest,
        variables=form_variables(("TAG", "2", False)),
    )

    assert (await source_of(rig)).set_by_user_id == STANDARD.user_id


async def test_a_standard_users_edit_of_the_source_makes_them_the_setter(
    stack_rig: Rig, record: Path
) -> None:
    rig = stack_rig
    await git_stack(rig, record, ADMIN.user_id)

    await git_service(rig, FakeGitSnapshots(snapshot())).update_source(
        STANDARD,
        ENV_A,
        SHOP,
        form=form(ref="other"),
        expected_updated_at=(await source_of(rig)).updated_at,
    )

    assert (await source_of(rig)).set_by_user_id == STANDARD.user_id


async def test_a_build_from_a_source_a_standard_user_set_is_refused(
    stack_rig: Rig, record: Path
) -> None:
    await git_stack(stack_rig, record, STANDARD.user_id)

    with pytest.raises(StackRejected) as refused:
        await sync(stack_rig, compose(record, BUILD))

    assert refused.value.reason == "build_administrator_only"


async def test_restricted_options_deploy_while_the_setter_is_an_administrator_and_not_once_demoted(
    stack_rig: Rig, record: Path
) -> None:
    await git_stack(stack_rig, record, ADMIN.user_id)
    acting = await owner_authority(stack_rig)

    await sync(stack_rig, compose(record, PRIVILEGED), acting)
    await stack_rig.db.execute("UPDATE user SET role = 'standard' WHERE id = ?", (ADMIN.user_id,))
    with pytest.raises(ResourceNotFound):
        await sync(stack_rig, compose(record, f"{PRIVILEGED}    tty: true\n"), acting)

    assert ups(record) == 1


async def test_a_source_a_standard_user_set_reaches_only_the_external_volumes_that_user_may_use(
    stack_rig: Rig, record: Path
) -> None:
    rig = stack_rig
    await git_stack(rig, record, STANDARD.user_id)
    rig.host.add_volume(LEDGER)
    key = ResourceKey(ENV_A, "volume", LEDGER)
    acting = await owner_authority(rig)
    await rig.access.controls.create(ADMIN, key, ControlSpec("write"), expected_digest="")

    with pytest.raises(StackRejected) as hidden:
        await sync(rig, compose(record, WITH_LEDGER), acting)
    await ResourceControlRepository(rig.db, rig.clock).delete_for(ENV_A, "volume", LEDGER)
    await rig.access.controls.create(
        ADMIN, key, ControlSpec("write", is_public=True), expected_digest=""
    )
    await sync(rig, compose(record, WITH_LEDGER), acting)

    assert hidden.value.reason == "restricted" and hidden.value.restricted == ()
    assert ups(record) == 1


async def test_an_administrator_who_saves_a_source_unchanged_or_edited_becomes_its_setter(
    stack_rig: Rig, record: Path
) -> None:
    rig = stack_rig
    await git_stack(rig, record, STANDARD.user_id)
    service = git_service(rig, FakeGitSnapshots(snapshot()))

    async def save(token: str = "") -> None:
        await service.update_source(
            ADMIN,
            ENV_A,
            SHOP,
            form=form(token=token),
            expected_updated_at=(await source_of(rig)).updated_at,
        )

    await save()
    confirmed = (await source_of(rig)).set_by_user_id
    event = (await event_rows(rig.db, "stack_git_source_updated"))[-1]
    await save()
    rows = len(await event_rows(rig.db, "stack_git_source_updated"))
    await save(NEW_TOKEN)

    assert confirmed == ADMIN.user_id
    assert event["detail"]["source_confirmed"] is True
    assert rows == 1
    assert (await source_of(rig)).set_by_user_id == ADMIN.user_id


async def test_an_edit_that_does_not_record_its_author_leaves_the_source_without_one(
    stack_rig: Rig, record: Path
) -> None:
    await git_stack(stack_rig, record, ADMIN.user_id)
    source = await source_of(stack_rig)
    sources = StackGitSourceRepository(stack_rig.db, stack_rig.registry.vault, stack_rig.clock)

    await sources.update(source.stack_id, fields())

    assert (await source_of(stack_rig)).set_by_user_id is None
