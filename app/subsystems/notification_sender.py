"""notification-sender: delivers queued notifications, one message per channel per pass."""

import asyncio
import ssl
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, ClassVar, Final

import httpx

from app import netcheck
from app.db.repositories.activity_event import ActivityEvent, ActivityEventRepository
from app.db.repositories.notification_channel import (
    NotificationChannel,
    NotificationChannelRepository,
)
from app.db.repositories.notification_outbox import NotificationOutboxRepository, OutboxRow
from app.db.repositories.scheduled_job import OverrunPolicy, ScheduleKind
from app.db.repositories.setting import SettingRepository
from app.logging import get_logger
from app.notifications import catalogue
from app.notifications.catalogue import DELIVERY_FAILED_ACTION, EventType, event_type
from app.notifications.content import (
    MAX_EVENTS_PER_MESSAGE,
    NotificationEvent,
    UnsentNote,
)
from app.notifications.delivery import (
    MAX_DELIVERIES,
    DeliveryError,
    HttpDeliverer,
    HttpTarget,
    message_for,
)
from app.notifications.poker import NotificationPoker
from app.notifications.smtp import SmtpTarget
from app.scheduler.model import RunResult
from app.services.activity import (
    SubsystemActor,
    completed,
    linked_environment,
)
from app.services.activity_csv import export_rows
from app.services.notification_events import earlier_events, notification_event, target_names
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
RETRY_DELAYS: Final = (timedelta(seconds=120), timedelta(seconds=480))
MAX_EVENT_TYPES_TEXT: Final = 512
TARGET_TYPE: Final = "notification_channel"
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


@dataclass(frozen=True, slots=True)
class _Backoff:
    until: datetime
    updated_at: str


@dataclass(slots=True)
class _Tally:
    delivered: int = 0
    retried: int = 0
    failed: int = 0


@dataclass(slots=True)
class _Pass:
    """One run's shared state; `database` serialises the use of the run's session."""

    gate: asyncio.Semaphore
    database: asyncio.Lock = field(default_factory=asyncio.Lock)
    sent: Counter[int] = field(default_factory=Counter)
    ended: set[int] = field(default_factory=set)
    spaced: set[int] = field(default_factory=set)
    error: BaseException | None = None

    def look_again(self) -> None:
        """Take back the channels that only wait for their next message of capped events."""
        self.ended -= self.spaced
        self.spaced.clear()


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
        self._backoff: dict[int, _Backoff] = {}

    async def run(self, context: RunContext) -> RunResult:
        """Deliver what is due, every channel at its own pace, and report the messages tried."""
        outbox = NotificationOutboxRepository(context.db, context.clock)
        tally = _Tally()
        pass_ = _Pass(asyncio.Semaphore(MAX_DELIVERIES))
        running: dict[int, asyncio.Task[bool]] = {}
        arrival: asyncio.Task[None] | None = None
        if self._poker is not None:
            self._poker.take()
        async with HttpDeliverer(transport=self._transport, clock=context.clock) as http:
            try:
                while True:
                    async with pass_.database:
                        due = await outbox.due_channel_ids(
                            limit=CHANNELS_PER_PASS, exclude={*pass_.ended, *running}
                        )
                    for channel_id in due:
                        running[channel_id] = asyncio.create_task(
                            self._send_one(context, http, channel_id, tally, pass_),
                            name=f"notification-channel-{channel_id}",
                        )
                    if not running:
                        if due:
                            continue
                        if self._poker is not None and self._poker.take():
                            pass_.look_again()
                            continue
                        break
                    if self._poker is not None and arrival is None:
                        arrival = asyncio.create_task(self._poker.arrival())
                    waiting: set[asyncio.Task[Any]] = {*running.values()}
                    if arrival is not None:
                        waiting.add(arrival)
                    await asyncio.wait(waiting, return_when=asyncio.FIRST_COMPLETED)
                    if arrival is not None and arrival.done():
                        arrival = None
                        if self._poker is not None:
                            self._poker.take()
                        pass_.look_again()
                    for channel_id, task in list(running.items()):
                        if task.done():
                            del running[channel_id]
                            if not self._goes_on(channel_id, task, pass_):
                                pass_.ended.add(channel_id)
            finally:
                left: list[asyncio.Task[Any]] = [*running.values()]
                if arrival is not None:
                    left.append(arrival)
                for task in left:
                    task.cancel()
                await asyncio.gather(*left, return_exceptions=True)
        if pass_.error is not None:
            raise pass_.error
        return RunResult(
            "success",
            attempted=tally.delivered + tally.retried + tally.failed,
            detail={
                "delivered": tally.delivered,
                "retried": tally.retried,
                "failed": tally.failed,
            },
        )

    @staticmethod
    def _goes_on(channel_id: int, task: asyncio.Task[bool], pass_: _Pass) -> bool:
        """Report whether a channel takes another message; an error ends it and fails the run."""
        error = task.exception()
        if error is None:
            return task.result()
        logger.error(
            "notification_channel_failed",
            extra={"channel_id": channel_id, "error": type(error).__name__},
            exc_info=error,
        )
        pass_.error = pass_.error or error
        return False

    async def _send_one(
        self,
        context: RunContext,
        http: HttpDeliverer,
        channel_id: int,
        tally: _Tally,
        pass_: _Pass,
    ) -> bool:
        """Send a channel's next message; False once it takes no more in this run."""
        now = context.clock()
        async with pass_.database:
            batch = await self._load_batch(
                context, channel_id, await self._link_base(context), now, pass_
            )
        if batch is None:
            return channel_id not in pass_.ended
        await self._deliver(batch, http, pass_.gate, now)
        async with pass_.database:
            await completed(self._settle(context, batch, tally))
        pass_.sent[channel_id] += 1
        return batch.code is None and pass_.sent[channel_id] < MAX_PASSES

    async def _link_base(self, context: RunContext) -> str | None:
        stored = await SettingRepository(context.db, context.clock).get(LINK_BASE_URL_KEY)
        return None if stored is None or not stored.value else stored.value

    async def _load_batch(
        self,
        context: RunContext,
        channel_id: int,
        link_base: str | None,
        now: datetime,
        pass_: _Pass,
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
        if self._backing_off(channel, now):
            pass_.ended.add(channel_id)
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
            pass_.ended.add(channel_id)
            pass_.spaced.add(channel_id)
            return None
        exported = await export_rows(db, [event for _, event, _ in wanted])
        named = {item.event.id: item for item in exported}
        targets = await target_names(db, clock, exported)
        earlier = await earlier_events(db, clock, [event for _, event, _ in wanted])
        unsent = tuple(
            UnsentNote(key, kind.label if (kind := event_type(key)) else key, count)
            for key, count in await outbox.unsent_counts(channel_id)
        )
        rows_wanted = [row for row, _, _ in wanted]
        return _Batch(
            channel=channel,
            rows=rows_wanted,
            events=[
                notification_event(
                    named[event.id],
                    kind,
                    link_base,
                    targets[event.id],
                    earlier=earlier.get(event.id),
                    include_output=channel.include_output,
                )
                for _, event, kind in wanted
            ],
            target=self._target_of(channel),
            unsent=unsent,
            capped_only=capped_only,
            carried=len(rows_wanted),
        )

    def _backing_off(self, channel: NotificationChannel, now: datetime) -> bool:
        """Report whether a failed channel still waits; a saved change ends the wait."""
        held = self._backoff.get(channel.id)
        return held is not None and held.updated_at == channel.updated_at and now < held.until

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
                logger.error(
                    "notification_delivery_error",
                    extra={"error": type(error).__name__},
                    exc_info=error,
                )
                batch.code = "protocol"

    async def _settle(self, context: RunContext, batch: _Batch, tally: _Tally) -> None:
        db, clock = context.db, context.clock
        outbox = NotificationOutboxRepository(db, clock)
        channels = NotificationChannelRepository(db, clock)
        channel = batch.channel
        tries = batch.rows[0].attempts
        if batch.code is None:
            self._backoff.pop(channel.id, None)
            async with db.transaction():
                await outbox.delete([row.id for row in batch.settled_rows])
                await outbox.clear_unsent(
                    channel.id, [(note.event_type, note.count) for note in batch.reported]
                )
                await channels.record_success(channel.id)
            tally.delivered += 1
            return
        ids = [row.id for row in batch.settled_rows]
        delay = RETRY_DELAYS[min(tries, len(RETRY_DELAYS) - 1)]
        self._backoff[channel.id] = _Backoff(clock() + delay, channel.updated_at)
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
