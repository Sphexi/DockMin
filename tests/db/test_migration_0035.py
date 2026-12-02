"""Migration 0035: the per-channel unsent count table and the outbox index by channel and key."""

import sqlite3
from pathlib import Path

import pytest

from app.db.engine import connect
from app.db.migrations import migrate
from tests.db.backup_support import migrations_up_to
from tests.db.helpers import CREATED_STAMP

PREVIOUS_VERSION = 34
MIGRATION_VERSION = 35
CHANNEL_ID = 1
OTHER_CHANNEL_ID = 2
UNKNOWN_CHANNEL_ID = 9999
EVENT_TYPE = "container_removed"
MAX_EVENT_TYPE = 64
COUNT = 3
OUTBOX_INDEX = "idx_notification_outbox_channel_event_type"
SELECT_OUTBOX = "SELECT * FROM notification_outbox ORDER BY id"
SELECT_COUNTS = "SELECT channel_id, event_type, count FROM notification_unsent_count"
INSERT_CHANNEL = (
    "INSERT INTO notification_channel (id, name, kind, settings, created_at, updated_at) "
    "VALUES (?, ?, 'ntfy', '{}', ?, ?)"
)
INSERT_EVENT = (
    "INSERT INTO activity_event (id, category, actor_type, actor_subsystem, target_type, action, "
    "result, occurred_at) VALUES (?, 'automation', 'subsystem', 'container-updater', 'x', 'y', "
    "'success', ?)"
)
INSERT_OUTBOX = (
    "INSERT INTO notification_outbox (channel_id, event_id, event_type, attempts, "
    "next_attempt_at, created_at) VALUES (?, ?, ?, ?, ?, ?)"
)
INSERT_COUNT = (
    "INSERT INTO notification_unsent_count (channel_id, event_type, count) VALUES (?, ?, ?)"
)


def add_channel(connection: sqlite3.Connection, channel_id: int) -> None:
    connection.execute(
        INSERT_CHANNEL, (channel_id, f"channel {channel_id}", CREATED_STAMP, CREATED_STAMP)
    )


@pytest.fixture
def previous(tmp_path: Path) -> sqlite3.Connection:
    connection = connect(tmp_path / "dockmin.db")
    migrate(connection, migrations_up_to(PREVIOUS_VERSION, tmp_path / "previous"))
    add_channel(connection, CHANNEL_ID)
    connection.execute(INSERT_EVENT, (1, CREATED_STAMP))
    connection.execute(INSERT_EVENT, (2, CREATED_STAMP))
    connection.execute(INSERT_OUTBOX, (CHANNEL_ID, 1, EVENT_TYPE, 0, CREATED_STAMP, CREATED_STAMP))
    connection.execute(INSERT_OUTBOX, (CHANNEL_ID, 2, "x", 2, CREATED_STAMP, CREATED_STAMP))
    return connection


@pytest.fixture
def channels(raw_connection: sqlite3.Connection) -> sqlite3.Connection:
    add_channel(raw_connection, CHANNEL_ID)
    add_channel(raw_connection, OTHER_CHANNEL_ID)
    return raw_connection


def test_the_migration_keeps_every_outbox_row_and_adds_an_empty_count_table_and_the_index(
    previous: sqlite3.Connection,
    tmp_path: Path,
) -> None:
    before = [tuple(row) for row in previous.execute(SELECT_OUTBOX)]

    migrate(previous, migrations_up_to(MIGRATION_VERSION, tmp_path / "this"))

    version = previous.execute("SELECT max(version) FROM schema_migration").fetchone()[0]
    indexed = previous.execute(
        f"SELECT name FROM pragma_index_info('{OUTBOX_INDEX}') ORDER BY seqno"
    )
    assert version == MIGRATION_VERSION
    assert [tuple(row) for row in previous.execute(SELECT_OUTBOX)] == before
    assert previous.execute(SELECT_COUNTS).fetchall() == []
    assert [row["name"] for row in indexed] == ["channel_id", "event_type"]


def test_the_cap_count_reads_the_outbox_through_the_channel_and_key_index(
    channels: sqlite3.Connection,
) -> None:
    plan = channels.execute(
        "EXPLAIN QUERY PLAN SELECT count(*) FROM notification_outbox "
        "WHERE channel_id = ? AND event_type = ?",
        (CHANNEL_ID, EVENT_TYPE),
    )

    details = " ".join(row["detail"] for row in plan)
    assert f"COVERING INDEX {OUTBOX_INDEX}" in details


def test_deleting_a_channel_removes_its_counts_and_keeps_other_channels_counts(
    channels: sqlite3.Connection,
) -> None:
    channels.execute(INSERT_COUNT, (CHANNEL_ID, EVENT_TYPE, COUNT))
    channels.execute(INSERT_COUNT, (OTHER_CHANNEL_ID, EVENT_TYPE, 1))

    channels.execute("DELETE FROM notification_channel WHERE id = ?", (CHANNEL_ID,))

    assert [tuple(row) for row in channels.execute(SELECT_COUNTS)] == [
        (OTHER_CHANNEL_ID, EVENT_TYPE, 1)
    ]


def test_the_count_table_refuses_a_bad_count_key_or_channel(
    channels: sqlite3.Connection,
) -> None:
    channels.execute(INSERT_COUNT, (CHANNEL_ID, EVENT_TYPE, 1))

    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        channels.execute(INSERT_COUNT, (OTHER_CHANNEL_ID, EVENT_TYPE, 0))
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        channels.execute(INSERT_COUNT, (OTHER_CHANNEL_ID, EVENT_TYPE, -1))
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        channels.execute(INSERT_COUNT, (OTHER_CHANNEL_ID, "", 1))
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        channels.execute(INSERT_COUNT, (OTHER_CHANNEL_ID, "Container-Removed", 1))
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        channels.execute(INSERT_COUNT, (OTHER_CHANNEL_ID, "x" * (MAX_EVENT_TYPE + 1), 1))
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        channels.execute(INSERT_COUNT, (CHANNEL_ID, EVENT_TYPE, 2))
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        channels.execute(INSERT_COUNT, (UNKNOWN_CHANNEL_ID, EVENT_TYPE, 1))
