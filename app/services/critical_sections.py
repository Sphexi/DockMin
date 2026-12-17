"""Work that must reach its end, or be written down as open, before the process closes."""

import asyncio
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Final

from app.auth.errors import Category, ProductError
from app.logging import get_logger

logger = get_logger(__name__)

ABANDON_SECONDS: Final = 5.0

type Abandoned = Callable[[], Awaitable[None]]


class ShuttingDown(ProductError):
    """The process is closing, so work that must not be cut short is not started."""

    category = Category.UNAVAILABLE

    def __init__(self) -> None:
        super().__init__("dockmin is shutting down; nothing was changed.")


@dataclass(eq=False, slots=True)
class _Section:
    label: str
    on_abandoned: Abandoned | None = None
    on_closing: Callable[[], None] | None = None
    key: object = None


class CriticalSections:
    """The process's open critical sections and the one wait for them at shutdown.

    A section is a block entered with `enter`, or a task handed to `track`.
    """

    def __init__(self) -> None:
        self._open: dict[_Section, None] = {}
        self._changed = asyncio.Event()
        self._hurried = asyncio.Event()
        self._closing = False

    @property
    def closing(self) -> bool:
        """Report whether new sections are refused."""
        return self._closing

    @property
    def labels(self) -> tuple[str, ...]:
        """Return the labels of the sections still open."""
        return tuple(sorted(section.label for section in self._open))

    def refuse_new(self) -> None:
        """Refuse every section entered from now on, and cut short what open ones allow."""
        if self._closing:
            return
        self._closing = True
        for section in tuple(self._open):
            if section.on_closing is not None:
                section.on_closing()

    def hurry(self) -> None:
        """End the wait for open sections now, and every later one at once."""
        self._hurried.set()

    @contextmanager
    def enter(self, label: str, on_abandoned: Abandoned | None = None) -> Iterator[None]:
        """Hold a section for the block; ShuttingDown once new ones are refused.

        `on_abandoned` writes down what is open when the process stops waiting for the block. It
        runs while the database is still usable, and the block may still be running.
        """
        if self._closing:
            raise ShuttingDown
        section = self._add(_Section(label, on_abandoned))
        try:
            yield
        finally:
            self._drop(section)

    def track(
        self,
        task: asyncio.Future[Any],
        label: str,
        on_closing: Callable[[], None] | None = None,
        key: object = None,
    ) -> None:
        """Hold a section until the task ends, also once new ones are refused.

        `on_closing` is called when new sections are refused, to stop what is safe to stop.
        `key` names what the task works on, for `working_on`.
        """
        if task.done():
            return
        section = self._add(_Section(label, on_closing=on_closing, key=key))
        task.add_done_callback(lambda _: self._drop(section))

    def working_on(self, key: object) -> bool:
        """Report whether a tracked task that has not ended was given this key."""
        return any(section.key == key for section in self._open)

    async def until_hurried(self, work: Awaitable[Any], seconds: float) -> bool:
        """Wait for the work until it ends, `seconds` pass or the wait is hurried.

        Returns whether it ended. Work that did not is left running.
        """
        task = asyncio.ensure_future(work)
        hurried = asyncio.ensure_future(self._hurried.wait())
        try:
            await asyncio.wait(
                {task, hurried}, timeout=max(0.0, seconds), return_when=asyncio.FIRST_COMPLETED
            )
        finally:
            hurried.cancel()
        if task.done():
            task.result()
            return True
        return False

    async def drain(self, seconds: float) -> tuple[str, ...]:
        """Wait up to `seconds` for every open section; return the labels of those given up."""
        waiting = asyncio.ensure_future(self._empty())
        try:
            if await self.until_hurried(waiting, seconds):
                return ()
        finally:
            waiting.cancel()
        left = list(self._open)
        logger.warning(
            "shutdown_work_abandoned",
            extra={"sections": ", ".join(self.labels), "count": len(left)},
        )
        writes = [
            asyncio.ensure_future(self._write_down(section, section.on_abandoned))
            for section in left
            if section.on_abandoned is not None
        ]
        if writes:
            await asyncio.wait(writes, timeout=ABANDON_SECONDS)
        return tuple(sorted(section.label for section in left))

    async def _write_down(self, section: _Section, write: Abandoned) -> None:
        try:
            await write()
        except Exception as error:
            logger.error(
                "shutdown_work_unrecorded",
                extra={"section": section.label, "error": type(error).__name__},
                exc_info=error,
            )

    async def _empty(self) -> None:
        while self._open:
            self._changed.clear()
            await self._changed.wait()

    def _add(self, section: _Section) -> _Section:
        self._open[section] = None
        return section

    def _drop(self, section: _Section) -> None:
        self._open.pop(section, None)
        self._changed.set()
