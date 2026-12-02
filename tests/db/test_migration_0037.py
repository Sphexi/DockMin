"""Migration 0037: automation_rule, scheduled_job and activity_event admit stack-git-syncer."""

import shutil
import sqlite3
from pathlib import Path

import pytest

from app.db.engine import connect
from tests.db.helpers import CREATED_STAMP
from tests.db.migration_support import (
    BACKUP_JOB,
    BACKUP_RULE,
    HIGHEST_EVENT,
    INSERT_RULE,
    INSERT_SUBSYSTEM_EVENT,
    PRUNED_EVENT,
    PRUNED_RUN,
    seed_webhook_children,
    upgrade_seeded,
)

PREVIOUS_VERSION = 36
MIGRATION_VERSION = 37
SYNCER = "stack-git-syncer"
UNKNOWN_SUBSYSTEM = "stack-git-puller"
CHECK_FAILED = "CHECK constraint failed"
INSERT_RULE_JOB = (
    "INSERT INTO scheduled_job (subsystem, rule_id, schedule_kind, schedule_expression, "
    "created_at, updated_at) VALUES (?, ?, 'interval', '300', ?, ?)"
)
CASCADED_CHILDREN = (
    "SELECT (SELECT count(*) FROM scheduled_job WHERE rule_id = :rule), "
    "(SELECT count(*) FROM job_run WHERE scheduled_job_id = :job), "
    "(SELECT count(*) FROM replaced_image WHERE rule_id = :rule), "
    "(SELECT count(*) FROM restart_hold_sighting WHERE rule_id = :rule), "
    "(SELECT count(*) FROM activity_event WHERE rule_id = :rule)"
)


def test_the_rebuild_keeps_every_row_index_and_sequence_and_admits_only_the_syncer(
    tmp_path: Path,
) -> None:
    upgrade = upgrade_seeded(tmp_path, PREVIOUS_VERSION, MIGRATION_VERSION, seed_webhook_children)
    copy = tmp_path / "probe.db"
    shutil.copyfile(upgrade.path, copy)
    connection = connect(copy)

    rule = connection.execute(INSERT_RULE, (SYNCER, CREATED_STAMP, CREATED_STAMP)).lastrowid
    connection.execute(INSERT_RULE_JOB, (SYNCER, rule, CREATED_STAMP, CREATED_STAMP))
    event = connection.execute(INSERT_SUBSYSTEM_EVENT, (SYNCER, CREATED_STAMP)).lastrowid
    with pytest.raises(sqlite3.IntegrityError, match=CHECK_FAILED):
        connection.execute(INSERT_RULE, (UNKNOWN_SUBSYSTEM, CREATED_STAMP, CREATED_STAMP))
    with pytest.raises(sqlite3.IntegrityError, match=CHECK_FAILED):
        connection.execute(INSERT_RULE_JOB, (UNKNOWN_SUBSYSTEM, rule, CREATED_STAMP, CREATED_STAMP))
    with pytest.raises(sqlite3.IntegrityError, match=CHECK_FAILED):
        connection.execute(INSERT_SUBSYSTEM_EVENT, (UNKNOWN_SUBSYSTEM, CREATED_STAMP))
    params = {"rule": BACKUP_RULE, "job": BACKUP_JOB}
    children_before_delete = connection.execute(CASCADED_CHILDREN, params).fetchone()
    connection.execute("DELETE FROM automation_rule WHERE id = ?", (BACKUP_RULE,))
    children_after_delete = connection.execute(CASCADED_CHILDREN, params).fetchone()
    kept_event_rule = connection.execute(
        "SELECT rule_id FROM activity_event WHERE id = ?", (HIGHEST_EVENT,)
    ).fetchone()[0]
    foreign_key_violations = connection.execute("PRAGMA foreign_key_check").fetchall()
    connection.close()

    assert upgrade.after.rows == upgrade.before.rows
    assert upgrade.after.indexes == upgrade.before.indexes
    assert upgrade.after.triggers == upgrade.before.triggers
    assert upgrade.after.sequence == upgrade.before.sequence
    assert upgrade.after.sequence["activity_event"] == PRUNED_EVENT
    assert upgrade.after.sequence["job_run"] == PRUNED_RUN
    assert event == PRUNED_EVENT + 1
    assert all(count > 0 for count in children_before_delete)
    assert tuple(children_after_delete) == (0, 0, 0, 0, 0)
    assert kept_event_rule is None
    assert foreign_key_violations == []
    assert upgrade.foreign_keys_after == 1
    assert upgrade.leftovers == []
