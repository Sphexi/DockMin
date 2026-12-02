"""Tests for app/db/repositories/custom_template.py: caps, exact-title delete and visibility."""

import pytest

from app.db.engine import Session
from app.db.repositories import custom_template as module
from app.db.repositories.custom_template import (
    CustomTemplateRepository,
    StoredCustomTemplate,
    TemplateVariable,
    TooManyTemplatesError,
)
from app.db.repositories.errors import MissingReferenceError
from app.db.repositories.user import UserRepository
from tests.db.helpers import CREATED_AT, CREATED_STAMP, LATER_AT, LATER_STAMP, UNKNOWN_ID, at

COMPOSE = "services:\n  web:\n    image: x\n"
VARIABLES = (
    TemplateVariable("PORT", "8080", False),
    TemplateVariable("PASSWORD", None, True),
)
PAGE_SIZE = 2


async def add(
    repo: CustomTemplateRepository, owner: int, title: str, **changes: object
) -> StoredCustomTemplate:
    values: dict[str, object] = {
        "title": title,
        "description": "",
        "kind": "compose",
        "compose_file": COMPOSE,
        "variables": (),
        "owner_user_id": owner,
    }
    return await repo.insert(**(values | changes))  # type: ignore[arg-type]


@pytest.fixture
async def users(session: Session) -> dict[str, int]:
    users = UserRepository(session, at(CREATED_AT))
    return {
        "ann": (await users.create("ann", "hash", "standard")).id,
        "bob": (await users.create("bob", "hash", "standard")).id,
        "pat": (await users.create("pat", "hash", "administrator")).id,
    }


@pytest.fixture
def repo(session: Session, users: dict[str, int]) -> CustomTemplateRepository:
    return CustomTemplateRepository(session, at(CREATED_AT))


async def test_insert_stores_an_unshared_template_with_its_variables_and_both_stamps(
    repo: CustomTemplateRepository, users: dict[str, int]
) -> None:
    stored = await add(
        repo, users["ann"], "Shop", description="d", kind="swarm", variables=VARIABLES
    )

    fetched = await repo.get(stored.id)

    assert fetched == stored
    assert fetched is not None
    assert (fetched.title, fetched.description, fetched.kind) == ("Shop", "d", "swarm")
    assert fetched.variables == VARIABLES
    assert (fetched.owner_user_id, fetched.shared, fetched.is_git) == (users["ann"], False, False)
    assert (fetched.created_at, fetched.updated_at) == (CREATED_STAMP, CREATED_STAMP)
    assert await repo.get(UNKNOWN_ID) is None


async def test_a_secret_variable_with_a_default_is_refused() -> None:
    with pytest.raises(ValueError, match="no default"):
        TemplateVariable("PASSWORD", "x", True)


async def test_insert_for_a_missing_owner_is_a_domain_error(repo: CustomTemplateRepository) -> None:
    with pytest.raises(MissingReferenceError):
        await add(repo, UNKNOWN_ID, "Shop")


async def test_insert_refuses_past_the_owner_cap_and_past_the_instance_cap(
    repo: CustomTemplateRepository, users: dict[str, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(module, "MAX_PER_OWNER", 2)
    monkeypatch.setattr(module, "MAX_PER_INSTANCE", 3)
    await add(repo, users["ann"], "one")
    await add(repo, users["ann"], "two")

    with pytest.raises(TooManyTemplatesError):
        await add(repo, users["ann"], "three")
    await add(repo, users["bob"], "four")
    with pytest.raises(TooManyTemplatesError):
        await add(repo, users["bob"], "five")

    assert await repo.count_for_owner(users["ann"]) == 2
    assert await repo.count_for_owner(users["bob"]) == 1
    assert await repo.count_all() == 3


async def test_delete_applies_only_to_the_exact_title(
    repo: CustomTemplateRepository, users: dict[str, int]
) -> None:
    stored = await add(repo, users["ann"], "Shop")

    wrong_case = await repo.delete(stored.id, title="shop")
    present = await repo.get(stored.id)
    exact = await repo.delete(stored.id, title="Shop")
    again = await repo.delete(stored.id, title="Shop")

    assert (wrong_case, exact, again) == (False, True, False)
    assert present is not None
    assert await repo.get(stored.id) is None


async def test_delete_takes_the_git_source_with_it_and_get_reports_is_git_while_it_exists(
    repo: CustomTemplateRepository, session: Session, users: dict[str, int]
) -> None:
    stored = await add(repo, users["ann"], "Shop")
    await session.execute(
        "INSERT INTO custom_template_git_source (template_id, repository_url, ref_kind, "
        "ref_name, compose_path, secret_kind, created_at, updated_at) "
        "VALUES (?, 'https://git.example.test/a.git', 'branch', 'main', 'c.yaml', 'none', ?, ?)",
        (stored.id, CREATED_STAMP, CREATED_STAMP),
    )

    with_source = await repo.get(stored.id)
    await repo.delete(stored.id, title="Shop")
    remaining = await session.fetch_one("SELECT count(*) AS total FROM custom_template_git_source")

    assert with_source is not None
    assert with_source.is_git
    assert remaining is not None
    assert remaining["total"] == 0


async def test_update_changes_content_and_stamp_but_not_kind_owner_or_sharing(
    repo: CustomTemplateRepository, session: Session, users: dict[str, int]
) -> None:
    later = CustomTemplateRepository(session, at(LATER_AT))
    stored = await add(repo, users["ann"], "Shop", kind="swarm")
    await repo.set_shared(stored.id, shared=True)

    changed = await later.update(
        stored.id, title="Store", description="new", compose_file="x: 1", variables=VARIABLES
    )

    updated = await later.get(stored.id)
    assert changed
    assert updated is not None
    assert (updated.title, updated.description, updated.compose_file) == ("Store", "new", "x: 1")
    assert updated.variables == VARIABLES
    assert (updated.kind, updated.owner_user_id, updated.shared) == ("swarm", users["ann"], True)
    assert updated.updated_at == LATER_STAMP


async def test_update_with_a_stale_stamp_changes_nothing(
    repo: CustomTemplateRepository, session: Session, users: dict[str, int]
) -> None:
    later = CustomTemplateRepository(session, at(LATER_AT))
    stored = await add(repo, users["ann"], "Shop")

    stale = await later.update(
        stored.id,
        title="Store",
        description="",
        compose_file=COMPOSE,
        variables=(),
        expected_updated_at=LATER_STAMP,
    )
    missing = await later.update(
        UNKNOWN_ID, title="Store", description="", compose_file=COMPOSE, variables=()
    )

    unchanged = await later.get(stored.id)
    assert (stale, missing) == (False, False)
    assert unchanged == stored


async def test_set_shared_flips_the_flag_without_touching_the_stamp(
    repo: CustomTemplateRepository, session: Session, users: dict[str, int]
) -> None:
    later = CustomTemplateRepository(session, at(LATER_AT))
    stored = await add(repo, users["ann"], "Shop")

    shared = await later.set_shared(stored.id, shared=True)
    missing = await later.set_shared(UNKNOWN_ID, shared=True)

    after = await later.get(stored.id)
    assert (shared, missing) == (True, False)
    assert after is not None
    assert (after.shared, after.updated_at) == (True, CREATED_STAMP)


async def test_page_shows_each_user_their_own_and_shared_templates_and_an_administrator_all(
    repo: CustomTemplateRepository, session: Session, users: dict[str, int]
) -> None:
    ann, bob, pat = users["ann"], users["bob"], users["pat"]
    private = await add(repo, ann, "ann-private")
    shared = await add(repo, ann, "ann-shared")
    await repo.set_shared(shared.id, shared=True)
    await add(repo, bob, "bob-private")
    ownerless = await add(repo, bob, "ownerless-private")
    ownerless_shared = await add(repo, bob, "ownerless-shared")
    await repo.set_shared(ownerless_shared.id, shared=True)
    await session.execute(
        "UPDATE custom_template SET owner_user_id = NULL WHERE title LIKE 'ownerless%'"
    )

    async def titles(user_id: int, *, administrator: bool) -> list[str]:
        page = await repo.page(user_id=user_id, administrator=administrator, limit=50)
        return [item.title for item in page.items]

    async def predicate(template_id: int, user_id: int, *, administrator: bool) -> bool:
        stored = await repo.get(template_id)
        assert stored is not None
        return stored.is_visible_to(user_id, administrator=administrator)

    assert await titles(ann, administrator=False) == [
        "ann-private",
        "ann-shared",
        "ownerless-shared",
    ]
    assert await titles(UNKNOWN_ID, administrator=False) == ["ann-shared", "ownerless-shared"]
    assert await titles(pat, administrator=True) == [
        "ann-private",
        "ann-shared",
        "bob-private",
        "ownerless-private",
        "ownerless-shared",
    ]
    assert not await predicate(ownerless.id, ann, administrator=False)
    assert await predicate(ownerless.id, pat, administrator=True)
    assert await predicate(ownerless_shared.id, ann, administrator=False)
    assert await predicate(shared.id, bob, administrator=False)
    assert not await predicate(private.id, bob, administrator=False)


async def test_page_filters_by_text_and_kind_and_pages_by_offset(
    repo: CustomTemplateRepository, users: dict[str, int]
) -> None:
    ann = users["ann"]
    await add(repo, ann, "Alpha web", description="front end")
    await add(repo, ann, "beta", description="Web tier", kind="swarm")
    await add(repo, ann, "Gamma", description="100%_literal")
    await add(repo, ann, "delta", description="other")

    async def titles(**filters: object) -> list[str]:
        page = await repo.page(user_id=ann, administrator=False, limit=50, **filters)  # type: ignore[arg-type]
        return [item.title for item in page.items]

    first = await repo.page(user_id=ann, administrator=False, limit=PAGE_SIZE)
    second = await repo.page(
        user_id=ann, administrator=False, limit=PAGE_SIZE, offset=first.next_offset or 0
    )

    assert await titles(q="WEB") == ["Alpha web", "beta"]
    assert await titles(q="web", kind="swarm") == ["beta"]
    assert await titles(q="%_") == ["Gamma"]
    assert await titles(q="a%") == []
    assert [t.title for t in first.items] == ["Alpha web", "beta"]
    assert first.next_offset == PAGE_SIZE
    assert [t.title for t in second.items] == ["delta", "Gamma"]
    assert second.next_offset is None


async def test_page_refuses_a_negative_offset_and_an_oversized_limit(
    repo: CustomTemplateRepository,
) -> None:
    with pytest.raises(ValueError, match="offset"):
        await repo.page(user_id=1, administrator=True, offset=-1, limit=1)
    with pytest.raises(ValueError, match="limit"):
        await repo.page(user_id=1, administrator=True, limit=501)


def test_the_cap_constants_are_the_documented_ones() -> None:
    assert (module.MAX_PER_OWNER, module.MAX_PER_INSTANCE) == (100, 1000)
