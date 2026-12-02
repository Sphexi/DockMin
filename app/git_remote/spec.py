"""The value a service hands the Git client to name one source."""

from dataclasses import dataclass, field
from typing import Literal

type RefKind = Literal["branch", "tag", "commit"]


@dataclass(frozen=True, slots=True)
class GitSourceSpec:
    url: str
    ref_kind: RefKind
    ref: str
    username: str | None = None
    token: str | None = field(default=None, repr=False)
