"""Route handlers shared by several object kinds, bound to one kind for each registration."""

from collections.abc import Awaitable, Callable
from functools import partial
from typing import Concatenate

from fastapi.responses import Response


def bound_handler[T, **P](
    handler: Callable[Concatenate[T, P], Awaitable[Response]], first: T
) -> Callable[P, Awaitable[Response]]:
    """Fix the first parameter, which FastAPI then no longer sees; the docstring stays."""
    bound = partial(handler, first)
    bound.__doc__ = handler.__doc__
    return bound
