"""The activity row of a container whose update failed, as the subsystems name it."""

from app.services.container_rollbacks import ROLLBACK_FAILED, ROLLED_BACK_ACTION, record_rollback

__all__ = ["ROLLBACK_FAILED", "ROLLED_BACK_ACTION", "record_rollback"]
