"""Places held by requests in flight, and what is known of the caller before routing."""

from collections import Counter
from typing import Final

from starlette.types import Scope

SLOT_KEY: Final = "admission_slot"
ANONYMOUS_KEY: Final = "carries_no_credential"


class Admissions:
    """Counts requests in flight, and apart from them those not shown to be signed in."""

    def __init__(self) -> None:
        self.active = 0
        self.open = 0
        self.open_by_address: Counter[str] = Counter()

    def admit(self, *, signed_in: bool, address: str | None = None) -> "Slot":
        """Count one request; the caller releases the slot exactly once.

        With an address, a request not shown to be signed in is also counted under it.
        """
        return Slot(self, signed_in=signed_in, address=address)


class Slot:
    """The place of one request."""

    __slots__ = ("_address", "_admissions", "_open")

    def __init__(self, admissions: Admissions, *, signed_in: bool, address: str | None) -> None:
        self._admissions = admissions
        self._address = None if signed_in else address
        self._open = not signed_in
        admissions.active += 1
        admissions.open += self._open
        if self._address is not None:
            admissions.open_by_address[self._address] += 1

    def prove(self) -> None:
        """Stop counting the request among those not shown to be signed in."""
        if self._open:
            self._open = False
            self._admissions.open -= 1
        if self._address is not None:
            held = self._admissions.open_by_address
            held[self._address] -= 1
            if held[self._address] == 0:
                del held[self._address]
            self._address = None

    def release(self) -> None:
        """Give the place back."""
        self.prove()
        self._admissions.active -= 1


def mark_signed_in(scope: Scope) -> None:
    """Move the request out of the share open to everyone, once its caller is resolved."""
    slot: Slot | None = scope.get("state", {}).get(SLOT_KEY)
    if slot is not None:
        slot.prove()


def mark_anonymous(scope: Scope) -> None:
    """Record that the request carries no credential that could resolve to a user."""
    scope.setdefault("state", {})[ANONYMOUS_KEY] = True


def is_anonymous(scope: Scope) -> bool:
    """Report whether the request was recorded as carrying no credential."""
    return scope.get("state", {}).get(ANONYMOUS_KEY) is True
