"""notification-sender: delivers queued notifications, one message per channel per pass."""

import asyncio
import ssl
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import ClassVar, Final

import httpx

from app import netcheck
from app.db.engine import Session
from app.db.repositories.activity_event import ActivityEvent, ActivityEventRepository
from app.db.repositories.automation_rule import AutomationRuleRepository
from app.db.repositories.clocked import Clock, parse_timestamp
from app.db.repositories.environment import EnvironmentRepository
from app.db.repositories.notification_channel import (
    NotificationChannel,
    NotificationChannelRepository,
)
from app.db.repositories.notification_outbox import NotificationOutboxRepository, OutboxRow
from app.db.repositories.scheduled_job import OverrunPolicy, ScheduledJobRepository, ScheduleKind
from app.db.repositories.setting import SettingRepository
from app.db.repositories.user import UserRepository
from app.logging import get_logger
from app.notifications import catalogue
from app.notifications.catalogue import DELIVERY_FAILED_ACTION, EventType, event_type
from app.notifications.content import (
    MAX_EVENTS_PER_MESSAGE,
    ActorType,
    NotificationEvent,
    UnsentNote,
)
from app.notifications.delivery import (
    DeliveryError,
    HttpDeliverer,
    HttpTarget,
    message_for,
)
from app.notifications.details import detail_name, detail_rule_name, details_of
from app.notifications.poker import NotificationPoker
from app.notifications.smtp import SmtpTarget
from app.scheduler.model import RunResult
from app.services.activity import (
    CLEAR_LOCKOUT_ACTION,
    LOGIN_ACTION,
    SubsystemActor,
    completed,
    linked_environment,
)
from app.services.activity_csv import ExportRow, export_rows
from app.services.notifications import (
    LINK_BASE_URL_KEY,
    SecretsUnreadable,
    build_target,
    open_secrets,
    send_message,
)
from app.subsystems.base import RunContext, Subsystem, SubsystemDeps

logger = get_logger(__name__)

NAME: Final = "notification-sender"
INTERVAL_SECONDS: Final = 60
MAX_PASSES: Final = 5
CHANNELS_PER_PASS: Final = 20
CONCURRENT_DELIVERIES: Final = 4
RETRY_DELAYS: Final = (timedelta(seconds=120), timedelta(seconds=480))
MAX_EVENT_TYPES_TEXT: Final = 512
TARGET_TYPE: Final = "notification_channel"
MAX_ID_DIGITS: Final = 18
NO_SUCH_ACCOUNT: Final = "no such account"
DELETED_USER: Final = "deleted user"
OPERATOR_COMMAND: Final = "operator command"
ANONYMOUS: Final = "anonymous"
CAPPED_SPACING: Final = timedelta(seconds=INTERVAL_SECONDS)


@dataclass(slots=True)
class _Batch:
    channel: NotificationChannel
    rows: list[OutboxRow]
    events: list[NotificationEvent]
    target: HttpTarget | SmtpTarget | None = field(repr=False)
    unsent: tuple[UnsentNote, ...] = ()
    reported: tuple[UnsentNote, ...] = ()
    capped_only: bool = False
    code: str | None = None
    carried: int = 0

    @property
    def settled_rows(self) -> list[OutboxRow]:
        return self.rows[: self.carried]


@dataclass(slots=True)
class _Tally:
    delivered: int = 0
    retried: int = 0
    failed: int = 0


class NotificationSender(Subsystem):
    """Sends the oldest queued events of each channel as one message and retries failures."""

    name = NAME
    parameters_model = None
    event_policy = "none"
    schedule_kinds: ClassVar[frozenset[ScheduleKind]] = frozenset({"interval"})
    min_interval_seconds = 15
    overrun_policy = "skip"
    allowed_overrun_policies: ClassVar[frozenset[OverrunPolicy]] = frozenset({"skip"})
    cancellation_safe = True
    catch_up = True
    run_timeout = timedelta(minutes=15)
    failure_threshold = None
    requires_environment = False

    def __init__(
        self,
        deps: SubsystemDeps,
        *,
        poker: NotificationPoker | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: netcheck.Resolver | None = None,
        ssl_context: ssl.SSLContext | None = None,
    ) -> None:
        super().__init__(deps)
        self._poker = poker
        self._transport = transport
        self._resolver = resolver
        self._ssl_context = ssl_context
        self._capped_sent: dict[int, datetime] = {}

    async def run(self, context: RunContext) -> RunResult:
        """Deliver what is due, in at most a few passes, and report how many messages were tried."""
        outbox = NotificationOutboxRepository(context.db, context.clock)
        tally = _Tally()
        skipped: set[int] = set()
        if self._poker is not None:
            self._poker.take()
        async with HttpDeliverer(transport=self._transport, clock=context.clock) as http:
            for _ in range(MAX_PASSES):
                channel_ids = await outbox.due_channel_ids(limit=CHANNELS_PER_PASS, exclude=skipped)
                if not channel_ids:
                    if self._poker is not None and self._poker.take():
                        continue
                    break
                await self._pass(context, http, channel_ids, tally, skipped)
        return RunResult(
            "success",
            attempted=tally.delivered + tally.retried + tally.failed,
            detail={
                "delivered": tally.delivered,
                "retried": tally.retried,
                "failed": tally.failed,
            },
        )

    async def _pass(
        self,
        context: RunContext,
        http: HttpDeliverer,
        channel_ids: list[int],
        tally: _Tally,
        skipped: set[int],
    ) -> None:
        link_base = await self._link_base(context)
        now = context.clock()
        batches = [
            batch
            for channel_id in channel_ids
            if (batch := await self._load_batch(context, channel_id, link_base, now, skipped))
            is not None
        ]
        gate = asyncio.Semaphore(CONCURRENT_DELIVERIES)
        recording = asyncio.Lock()

        async def handle(batch: _Batch) -> None:
            await self._deliver(batch, http, gate, now)
            if batch.code is not None:
                skipped.add(batch.channel.id)
            async with recording:
                await completed(self._settle(context, batch, tally))

        outcomes = await asyncio.gather(
            *(handle(batch) for batch in batches), return_exceptions=True
        )
        for outcome in outcomes:
            if isinstance(outcome, BaseException):
                raise outcome

    async def _link_base(self, context: RunContext) -> str | None:
        stored = await SettingRepository(context.db, context.clock).get(LINK_BASE_URL_KEY)
        return None if stored is None or not stored.value else stored.value

    async def _load_batch(
        self,
        context: RunContext,
        channel_id: int,
        link_base: str | None,
        now: datetime,
        skipped: set[int],
    ) -> _Batch | None:
        db, clock = context.db, context.clock
        channels = NotificationChannelRepository(db, clock)
        outbox = NotificationOutboxRepository(db, clock)
        rows = await outbox.due_rows(
            channel_id, limit=MAX_EVENTS_PER_MESSAGE, capped=_capped_keys()
        )
        channel = await channels.get(channel_id)
        if channel is None or not rows:
            return None
        subscribed = await channels.subscriptions(channel_id)
        listed = (
            await channels.environment_ids(channel_id)
            if channel.environment_scope == "listed"
            else frozenset[int]()
        )
        found = await ActivityEventRepository(db, clock).by_ids([row.event_id for row in rows])
        events = {event.id: event for event in found}
        wanted: list[tuple[OutboxRow, ActivityEvent, EventType]] = []
        unwanted: list[int] = []
        attempts = rows[0].attempts
        for row in rows:
            if row.attempts != attempts:
                continue
            event, kind = events.get(row.event_id), event_type(row.event_type)
            scope = (
                None
                if event is None
                else event.environment_id
                if event.environment_id is not None
                else linked_environment(event.detail)
            )
            if (
                event is None
                or kind is None
                or not channel.is_enabled
                or row.event_type not in subscribed
                or (
                    scope is not None
                    and channel.environment_scope == "listed"
                    and scope not in listed
                )
            ):
                unwanted.append(row.id)
            else:
                wanted.append((row, event, kind))
        if unwanted:
            await outbox.delete(unwanted)
        if not wanted:
            return None
        capped_only = wanted[0][2].capped
        last_capped = self._capped_sent.get(channel_id)
        if capped_only and last_capped is not None and now - last_capped < CAPPED_SPACING:
            skipped.add(channel_id)
            return None
        exported = await export_rows(db, [event for _, event, _ in wanted])
        named = {item.event.id: item for item in exported}
        targets = await _target_names(db, clock, exported)
        unsent = tuple(
            UnsentNote(key, kind.label if (kind := event_type(key)) else key, count)
            for key, count in await outbox.unsent_counts(channel_id)
        )
        rows_wanted = [row for row, _, _ in wanted]
        return _Batch(
            channel=channel,
            rows=rows_wanted,
            events=[
                _notification_event(named[event.id], kind, link_base, targets[event.id])
                for _, event, kind in wanted
            ],
            target=self._target_of(channel),
            unsent=unsent,
            capped_only=capped_only,
            carried=len(rows_wanted),
        )

    def _target_of(self, channel: NotificationChannel) -> HttpTarget | SmtpTarget | None:
        try:
            return build_target(channel, open_secrets(self._deps.engine.vault, channel))
        except (SecretsUnreadable, KeyError, ValueError, TypeError):
            return None

    async def _deliver(
        self, batch: _Batch, http: HttpDeliverer, gate: asyncio.Semaphore, now: datetime
    ) -> None:
        if batch.target is None:
            batch.code = "invalid_target"
            return
        async with gate:
            if batch.capped_only:
                self._capped_sent[batch.channel.id] = now
            try:
                sent = await send_message(
                    batch.target,
                    batch.events,
                    channel_name=batch.channel.name,
                    http=http,
                    now=now,
                    unsent=batch.unsent,
                    resolver=self._resolver,
                    ssl_context=self._ssl_context,
                )
                batch.carried, batch.reported = sent.carried, sent.reported
            except DeliveryError as failure:
                batch.code = failure.code
                if failure.carried is not None:
                    batch.carried = max(1, min(failure.carried, len(batch.rows)))
            except Exception as error:
                logger.error("notification_delivery_error", extra={"error": type(error).__name__})
                batch.code = "protocol"

    async def _settle(self, context: RunContext, batch: _Batch, tally: _Tally) -> None:
        db, clock = context.db, context.clock
        outbox = NotificationOutboxRepository(db, clock)
        channels = NotificationChannelRepository(db, clock)
        channel = batch.channel
        if batch.code is None:
            async with db.transaction():
                await outbox.delete([row.id for row in batch.settled_rows])
                await outbox.clear_unsent(
                    channel.id, [(note.event_type, note.count) for note in batch.reported]
                )
                await channels.record_success(channel.id)
            tally.delivered += 1
            return
        ids = [row.id for row in batch.settled_rows]
        tries = batch.rows[0].attempts
        if tries < len(RETRY_DELAYS):
            async with db.transaction():
                await outbox.defer(ids, clock() + RETRY_DELAYS[tries])
            tally.retried += 1
            return
        async with db.transaction():
            await outbox.delete(ids)
            await channels.record_failure(channel.id, message_for(batch.code))
            await context.activity.record_event(
                _actor_of(context),
                action=DELIVERY_FAILED_ACTION,
                target_type=TARGET_TYPE,
                target_id=str(channel.id),
                result="failure",
                detail={
                    "reason": batch.code,
                    "message": message_for(batch.code),
                    "name": channel.name,
                    "kind": channel.kind,
                    "events": len(ids),
                    "event_types": ",".join(sorted({row.event_type for row in batch.settled_rows}))[
                        :MAX_EVENT_TYPES_TEXT
                    ],
                },
            )
        tally.failed += 1


def _capped_keys() -> frozenset[str]:
    return frozenset(kind.key for kind in catalogue.CATALOGUE if kind.capped)


def _actor_of(context: RunContext) -> SubsystemActor:
    run_id = context.actor.job_run_id
    return SubsystemActor(NAME, None, run_id if run_id is not None and run_id > 0 else None)


def _numeric(text: str | None) -> int | None:
    if text is not None and text.isdecimal() and len(text) <= MAX_ID_DIGITS:
        return int(text)
    return None


async def _target_names(db: Session, clock: Clock, rows: list[ExportRow]) -> dict[int, str]:
    """Name each event's target from one batch read per kind; the event id keys the result."""
    users: set[int] = set()
    rules: set[int] = set()
    jobs: set[int] = set()
    environments: set[int] = set()
    for row in rows:
        event = row.event
        target = _numeric(event.target_id)
        match event.target_type:
            case "user" if target is not None:
                users.add(target)
            case "automation_rule" if target is not None and detail_name(event.detail) is None:
                rules.add(target)
            case "scheduled_job" if detail_rule_name(event.detail) is None:
                if event.rule_id is not None:
                    rules.add(event.rule_id)
                if target is not None:
                    jobs.add(target)
            case "environment" if target is not None:
                environments.add(target)
    lookups = _Lookups(
        users=await UserRepository(db).usernames(users),
        rules=await AutomationRuleRepository(db, clock).names(rules),
        jobs=await ScheduledJobRepository(db, clock).subsystems(jobs),
        environments=await EnvironmentRepository(db).names(environments),
    )
    return {row.event.id: _target_name(row.event, lookups) for row in rows}


@dataclass(frozen=True, slots=True)
class _Lookups:
    users: dict[int, str]
    rules: dict[int, str]
    jobs: dict[int, str]
    environments: dict[int, str]


def _target_name(event: ActivityEvent, found: _Lookups) -> str:
    target = _numeric(event.target_id)
    named = detail_name(event.detail)
    resolved: str | None
    match event.target_type:
        case "user":
            if event.action == LOGIN_ACTION and event.result == "failure" and target is None:
                return NO_SUCH_ACCOUNT
            if target is None:
                if event.action == CLEAR_LOCKOUT_ACTION and event.target_id is None:
                    return OPERATOR_COMMAND
                return named or DELETED_USER
            return found.users.get(target) or named or DELETED_USER
        case "scheduled_job":
            resolved = detail_rule_name(event.detail)
            if resolved is None and event.rule_id is not None:
                resolved = found.rules.get(event.rule_id)
            if resolved is None and target is not None:
                resolved = found.jobs.get(target)
        case "automation_rule":
            resolved = named
            if resolved is None and target is not None:
                resolved = found.rules.get(target)
        case "environment":
            resolved = found.environments.get(target) if target is not None else None
            resolved = resolved or named
        case _:
            resolved = named
    return resolved or event.target_id or ""


def _notification_event(
    row: ExportRow, kind: EventType, link_base: str | None, target_name: str
) -> NotificationEvent:
    event = row.event
    actor_type: ActorType
    if event.actor_type == "subsystem":
        actor_type, actor_name = "subsystem", event.actor_subsystem or "unknown"
    elif event.actor_user_id is None:
        actor_type, actor_name = "anonymous", ANONYMOUS
    else:
        actor_type, actor_name = "user", row.actor_username or f"user {event.actor_user_id}"
    return NotificationEvent(
        id=event.id,
        type=kind.key,
        label=kind.label,
        result=event.result,
        actor_type=actor_type,
        actor_name=actor_name,
        actor_rule=detail_rule_name(event.detail),
        target_type=event.target_type,
        target_name=target_name,
        environment_id=event.environment_id,
        environment_name=row.environment_name,
        time=parse_timestamp(event.occurred_at),
        link=None if link_base is None else f"{link_base}/activity/{event.id}",
        target_id=event.target_id,
        run_id=event.job_run_id,
        details=details_of(event.action, event.detail),
    )
