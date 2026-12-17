"""One Compose stack's pages: its detail, files, Git source, editor and access panel."""

import asyncio
from collections.abc import Mapping, Sequence

from app.auth.errors import ResourceNotFound
from app.auth.principal import Principal
from app.db.repositories.stack import StackRepository, StoredStack
from app.db.repositories.stack_git_source import StackGitSourceRepository
from app.db.repositories.team import TeamRepository
from app.db.repositories.user import UserRepository
from app.docker_engine.errors import EngineError
from app.docker_engine.models import ContainerSummary
from app.services.access import ResourceKey, canonical_stack_key
from app.services.authorisation import Authoriser
from app.services.compose_setup import ComposeRuntime
from app.services.container_health import read_health
from app.services.containers import AccessPanel, build_access_panel
from app.services.environment_pass import EnvironmentPass
from app.services.git_authority import setter_role
from app.services.grantees import GranteeDirectory
from app.services.guards import require_administrator
from app.services.host_objects import permitted_container_ids
from app.services.network_joiners import StaleNetwork, stale_networks
from app.services.object_inspector import (
    EngineObjectInspector,
    EnvironmentUnavailable,
    ObjectTooLarge,
)
from app.services.object_locks import ObjectBusy, ObjectLockRegistry
from app.services.resource_controls import ResourceControlService
from app.services.stack_common import declared_service_images
from app.services.stack_context_views import context_views
from app.services.stack_deploy import in_project
from app.services.stack_document import FILE_NAME
from app.services.stack_file_views import file_views
from app.services.stack_gate import StackGate
from app.services.stack_projects import (
    MAX_SHOWN_CONTAINERS,
    SERVICE_LABEL,
    declared_services,
    entry_of,
    read_project_containers,
    row_of,
    stack_key,
)
from app.services.stack_views import (
    CreateContext,
    FileForm,
    FileRemoveConfirmation,
    FilesPanel,
    FileView,
    GitSourceView,
    ServiceView,
    StackDetail,
    StackEdit,
    variable_views,
)


class StackDetailQueries:
    """Describes one stack to a caller the gate lets reach it."""

    def __init__(
        self,
        *,
        authoriser: Authoriser,
        inspector: EngineObjectInspector,
        gate: StackGate,
        controls: ResourceControlService,
        stacks: StackRepository,
        users: UserRepository,
        teams: TeamRepository,
        runtime: ComposeRuntime,
        locks: ObjectLockRegistry,
        git_sources: StackGitSourceRepository | None = None,
    ) -> None:
        self._authoriser = authoriser
        self._hosts = inspector.hosts
        self._gate = gate
        self._controls = controls
        self._stacks = stacks
        self._users = users
        self.grantees = GranteeDirectory(users, teams)
        self._runtime = runtime
        self._locks = locks
        self._git_sources = git_sources

    async def detail(
        self, actor: Principal, environment_id: int, name: str, *, open_masks: bool = False
    ) -> StackDetail:
        """Return a stack's detail for a reader: file, variable names, services and containers.

        Secret values are opened only when `open_masks` is set and the reader is an
        administrator, and then only to build each secret's mask.
        """
        environment_id, stack = await self._gate.reach_stack(actor, environment_id, name, "read")
        environment = await self._hosts.environment(environment_id)
        variables = await variable_views(self._stacks, stack.id, actor, open_masks=open_masks)
        declared = await asyncio.to_thread(declared_services, stack.compose_file)
        services, hidden, available, members = await self._services(
            actor, environment_id, stack, declared
        )
        holder = self._locks.holder_of(stack_key(environment_id, name))
        can_write = await self._gate.may_write(actor, environment_id, name)
        return StackDetail(
            row=row_of(stack, members if available else None),
            stack_id=stack.id,
            compose_file=stack.compose_file,
            compose_file_digest=stack.compose_file_digest,
            deployed_file_digest=stack.deployed_file_digest,
            inputs_digest=stack.inputs_digest,
            deployed_inputs_digest=stack.deployed_inputs_digest,
            resolved_digest=stack.resolved_digest,
            variables=variables,
            services=services,
            hidden_containers=hidden,
            containers_available=available,
            can_write=can_write,
            can_manage=actor.is_administrator,
            environment_name=environment.name,
            busy=None if holder is None else self._gate.describe_busy(ObjectBusy(holder), actor),
            compose=self._runtime.status(),
            files=await file_views(self._stacks.files, stack),
            contexts=(
                await context_views(self._stacks.contexts, stack) if actor.is_administrator else ()
            ),
            git=await self._git_view(actor, stack, can_write),
        )

    async def git_source(
        self, actor: Principal, environment_id: int, name: str
    ) -> GitSourceView | None:
        """Return a stack's Git source for a reader, from stored rows only; no host is contacted."""
        stack = await self._gate.require_stack(actor, environment_id, name, "read")
        return await self._git_view(
            actor, stack, await self._gate.may_write(actor, environment_id, name)
        )

    async def _git_view(
        self, actor: Principal, stack: StoredStack, can_write: bool
    ) -> GitSourceView | None:
        if self._git_sources is None:
            return None
        source = await self._git_sources.get(stack.id)
        if source is None:
            return None
        setter = (
            None if source.set_by_user_id is None else await self._users.get(source.set_by_user_id)
        )
        return GitSourceView(
            repository=source.repository_url,
            ref_kind=source.ref_kind,
            ref=source.ref,
            compose_path=source.compose_path,
            stored_commit=source.stored_commit,
            deployed_commit=source.deployed_commit,
            last_checked_at=source.last_checked_at,
            last_check_code=source.last_check_code,
            updated_at=source.updated_at,
            pinned=source.ref_kind == "commit",
            remote_commit=source.remote_commit,
            has_token=source.has_token,
            username=source.username if can_write else None,
            set_by_role=setter_role(setter),
            set_by=setter.username if setter is not None and actor.is_administrator else None,
        )

    async def files_panel(self, actor: Principal, environment_id: int, name: str) -> FilesPanel:
        """Return the Files tab: each file with its uses, plain content shown to any reader."""
        stack = await self._gate.require_stack(actor, environment_id, name, "read")
        environment = await self._hosts.environment(environment_id)
        return FilesPanel(
            row=row_of(stack),
            environment_name=environment.name,
            inputs_digest=stack.inputs_digest or "",
            files=await file_views(self._stacks.files, stack),
            can_write=await self._gate.may_write(actor, environment_id, name),
            compose=self._runtime.status(),
        )

    async def file_form(
        self, actor: Principal, environment_id: int, name: str, file: str | None
    ) -> FileForm:
        """Return what the add page (`file` None) or the edit page of one file starts from.

        Write holders only. ResourceNotFound for a name outside the grammar or no such file.
        """
        stack = await self._gate.require_stack(actor, environment_id, name, "write")
        environment = await self._hosts.environment(environment_id)
        return FileForm(
            row=row_of(stack),
            environment_name=environment.name,
            inputs_digest=stack.inputs_digest or "",
            file=None if file is None else await self._file_of(stack, file),
            compose=self._runtime.status(),
        )

    async def file_remove_confirmation(
        self, actor: Principal, environment_id: int, name: str, file: str
    ) -> FileRemoveConfirmation:
        """Name the file a remove deletes and where it is still used; write holders only."""
        stack = await self._gate.require_stack(actor, environment_id, name, "write")
        environment = await self._hosts.environment(environment_id)
        view = await self._file_of(stack, file)
        return FileRemoveConfirmation(
            environment_id=environment_id,
            environment_name=environment.name,
            stack=stack.name,
            file=view,
            expected_inputs_digest=stack.inputs_digest or "",
            in_use=bool(view.uses),
            compose=self._runtime.status(),
        )

    async def _file_of(self, stack: StoredStack, file: str) -> FileView:
        if FILE_NAME.fullmatch(file) is None:
            raise ResourceNotFound("not found")
        found = next(
            (v for v in await file_views(self._stacks.files, stack) if v.name == file), None
        )
        if found is None:
            raise ResourceNotFound("not found")
        return found

    async def edit_context(self, actor: Principal, environment_id: int, name: str) -> StackEdit:
        """Return what the editor starts from; write holders only."""
        stack = await self._gate.require_stack(actor, environment_id, name, "write")
        environment = await self._hosts.environment(environment_id)
        return StackEdit(
            row=row_of(stack),
            compose_file=stack.compose_file,
            compose_file_digest=stack.compose_file_digest,
            inputs_digest=stack.inputs_digest or "",
            variables=await variable_views(self._stacks, stack.id, actor, open_masks=False),
            environment_name=environment.name,
            compose=self._runtime.status(),
        )

    async def create_context(self, actor: Principal, environment_id: int) -> CreateContext:
        """Describe the create form; ResourceNotFound or PermissionDenied for a non-creator."""
        await self._authoriser.require_create(actor, environment_id)
        environment = await self._hosts.environment(environment_id)
        status = self._runtime.status()
        return CreateContext(
            environment_id,
            environment.name,
            status.ready,
            status.message,
            status.required,
            status,
        )

    async def access_panel(self, actor: Principal, environment_id: int, name: str) -> AccessPanel:
        """Return the access tab's content; administrators only."""
        stack = await self._gate.require_stack(actor, environment_id, name, "read")
        require_administrator(actor)
        key = ResourceKey(environment_id, "stack", stack.name)
        control = await self._controls.get(actor, key)
        return await build_access_panel(self, key, stack.name, "", control)

    async def declared_images(
        self, actor: Principal, environment_id: int, name: str
    ) -> tuple[str, ...]:
        """List the images the stored file names outright, without running Compose.

        An image written with a variable is left out, since only Compose can resolve it. Write
        holders only.
        """
        stack = await self._gate.require_stack(actor, environment_id, name, "write")
        declared = await asyncio.to_thread(declared_service_images, stack.compose_file)
        return tuple(
            dict.fromkeys(
                image for image in declared.values() if image is not None and "$" not in image
            )
        )

    async def _stale(
        self, environment_id: EnvironmentPass, members: Sequence[ContainerSummary]
    ) -> dict[str, StaleNetwork]:
        try:
            client = await self._hosts.client(environment_id)
            return await stale_networks(client, members)
        except (EnvironmentUnavailable, EngineError):
            return {}

    async def _health(self, environment_id: EnvironmentPass) -> dict[str, str]:
        try:
            return await read_health(await self._hosts.client(environment_id))
        except (EnvironmentUnavailable, EngineError):
            return {}

    async def _services(
        self,
        actor: Principal,
        environment_id: EnvironmentPass,
        stack: StoredStack,
        declared: Mapping[str, str | None],
    ) -> tuple[tuple[ServiceView, ...], int, bool, list[ContainerSummary]]:
        key = canonical_stack_key(stack.name)
        members: list[ContainerSummary] = []
        available = True
        try:
            client = await self._hosts.client(environment_id)
            members = [
                c for c in await read_project_containers(client) if in_project(c.labels, key)
            ]
        except (EnvironmentUnavailable, ObjectTooLarge):
            available = False
        permitted = await permitted_container_ids(self._authoriser, actor, environment_id, members)
        stale, health = await asyncio.gather(
            self._stale(environment_id, [c for c in members if c.id in permitted]),
            self._health(environment_id),
        )
        by_service: dict[str, list[ContainerSummary]] = {}
        for container in members:
            by_service.setdefault(container.labels.get(SERVICE_LABEL) or "", []).append(container)
        views: list[ServiceView] = []
        for service_name in sorted({*declared, *by_service}):
            group = by_service.get(service_name, [])
            seen = [c for c in group if c.id in permitted]
            image = declared.get(service_name) or (group[0].image if group else None)
            views.append(
                ServiceView(
                    name=service_name or "(unknown)",
                    image=image,
                    declared=service_name in declared,
                    containers=tuple(
                        entry_of(c, stale, health) for c in seen[:MAX_SHOWN_CONTAINERS]
                    ),
                    hidden=len(group) - len(seen),
                )
            )
        hidden = len(members) - sum(len(v.containers) for v in views)
        return tuple(views), hidden, available, members
