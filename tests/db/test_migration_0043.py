"""Migration 0043: channels gain the output switch and the subscription to automated restarts."""

import sqlite3
from pathlib import Path

from tests.db.helpers import CREATED_STAMP
from tests.db.migration_support import migrate_to_this, seeded_previous

PREVIOUS_VERSION = 42
MIGRATION_VERSION = 43
RUN_CHANNEL, OTHER_CHANNEL, SILENT_CHANNEL = 1, 2, 3
RUN_SUCCEEDED = "automation_run_succeeded"
RESTARTED = "container_restarted_by_automation"
UNREACHABLE = "environment_unreachable"


def seed_channels(connection: sqlite3.Connection) -> None:
    connection.executemany(
        "INSERT INTO notification_channel (id, name, kind, settings, created_at, updated_at) "
        "VALUES (?, ?, 'ntfy', '{}', ?, ?)",
        [
            (number, f"channel-{number}", CREATED_STAMP, CREATED_STAMP)
            for number in (RUN_CHANNEL, OTHER_CHANNEL, SILENT_CHANNEL)
        ],
    )
    connection.executemany(
        "INSERT INTO notification_subscription (channel_id, event_type) VALUES (?, ?)",
        [
            (RUN_CHANNEL, RUN_SUCCEEDED),
            (RUN_CHANNEL, UNREACHABLE),
            (OTHER_CHANNEL, UNREACHABLE),
        ],
    )


def test_channels_stay_without_output_and_only_those_told_of_runs_are_told_of_restarts(
    tmp_path: Path,
) -> None:
    path = seeded_previous(tmp_path / "dockmin.db", PREVIOUS_VERSION, extra=seed_channels)

    connection = migrate_to_this(path, MIGRATION_VERSION)

    switches = connection.execute("SELECT id, include_output FROM notification_channel ORDER BY id")
    switch_of = [tuple(row) for row in switches]
    subscribed = connection.execute("SELECT channel_id, event_type FROM notification_subscription")
    subscriptions = {tuple(row) for row in subscribed}
    connection.close()
    assert switch_of == [(RUN_CHANNEL, 0), (OTHER_CHANNEL, 0), (SILENT_CHANNEL, 0)]
    assert subscriptions == {
        (RUN_CHANNEL, RUN_SUCCEEDED),
        (RUN_CHANNEL, UNREACHABLE),
        (RUN_CHANNEL, RESTARTED),
        (OTHER_CHANNEL, UNREACHABLE),
    }
