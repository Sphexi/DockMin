"""An application runtime that holds only the parts a test names."""

import time
from dataclasses import fields
from typing import Any

from app.runtime import AppRuntime
from app.services.instance import RestartDispatcher
from app.services.restore_gate import RestoreGate


class Quiet:
    """A restore coordinator or re-key service with nothing under way."""

    async def aclose(self) -> None: ...

    async def release_hold(self) -> None: ...


def partial_runtime(**parts: Any) -> AppRuntime:
    """Build a runtime whose parts are None unless given, as before and between starts."""
    runtime = object.__new__(AppRuntime)
    held: dict[str, Any] = {field.name: None for field in fields(AppRuntime)} | {
        "flash_clock": time.time,
        "restart_dispatcher": RestartDispatcher(),
        "restore_gate": RestoreGate(),
        "restore": Quiet(),
        "encryption": Quiet(),
        "engine_event_consumers": (),
    }
    for name, part in (held | parts).items():
        setattr(runtime, name, part)
    return runtime
