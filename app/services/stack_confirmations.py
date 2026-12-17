"""What a redeploy, restart, remove or forget of a Compose stack would touch, named beforehand."""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from app.auth.errors import PermissionDenied, ResourceNotFound, SelfProtected, ValidationFailed
from app.auth.principal import Principal
from app.compose_cli.errors import ComposeCommandFailed, ComposeError
from app.compose_cli.parsers import ResolvedProject
from app.db.repositories.environment_tls import EnvironmentTlsRepository
from app.db.repositories.resource_control import ResourceControlRepository
from app.db.repositories.stack import StackRepository, StoredStack
from app.docker_engine.client import EngineClient
from app.docker_engine.models import ContainerSummary, Volume
from app.self_identity import SelfIdentitySource, no_identity
from app.services.access import ResourceKey, canonical_stack_key
from app.services.authorisation import Authoriser
from app.services.compose_setup import ComposeRuntime, ComposeStatus, build_target
from app.services.environment_pass import EnvironmentPass
from app.services.guards import require_administrator
from app.services.host_objects import permitted_container_ids
from app.services.object_inspector import (
    EngineObjectInspector,
    EnvironmentUnavailable,
    ObjectTooLarge,
)
from app.services.stack_build_plan import StoredContexts, plan_builds, services_with_build
from app.services.stack_builds import BuildAdmission
from app.services.stack_collisions import NOT_CHECKED, CollisionChecker
from app.services.stack_deploy import (
    BUILD_ADMINISTRATOR_ONLY,
    CONFIG_SLOT_WAIT_SECONDS,
    StackError,
    StackRejected,
    compose_to_stack_error,
    file_secret_values,
    hide_keys,
    in_project,
    make_scrubber,
    secret_env_keys,
)
from app.services.stack_document import ComposeDocumentRejected, precheck
from app.services.stack_gate import StackGate
from app.services.stack_inputs import StackInputs
from app.services.stack_projects import (
    MAX_SHOWN_CONTAINERS,
    SERVICE_LABEL,
    declared_services,
    entry_of,
    labelled_networks,
    read_project_containers,
    row_of,
)
from app.services.stack_restrictions import scan
from app.services.stack_views import (
    BuildSummary,
    ContainerEntry,
    ForgetConfirmation,
    RedeployConfirmation,
    RemoveConfirmation,
    RemoveVolume,
    VolumePlan,
    containers_digest,
    networks_digest,
    volumes_digest,
)

VOLUME_REASON_FOREIGN: Final = "It does not belong to this stack."
VOLUME_REASON_CONTROLLED: Final = "It has its own access control."
VOLUME_REASON_IN_USE: Final = "A container outside this stack uses it."
VOLUME_REASON_SELF: Final = "The container dockmin runs in has it mounted."


@dataclass(frozen=True, slots=True)
class RestartConfirmation:
    """What a restart names before it runs; `expected_containers` binds the POST to it.

    `services` and `containers` are those the viewer may see among the running services;
    `hidden_containers` counts the rest and `unwritable_containers` those the viewer may not
    change, which a standard user's restart is refused for. No `services` means nothing runs.
    """

    environment_id: int
    environment_name: str
    stack: str
    services: tuple[str, ...]
    containers: tuple[ContainerEntry, ...]
    hidden_containers: int
    more_containers: int
    expected_containers: str
    compose: ComposeStatus
    unwritable_containers: int = 0


@dataclass(frozen=True, slots=True)
class StoredModel:
    """A stored file resolved with `config`, its secret values and the directory it was read in."""

    resolved: ResolvedProject
    secrets: frozenset[str]
    directory: str


class StackConfirmations:
    """Names what an operation on a stack touches, for a caller who may run it."""

    def __init__(
        self,
        *,
        authoriser: Authoriser,
        inspector: EngineObjectInspector,
        gate: StackGate,
        inputs: StackInputs,
        control_repo: ResourceControlRepository,
        stacks: StackRepository,
        runtime: ComposeRuntime,
        tls: EnvironmentTlsRepository,
        self_identity: SelfIdentitySource | None = None,
    ) -> None:
        self._authoriser = authoriser
        self._inspector = inspector
        self._hosts = inspector.hosts
        self._gate = gate
        self._inputs = inputs
        self._control_repo = control_repo
        self._stacks = stacks
        self._runtime = runtime
        self._tls = tls
        self._self_identity = self_identity or no_identity
        self._collisions = CollisionChecker(authoriser=authoriser, inspector=inspector)

    async def redeploy_confirmation(
        self,
        actor: Principal,
        environment_id: int,
        name: str,
        *,
        check_collisions: bool = False,
    ) -> RedeployConfirmation:
        """Name the containers a redeploy may recreate and the orphans it may remove.

        With `check_collisions` the stored file is resolved with `config` and its container names
        and published ports are compared with the host. `conflicts` then holds what a running
        container already holds, as (Compose path, sentence), which the redeploy itself would
        refuse; `warnings` holds the rest, including a stored file that could not be checked.
        """
        environment_id, stack = await self._gate.reach_stack(actor, environment_id, name, "write")
        environment = await self._hosts.environment(environment_id)
        client = await self._hosts.client(environment_id)
        key = canonical_stack_key(name)
        project = [c for c in await read_project_containers(client) if in_project(c.labels, key)]
        self._require_not_self(environment_id, name, project)
        permitted = await permitted_container_ids(self._authoriser, actor, environment_id, project)
        unwritable = await self._unwritable(actor, environment_id, project)
        declared = await asyncio.to_thread(declared_services, stack.compose_file)
        orphans = [c for c in project if c.labels.get(SERVICE_LABEL) not in declared]
        shown = [c for c in project if c.id in permitted]
        shown_orphans = [c for c in orphans if c.id in permitted]
        conflicts: tuple[tuple[str, str], ...] = ()
        warnings: tuple[str, ...] = ()
        building = bool(await services_with_build(stack.compose_file))
        model = (
            await self._stored_model_or_none(actor, stack) if check_collisions or building else None
        )
        if check_collisions:
            conflicts, warnings = await self._stored_collisions(
                actor, environment_id, stack, client, model
            )
        builds, expected_builds, refused = await self._stored_builds(actor, stack, client, model)
        return RedeployConfirmation(
            environment_id=environment_id,
            environment_name=environment.name,
            stack=name,
            expected_file_digest=stack.compose_file_digest,
            expected_inputs_digest=stack.inputs_digest or "",
            expected_containers=containers_digest([c.id for c in project]),
            containers=tuple(entry_of(c) for c in shown[:MAX_SHOWN_CONTAINERS]),
            hidden_containers=len(project) - len(shown),
            orphans=tuple(entry_of(c) for c in shown_orphans[:MAX_SHOWN_CONTAINERS]),
            hidden_orphans=len(orphans) - len(shown_orphans),
            changed_since_deploy=row_of(stack).changed_since_deploy,
            compose=self._runtime.status(),
            unwritable_containers=unwritable,
            more_containers=max(len(shown) - MAX_SHOWN_CONTAINERS, 0),
            more_orphans=max(len(shown_orphans) - MAX_SHOWN_CONTAINERS, 0),
            conflicts=(*conflicts, *refused),
            warnings=warnings,
            builds=builds,
            expected_builds=expected_builds,
        )

    async def restart_confirmation(
        self, actor: Principal, environment_id: int, name: str
    ) -> RestartConfirmation:
        """Name the running services a restart stops and starts, and their containers."""
        environment_id, stack = await self._gate.reach_stack(actor, environment_id, name, "write")
        environment = await self._hosts.environment(environment_id)
        client = await self._hosts.client(environment_id)
        key = canonical_stack_key(name)
        project = [c for c in await read_project_containers(client) if in_project(c.labels, key)]
        self._require_not_self(environment_id, name, project)
        permitted = await permitted_container_ids(self._authoriser, actor, environment_id, project)
        unwritable = await self._unwritable(actor, environment_id, project)
        running = {c.labels.get(SERVICE_LABEL) for c in project if c.state == "running"}
        affected = [c for c in project if c.labels.get(SERVICE_LABEL) in running]
        shown = [c for c in affected if c.id in permitted]
        return RestartConfirmation(
            environment_id=environment_id,
            environment_name=environment.name,
            stack=stack.name,
            services=tuple(
                sorted({service for c in shown if (service := c.labels.get(SERVICE_LABEL))})
            ),
            containers=tuple(entry_of(c) for c in shown[:MAX_SHOWN_CONTAINERS]),
            hidden_containers=len(affected) - len(shown),
            more_containers=max(len(shown) - MAX_SHOWN_CONTAINERS, 0),
            expected_containers=containers_digest([c.id for c in project]),
            compose=self._runtime.status(),
            unwritable_containers=unwritable,
        )

    async def _stored_model_or_none(
        self, actor: Principal, stack: StoredStack
    ) -> StoredModel | None:
        try:
            return await self._stored_model(actor, stack)
        except (StackError, ValidationFailed):
            return None

    async def _stored_collisions(
        self,
        actor: Principal,
        environment_id: EnvironmentPass,
        stack: StoredStack,
        client: EngineClient,
        model: StoredModel | None,
    ) -> tuple[tuple[tuple[str, str], ...], tuple[str, ...]]:
        if model is None:
            return (), (NOT_CHECKED,)
        report = await self._collisions.compose(
            actor,
            environment_id,
            client,
            project=stack.name,
            services=model.resolved.services,
            scrubber=await make_scrubber(model.secrets),
        )
        return tuple(report.fields.items()), report.warnings

    async def _stored_builds(
        self,
        actor: Principal,
        stack: StoredStack,
        client: EngineClient,
        model: StoredModel | None,
    ) -> tuple[tuple[BuildSummary, ...], str, tuple[tuple[str, str], ...]]:
        """Name the services the stored file builds, with the digest that binds a redeploy to them.

        The third item holds what stops a redeploy, by Compose path: a build a standard user may
        not deploy, a file that could not be resolved, or a plan that is refused.
        """
        named = await services_with_build(stack.compose_file)
        if not named:
            return (), "", ()
        where = f"services.{named[0]}.build"
        if not actor.is_administrator:
            return (), "", ((where, BUILD_ADMINISTRATOR_ONLY),)
        if model is None:
            return (), "", ((where, "The stored file could not be resolved to name its builds."),)
        contexts = StoredContexts(self._stacks.contexts, stack.id)
        planned = await plan_builds(
            model.resolved.services,
            project=stack.name,
            admission=BuildAdmission(frozenset(await contexts.digests()), model.directory),
            contexts=contexts,
            client=client,
            rebuild=False,
            allow_build=True,
        )
        if planned.refusals:
            return (), "", tuple(planned.refusals.items())
        summaries = tuple(
            BuildSummary(plan.service, plan.tag, plan.context, plan.bases, plan.reuse)
            for plan in planned.plans
        )
        return summaries, planned.builds_digest, ()

    async def remove_confirmation(
        self, actor: Principal, environment_id: int, name: str, *, volumes: bool = False
    ) -> RemoveConfirmation:
        """Name what a remove takes away; the volumes page also checks each volume."""
        environment_id, stack = await self._gate.reach_stack(actor, environment_id, name, "write")
        environment = await self._hosts.environment(environment_id)
        client = await self._hosts.client(environment_id)
        key = canonical_stack_key(name)
        project = [c for c in await read_project_containers(client) if in_project(c.labels, key)]
        self._require_not_self(environment_id, name, project)
        permitted = await permitted_container_ids(self._authoriser, actor, environment_id, project)
        unwritable = await self._unwritable(actor, environment_id, project)
        declared = await asyncio.to_thread(declared_services, stack.compose_file)
        members = [c for c in project if c.labels.get(SERVICE_LABEL) in declared]
        orphans = [c for c in project if c.labels.get(SERVICE_LABEL) not in declared]
        shown = [c for c in members if c.id in permitted]
        shown_orphans = [c for c in orphans if c.id in permitted]
        project_networks = [n for n in await labelled_networks(client) if in_project(n.labels, key)]
        networks = tuple(sorted(n.name for n in project_networks))
        plan = VolumePlan((), (), volumes_digest(()), 0)
        if volumes:
            plan = await self.plan_volumes(actor, environment_id, stack, client=client)
        return RemoveConfirmation(
            environment_id=environment_id,
            environment_name=environment.name,
            stack=name,
            containers=tuple(entry_of(c) for c in shown[:MAX_SHOWN_CONTAINERS]),
            hidden_containers=len(members) - len(shown),
            networks=networks,
            volumes=plan.volumes,
            expected_volumes=plan.digest,
            cannot_change=plan.cannot_change,
            stack_id=stack.id,
            expected_containers=containers_digest([c.id for c in project]),
            expected_networks=networks_digest([n.id for n in project_networks]),
            compose=self._runtime.status(),
            unwritable_containers=unwritable,
            more_containers=max(len(shown) - MAX_SHOWN_CONTAINERS, 0),
            orphans=tuple(entry_of(c) for c in shown_orphans[:MAX_SHOWN_CONTAINERS]),
            hidden_orphans=len(orphans) - len(shown_orphans),
            more_orphans=max(len(shown_orphans) - MAX_SHOWN_CONTAINERS, 0),
        )

    async def forget_confirmation(
        self, actor: Principal, environment_id: int, name: str
    ) -> ForgetConfirmation:
        """Describe what forgetting leaves behind; administrators only."""
        environment_id, stack = await self._gate.reach_stack(actor, environment_id, name, "write")
        require_administrator(actor)
        environment = await self._hosts.environment(environment_id)
        key = canonical_stack_key(name)
        try:
            client = await self._hosts.client(environment_id)
            count = sum(
                1 for c in await read_project_containers(client) if in_project(c.labels, key)
            )
        except (EnvironmentUnavailable, ObjectTooLarge):
            count = 0
        return ForgetConfirmation(
            environment_id, environment.name, stack.name, count, stack.id, self._runtime.status()
        )

    def _require_not_self(
        self, environment_id: int, name: str, project: Sequence[ContainerSummary]
    ) -> None:
        identity = self._self_identity()
        if identity.protects_stack(environment_id, name) or any(
            identity.protects_container(container.id) for container in project
        ):
            raise SelfProtected.stack(name)

    async def _unwritable(
        self, actor: Principal, environment_id: int, containers: Sequence[ContainerSummary]
    ) -> int:
        if actor.is_administrator:
            return 0
        writable = await permitted_container_ids(
            self._authoriser, actor, environment_id, containers, "write"
        )
        return sum(1 for c in containers if c.id not in writable)

    async def plan_volumes(
        self,
        actor: Principal,
        environment_id: EnvironmentPass,
        stack: StoredStack,
        *,
        client: EngineClient,
    ) -> VolumePlan:
        """Classify the project's volumes for a remove with volumes.

        A volume is deleted only when it exists, carries this project's label and has no control
        of its own; a standard user also needs write on it. Runs `config` against the stored file.
        """
        key = canonical_stack_key(stack.name)
        resolved = (await self._stored_model(actor, stack)).resolved
        entries: list[RemoveVolume] = []
        for volume_name in scan(resolved, default_runtime=None).project_volumes:
            try:
                volume = await self._inspector.volume(environment_id, volume_name)
            except ResourceNotFound:
                continue
            except ObjectTooLarge:
                entries.append(RemoveVolume(volume_name, "", False, False, VOLUME_REASON_FOREIGN))
                continue
            entries.append(await self._classify(actor, stack, volume, key))
        entries.sort(key=lambda entry: entry.name)
        names = tuple(entry.name for entry in entries if entry.delete)
        return VolumePlan(
            tuple(entries),
            names,
            volumes_digest(names),
            sum(1 for entry in entries if entry.delete and not entry.writable),
        )

    async def _stored_model(self, actor: Principal, stack: StoredStack) -> StoredModel:
        """Resolve the stored file and variables with `config`; return it with the secret values."""
        cli = await self._inputs.ready()
        environment = await self._hosts.environment(stack.environment_id)
        values = await self._inputs.variable_set(stack, None)
        target = await build_target(environment, self._tls)
        companions = await self._inputs.stored_files(stack)
        builds = await self._inputs.build_check(stack)
        try:
            uses = await asyncio.to_thread(
                precheck, stack.compose_file, kind=stack.kind, files=companions, builds=builds
            )
        except ComposeDocumentRejected as rejected:
            raise StackRejected(rejected.fields, rejected.reason, lines=rejected.lines) from None
        secrets = values.secrets | file_secret_values(companions, uses)
        async with self._inputs.scratch(
            stack.name, stack.compose_file, kind=stack.kind, files=companions, builds=builds
        ) as project:
            scrubber = await make_scrubber(secrets)
            try:
                async with cli.invocation(project, target, values.values, scrubber) as run:
                    resolved = await run.config(slot_wait=CONFIG_SLOT_WAIT_SECONDS)
                return StoredModel(
                    hide_keys(resolved, secret_env_keys(companions, uses)),
                    secrets,
                    project.directory.as_posix(),
                )
            except ComposeCommandFailed as error:
                raise StackRejected(
                    {"compose_file": "Docker Compose rejected the stored file."},
                    "invalid_compose",
                    stderr=error.stderr if actor.is_administrator else "",
                ) from None
            except ComposeError as error:
                raise compose_to_stack_error(error) from None

    async def _classify(
        self, actor: Principal, stack: StoredStack, volume: Volume, key: str
    ) -> RemoveVolume:
        reason: str | None = None
        protected = self._self_identity().protects_volume(stack.environment_id, volume.name)
        if not in_project(volume.labels, key) and not (protected and actor.is_administrator):
            reason = VOLUME_REASON_FOREIGN
        elif protected:
            reason = VOLUME_REASON_SELF if actor.is_administrator else VOLUME_REASON_IN_USE
        elif await self._has_control(stack.environment_id, volume.name):
            reason = VOLUME_REASON_CONTROLLED
        writable = True
        if reason is None and not actor.is_administrator:
            try:
                await self._authoriser.require_access(
                    actor, ResourceKey(stack.environment_id, "volume", volume.name), "write"
                )
            except (ResourceNotFound, PermissionDenied):
                writable = False
        return RemoveVolume(volume.name, volume.driver, reason is None, writable, reason)

    async def _has_control(self, environment_id: int, volume_name: str) -> bool:
        return await self._control_repo.get_for(environment_id, "volume", volume_name) is not None
