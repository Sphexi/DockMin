"""Migration 0045: each rule's newest events become the holds they stood for."""

import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app.db.engine import connect
from app.db.migrations import migrate
from app.db.repositories import backup_snapshot
from tests.db.backup_support import build
from tests.db.helpers import CREATED_STAMP

PREVIOUS_VERSION = 44
ENVIRONMENT_ID = 1
UPDATER_RULE, RECEIVER_RULE, SAVED_RULE, OTHER_SUBSYSTEM_RULE = 101, 102, 103, 104
SAVED_AT = "2031-01-01T00:00:00Z"
DIGEST = "sha256:" + "d" * 64
IMAGE = "sha256:" + "e" * 64
REFERENCE = "registry.test/app:1"
CUT = ("registry.test/app:1=credential_mismatch," * 20)[:400]
REFUSED = "image_update_refused"
RECREATED = "container_recreated"
ROLLED_BACK = "container_update_rolled_back"
UPDATED = "service_updated"
SERVICE_ROLLED_BACK = "service_rolled_back"
REDEPLOYED = "stack_redeployed"
REFRESHED = "service_credentials_refreshed"

type Event = tuple[str, str, object]
type Held = dict[str, dict[str, Any]]

REFUSAL: Event = (REFUSED, "failure", {"refused": f"{REFERENCE}=authentication_required"})
UNDONE: Event = (ROLLED_BACK, "success", {"digest_after": DIGEST, "image_after": IMAGE})
UNREADABLE: dict[str, Any] = {"is_known": 0}

CASES: dict[str, tuple[str, list[Event], Held]] = {
    "refusal": (
        "container",
        [REFUSAL],
        {"credential_refusal": {"refusals": [[REFERENCE, "authentication_required"]]}},
    ),
    "refusal-ended-by-a-recreate": (
        "container",
        [REFUSAL, (RECREATED, "failure", {"reason": "engine_rejected"})],
        {},
    ),
    "refusal-after-a-rollback-keeps-both": (
        "container",
        [UNDONE, REFUSAL],
        {
            "rollback": {"digest": DIGEST, "image_id": IMAGE},
            "credential_refusal": {"refusals": [[REFERENCE, "authentication_required"]]},
        },
    ),
    "refusal-of-two-references": (
        "stack",
        [(REFUSED, "failure", {"refused": "a=private_address,b=not_bound"})],
        {"credential_refusal": {"refusals": [["a", "private_address"], ["b", "not_bound"]]}},
    ),
    "refusal-without-its-text": ("container", [(REFUSED, "failure", {})], {
        "credential_refusal": UNREADABLE
    }),
    "refusal-without-detail": ("container", [(REFUSED, "failure", None)], {
        "credential_refusal": UNREADABLE
    }),
    "rollback": (
        "container",
        [(RECREATED, "failure", {"reason": "verification_failed"}), UNDONE],
        {"rollback": {"digest": DIGEST, "image_id": IMAGE}},
    ),
    "rollback-then-a-recreate": ("container", [UNDONE, (RECREATED, "success", {})], {}),
    "interrupted-rollback": (
        "container",
        [(ROLLED_BACK, "success", {"digest_after": DIGEST, "verify_failure": "interrupted"})],
        {},
    ),
    "rollback-of-nothing-recorded": ("container", [(ROLLED_BACK, "success", {})], {}),
    "rollback-with-unreadable-detail": (
        "container",
        [(ROLLED_BACK, "success", ["not", "an", "object"])],
        {"rollback": UNREADABLE},
    ),
    "rollback-with-a-digest-of-another-type": (
        "container",
        [(ROLLED_BACK, "success", {"digest_after": 5})],
        {"rollback": UNREADABLE},
    ),
    "permanent-recreate-refusal": (
        "container",
        [(RECREATED, "failure", {"reason": "not_recreatable"})],
        {"recreate_refusal": {"reason": "not_recreatable"}},
    ),
    "passing-recreate-failure": (
        "container",
        [(RECREATED, "failure", {"reason": "engine_rejected"})],
        {},
    ),
    "recreate-failure-without-detail": (
        "container",
        [(RECREATED, "failure", None)],
        {"recreate_refusal": UNREADABLE},
    ),
    "service-rolled-back": (
        "service",
        [
            (UPDATED, "failure", {"reason": "update_paused", "digest_after": DIGEST}),
            (SERVICE_ROLLED_BACK, "failure", {"failed_digest": DIGEST}),
        ],
        {"rollback": {"digest": DIGEST}},
    ),
    "service-rolled-back-by-swarm": (
        "service",
        [
            (
                UPDATED,
                "failure",
                {
                    "reason": "rolled_back_by_swarm",
                    "verify_failure": "rolled_back_by_swarm",
                    "digest_after": DIGEST,
                },
            )
        ],
        {"rollback": {"digest": DIGEST}},
    ),
    "service-still-updating": (
        "service",
        [(UPDATED, "success", {"verify_failure": "still_updating", "digest_after": DIGEST})],
        {"rollback": {"digest": DIGEST, "awaits_swarm_rollback": 1}},
    ),
    "service-updated": ("service", [(UPDATED, "success", {"digest_after": DIGEST})], {}),
    "service-refusals-of-two-kinds": (
        "service",
        [
            (UPDATED, "failure", {"reason": "restricted"}),
            (REFRESHED, "failure", {"reason": "legacy_networks"}),
        ],
        {
            "update_refusal": {"reason": "restricted"},
            "renewal_refusal": {"reason": "legacy_networks"},
        },
    ),
    "stack-refused-for-good": (
        "stack",
        [(REDEPLOYED, "failure", {"reason": "would_remove"})],
        {"redeploy_refusal": {"reason": "would_remove"}},
    ),
}  # fmt: skip


def add_event(
    connection: sqlite3.Connection, rule: int, subsystem: str, kind: str, target: str, event: Event
) -> None:
    action, result, detail = event
    connection.execute(
        "INSERT INTO activity_event (category, actor_type, actor_subsystem, rule_id, "
        "environment_id, target_type, target_id, action, result, detail, occurred_at) "
        "VALUES ('automation', 'subsystem', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            subsystem,
            rule,
            ENVIRONMENT_ID,
            kind,
            target,
            action,
            result,
            None if detail is None else json.dumps(detail),
            CREATED_STAMP,
        ),
    )


@pytest.fixture(scope="module")
def upgraded(tmp_path_factory: pytest.TempPathFactory) -> Iterator[sqlite3.Connection]:
    path = build(tmp_path_factory.mktemp("upgrade") / "dockmin.db", up_to=PREVIOUS_VERSION)
    connection = connect(path)
    for rule, subsystem, saved in (
        (UPDATER_RULE, "container-updater", CREATED_STAMP),
        (RECEIVER_RULE, "webhook-receiver", CREATED_STAMP),
        (SAVED_RULE, "container-updater", SAVED_AT),
        (OTHER_SUBSYSTEM_RULE, "stack-restarter", CREATED_STAMP),
    ):
        connection.execute(
            "INSERT INTO automation_rule (id, name, subsystem, environment_id, target_selector, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, '{}', ?, ?)",
            (rule, f"rule {rule}", subsystem, ENVIRONMENT_ID, CREATED_STAMP, saved),
        )
    for target, (kind, events, _) in CASES.items():
        for event in events:
            add_event(connection, UPDATER_RULE, "container-updater", kind, target, event)
    cut: Event = (REFUSED, "failure", {"refused": CUT})
    add_event(connection, UPDATER_RULE, "container-updater", "stack", "cut", cut)
    add_event(connection, RECEIVER_RULE, "webhook-receiver", "container", "called", UNDONE)
    add_event(connection, SAVED_RULE, "container-updater", "container", "saved", UNDONE)
    add_event(connection, SAVED_RULE, "container-updater", "container", "saved", REFUSAL)
    add_event(connection, OTHER_SUBSYSTEM_RULE, "stack-restarter", "container", "other", UNDONE)
    migrate(connection)
    yield connection
    connection.close()


def holds_of(connection: sqlite3.Connection, target: str) -> Held:
    held: Held = {}
    for row in connection.execute("SELECT * FROM updater_hold WHERE target_id = ?", (target,)):
        assert row["held_at"] == CREATED_STAMP
        held[row["kind"]] = {
            "is_known": row["is_known"],
            "reason": row["reason"],
            "refusals": None if row["refusals"] is None else json.loads(row["refusals"]),
            "digest": row["digest"],
            "image_id": row["image_id"],
            "awaits_swarm_rollback": row["awaits_swarm_rollback"],
        }
    return held


EMPTY: dict[str, Any] = {
    "is_known": 1,
    "reason": None,
    "refusals": None,
    "digest": None,
    "image_id": None,
    "awaits_swarm_rollback": 0,
}


@pytest.mark.parametrize("target", CASES)
def test_the_newest_events_of_a_target_become_the_holds_they_stood_for(
    upgraded: sqlite3.Connection, target: str
) -> None:
    expected = {kind: EMPTY | fields for kind, fields in CASES[target][2].items()}

    assert holds_of(upgraded, target) == expected


def test_a_refusal_cut_at_the_length_limit_keeps_the_text_it_is_compared_by(
    upgraded: sqlite3.Connection,
) -> None:
    pairs = holds_of(upgraded, "cut")["credential_refusal"]["refusals"]

    rebuilt = ",".join(name if reason is None else f"{name}={reason}" for name, reason in pairs)
    assert rebuilt == CUT


def test_a_webhook_rules_holds_move_and_those_a_later_save_released_or_others_wrote_do_not(
    upgraded: sqlite3.Connection,
) -> None:
    assert set(holds_of(upgraded, "called")) == {"rollback"}
    assert (holds_of(upgraded, "saved"), holds_of(upgraded, "other")) == ({}, {})


def test_the_upgraded_schema_equals_a_fresh_one_and_the_holds_go_with_their_rule(
    upgraded: sqlite3.Connection, migrated_template: Path
) -> None:
    fresh = connect(migrated_template)
    expected = backup_snapshot.schema_objects(fresh)
    fresh.close()

    upgraded.execute("BEGIN")
    upgraded.execute("DELETE FROM automation_rule WHERE id = ?", (RECEIVER_RULE,))
    left = holds_of(upgraded, "called")
    upgraded.execute("ROLLBACK")

    assert backup_snapshot.schema_objects(upgraded) == expected
    assert left == {}
