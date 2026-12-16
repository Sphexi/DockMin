"""Migration 0042: activity_event checks the shape of a subsystem name and indexes stack events."""

import shutil
import sqlite3
from pathlib import Path

import pytest

from app.db.engine import connect
from app.db.migrations import MigrationError
from tests.db.helpers import CREATED_STAMP
from tests.db.migration_support import (
    HIGHEST_EVENT,
    INSERT_SUBSYSTEM_EVENT,
    PRUNED_EVENT,
    migrate_to_this,
    seed_webhook_children,
    seeded_previous,
    upgrade_seeded,
)

PREVIOUS_VERSION = 41
MIGRATION_VERSION = 42
STACK_INDEX = "idx_activity_event_stack"
FUTURE_SUBSYSTEM = "image-scanner"
MISSING_EVENT = 999


def test_the_rebuild_keeps_every_row_index_and_sequence_and_adds_only_the_stack_index(
    tmp_path: Path,
) -> None:
    upgrade = upgrade_seeded(tmp_path, PREVIOUS_VERSION, MIGRATION_VERSION, seed_webhook_children)
    copy = tmp_path / "probe.db"
    shutil.copyfile(upgrade.path, copy)
    connection = connect(copy)

    event = connection.execute(INSERT_SUBSYSTEM_EVENT, (FUTURE_SUBSYSTEM, CREATED_STAMP)).lastrowid
    queued = connection.execute("SELECT count(*) FROM notification_outbox").fetchone()[0]
    connection.execute("DELETE FROM activity_event WHERE id = ?", (HIGHEST_EVENT,))
    left = connection.execute("SELECT count(*) FROM notification_outbox").fetchone()[0]
    connection.close()

    added = set(upgrade.after.indexes) - set(upgrade.before.indexes)
    assert upgrade.after.rows == upgrade.before.rows
    assert set(upgrade.before.indexes) <= set(upgrade.after.indexes)
    assert [index[0] for index in added] == [STACK_INDEX]
    assert upgrade.after.triggers == upgrade.before.triggers
    assert upgrade.after.sequence == upgrade.before.sequence
    assert event == PRUNED_EVENT + 1
    assert (queued, left) == (1, 0)
    assert upgrade.foreign_keys_after == 1
    assert upgrade.leftovers == []


def orphan_a_delivery(connection: sqlite3.Connection) -> None:
    seed_webhook_children(connection)
    connection.execute("PRAGMA foreign_keys = OFF")
    connection.execute("UPDATE notification_outbox SET event_id = ?", (MISSING_EVENT,))


def test_a_delivery_whose_event_is_missing_stops_the_rebuild_and_changes_nothing(
    tmp_path: Path,
) -> None:
    path = seeded_previous(tmp_path / "dockmin.db", PREVIOUS_VERSION, extra=orphan_a_delivery)

    with pytest.raises(MigrationError, match="notification_outbox"):
        migrate_to_this(path, MIGRATION_VERSION)

    connection = connect(path)
    names = {row[0] for row in connection.execute("SELECT name FROM sqlite_master")}
    connection.close()
    assert STACK_INDEX not in names and "activity_event_new" not in names
