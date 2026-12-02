"""Tests for app/db/repositories/stack_git_source.py: sealing, updates, records and removal."""

import pytest

from app.crypto.envelope import SecretLocation
from app.crypto.registry import STACK_GIT_SOURCE_SECRET
from app.crypto.vault import Vault
from app.db.engine import DatabaseError, Session
from app.db.repositories.errors import DuplicateError, MissingReferenceError
from app.db.repositories.registry_credential import SecretUnreadableError
from app.db.repositories.stack_git_source import (
    KEEP_TOKEN,
    GitSourceFields,
    StackGitSourceRepository,
)
from tests.crypto.helpers import FIRST_KEY, vault_with
from tests.db.helpers import CREATED_AT, CREATED_STAMP, LATER_AT, LATER_STAMP, UNKNOWN_ID, at

TOKEN = "token-sentinel-value"
OTHER_TOKEN = "other-token-sentinel"
USER = "deploy-user"
COMMIT = "a" * 40
OTHER_COMMIT = "b" * 40
THIRD_COMMIT = "c" * 40
URL = "https://git.example.test/team/app.git"
CODE = "git_remote_error"
FIRST_STACK, SECOND_STACK = 1, 2
DIRECTORIES = {"shop": "1" * 32, "blog": "2" * 32}


def fields(**changes: object) -> GitSourceFields:
    values: dict[str, object] = {
        "repository_url": URL,
        "ref_kind": "branch",
        "ref": "main",
        "compose_path": "compose.yaml",
        "username": USER,
    }
    return GitSourceFields(**(values | changes))  # type: ignore[arg-type]


@pytest.fixture
def vault() -> Vault:
    return vault_with(FIRST_KEY)


@pytest.fixture
async def stacks(session: Session) -> None:
    await session.execute(
        "INSERT INTO environment (name, type, connection_kind, socket_path, created_at, "
        "updated_at) VALUES ('one', 'standalone', 'unix_socket', '/run/one.sock', ?, ?)",
        (CREATED_STAMP, CREATED_STAMP),
    )
    for name in ("shop", "blog"):
        await session.execute(
            "INSERT INTO stack (environment_id, name, kind, origin, project_directory, "
            "compose_file, compose_file_digest, created_at, updated_at) "
            "VALUES (1, ?, 'compose', 'created', ?, 'services: {}', ?, ?, ?)",
            (name, DIRECTORIES[name], "d" * 64, CREATED_STAMP, CREATED_STAMP),
        )


@pytest.fixture
def repo(session: Session, vault: Vault, stacks: None) -> StackGitSourceRepository:
    return StackGitSourceRepository(session, vault, at(CREATED_AT))


async def test_insert_seals_the_token_against_the_row_and_open_credential_returns_it(
    repo: StackGitSourceRepository, session: Session, vault: Vault
) -> None:
    stored = await repo.insert(FIRST_STACK, fields(), token=TOKEN)

    raw = await session.fetch_one("SELECT secret_ciphertext FROM stack_git_source")
    assert raw is not None
    assert raw["secret_ciphertext"] != TOKEN
    location = SecretLocation(
        STACK_GIT_SOURCE_SECRET.table, STACK_GIT_SOURCE_SECRET.column, stored.id
    )
    assert vault.open(raw["secret_ciphertext"], location) == TOKEN
    assert repo.open_credential(stored) == TOKEN
    assert (stored.secret_kind, stored.has_token, stored.username) == ("static", True, USER)
    assert (stored.created_at, stored.updated_at) == (CREATED_STAMP, CREATED_STAMP)
    assert TOKEN not in repr(stored)
    assert USER not in repr(stored)


async def test_a_ciphertext_moved_to_another_row_cannot_be_opened(
    repo: StackGitSourceRepository, session: Session
) -> None:
    first = await repo.insert(FIRST_STACK, fields(), token=TOKEN)
    second = await repo.insert(SECOND_STACK, fields(), token=OTHER_TOKEN)
    await session.execute(
        "UPDATE stack_git_source SET secret_ciphertext = "
        "(SELECT secret_ciphertext FROM stack_git_source WHERE id = ?) WHERE id = ?",
        (first.id, second.id),
    )

    moved = await repo.get(SECOND_STACK)

    assert moved is not None
    with pytest.raises(SecretUnreadableError):
        repo.open_credential(moved)


async def test_open_credential_is_refused_inside_a_transaction(
    repo: StackGitSourceRepository, session: Session
) -> None:
    stored = await repo.insert(FIRST_STACK, fields(), token=TOKEN)

    async with session.transaction():
        with pytest.raises(DatabaseError):
            repo.open_credential(stored)


async def test_a_source_with_no_token_stores_no_username_and_opens_to_none(
    repo: StackGitSourceRepository,
) -> None:
    stored = await repo.insert(FIRST_STACK, fields(), token=None)

    assert (stored.secret_kind, stored.has_token, stored.username) == ("none", False, None)
    assert repo.open_credential(stored) is None


async def test_update_keeps_replaces_or_removes_the_token_and_clears_what_it_invalidates(
    repo: StackGitSourceRepository, session: Session, vault: Vault
) -> None:
    later = StackGitSourceRepository(session, vault, at(LATER_AT))
    await repo.insert(FIRST_STACK, fields(), token=TOKEN)
    await repo.record_store(FIRST_STACK, commit=COMMIT)
    await repo.record_deploy(FIRST_STACK, commit=OTHER_COMMIT)
    await repo.record_check(FIRST_STACK, remote_commit=THIRD_COMMIT, code=None)

    kept = await later.update(FIRST_STACK, fields(ref="dev", username="renamed"))
    after_keep = await later.get(FIRST_STACK)
    assert kept
    assert after_keep is not None
    assert later.open_credential(after_keep) == TOKEN
    assert (after_keep.ref, after_keep.username, after_keep.updated_at) == (
        "dev",
        "renamed",
        LATER_STAMP,
    )
    assert (after_keep.stored_commit, after_keep.deployed_commit) == (COMMIT, OTHER_COMMIT)
    assert (after_keep.remote_commit, after_keep.last_checked_at, after_keep.last_check_code) == (
        None,
        None,
        None,
    )

    await later.update(FIRST_STACK, fields(), token=OTHER_TOKEN)
    replaced = await later.get(FIRST_STACK)
    assert replaced is not None
    assert later.open_credential(replaced) == OTHER_TOKEN

    await later.update(FIRST_STACK, fields(), token=None)
    removed = await later.get(FIRST_STACK)
    assert removed is not None
    assert (removed.secret_kind, removed.username, later.open_credential(removed)) == (
        "none",
        None,
        None,
    )


async def test_update_with_a_stale_stamp_changes_nothing_and_a_missing_row_reports_false(
    repo: StackGitSourceRepository, session: Session, vault: Vault
) -> None:
    later = StackGitSourceRepository(session, vault, at(LATER_AT))
    await repo.insert(FIRST_STACK, fields(), token=TOKEN)

    stale = await later.update(FIRST_STACK, fields(ref="dev"), expected_updated_at=LATER_STAMP)
    current = await later.update(FIRST_STACK, fields(ref="dev"), expected_updated_at=CREATED_STAMP)
    missing = await later.update(SECOND_STACK, fields())

    stored = await later.get(FIRST_STACK)
    assert (stale, current, missing) == (False, True, False)
    assert stored is not None
    assert stored.ref == "dev"


async def test_update_clears_a_derived_secret_cache_and_keeps_the_long_lived_token(
    repo: StackGitSourceRepository, session: Session
) -> None:
    stored = await repo.insert(FIRST_STACK, fields(), token=TOKEN)
    await session.execute(
        "UPDATE stack_git_source SET secret_kind = 'derived', derived_secret_ciphertext = 'x', "
        "derived_secret_expires_at = ?, derived_secret_refreshed_at = ? WHERE id = ?",
        (LATER_STAMP, CREATED_STAMP, stored.id),
    )

    await repo.update(FIRST_STACK, fields(ref="dev"), token=KEEP_TOKEN)

    updated = await repo.get(FIRST_STACK)
    assert updated is not None
    assert updated.secret_kind == "derived"
    assert repo.open_credential(updated) == TOKEN
    assert (
        updated.derived_secret_ciphertext,
        updated.derived_secret_expires_at,
        updated.derived_secret_refreshed_at,
    ) == (None, None, None)


async def test_records_leave_the_edit_stamp_alone_and_a_failed_check_keeps_the_remote_commit(
    repo: StackGitSourceRepository, session: Session, vault: Vault
) -> None:
    later = StackGitSourceRepository(session, vault, at(LATER_AT))
    await repo.insert(FIRST_STACK, fields(), token=None)

    await later.record_check(FIRST_STACK, remote_commit=COMMIT, code=None)
    await later.record_check(FIRST_STACK, remote_commit=None, code=CODE)
    await later.record_store(FIRST_STACK, commit=OTHER_COMMIT)
    await later.record_deploy(FIRST_STACK, commit=THIRD_COMMIT)

    stored = await later.get(FIRST_STACK)
    assert stored is not None
    assert (stored.remote_commit, stored.last_check_code, stored.last_checked_at) == (
        COMMIT,
        CODE,
        LATER_STAMP,
    )
    assert (stored.stored_commit, stored.deployed_commit) == (OTHER_COMMIT, THIRD_COMMIT)
    assert stored.updated_at == CREATED_STAMP


async def test_a_commit_that_is_not_40_lower_case_hex_is_refused(
    repo: StackGitSourceRepository,
) -> None:
    await repo.insert(FIRST_STACK, fields(), token=None)

    with pytest.raises(ValueError, match="commit id"):
        await repo.record_store(FIRST_STACK, commit="A" * 40)
    with pytest.raises(ValueError, match="commit id"):
        await repo.record_deploy(FIRST_STACK, commit="a" * 39)
    with pytest.raises(ValueError, match="commit id"):
        await repo.record_check(FIRST_STACK, remote_commit="a" * 64, code=None)


async def test_a_check_code_that_is_not_a_reason_code_is_refused(
    repo: StackGitSourceRepository,
) -> None:
    await repo.insert(FIRST_STACK, fields(), token=None)

    with pytest.raises(ValueError, match="check code"):
        await repo.record_check(FIRST_STACK, remote_commit=None, code="remote said: no")


async def test_records_on_a_missing_source_report_false(repo: StackGitSourceRepository) -> None:
    assert not await repo.record_check(UNKNOWN_ID, remote_commit=COMMIT, code=None)
    assert not await repo.record_store(UNKNOWN_ID, commit=COMMIT)
    assert not await repo.record_deploy(UNKNOWN_ID, commit=COMMIT)


async def test_a_second_source_for_a_stack_or_one_for_no_stack_is_a_domain_error(
    repo: StackGitSourceRepository,
) -> None:
    await repo.insert(FIRST_STACK, fields(), token=None)

    with pytest.raises(DuplicateError):
        await repo.insert(FIRST_STACK, fields(), token=None)
    with pytest.raises(MissingReferenceError):
        await repo.insert(UNKNOWN_ID, fields(), token=None)


async def test_an_empty_token_is_refused(repo: StackGitSourceRepository) -> None:
    with pytest.raises(ValueError, match="token"):
        await repo.insert(FIRST_STACK, fields(), token="")


async def test_delete_removes_the_source_and_deleting_the_stack_removes_it_too(
    repo: StackGitSourceRepository, session: Session
) -> None:
    await repo.insert(FIRST_STACK, fields(), token=TOKEN)
    await repo.insert(SECOND_STACK, fields(), token=None)

    deleted = await repo.delete(FIRST_STACK)
    again = await repo.delete(FIRST_STACK)
    await session.execute("DELETE FROM stack WHERE id = ?", (SECOND_STACK,))

    assert (deleted, again) == (True, False)
    assert await repo.get(FIRST_STACK) is None
    assert await repo.get(SECOND_STACK) is None
