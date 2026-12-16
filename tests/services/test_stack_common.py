"""Tests for app/services/stack_common.py: concurrent task groups and the labelled-name reads."""

import asyncio
from functools import partial
from types import SimpleNamespace
from typing import Any

import pytest

from app.docker_engine.errors import EngineError, EnvironmentUnreachable, ResponseTooLarge
from app.services.containers import ContainerListTooLarge
from app.services.host_objects import NetworkListTooLarge, VolumeListTooLarge
from app.services.object_inspector import EnvironmentUnavailable
from app.services.stack_common import concurrent, read_labelled_names, settled_in_order

ENVIRONMENT = 1
DEADLINE_SECONDS = 5
SETTLE_PASSES = 10
PROJECT_LABEL = "com.docker.compose.project"
NAMESPACE_LABEL = "com.docker.stack.namespace"
SOURCE_LABEL = "com.example.stack"


class Boom(Exception):
    pass


class Other(Exception):
    pass


async def never() -> None:
    await asyncio.Event().wait()


class Cancellable:
    """A task body that waits forever and records that it was cancelled."""

    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.cancelled = False

    async def run(self) -> None:
        self.started.set()
        try:
            await never()
        except asyncio.CancelledError:
            self.cancelled = True
            raise


async def test_concurrent_lets_every_task_finish_and_returns_their_results() -> None:
    async def double(value: int) -> int:
        await asyncio.sleep(0)
        return value * 2

    async with concurrent() as group:
        first = group.create_task(double(1))
        second = group.create_task(double(2))

    assert (first.result(), second.result()) == (2, 4)


async def test_concurrent_raises_the_first_failure_as_itself_and_cancels_the_siblings() -> None:
    sibling = Cancellable()

    async def fail_once_the_sibling_runs() -> None:
        await sibling.started.wait()
        raise Boom

    with pytest.raises(Boom) as raised:
        async with asyncio.timeout(DEADLINE_SECONDS):
            async with concurrent() as group:
                group.create_task(sibling.run())
                group.create_task(fail_once_the_sibling_runs())

    assert type(raised.value) is Boom
    assert sibling.cancelled


async def test_concurrent_raises_the_first_created_failure_when_a_later_task_fails_first() -> None:
    async def fail_when_cancelled() -> None:
        try:
            await never()
        except asyncio.CancelledError:
            raise Boom from None

    async def fail_at_once() -> None:
        raise Other

    with pytest.raises(Boom) as raised:
        async with asyncio.timeout(DEADLINE_SECONDS):
            async with concurrent() as group:
                group.create_task(fail_when_cancelled())
                group.create_task(fail_at_once())

    assert type(raised.value) is Boom


async def test_concurrent_raises_the_first_created_failure_when_the_first_task_fails_first() -> (
    None
):
    async def fail_at_once() -> None:
        raise Boom

    async def fail_when_cancelled() -> None:
        try:
            await never()
        except asyncio.CancelledError:
            raise Other from None

    with pytest.raises(Boom) as raised:
        async with asyncio.timeout(DEADLINE_SECONDS):
            async with concurrent() as group:
                group.create_task(fail_at_once())
                group.create_task(fail_when_cancelled())

    assert type(raised.value) is Boom


async def test_concurrent_propagates_cancellation_when_a_child_raises_while_being_cancelled() -> (
    None
):
    started = asyncio.Event()

    async def fail_when_cancelled() -> None:
        started.set()
        try:
            await never()
        except asyncio.CancelledError:
            raise Boom from None

    async def caller() -> None:
        async with concurrent() as group:
            group.create_task(fail_when_cancelled())
            await never()

    task = asyncio.ensure_future(caller())
    await asyncio.wait_for(started.wait(), DEADLINE_SECONDS)

    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, DEADLINE_SECONDS)
    assert task.cancelled()


async def test_concurrent_raises_a_failure_of_its_own_body_as_itself_and_cancels_the_tasks() -> (
    None
):
    running = Cancellable()

    with pytest.raises(Boom) as raised:
        async with asyncio.timeout(DEADLINE_SECONDS):
            async with concurrent() as group:
                group.create_task(running.run())
                await running.started.wait()
                raise Boom

    assert type(raised.value) is Boom
    assert running.cancelled


def stack(label: str, value: str) -> SimpleNamespace:
    return SimpleNamespace(labels={label: value})


class FakeHost:
    """An Engine client whose list calls answer from tables, meet at a barrier or fail.

    When failing names a kind, the other kinds wait forever.
    """

    def __init__(
        self,
        *,
        barrier: asyncio.Barrier | None = None,
        failing: tuple[str, EngineError] | None = None,
    ) -> None:
        self.containers_by_label: dict[str, list[Any]] = {}
        self.volumes_by_label: dict[str, list[Any]] = {}
        self.networks_by_label: dict[str, list[Any]] = {}
        self._barrier = barrier
        self._failing = failing
        self.containers = SimpleNamespace(list=self._list("containers", self.containers_by_label))
        self.volumes = SimpleNamespace(list=self._list("volumes", self.volumes_by_label))
        self.networks = SimpleNamespace(list=self._list("networks", self.networks_by_label))

    def _list(self, kind: str, table: dict[str, list[Any]]) -> Any:
        async def list_(**kwargs: Any) -> list[Any]:
            [label] = kwargs["filters"]["label"]
            if self._barrier is not None:
                await self._barrier.wait()
            if self._failing is not None:
                failing_kind, error = self._failing
                if kind == failing_kind:
                    raise error
                await never()
            return table.get(label, [])

        return list_


async def test_the_names_are_the_case_folded_union_over_containers_volumes_and_networks() -> None:
    host = FakeHost()
    host.containers_by_label[PROJECT_LABEL] = [stack(PROJECT_LABEL, "Shop")]
    host.volumes_by_label[PROJECT_LABEL] = [stack(PROJECT_LABEL, "DATA")]
    host.containers_by_label[NAMESPACE_LABEL] = [stack(NAMESPACE_LABEL, "Swarm")]
    host.networks_by_label[SOURCE_LABEL] = [stack(SOURCE_LABEL, "Edge")]
    host.networks_by_label[PROJECT_LABEL] = [stack(PROJECT_LABEL, "ignored")]

    names = await read_labelled_names(
        host,  # type: ignore[arg-type]
        [PROJECT_LABEL, NAMESPACE_LABEL],
        network_labels=[SOURCE_LABEL],
    )

    assert names == frozenset({"shop", "data", "swarm", "edge"})


async def test_an_object_without_the_label_or_with_an_empty_value_adds_no_name() -> None:
    host = FakeHost()
    host.containers_by_label[PROJECT_LABEL] = [
        stack("other", "x"),
        stack(PROJECT_LABEL, ""),
        stack(PROJECT_LABEL, "kept"),
    ]

    names = await read_labelled_names(host, [PROJECT_LABEL])  # type: ignore[arg-type]

    assert names == frozenset({"kept"})


async def test_every_read_is_in_flight_at_once() -> None:
    labels = [PROJECT_LABEL, NAMESPACE_LABEL]
    reads = 2 * len(labels) + 1
    host = FakeHost(barrier=asyncio.Barrier(reads))

    async with asyncio.timeout(DEADLINE_SECONDS):
        names = await read_labelled_names(
            host,  # type: ignore[arg-type]
            labels,
            network_labels=[SOURCE_LABEL],
        )

    assert names == frozenset()


READ_FAILURES = [
    pytest.param("containers", ResponseTooLarge(ENVIRONMENT, "big"), ContainerListTooLarge),
    pytest.param("volumes", ResponseTooLarge(ENVIRONMENT, "big"), VolumeListTooLarge),
    pytest.param("networks", ResponseTooLarge(ENVIRONMENT, "big"), NetworkListTooLarge),
    pytest.param("containers", EnvironmentUnreachable(ENVIRONMENT, "down"), EnvironmentUnavailable),
    pytest.param(
        "volumes", EngineError(ENVIRONMENT, "broken", status_code=500), EnvironmentUnavailable
    ),
    pytest.param("networks", EnvironmentUnreachable(ENVIRONMENT, "down"), EnvironmentUnavailable),
]


@pytest.mark.parametrize(("kind", "failure", "expected"), READ_FAILURES)
async def test_one_failing_read_fails_the_whole_answer_and_cancels_the_others(
    kind: str, failure: EngineError, expected: type[Exception]
) -> None:
    host = FakeHost(failing=(kind, failure))

    with pytest.raises(expected) as raised:
        async with asyncio.timeout(DEADLINE_SECONDS):
            await read_labelled_names(
                host,  # type: ignore[arg-type]
                [PROJECT_LABEL],
                network_labels=[SOURCE_LABEL],
            )

    assert type(raised.value) is expected


class Replies:
    """Reads that answer only when a test releases them, and how many waited at once."""

    def __init__(self, count: int) -> None:
        self.released = [asyncio.Event() for _ in range(count)]
        self.waiting: set[int] = set()
        self.most = 0
        self.cancelled: list[int] = []
        self.failing: dict[int, Exception] = {}

    async def read(self, number: int) -> int:
        self.waiting.add(number)
        self.most = max(self.most, len(self.waiting))
        try:
            await self.released[number].wait()
        except asyncio.CancelledError:
            self.cancelled.append(number)
            raise
        finally:
            self.waiting.discard(number)
        if number in self.failing:
            raise self.failing[number]
        return number

    def reads(self) -> list[Any]:
        return [partial(self.read, number) for number in range(len(self.released))]

    async def settle(self) -> None:
        """Let every task that can run do so."""
        for _ in range(SETTLE_PASSES):
            await asyncio.sleep(0)


async def test_settled_reads_keep_their_order_and_the_limit_when_replies_come_in_reverse() -> None:
    replies = Replies(5)
    running = asyncio.ensure_future(settled_in_order(replies.reads(), limit=3))
    await replies.settle()
    first_batch = sorted(replies.waiting)

    for event in reversed(replies.released):
        event.set()
        await replies.settle()
    tasks = await asyncio.wait_for(running, DEADLINE_SECONDS)

    assert first_batch == [0, 1, 2] and replies.most == 3
    assert [task.result() for task in tasks] == [0, 1, 2, 3, 4]


async def test_a_failed_read_cancels_the_later_ones_and_the_earliest_failure_is_met_first() -> None:
    replies = Replies(4)
    replies.failing = {0: Boom(), 1: Other()}
    running = asyncio.ensure_future(settled_in_order(replies.reads(), limit=4))
    await replies.settle()

    replies.released[1].set()
    await replies.settle()
    cancelled_by_the_second, ended = list(replies.cancelled), running.done()
    replies.released[0].set()
    tasks = await asyncio.wait_for(running, DEADLINE_SECONDS)

    assert cancelled_by_the_second == [2, 3] and not ended
    assert all(task.done() for task in tasks)
    with pytest.raises(Boom):
        tasks[0].result()


async def test_cancelling_the_caller_ends_every_read_before_the_cancellation_is_raised() -> None:
    replies = Replies(3)
    running = asyncio.ensure_future(settled_in_order(replies.reads(), limit=2))
    await replies.settle()

    running.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(running, DEADLINE_SECONDS)

    assert sorted(replies.cancelled) == [0, 1] and replies.waiting == set()


async def test_a_full_gate_does_not_take_the_places_of_reads_behind_another_gate() -> None:
    replies = Replies(4)
    slow, quick = asyncio.Semaphore(1), asyncio.Semaphore(1)
    running = asyncio.ensure_future(
        settled_in_order(replies.reads(), limit=2, gates=[slow, slow, slow, quick])
    )
    await replies.settle()
    waiting = sorted(replies.waiting)

    for event in replies.released:
        event.set()
    tasks = await asyncio.wait_for(running, DEADLINE_SECONDS)

    assert waiting == [0, 3]
    assert [task.result() for task in tasks] == [0, 1, 2, 3]
