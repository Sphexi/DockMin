"""The job behind each automation rule: its row, its state and when it next fires."""

from collections.abc import Sequence
from datetime import datetime

from app.db.engine import DatabaseError
from app.db.repositories.automation_rule import AutomationRule
from app.db.repositories.clocked import Clock
from app.db.repositories.job_run import JobRun
from app.db.repositories.scheduled_job import ScheduledJob, ScheduledJobRepository
from app.db.repositories.setting import SettingRepository
from app.scheduler.registry import HandlerRegistry
from app.services.jobs import JobState, job_state, next_run_text, read_subsystem_enabled


class AutomationRuleJobs:
    """Reads the jobs of rules; every rule passed in must be one the caller may already see."""

    def __init__(
        self,
        *,
        jobs: ScheduledJobRepository,
        settings_repo: SettingRepository,
        subsystems: HandlerRegistry,
        clock: Clock,
    ) -> None:
        self._jobs = jobs
        self._settings = settings_repo
        self._subsystems = subsystems
        self._clock = clock

    async def job_of(self, rule: AutomationRule) -> ScheduledJob:
        """Return the rule's job."""
        job = await self._jobs.get_for_rule(rule.id)
        if job is None:
            raise DatabaseError("a rule has no job")
        return job

    async def jobs_of(self, rules: Sequence[AutomationRule]) -> list[ScheduledJob]:
        """Return the rules' jobs, in the order of the rules."""
        found = await self._jobs.get_for_rules([rule.id for rule in rules])
        try:
            return [found[rule.id] for rule in rules]
        except KeyError:
            raise DatabaseError("a rule has no job") from None

    async def state_of(
        self,
        rule: AutomationRule,
        job: ScheduledJob,
        runs: Sequence[JobRun],
        now: datetime,
        switches: dict[str, bool],
    ) -> JobState:
        """Return the state of the rule's job; `switches` keeps the switches already read."""
        if rule.subsystem not in switches:
            switches[rule.subsystem] = await read_subsystem_enabled(self._settings, rule.subsystem)
        return job_state(
            job,
            rule,
            running=bool(runs) and runs[0].outcome is None,
            subsystem_enabled=switches[rule.subsystem],
            available=self._subsystems.get(rule.subsystem) is not None,
            now=now,
        )

    async def next_run(self, job: ScheduledJob, rule: AutomationRule) -> str | None:
        """Return when the job next fires, or None when a gate forbids it."""
        now: datetime = self._clock()
        return next_run_text(
            job,
            rule,
            subsystem_enabled=await read_subsystem_enabled(self._settings, rule.subsystem),
            available=self._subsystems.get(rule.subsystem) is not None,
            now=now,
        )
