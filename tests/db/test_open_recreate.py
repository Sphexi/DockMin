"""open_recreate: what is stored about a recreate that is under way."""

import sqlite3
from dataclasses import replace
from typing import Any

import pytest

from app.db.engine import Session
from app.db.repositories.clocked import utc_now
from app.db.repositories.open_recreate import OpenRecreate, OpenRecreateRepository
from tests.environment_support import seed_environment

FIRST, SECOND, REPLACEMENT = "a" * 64, "b" * 64, "c" * 64
RULE, OTHER_RULE = 7, 8


@pytest.fixture
async def environment_id(session: Session) -> int:
    return (await seed_environment(session, utc_now, "home")).id


def automated(environment_id: int, container: str, rule_id: int = RULE) -> OpenRecreate:
    return OpenRecreate(
        environment_id,
        container,
        "web",
        "web-recreating-x",
        True,
        "2026-01-01T00:00:00Z",
        stop_timeout=30,
        stop_sent_at="2026-01-01T00:00:30Z",
        stack="shop",
        subsystem="container-updater",
        rule_id=rule_id,
        rule_name="nightly",
        job_run_id=3,
    )


async def test_an_entry_is_read_back_as_written_and_follows_the_replacement(
    session: Session, environment_id: int
) -> None:
    entries = OpenRecreateRepository(session)
    entry = automated(environment_id, FIRST)

    await entries.open_recreate(entry)
    changed = replace(
        entry, replacement_id=REPLACEMENT, replaced=True, start_sent_at="2026-01-01T00:01:00Z"
    )
    await entries.note_replacement(changed)
    await entries.note_reported(environment_id, FIRST, "name_taken")

    stored = await entries.get_open(environment_id, FIRST)
    assert stored is not None and stored.opened_at
    assert stored == replace(changed, reported="name_taken", opened_at=stored.opened_at)


async def test_opening_a_container_again_replaces_its_entry_and_closing_removes_it(
    session: Session, environment_id: int
) -> None:
    entries = OpenRecreateRepository(session)
    await entries.open_recreate(replace(automated(environment_id, FIRST), reported="old"))

    await entries.open_recreate(automated(environment_id, FIRST))
    again = await entries.list_open()
    await entries.close_recreate(environment_id, FIRST)

    assert [entry.reported for entry in again] == [None]
    assert await entries.list_open() == []


async def test_entries_are_listed_for_one_rule_or_all(
    session: Session, environment_id: int
) -> None:
    entries = OpenRecreateRepository(session)
    await entries.open_recreate(automated(environment_id, FIRST))
    await entries.open_recreate(automated(environment_id, SECOND, OTHER_RULE))

    of_rule = await entries.list_open(environment_id=environment_id, rule_id=OTHER_RULE)

    assert [entry.container_id for entry in of_rule] == [SECOND]
    assert len(await entries.list_open()) == 2


async def test_an_entry_goes_with_its_environment(session: Session, environment_id: int) -> None:
    entries = OpenRecreateRepository(session)
    await entries.open_recreate(automated(environment_id, FIRST))

    await session.execute("DELETE FROM environment WHERE id = ?", (environment_id,))

    assert await entries.list_open() == []


@pytest.mark.parametrize(
    "broken",
    [{"container_id": "web"}, {"subsystem": None}, {"replaced": True}, {"actor_user_id": 1}],
    ids=["short-id", "no-actor", "replaced-by-nothing", "two-actors"],
)
async def test_an_entry_that_could_not_be_acted_on_is_refused(
    session: Session, environment_id: int, broken: dict[str, Any]
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        await OpenRecreateRepository(session).open_recreate(
            replace(automated(environment_id, FIRST), **broken)
        )
