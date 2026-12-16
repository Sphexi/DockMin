"""Proof that the environment it names was checked, and the only key to that host's client."""

from typing import Any, Final, Self

_KEY: Final = object()


class EnvironmentPass(int):
    """The id of an environment the caller may reach; it is usable wherever a plain id is.

    Any arithmetic or conversion yields a plain int, which opens no client.
    """

    __slots__ = ()

    def __new__(cls, environment_id: int, key: object) -> Self:
        """Refuse any caller that does not hold this module's key."""
        if key is not _KEY:
            raise TypeError("an environment pass is issued by a check, not constructed")
        return super().__new__(cls, environment_id)

    def __copy__(self) -> Self:
        """Return the same value."""
        return self

    def __reduce__(self) -> tuple[type[int], tuple[int]]:
        """Pickle as a plain int: a pass does not outlive the process that made the check."""
        return int, (int(self),)

    def __deepcopy__(self, memo: dict[int, Any]) -> Self:
        """Return the same value, so a record that carries a pass can be copied."""
        return self


def checked_pass(environment_id: int) -> EnvironmentPass:
    """Issue a pass; call only where the acting user's or rule owner's access was just checked."""
    return EnvironmentPass(environment_id, _KEY)


def system_pass(environment_id: int) -> EnvironmentPass:
    """Issue a pass for the process's own work, which acts for no user and answers none."""
    return EnvironmentPass(environment_id, _KEY)
