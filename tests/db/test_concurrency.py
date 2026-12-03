"""Tests for behaviour across separate connections to one database file."""

import asyncio
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.db.engine import Database, Session, WriteGate, connect
from tests.db.helpers import CREATED_STAMP

NO_WAIT_MS = 0
SHORT_BUSY_MS = 200
GATE_SECONDS = 5.0
NO_GATE_WAIT_SECONDS = 0.01
INSERT_TEAM = "INSERT INTO team (name, created_at) VALUES (?, ?)"
COUNT_TEAMS = "SELECT COUNT(*) FROM team"
TEAM_NAME = "writers"


async def test_open_write_transaction_does_not_block_a_reader_but_does_block_a_second_writer(
    database: Database,
) -> None:
    # A zero busy timeout turns any lock wait into an immediate error, so success proves the
    # reader never waited at all.
    impatient = Database(database.path, busy_timeout_ms=NO_WAIT_MS)
    async with (
        database.session() as writer,
        impatient.session() as reader,
        impatient.session() as rival,
    ):
        async with writer.transaction():
            await writer.execute(INSERT_TEAM, (TEAM_NAME, CREATED_STAMP))

            during = await reader.fetch_one(COUNT_TEAMS)
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                async with rival.transaction():
                    pass

        after = await reader.fetch_one(COUNT_TEAMS)

    assert during is not None
    assert during[0] == 0
    assert after is not None
    assert after[0] == 1


async def test_a_writer_queued_behind_an_open_transaction_leaves_the_worker_to_the_holder(
    database: Database,
) -> None:
    gate = WriteGate(GATE_SECONDS)
    with ThreadPoolExecutor(max_workers=1) as executor:
        holder = Session(connect(database.path, SHORT_BUSY_MS), executor, write_gate=gate)
        waiter = Session(connect(database.path, SHORT_BUSY_MS), executor, write_gate=gate)
        async with holder.transaction():
            await holder.execute(INSERT_TEAM, ("first", CREATED_STAMP))
            queued = asyncio.create_task(waiter.execute(INSERT_TEAM, ("second", CREATED_STAMP)))
            await asyncio.sleep(0)
            await holder.execute(INSERT_TEAM, ("third", CREATED_STAMP))
        await queued
        count = await holder.fetch_one(COUNT_TEAMS)
        await holder.close()
        await waiter.close()

    assert count is not None
    assert count[0] == 3


async def test_a_writer_that_waits_past_the_gate_timeout_fails_as_a_locked_database(
    database: Database,
) -> None:
    gate = WriteGate(NO_GATE_WAIT_SECONDS)
    holder = Session(connect(database.path), write_gate=gate)
    waiter = Session(connect(database.path), write_gate=gate)

    async with holder.transaction():
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            await waiter.execute(INSERT_TEAM, (TEAM_NAME, CREATED_STAMP))
    await holder.close()
    await waiter.close()
