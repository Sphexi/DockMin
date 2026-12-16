"""The event catalogue: which activity rows raise which event types."""

from pathlib import Path
from typing import Final

import pytest

from app.db.repositories.activity_event import ActorType, Outcome
from app.notifications import catalogue
from app.notifications.catalogue import DELIVERY_FAILED_ACTION, EventType, event_type, match

REFRESHER = "environment-snapshot-refresher"
UPDATER = "container-updater"
CHECKER = "container-health-checker"
SYNCER = "backup-syncer"
SENDER = "notification-sender"
RECEIVER = "webhook-receiver"

USER: Final[ActorType] = "user"
ANONYMOUS: Final[ActorType] = "anonymous"
REMOVAL_ACTIONS = (
    "container_removed",
    "volume_removed",
    "image_removed",
    "stack_removed",
    "network_removed",
    "service_removed",
)
USER_CHANGE_ACTIONS = (
    "user_created",
    "user_updated",
    "user_enabled",
    "user_disabled",
    "user_deleted",
    "password_reset",
    "lockout_cleared",
    "sessions_revoked",
)
REGISTRY_ACTIONS = (
    "registry_credential_created",
    "registry_credential_updated",
    "registry_credential_deleted",
)
REFUSAL_REASONS = (
    "locked_out",
    "account_disabled",
    "password_sign_in_disabled",
    "jwt_unlinked",
    "jwt_account_disabled",
    "jwt_username_invalid",
    "jwt_username_taken",
)
PLAIN_FAILURE_REASONS = ("bad_password", "unknown_user", "server_busy", "commit_failed")

CATALOGUE_SIZE = 32
RECORDER = "container-state-recorder"
RECORDER_ROWS = (
    ("container_exited", "Container exited unexpectedly"),
    ("container_unhealthy", "Container turned unhealthy"),
    ("container_health_recovered", "Container recovered"),
)

PINNED_ROWS = (
    (
        "automation_run_failed",
        "Automation run failed",
        ("automation_run_failed", "automation_run_partial"),
        "failure",
        None,
    ),
    (
        "automation_disabled",
        "Automation disabled after repeated failures",
        ("scheduled_job_disabled",),
        None,
        None,
    ),
    (
        "update_applied",
        "Update applied",
        ("container_recreated", "service_updated", "stack_redeployed"),
        "success",
        UPDATER,
    ),
    (
        "update_rolled_back",
        "Update rolled back",
        ("container_update_rolled_back", "service_rolled_back"),
        None,
        UPDATER,
    ),
    (
        "webhook_deployed",
        "Webhook deployment applied",
        ("container_recreated", "service_force_updated", "service_updated", "stack_redeployed"),
        "success",
        RECEIVER,
    ),
    (
        "webhook_rolled_back",
        "Webhook deployment rolled back",
        ("container_update_rolled_back", "service_rolled_back"),
        None,
        RECEIVER,
    ),
    (
        "restart_hold_placed",
        "Restart hold placed",
        ("container_restart_budget_exhausted",),
        None,
        CHECKER,
    ),
    (
        "restart_hold_released",
        "Restart hold released",
        ("container_restart_budget_released",),
        "success",
        None,
    ),
    (
        "backup_sync_failed",
        "Backup or object storage sync failed",
        ("backup_remote_pruned", "backup_uploaded"),
        "failure",
        SYNCER,
    ),
    (
        "log_export_failed",
        "Activity or container log export failed",
        ("activity_log_exported", "container_log_exported"),
        "failure",
        None,
    ),
    (
        "environment_unreachable",
        "Environment unreachable",
        ("environment_unreachable",),
        None,
        REFRESHER,
    ),
    (
        "environment_reachable",
        "Environment reachable again",
        ("environment_reachable",),
        None,
        REFRESHER,
    ),
    (
        "stack_variable_revealed",
        "Stack variable revealed",
        ("stack_variable_revealed",),
        "success",
        None,
    ),
    ("dockmin_updated", "dockmin updated", ("instance_updated",), "success", None),
    (
        "dockmin_update_rolled_back",
        "dockmin update rolled back",
        ("instance_update_rolled_back",),
        None,
        None,
    ),
)

STARTING_KEYS = frozenset(
    {
        "automation_run_failed",
        "automation_disabled",
        "update_applied",
        "update_rolled_back",
        "webhook_deployed",
        "webhook_rolled_back",
        "restart_hold_placed",
        "restart_hold_released",
        "backup_sync_failed",
        "log_export_failed",
        "environment_unreachable",
        "environment_reachable",
        "dockmin_updated",
        "dockmin_update_rolled_back",
    }
)


@pytest.mark.parametrize(
    ("action", "result", "subsystem", "keys"),
    [
        ("automation_run_failed", "failure", "stack-restarter", ["automation_run_failed"]),
        ("automation_run_partial", "failure", "stack-restarter", ["automation_run_failed"]),
        ("scheduled_job_disabled", "success", "stack-restarter", ["automation_disabled"]),
        ("container_recreated", "success", UPDATER, ["update_applied"]),
        ("stack_redeployed", "success", UPDATER, ["update_applied"]),
        ("service_updated", "success", UPDATER, ["update_applied"]),
        ("container_update_rolled_back", "success", UPDATER, ["update_rolled_back"]),
        ("service_rolled_back", "failure", UPDATER, ["update_rolled_back"]),
        ("container_recreated", "success", RECEIVER, ["webhook_deployed"]),
        ("stack_redeployed", "success", RECEIVER, ["webhook_deployed"]),
        ("service_updated", "success", RECEIVER, ["webhook_deployed"]),
        ("service_force_updated", "success", RECEIVER, ["webhook_deployed"]),
        ("container_update_rolled_back", "success", RECEIVER, ["webhook_rolled_back"]),
        ("service_rolled_back", "failure", RECEIVER, ["webhook_rolled_back"]),
        ("container_restart_budget_exhausted", "success", CHECKER, ["restart_hold_placed"]),
        ("container_restart_budget_released", "success", None, ["restart_hold_released"]),
        ("backup_uploaded", "failure", SYNCER, ["backup_sync_failed"]),
        ("backup_remote_pruned", "failure", SYNCER, ["backup_sync_failed"]),
        ("activity_log_exported", "failure", "activity-log-exporter", ["log_export_failed"]),
        ("container_log_exported", "failure", "container-log-exporter", ["log_export_failed"]),
        ("environment_unreachable", "success", REFRESHER, ["environment_unreachable"]),
        ("environment_reachable", "success", REFRESHER, ["environment_reachable"]),
        ("stack_variable_revealed", "success", None, ["stack_variable_revealed"]),
        ("instance_updated", "success", None, ["dockmin_updated"]),
        ("instance_update_rolled_back", "success", None, ["dockmin_update_rolled_back"]),
        ("instance_update_lost", "failure", None, ["dockmin_update_lost"]),
        ("scheduled_job_unscheduled", "failure", REFRESHER, ["job_unscheduled"]),
        ("container_update_rolled_back", "failure", UPDATER, ["update_rolled_back"]),
        ("container_update_rolled_back", "failure", RECEIVER, ["webhook_rolled_back"]),
    ],
)
def test_each_activity_row_raises_its_event_type(
    action: str, result: Outcome, subsystem: str | None, keys: list[str]
) -> None:
    raised = match(action, result, subsystem)

    assert [row.key for row in raised] == keys


@pytest.mark.parametrize(
    ("action", "result", "subsystem"),
    [
        pytest.param("automation_run_failed", "success", None, id="run-failed-but-success"),
        pytest.param("container_recreated", "failure", UPDATER, id="update-that-failed"),
        pytest.param("container_recreated", "success", "stack-restarter", id="other-subsystem"),
        pytest.param(
            "container_recreated", "failure", RECEIVER, id="webhook-deployment-that-failed"
        ),
        pytest.param("service_force_updated", "success", UPDATER, id="updater-never-force-updates"),
        pytest.param("container_recreated", "success", None, id="user-recreate"),
        pytest.param("backup_uploaded", "success", SYNCER, id="backup-that-worked"),
        pytest.param("activity_log_exported", "success", None, id="export-that-worked"),
        pytest.param("environment_unreachable", "success", None, id="user-acted"),
        pytest.param("instance_updated", "failure", None, id="update-that-failed"),
        pytest.param("stack_variable_revealed", "failure", None, id="reveal-that-was-refused"),
        pytest.param("container_started", "success", None, id="unlisted-action"),
    ],
)
def test_a_row_that_misses_an_actions_result_or_subsystem_raises_nothing(
    action: str, result: Outcome, subsystem: str | None
) -> None:
    assert match(action, result, subsystem) == ()


@pytest.mark.parametrize("result", ["success", "failure"])
def test_a_delivery_failure_raises_no_event_type(result: Outcome) -> None:
    assert match(DELIVERY_FAILED_ACTION, result, SENDER) == ()


def test_the_starting_event_types_are_all_catalogued() -> None:
    keys = {row.key for row in catalogue.CATALOGUE}

    assert keys >= STARTING_KEYS


def test_every_key_is_listed_once_and_no_row_lists_the_delivery_failure() -> None:
    keys = [row.key for row in catalogue.CATALOGUE]

    assert len(keys) == len(set(keys))
    assert all(DELIVERY_FAILED_ACTION not in row.actions for row in catalogue.CATALOGUE)


def test_an_event_type_is_found_by_its_key() -> None:
    assert event_type("update_applied") is not None
    assert event_type("not_catalogued") is None


@pytest.mark.parametrize(
    ("key", "success", "failure"),
    [
        ("update_rolled_back", "Update rolled back", "Update rollback failed"),
        (
            "webhook_rolled_back",
            "Webhook deployment rolled back",
            "Webhook deployment rollback failed",
        ),
        ("automation_run_failed", "Automation run failed", "Automation run failed"),
    ],
)
def test_a_message_title_does_not_claim_a_rollback_that_failed(
    key: str, success: str, failure: str
) -> None:
    kind = event_type(key)

    assert kind is not None
    assert (kind.label_for("success"), kind.label_for("failure")) == (success, failure)


def test_a_row_listing_the_delivery_failure_is_refused() -> None:
    with pytest.raises(ValueError, match="never raises"):
        EventType("loop", "Loop", frozenset({DELIVERY_FAILED_ACTION}))


@pytest.mark.parametrize("key", ["", "Upper", "with-hyphen", "digits1", "a" * 65])
def test_a_key_outside_the_stored_alphabet_is_refused(key: str) -> None:
    with pytest.raises(ValueError, match="key"):
        EventType(key, "Label", frozenset({"anything"}))


def test_a_row_listing_no_action_is_refused() -> None:
    with pytest.raises(ValueError, match="action"):
        EventType("empty", "Empty", frozenset())


def test_a_catalogue_with_a_repeated_key_cannot_be_imported() -> None:
    source = Path(catalogue.__file__).read_text(encoding="utf-8")
    repeated = source.replace('"automation_disabled",', '"automation_run_failed",', 1)
    assert repeated != source

    with pytest.raises(ValueError, match="listed once"):
        exec(compile(repeated, "repeated_catalogue", "exec"), {"__name__": "repeated"})


def test_a_row_added_to_the_catalogue_is_matched_and_found_without_another_change(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    added = EventType(
        "disk_nearly_full", "Disk nearly full", frozenset({"disk_check"}), result="failure"
    )
    monkeypatch.setattr(catalogue, "CATALOGUE", (*catalogue.CATALOGUE, added))

    assert match("disk_check", "failure", None) == (added,)
    assert event_type("disk_nearly_full") == added
    assert match("disk_check", "success", None) == ()


def test_the_starting_rows_keep_their_keys_labels_actions_results_and_subsystems() -> None:
    rows = catalogue.CATALOGUE[: len(PINNED_ROWS)]

    assert [
        (row.key, row.label, tuple(sorted(row.actions)), row.result, row.subsystem) for row in rows
    ] == list(PINNED_ROWS)


def test_the_starting_rows_take_the_defaults_of_every_added_field() -> None:
    rows = catalogue.CATALOGUE[: len(PINNED_ROWS)]

    assert all(
        (row.actor_type, row.reasons, row.when_locked, row.capped) == (None, None, False, False)
        for row in rows
    )


def test_the_new_rows_follow_the_starting_rows_in_order() -> None:
    assert [row.key for row in catalogue.CATALOGUE[len(PINNED_ROWS) :]] == [
        "dockmin_update_lost",
        "job_unscheduled",
        "container_removed",
        "volume_removed",
        "image_removed",
        "stack_removed",
        "network_removed",
        "service_removed",
        "sign_in_refused",
        "user_changed",
        "registry_credential_changed",
        "automation_run_succeeded",
        "container_exited",
        "container_unhealthy",
        "container_health_recovered",
        "container_restarted_by_automation",
        "container_restart_failed",
    ]
    assert len(catalogue.CATALOGUE) == CATALOGUE_SIZE


@pytest.mark.parametrize("action", REMOVAL_ACTIONS)
def test_a_removal_by_a_user_raises_its_own_event_type(action: str) -> None:
    raised = match(action, "success", None, actor_type=USER)

    assert [row.key for row in raised] == [action]


@pytest.mark.parametrize("action", REMOVAL_ACTIONS)
@pytest.mark.parametrize(
    ("subsystem", "actor_type"),
    [
        pytest.param(UPDATER, "subsystem", id="updater-prune"),
        pytest.param(None, ANONYMOUS, id="anonymous"),
        pytest.param(None, None, id="actor-type-not-given"),
    ],
)
def test_a_removal_by_anything_but_a_user_raises_nothing(
    action: str, subsystem: str | None, actor_type: ActorType | None
) -> None:
    assert match(action, "success", subsystem, actor_type=actor_type) == ()


@pytest.mark.parametrize("action", ["container_removed", "image_removed"])
def test_a_failed_removal_by_a_user_raises_nothing(action: str) -> None:
    assert match(action, "failure", None, actor_type=USER) == ()


@pytest.mark.parametrize("reason", REFUSAL_REASONS)
def test_a_sign_in_failure_for_a_listed_reason_raises_sign_in_refused(reason: str) -> None:
    raised = match("login", "failure", None, actor_type=ANONYMOUS, reason=reason)

    assert [row.key for row in raised] == ["sign_in_refused"]


@pytest.mark.parametrize("reason", ["bad_password", "unknown_user"])
def test_the_lock_placing_attempt_raises_sign_in_refused_whatever_its_reason(reason: str) -> None:
    raised = match("login", "failure", None, actor_type=ANONYMOUS, reason=reason, locked=True)

    assert [row.key for row in raised] == ["sign_in_refused"]


@pytest.mark.parametrize("reason", [*PLAIN_FAILURE_REASONS, None])
def test_a_sign_in_failure_for_an_unlisted_reason_without_a_lock_raises_nothing(
    reason: str | None,
) -> None:
    assert match("login", "failure", None, actor_type=ANONYMOUS, reason=reason) == ()


def test_a_successful_sign_in_raises_nothing_even_with_a_listed_reason_and_a_lock() -> None:
    assert match("login", "success", None, reason="locked_out", locked=True) == ()


@pytest.mark.parametrize("action", USER_CHANGE_ACTIONS)
def test_each_listed_user_or_role_change_raises_user_changed(action: str) -> None:
    assert [row.key for row in match(action, "success", None, actor_type=USER)] == ["user_changed"]


@pytest.mark.parametrize(
    "action",
    ["team_created", "team_member_added", "team_member_removed", "team_leader_changed"],
)
def test_a_team_change_raises_nothing(action: str) -> None:
    assert match(action, "success", None, actor_type=USER) == ()


def test_a_failed_user_change_raises_nothing() -> None:
    assert match("user_created", "failure", None, actor_type=USER) == ()


@pytest.mark.parametrize("action", REGISTRY_ACTIONS)
def test_a_registry_credential_create_update_or_delete_raises_its_event_type(action: str) -> None:
    raised = match(action, "success", None, actor_type=USER)

    assert [row.key for row in raised] == ["registry_credential_changed"]


@pytest.mark.parametrize(
    "action",
    [
        "registry_credential_default_set",
        "registry_credential_default_cleared",
        "registry_credential_tested",
        "registry_credential_access_granted",
        "registry_credential_environment_granted",
    ],
)
def test_a_registry_default_test_grant_or_access_row_raises_nothing(action: str) -> None:
    assert match(action, "success", None, actor_type=USER) == ()


@pytest.mark.parametrize("subsystem", ["stack-restarter", UPDATER, None])
def test_a_successful_automation_run_raises_automation_run_succeeded(
    subsystem: str | None,
) -> None:
    raised = match(catalogue.AUTOMATION_RUN_SUCCEEDED_ACTION, "success", subsystem)

    assert [row.key for row in raised] == ["automation_run_succeeded"]


def test_a_failed_automation_run_raises_only_the_failure_type() -> None:
    raised = match("automation_run_failed", "failure", "stack-restarter")

    assert [row.key for row in raised] == ["automation_run_failed"]


def test_only_the_types_that_can_arrive_in_bursts_are_capped() -> None:
    uncapped = [row.key for row in catalogue.CATALOGUE if not row.capped]

    assert uncapped == [
        *(row[0] for row in PINNED_ROWS),
        "dockmin_update_lost",
        "job_unscheduled",
        "container_restarted_by_automation",
        "container_restart_failed",
    ]


@pytest.mark.parametrize("subsystem", [CHECKER, "stack-restarter"])
@pytest.mark.parametrize(
    ("result", "key"),
    [("success", "container_restarted_by_automation"), ("failure", "container_restart_failed")],
)
def test_a_restart_by_an_automation_raises_the_type_of_its_result(
    subsystem: str, result: Outcome, key: str
) -> None:
    raised = match("container_restarted", result, subsystem, actor_type="subsystem")

    assert [row.key for row in raised] == [key]


@pytest.mark.parametrize("result", ["success", "failure"])
def test_a_restart_by_a_user_raises_nothing(result: Outcome) -> None:
    assert match("container_restarted", result, None, actor_type=USER) == ()


def test_a_row_listing_an_empty_reason_set_is_refused() -> None:
    with pytest.raises(ValueError, match="reason"):
        EventType("empty", "Empty", frozenset({"anything"}), reasons=frozenset())


@pytest.mark.parametrize(("key", "label"), RECORDER_ROWS)
def test_a_recorder_row_raises_its_own_event_type(key: str, label: str) -> None:
    raised = match(key, "success", RECORDER)

    assert [(row.key, row.label) for row in raised] == [(key, label)]
    assert event_type(key) == raised[0]
    assert raised[0].capped


@pytest.mark.parametrize(("key", "label"), RECORDER_ROWS)
@pytest.mark.parametrize(
    ("result", "subsystem"),
    [("failure", RECORDER), ("success", "stack-restarter"), ("success", None)],
)
def test_a_recorder_row_from_another_result_or_subsystem_raises_nothing(
    key: str, label: str, result: Outcome, subsystem: str | None
) -> None:
    assert match(key, result, subsystem) == ()
