"""What the container-updater matches and may show: verdicts, target listings and readability."""

from collections.abc import Sequence
from typing import Final, Literal

from app.auth.errors import PermissionDenied, ResourceNotFound
from app.auth.principal import Principal
from app.docker_engine.client import EngineClient
from app.docker_engine.models import ContainerSummary
from app.scheduler.model import RunFailed
from app.services.access import ResourceKey, ResourceRef
from app.services.authorisation import Authoriser
from app.services.containers import display_name
from app.services.image_updates import UpdateStatus
from app.services.object_inspector import ObjectTooLarge
from app.subsystems.pattern_targets import match_containers
from app.subsystems.selectors import (
    ContainerPatternTarget,
    ContainerTarget,
    LabelsTarget,
    Selector,
    find_containers,
    matches,
    term_text,
)

TARGET_MISSING: Final = "The automation's target was not found."

type Verdict = Literal["update_available", "local_newer"]


def engine_image_id(bare: str | None) -> str | None:
    return f"sha256:{bare}" if bare else None


def verdict_of(status: UpdateStatus, image_id: str | None) -> Verdict | None:
    if status.state == "update_available":
        return "update_available"
    if (
        status.state == "up_to_date"
        and status.local_image_id is not None
        and image_id is not None
        and image_id != status.local_image_id
    ):
        return "local_newer"
    return None


async def containers_of(client: EngineClient, selector: Selector) -> list[ContainerSummary]:
    """List the containers the selector names, in any state, sorted by name.

    The Engine's filters only narrow the list; each row is matched again.
    """
    match selector:
        case ContainerTarget(names=names):
            rows = [row for _, row in await find_containers(client, names) if row is not None]
            if not rows:
                raise RunFailed("target_missing", TARGET_MISSING)
        case LabelsTarget(labels=terms):
            listed = await client.containers.list(
                all=True, filters={"label": [term_text(term) for term in terms]}
            )
            rows = [
                row
                for row in listed
                if row.labels_truncated
                or matches(selector, name=display_name(row.names, row.id), labels=row.labels)
            ]
        case ContainerPatternTarget():
            rows = await match_containers(client, selector)
        case _:
            raise RunFailed("selector_invalid", "The automation's target is not valid.")
    return sorted(rows, key=lambda row: display_name(row.names, row.id))


async def may_read(authoriser: Authoriser, principal: Principal, key: ResourceKey) -> bool:
    try:
        await authoriser.require_access(principal, key, "read")
    except (PermissionDenied, ResourceNotFound, ObjectTooLarge):
        return False
    return True


async def readable_ids(
    principal: Principal,
    environment_id: int,
    rows: Sequence[ContainerSummary],
    authoriser: Authoriser,
) -> set[str]:
    """Return the ids of the rows the viewer can read.

    A row whose listing labels were cut is judged on the labels of its own inspection, since
    the cut ones may be the labels that decide.
    """
    whole = [row for row in rows if not row.labels_truncated]
    visible = await authoriser.filter_visible(
        principal, [ResourceRef(environment_id, "container", row.id, row.labels) for row in whole]
    )
    found = {ref.resource_id for ref in visible}
    for row in rows:
        if row.labels_truncated:
            try:
                await authoriser.require_access(
                    principal, ResourceKey(environment_id, "container", row.id), "read"
                )
            except (PermissionDenied, ResourceNotFound, ObjectTooLarge):
                continue
            found.add(row.id)
    return found
