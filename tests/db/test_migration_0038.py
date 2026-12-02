"""Migration 0038: stack_git_source holds the Git source of a stack."""

from pathlib import Path

from tests.db.migration_support import Snapshot, seed_webhook_children, upgrade_seeded

PREVIOUS_VERSION = 37
MIGRATION_VERSION = 38
ADDED_TABLES = frozenset({"stack_git_source"})


def without_added(after: Snapshot) -> Snapshot:
    return Snapshot(
        rows={name: rows for name, rows in after.rows.items() if name not in ADDED_TABLES},
        indexes=[row for row in after.indexes if row[1] not in ADDED_TABLES],
        triggers=after.triggers,
        sequence=after.sequence,
    )


def test_the_migration_adds_the_stack_git_source_table_empty_and_leaves_every_other_row_and_index(
    tmp_path: Path,
) -> None:
    upgrade = upgrade_seeded(tmp_path, PREVIOUS_VERSION, MIGRATION_VERSION, seed_webhook_children)

    assert without_added(upgrade.after) == upgrade.before
    assert all(upgrade.after.rows[name] == [] for name in ADDED_TABLES)
    assert upgrade.foreign_keys_after == 1
