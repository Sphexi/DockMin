"""What automation rules look like to a viewer: rows, previews, holds and the reviewed digest."""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Final

from app.db.repositories.automation_rule import AutomationRule
from app.db.repositories.job_run import JobRun, RunOutcome
from app.db.repositories.scheduled_job import ScheduledJob, ScheduleKind
from app.services.automation_quick_add import OwnerStanding, QuickAddHelp, QuickAddOption
from app.services.jobs import PAUSE_OPTIONS, JobState
from app.services.webhooks import WebhookView
from app.subsystems.activity_log_exporter import ExportRelease
from app.subsystems.base import TargetPreview
from app.subsystems.selectors import describe_stored

INSTANCE_TARGET: Final = "This instance"


@dataclass(frozen=True, slots=True)
class RuleView:
    """A rule as shown: its job's state, the target in words, and its latest runs.

    last_run is the newest run that was not a dry run. recent holds the newest runs of any kind,
    newest first, one of which may still be in flight. last_dry_run_id is read only for a single
    rule and is None in a listing. owner is set for administrators only.
    """

    rule: AutomationRule
    job: ScheduledJob
    state: JobState
    schedule: str
    target: str
    environment_name: str | None
    owner: str | None
    paused_until: str | None
    last_run: JobRun | None
    recent: tuple[JobRun, ...]
    last_dry_run_id: int | None
    supports_dry_run: bool
    subsystem_enabled: bool
    available: bool
    webhook: WebhookView | None = None
    environment_visible: bool = False

    @property
    def next_run_at(self) -> str | None:
        """Return the stored time of the job's next fire, or None when a gate forbids one."""
        return self.job.next_run_at

    @property
    def held(self) -> int:
        """Return how many containers the last real run counted as held."""
        count = None if self.last_run is None else self.last_run.detail.get("held")
        return count if isinstance(count, int) and not isinstance(count, bool) else 0


@dataclass(frozen=True, slots=True)
class HeldContainer:
    """A container a restart budget holds: since when, and when the rule last saw it unhealthy."""

    container_id: str
    name: str
    held_since: str
    last_unhealthy_at: str


@dataclass(frozen=True, slots=True)
class RuleHolds:
    """The held containers the viewer may read, the first few, and how many more there are.

    note is set when the list could not be built.
    """

    containers: tuple[HeldContainer, ...] = ()
    more: int = 0
    note: str | None = None


@dataclass(frozen=True, slots=True)
class RuleDeletePreview:
    """What deleting a rule takes away, shown before it is confirmed.

    export_release is set for an activity-log-exporter rule only.
    """

    rule: AutomationRule
    job_id: int
    runs: int
    environment_name: str | None
    target: str
    export_release: ExportRelease | None = None


@dataclass(frozen=True, slots=True)
class RulePreview:
    """A rule as it stands for a confirmation: its digest and what its selector matches now.

    target is None when the subsystem offers no preview or the rule has no environment. When the
    environment cannot be read, target has no names and its note says so.
    """

    view: RuleView
    digest: str
    target: TargetPreview | None


@dataclass(frozen=True, slots=True)
class PanelRule:
    """A rule as shown on the object it acts on.

    rule_id, name, target and last_run_id are None unless the viewer owns the rule or is an
    administrator.
    """

    subsystem: str
    schedule: str
    schedule_kind: ScheduleKind
    state: JobState
    next_run_at: str | None
    paused_until: str | None
    last_outcome: RunOutcome | None
    manageable: bool
    rule_id: int | None
    name: str | None
    target: str | None
    last_run_id: int | None


@dataclass(frozen=True, slots=True)
class PanelRules:
    """The rules acting on one object: the first few, how many more matched, and the add offer.

    quick_add lists the enabled automations the object can be added to, and is empty unless
    can_add; quick_add_help carries the facts behind the lines that point elsewhere.
    """

    rules: tuple[PanelRule, ...]
    more: int
    can_add: bool
    pause_options: tuple[tuple[str, str], ...] = PAUSE_OPTIONS
    quick_add: tuple[QuickAddOption, ...] = ()
    quick_add_help: QuickAddHelp = field(default_factory=QuickAddHelp)


@dataclass(frozen=True, slots=True)
class QuickAddPreview:
    """A rule and the object to add to it, as confirmed: the digest, the targets around the add.

    refusal is the reason the add cannot be confirmed, or None. target is None when the rule
    is refused or the subsystem offers no preview. owner_is_other is true when the rule's owner
    is not the viewer; owner_standing is then the owner's access to the object as a run sees it,
    and is None when the owner is the viewer or the add is refused. released_holds counts the
    restart holds the add releases.
    """

    view: RuleView
    digest: str
    names_before: tuple[str, ...]
    names_after: tuple[str, ...]
    target: TargetPreview | None
    refusal: str | None
    owner_is_other: bool
    owner_standing: OwnerStanding | None
    released_holds: int


def rule_digest(rule: AutomationRule, job: ScheduledJob) -> str:
    """Return the SHA-256 hex digest of a rule's selector, parameters and schedule."""
    canonical = json.dumps(
        {
            "target_selector": _structured(rule.target_selector),
            "parameters": _structured(rule.parameters),
            "schedule_kind": job.schedule_kind,
            "schedule_expression": job.schedule_expression,
            "time_zone": job.time_zone,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _structured(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError:
        return text


def describe_target(selector: str) -> str:
    """Describe a rule's stored target selector in words; an empty selector is the instance."""
    return describe_stored(selector) if selector else INSTANCE_TARGET


def last_real_run(runs: Sequence[JobRun]) -> JobRun | None:
    return next((run for run in runs if run.trigger != "dry_run"), None)
