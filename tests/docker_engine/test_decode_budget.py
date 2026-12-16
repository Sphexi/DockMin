"""A reply is refused before it is decoded when its structure would outgrow the heap budget."""

import asyncio
import json
from collections.abc import Callable
from typing import Any

import pytest
from starlette.types import Receive, Scope, Send

from app.docker_engine import EngineClient
from app.docker_engine.engine_http import (
    MAX_CONCURRENT_LIST_DECODES,
    MAX_DECODE_ESTIMATE_BYTES,
    MAX_LIST_READS_PER_CLIENT,
    decode_estimate,
)
from app.docker_engine.errors import ResponseTooLarge
from app.docker_engine.transport import UnixSocketSettings
from tests.docker_engine.fake_engine import FakeEngine, Reply, json_reply
from tests.docker_engine.helpers import ENV_ID, HANG_GUARD_SECONDS, OTHER_ENV_ID

NESTED_ENTRIES = 600_000
SMALL_ENTRY_COUNT = 50
SAMPLE = {"Id": "c0ffee", "Names": ["/web"], "Labels": {"a": "b"}}


def empty_nests(count: int) -> bytes:
    """A document of `count` empty arrays: a few bytes each, a great deal of heap once decoded."""
    return b"[" + b",".join([b"[]"] * count) + b"]"


def test_the_estimate_grows_with_each_kind_of_structure() -> None:
    plain = decode_estimate(b"[]")

    assert decode_estimate(b"[[]]") > plain
    assert decode_estimate(b'["a"]') > plain
    assert decode_estimate(b"[1,2]") > plain


def test_the_estimate_is_proportional_to_the_number_of_entries() -> None:
    one = decode_estimate(json.dumps([SAMPLE] * 100).encode())
    two = decode_estimate(json.dumps([SAMPLE] * 200).encode())

    assert 1.9 < two / one < 2.1


def test_a_document_of_many_tiny_containers_is_estimated_far_above_its_byte_length() -> None:
    document = empty_nests(NESTED_ENTRIES)

    assert decode_estimate(document) > 50 * len(document)
    assert decode_estimate(document) > MAX_DECODE_ESTIMATE_BYTES


def test_an_ordinary_listing_is_estimated_far_below_the_budget() -> None:
    document = json.dumps([SAMPLE] * SMALL_ENTRY_COUNT).encode()

    assert decode_estimate(document) < MAX_DECODE_ESTIMATE_BYTES // 1000


async def test_a_list_whose_decoded_size_would_exceed_the_budget_is_refused_though_its_bytes_fit(
    engine: FakeEngine, engine_client: EngineClient
) -> None:
    body = empty_nests(NESTED_ENTRIES)
    engine.route("GET", "/containers/json", Reply(200, body, {"Content-Type": "application/json"}))

    with pytest.raises(ResponseTooLarge) as raised:
        await engine_client.containers.list(all=True)

    assert len(body) < 4 * 1024 * 1024
    assert "too large" in raised.value.reason


async def test_a_listing_of_ids_is_held_to_the_same_budget(
    engine: FakeEngine, engine_client: EngineClient
) -> None:
    engine.route(
        "GET",
        "/containers/json",
        Reply(200, empty_nests(NESTED_ENTRIES), {"Content-Type": "application/json"}),
    )

    with pytest.raises(ResponseTooLarge):
        await engine_client.containers.list_ids()


async def test_a_list_within_the_budget_is_decoded(
    engine: FakeEngine, engine_client: EngineClient
) -> None:
    engine.route("GET", "/containers/json", json_reply([]))

    assert await engine_client.containers.list(all=True) == []


class StalledLists(FakeEngine):
    """An engine that accepts container listings and answers none until released."""

    def __init__(self) -> None:
        super().__init__()
        self.waiting = 0
        self.full = asyncio.Event()
        self.released = asyncio.Event()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["path"].endswith("/containers/json"):
            self.waiting += 1
            if self.waiting == MAX_LIST_READS_PER_CLIENT:
                self.full.set()
            await self.released.wait()
        await super().__call__(scope, receive, send)


async def test_a_host_that_stalls_its_lists_holds_up_no_other_host() -> None:
    stalled, healthy = StalledLists(), FakeEngine()
    stalled.route("GET", "/containers/json", json_reply([]))
    healthy.route("GET", "/containers/json", json_reply([]))
    slow = EngineClient(ENV_ID, stalled.bundle(), UnixSocketSettings())
    quick = EngineClient(OTHER_ENV_ID, healthy.bundle(), UnixSocketSettings())
    reads = [asyncio.create_task(slow.containers.list()) for _ in range(4)]
    await stalled.full.wait()

    async with asyncio.timeout(HANG_GUARD_SECONDS):
        listed = await quick.containers.list()
    at_once = stalled.waiting
    stalled.released.set()
    await asyncio.gather(*reads)

    assert listed == []
    assert at_once == MAX_LIST_READS_PER_CLIENT
    await slow.aclose()
    await quick.aclose()


async def test_at_most_two_lists_are_decoded_at_once_however_many_hosts_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    running = 0
    most = 0

    async def counted(work: Callable[..., Any], *args: Any) -> Any:
        nonlocal running, most
        running += 1
        most = max(most, running)
        for _ in range(5):
            await asyncio.sleep(0)
        running -= 1
        return work(*args)

    monkeypatch.setattr(asyncio, "to_thread", counted)
    engines = [FakeEngine() for _ in range(4)]
    for engine in engines:
        engine.route("GET", "/containers/json", json_reply([]))
    clients = [
        EngineClient(number, engine.bundle(), UnixSocketSettings())
        for number, engine in enumerate(engines, start=1)
    ]

    await asyncio.gather(*(client.containers.list() for client in clients))

    assert most == MAX_CONCURRENT_LIST_DECODES
    for client in clients:
        await client.aclose()
