"""Deleting an environment whose activity history is longer than one batch."""

import asyncio
import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from app.auth.errors import ValidationFailed
from app.auth.services import AuthRuntime
from app.crypto.vault import Vault
from app.db.engine import Database, Session
from app.docker_engine.registry import EngineClientRegistry
from app.services.activity import ActivityRecorder
from app.services.critical_sections import CriticalSections
from app.services.environments import (
    CHANGED_SINCE_REVIEW,
    ENVIRONMENT_BUSY,
    EnvironmentBusy,
    EnvironmentService,
)
from app.services.history_detach import (
    ALREADY_DELETING,
    NOT_PERMITTED,
    STOPPED,
    DeletionInProgress,
    DeletionStopped,
    detached_note,
)
from app.wiring.access import AccessServices
from app.wiring.environments import build_environment_services
from tests.access_support import ADMIN, ENV_A, ENV_A_NAME, ENV_B, STAMP
from tests.environment_support import FakeEngineRuntime, RecordingPoker, ScriptedProbes

BATCH = 2
EVENTS = 5
RULE_A, RULE_B = 11, 12
RUN_A, RUN_B = 21, 22
ALL_BATCHES = [BATCH, BATCH, 1, 0, 0]
NO_WAIT = 0

type Build = Callable[[Session, CriticalSections], EnvironmentService]


@pytest.fixture
def build(
    runtime: AuthRuntime,
    access: AccessServices,
    probes: ScriptedProbes,
    poker: RecordingPoker,
    client_registry: EngineClientRegistry,
    vault: Vault,
) -> Build:
    """Return a factory for the environment service with a batch of two events."""

    def service(db: Session, sections: CriticalSections) -> EnvironmentService:
        engine = FakeEngineRuntime(
            registry=client_registry,
            probes=probes,
            refresher=poker,
            vault=vault,
            sections=sections,
            detach_batch=BATCH,
        )
        return build_environment_services(
            db,
            runtime,
            engine.as_runtime(),
            access.authoriser,
            ActivityRecorder(db, runtime.clock),
        ).environments

    return service


@pytest.fixture
def path(db: Session, tmp_path: Path) -> Path:
    """The database file, with a rule, a run and five events of it in each environment."""
    found = tmp_path / "dockmin.db"
    with closing(sqlite3.connect(found)) as connection, connection:
        for environment_id, rule_id, run_id in ((ENV_A, RULE_A, RUN_A), (ENV_B, RULE_B, RUN_B)):
            connection.execute(
                "INSERT INTO automation_rule (id, name, subsystem, environment_id, "
                "target_selector, created_at, updated_at) "
                "VALUES (?, 'nightly', 'stack-restarter', ?, '', ?, ?)",
                (rule_id, environment_id, STAMP, STAMP),
            )
            connection.execute(
                "INSERT INTO scheduled_job (id, subsystem, rule_id, environment_id, "
                "schedule_kind, schedule_expression, created_at, updated_at) "
                "VALUES (?, 'stack-restarter', ?, ?, 'interval', '3600', ?, ?)",
                (rule_id, rule_id, environment_id, STAMP, STAMP),
            )
            connection.execute(
                "INSERT INTO job_run (id, scheduled_job_id, trigger, started_at, finished_at, "
                "outcome) VALUES (?, ?, 'manual', ?, ?, 'success')",
                (run_id, rule_id, STAMP, STAMP),
            )
            connection.executemany(
                "INSERT INTO activity_event (category, actor_type, actor_subsystem, rule_id, "
                "job_run_id, environment_id, target_type, target_id, action, result, occurred_at) "
                "VALUES ('automation', 'subsystem', 'stack-restarter', ?, ?, ?, 'stack', ?, "
                "'stack_restarted', 'success', ?)",
                [
                    (rule_id, run_id, environment_id, f"web-{number}", STAMP)
                    for number in range(EVENTS)
                ],
            )
    return found


def change(path: Path, sql: str) -> None:
    """Write from another connection that does not wait for a lock."""
    with closing(sqlite3.connect(path, timeout=NO_WAIT)) as connection, connection:
        connection.execute(sql)


def read(path: Path, sql: str) -> list[tuple[Any, ...]]:
    with closing(sqlite3.connect(path, timeout=NO_WAIT)) as connection:
        return connection.execute(sql).fetchall()


def restarts(path: Path) -> list[tuple[Any, ...]]:
    return read(
        path,
        "SELECT environment_id, rule_id, job_run_id, count(*) FROM activity_event "
        "WHERE action = 'stack_restarted' GROUP BY 1, 2, 3 ORDER BY 1",
    )


def deletions(path: Path) -> list[tuple[Any, ...]]:
    return read(
        path,
        "SELECT result, actor_user_id, json_extract(detail, '$.reason') FROM activity_event "
        "WHERE action = 'environment_deleted' ORDER BY id",
    )


async def test_a_long_history_is_detached_in_commits_of_its_own_between_which_others_write(
    db: Session, build: Build, path: Path
) -> None:
    batches: list[int] = []
    attached: list[int] = []

    def between(count: int) -> None:
        batches.append(count)
        attached.append(
            read(path, f"SELECT count(*) FROM activity_event WHERE environment_id = {ENV_A}")[0][0]
        )
        change(path, f"UPDATE environment SET name = 'written' WHERE id = {ENV_B}")

    await build(db, CriticalSections()).delete(
        ADMIN, ENV_A, expected_name=ENV_A_NAME, on_detached=between
    )

    assert batches == ALL_BATCHES
    assert attached == [3, 1, 0, 0, 0]
    assert read(path, "SELECT id, name FROM environment") == [(ENV_B, "written")]
    assert restarts(path) == [(None, None, None, EVENTS), (ENV_B, RULE_B, RUN_B, EVENTS)]
    assert deletions(path) == [("success", ADMIN.user_id, None)]


@pytest.mark.parametrize(
    ("meanwhile", "undo", "error", "reason", "message", "detached"),
    [
        pytest.param(
            f"UPDATE environment SET name = 'renamed' WHERE id = {ENV_A}",
            f"UPDATE environment SET name = '{ENV_A_NAME}' WHERE id = {ENV_A}",
            ValidationFailed,
            "ValidationFailed",
            CHANGED_SINCE_REVIEW,
            EVENTS,
            id="renamed",
        ),
        pytest.param(
            "INSERT INTO job_run (id, scheduled_job_id, trigger, started_at) "
            f"VALUES (99, {RULE_A}, 'manual', '{STAMP}')",
            "DELETE FROM job_run WHERE id = 99",
            EnvironmentBusy,
            "automation_running",
            ENVIRONMENT_BUSY,
            EVENTS,
            id="run-started",
        ),
        pytest.param(
            f"UPDATE user SET role = 'standard' WHERE id = {ADMIN.user_id}",
            f"UPDATE user SET role = 'administrator' WHERE id = {ADMIN.user_id}",
            DeletionStopped,
            "not_permitted",
            NOT_PERMITTED,
            BATCH,
            id="demoted",
        ),
    ],
)
async def test_a_change_during_the_detach_refuses_the_deletion_which_can_then_be_repeated(
    db: Session,
    build: Build,
    path: Path,
    meanwhile: str,
    undo: str,
    error: type[Exception],
    reason: str,
    message: str,
    detached: int,
) -> None:
    service = build(db, CriticalSections())
    pending = [meanwhile]

    def once(_: int) -> None:
        for sql in pending[:]:
            change(path, sql)
        pending.clear()

    with pytest.raises(error) as refused:
        await service.delete(ADMIN, ENV_A, expected_name=ENV_A_NAME, on_detached=once)
    kept = read(path, f"SELECT count(*) FROM environment WHERE id = {ENV_A}")
    change(path, undo)
    await service.delete(ADMIN, ENV_A, expected_name=ENV_A_NAME)

    assert message + detached_note(detached) in str(refused.value)
    assert kept == [(1,)]
    assert read(path, "SELECT id FROM environment") == [(ENV_B,)]
    assert restarts(path)[0] == (None, None, None, EVENTS)
    assert deletions(path) == [
        ("failure", ADMIN.user_id, reason),
        ("success", ADMIN.user_id, None),
    ]


async def test_a_shutdown_stops_the_deletion_between_batches_and_a_later_process_finishes_it(
    db: Session, build: Build, path: Path
) -> None:
    sections = CriticalSections()
    batches: list[int] = []

    def stop(count: int) -> None:
        batches.append(count)
        sections.refuse_new()

    stopped = await build(db, sections).delete_many(
        ADMIN, [ENV_A, ENV_B], expected_names={ENV_A: ENV_A_NAME}, on_detached=stop
    )
    halfway = restarts(path)
    await build(db, CriticalSections()).delete(ADMIN, ENV_A, expected_name=ENV_A_NAME)

    assert batches == [BATCH]
    assert [item.message for item in stopped.items] == [STOPPED + detached_note(BATCH), STOPPED]
    assert halfway[:2] == [(None, None, None, BATCH), (ENV_A, RULE_A, RUN_A, EVENTS - BATCH)]
    assert sections.labels == ()
    assert restarts(path)[0] == (None, None, None, EVENTS)
    assert deletions(path) == [
        ("failure", ADMIN.user_id, "shutdown"),
        ("success", ADMIN.user_id, None),
    ]


async def test_of_two_deletions_of_one_environment_at_once_only_the_first_proceeds(
    db: Session, build: Build, path: Path
) -> None:
    database = Database(path)
    started = asyncio.Event()
    async with database.session() as first, database.session() as second:
        deletion = asyncio.create_task(
            build(first, CriticalSections()).delete(
                ADMIN, ENV_A, expected_name=ENV_A_NAME, on_detached=lambda _: started.set()
            )
        )
        await started.wait()

        with pytest.raises(DeletionInProgress, match=ALREADY_DELETING):
            await build(second, CriticalSections()).delete(ADMIN, ENV_A, expected_name=ENV_A_NAME)
        await deletion
    await database.aclose()

    assert sorted(deletions(path)) == [
        ("failure", ADMIN.user_id, "already_deleting"),
        ("success", ADMIN.user_id, None),
    ]


async def test_a_history_of_exactly_one_batch_is_detached_by_the_deletion_itself(
    db: Session, build: Build, path: Path
) -> None:
    change(path, f"DELETE FROM activity_event WHERE target_id >= 'web-{BATCH}'")
    service = build(db, CriticalSections())
    batches: list[int] = []

    in_batches = await service.history_to_detach(ADMIN, [ENV_A, ENV_B])
    await service.delete(ADMIN, ENV_A, expected_name=ENV_A_NAME, on_detached=batches.append)

    assert (in_batches, batches) == (0, [])
    assert restarts(path)[0] == (None, None, None, BATCH)
