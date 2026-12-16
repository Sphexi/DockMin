"""Swarm stack restart: one force update per running member service, in name order."""

import asyncio
from collections.abc import Callable, Mapping, Sequence
from contextlib import AsyncExitStack
from dataclasses import dataclass
from functools import partial
from typing import Any, Final, Literal

import anyio

from app.auth.errors import ProductError, ResourceNotFound, SelfIdentityIncomplete, SelfProtected
from app.db.engine import Database
from app.db.repositories.activity_event import DetailValue
from app.db.repositories.clocked import Clock
from app.db.repositories.stack import StackRepository
from app.docker_engine.client import EngineClient
from app.docker_engine.errors import EngineError, NotFound
from app.docker_engine.models import SwarmService
from app.scheduler.model import RunSkipped
from app.self_identity import SelfIdentitySource, no_identity
from app.services.access import is_canonical_id
from app.services.acting import Acting, AutomationAuthority
from app.services.activity import (
    ActivityRecorder,
    audited,
    current_audit,
    environment_argument,
)
from app.services.authorisation import Authoriser
from app.services.container_actions import engine_detail
from app.services.environment_pass import EnvironmentPass
from app.services.host_objects import (
    audited_client,
    audited_list_read,
    failure_reason,
    run_shielded,
    settled,
    write_settled_row,
)
from app.services.object_inspector import (
    EngineObjectInspector,
    EnvironmentUnavailable,
    ObjectTooLarge,
)
from app.services.object_locks import ObjectBusy, ObjectKey
from app.services.service_spec import forced, mode_of, replicas_of
from app.services.stack_deploy import ChangedSinceReview
from app.services.swarm import SETTLE_SECONDS, engine_failure
from app.services.swarm_gate import require_swarm_type
from app.services.swarm_service_base import migrate_legacy_networks
from app.services.swarm_service_views import ServiceGone, ServiceRefused
from app.services.swarm_stack_files import stack_key, target_name
from app.services.swarm_stacks import read_namespace

__all__ = [
    "PlannedMember",
    "StackRestartOutcome",
    "SwarmStackRestart",
    "member_kind",
]

ACTION: Final = "stack_restarted"
HOLD_ACTION: Final = "restart"
LISTED_CHARS: Final = 512

type MemberKind = Literal["restart", "job", "scaled_to_zero"]


@dataclass(frozen=True, slots=True)
class PlannedMember:
    """One service a restart will force-update, with the version the plan saw."""

    service_id: str
    name: str
    version: int


@dataclass(frozen=True, slots=True)
class StackRestartOutcome:
    """The services a restart force-updated, in the order they were sent."""

    force_updated: tuple[str, ...]


def member_kind(service: SwarmService) -> MemberKind:
    """Say whether a restart force-updates the service or leaves it alone, and why."""
    view = {"Mode": service.spec.mode}
    if mode_of(view) == "job":
        return "job"
    if replicas_of(view) == 0:
        return "scaled_to_zero"
    return "restart"


class SwarmStackRestart:
    """Force-updates the running services of a Swarm stack for an automation run."""

    def __init__(
        self,
        *,
        database: Database,
        authoriser: Authoriser,
        inspector: EngineObjectInspector,
        stacks: StackRepository,
        activity: ActivityRecorder,
        clock: Clock,
        poke: Callable[[int], None],
        self_identity: SelfIdentitySource | None = None,
    ) -> None:
        self._database = database
        self._authoriser = authoriser
        self._inspector = inspector
        self._hosts = inspector.hosts
        self._stacks = stacks
        self._activity = activity
        self._clock = clock
        self._poke = poke
        self._self_identity = self_identity or no_identity

    @audited(
        action=ACTION,
        target_type="stack",
        target_id=target_name,
        environment_id=environment_argument,
    )
    async def restart(
        self,
        actor: Acting,
        environment_id: int,
        name: str,
        *,
        members: Sequence[PlannedMember],
        note: Mapping[str, DetailValue],
    ) -> StackRestartOutcome:
        """Force-update each planned member in name order, stopping at the first refusal.

        TypeError for a caller that is not an automation run. A member set or version that
        differs from the plan is ChangedSinceReview before anything is sent; a service of the
        stack that is dockmin's own is SelfProtected, and any stack is SelfIdentityIncomplete
        while that service is unknown.
        """
        audit = current_audit()
        if not isinstance(actor, AutomationAuthority):
            audit.refuse()
            raise TypeError("a Swarm stack is restarted by an automation run only")
        if not members:
            audit.refuse()
            raise ValueError("a restart names at least one service")
        audit.detail.update(note)
        await require_swarm_type(self._hosts, environment_id)
        row = await self._stacks.get_folded(environment_id, name)
        if row is None or row.kind != "swarm":
            raise ResourceNotFound("not found")
        audit.target_id = row.name
        audit.detail.update(kind="swarm", stack_id=row.id)
        if any(not is_canonical_id("service", member.service_id) for member in members):
            raise ResourceNotFound("not found")
        key = stack_key(environment_id, row.name)
        ordered = sorted(members, key=lambda member: member.name)
        member_keys = [ObjectKey(environment_id, "service", m.service_id) for m in ordered]
        environment_id = await self._authorise(actor, key, *member_keys)
        client = await audited_client(self._hosts, environment_id)
        async with AsyncExitStack() as held:
            try:
                await held.enter_async_context(actor.hold(key, HOLD_ACTION))
                for member_key in sorted(member_keys, key=lambda each: each.object_id):
                    await held.enter_async_context(actor.hold(member_key, HOLD_ACTION))
            except (ObjectBusy, RunSkipped):
                audit.refuse()
                raise
            await self._check_plan(client, environment_id, row.name, ordered)
            sent: list[str] = []
            for member in ordered:
                await self._send(actor, client, environment_id, row.name, member, sent)
        return StackRestartOutcome(tuple(sent))

    async def _authorise(
        self, actor: AutomationAuthority, stack: ObjectKey, *members: ObjectKey
    ) -> EnvironmentPass:
        try:
            checked = await actor.authorise(stack)
            for member in members:
                await actor.authorise(member)
        except (EnvironmentUnavailable, ObjectTooLarge):
            current_audit().refuse()
            raise
        return checked

    async def _check_plan(
        self,
        client: EngineClient,
        environment_id: int,
        name: str,
        planned: Sequence[PlannedMember],
    ) -> None:
        audit = current_audit()
        namespace = await audited_list_read(
            read_namespace(client, environment_id, self._poke, name)
        )
        identity = self._self_identity()
        if identity.protects_stack(environment_id, name) or any(
            identity.protects_service(environment_id, service.id) for service in namespace.services
        ):
            unknown = identity.swarm_unknown(environment_id)
            refusal = SelfIdentityIncomplete if unknown else SelfProtected
            audit.reason = refusal.reason
            raise refusal.stack(name)
        kinds = {service.id: member_kind(service) for service in namespace.services}
        audit.detail.update(
            jobs_left=sum(kind == "job" for kind in kinds.values()),
            scaled_to_zero_left=sum(kind == "scaled_to_zero" for kind in kinds.values()),
        )
        current = {s.id: s.version.index for s in namespace.services if kinds[s.id] == "restart"}
        if current != {member.service_id: member.version for member in planned}:
            audit.reason = "changed_since_review"
            raise ChangedSinceReview

    async def _send(
        self,
        actor: AutomationAuthority,
        client: EngineClient,
        environment_id: EnvironmentPass,
        stack_name: str,
        member: PlannedMember,
        sent: list[str],
    ) -> None:
        audit = current_audit()
        label = f"service/{member.name}"
        self._inspector.forget_service(environment_id, member.service_id)
        try:
            document = await self._inspector.service_document(environment_id, member.service_id)
        except ResourceNotFound:
            audit.detail["failed_object"] = label
            audit.reason = "service_gone"
            raise ServiceGone() from None
        if document.version != member.version:
            audit.detail["failed_object"] = label
            audit.reason = "changed_since_review"
            raise ChangedSinceReview
        spec = forced(migrate_legacy_networks(document.spec))
        try:
            await run_shielded(
                partial(
                    client.swarm_services.update,
                    member.service_id,
                    spec,
                    version=document.version,
                    registry_auth=None,
                    registry_auth_from="spec",
                    rollback=False,
                ),
                partial(self._interrupted, actor, environment_id, stack_name, label, sent),
            )
        except EngineError as error:
            audit.detail["failed_object"] = label
            raise await self._failure(error, client, environment_id, member) from None
        self._inspector.forget_service(environment_id, member.service_id)
        sent.append(label)
        audit.detail.update(
            services=len(sent),
            force_updated=_listed(sent),
            force_updated_count=len(sent),
        )

    async def _failure(
        self, error: EngineError, client: EngineClient, environment_id: int, member: PlannedMember
    ) -> ProductError:
        audit = current_audit()
        if isinstance(error, NotFound):
            audit.reason = "service_gone"
            return ServiceGone()
        classified = engine_failure(error, environment_id, self._poke)
        if classified is not None:
            audit.reason = classified[0]
            return classified[1]
        try:
            fresh = await client.swarm_services.document(member.service_id)
        except NotFound:
            audit.reason = "service_gone"
            return ServiceGone()
        except EngineError:
            audit.reason = "engine_rejected"
            return ServiceRefused(engine_detail(error))
        if fresh.version != member.version:
            audit.reason = "changed_since_review"
            return ChangedSinceReview()
        audit.reason = "engine_rejected"
        return ServiceRefused(engine_detail(error))

    async def _interrupted(
        self,
        actor: AutomationAuthority,
        environment_id: int,
        stack_name: str,
        label: str,
        sent: list[str],
        task: asyncio.Future[Any],
    ) -> None:
        audit = current_audit()
        with anyio.CancelScope(shield=True):
            finished, error = await settled(task, SETTLE_SECONDS)
            done = [*sent, label] if finished and error is None else list(sent)
            detail: dict[str, DetailValue] = {
                **audit.detail,
                "services": len(done),
                "force_updated": _listed(done),
                "force_updated_count": len(done),
                "interrupted": True,
            }
            failure = None
            if not (finished and error is None):
                detail["failed_object"] = label
                failure = "outcome_unknown" if error is None else failure_reason(error)
            await write_settled_row(
                self._database,
                self._clock,
                actor,
                action=ACTION,
                target_type="stack",
                target_id=stack_name,
                environment_id=environment_id,
                detail=detail,
                failure=failure,
            )


def _listed(labels: Sequence[str]) -> str:
    return ",".join(labels)[:LISTED_CHARS]
