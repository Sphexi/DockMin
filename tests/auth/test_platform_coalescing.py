"""The map that lets concurrent and immediate repeat requests share one platform session."""

import asyncio
from types import SimpleNamespace
from typing import Any, cast

import pytest

from app.auth import platform_signin
from app.auth.platform_signin import (
    COALESCE_SECONDS,
    JWT_METHOD,
    REMEMBERED_SESSIONS,
    PlatformIdentity,
    PlatformLogin,
    PlatformSession,
)
from app.auth.principal import Principal
from app.auth.sessions import IssuedSession

KEY = ("digest", "203.0.113.5", "agent")
OTHER_AGENT_KEY = ("digest", "203.0.113.5", "")
SESSION = cast(PlatformSession, object())


class Tick:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def tick() -> Tick:
    return Tick()


@pytest.fixture
def platform(tick: Tick) -> PlatformIdentity:
    return PlatformIdentity(
        header="X-Jwt", create_users=False, verifier=cast(Any, object()), monotonic=tick
    )


async def test_a_second_caller_for_a_key_waits_on_the_openers_entry(
    platform: PlatformIdentity,
) -> None:
    first, first_opens = platform.coalesced(KEY)

    second, second_opens = platform.coalesced(KEY)

    assert (first_opens, second_opens) == (True, False)
    assert second is first


async def test_a_different_user_agent_opens_its_own_entry(platform: PlatformIdentity) -> None:
    first, _ = platform.coalesced(KEY)

    other, opens = platform.coalesced(OTHER_AGENT_KEY)

    assert opens is True
    assert other is not first


async def test_a_settled_session_is_shared_until_the_hold_ends(
    platform: PlatformIdentity, tick: Tick
) -> None:
    entry, _ = platform.coalesced(KEY)
    platform.settle(KEY, entry, SESSION)
    tick.now += COALESCE_SECONDS - 1

    held, opens = platform.coalesced(KEY)
    assert (held is entry, opens, held.future.result()) == (True, False, SESSION)

    tick.now += 1
    fresh, opens_again = platform.coalesced(KEY)
    assert (fresh is entry, opens_again) == (False, True)


async def test_a_refusal_is_not_held(platform: PlatformIdentity) -> None:
    entry, _ = platform.coalesced(KEY)

    platform.settle(KEY, entry, None)

    _, opens = platform.coalesced(KEY)
    assert entry.future.result() is None
    assert opens is True


async def test_a_failed_open_releases_waiters_with_the_error_and_is_not_held(
    platform: PlatformIdentity,
) -> None:
    entry, _ = platform.coalesced(KEY)

    platform.fail(KEY, entry, RuntimeError("commit failed"))

    _, opens = platform.coalesced(KEY)
    with pytest.raises(RuntimeError, match="commit failed"):
        entry.future.result()
    assert opens is True


async def test_forgetting_a_replaced_entry_leaves_the_replacement(
    platform: PlatformIdentity, tick: Tick
) -> None:
    old, _ = platform.coalesced(KEY)
    platform.settle(KEY, old, SESSION)
    tick.now += COALESCE_SECONDS
    replacement, _ = platform.coalesced(KEY)

    platform.forget(KEY, old)

    again, opens = platform.coalesced(KEY)
    assert (again is replacement, opens) == (True, False)


async def test_the_map_keeps_at_most_the_remembered_number_of_entries(
    platform: PlatformIdentity,
) -> None:
    for number in range(REMEMBERED_SESSIONS + 1):
        platform.coalesced((f"digest-{number}", "203.0.113.5", ""))

    _, oldest_opens = platform.coalesced(("digest-0", "203.0.113.5", ""))
    _, newest_opens = platform.coalesced((f"digest-{REMEMBERED_SESSIONS}", "203.0.113.5", ""))
    assert (oldest_opens, newest_opens) == (True, False)


async def test_expired_entries_are_swept_when_another_key_is_inserted(
    platform: PlatformIdentity, tick: Tick
) -> None:
    entry, _ = platform.coalesced(KEY)
    platform.settle(KEY, entry, SESSION)
    tick.now += COALESCE_SECONDS

    platform.coalesced(OTHER_AGENT_KEY)

    assert KEY not in platform._coalesced


async def test_an_expired_entry_no_longer_holds_the_session_token(
    platform: PlatformIdentity, tick: Tick
) -> None:
    entry, _ = platform.coalesced(KEY)
    platform.settle(KEY, entry, SESSION)
    tick.now += COALESCE_SECONDS

    platform.coalesced(KEY)

    assert platform._coalesced[KEY] is not entry


async def test_a_settled_entry_is_dropped_by_its_timer_without_another_call(
    platform: PlatformIdentity, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(platform_signin, "COALESCE_SECONDS", 0.0)
    entry, _ = platform.coalesced(KEY)

    platform.settle(KEY, entry, SESSION)
    await asyncio.sleep(0.01)

    assert KEY not in platform._coalesced


SESSION_ID = 7
USER_ID = 3
ASSERTION = cast(Any, SimpleNamespace(digest="digest"))


def login_with(platform: PlatformIdentity, current: Principal | None = None) -> PlatformLogin:
    class Sessions:
        async def check(self, token_hash: str) -> Principal | None:
            return current

    return PlatformLogin(
        db=cast(Any, object()),
        platform=platform,
        users=cast(Any, object()),
        sessions=cast(Any, Sessions()),
        activity=cast(Any, object()),
        hasher=cast(Any, object()),
    )


async def test_a_held_session_is_returned_with_the_principal_as_it_stands_now(
    platform: PlatformIdentity,
) -> None:
    issued = IssuedSession(token="token", session_id=SESSION_ID)
    opened_as = Principal(USER_ID, "alice", "administrator", SESSION_ID, JWT_METHOD)
    demoted = Principal(USER_ID, "alice", "standard", SESSION_ID)
    login = login_with(platform, demoted)
    entry, _ = platform.coalesced(("digest", "203.0.113.5", ""))
    platform.settle(("digest", "203.0.113.5", ""), entry, PlatformSession(opened_as, issued))

    reused = await login.exchange(ASSERTION, remote_address="203.0.113.5", user_agent=None)

    assert reused is not None
    assert (reused.principal.role, reused.principal.sign_in_method) == ("standard", JWT_METHOD)
    assert reused.session is issued


async def test_a_held_session_replaced_by_another_for_the_same_user_is_not_reused(
    platform: PlatformIdentity, monkeypatch: pytest.MonkeyPatch
) -> None:
    issued = IssuedSession(token="token", session_id=SESSION_ID)
    held = PlatformSession(Principal(USER_ID, "alice", "standard", SESSION_ID, JWT_METHOD), issued)
    other_session = Principal(USER_ID, "alice", "standard", SESSION_ID + 1)
    login = login_with(platform, other_session)
    key = ("digest", "203.0.113.5", "")
    entry, _ = platform.coalesced(key)
    platform.settle(key, entry, held)
    fresh = PlatformSession(other_session, IssuedSession("new", SESSION_ID + 1))

    async def open_for(*args: Any) -> PlatformSession:
        return fresh

    monkeypatch.setattr(login, "_open_for", open_for)

    result = await login.exchange(ASSERTION, remote_address="203.0.113.5", user_agent=None)

    assert result is fresh


async def test_a_waiter_becomes_the_opener_when_the_opener_is_cancelled(
    platform: PlatformIdentity, monkeypatch: pytest.MonkeyPatch
) -> None:
    login = login_with(platform)
    waiter_session = cast(PlatformSession, object())
    calls = 0

    async def open_for(*args: Any) -> PlatformSession:
        nonlocal calls
        calls += 1
        if calls == 1:
            await asyncio.Event().wait()
        return waiter_session

    monkeypatch.setattr(login, "_open_for", open_for)

    async def exchange() -> PlatformSession | None:
        return await login.exchange(ASSERTION, remote_address="203.0.113.5", user_agent=None)

    opener = asyncio.create_task(exchange())
    await asyncio.sleep(0)
    waiter = asyncio.create_task(exchange())
    await asyncio.sleep(0)
    opener.cancel()
    result = await waiter

    assert (result, calls) == (waiter_session, 2)
    assert opener.cancelled()
