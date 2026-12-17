"""What enabling, running or deleting an automation rule would do, shown before it is confirmed."""

from app.auth.principal import Principal
from app.db.engine import Session
from app.db.repositories.clocked import Clock
from app.db.repositories.job_run import JobRunRepository
from app.services.automation_rule_access import AutomationRuleAccess
from app.services.automation_rule_queries import AutomationRuleQueries
from app.services.automation_rule_views import (
    RuleDeletePreview,
    RulePreview,
    describe_target,
    rule_digest,
)
from app.services.object_inspector import EnvironmentUnavailable, ObjectTooLarge
from app.subsystems.activity_log_exporter import NAME as EXPORTER
from app.subsystems.activity_log_exporter import export_release
from app.subsystems.base import TargetPreview


class AutomationRulePreviews:
    """Describes a change to a rule the caller may see; nothing here changes one."""

    def __init__(
        self,
        *,
        db: Session,
        access: AutomationRuleAccess,
        queries: AutomationRuleQueries,
        clock: Clock,
    ) -> None:
        self._db = db
        self._access = access
        self._queries = queries
        self._runs = JobRunRepository(db, clock)
        self._clock = clock

    async def delete_preview(self, actor: Principal, rule_id: int) -> RuleDeletePreview:
        """Name what deleting the rule takes away; deletes nothing."""
        view = await self._queries.detail(actor, rule_id, with_dry_run=False)
        rule = view.rule
        return RuleDeletePreview(
            rule=rule,
            job_id=view.job.id,
            runs=await self._runs.count_for_job(view.job.id),
            environment_name=view.environment_name,
            target=describe_target(rule.target_selector),
            export_release=(
                await export_release(self._db, self._clock, rule.id)
                if rule.subsystem == EXPORTER
                else None
            ),
        )

    async def enable_preview(self, actor: Principal, rule_id: int) -> RulePreview:
        """Return what enabling the rule would act on, as the viewer may see it; changes nothing."""
        return await self._preview(actor, rule_id)

    async def run_preview(self, actor: Principal, rule_id: int) -> RulePreview:
        """Return what a run of the rule would act on, as the viewer may see it; changes nothing."""
        return await self._preview(actor, rule_id)

    async def _preview(self, actor: Principal, rule_id: int) -> RulePreview:
        view = await self._queries.detail(actor, rule_id)
        rule = view.rule
        handler = self._access.handler(rule.subsystem)
        target: TargetPreview | None = None
        if rule.environment_id is not None:
            try:
                target = await handler.preview_targets(
                    actor, rule.environment_id, rule.target_selector
                )
            except (EnvironmentUnavailable, ObjectTooLarge) as error:
                target = TargetPreview(names=(), others=0, note=str(error))
        return RulePreview(view=view, digest=rule_digest(rule, view.job), target=target)
