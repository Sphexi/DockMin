"""The event types a notification channel can subscribe to, and the activity rows each matches."""

import re
from dataclasses import dataclass
from typing import Final

from app.db.repositories.activity_event import ActorType, Outcome

AUTOMATION_RUN_FAILED_ACTION: Final = "automation_run_failed"
AUTOMATION_RUN_PARTIAL_ACTION: Final = "automation_run_partial"
AUTOMATION_RUN_SUCCEEDED_ACTION: Final = "automation_run_succeeded"
JOB_UNSCHEDULED_ACTION: Final = "scheduled_job_unscheduled"
ENVIRONMENT_UNREACHABLE_ACTION: Final = "environment_unreachable"
ENVIRONMENT_REACHABLE_ACTION: Final = "environment_reachable"
DELIVERY_FAILED_ACTION: Final = "notification_delivery_failed"
CONTAINER_STATE_RECORDER: Final = "container-state-recorder"

_KEY: Final = re.compile(r"[a-z_]{1,64}")


@dataclass(frozen=True, slots=True)
class EventType:
    """One subscribable event type and the activity rows that raise it.

    A row matches when its action is listed, its result equals `result` if that is set, and its
    actor subsystem equals `subsystem` if that is set, its actor type equals `actor_type` if that
    is set, and its reason is in `reasons` if that is set. `when_locked` also matches a row whose
    detail marks a lockout, whatever its reason. A `capped` type is subject to the per-channel
    unsent limit. `failure_label` titles a row whose result is `failure`. The key is stored in
    subscriptions and is never renamed.
    """

    key: str
    label: str
    actions: frozenset[str]
    result: Outcome | None = None
    subsystem: str | None = None
    actor_type: ActorType | None = None
    reasons: frozenset[str] | None = None
    when_locked: bool = False
    capped: bool = False
    failure_label: str | None = None

    def __post_init__(self) -> None:
        if _KEY.fullmatch(self.key) is None:
            raise ValueError("an event type key is 1 to 64 characters of a-z and underscore")
        if not self.actions:
            raise ValueError("an event type lists at least one action")
        if self.reasons is not None and not self.reasons:
            raise ValueError("an event type lists at least one reason when it lists any")
        if DELIVERY_FAILED_ACTION in self.actions:
            raise ValueError("a delivery failure never raises a notification")

    def label_for(self, result: Outcome) -> str:
        """Return the title of a message about a row with this result."""
        if result == "failure" and self.failure_label is not None:
            return self.failure_label
        return self.label


CATALOGUE: Final[tuple[EventType, ...]] = (
    EventType(
        "automation_run_failed",
        "Automation run failed",
        frozenset({AUTOMATION_RUN_FAILED_ACTION, AUTOMATION_RUN_PARTIAL_ACTION}),
        result="failure",
    ),
    EventType(
        "automation_disabled",
        "Automation disabled after repeated failures",
        frozenset({"scheduled_job_disabled"}),
    ),
    EventType(
        "update_applied",
        "Update applied",
        frozenset({"container_recreated", "stack_redeployed", "service_updated"}),
        result="success",
        subsystem="container-updater",
    ),
    EventType(
        "update_rolled_back",
        "Update rolled back",
        frozenset({"container_update_rolled_back", "service_rolled_back"}),
        subsystem="container-updater",
        failure_label="Update rollback failed",
    ),
    EventType(
        "webhook_deployed",
        "Webhook deployment applied",
        frozenset(
            {"container_recreated", "stack_redeployed", "service_updated", "service_force_updated"}
        ),
        result="success",
        subsystem="webhook-receiver",
    ),
    EventType(
        "webhook_rolled_back",
        "Webhook deployment rolled back",
        frozenset({"container_update_rolled_back", "service_rolled_back"}),
        subsystem="webhook-receiver",
        failure_label="Webhook deployment rollback failed",
    ),
    EventType(
        "restart_hold_placed",
        "Restart hold placed",
        frozenset({"container_restart_budget_exhausted"}),
        subsystem="container-health-checker",
    ),
    EventType(
        "restart_hold_released",
        "Restart hold released",
        frozenset({"container_restart_budget_released"}),
        result="success",
    ),
    EventType(
        "backup_sync_failed",
        "Backup or object storage sync failed",
        frozenset({"backup_uploaded", "backup_remote_pruned"}),
        result="failure",
        subsystem="backup-syncer",
    ),
    EventType(
        "log_export_failed",
        "Activity or container log export failed",
        frozenset({"activity_log_exported", "container_log_exported"}),
        result="failure",
    ),
    EventType(
        "environment_unreachable",
        "Environment unreachable",
        frozenset({ENVIRONMENT_UNREACHABLE_ACTION}),
        subsystem="environment-snapshot-refresher",
    ),
    EventType(
        "environment_reachable",
        "Environment reachable again",
        frozenset({ENVIRONMENT_REACHABLE_ACTION}),
        subsystem="environment-snapshot-refresher",
    ),
    EventType(
        "stack_variable_revealed",
        "Stack variable revealed",
        frozenset({"stack_variable_revealed"}),
        result="success",
    ),
    EventType(
        "dockmin_updated",
        "dockmin updated",
        frozenset({"instance_updated"}),
        result="success",
    ),
    EventType(
        "dockmin_update_rolled_back",
        "dockmin update rolled back",
        frozenset({"instance_update_rolled_back"}),
    ),
    EventType(
        "dockmin_update_lost",
        "dockmin update ended without a result",
        frozenset({"instance_update_lost"}),
    ),
    EventType(
        "job_unscheduled",
        "Job no longer scheduled",
        frozenset({JOB_UNSCHEDULED_ACTION}),
    ),
    EventType(
        "container_removed",
        "Container removed",
        frozenset({"container_removed"}),
        result="success",
        actor_type="user",
        capped=True,
    ),
    EventType(
        "volume_removed",
        "Volume removed",
        frozenset({"volume_removed"}),
        result="success",
        actor_type="user",
        capped=True,
    ),
    EventType(
        "image_removed",
        "Image removed",
        frozenset({"image_removed"}),
        result="success",
        actor_type="user",
        capped=True,
    ),
    EventType(
        "stack_removed",
        "Stack removed",
        frozenset({"stack_removed"}),
        result="success",
        actor_type="user",
        capped=True,
    ),
    EventType(
        "network_removed",
        "Network removed",
        frozenset({"network_removed"}),
        result="success",
        actor_type="user",
        capped=True,
    ),
    EventType(
        "service_removed",
        "Swarm service removed",
        frozenset({"service_removed"}),
        result="success",
        actor_type="user",
        capped=True,
    ),
    EventType(
        "sign_in_refused",
        "Sign-in refused or locked out",
        frozenset({"login"}),
        result="failure",
        reasons=frozenset(
            {
                "locked_out",
                "account_disabled",
                "password_sign_in_disabled",
                "jwt_unlinked",
                "jwt_account_disabled",
                "jwt_username_invalid",
                "jwt_username_taken",
            }
        ),
        when_locked=True,
        capped=True,
    ),
    EventType(
        "user_changed",
        "User or role changed",
        frozenset(
            {
                "user_created",
                "user_updated",
                "user_enabled",
                "user_disabled",
                "user_deleted",
                "password_reset",
                "lockout_cleared",
                "sessions_revoked",
            }
        ),
        result="success",
        capped=True,
    ),
    EventType(
        "registry_credential_changed",
        "Registry credential set added, changed or deleted",
        frozenset(
            {
                "registry_credential_created",
                "registry_credential_updated",
                "registry_credential_deleted",
            }
        ),
        result="success",
        capped=True,
    ),
    EventType(
        "automation_run_succeeded",
        "Automation run succeeded",
        frozenset({AUTOMATION_RUN_SUCCEEDED_ACTION}),
        result="success",
        capped=True,
    ),
    EventType(
        "container_exited",
        "Container exited unexpectedly",
        frozenset({"container_exited"}),
        result="success",
        subsystem=CONTAINER_STATE_RECORDER,
        capped=True,
    ),
    EventType(
        "container_unhealthy",
        "Container turned unhealthy",
        frozenset({"container_unhealthy"}),
        result="success",
        subsystem=CONTAINER_STATE_RECORDER,
        capped=True,
    ),
    EventType(
        "container_health_recovered",
        "Container recovered",
        frozenset({"container_health_recovered"}),
        result="success",
        subsystem=CONTAINER_STATE_RECORDER,
        capped=True,
    ),
    EventType(
        "container_restarted_by_automation",
        "Container restarted by an automation",
        frozenset({"container_restarted"}),
        result="success",
        actor_type="subsystem",
    ),
    EventType(
        "container_restart_failed",
        "Container restart by an automation failed",
        frozenset({"container_restarted"}),
        result="failure",
        actor_type="subsystem",
    ),
)

if len({row.key for row in CATALOGUE}) != len(CATALOGUE):
    raise ValueError("an event type key is listed once")


def event_type(key: str) -> EventType | None:
    """Return the catalogue row with this key, or None for a key that is not catalogued."""
    return next((row for row in CATALOGUE if row.key == key), None)


def _raises(
    row: EventType,
    action: str,
    result: Outcome,
    actor_subsystem: str | None,
    actor_type: ActorType | None,
    reason: str | None,
    locked: bool,
) -> bool:
    if action not in row.actions:
        return False
    if row.result is not None and row.result != result:
        return False
    if row.subsystem is not None and row.subsystem != actor_subsystem:
        return False
    if row.actor_type is not None and row.actor_type != actor_type:
        return False
    if row.reasons is None:
        return True
    return (reason is not None and reason in row.reasons) or (row.when_locked and locked)


def match(
    action: str,
    result: Outcome,
    actor_subsystem: str | None,
    *,
    actor_type: ActorType | None = None,
    reason: str | None = None,
    locked: bool = False,
) -> tuple[EventType, ...]:
    """Return the rows an activity event raises, in catalogue order."""
    return tuple(
        row
        for row in CATALOGUE
        if _raises(row, action, result, actor_subsystem, actor_type, reason, locked)
    )
