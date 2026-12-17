"""Stack listings: managed stacks, the names behind links, and unmanaged Compose projects."""

from collections.abc import Iterable, Mapping, Sequence
from typing import Final, Literal

from app.auth.errors import ResourceNotFound
from app.auth.principal import Principal
from app.db.repositories.pagination import CursorPosition, decode_cursor, encode_cursor
from app.db.repositories.stack import StackKind, StackListRepository, StackRepository, StackSummary
from app.db.repositories.stack_dismissal import StackDismissalRepository, StoredDismissal
from app.docker_engine.models import ContainerSummary, Network, Volume
from app.services.access import COMPOSE_PROJECT_LABEL, canonical_stack_key
from app.services.authorisation import Authoriser
from app.services.compose_setup import ComposeRuntime
from app.services.containers import display_name
from app.services.environment_pass import EnvironmentPass
from app.services.guards import require_administrator
from app.services.host_objects import check_limit
from app.services.list_order import ListOrder, Ordering, text_key
from app.services.object_inspector import (
    EngineObjectInspector,
    EnvironmentUnavailable,
    ObjectTooLarge,
)
from app.services.stack_common import concurrent
from app.services.stack_dismissal_views import (
    DISMISSIBLE_NAME,
    compose_members,
    dismissal_view,
    leftover_objects,
    leftover_volumes,
    members_digest,
)
from app.services.stack_document import STACK_NAME
from app.services.stack_projects import (
    MAX_NAME_CHARS,
    MAX_SHOWN_CONTAINERS,
    SERVICE_LABEL,
    labelled_networks,
    labelled_volumes,
    read_project_containers,
    row_of,
)
from app.services.stack_views import ManagedStackName, StackPage, UnmanagedProject
from app.services.swarm_stacks import NAMESPACE_ROUTE

DEFAULT_PAGE_SIZE: Final = 25
LIST_ORDER: Final = ListOrder[StackSummary](
    default="name",
    keys={"name": text_key(lambda s: s.name)},
    name=lambda s: s.name,
    row_id=lambda s: s.id,
    entry_id=lambda s: str(s.id),
)
MAX_UNMANAGED: Final = 200
MAX_UNMANAGED_SERVICES: Final = 200
type _Listing = Literal["all", "active", "dismissed"]


def _project_key(labels: Mapping[str, str]) -> str | None:
    value = labels.get(COMPOSE_PROJECT_LABEL)
    return canonical_stack_key(value) if value else None


def _by_key(containers: Iterable[ContainerSummary]) -> dict[str, list[ContainerSummary]]:
    grouped: dict[str, list[ContainerSummary]] = {}
    for container in containers:
        key = _project_key(container.labels)
        if key is not None:
            grouped.setdefault(key, []).append(container)
    return grouped


def _by_project[T: (Network, Volume)](
    objects: Sequence[T], managed: set[str]
) -> dict[str, list[T]]:
    grouped: dict[str, list[T]] = {}
    for item in objects:
        key = _project_key(item.labels)
        if key is not None and key not in managed:
            grouped.setdefault(key, []).append(item)
    return grouped


def _unmanaged_project(
    key: str,
    members: Sequence[ContainerSummary],
    networks: Sequence[Network],
    volumes: Sequence[Volume],
    stored: StoredDismissal | None,
) -> UnmanagedProject:
    names = sorted(display_name(c.names, c.id)[:MAX_NAME_CHARS] for c in members)
    held = compose_members(members, volumes, networks)
    return UnmanagedProject(
        name=key,
        containers=len(members),
        running=sum(1 for c in members if c.state == "running"),
        services=tuple(
            sorted({s[:MAX_NAME_CHARS] for c in members if (s := c.labels.get(SERVICE_LABEL))})
        )[:MAX_UNMANAGED_SERVICES],
        adoptable=STACK_NAME.fullmatch(key) is not None,
        container_names=tuple(names[:MAX_SHOWN_CONTAINERS]),
        networks=len(networks),
        volumes=len(volumes),
        leftovers_only=not members,
        leftover_volumes=leftover_volumes(volumes),
        leftover_networks=leftover_objects(networks),
        objects_digest=members_digest(held.tokens),
        dismissible=DISMISSIBLE_NAME.fullmatch(key) is not None,
        dismissal=dismissal_view(stored, held),
    )


def _covered(project: UnmanagedProject) -> bool:
    return project.dismissal is not None and project.dismissal.applies


class StackListQueries:
    """Lists stacks through the authoriser, and unmanaged projects for administrators."""

    def __init__(
        self,
        *,
        authoriser: Authoriser,
        inspector: EngineObjectInspector,
        stacks: StackRepository,
        listing: StackListRepository,
        dismissals: StackDismissalRepository,
        runtime: ComposeRuntime,
    ) -> None:
        self._authoriser = authoriser
        self._hosts = inspector.hosts
        self._stacks = stacks
        self._listing = listing
        self._dismissals = dismissals
        self._runtime = runtime

    async def page(
        self,
        actor: Principal,
        environment_id: int,
        *,
        limit: int = DEFAULT_PAGE_SIZE,
        cursor: str | None = None,
        q: str | None = None,
        include_unmanaged: bool = True,
        show_dismissed: bool = False,
        sort: str | None = None,
        direction: str | None = None,
        live: bool = True,
    ) -> StackPage:
        """List the stacks the caller may see, by name unless `sort` says otherwise.

        With `live`, each row also carries the status its containers on the host show.
        Administrators also get the unmanaged projects found on the host, unless
        `include_unmanaged` is false. The host is read only for either. A dismissal hides its
        project from that list; with `show_dismissed` the list holds only the dismissed projects.
        ValidationFailed keyed `cursor`, `limit`, `sort` or `dir` for a bad page request.
        """
        environment_id = await self._authoriser.require_environment(actor, environment_id)
        environment = await self._hosts.environment(environment_id)
        limit = check_limit(limit)
        ordering = Ordering.resolve(LIST_ORDER, sort, direction)
        position = ordering.position(cursor)
        needle = (q or "").strip().casefold()[:MAX_NAME_CHARS] or None
        visible = None
        if not actor.is_administrator:
            visibility = await self._authoriser.resolve_visibility(actor, environment_id, "stack")
            visible = visibility.sql_filter("s.name", "s.environment_id")
        page = await self._listing.page(
            environment_id,
            limit=limit,
            cursor=None
            if position is None
            else encode_cursor(CursorPosition(str(position.value), position.row_id)),
            name_contains=needle,
            visible=visible,
            kind="compose",
            descending=ordering.descending,
        )
        next_cursor = None
        if page.next_cursor is not None:
            last = decode_cursor(page.next_cursor)
            next_cursor = ordering.encode(
                str(last.sort_value), last.row_id, str(last.sort_value).casefold()
            )
        want_unmanaged = (
            include_unmanaged and actor.is_administrator and cursor is None and needle is None
        )
        containers: list[ContainerSummary] | None = None
        unavailable = False
        if want_unmanaged or (live and page.items):
            try:
                containers = await read_project_containers(await self._hosts.client(environment_id))
            except (EnvironmentUnavailable, ObjectTooLarge):
                unavailable = want_unmanaged
        grouped = _by_key(containers or ())
        items = tuple(
            row_of(
                item,
                None
                if containers is None or not live
                else grouped.get(canonical_stack_key(item.name), ()),
            )
            for item in page.items
        )
        unmanaged: tuple[UnmanagedProject, ...] = ()
        dismissed_hidden = 0
        if want_unmanaged and containers is not None:
            try:
                unmanaged, dismissed_hidden = await self._unmanaged(
                    environment_id, "dismissed" if show_dismissed else "active", containers
                )
            except (EnvironmentUnavailable, ObjectTooLarge):
                unavailable = True
        return StackPage(
            environment_id=environment_id,
            environment_name=environment.name,
            items=items,
            next_cursor=next_cursor,
            unmanaged=unmanaged,
            unmanaged_unavailable=unavailable,
            can_create=await self._authoriser.may_create(actor, environment_id),
            visible_count=len(items) if cursor is None and page.next_cursor is None else None,
            compose=self._runtime.status(),
            dismissed_hidden=dismissed_hidden,
            show_dismissed=show_dismissed,
        )

    async def managed_names(
        self,
        actor: Principal,
        environment_id: int,
        *,
        kind: StackKind | None = None,
        q: str | None = None,
        prefix: str | None = None,
        limit: int = DEFAULT_PAGE_SIZE,
    ) -> tuple[ManagedStackName, ...]:
        """List the managed stacks the caller may read, by name, from the database alone.

        `kind` restricts the list to one kind, `q` to names containing the text and `prefix` to
        names starting with it. Nothing is read from the host. ResourceNotFound when the caller
        may not see the environment.
        """
        await self._authoriser.require_environment(actor, environment_id)
        await self._hosts.environment(environment_id)
        visible = None
        if not actor.is_administrator:
            visibility = await self._authoriser.resolve_visibility(actor, environment_id, "stack")
            visible = visibility.sql_filter("s.name", "s.environment_id")
        needle = (q or "").strip().casefold()[:MAX_NAME_CHARS] or None
        start = (prefix or "").strip().casefold()[:MAX_NAME_CHARS] or None
        page = await self._listing.page(
            environment_id,
            limit=check_limit(limit),
            name_contains=needle,
            name_prefix=start,
            visible=visible,
            kind=kind,
        )
        return tuple(ManagedStackName(item.name, item.kind) for item in page.items)

    async def managed_stacks(
        self, actor: Principal, environment_id: int, names: Iterable[str]
    ) -> dict[str, tuple[str, StackKind]]:
        """Map each name that is a managed stack the caller may read to its name and kind.

        Names compare ignoring ASCII case. An environment the caller may not see maps nothing.
        """
        try:
            await self._authoriser.require_environment(actor, environment_id)
        except ResourceNotFound:
            return {}
        visible = None
        if not actor.is_administrator:
            visibility = await self._authoriser.resolve_visibility(actor, environment_id, "stack")
            visible = visibility.sql_filter("s.name", "s.environment_id")
        return await self._listing.kinds_folded(environment_id, names, visible)

    async def stack_links(
        self, actor: Principal, environment_id: int, refs: Iterable[tuple[StackKind, str]]
    ) -> dict[str, str]:
        """Map `kind:name` of each stack whose page the caller may open to the name it is opened by.

        A Compose project has a page once it is a managed stack; a Swarm namespace has one on a
        Swarm environment. Nothing is read from the host, and an environment the caller may not see
        links nothing.
        """
        wanted = {f"{kind}:{name}": (kind, name) for kind, name in refs}
        if not wanted:
            return {}
        try:
            await self._authoriser.require_environment(actor, environment_id)
            environment = await self._hosts.environment(environment_id)
        except ResourceNotFound:
            return {}
        visibility = None
        if not actor.is_administrator:
            visibility = await self._authoriser.resolve_visibility(actor, environment_id, "stack")
        links: dict[str, str] = {}
        compose = [name for kind, name in wanted.values() if kind == "compose"]
        if compose:
            visible = (
                None if visibility is None else visibility.sql_filter("s.name", "s.environment_id")
            )
            found = await self._listing.kinds_folded(environment_id, compose, visible)
            for key, (kind, name) in wanted.items():
                match = found.get(name) if kind == "compose" else None
                if match is not None and match[1] == "compose":
                    links[key] = match[0]
        if environment.type == "swarm":
            for key, (kind, name) in wanted.items():
                if kind != "swarm" or NAMESPACE_ROUTE.fullmatch(name) is None:
                    continue
                if visibility is None or visibility.permits(name, {}):
                    links[key] = name
        return links

    async def unmanaged(
        self, actor: Principal, environment_id: int
    ) -> tuple[UnmanagedProject, ...]:
        """List the Compose projects on the host that no stack covers; administrators only.

        Dismissed projects are listed too, each with its dismissal.
        """
        environment_id = await self._authoriser.require_environment(actor, environment_id)
        require_administrator(actor)
        await self._hosts.environment(environment_id)
        return (await self._unmanaged(environment_id, "all"))[0]

    async def undismissed_unmanaged(
        self, actor: Principal, environment_id: int
    ) -> tuple[tuple[UnmanagedProject, ...], int]:
        """List the unmanaged projects no dismissal covers, capped, and count those one covers.

        Administrators only.
        """
        environment_id = await self._authoriser.require_environment(actor, environment_id)
        require_administrator(actor)
        await self._hosts.environment(environment_id)
        return await self._unmanaged(environment_id, "active")

    async def adopt_context(
        self, actor: Principal, environment_id: int, project: str
    ) -> UnmanagedProject:
        """Return the unmanaged project to adopt; ResourceNotFound when the host has no such one."""
        key = canonical_stack_key(project)
        for found in await self.unmanaged(actor, environment_id):
            if found.name == key:
                return found
        raise ResourceNotFound("not found")

    async def _unmanaged(
        self,
        environment_id: EnvironmentPass,
        listing: _Listing,
        containers: Sequence[ContainerSummary] | None = None,
    ) -> tuple[tuple[UnmanagedProject, ...], int]:
        """Return the projects of the listing, capped, and how many a dismissal covers.

        `containers` is the host's Compose-labelled container list when already read.
        """
        client = await self._hosts.client(environment_id)
        names = await self._stacks.names(environment_id, kind="compose")
        managed = {canonical_stack_key(name) for name in names}
        stored = {
            held.project_key: held
            for held in await self._dismissals.dismissals(environment_id, "compose")
        }
        async with concurrent() as group:
            containers_read = (
                None
                if containers is not None
                else group.create_task(read_project_containers(client))
            )
            networks_read = group.create_task(labelled_networks(client))
            volumes_read = group.create_task(labelled_volumes(client))
        listed = containers if containers_read is None else containers_read.result()
        grouped = {
            key: members for key, members in _by_key(listed or ()).items() if key not in managed
        }
        networks = _by_project(networks_read.result(), managed)
        volumes = _by_project(volumes_read.result(), managed)
        projects = [
            _unmanaged_project(
                key,
                grouped.get(key, []),
                networks.get(key, []),
                volumes.get(key, []),
                stored.get(key),
            )
            for key in sorted({*grouped, *networks, *volumes})
        ]
        covered = sum(1 for project in projects if _covered(project))
        match listing:
            case "active":
                projects = [project for project in projects if not _covered(project)]
            case "dismissed":
                projects = [project for project in projects if _covered(project)]
        return tuple(projects[:MAX_UNMANAGED]), covered
