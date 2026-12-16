"""The wait for request headers is bounded, for a first request and for later ones."""

import asyncio
from collections.abc import Callable
from typing import Any
from unittest.mock import MagicMock

import pytest
import uvicorn
from starlette.types import Receive, Scope, Send
from uvicorn.server import ServerState

from app.serving.http_protocol import HEADER_SECONDS, HeaderDeadlineProtocol

REQUEST = b"GET / HTTP/1.1\r\nHost: dockmin\r\n"
END = b"\r\n"


class Timer:
    """A scheduled call the test fires by hand."""

    def __init__(self, delay: float, callback: Callable[[], None]) -> None:
        self.delay = delay
        self.callback = callback
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True


class Loop:
    """Records timers and runs tasks on the real loop."""

    def __init__(self) -> None:
        self.timers: list[Timer] = []

    def call_later(self, delay: float, callback: Callable[[], None]) -> Timer:
        self.timers.append(Timer(delay, callback))
        return self.timers[-1]

    def create_task(self, coroutine: Any, **options: Any) -> asyncio.Task[Any]:
        return asyncio.get_running_loop().create_task(coroutine, **options)

    def waiting(self) -> list[Timer]:
        return [
            timer for timer in self.timers if timer.delay == HEADER_SECONDS and not timer.cancelled
        ]


async def hold(scope: Scope, receive: Receive, send: Send) -> None:
    await asyncio.Event().wait()


@pytest.fixture
def loop() -> Loop:
    return Loop()


@pytest.fixture
async def connection(loop: Loop) -> HeaderDeadlineProtocol:
    config = uvicorn.Config(hold, log_config=None, ws="none", lifespan="off")
    config.load()
    protocol = HeaderDeadlineProtocol(
        config,
        ServerState(),
        {},
        loop,  # type: ignore[arg-type]
    )
    transport = MagicMock()
    transport.get_extra_info.return_value = None
    protocol.connection_made(transport)
    return protocol


@pytest.mark.parametrize("sent", [b"", REQUEST], ids=["nothing", "unfinished-headers"])
async def test_a_connection_without_complete_headers_is_closed_at_the_deadline(
    loop: Loop, connection: HeaderDeadlineProtocol, sent: bytes
) -> None:
    connection.data_received(sent)

    [timer] = loop.waiting()
    timer.callback()

    connection.transport.abort.assert_called_once()  # type: ignore[attr-defined]


async def test_complete_headers_end_the_wait(
    loop: Loop, connection: HeaderDeadlineProtocol
) -> None:
    connection.data_received(REQUEST + END)

    assert loop.waiting() == []


async def test_unfinished_headers_of_a_pipelined_request_do_not_cut_the_response_before_it(
    loop: Loop, connection: HeaderDeadlineProtocol
) -> None:
    connection.data_received(REQUEST + END)
    connection.data_received(REQUEST)

    [timer] = loop.waiting()
    timer.callback()

    connection.transport.abort.assert_not_called()  # type: ignore[attr-defined]
    assert len(loop.waiting()) == 2
