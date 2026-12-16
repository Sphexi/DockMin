"""Critical sections: who is waited for at shutdown, for how long, and what is written down."""

import asyncio

import pytest

from app.services.critical_sections import CriticalSections, ShuttingDown
from app.services.shutdown import work_seconds

LONG = 3600.0
AT_ONCE = 0.0


async def test_a_drain_waits_for_a_block_that_is_already_open_and_refuses_a_new_one() -> None:
    sections = CriticalSections()
    release = asyncio.Event()

    async def work() -> None:
        with sections.enter("open"):
            await release.wait()

    running = asyncio.create_task(work())
    await asyncio.sleep(0)
    sections.refuse_new()
    with pytest.raises(ShuttingDown), sections.enter("late"):
        pass
    draining = asyncio.create_task(sections.drain(LONG))
    await asyncio.sleep(0)
    waited = not draining.done()
    release.set()

    assert await draining == ()
    assert waited and running.done()


async def test_work_that_outlasts_the_wait_is_written_down_and_named() -> None:
    sections = CriticalSections()
    written: list[str] = []

    async def write() -> None:
        written.append("row")

    with sections.enter("stuck", write):
        left = await sections.drain(AT_ONCE)

    assert left == ("stuck",)
    assert written == ["row"]


async def test_a_second_signal_ends_the_wait_however_long_it_may_last() -> None:
    sections = CriticalSections()
    never = asyncio.get_running_loop().create_future()
    sections.track(never, "never ends")
    draining = asyncio.create_task(sections.drain(LONG))
    await asyncio.sleep(0)

    sections.hurry()

    assert await draining == ("never ends",)
    assert await sections.until_hurried(asyncio.Event().wait(), LONG) is False


async def test_closing_stops_a_tracked_task_that_allows_it() -> None:
    sections = CriticalSections()
    pull = asyncio.create_task(asyncio.Event().wait())

    def stop() -> None:
        pull.cancel()

    sections.track(pull, "pull", stop)

    sections.refuse_new()

    assert await sections.drain(LONG) == ()
    assert pull.cancelled()


async def test_a_failing_write_does_not_keep_the_others_from_being_written() -> None:
    sections = CriticalSections()
    written: list[str] = []

    async def fails() -> None:
        raise RuntimeError("database closed")

    async def writes() -> None:
        written.append("row")

    with sections.enter("a", fails), sections.enter("b", writes):
        left = await sections.drain(AT_ONCE)

    assert left == ("a", "b")
    assert written == ["row"]


@pytest.mark.parametrize(
    ("stop_timeout", "seconds"),
    [(150, 115.0), (45, 10.0), (None, 10.0), (-1, 10.0), (10, 10.0), (7200, 600.0)],
)
def test_the_wait_for_work_leaves_room_in_the_stop_timeout_for_the_rest(
    stop_timeout: int | None, seconds: float
) -> None:
    assert work_seconds(stop_timeout) == seconds
