"""Editing and detaching a stack's Git source, and the source shown on the stack's detail."""

import ssl

import pytest

from app.db.repositories.stack_git_source import GitSourceFields
from app.git_remote.slots import GitFetchSlots
from app.services.activity import ActivityRecorder
from app.services.object_inspector import EngineObjectInspector
from app.services.stack_deploy import ChangedSinceReview, StackRejected
from app.wiring.access import build_access_services, build_host_clients
from app.wiring.stacks import build_stack_services
from tests.access_support import ADMIN, ENV_A
from tests.git_support import FakeGitSnapshots
from tests.stack_git_support import (
    BRANCH,
    COMMIT_A,
    COMPOSE_PATH,
    FILE_BODY,
    NEW_TOKEN,
    NEXT,
    OTHER_HOST_REPOSITORY,
    PIN,
    PLAIN_FILE,
    REPOSITORY,
    SHOP,
    SIMPLE,
    TOKEN,
    USERNAME,
    fields,
    form,
    git_service,
    make_git_backed,
    snapshot,
    source_of,
    sources,
    stacks,
    stored,
)
from tests.stack_support import Rig

SAME_HOST_OTHER_PATH = "https://git.example.test/team/fork.git"


async def git_stack(rig: Rig, *, token: str | None = None, username: str | None = None) -> int:
    created = await rig.services.actions.create(ADMIN, ENV_A, name=SHOP, compose_text=SIMPLE)
    await make_git_backed(rig)
    await sources(rig).record_setter(created.stack_id, ADMIN.user_id)
    await stacks(rig).files.put_file(created.stack_id, PLAIN_FILE, content=FILE_BODY, secret=False)
    if token is not None:
        edited = GitSourceFields(REPOSITORY, "branch", BRANCH, COMPOSE_PATH, username)
        await sources(rig).update(created.stack_id, edited, token=token)
        await sources(rig).record_store(created.stack_id, commit=COMMIT_A)
        await sources(rig).record_check(created.stack_id, remote_commit=COMMIT_A, code=None)
    return created.stack_id


async def test_moving_the_ref_stores_only_the_source_and_names_the_previous_ref(
    stack_rig: Rig,
) -> None:
    await git_stack(stack_rig)
    before = await source_of(stack_rig)
    fake = FakeGitSnapshots(snapshot())

    await git_service(stack_rig, fake).update_source(
        ADMIN,
        ENV_A,
        SHOP,
        form=form(ref_kind="commit", ref=PIN),
        expected_updated_at=before.updated_at,
    )

    after = await source_of(stack_rig)
    event = (await stack_rig.rows("stack_git_source_updated"))[-1]
    assert (after.ref_kind, after.ref) == ("commit", PIN)
    assert (after.stored_commit, after.remote_commit, after.last_check_code) == (
        COMMIT_A,
        None,
        None,
    )
    assert fake.calls == [] and (await stored(stack_rig)).compose_file == SIMPLE
    assert event["detail"]["changed"] == "ref_kind,ref"
    assert (event["detail"]["ref_kind_before"], event["detail"]["ref_before"]) == ("branch", BRANCH)
    assert (event["detail"]["ref_kind"], event["detail"]["ref"]) == ("commit", PIN)


async def test_the_token_is_kept_on_the_same_host_cleared_on_another_and_replaced_when_given(
    stack_rig: Rig,
) -> None:
    stack_id = await git_stack(stack_rig, token=TOKEN, username=USERNAME)
    service = git_service(stack_rig, FakeGitSnapshots(snapshot()))

    async def edit(**given: str) -> None:
        current = await source_of(stack_rig)
        await service.update_source(
            ADMIN,
            ENV_A,
            SHOP,
            form=form(**given),
            expected_updated_at=current.updated_at,
        )

    await edit(ref="release", username=USERNAME)
    kept = await source_of(stack_rig)
    kept_token = sources(stack_rig).open_credential(kept)
    await edit(repository_url=OTHER_HOST_REPOSITORY, ref="release", username=USERNAME)
    cleared = await source_of(stack_rig)
    await sources(stack_rig).update(stack_id, fields(url=OTHER_HOST_REPOSITORY), token=TOKEN)
    await edit(repository_url=REPOSITORY, ref=BRANCH, username=USERNAME, token=NEW_TOKEN)
    replaced = await source_of(stack_rig)

    events = await stack_rig.rows("stack_git_source_updated")
    assert kept_token == TOKEN and kept.username == USERNAME
    assert not cleared.has_token and cleared.username is None
    assert sources(stack_rig).open_credential(replaced) == NEW_TOKEN
    assert events[1]["detail"]["credential_cleared"] is True
    assert events[2]["detail"]["credential_changed"] is True
    assert TOKEN not in str(events) and NEW_TOKEN not in str(events)


async def test_a_new_repository_path_on_the_same_host_clears_the_token_unless_one_is_given(
    stack_rig: Rig,
) -> None:
    await git_stack(stack_rig, token=TOKEN, username=USERNAME)
    service = git_service(stack_rig, FakeGitSnapshots(snapshot()))

    async def edit(**given: str) -> None:
        current = await source_of(stack_rig)
        await service.update_source(
            ADMIN, ENV_A, SHOP, form=form(**given), expected_updated_at=current.updated_at
        )

    await edit(repository_url=SAME_HOST_OTHER_PATH, username=USERNAME, token=NEW_TOKEN)
    replaced = await source_of(stack_rig)
    await edit(repository_url=REPOSITORY, username=USERNAME)
    cleared = await source_of(stack_rig)

    events = await stack_rig.rows("stack_git_source_updated")
    assert sources(stack_rig).open_credential(replaced) == NEW_TOKEN
    assert not cleared.has_token and cleared.username is None
    assert events[1]["detail"]["credential_cleared"] is True


async def test_building_the_stack_services_reads_no_trust_store(
    stack_rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbidden() -> ssl.SSLContext:
        raise AssertionError("the trust store was read while building")

    monkeypatch.setattr("app.services.git_sync.system_trust_context", forbidden)
    recorder = ActivityRecorder(stack_rig.db, stack_rig.clock)
    inspector = EngineObjectInspector(
        build_host_clients(stack_rig.db, stack_rig.runtime, stack_rig.engine)
    )
    access = build_access_services(stack_rig.db, stack_rig.runtime, inspector, recorder)

    services = build_stack_services(
        stack_rig.db,
        stack_rig.database,
        stack_rig.runtime,
        stack_rig.engine,
        stack_rig.registry.registries,
        access,
        inspector,
        recorder,
        git_slots=GitFetchSlots(),
    )

    assert services.git is not None


async def test_an_edit_that_changes_nothing_writes_no_row_and_a_stale_stamp_is_refused(
    stack_rig: Rig,
) -> None:
    await git_stack(stack_rig)
    current = await source_of(stack_rig)
    service = git_service(stack_rig, FakeGitSnapshots(snapshot()))

    await service.update_source(
        ADMIN, ENV_A, SHOP, form=form(), expected_updated_at=current.updated_at
    )
    with pytest.raises(ChangedSinceReview):
        await service.update_source(
            ADMIN, ENV_A, SHOP, form=form(ref="other"), expected_updated_at="2000-01-01T00:00:00Z"
        )

    assert await source_of(stack_rig) == current
    refusal = (await stack_rig.rows("stack_git_source_updated"))[-1]
    assert [row["result"] for row in await stack_rig.rows("stack_git_source_updated")] == [
        "failure"
    ]
    assert refusal["detail"]["reason"] == "changed_since_review"


async def test_detaching_keeps_the_files_and_makes_the_stack_editable(stack_rig: Rig) -> None:
    stack_id = await git_stack(stack_rig)
    row = await stored(stack_rig)
    service = git_service(stack_rig, FakeGitSnapshots(snapshot()))
    actions = stack_rig.services.actions
    with pytest.raises(StackRejected) as managed:
        await actions.update(
            ADMIN, ENV_A, SHOP, expected_file_digest=row.compose_file_digest, compose_text=NEXT
        )
    current = await source_of(stack_rig)

    with pytest.raises(ChangedSinceReview):
        await service.detach(ADMIN, ENV_A, SHOP, expected_updated_at="2000-01-01T00:00:00Z")
    await service.detach(ADMIN, ENV_A, SHOP, expected_updated_at=current.updated_at)
    await stack_rig.fresh().actions.update(
        ADMIN, ENV_A, SHOP, expected_file_digest=row.compose_file_digest, compose_text=NEXT
    )

    event = (await stack_rig.rows("stack_git_source_removed"))[-1]
    files = {f.name: f.content for f in await stacks(stack_rig).files.files(stack_id)}
    assert managed.value.reason == "git_managed"
    assert await sources(stack_rig).get(stack_id) is None
    assert files == {PLAIN_FILE: FILE_BODY} and (await stored(stack_rig)).compose_file == NEXT
    assert (event["result"], event["detail"]["repository"]) == ("success", REPOSITORY)
    assert event["detail"]["stored_commit"] == COMMIT_A
    with pytest.raises(StackRejected) as detached:
        await service.update_source(
            ADMIN, ENV_A, SHOP, form=form(), expected_updated_at=current.updated_at
        )
    assert detached.value.reason == "not_git_backed"


async def test_the_detail_carries_the_source_for_a_git_stack_and_none_otherwise(
    stack_rig: Rig,
) -> None:
    await git_stack(stack_rig, token=TOKEN, username=USERNAME)
    await stack_rig.services.actions.create(ADMIN, ENV_A, name="plain", compose_text=SIMPLE)
    services = stack_rig.fresh()

    detail = await services.details.detail(ADMIN, ENV_A, SHOP)
    plain = await services.details.detail(ADMIN, ENV_A, "plain")

    view = detail.git
    assert view is not None and plain.git is None
    assert (view.repository, view.ref_kind, view.ref, view.pinned) == (
        REPOSITORY,
        "branch",
        BRANCH,
        False,
    )
    assert (view.stored_commit, view.deployed_commit, view.remote_commit) == (
        COMMIT_A,
        None,
        COMMIT_A,
    )
    assert (view.has_token, view.username) == (True, USERNAME)
    assert TOKEN not in repr(detail)
