"""Migration 0041: a stack's Git source names the user who last set it."""

import sqlite3
from pathlib import Path

from tests.db.helpers import CREATED_STAMP
from tests.db.migration_support import seed_webhook_children, upgrade_seeded

PREVIOUS_VERSION = 40
MIGRATION_VERSION = 41
TABLE = "stack_git_source"
SETTER = "set_by_user_id"


def seed(connection: sqlite3.Connection) -> None:
    seed_webhook_children(connection)
    environment = connection.execute("SELECT min(id) FROM environment").fetchone()[0]
    stack = connection.execute(
        "INSERT INTO stack (environment_id, kind, origin, name, project_directory, compose_file, "
        "compose_file_digest, created_at, updated_at) "
        "VALUES (?, 'compose', 'created', 'shop', ?, 'services: {}', ?, ?, ?)",
        (environment, "0" * 32, "0" * 64, CREATED_STAMP, CREATED_STAMP),
    ).lastrowid
    connection.execute(
        f"INSERT INTO {TABLE} (stack_id, repository_url, ref_kind, ref_name, compose_path, "
        "secret_kind, created_at, updated_at) VALUES (?, 'https://git.example.test/a.git', "
        "'branch', 'main', 'compose.yaml', 'none', ?, ?)",
        (stack, CREATED_STAMP, CREATED_STAMP),
    )


def test_an_existing_source_keeps_its_row_and_has_no_recorded_setter(tmp_path: Path) -> None:
    upgrade = upgrade_seeded(tmp_path, PREVIOUS_VERSION, MIGRATION_VERSION, seed)

    [before], [after] = upgrade.before.rows[TABLE], upgrade.after.rows[TABLE]
    others = {name: rows for name, rows in upgrade.after.rows.items() if name != TABLE}
    assert tuple(after) == (*before, None)
    assert others == {name: rows for name, rows in upgrade.before.rows.items() if name != TABLE}
    assert upgrade.after.indexes == upgrade.before.indexes
    assert upgrade.foreign_keys_after == 1
