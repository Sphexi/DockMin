"""The activity row of a container whose update failed: undone, or left where it stopped."""

from collections.abc import Mapping
from typing import Final

from app.db.repositories.activity_event import DetailValue
from app.services.acting import AutomationAuthority
from app.services.activity import ActivityRecorder
from app.services.container_provisioning import RecreateFailed

ROLLED_BACK_ACTION: Final = "container_update_rolled_back"
ROLLBACK_FAILED: Final = "rollback_failed"


async def record_rollback(
    activity: ActivityRecorder,
    authority: AutomationAuthority,
    failure: RecreateFailed,
    *,
    environment_id: int,
    container_id: str,
    detail: Mapping[str, DetailValue],
) -> None:
    """Write the row of a rollback that ended, or failed; nothing when none was tried."""
    known = {key: value for key, value in detail.items() if value is not None}
    if failure.rolled_back:
        await activity.record_event(
            authority.actor,
            action=ROLLED_BACK_ACTION,
            target_type="container",
            target_id=container_id,
            environment_id=environment_id,
            result="success",
            detail=known,
        )
    elif failure.rollback_failed:
        await activity.record_failure(
            authority.actor,
            action=ROLLED_BACK_ACTION,
            target_type="container",
            target_id=container_id,
            environment_id=environment_id,
            reason=ROLLBACK_FAILED,
            message=str(failure),
            detail={
                **known,
                "kept_as": failure.kept_as,
                "rollback_step": failure.rollback_step,
            },
        )
