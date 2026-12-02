"""Tests for app/db/repositories/custom_template_git_source.py: sealing, records and removal."""

import pytest

from app.crypto.envelope import SecretLocation
from app.crypto.registry import STACK_GIT_SOURCE_SECRET, TEMPLATE_GIT_SOURCE_SECRET
from app.crypto.vault import Vault
from app.db.engine import DatabaseError, Session
from app.db.repositories.custom_template_git_source import CustomTemplateGitSourceRepository
from app.db.repositories.errors import DuplicateError, MissingReferenceError
from app.db.repositories.registry_credential import SecretUnreadableError
from app.db.repositories.stack_git_source import GitSourceFields
from tests.crypto.helpers import FIRST_KEY, vault_with
from tests.db.helpers import CREATED_AT, CREATED_STAMP, LATER_AT, LATER_STAMP, UNKNOWN_ID, at

TOKEN = "template-token-sentinel"
OTHER_TOKEN = "other-template-token"
COMMIT = "a" * 40
CODE = "git_remote_error"
TEMPLATE = 1
SOURCE = GitSourceFields(
    repository_url="https://git.example.test/team/app.git",
    ref_kind="tag",
    ref="v1.0",
    compose_path="deploy/compose.yaml",
    username="reader",
)


@pytest.fixture
def vault() -> Vault:
    return vault_with(FIRST_KEY)


@pytest.fixture
async def template(session: Session) -> None:
    await session.execute(
        "INSERT INTO custom_template (title, kind, compose_file, created_at, updated_at) "
        "VALUES ('Shop', 'compose', 'services: {}', ?, ?)",
        (CREATED_STAMP, CREATED_STAMP),
    )


@pytest.fixture
def repo(session: Session, vault: Vault, template: None) -> CustomTemplateGitSourceRepository:
    return CustomTemplateGitSourceRepository(session, vault, at(CREATED_AT))


async def test_insert_seals_the_token_in_this_tables_column_against_the_row_id(
    repo: CustomTemplateGitSourceRepository, session: Session, vault: Vault
) -> None:
    stored = await repo.insert(TEMPLATE, SOURCE, token=TOKEN)

    raw = await session.fetch_one("SELECT secret_ciphertext FROM custom_template_git_source")
    assert raw is not None
    own = SecretLocation(
        TEMPLATE_GIT_SOURCE_SECRET.table, TEMPLATE_GIT_SOURCE_SECRET.column, stored.id
    )
    stack_table = SecretLocation(
        STACK_GIT_SOURCE_SECRET.table, STACK_GIT_SOURCE_SECRET.column, stored.id
    )
    assert vault.open(raw["secret_ciphertext"], own) == TOKEN
    with pytest.raises(Exception, match=r".+"):
        vault.open(raw["secret_ciphertext"], stack_table)
    assert repo.open_credential(stored) == TOKEN
    assert (stored.template_id, stored.secret_kind, stored.username) == (
        TEMPLATE,
        "static",
        "reader",
    )
    assert (stored.ref_kind, stored.ref, stored.compose_path) == (
        "tag",
        "v1.0",
        "deploy/compose.yaml",
    )
    assert TOKEN not in repr(stored)


async def test_open_credential_is_refused_inside_a_transaction_and_a_wrong_key_is_unreadable(
    repo: CustomTemplateGitSourceRepository, session: Session
) -> None:
    stored = await repo.insert(TEMPLATE, SOURCE, token=TOKEN)
    other = CustomTemplateGitSourceRepository(
        session, vault_with(FIRST_KEY, instance_id="c" * 32), at(CREATED_AT)
    )

    async with session.transaction():
        with pytest.raises(DatabaseError):
            repo.open_credential(stored)
    with pytest.raises(SecretUnreadableError):
        other.open_credential(stored)


async def test_update_replaces_and_removes_the_token_and_a_removed_token_drops_the_username(
    repo: CustomTemplateGitSourceRepository, session: Session, vault: Vault
) -> None:
    later = CustomTemplateGitSourceRepository(session, vault, at(LATER_AT))
    await repo.insert(TEMPLATE, SOURCE, token=TOKEN)

    await later.update(TEMPLATE, SOURCE, token=OTHER_TOKEN)
    replaced = await later.get(TEMPLATE)
    await later.update(TEMPLATE, SOURCE, token=None)
    removed = await later.get(TEMPLATE)

    assert replaced is not None
    assert removed is not None
    assert later.open_credential(replaced) == OTHER_TOKEN
    assert replaced.updated_at == LATER_STAMP
    assert (removed.secret_kind, removed.username, later.open_credential(removed)) == (
        "none",
        None,
        None,
    )


async def test_records_set_the_stored_commit_and_the_check_without_touching_the_edit_stamp(
    repo: CustomTemplateGitSourceRepository, session: Session, vault: Vault
) -> None:
    later = CustomTemplateGitSourceRepository(session, vault, at(LATER_AT))
    await repo.insert(TEMPLATE, SOURCE, token=None)

    await later.record_store(TEMPLATE, commit=COMMIT)
    await later.record_check(TEMPLATE, code=CODE)

    stored = await later.get(TEMPLATE)
    assert stored is not None
    assert (stored.stored_commit, stored.last_check_code, stored.last_checked_at) == (
        COMMIT,
        CODE,
        LATER_STAMP,
    )
    assert stored.updated_at == CREATED_STAMP
    with pytest.raises(ValueError, match="check code"):
        await later.record_check(TEMPLATE, code="Bad Code")


async def test_a_second_source_or_one_for_no_template_is_a_domain_error_and_delete_reports_it(
    repo: CustomTemplateGitSourceRepository, session: Session
) -> None:
    await repo.insert(TEMPLATE, SOURCE, token=None)

    with pytest.raises(DuplicateError):
        await repo.insert(TEMPLATE, SOURCE, token=None)
    with pytest.raises(MissingReferenceError):
        await repo.insert(UNKNOWN_ID, SOURCE, token=None)
    deleted = await repo.delete(TEMPLATE)
    again = await repo.delete(TEMPLATE)

    assert (deleted, again) == (True, False)
    assert not await repo.record_check(TEMPLATE, code=None)
