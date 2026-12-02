"""Migration 0036: activity_event admits container-state-recorder; environment gains a column."""

import shutil
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from app.db.engine import connect
from tests.db.helpers import CREATED_STAMP
from tests.db.migration_support import (
    HIGHEST_EVENT,
    INSERT_SUBSYSTEM_EVENT,
    PRUNED_EVENT,
    seed_webhook_children,
    upgrade_seeded,
)

PREVIOUS_VERSION = 35
MIGRATION_VERSION = 36
RECORDER = "container-state-recorder"
UNKNOWN_SUBSYSTEM = "container-state-watcher"
REQUEST_ID = "req-0036.a_b"
DETAIL = '{"name":"web","exit_code":3}'
MAX_ARCHITECTURE = 64
CHECK_FAILED = "CHECK constraint failed"
ACTIVITY_INDEXES = 10
SET_ARCHITECTURE = "UPDATE environment SET engine_architecture = ?"
SELECT_ARCHITECTURE = "SELECT engine_architecture FROM environment"
SELECT_QUEUED = "SELECT event_id FROM notification_outbox"


def mark_highest_event(connection: sqlite3.Connection) -> None:
    """Queue a delivery for the newest event and give it a request id and a detail."""
    seed_webhook_children(connection)
    connection.execute(
        "UPDATE activity_event SET request_id = ?, detail = ? WHERE id = ?",
        (REQUEST_ID, DETAIL, HIGHEST_EVENT),
    )


def without_environment(rows: dict[str, list[tuple[Any, ...]]]) -> dict[str, list[Any]]:
    return {name: table for name, table in rows.items() if name != "environment"}


def with_empty_architecture(rows: list[tuple[Any, ...]]) -> list[tuple[Any, ...]]:
    return [(*row, None) for row in rows]


def test_the_rebuild_keeps_every_event_and_index_and_admits_only_the_recorder(
    tmp_path: Path,
) -> None:
    upgrade = upgrade_seeded(tmp_path, PREVIOUS_VERSION, MIGRATION_VERSION, mark_highest_event)
    copy = tmp_path / "probe.db"
    shutil.copyfile(upgrade.path, copy)
    connection = connect(copy)

    marked = connection.execute(
        "SELECT request_id, detail FROM activity_event WHERE id = ?", (HIGHEST_EVENT,)
    ).fetchone()
    activity_indexes = [row for row in upgrade.after.indexes if row[1] == "activity_event"]
    queued_before_delete = connection.execute(SELECT_QUEUED).fetchall()
    added = connection.execute(INSERT_SUBSYSTEM_EVENT, (RECORDER, CREATED_STAMP)).lastrowid
    with pytest.raises(sqlite3.IntegrityError, match=CHECK_FAILED):
        connection.execute(INSERT_SUBSYSTEM_EVENT, (UNKNOWN_SUBSYSTEM, CREATED_STAMP))
    connection.execute(SET_ARCHITECTURE, ("x" * MAX_ARCHITECTURE,))
    longest = connection.execute(SELECT_ARCHITECTURE).fetchone()[0]
    connection.execute(SET_ARCHITECTURE, (None,))
    with pytest.raises(sqlite3.IntegrityError, match=CHECK_FAILED):
        connection.execute(SET_ARCHITECTURE, ("",))
    with pytest.raises(sqlite3.IntegrityError, match=CHECK_FAILED):
        connection.execute(SET_ARCHITECTURE, ("x" * (MAX_ARCHITECTURE + 1),))
    connection.execute("DELETE FROM activity_event WHERE id = ?", (HIGHEST_EVENT,))
    queued_after_delete = connection.execute(SELECT_QUEUED).fetchall()
    foreign_key_violations = connection.execute("PRAGMA foreign_key_check").fetchall()
    connection.close()

    assert without_environment(upgrade.after.rows) == without_environment(upgrade.before.rows)
    assert upgrade.after.rows["environment"] == with_empty_architecture(
        upgrade.before.rows["environment"]
    )
    assert tuple(marked) == (REQUEST_ID, DETAIL)
    assert upgrade.after.sequence == upgrade.before.sequence
    assert upgrade.after.sequence["activity_event"] == PRUNED_EVENT
    assert added == PRUNED_EVENT + 1
    assert upgrade.after.indexes == upgrade.before.indexes
    assert len(activity_indexes) == ACTIVITY_INDEXES
    assert upgrade.after.triggers == upgrade.before.triggers
    assert [tuple(row) for row in queued_before_delete] == [(HIGHEST_EVENT,)]
    assert queued_after_delete == []
    assert foreign_key_violations == []
    assert longest == "x" * MAX_ARCHITECTURE
    assert upgrade.foreign_keys_after == 1
    assert upgrade.leftovers == []
