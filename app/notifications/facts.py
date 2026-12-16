"""One recorded value a message may show."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Fact:
    """One recorded value a message may show: its key, its label and the value for people.

    `told` marks a value the headline, the reason or a field of its own already gives.
    """

    key: str
    label: str
    text: str
    value: str | int | bool
    told: bool = False
