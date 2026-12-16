"""The notification sender: grouping, retries, per-channel recording and what is sent."""

# ruff: noqa: F811

import asyncio
import json
import ssl
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import timedelta
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from app.auth.errors import ValidationFailed
from app.config import Settings
from app.crypto.vault import Vault
from app.db.repositories.activity_event import Outcome
from app.db.repositories.automation_rule import AutomationRuleRepository
from app.db.repositories.clocked import format_timestamp
from app.db.repositories.scheduled_job import ScheduledJobRepository
from app.notifications import catalogue, formats
from app.notifications.catalogue import EventType
from app.notifications.delivery import message_for
from app.notifications.poker import NotificationPoker
from app.scheduler.model import RunResult
from app.services import notifications as notification_module
from app.services.activity import (
    SUBSYSTEMS,
    ActivityRecorder,
    AnonymousActor,
    SubsystemActor,
    UserActor,
)
from app.services.notifications import ChannelInput, NotificationService, SubscriptionInput
from app.subsystems import notification_sender as sender_module
from app.subsystems.notification_sender import NotificationSender
from tests.job_support import ADMIN
from tests.notification_fixtures import (  # noqa: F401
    StartReceiver,
    StartSink,
    certificates,
    receivers,
    sinks,
    trusting,
)
from tests.notification_support import SMTP_PASSWORD, SMTP_USER, HttpReceiver, maximal_event
from tests.scheduler.support import Rig, dispatch_of

HMAC = "hmac-key-sentinel"
HEADER = "header-value-sentinel"
DETAIL_NOTE = "detail-note-sentinel"
URL = "https://hooks.example.test/receive"
SLOW_URL = "https://slow.example.test/receive"
HOST = "hooks.example.test"
SLOW_HOST = "slow.example.test"
RECORDER = "container-state-recorder"
RESTARTED = "container_restarted_by_automation"
CHECK_OUTPUT = "check-output-sentinel"
REFRESHER = "environment-snapshot-refresher"
UNREACHABLE = "environment_unreachable"
FIRST_RETRY = timedelta(seconds=120)
SECOND_RETRY = timedelta(seconds=480)
SETTING = "DOCKMIN_PERMITTED_INTERNAL_NETWORKS"
MORE_THAN_ONE_MESSAGE = 25
FULL_MESSAGE = 20
LINK_BASE = "https://dock.example.test"
ABSENT_ENVIRONMENT = 4321
RESTARTER = "stack-restarter"
RULE_NAME = "nightly-prune"
DELETED_USER_ID = 9999
NAMELESS_DELETED_USER_ID = 9998
DELETED_NAME = "gone-user"
BURST = 25
BURST_TIMEOUT_SECONDS = 30
CAP = 20
HELD = BURST - CAP
TIGHT_CONTENT_LIMIT = 100
CAPPED_LABEL = "User or role changed"
MAXIMAL_EVENTS = 20
ENOUGH_PASSES = 20
SINGLE_PASS = 1
WEBHOOK_PATH = "/hook"
DISCORD_PATH = "/api/webhooks/1/token"

STARTING_EVENTS: list[tuple[str, str, Outcome, str | None]] = [
    ("automation_run_failed", "automation_run_failed", "failure", "stack-restarter"),
    ("automation_disabled", "scheduled_job_disabled", "success", "stack-restarter"),
    ("update_applied", "container_recreated", "success", "container-updater"),
    ("update_rolled_back", "container_update_rolled_back", "success", "container-updater"),
    ("webhook_deployed", "container_recreated", "success", "webhook-receiver"),
    ("webhook_rolled_back", "container_update_rolled_back", "success", "webhook-receiver"),
    (
        "restart_hold_placed",
        "container_restart_budget_exhausted",
        "success",
        "container-health-checker",
    ),
    ("restart_hold_released", "container_restart_budget_released", "success", None),
    ("backup_sync_failed", "backup_uploaded", "failure", "backup-syncer"),
    ("log_export_failed", "activity_log_exported", "failure", "activity-log-exporter"),
    ("environment_unreachable", "environment_unreachable", "success", REFRESHER),
    ("environment_reachable", "environment_reachable", "success", REFRESHER),
    (RESTARTED, "container_restarted", "success", "stack-restarter"),
    ("container_restart_failed", "container_restarted", "failure", "stack-restarter"),
    ("dockmin_updated", "instance_updated", "success", None),
    ("dockmin_update_rolled_back", "instance_update_rolled_back", "success", None),
]


class Receiver(httpx.AsyncBaseTransport):
    """A stand-in for the network: records what it is sent and answers with a chosen status."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.statuses: dict[str, int] = {}
        self.default_status = 204
        self.gates: dict[str, asyncio.Event] = {}
        self.in_flight: Counter[str] = Counter()
        self.most_in_flight: Counter[str] = Counter()
        self._answered = asyncio.Condition()

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        self.in_flight[host] += 1
        self.most_in_flight[host] = max(self.most_in_flight[host], self.in_flight[host])
        gate = self.gates.get(host)
        if gate is not None:
            await gate.wait()
        await request.aread()
        self.requests.append(request)
        self.in_flight[host] -= 1
        async with self._answered:
            self._answered.notify_all()
        status = self.statuses.get(request.url.host, self.default_status)
        return httpx.Response(status, stream=httpx.ByteStream(b""))

    async def answered(self, host: str, count: int) -> None:
        """Wait until the host has answered this many requests."""
        async with self._answered:
            await self._answered.wait_for(lambda: len(self.bodies(host)) >= count)

    def event_ids(self, host: str) -> list[int]:
        return [event["id"] for body in self.bodies(host) for event in body["events"]]

    def bodies(self, host: str | None = None) -> list[dict[str, Any]]:
        return [
            json.loads(request.content)
            for request in self.requests
            if host is None or request.url.host == host
        ]

    def sizes(self) -> list[int]:
        return [len(body["events"]) for body in self.bodies()]


@dataclass(slots=True)
class Bench:
    rig: Rig
    vault: Vault
    sender: NotificationSender
    job: int
    channel_id: int
    environment: int

    async def run(self) -> RunResult:
        return await dispatch_of(self.rig, self.sender, self.job)

    async def create_channel(self, name: str, form: ChannelInput, event_types: set[str]) -> int:
        async with self.rig.database.session() as db:
            service = NotificationService(
                db, self.vault, self.rig.clock, ActivityRecorder(db, self.rig.clock)
            )
            channel_id = await service.create(ADMIN, form)
            await service.set_subscriptions(
                ADMIN, channel_id, SubscriptionInput(frozenset(event_types), "all", frozenset())
            )
        return channel_id

    async def rename_channel(self, name: str) -> None:
        async with self.rig.database.session() as db:
            service = NotificationService(
                db, self.vault, self.rig.clock, ActivityRecorder(db, self.rig.clock)
            )
            view = await service.get(ADMIN, self.channel_id)
            await service.update(
                ADMIN,
                self.channel_id,
                webhook_form(name, header_value=HEADER),
                expected_updated_at=view.updated_at,
            )

    async def emit(
        self,
        count: int = 1,
        *,
        action: str = UNREACHABLE,
        environment_id: int | None = None,
        detail: dict[str, str] | None = None,
    ) -> None:
        async with self.rig.database.session() as db:
            recorder = ActivityRecorder(db, self.rig.clock)
            for number in range(count):
                await recorder.record_event(
                    SubsystemActor(REFRESHER, None),
                    action=action,
                    target_type="environment",
                    target_id=str(self.environment),
                    environment_id=self.environment if environment_id is None else environment_id,
                    result="success",
                    detail={"name": f"prod-{number}"} | (detail or {}),
                )

    async def actor_for(self, subsystem: str | None) -> SubsystemActor | UserActor:
        if subsystem is None:
            return UserActor(1)
        if not SUBSYSTEMS[subsystem]:
            return SubsystemActor(subsystem, None)
        found = self.rig.sql("SELECT id FROM automation_rule WHERE subsystem = ?", (subsystem,))
        rule = found[0]["id"] if found else await self.rig.rule(subsystem, subsystem=subsystem)
        return SubsystemActor(subsystem, rule)

    async def emit_every_starting_event(self) -> None:
        for _, action, result, subsystem in STARTING_EVENTS:
            actor = await self.actor_for(subsystem)
            async with self.rig.database.session() as db:
                await ActivityRecorder(db, self.rig.clock).record_event(
                    actor,
                    action=action,
                    target_type="thing",
                    target_id="1",
                    result=result,
                )

    async def wait_until_only_queued(self, channel_id: int) -> None:
        while [row["channel_id"] for row in self.outbox()] != [channel_id]:  # noqa: ASYNC110
            await asyncio.sleep(0)

    def outbox(self) -> list[Any]:
        return self.rig.sql(
            "SELECT id, channel_id, attempts, next_attempt_at FROM notification_outbox ORDER BY id"
        )

    def channel(self, channel_id: int | None = None) -> Any:
        return self.rig.sql(
            "SELECT last_success_at, last_error, last_error_at FROM notification_channel "
            "WHERE id = ?",
            (self.channel_id if channel_id is None else channel_id,),
        )[0]

    def failures(self) -> list[Any]:
        return self.rig.events("notification_delivery_failed")

    def due_after(self, delay: timedelta) -> str:
        return format_timestamp(self.rig.clock() + delay)


def webhook_form(name: str = "chat", url: str = URL, **secrets: str) -> ChannelInput:
    return ChannelInput(
        name=name,
        kind="webhook",
        values={"url": url, "header_name": "X-Token" if "header_value" in secrets else ""},
        secrets={key: SecretStr(value) for key, value in secrets.items()},
    )


async def build(
    rig: Rig,
    settings: Settings,
    vault: Vault,
    transport: httpx.AsyncBaseTransport | None,
    *,
    form: ChannelInput | None = None,
    event_types: set[str] | None = None,
    ssl_context: ssl.SSLContext | None = None,
    poker: NotificationPoker | None = None,
) -> Bench:
    deps, _ = rig.deps(settings)
    deps.engine.vault = vault
    rig.user("ops")
    environment = rig.environment("prod")
    job = await rig.job(subsystem="notification-sender", rule_id=None, threshold=None)
    bench = Bench(
        rig=rig,
        vault=vault,
        sender=NotificationSender(deps, poker=poker, transport=transport, ssl_context=ssl_context),
        job=job,
        channel_id=0,
        environment=environment,
    )
    bench.channel_id = await bench.create_channel(
        "chat",
        form or webhook_form(hmac_key=HMAC, header_value=HEADER),
        {UNREACHABLE} if event_types is None else event_types,
    )
    return bench


async def test_a_due_event_is_sent_as_one_message_with_only_the_fixed_fields_and_leaves_the_queue(
    rig: Rig, settings: Settings, vault: Vault
) -> None:
    receiver = Receiver()
    bench = await build(rig, settings, vault, receiver)
    await bench.emit(detail={"note": DETAIL_NOTE})

    result = await bench.run()

    [request] = receiver.requests
    [body] = receiver.bodies()
    [sent] = body["events"]
    assert (result.outcome, result.attempted) == ("success", 1)
    assert dict(result.detail) == {"delivered": 1, "retried": 0, "failed": 0}
    assert request.headers["x-token"] == HEADER
    assert request.headers["x-dockmin-signature"].startswith("sha256=")
    assert sent["type"] == UNREACHABLE and sent["label"] == "Environment unreachable"
    assert sent["actor"] == {"type": "subsystem", "name": REFRESHER, "rule": None}
    assert sent["target"] == {"type": "environment", "name": "prod", "id": str(bench.environment)}
    assert sent["environment"] == {"id": bench.environment, "name": "prod"}
    assert sent["link"] is None and DETAIL_NOTE not in request.content.decode()
    assert bench.outbox() == [] and bench.channel()["last_success_at"] is not None


async def test_the_message_links_to_the_activity_event_when_a_base_address_is_set(
    rig: Rig, settings: Settings, vault: Vault
) -> None:
    receiver = Receiver()
    bench = await build(rig, settings, vault, receiver)
    rig.sql(
        "INSERT INTO setting (key, value_type, value, updated_at) "
        "VALUES ('notification_link_base_url', 'string', ?, 'x')",
        (LINK_BASE,),
    )
    await bench.emit()

    await bench.run()

    event_id = rig.sql("SELECT id FROM activity_event WHERE action = ?", (UNREACHABLE,))[0]["id"]
    assert receiver.bodies()[0]["events"][0]["link"] == f"{LINK_BASE}/activity/{event_id}"


async def test_an_event_by_a_user_and_one_by_a_rule_name_their_actor(
    rig: Rig, settings: Settings, vault: Vault
) -> None:
    receiver = Receiver()
    bench = await build(rig, settings, vault, receiver, event_types={"restart_hold_released"})
    rule = await rig.rule("nightly", subsystem="container-health-checker")
    async with rig.database.session() as db:
        recorder = ActivityRecorder(db, rig.clock)
        for actor in (
            SubsystemActor("container-health-checker", rule, None, "nightly"),
            UserActor(1),
        ):
            await recorder.record_event(
                actor,
                action="container_restart_budget_released",
                target_type="container",
                target_id="c1",
                environment_id=bench.environment,
                result="success",
                detail={"name": "web"},
            )

    await bench.run()

    by_actor = [event["actor"] for event in receiver.bodies()[0]["events"]]
    assert by_actor == [
        {"type": "subsystem", "name": "container-health-checker", "rule": "nightly"},
        {"type": "user", "name": "ops", "rule": None},
    ]


async def test_twenty_five_events_arrive_as_two_messages_oldest_first(
    rig: Rig, settings: Settings, vault: Vault
) -> None:
    receiver = Receiver()
    bench = await build(rig, settings, vault, receiver)
    await bench.emit(MORE_THAN_ONE_MESSAGE)

    result = await bench.run()

    ids = [event["id"] for body in receiver.bodies() for event in body["events"]]
    assert receiver.sizes() == [FULL_MESSAGE, MORE_THAN_ONE_MESSAGE - FULL_MESSAGE]
    assert ids == sorted(ids) and len(ids) == MORE_THAN_ONE_MESSAGE
    assert dict(result.detail)["delivered"] == 2 and bench.outbox() == []


async def test_a_run_with_nothing_due_sends_nothing(
    rig: Rig, settings: Settings, vault: Vault
) -> None:
    receiver = Receiver()
    bench = await build(rig, settings, vault, receiver)

    result = await bench.run()

    assert (result.outcome, result.attempted, receiver.requests) == ("success", 0, [])


async def test_a_failing_receiver_is_tried_three_times_on_the_schedule_then_a_row_is_written(
    rig: Rig, settings: Settings, vault: Vault
) -> None:
    receiver = Receiver()
    receiver.default_status = 503
    everything = {row.key for row in catalogue.CATALOGUE}
    bench = await build(rig, settings, vault, receiver, event_types=everything)
    await bench.emit()

    first = await bench.run()
    after_first = [(row["attempts"], row["next_attempt_at"]) for row in bench.outbox()]
    due_first = bench.due_after(FIRST_RETRY)
    early = await bench.run()
    rig.clock.jump(FIRST_RETRY.total_seconds())
    second = await bench.run()
    after_second = [(row["attempts"], row["next_attempt_at"]) for row in bench.outbox()]
    due_second = bench.due_after(SECOND_RETRY)
    rig.clock.jump(SECOND_RETRY.total_seconds() - 1)
    too_soon = await bench.run()
    rig.clock.jump(1)
    third = await bench.run()

    [failed] = bench.failures()
    detail = json.loads(failed["detail"])
    assert after_first == [(1, due_first)] and after_second == [(2, due_second)]
    assert [dict(r.detail) for r in (first, early, second, too_soon, third)] == [
        {"delivered": 0, "retried": 1, "failed": 0},
        {"delivered": 0, "retried": 0, "failed": 0},
        {"delivered": 0, "retried": 1, "failed": 0},
        {"delivered": 0, "retried": 0, "failed": 0},
        {"delivered": 0, "retried": 0, "failed": 1},
    ]
    assert len(receiver.requests) == 3 and bench.outbox() == []
    assert (failed["actor_type"], failed["actor_subsystem"], failed["result"]) == (
        "subsystem",
        "notification-sender",
        "failure",
    )
    assert (failed["target_type"], failed["target_id"]) == ("notification_channel", "1")
    assert failed["rule_id"] is None
    assert detail["reason"] == "status_503" and detail["message"] == message_for("status_503")
    assert (detail["name"], detail["kind"], detail["events"]) == ("chat", "webhook", 1)
    assert detail["event_types"] == UNREACHABLE
    channel = bench.channel()
    assert channel["last_error"] == message_for("status_503") and channel["last_error_at"]


async def test_the_failure_row_is_not_itself_notified_even_to_a_channel_subscribed_to_everything(
    rig: Rig, settings: Settings, vault: Vault
) -> None:
    receiver = Receiver()
    receiver.default_status = 500
    bench = await build(
        rig, settings, vault, receiver, event_types={row.key for row in catalogue.CATALOGUE}
    )
    await bench.emit()
    await bench.run()
    rig.clock.jump(FIRST_RETRY.total_seconds())
    await bench.run()
    rig.clock.jump(SECOND_RETRY.total_seconds())

    await bench.run()

    assert len(bench.failures()) == 1
    assert bench.outbox() == [] and len(receiver.requests) == 3


async def test_rows_with_the_same_number_of_tries_go_together_and_the_others_wait_for_the_next_run(
    rig: Rig, settings: Settings, vault: Vault
) -> None:
    receiver = Receiver()
    receiver.default_status = 503
    bench = await build(rig, settings, vault, receiver)
    await bench.emit(3)
    rig.sql("UPDATE notification_outbox SET attempts = 1 WHERE id = 3")

    await bench.run()

    rows = {row["id"]: (row["attempts"], row["next_attempt_at"]) for row in bench.outbox()}
    assert receiver.sizes() == [2]
    assert rows[1] == rows[2] == (1, bench.due_after(FIRST_RETRY))
    assert rows[3][0] == 1
    assert rows[3][1] <= format_timestamp(rig.clock())


async def test_each_channels_result_is_recorded_on_its_own(
    rig: Rig, settings: Settings, vault: Vault
) -> None:
    receiver = Receiver()
    receiver.statuses = {"slow.example.test": 502}
    bench = await build(rig, settings, vault, receiver)
    other = await bench.create_channel("slow", webhook_form("slow", SLOW_URL), {UNREACHABLE})
    await bench.emit()

    result = await bench.run()

    assert dict(result.detail) == {"delivered": 1, "retried": 1, "failed": 0}
    assert [(row["channel_id"], row["attempts"]) for row in bench.outbox()] == [(other, 1)]
    assert bench.channel()["last_success_at"] is not None
    assert bench.channel(other)["last_success_at"] is None


async def test_a_stalled_channel_holds_back_neither_a_healthy_one_nor_its_new_events(
    rig: Rig, settings: Settings, vault: Vault
) -> None:
    receiver, poker = Receiver(), NotificationPoker()
    receiver.gates[SLOW_HOST] = asyncio.Event()
    bench = await build(rig, settings, vault, receiver, poker=poker)
    await bench.create_channel("slow", webhook_form("slow", SLOW_URL), {UNREACHABLE})
    await bench.emit()
    run = asyncio.ensure_future(bench.run())
    await receiver.answered(HOST, 1)

    await bench.emit()
    poker.poke()
    await receiver.answered(HOST, 2)
    stalled = receiver.event_ids(SLOW_HOST)
    receiver.gates[SLOW_HOST].set()
    result = await run

    assert stalled == []
    assert len(receiver.event_ids(HOST)) == 2
    assert receiver.event_ids(HOST) == sorted(receiver.event_ids(HOST))
    assert receiver.event_ids(SLOW_HOST) == receiver.event_ids(HOST)
    assert dict(receiver.most_in_flight) == {HOST: 1, SLOW_HOST: 1}
    assert dict(result.detail)["failed"] == 0 and bench.outbox() == []


async def test_a_failed_channel_is_left_alone_until_its_backoff_ends_even_when_events_arrive(
    rig: Rig, settings: Settings, vault: Vault
) -> None:
    receiver = Receiver()
    receiver.default_status = 503
    bench = await build(rig, settings, vault, receiver)
    await bench.emit()
    await bench.run()
    receiver.default_status = 204
    rig.clock.jump(FIRST_RETRY.total_seconds() - 1)
    await bench.emit()

    await bench.run()
    tried_early = len(receiver.requests)
    waiting = [row["attempts"] for row in bench.outbox()]
    rig.clock.jump(1)
    await bench.run()

    first, *delivered = receiver.event_ids(HOST)
    assert (tried_early, waiting) == (1, [1, 0])
    assert delivered == sorted(delivered) and delivered[0] == first and len(delivered) == 2
    assert bench.outbox() == []


async def test_a_saved_change_to_a_failed_channel_ends_its_backoff(
    rig: Rig, settings: Settings, vault: Vault
) -> None:
    receiver = Receiver()
    receiver.default_status = 503
    bench = await build(rig, settings, vault, receiver)
    await bench.emit()
    await bench.run()
    receiver.default_status = 204
    rig.clock.jump(1)
    await bench.rename_channel("renamed")
    await bench.emit()

    await bench.run()

    assert [body["channel"] for body in receiver.bodies()] == ["chat", "renamed", "renamed"]
    failed, *delivered = receiver.event_ids(HOST)
    assert delivered[0] == failed and delivered == sorted(delivered)


async def test_a_restart_names_its_cause_and_only_a_channel_with_the_switch_on_gets_the_output(
    rig: Rig, settings: Settings, vault: Vault
) -> None:
    receiver = Receiver()
    bench = await build(rig, settings, vault, receiver, event_types={RESTARTED})
    included = replace(webhook_form("slow", SLOW_URL), include_output=True)
    await bench.create_channel("slow", included, {RESTARTED})
    restarter = await bench.actor_for("container-health-checker")
    async with rig.database.session() as db:
        recorder = ActivityRecorder(db, rig.clock)
        await recorder.record_event(
            SubsystemActor(RECORDER, None),
            action="container_unhealthy",
            target_type="container",
            result="success",
            detail={"name": "web"},
        )
        [cause] = rig.events("container_unhealthy")
        await recorder.record_event(
            restarter,
            action="container_restarted",
            target_type="container",
            result="success",
            detail={"name": "web", "health_output": CHECK_OUTPUT, "cause_event_id": cause["id"]},
        )

    await bench.run()

    [without], [with_output] = receiver.bodies(HOST), receiver.bodies(SLOW_HOST)
    assert [event["earlier_event_id"] for event in without["events"]] == [cause["id"]]
    assert CHECK_OUTPUT not in json.dumps(without)
    assert [event["output"] for event in with_output["events"]] == [CHECK_OUTPUT]


async def test_a_cancelled_run_keeps_what_it_recorded_and_the_next_never_resends_it(
    rig: Rig, settings: Settings, vault: Vault
) -> None:
    receiver = Receiver()
    receiver.gates["slow.example.test"] = asyncio.Event()
    bench = await build(rig, settings, vault, receiver)
    slow = await bench.create_channel("slow", webhook_form("slow", SLOW_URL), {UNREACHABLE})
    await bench.emit()
    run = asyncio.ensure_future(bench.run())
    await bench.wait_until_only_queued(slow)

    run.cancel()
    await asyncio.gather(run, return_exceptions=True)
    survivors = [(row["channel_id"], row["attempts"]) for row in bench.outbox()]
    receiver.gates["slow.example.test"].set()
    await bench.run()

    assert survivors == [(slow, 0)]
    assert len(receiver.bodies("hooks.example.test")) == 1
    assert len(receiver.bodies("slow.example.test")) == 1
    assert bench.outbox() == []


@pytest.mark.parametrize(
    "change",
    [
        pytest.param("DELETE FROM notification_subscription", id="unsubscribed"),
        pytest.param("UPDATE notification_channel SET is_enabled = 0", id="disabled"),
        pytest.param(
            "UPDATE notification_channel SET environment_scope = 'listed'", id="scope-narrowed"
        ),
    ],
)
async def test_a_queued_row_the_channel_no_longer_wants_is_dropped_unsent(
    rig: Rig, settings: Settings, vault: Vault, change: str
) -> None:
    receiver = Receiver()
    bench = await build(rig, settings, vault, receiver)
    await bench.emit()
    rig.sql(change)

    result = await bench.run()

    assert receiver.requests == [] and bench.outbox() == []
    assert dict(result.detail) == {"delivered": 0, "retried": 0, "failed": 0}


async def test_a_row_of_a_type_no_longer_in_the_catalogue_is_dropped_unsent(
    rig: Rig, settings: Settings, vault: Vault, monkeypatch: pytest.MonkeyPatch
) -> None:
    receiver = Receiver()
    bench = await build(rig, settings, vault, receiver)
    await bench.emit()
    monkeypatch.setattr(catalogue, "CATALOGUE", ())

    await bench.run()

    assert receiver.requests == [] and bench.outbox() == []


async def test_an_event_whose_environment_was_deleted_is_scoped_by_the_one_in_its_detail(
    rig: Rig, settings: Settings, vault: Vault
) -> None:
    receiver = Receiver()
    bench = await build(rig, settings, vault, receiver)
    async with rig.database.session() as db:
        await ActivityRecorder(db, rig.clock).record_failure(
            SubsystemActor(REFRESHER, None),
            action=UNREACHABLE,
            target_type="environment",
            target_id=str(ABSENT_ENVIRONMENT),
            environment_id=ABSENT_ENVIRONMENT,
            reason="host_down",
        )
    rig.sql("UPDATE notification_channel SET environment_scope = 'listed'")
    rig.sql(
        "INSERT INTO notification_channel_environment (channel_id, environment_id) VALUES (1, ?)",
        (bench.environment,),
    )

    await bench.run()

    assert receiver.requests == [] and bench.outbox() == []


async def test_a_listed_channel_still_receives_an_event_naming_no_environment(
    rig: Rig, settings: Settings, vault: Vault
) -> None:
    receiver = Receiver()
    bench = await build(rig, settings, vault, receiver, event_types={"backup_sync_failed"})
    rig.sql("UPDATE notification_channel SET environment_scope = 'listed'")
    async with rig.database.session() as db:
        await ActivityRecorder(db, rig.clock).record_event(
            SubsystemActor("backup-syncer", await rig.rule("sync", subsystem="backup-syncer")),
            action="backup_uploaded",
            target_type="backup",
            target_id="b1",
            result="failure",
        )

    await bench.run()

    [event] = receiver.bodies()[0]["events"]
    assert event["environment"] is None and event["result"] == "failure"


async def test_secrets_the_key_cannot_open_are_an_invalid_target_that_is_retried_not_sent(
    rig: Rig, settings: Settings, vault: Vault
) -> None:
    receiver = Receiver()
    bench = await build(rig, settings, vault, receiver)
    rig.sql("UPDATE notification_channel SET secrets_ciphertext = 'v1:garbage'")
    await bench.emit()

    result = await bench.run()

    assert receiver.requests == []
    assert [row["attempts"] for row in bench.outbox()] == [1]
    assert dict(result.detail)["retried"] == 1


async def test_every_starting_event_type_reaches_the_receiver_with_its_label(
    rig: Rig, settings: Settings, vault: Vault
) -> None:
    receiver = Receiver()
    keys = {key for key, *_ in STARTING_EVENTS}
    bench = await build(rig, settings, vault, receiver, event_types=keys)
    await bench.emit_every_starting_event()

    await bench.run()

    [body] = receiver.bodies()
    assert [(event["type"], event["label"]) for event in body["events"]] == [
        (key, catalogue.event_type(key).label)  # type: ignore[union-attr]
        for key, *_ in STARTING_EVENTS
    ]


async def test_a_failed_rollback_reaches_a_subscriber_under_a_title_that_says_it_failed(
    rig: Rig, settings: Settings, vault: Vault
) -> None:
    receiver = Receiver()
    bench = await build(rig, settings, vault, receiver, event_types={"update_rolled_back"})
    actor = await bench.actor_for("container-updater")
    async with rig.database.session() as db:
        await ActivityRecorder(db, rig.clock).record_failure(
            actor,
            action="container_update_rolled_back",
            target_type="container",
            target_id="1",
            reason="rollback_failed",
            detail={"name": "web"},
        )

    await bench.run()

    [body] = receiver.bodies()
    [event] = body["events"]
    assert (event["type"], event["label"], event["result"]) == (
        "update_rolled_back",
        "Update rollback failed",
        "failure",
    )


async def test_a_catalogue_row_added_later_is_subscribable_queued_and_sent_without_another_change(
    rig: Rig, settings: Settings, vault: Vault, monkeypatch: pytest.MonkeyPatch
) -> None:
    added = EventType("disk_nearly_full", "Disk nearly full", frozenset({"disk_check"}), "failure")
    extended = (*catalogue.CATALOGUE, added)
    monkeypatch.setattr(catalogue, "CATALOGUE", extended)
    monkeypatch.setattr(notification_module, "CATALOGUE", extended)
    receiver = Receiver()
    bench = await build(rig, settings, vault, receiver, event_types={"disk_nearly_full"})
    async with rig.database.session() as db:
        await ActivityRecorder(db, rig.clock).record_event(
            UserActor(1),
            action="disk_check",
            target_type="host",
            target_id="h1",
            result="failure",
        )

    await bench.run()

    [event] = receiver.bodies()[0]["events"]
    assert (event["type"], event["label"]) == ("disk_nearly_full", "Disk nearly full")


async def test_subscribing_to_an_unknown_type_is_refused_until_the_catalogue_lists_it(
    rig: Rig, settings: Settings, vault: Vault
) -> None:
    bench = await build(rig, settings, vault, Receiver())

    with pytest.raises(ValidationFailed):
        async with rig.database.session() as db:
            service = NotificationService(db, vault, rig.clock, ActivityRecorder(db, rig.clock))
            await service.set_subscriptions(
                ADMIN,
                bench.channel_id,
                SubscriptionInput(frozenset({"disk_nearly_full"}), "all", frozenset()),
            )


async def test_an_internal_receiver_without_a_permit_fails_naming_the_setting_on_the_channel(
    rig: Rig,
    settings: Settings,
    vault: Vault,
    receivers: StartReceiver,
    address_policy: Callable[..., None],
) -> None:
    receiver = await receivers()
    bench = await build(
        rig, settings, vault, None, form=webhook_form(url=receiver.url("/hook"), hmac_key=HMAC)
    )
    await bench.emit()
    address_policy()

    await bench.run()
    rig.clock.jump(FIRST_RETRY.total_seconds())
    await bench.run()
    rig.clock.jump(SECOND_RETRY.total_seconds())
    await bench.run()

    [failed] = bench.failures()
    assert json.loads(failed["detail"])["reason"] == "address_refused"
    assert SETTING in bench.channel()["last_error"]
    assert receiver.requests == []


async def test_an_internal_receiver_the_permit_covers_is_delivered_to_over_the_real_transport(
    rig: Rig,
    settings: Settings,
    vault: Vault,
    receivers: StartReceiver,
    address_policy: Callable[..., None],
) -> None:
    receiver = await receivers()
    bench = await build(
        rig, settings, vault, None, form=webhook_form(url=receiver.url("/hook"), hmac_key=HMAC)
    )
    await bench.emit()
    address_policy("127.0.0.0/8")

    await bench.run()

    [received] = receiver.requests
    assert received.json()["events"][0]["type"] == UNREACHABLE
    assert bench.outbox() == [] and bench.failures() == []


async def test_events_for_an_email_channel_arrive_as_one_message_over_starttls(
    rig: Rig, settings: Settings, vault: Vault, sinks: StartSink, trusting: ssl.SSLContext
) -> None:
    sink = await sinks("starttls")
    form = ChannelInput(
        name="mail",
        kind="email",
        values={
            "host": "127.0.0.1",
            "port": str(sink.port),
            "security": "starttls",
            "sender": "dockmin@example.test",
            "recipients": "ops@example.test",
            "username": SMTP_USER,
        },
        secrets={"password": SecretStr(SMTP_PASSWORD)},
    )
    bench = await build(rig, settings, vault, None, form=form, ssl_context=trusting)
    await bench.emit(2)

    await bench.run()

    [mail] = sink.messages
    assert mail.parsed()["Subject"] == "dockmin: 2 events"
    assert (mail.encrypted, mail.authenticated_as) == (True, SMTP_USER)
    assert bench.outbox() == []


def discord_form(receiver: HttpReceiver) -> ChannelInput:
    return ChannelInput(
        name="chat",
        kind="discord",
        values={},
        secrets={"webhook_url": SecretStr(receiver.url(DISCORD_PATH))},
    )


def event_ids_sent(receiver: HttpReceiver) -> list[int]:
    return [
        int(item["value"])
        for request in receiver.requests
        for embed in request.json()["embeds"]
        for item in embed["fields"]
        if item["name"] == "Event"
    ]


async def user_changes(rig: Rig, count: int) -> None:
    async with rig.database.session() as db:
        recorder = ActivityRecorder(db, rig.clock)
        async with asyncio.timeout(BURST_TIMEOUT_SECONDS):
            for _ in range(count):
                await recorder.record_event(
                    UserActor(1),
                    action="user_updated",
                    target_type="user",
                    target_id="1",
                    result="success",
                )


def webhook_notes(body: dict[str, Any]) -> list[Any]:
    return list(body["not_sent"])


def discord_notes(body: dict[str, Any]) -> list[Any]:
    return list(body["content"].splitlines()[1:])


def _names_detail(action: str, target_id: str | None) -> dict[str, str] | None:
    if action == "login":
        return {"reason": "locked_out"}
    if target_id == str(DELETED_USER_ID):
        return {"name": DELETED_NAME}
    return None


async def test_a_target_is_named_by_its_rule_user_or_environment_and_looked_up_once_per_kind(
    rig: Rig, settings: Settings, vault: Vault, monkeypatch: pytest.MonkeyPatch
) -> None:
    receiver = Receiver()
    kinds = {"automation_run_failed", "user_changed", "sign_in_refused", UNREACHABLE}
    bench = await build(rig, settings, vault, receiver, event_types=kinds)
    alice = rig.user("alice")
    rule = await rig.rule(RULE_NAME, subsystem=RESTARTER)
    rule_job = await rig.job(subsystem=RESTARTER, rule_id=rule)
    plain_job = await rig.job(subsystem=REFRESHER, rule_id=None)
    rule_actor = SubsystemActor(RESTARTER, rule)
    plain_actor = SubsystemActor(REFRESHER, None)
    lookups = {"rules": 0, "jobs": 0}
    names, subsystems = AutomationRuleRepository.names, ScheduledJobRepository.subsystems

    async def counted_names(self: AutomationRuleRepository, ids: Any) -> dict[int, str]:
        lookups["rules"] += 1
        return await names(self, ids)

    async def counted_subsystems(self: ScheduledJobRepository, ids: Any) -> dict[int, str]:
        lookups["jobs"] += 1
        return await subsystems(self, ids)

    monkeypatch.setattr(AutomationRuleRepository, "names", counted_names)
    monkeypatch.setattr(ScheduledJobRepository, "subsystems", counted_subsystems)
    events: list[tuple[SubsystemActor | UserActor | AnonymousActor, str, Outcome, str, str | None]]
    events = [
        (rule_actor, "automation_run_failed", "failure", "scheduled_job", str(rule_job)),
        (rule_actor, "automation_run_failed", "failure", "scheduled_job", str(rule_job)),
        (plain_actor, "automation_run_failed", "failure", "scheduled_job", str(plain_job)),
        (UserActor(1), "user_updated", "success", "user", str(alice)),
        (UserActor(1), "user_deleted", "success", "user", str(DELETED_USER_ID)),
        (UserActor(1), "user_deleted", "success", "user", str(NAMELESS_DELETED_USER_ID)),
        (AnonymousActor(), "login", "failure", "user", None),
        (plain_actor, UNREACHABLE, "success", "environment", str(bench.environment)),
    ]
    async with rig.database.session() as db:
        recorder = ActivityRecorder(db, rig.clock)
        for actor, action, result, target_type, target_id in events:
            await recorder.record_event(
                actor,
                action=action,
                target_type=target_type,
                target_id=target_id,
                result=result,
                detail=_names_detail(action, target_id),
            )

    await bench.run()

    uncapped, capped = receiver.bodies()
    assert [event["target"]["name"] for event in uncapped["events"]] == [
        RULE_NAME,
        RULE_NAME,
        REFRESHER,
        "prod",
    ]
    assert [event["target"]["name"] for event in capped["events"]] == [
        "alice",
        DELETED_NAME,
        "deleted user",
        "no such account",
    ]
    assert lookups == {"rules": 2, "jobs": 2}


async def test_twenty_maximal_events_to_discord_send_what_fits_and_the_rest_on_later_passes(
    rig: Rig,
    settings: Settings,
    vault: Vault,
    receivers: StartReceiver,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    receiver = await receivers()
    monkeypatch.setattr(
        sender_module,
        "notification_event",
        lambda row, *_, **__: maximal_event(id=row.event.id),
    )
    monkeypatch.setattr(sender_module, "MAX_PASSES", SINGLE_PASS)
    bench = await build(rig, settings, vault, None, form=discord_form(receiver))
    await bench.emit(MAXIMAL_EVENTS)
    queued = sorted(row["event_id"] for row in rig.sql("SELECT event_id FROM notification_outbox"))

    await bench.run()
    fitted = len(receiver.requests[0].json()["embeds"])
    left = bench.outbox()
    monkeypatch.setattr(sender_module, "MAX_PASSES", ENOUGH_PASSES)
    await bench.run()

    assert 0 < fitted < MAXIMAL_EVENTS
    assert [row["attempts"] for row in left] == [0] * (MAXIMAL_EVENTS - fitted)
    assert sorted(event_ids_sent(receiver)) == queued
    assert bench.outbox() == [] and bench.failures() == []


async def test_a_retryable_failure_defers_only_the_events_the_message_carried(
    rig: Rig,
    settings: Settings,
    vault: Vault,
    receivers: StartReceiver,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    receiver = await receivers(status=503)
    monkeypatch.setattr(
        sender_module,
        "notification_event",
        lambda row, *_, **__: maximal_event(id=row.event.id),
    )
    monkeypatch.setattr(sender_module, "MAX_PASSES", SINGLE_PASS)
    bench = await build(rig, settings, vault, None, form=discord_form(receiver))
    await bench.emit(MAXIMAL_EVENTS)

    result = await bench.run()

    carried = len(receiver.requests[0].json()["embeds"])
    rows = bench.outbox()
    assert 0 < carried < MAXIMAL_EVENTS
    assert dict(result.detail) == {"delivered": 0, "retried": 1, "failed": 0}
    assert [row["attempts"] for row in rows] == [1] * carried + [0] * (MAXIMAL_EVENTS - carried)
    assert {row["next_attempt_at"] for row in rows[:carried]} == {bench.due_after(FIRST_RETRY)}
    assert bench.failures() == []


async def test_a_burst_of_a_capped_type_is_held_at_twenty_and_the_next_message_states_the_rest(
    rig: Rig, settings: Settings, vault: Vault, receivers: StartReceiver
) -> None:
    hook, chat = await receivers(status=503), await receivers(status=503)
    bench = await build(
        rig,
        settings,
        vault,
        None,
        form=webhook_form(name="hook", url=hook.url(WEBHOOK_PATH), hmac_key=HMAC),
        event_types={"user_changed"},
    )
    discord = await bench.create_channel("discord", discord_form(chat), {"user_changed"})
    await user_changes(rig, BURST)
    held = "SELECT channel_id, event_type, count FROM notification_unsent_count ORDER BY channel_id"
    queued = len(bench.outbox())

    await bench.run()
    kept = [tuple(row) for row in rig.sql(held)]
    hook.status = chat.status = 204
    rig.clock.jump(FIRST_RETRY.total_seconds())
    before = len(hook.requests), len(chat.requests)
    await bench.run()
    rig.clock.jump(sender_module.INTERVAL_SECONDS)
    await bench.run()
    await user_changes(rig, 1)
    rig.clock.jump(sender_module.INTERVAL_SECONDS)
    await bench.run()

    webhook_note = [{"type": "user_changed", "label": CAPPED_LABEL, "count": HELD}]
    discord_note = [f"{HELD} more {CAPPED_LABEL} events not sent"]
    assert queued == 2 * CAP
    assert kept == [
        (bench.channel_id, "user_changed", HELD),
        (discord, "user_changed", HELD),
    ]
    assert webhook_notes(hook.requests[0].json()) == webhook_note
    assert webhook_notes(hook.requests[before[0]].json()) == webhook_note
    assert webhook_notes(hook.requests[-1].json()) == []
    assert discord_notes(chat.requests[0].json()) == discord_note
    assert discord_notes(chat.requests[before[1]].json()) == discord_note
    assert discord_notes(chat.requests[-1].json()) == []
    assert rig.sql(held) == [] and bench.outbox() == []
    assert {request.target for request in hook.requests} == {WEBHOOK_PATH}
    assert {request.target for request in chat.requests} == {DISCORD_PATH}


async def test_uncapped_rows_go_first_and_never_share_a_message_with_capped_ones(
    rig: Rig, settings: Settings, vault: Vault
) -> None:
    receiver = Receiver()
    bench = await build(rig, settings, vault, receiver, event_types={UNREACHABLE, "user_changed"})
    await user_changes(rig, 2)
    await bench.emit(2)

    await bench.run()

    sent = [[event["type"] for event in body["events"]] for body in receiver.bodies()]
    assert sent == [[UNREACHABLE] * 2, ["user_changed"] * 2]
    assert bench.outbox() == []


async def test_a_capped_only_channel_gets_at_most_one_message_per_interval(
    rig: Rig, settings: Settings, vault: Vault
) -> None:
    receiver = Receiver()
    bench = await build(rig, settings, vault, receiver, event_types={"user_changed"})
    await user_changes(rig, 3)
    await bench.run()
    await user_changes(rig, 2)

    await bench.run()
    held_back = (receiver.sizes(), len(bench.outbox()))
    rig.clock.jump(sender_module.INTERVAL_SECONDS)
    await bench.run()

    assert held_back == ([3], 2)
    assert receiver.sizes() == [3, 2]
    assert bench.outbox() == []


async def test_a_fault_in_one_channel_leaves_the_others_to_finish_and_fails_the_run(
    rig: Rig, settings: Settings, vault: Vault, monkeypatch: pytest.MonkeyPatch
) -> None:
    receiver = Receiver()
    bench = await build(rig, settings, vault, receiver)
    other = await bench.create_channel("slow", webhook_form("slow", SLOW_URL), {UNREACHABLE})
    settle = NotificationSender._settle

    async def faulty(self: Any, context: Any, batch: Any, tally: Any) -> None:
        if batch.channel.id != other:
            raise RuntimeError("the write failed")
        await settle(self, context, batch, tally)

    monkeypatch.setattr(NotificationSender, "_settle", faulty)
    receiver.gates[SLOW_HOST] = asyncio.Event()
    await bench.emit()
    run = asyncio.ensure_future(bench.run())
    await receiver.answered(HOST, 1)
    receiver.gates[SLOW_HOST].set()

    with pytest.raises(RuntimeError, match="the write failed"):
        await run

    assert len(receiver.event_ids(SLOW_HOST)) == 1
    assert other not in {row["channel_id"] for row in bench.outbox()}


async def test_an_uncapped_event_reaches_a_channel_waiting_out_its_capped_interval(
    rig: Rig, settings: Settings, vault: Vault
) -> None:
    receiver, poker = Receiver(), NotificationPoker()
    receiver.gates[SLOW_HOST] = asyncio.Event()
    types = {"user_changed", UNREACHABLE}
    bench = await build(rig, settings, vault, receiver, event_types=types, poker=poker)
    await user_changes(rig, 1)
    await bench.run()
    await bench.create_channel("slow", webhook_form("slow", SLOW_URL), {"user_changed"})
    await user_changes(rig, 1)
    run = asyncio.ensure_future(bench.run())
    await asyncio.sleep(0)

    await bench.emit()
    poker.poke()
    await receiver.answered(HOST, 2)
    receiver.gates[SLOW_HOST].set()
    await run

    assert receiver.bodies(HOST)[1]["events"][0]["type"] == UNREACHABLE


async def test_a_failed_channel_is_not_tried_again_in_the_same_run(
    rig: Rig, settings: Settings, vault: Vault
) -> None:
    receiver = Receiver()
    receiver.default_status = 503
    bench = await build(rig, settings, vault, receiver)
    await bench.emit(MORE_THAN_ONE_MESSAGE)

    async with asyncio.timeout(BURST_TIMEOUT_SECONDS):
        await bench.run()

    attempts = [row["attempts"] for row in bench.outbox()]
    assert len(receiver.requests) == 1
    assert attempts == [1] * FULL_MESSAGE + [0] * (MORE_THAN_ONE_MESSAGE - FULL_MESSAGE)


async def test_only_the_notes_the_message_showed_are_cleared(
    rig: Rig,
    settings: Settings,
    vault: Vault,
    receivers: StartReceiver,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    receiver = await receivers()
    bench = await build(
        rig, settings, vault, None, form=discord_form(receiver), event_types={UNREACHABLE}
    )
    for key, count in [("backup_sync_failed", 2), ("update_applied", 3)]:
        rig.sql(
            "INSERT INTO notification_unsent_count (channel_id, event_type, count) "
            "VALUES (?, ?, ?)",
            (bench.channel_id, key, count),
        )
    monkeypatch.setattr(formats, "DISCORD_CONTENT_LIMIT", TIGHT_CONTENT_LIMIT)
    await bench.emit()

    await bench.run()

    assert len(discord_notes(receiver.requests[0].json())) == 1
    assert [
        tuple(row) for row in rig.sql("SELECT event_type, count FROM notification_unsent_count")
    ] == [("update_applied", 3)]


async def test_an_anonymous_actor_and_an_operator_command_are_named_in_the_message(
    rig: Rig, settings: Settings, vault: Vault
) -> None:
    receiver = Receiver()
    bench = await build(
        rig, settings, vault, receiver, event_types={"sign_in_refused", "user_changed"}
    )
    async with rig.database.session() as db:
        recorder = ActivityRecorder(db, rig.clock)
        await recorder.record_event(
            AnonymousActor(),
            action="login",
            target_type="user",
            result="failure",
            detail={"reason": "locked_out"},
        )
        await recorder.record_event(
            AnonymousActor(), action="lockout_cleared", target_type="user", result="success"
        )

    await bench.run()

    [body] = receiver.bodies()
    anonymous = {"type": "anonymous", "name": "anonymous", "rule": None}
    assert [(event["actor"], event["target"]["name"]) for event in body["events"]] == [
        (anonymous, "no such account"),
        (anonymous, "operator command"),
    ]
