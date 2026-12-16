"""One plain sentence for each activity event, built from what the row recorded."""

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final, NamedTuple

from app.db.repositories.activity_event import ActivityEvent, DetailValue
from app.notifications.content import clean
from app.notifications.detail_keys import OUTPUT_KEYS, SENT_KEYS, counted, duration_words

MAX_VALUE: Final = 160
MAX_LIST: Final = 300
MAX_SUMMARY: Final = 400
SHORT_ID: Final = 12
SHORT_COMMIT: Final = 7
TIMED_OUT_EXIT_CODE: Final = -1

_LEFT_CONTAINER: Final = re.compile(r"(\S+) \(([0-9a-f]{64}), ([a-z]+)\)")
_RUNNING: Final = frozenset({"running", "paused", "restarting"})
_HEX_ID: Final = re.compile(r"(?:sha256:)?([0-9a-f]{40,64})")
_CLASS_NAME: Final = re.compile(r"(?:[A-Z][a-z0-9]+)+")
_LISTED_REASON: Final = re.compile(r"\(([a-z_]{1,64})\)")
_NAME_KEYS: Final = ("name", "container_name", "hostname", "title", "target_name", "label")

_REASONS: Final[Mapping[str, str]] = {
    "unreachable": "the host did not answer",
    "permission_denied": "the automation's owner may not change it",
    "object_busy": "another action was running on it",
    "gone": "it no longer exists",
    "not_found": "it was not found",
    "too_large": "its description is too large to read",
    "outcome_unknown": "the host stopped answering before it confirmed",
    "changed_since_review": "it changed after it was reviewed",
    "restart_budget_exhausted": "its restarts are used up",
    "some_objects_failed": "some objects failed",
    "all_objects_failed": "every object failed",
    "bad_password": "wrong password",
    "unknown_user": "no such account",
    "locked_out": "the account is locked after too many attempts",
    "account_disabled": "the account is disabled",
    "server_busy": "too many sign-ins at once",
    "engine_rejected": "Docker refused the request",
    "image_missing": "the image is not on the host",
    "reference_missing": "something it needs is not on the host",
    "rollback_failed": "the previous version could not be put back",
    "conflict": "its state did not allow it",
    "verification_failed": "the new container did not pass its checks",
    "shutting_down": "dockmin was shutting down",
    "self_identity_incomplete": "dockmin could not yet tell whether it was its own",
}

_VERIFY_FAILURES: Final[Mapping[str, str]] = {
    "exited": "the new container stopped",
    "restarting": "the new container kept restarting",
    "restarted": "the new container kept restarting",
    "not_running": "the new container was not running",
    "unhealthy": "the new container was unhealthy",
    "not_healthy": "the new container did not become healthy in time",
    "unverifiable": "the new container could not be read",
    "gone": "the new container disappeared",
    "interrupted": "dockmin was stopped while it checked the new container",
}

_UPDATE_TRIGGERS: Final = frozenset({"update", "webhook"})

_WORK: Final[Mapping[str, tuple[str, str]]] = {
    "container-updater": ("updated", "object"),
    "container-health-checker": ("restarted", "container"),
    "stack-restarter": ("restarted", "object"),
    "stack-git-syncer": ("synced", "stack"),
    "container-log-exporter": ("exported", "log"),
}


@dataclass(frozen=True, slots=True)
class Summary:
    """What happened, why, and both as one sentence.

    `output` is workload text the sentence quotes; it is empty unless the caller asked for it.
    """

    headline: str
    why: str = ""
    sentence: str = ""
    output: str = ""

    @property
    def text(self) -> str:
        """Return the whole summary, cut to its limit."""
        text = self.sentence or (f"{self.headline}: {self.why}" if self.why else self.headline)
        if self.output:
            text = f"{text}: {self.output}"
        return text if len(text) <= MAX_SUMMARY else f"{text[: MAX_SUMMARY - 1]}…"


class EventState(NamedTuple):
    """A badge: its words and the tone of the state they name."""

    label: str
    tone: str


OBSERVED_STATES: Final[Mapping[str, EventState]] = {
    "container_unhealthy": EventState("Unhealthy", "warn"),
    "container_health_recovered": EventState("Recovered", "ok"),
    "container_exited": EventState("Stopped", "warn"),
    "environment_unreachable": EventState("Unreachable", "warn"),
    "environment_reachable": EventState("Reachable", "ok"),
}


def state_of(event: ActivityEvent) -> EventState:
    """Return the state an observation found, or how an action ended."""
    if event.result == "failure":
        return EventState("Failure", "danger")
    return OBSERVED_STATES.get(event.action, EventState("Success", "ok"))


class _Facts:
    """An event's recorded values, cleaned for display."""

    def __init__(
        self, event: ActivityEvent, environment_name: str | None, target_name: str | None
    ) -> None:
        self.event = event
        self.detail: Mapping[str, DetailValue] = event.detail or {}
        self.environment_name = environment_name
        self.target_name = target_name

    @property
    def failed(self) -> bool:
        return self.event.result == "failure"

    @property
    def unconfirmed(self) -> bool:
        """Report a change that was sent and never confirmed, so it may have happened."""
        return self.failed and self.detail.get("reason") == "outcome_unknown"

    def text(self, key: str, limit: int = MAX_VALUE) -> str:
        value = self.detail.get(key)
        return clean(value, limit) if isinstance(value, str) else ""

    def number(self, key: str) -> int | None:
        value = self.detail.get(key)
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    def flag(self, key: str) -> bool:
        return self.detail.get(key) is True

    @property
    def rule(self) -> str:
        return self.text("rule_name")

    @property
    def by(self) -> str:
        """Return ` by <automation>`, or nothing for a row no automation wrote."""
        return f" by {self.rule}" if self.rule else ""

    @property
    def recorded_name(self) -> str:
        return next((found for key in _NAME_KEYS if (found := self.text(key))), "")

    @property
    def subject(self) -> str:
        """Return the target's name, or a short id when none is known."""
        if found := self.recorded_name:
            return found
        if self.target_name:
            return clean(self.target_name)
        identifier = self.event.target_id
        if identifier is None:
            return ""
        match = _HEX_ID.fullmatch(identifier)
        return clean(identifier) if match is None else match[1][:SHORT_ID]

    def named(self, kind: str) -> str:
        """Return the subject after its kind."""
        subject = self.subject
        return f"{kind} {subject}" if subject else kind

    @property
    def container(self) -> str:
        return self.recorded_name or self.named("Container")

    @property
    def why(self) -> str:
        """Return the product's own explanation, else the reason code in words."""
        if message := self.text("message", MAX_LIST):
            return message.rstrip(".")
        return reason_words(self.text("reason"))


type _Builder = Callable[[_Facts, bool], Summary]


def shareable(detail: Mapping[str, DetailValue] | None) -> dict[str, DetailValue]:
    """Return the values that may leave the host or reach a log line."""
    allowed = SENT_KEYS | OUTPUT_KEYS | {"rule_name"}
    return {key: value for key, value in (detail or {}).items() if key in allowed}


def reason_words(code: str) -> str:
    """Return a reason code, or the exception class name some rows hold, as words."""
    if code in _REASONS:
        return _REASONS[code]
    if _CLASS_NAME.fullmatch(code):
        code = re.sub(r"(?<!^)(?=[A-Z])", " ", code).lower()
    return code.replace("_", " ")


def summary_of(
    event: ActivityEvent,
    *,
    environment_name: str | None = None,
    target_name: str | None = None,
    output: bool = True,
    private: bool = True,
) -> Summary:
    """Summarise one event.

    Without `output` no text a workload or the Engine wrote is quoted, and without `private` no
    value is read that messages may not carry. The names are current ones a caller looked up,
    used when the row recorded none.
    """
    if not private:
        event = replace(event, detail=shareable(event.detail))
    facts = _Facts(event, environment_name, target_name)
    builder = BUILDERS.get(event.action)
    if builder is not None:
        return builder(facts, output)
    plain = PLAIN.get(event.action)
    if plain is None:
        return _unlisted(facts)
    kind, done = plain
    return _plain(facts, facts.container if kind == "Container" else facts.named(kind), done)


def _plain(facts: _Facts, subject: str, done: str) -> Summary:
    if facts.unconfirmed:
        return Summary(f"It is not known whether {subject} was {done}{facts.by}", facts.why)
    if facts.failed:
        return Summary(f"{subject} could not be {done}{facts.by}", facts.why)
    cut_short = " (interrupted)" if facts.flag("interrupted") else ""
    return Summary(f"{subject} was {done}{facts.by}{cut_short}")


def _unlisted(facts: _Facts) -> Summary:
    words = clean(facts.event.action).replace("_", " ")
    headline = f"{words[:1].upper()}{words[1:]}"
    if subject := facts.subject:
        headline = f"{headline}: {subject}"
    return Summary(headline, facts.why if facts.failed else "")


def _checks(facts: _Facts) -> str:
    parts = []
    if streak := facts.number("failing_streak"):
        parts.append(f"{counted(streak, 'check')} failed in a row")
    code = facts.number("health_exit_code")
    if code == TIMED_OUT_EXIT_CODE:
        parts.append("the last one ran out of time")
    elif code is not None:
        parts.append(f"last exit code {code}")
    return ", ".join(parts)


def _unhealthy(facts: _Facts, output: bool) -> Summary:
    return Summary(
        f"{facts.container} is unhealthy",
        _checks(facts) or "its health check is failing",
        output=facts.text("health_output") if output else "",
    )


def _recovered(facts: _Facts, _: bool) -> Summary:
    headline = f"{facts.container} is healthy again"
    seconds = facts.number("unhealthy_seconds")
    after = "" if seconds is None else f" after {duration_words(seconds)}"
    match facts.text("recovered_by"):
        case "restart":
            by = facts.text("restarted_by")
            how = f"following a restart by {by}" if by else "following a restart"
        case "itself":
            how = "without a restart"
        case _:
            return Summary(headline + after)
    return Summary(f"{headline}{after}", how, f"{headline}{after}, {how}")


def _exited(facts: _Facts, output: bool) -> Summary:
    ran = facts.number("ran_seconds")
    headline = f"{facts.container} stopped unexpectedly"
    causes = []
    if (code := facts.number("exit_code")) is not None:
        causes.append(f"exit code {code}")
    if facts.flag("oom_killed"):
        causes.append("out of memory")
    return Summary(
        headline if ran is None else f"{headline} after {duration_words(ran)}",
        ", ".join(causes),
        output=facts.text("start_error") if output else "",
    )


def _budget(facts: _Facts) -> str:
    used, allowed = facts.number("restarts_in_window"), facts.number("max_restarts")
    window = facts.number("window_seconds")
    if used is None:
        return ""
    if allowed is None or window is None:
        return f" (restart {used})"
    return f" (restart {used} of {allowed} in {duration_words(window)})"


def _restarted(facts: _Facts, _: bool) -> Summary:
    subject, joined = facts.container, facts.text("joined")
    if facts.failed:
        headline = f"{subject} could not be restarted{facts.by}"
        if facts.unconfirmed:
            headline = f"It is not known whether {subject} was restarted{facts.by}"
        shared = f"it shares the network of {joined}; " if joined else ""
        return Summary(headline, f"{shared}{facts.why}")
    headline = f"{subject} was restarted{facts.by}"
    if joined:
        recreated = facts.flag("joined_recreated") or facts.text("trigger") in _UPDATE_TRIGGERS
        done = "recreated" if recreated else "restarted"
        because = f"{joined}, whose network it uses, was {done}"
        return Summary(headline, because, f"{subject} was restarted because {because}")
    match facts.text("trigger"):
        case "unhealthy":
            checks = _checks(facts)
            why = f"It was unhealthy{f': {checks}' if checks else ''}{_budget(facts)}"
            return Summary(headline, why, f"{headline} because it was unhealthy{_budget(facts)}")
        case "stale_network":
            because = f"the container whose network it uses was replaced{_budget(facts)}"
            return Summary(headline, because, f"{headline} because {because}")
        case "schedule":
            return Summary(headline, "Its schedule was due", f"{headline} on schedule")
    return Summary(f"{headline}{' (interrupted)' if facts.flag('interrupted') else ''}")


def _budget_used(facts: _Facts, _: bool) -> Summary:
    restarts, window = facts.number("restarts"), facts.number("window_seconds")
    used = ""
    if restarts is not None and window is not None:
        used = f" after {counted(restarts, 'restart')} in {duration_words(window)}"
    return Summary(
        f"{facts.container} is still failing and will not be restarted again{facts.by}",
        f"its restart limit was reached{used}",
    )


def _budget_released(facts: _Facts, _: bool) -> Summary:
    why = {
        "automatic": "it stayed healthy long enough",
        "gone": "the container no longer exists",
    }.get(facts.text("released"), "")
    return Summary(f"Automatic restarts of {facts.container} were allowed again", why)


def _container_created(facts: _Facts, _: bool) -> Summary:
    plain = _plain(facts, facts.container, "created")
    if facts.failed or not facts.flag("start_failed"):
        return plain
    return Summary(f"{plain.headline} but did not start", reason_words(facts.text("start_failure")))


def _recreated(facts: _Facts, _: bool) -> Summary:
    subject, joined = facts.container, facts.text("joined")
    reference = facts.text("reference") or facts.text("image")
    updated = bool(facts.text("image_after") or facts.text("digest_after"))
    done = f"updated to {reference}" if updated and reference else "recreated"
    if facts.failed:
        if left := _left_behind(facts):
            return Summary(f"{subject} could not be {done}{facts.by}", left)
        why = facts.why
        if facts.flag("rolled_back"):
            why = f"{why}; the old container was put back"
        elif facts.flag("rollback_failed"):
            why = f"{why}; the old container could not be put back"
        return Summary(f"{subject} could not be {done}{facts.by}", why)
    headline = f"{subject} was {done}{facts.by}"
    if joined:
        because = f"{joined}, whose network it uses, was recreated"
        return Summary(headline, because, f"{subject} was recreated because {because}")
    return Summary(headline)


def _left_behind(facts: _Facts) -> str:
    """Name each container a failed recreate left, its state, and what is left to do by hand."""
    found = _LEFT_CONTAINER.findall(str(facts.detail.get("containers_left") or ""))
    if not found:
        return ""
    cause = (
        "it was interrupted" if facts.flag("interrupted") else reason_words(facts.text("reason"))
    )
    named = ", ".join(f"{clean(name)} ({clean(state)})" for name, _, state in found)
    return f"{cause}. Left on the host: {named}. {_left_to_do(facts, found)}"


def _left_to_do(facts: _Facts, found: Sequence[tuple[str, str, str]]) -> str:
    original = next((each for each in found if each[1] == facts.event.target_id), None)
    others = [each for each in found if each is not original]
    recovery = facts.text("recovery")
    if original is None:
        return f"The original no longer exists; check that {clean(others[0][0])} is the one wanted"
    if recovery == "name_taken":
        back = _back(facts, original)
        return f"Another container has the name {facts.container}: free it, then {back}"
    if others:
        other = clean(others[0][0])
        if others[0][2] in _RUNNING:
            return f"Keep one: remove the original, or remove {other} and {_back(facts, original)}"
        return f"Remove {other}, then {_back(facts, original)}"
    if recovery == "stop_pending":
        return "The stop may still take effect: start it again if it does"
    return f"To finish, {_back(facts, original)}"


def _back(facts: _Facts, original: tuple[str, str, str]) -> str:
    """Say how the original gets its name and its process back."""
    steps = []
    if original[0] != facts.recorded_name:
        steps.append(f"rename the original to {facts.container}")
    if original[2] not in _RUNNING:
        steps.append("start it" if steps else "start the original if it should run")
    return " and ".join(steps) or "check the original"


def _rolled_back(facts: _Facts, output: bool) -> Summary:
    subject = facts.container if facts.event.target_type == "container" else facts.named("Service")
    if facts.failed:
        return Summary(
            f"{subject} could not be rolled back after a failed update",
            _left_behind(facts) or facts.why,
        )
    failure = facts.text("verify_failure")
    cause = _VERIFY_FAILURES.get(failure) or reason_words(
        failure or facts.text("rollback_reason") or facts.text("reason")
    )
    if checks := _checks(facts):
        cause = f"{cause}; {checks}"
    reference = facts.text("reference")
    to = f" to {reference}" if reference else ""
    return Summary(
        f"{subject} was rolled back after an update{to} failed",
        cause,
        output=(facts.text("health_output") or facts.text("start_error")) if output else "",
    )


def _service_rolled_back(facts: _Facts, output: bool) -> Summary:
    if facts.event.actor_type == "subsystem":
        return _rolled_back(facts, output)
    return _plain(facts, facts.named("Service"), "rolled back")


def _stack_changed(done: str) -> _Builder:
    def build(facts: _Facts, _: bool) -> Summary:
        plain = _plain(facts, facts.named("Stack"), done)
        if facts.failed:
            return plain
        before, after = facts.text("commit_before"), facts.text("commit_after")
        if after:
            since = f" from commit {before[:SHORT_COMMIT]}" if before else ""
            return Summary(f"{plain.headline}{since} to commit {after[:SHORT_COMMIT]}")
        if images := facts.text("updated_references", MAX_LIST):
            return Summary(plain.headline, f"new images for {images}")
        if facts.text("trigger") == "schedule":
            return Summary(f"{plain.headline} on schedule")
        return plain

    return build


def _service_updated(facts: _Facts, _: bool) -> Summary:
    reference = facts.text("reference")
    updated = bool(facts.text("digest_after") or facts.text("image_after")) and bool(reference)
    done = f"updated to {reference}" if updated else "updated"
    return _plain(facts, facts.named("Service"), done)


def _service_scaled(facts: _Facts, _: bool) -> Summary:
    before, after = facts.number("replicas_before"), facts.number("replicas_after")
    change = "" if before is None or after is None else f" from {before} to {after} replicas"
    return _plain(facts, facts.named("Service"), f"scaled{change}")


def _changed_value(kind: str, done: str, before: str, after: str) -> _Builder:
    def build(facts: _Facts, _: bool) -> Summary:
        plain = _plain(facts, facts.named(kind), done)
        old, new = facts.text(before), facts.text(after)
        if facts.failed or not new:
            return plain
        return Summary(f"{plain.headline}{f' from {old}' if old else ''} to {new}")

    return build


def _run(facts: _Facts, _: bool) -> Summary:
    rule = facts.rule or facts.named("Automation")
    done, failed = facts.number("done") or 0, facts.number("failed") or 0
    names = facts.text("done_names", MAX_LIST)
    failures = _LISTED_REASON.sub(
        lambda found: f"({reason_words(found[1])})", facts.text("failed_names", MAX_LIST)
    )
    verb, noun = _WORK.get(facts.event.actor_subsystem or "", ("handled", "object"))
    parts = []
    if done:
        parts.append(f"{verb} {counted(done, noun)}{f': {names}' if names else ''}")
    if failed:
        parts.append(f"{failed} failed{f': {failures}' if failures else ''}")
    if parts:
        return Summary(f"{rule}{':' if not done else ''} {'; '.join(parts)}{_scope(facts)}")
    if facts.failed:
        partly = facts.event.action == "automation_run_partial"
        return Summary(f"{rule} {'partly failed' if partly else 'failed'}", facts.why)
    attempted = facts.number("attempted")
    made = f": {counted(attempted, 'change')} made" if attempted else ""
    return Summary(f"{rule} ran{made}")


def _scope(facts: _Facts) -> str:
    matched, unhealthy = facts.number("matched"), facts.number("unhealthy")
    if matched is None or unhealthy is None or matched <= unhealthy:
        return ""
    return f" ({matched} checked, {unhealthy} unhealthy)"


def _environment(facts: _Facts) -> str:
    name = facts.environment_name or facts.text("name") or facts.target_name
    return clean(name) if name else facts.named("Environment")


def _stage(facts: _Facts) -> str:
    stage = facts.text("failed_stage").replace("_", " ")
    return f"the {stage} step failed" if stage else ""


def _environment_down(facts: _Facts, _: bool) -> Summary:
    return Summary(f"{_environment(facts)} is unreachable", facts.why or _stage(facts))


def _environment_up(facts: _Facts, _: bool) -> Summary:
    seconds = facts.number("unreachable_seconds")
    after = "" if seconds is None else f" after {duration_words(seconds)}"
    return Summary(f"{_environment(facts)} is reachable again{after}")


def _environment_changed(done: str) -> _Builder:
    return lambda facts, _: _plain(facts, _environment(facts), done)


def _sign_in(facts: _Facts, _: bool) -> Summary:
    address, who = facts.text("address"), facts.text("username") or facts.text("identity")
    where = f" from {address}" if address else ""
    if not facts.failed:
        return Summary(f"Signed in{where}")
    account = f" for {who}" if who else ""
    locked = "; the account is now locked" if facts.flag("locked") else ""
    return Summary(f"Sign-in failed{account}{where}", f"{facts.why}{locked}")


def _user_updated(facts: _Facts, _: bool) -> Summary:
    plain = _plain(facts, facts.named("User"), "changed")
    if facts.failed:
        return plain
    changes = []
    if old := facts.text("old_username"):
        changes.append(f"renamed from {old}")
    if role := facts.text("new_role"):
        changes.append(f"role {facts.text('old_role')} to {role}")
    if facts.text("external_identity_set"):
        changes.append("sign-in identity linked")
    if facts.text("external_identity_cleared"):
        changes.append("sign-in identity unlinked")
    return Summary(plain.headline, ", ".join(changes))


def _sessions_ended(facts: _Facts, _: bool) -> Summary:
    plain = _plain(facts, facts.named("User"), "signed out everywhere")
    ended = facts.number("sessions_ended")
    if facts.failed or ended is None:
        return plain
    return Summary(plain.headline, f"{counted(ended, 'session')} ended")


def _lock_cleared(facts: _Facts, _: bool) -> Summary:
    who = facts.text("name") or facts.text("subject") or facts.subject or "an account"
    if not facts.failed and facts.number("locks_lifted") == 0:
        return Summary(f"There was no sign-in lock to lift for {who}")
    return _plain(facts, f"The sign-in lock for {who}", "lifted")


def _granted(kind: str, done: str) -> _Builder:
    def build(facts: _Facts, _: bool) -> Summary:
        who = next(
            (
                found
                for key in ("grantee_name", "grantee", "environment_name")
                if (found := facts.text(key))
            ),
            "",
        )
        subject = _environment(facts) if kind == "environment" else facts.named(kind)
        return _plain(facts, f"Access to {subject}", f"{done} {who}".rstrip())

    return build


def _tested(kind: str) -> _Builder:
    def build(facts: _Facts, _: bool) -> Summary:
        if kind == "environment":
            subject = _environment(facts)
        else:
            subject = facts.recorded_name or facts.text("address") or facts.named(kind)
        status = facts.text("status")
        assumed = status == "reachable" if status else not facts.failed
        if facts.detail.get("passed", assumed) is True:
            return Summary(f"The connection test of {subject} passed")
        return Summary(f"The connection test of {subject} failed", facts.why or _stage(facts))

    return build


def _transfer(kind: str, what: str, *, finished: bool) -> _Builder:
    def build(facts: _Facts, _: bool) -> Summary:
        subject = facts.container if kind == "Container" else facts.named(kind)
        path = facts.text("path")
        of = f"{what} of {f'{path} in ' if path else ''}{subject}"
        if not facts.failed:
            return Summary(f"{of} {'finished' if finished else 'started'}")
        return Summary(f"{of} {'did not finish' if finished else 'could not start'}", facts.why)

    return build


def _sent(what: str) -> _Builder:
    def build(facts: _Facts, _: bool) -> Summary:
        place = facts.text("target_name")
        to = f" to {place}" if place else ""
        subject = facts.text("container_name") or facts.text("service_name")
        return _plain(facts, f"{what}{f' of {subject}' if subject else ''}", f"sent{to}")

    return build


def _backups_pruned(facts: _Facts, _: bool) -> Summary:
    place = facts.text("target_name")
    on = f" on {place}" if place else ""
    if facts.failed:
        return Summary(f"Old backups{on} could not all be deleted{facts.by}", facts.why)
    deleted = counted(facts.number("deleted") or 0, "old backup")
    return Summary(f"{deleted}{on} deleted{facts.by}")


def _job(facts: _Facts) -> str:
    job = facts.rule or facts.text("subsystem") or facts.event.actor_subsystem
    return job or facts.named("Job")


def _job_changed(done: str) -> _Builder:
    return lambda facts, _: _plain(facts, _job(facts), done)


def _job_disabled(facts: _Facts, _: bool) -> Summary:
    failures, last = facts.number("consecutive_failures"), facts.text("last_reason")
    parts = []
    if failures is not None:
        parts.append(f"{counted(failures, 'failure')} in a row")
    if last:
        parts.append(f"the last: {reason_words(last)}")
    return Summary(f"{_job(facts)} was turned off", ", ".join(parts))


def _job_unscheduled(facts: _Facts, _: bool) -> Summary:
    return Summary(f"{_job(facts)} will not run again until it is fixed", facts.why)


def _run_requested(facts: _Facts, _: bool) -> Summary:
    run = "A test run" if facts.flag("dry_run") else "A run"
    return _plain(facts, f"{run} of {_job(facts)}", "started")


def _run_interrupted(facts: _Facts, _: bool) -> Summary:
    return Summary(f"A run of {_job(facts)} was interrupted", facts.why)


def _log_pruned(facts: _Facts, _: bool) -> Summary:
    if facts.failed:
        return Summary("Old activity could not all be removed", facts.why)
    days = facts.number("retention_days")
    age = "" if days is None else f" older than {counted(days, 'day')}"
    removed = counted(facts.number("removed") or 0, "event")
    return Summary(f"{removed}{age} removed from the activity log")


def _delivery_failed(facts: _Facts, _: bool) -> Summary:
    events = facts.number("events")
    what = "Notifications" if events is None else counted(events, "notification")
    return Summary(f"{what} could not be delivered to {facts.subject}", facts.why)


def _fixed(done: str, failed: str = "") -> _Builder:
    """Build the same words for every event of an action; `failed` defaults to `done`."""
    return lambda facts, _: Summary(failed or done, facts.why) if facts.failed else Summary(done)


def _self_update_undone(facts: _Facts, _: bool) -> Summary:
    why = facts.why or reason_words(facts.text("cause"))
    if facts.failed and facts.text("reason") == "rollback_failed":
        return Summary("dockmin could not go back to its previous version", why)
    return Summary("dockmin went back to its previous version", why)


def _image(done: str) -> _Builder:
    def build(facts: _Facts, _: bool) -> Summary:
        reference = facts.text("reference")
        return _plain(facts, f"Image {reference}" if reference else facts.named("Image"), done)

    return build


def _network_member(done: str) -> _Builder:
    def build(facts: _Facts, _: bool) -> Summary:
        network = facts.text("network_name")
        return _plain(facts, facts.container, f"{done} network {network}" if network else done)

    return build


def _kind(facts: _Facts) -> str:
    return clean(facts.event.target_type).replace("_", " ")


def _access(done: str) -> _Builder:
    def build(facts: _Facts, _: bool) -> Summary:
        return _plain(facts, f"Access to {facts.named(_kind(facts))}", done)

    return build


def _update_refused(facts: _Facts, _: bool) -> Summary:
    subject = facts.recorded_name or facts.named(_kind(facts))
    return Summary(f"An update of {subject} was refused{facts.by}", facts.why)


def _bindings_reaped(facts: _Facts, _: bool) -> Summary:
    removed = counted(facts.number("count") or 0, "unused registry sign-in")
    return Summary(f"{removed} removed from images")


BUILDERS: Final[Mapping[str, _Builder]] = {
    "container_unhealthy": _unhealthy,
    "container_health_recovered": _recovered,
    "container_exited": _exited,
    "container_restarted": _restarted,
    "container_restart_budget_exhausted": _budget_used,
    "container_restart_budget_released": _budget_released,
    "container_created": _container_created,
    "container_recreated": _recreated,
    "container_update_rolled_back": _rolled_back,
    "container_file_download_started": _transfer("Container", "The download", finished=False),
    "container_file_downloaded": _transfer("Container", "The download", finished=True),
    "container_export_started": _transfer("Container", "The export", finished=False),
    "container_exported": _transfer("Container", "The export", finished=True),
    "volume_export_started": _transfer("volume", "The export", finished=False),
    "volume_exported": _transfer("volume", "The export", finished=True),
    "stack_export_started": _transfer("stack", "The export", finished=False),
    "stack_exported": _transfer("stack", "The export", finished=True),
    "network_connected": _network_member("connected to"),
    "network_disconnected": _network_member("disconnected from"),
    "image_pulled": _image("pulled"),
    "image_pushed": _image("pushed"),
    "image_tagged": _image("tagged"),
    "image_untagged": _image("untagged"),
    "image_bindings_reaped": _bindings_reaped,
    "image_update_refused": _update_refused,
    "registry_credential_tested": _tested("registry credential set"),
    "registry_credential_environment_granted": _granted("registry credential set", "given to"),
    "registry_credential_environment_revoked": _granted("registry credential set", "taken from"),
    "registry_credential_access_granted": _granted("registry credential set", "given to"),
    "registry_credential_access_revoked": _granted("registry credential set", "taken from"),
    "stack_updated": _stack_changed("changed"),
    "stack_redeployed": _stack_changed("redeployed"),
    "stack_restarted": _stack_changed("restarted"),
    "service_updated": _service_updated,
    "service_scaled": _service_scaled,
    "service_rolled_back": _service_rolled_back,
    "node_availability_changed": _changed_value(
        "Node", "changed", "availability_before", "availability_after"
    ),
    "node_role_changed": _changed_value("Node", "changed", "role_before", "role_after"),
    "automation_run_succeeded": _run,
    "automation_run_partial": _run,
    "automation_run_failed": _run,
    "job_run_requested": _run_requested,
    "job_run_interrupted": _run_interrupted,
    "scheduled_job_paused": _job_changed("paused"),
    "scheduled_job_resumed": _job_changed("resumed"),
    "scheduled_job_enabled": _job_changed("turned on again"),
    "scheduled_job_disabled": _job_disabled,
    "scheduled_job_unscheduled": _job_unscheduled,
    "environment_unreachable": _environment_down,
    "environment_reachable": _environment_up,
    "environment_created": _environment_changed("added"),
    "environment_updated": _environment_changed("changed"),
    "environment_deleted": _environment_changed("removed"),
    "environment_tags_set": _environment_changed("given new tags"),
    "environment_group_assigned": _environment_changed("moved to another group"),
    "environment_connection_tested": _tested("environment"),
    "environment_access_granted": _granted("environment", "given to"),
    "environment_access_revoked": _granted("environment", "taken from"),
    "environment_group_access_granted": _granted("environment group", "given to"),
    "environment_group_access_revoked": _granted("environment group", "taken from"),
    "object_storage_target_tested": _tested("storage target"),
    "backup_uploaded": _sent("A backup"),
    "backup_remote_pruned": _backups_pruned,
    "activity_log_exported": _sent("The activity log"),
    "container_log_exported": _sent("The log"),
    "activity_log_pruned": _log_pruned,
    "login": _sign_in,
    "logout": _fixed("Signed out"),
    "lockout_cleared": _lock_cleared,
    "sessions_revoked": _sessions_ended,
    "user_updated": _user_updated,
    "profile_updated": _user_updated,
    "team_renamed": _changed_value("Team", "renamed", "old_name", "new_name"),
    "resource_control_created": _access("restricted"),
    "resource_control_updated": _access("changed"),
    "resource_control_deleted": _access("reset"),
    "notification_delivery_failed": _delivery_failed,
    "bootstrap": _fixed("The first administrator was created", "First-time setup failed"),
    "password_change": _fixed("A user changed their password", "A password change failed"),
    "reveal_window_opened": _fixed(
        "Viewing secret variables was allowed for a few minutes",
        "Viewing secret variables was refused",
    ),
    "backup_downloaded": _fixed("A backup was downloaded", "A backup download failed"),
    "instance_restore_started": _fixed("A restore was started", "A restore could not start"),
    "instance_restore_key_rejected": _fixed("The restore key was rejected"),
    "instance_restore_failed": _fixed("The restore failed"),
    "instance_restored": _fixed("dockmin was restored from a backup", "The restore failed"),
    "instance_automation_resumed": _fixed(
        "Automations were resumed after a restore", "Automations could not be resumed"
    ),
    "encryption_key_changed": _fixed(
        "The encryption key was changed", "The encryption key could not be changed"
    ),
    "encryption_values_checked": _fixed(
        "Stored secrets were checked", "The check of stored secrets failed"
    ),
    "encryption_rekey_requested": _fixed(
        "Re-encryption of stored secrets was requested", "Re-encryption could not be requested"
    ),
    "encryption_rekey_completed": _fixed(
        "Stored secrets were re-encrypted", "Re-encryption of stored secrets failed"
    ),
    "instance_restart_requested": _fixed(
        "A restart of dockmin was requested", "dockmin could not be restarted"
    ),
    "instance_update_requested": _fixed(
        "An update of dockmin was requested", "The update of dockmin could not start"
    ),
    "instance_updated": _fixed("dockmin was updated", "The update of dockmin failed"),
    "instance_update_rolled_back": _self_update_undone,
    "instance_update_abandoned": _fixed("The update of dockmin was abandoned"),
    "instance_update_lost": _fixed("The outcome of an update of dockmin is unknown"),
    "notification_settings_updated": _fixed(
        "Notification settings were changed", "Notification settings could not be changed"
    ),
}

PLAIN: Final[Mapping[str, tuple[str, str]]] = {
    "container_started": ("Container", "started"),
    "container_stopped": ("Container", "stopped"),
    "container_killed": ("Container", "killed"),
    "container_paused": ("Container", "paused"),
    "container_unpaused": ("Container", "unpaused"),
    "container_removed": ("Container", "removed"),
    "container_imported": ("Container", "imported"),
    "container_exec_started": ("A terminal in container", "opened"),
    "container_exec_ended": ("A terminal in container", "closed"),
    "container_attach_started": ("A console of container", "opened"),
    "container_attach_ended": ("A console of container", "closed"),
    "image_removed": ("Image", "removed"),
    "image_bound": ("The registry sign-in for image", "set"),
    "image_rebound": ("The registry sign-in for image", "changed"),
    "image_binding_removed": ("The registry sign-in for image", "removed"),
    "image_binding_credential_missing": ("The registry sign-in for image", "lost"),
    "registry_credential_created": ("Registry credential set", "added"),
    "registry_credential_updated": ("Registry credential set", "changed"),
    "registry_credential_deleted": ("Registry credential set", "deleted"),
    "registry_credential_default_set": ("Registry credential set", "made the default"),
    "registry_credential_default_cleared": ("Registry credential set", "unset as the default"),
    "network_created": ("Network", "created"),
    "network_removed": ("Network", "removed"),
    "volume_created": ("Volume", "created"),
    "volume_removed": ("Volume", "removed"),
    "volume_imported": ("Volume", "imported"),
    "stack_created": ("Stack", "created"),
    "stack_deployed": ("Stack", "deployed"),
    "stack_started": ("Stack", "started"),
    "stack_stopped": ("Stack", "stopped"),
    "stack_removed": ("Stack", "removed"),
    "stack_forgotten": ("Stack", "forgotten"),
    "stack_adopted": ("Stack", "adopted"),
    "stack_imported": ("Stack", "imported"),
    "stack_files_read": ("The file of stack", "read from the host"),
    "stack_variable_revealed": ("A secret variable of stack", "shown"),
    "stack_dismissed": ("Unmanaged stack", "dismissed"),
    "stack_dismissal_cleared": ("Unmanaged stack", "listed again"),
    "stack_git_source_updated": ("The Git source of stack", "changed"),
    "stack_git_source_removed": ("The Git source of stack", "removed"),
    "service_created": ("Service", "created"),
    "service_force_updated": ("Service", "restarted"),
    "service_credentials_refreshed": ("The registry sign-in of service", "renewed"),
    "service_removed": ("Service", "removed"),
    "node_labels_changed": ("The label set of node", "changed"),
    "node_removed": ("Node", "removed"),
    "config_created": ("Config", "created"),
    "config_labels_changed": ("The label set of config", "changed"),
    "config_removed": ("Config", "removed"),
    "secret_created": ("Secret", "created"),
    "secret_labels_changed": ("The label set of secret", "changed"),
    "secret_removed": ("Secret", "removed"),
    "automation_rule_created": ("Automation", "created"),
    "automation_rule_updated": ("Automation", "changed"),
    "automation_rule_enabled": ("Automation", "turned on"),
    "automation_rule_disabled": ("Automation", "turned off"),
    "automation_rule_paused": ("Automation", "paused"),
    "automation_rule_resumed": ("Automation", "resumed"),
    "automation_rule_deleted": ("Automation", "deleted"),
    "webhook_token_rotated": ("The webhook address of", "replaced"),
    "webhook_token_revoked": ("The webhook address of", "revoked"),
    "subsystem_enabled": ("Automation type", "turned on"),
    "subsystem_disabled": ("Automation type", "turned off"),
    "password_reset": ("The password of user", "reset"),
    "token_created": ("API token", "created"),
    "token_revoked": ("API token", "revoked"),
    "user_created": ("User", "created"),
    "user_enabled": ("User", "enabled"),
    "user_disabled": ("User", "disabled"),
    "user_deleted": ("User", "deleted"),
    "team_created": ("Team", "created"),
    "team_deleted": ("Team", "deleted"),
    "team_member_added": ("A member of team", "added"),
    "team_member_removed": ("A member of team", "removed"),
    "team_leader_changed": ("A leader of team", "changed"),
    "environment_group_created": ("Environment group", "created"),
    "environment_group_updated": ("Environment group", "changed"),
    "environment_group_deleted": ("Environment group", "deleted"),
    "tag_created": ("Tag", "created"),
    "tag_deleted": ("Tag", "deleted"),
    "template_catalogue_created": ("Template catalogue", "added"),
    "template_catalogue_updated": ("Template catalogue", "changed"),
    "template_catalogue_refreshed": ("Template catalogue", "refreshed"),
    "template_catalogue_deleted": ("Template catalogue", "deleted"),
    "custom_template_created": ("Template", "created"),
    "custom_template_updated": ("Template", "changed"),
    "custom_template_deleted": ("Template", "deleted"),
    "custom_template_shared": ("The sharing of template", "changed"),
    "custom_template_refreshed": ("Template", "refreshed from its repository"),
    "custom_template_git_source_updated": ("The Git source of template", "changed"),
    "custom_template_git_source_removed": ("The Git source of template", "removed"),
    "object_storage_target_created": ("Storage target", "added"),
    "object_storage_target_updated": ("Storage target", "changed"),
    "object_storage_target_deleted": ("Storage target", "deleted"),
    "notification_channel_created": ("Notification channel", "added"),
    "notification_channel_updated": ("Notification channel", "changed"),
    "notification_channel_deleted": ("Notification channel", "deleted"),
    "notification_channel_tested": ("Notification channel", "tested"),
    "notification_subscriptions_changed": ("The event list of channel", "changed"),
}
