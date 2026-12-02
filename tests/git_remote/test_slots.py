import asyncio

import pytest

from app.git_remote.errors import GitFailure
from app.git_remote.slots import GitFetchSlots

USER = 1
OTHER_USER = 2
THIRD_USER = 3
LIMIT = 2.0


async def hold_until(slots: GitFetchSlots, user_id: int, release: asyncio.Event) -> None:
    async with slots.hold(user_id):
        await release.wait()


async def settle() -> None:
    await asyncio.sleep(0)
    await asyncio.sleep(0)


async def test_a_third_fetch_by_one_user_is_refused_at_once() -> None:
    slots = GitFetchSlots()
    release = asyncio.Event()

    async with asyncio.timeout(LIMIT):
        tasks = [asyncio.create_task(hold_until(slots, USER, release)) for _ in range(2)]
        await settle()
        with pytest.raises(GitFailure) as raised:
            async with slots.hold(USER):
                pass
        release.set()
        await asyncio.gather(*tasks)

    assert raised.value.code == "git_busy"


async def test_a_fifth_fetch_on_the_instance_is_refused_whoever_asks() -> None:
    slots = GitFetchSlots()
    release = asyncio.Event()

    async with asyncio.timeout(LIMIT):
        tasks = [
            asyncio.create_task(hold_until(slots, user, release))
            for user in (USER, USER, OTHER_USER, OTHER_USER)
        ]
        await settle()
        with pytest.raises(GitFailure) as raised:
            async with slots.hold(THIRD_USER):
                pass
        release.set()
        await asyncio.gather(*tasks)

    assert raised.value.code == "git_busy"


async def test_a_slot_is_free_again_after_the_fetch_ends() -> None:
    slots = GitFetchSlots(per_user=1, per_instance=1)

    async with slots.hold(USER):
        pass
    async with slots.hold(USER):
        pass


async def test_a_slot_is_released_when_the_fetch_raises() -> None:
    slots = GitFetchSlots(per_user=1, per_instance=1)

    with pytest.raises(RuntimeError):
        async with slots.hold(USER):
            raise RuntimeError

    async with slots.hold(USER):
        pass


async def test_a_refused_fetch_takes_no_slot() -> None:
    slots = GitFetchSlots(per_user=1, per_instance=2)

    async with slots.hold(USER):
        with pytest.raises(GitFailure):
            async with slots.hold(USER):
                pass
        async with slots.hold(OTHER_USER):
            pass
