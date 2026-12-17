"""Swarm stack planning: validation, restriction layers and the diff against the host."""

import asyncio
import copy
import hashlib
import hmac
import json
import os
from collections import defaultdict
from collections.abc import Callable, Collection, Coroutine, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path
from typing import Any, Final, Literal

from app.auth.errors import PermissionDenied, ProductError, ResourceNotFound, ValidationFailed
from app.auth.principal import Principal
from app.compose_cli.errors import (
    ComposeBusy,
    ComposeCommandFailed,
    ComposeError,
    ComposeOutputInvalid,
    ComposeOutputTooLarge,
    ComposeTimedOut,
)
from app.compose_cli.parsers import ResolvedProject
from app.compose_cli.sources import number_sources
from app.db.repositories.environment import Environment, EnvironmentRepository
from app.db.repositories.environment_tls import EnvironmentTlsRepository
from app.db.repositories.resource_control import ResourceControlRepository
from app.db.repositories.stack import StackRepository, StoredStack
from app.docker_engine.client import EngineClient
from app.docker_engine.errors import EngineError, ResponseTooLarge
from app.docker_engine.errors import NotFound as EngineNotFound
from app.docker_engine.models import (
    ConfigDocument,
    Network,
    ServiceDocument,
    SwarmConfig,
    SwarmSecret,
    Volume,
)
from app.logging import get_logger
from app.registry_client.references import ReferenceInvalid, parse_reference
from app.services.access import SWARM_NAMESPACE_LABEL, ResourceKey, canonical_stack_key
from app.services.acting import Acting, AutomationAuthority, is_administrator
from app.services.authorisation import Authoriser
from app.services.compose_setup import ComposeStatus, build_target
from app.services.container_restrictions import Finding
from app.services.environment_pass import EnvironmentPass
from app.services.guards import require_administrator
from app.services.image_bindings import CredentialOffer, RebindRefused, parse_pull_reference
from app.services.imported_volumes import ImportedVolumes
from app.services.object_inspector import (
    EngineObjectInspector,
    HostClients,
    ObjectTooLarge,
    unavailable_from,
)
from app.services.object_locks import ObjectBusy, ObjectKey, ObjectLockRegistry
from app.services.pull_credentials import (
    CandidateListTooLarge,
    CredentialChoice,
    CredentialChoiceRequired,
    CredentialSetMismatch,
    PullCredentialResolver,
)
from app.services.registry_resolution import CredentialSetUnavailable
from app.services.service_restrictions import find_restricted_service
from app.services.stack_collisions import CollisionChecker
from app.services.stack_common import settled_in_order, stronger_reason
from app.services.stack_credential_offers import StackCredentialOffers
from app.services.stack_deploy import (
    CONFIG_SLOT_WAIT_SECONDS,
    PreexistingObjects,
    StackBusy,
    StackNameInUse,
    StackRejected,
    compose_to_stack_error,
    file_digest,
    file_secret_values,
    hide_keys,
    make_scrubber,
    raise_if_refused,
    secret_env_keys,
)
from app.services.stack_document import (
    COMPOSE_FIELD,
    CompanionFile,
    ComposeDocumentRejected,
    VariableInput,
    precheck,
)
from app.services.stack_inputs import StackInputs
from app.services.stack_name_checks import StackNameChecks
from app.services.stack_projects import host_projects
from app.services.stack_restrictions import (
    StackFinding,
    refused_stack_options,
    resolved_digest,
    scan,
    stack_option_label,
)
from app.services.stack_views import RestrictedOption, ValidationReport, VariableSet
from app.services.swarm import SwarmListTooLarge, swarm_read
from app.services.swarm_common import (
    CONFIG_UNAVAILABLE,
    NETWORK_UNAVAILABLE,
    SECRET_UNAVAILABLE,
    PinnedImage,
    manager_node_id,
    pin_settled,
    resolve_file,
    resolve_network,
    settle_image,
    split_service_image,
    volume_reach,
)
from app.services.swarm_gate import require_swarm, require_swarm_type
from app.services.swarm_node_environments import AMBIGUOUS_MESSAGE, NodeEnvironmentAmbiguous
from app.services.swarm_service_base import volume_node_environment
from app.services.swarm_stack_plan_checks import (
    JOB_MODES,
    NETWORK_DIFFERS,
    _checked_name,
    _Checks,
    _Cluster,
    _covered,
    _current_image,
    _Delivery,
    _everyone,
    _file_users,
    _force_update,
    _holds_file,
    _holds_network,
    _id_of,
    _is_image_id,
    _Loaded,
    _mode_changes,
    _network_differences,
    _network_users,
    _networks_of,
    _options_by_service,
    _own_files,
    _raise_restricted,
    _referenced_by,
    _secret_in_output,
    _summary_of,
    _translation,
    _volume_error_path,
    _whole_secret_files,
    mode_type,
)
from app.services.swarm_stack_translate import (
    FileItem,
    ServiceItem,
    Source,
    Translation,
    bind_references,
    compose_path,
)
from app.services.swarm_stacks import (
    NAMESPACE_ROUTE,
    NamespaceMembers,
    members_digest,
    read_namespace,
    read_namespace_volumes,
    read_whole_namespace,
)

__all__ = [
    "NETWORK_DIFFERS",
    "SWARM_AUTOMATION_REFUSALS",
    "UNWRITABLE_MEMBERS",
    "ImageMove",
    "PlanAction",
    "PlanKind",
    "PlanLine",
    "PlannedService",
    "ResolvedStack",
    "StackCredentialsRefused",
    "SwarmDeployPlan",
    "SwarmRemovePlan",
    "SwarmStackPlanner",
    "bound_spec",
    "drifted_services",
    "network_ids",
    "plan_digest",
    "rebinds_credential_set",
    "sends_service",
    "spec_differs",
]

logger = get_logger(__name__)

PLACEHOLDER_TOKEN: Final = "0" * 12
PLACEHOLDER_ID: Final = "0" * 25
UNWRITABLE_MEMBERS: Final = "You cannot change every object in this stack."
EXTERNAL_NETWORK_UNUSABLE: Final = "This network cannot be used by a service."
SWARM_AUTOMATION_REFUSALS: Final = frozenset(
    {"pending_changes", "would_remove", "would_create", "drifted", "unresolved"}
)

# One plan's reads of the host, and its digest lookups at one registry, that run at once.
HOST_READS: Final = 8
REGISTRY_LOOKUPS: Final = 4

type Pinning = Literal["none", "credentials", "digests"]
type CredentialRefusal = Literal["credential_mismatch", "credential_unavailable"]
type PlanAction = Literal["create", "update", "unchanged", "remove", "keep"]
type PlanKind = Literal["network", "config", "secret", "service"]
type Level = Literal["read", "write"]


def _no_poke(_environment_id: int) -> None:
    return None


class StackCredentialsRefused(StackRejected):
    """A stack whose images' credentials could not be settled, with the reason for each reference.

    `detail["refused_references"]` maps the reference as written to the credential reason; `reason`
    stays the single overall reason of the planner.
    """

    def __init__(
        self,
        fields: dict[str, str],
        reason: str,
        refused: Mapping[str, CredentialRefusal],
    ) -> None:
        super().__init__(fields, reason)
        self.detail: dict[str, dict[str, CredentialRefusal]] = {"refused_references": dict(refused)}


@dataclass(frozen=True, slots=True)
class PlanLine:
    """One object the plan acts on, or deliberately leaves; `detail` is a fixed phrase.

    `unchanged` is a service that already holds what the file says, so nothing is sent for it.
    """

    action: PlanAction
    kind: PlanKind
    name: str
    object_id: str | None
    detail: str = ""


@dataclass(frozen=True, slots=True)
class PlannedService:
    """A service to create or update, with what the sequence needs to send it.

    `service_id`, `version` and `force_update` are those read when the plan was made and are
    read again under the service's lock. `image` is the reference the spec will run, pinned when
    the digest lookup worked; `reference` is the image as written, the key of `pinned`.
    `current_spec` is the Engine's spec of an existing service when the plan read it.
    """

    item: ServiceItem = field(repr=False)
    action: Literal["create", "update"]
    image: str
    reference: str
    service_id: str | None
    version: int | None
    force_update: int
    current_image: str | None
    current_spec: Mapping[str, Any] | None = field(default=None, repr=False)

    @property
    def image_changed(self) -> bool:
        """Report whether an update changes the image string, which needs an explicit credential."""
        return self.action == "update" and self.current_image != self.image


@dataclass(frozen=True, slots=True)
class ImageMove:
    """A service whose image string changes; `pinned` is false when the digest lookup failed."""

    service: str
    reference: str
    current: str | None
    target: str
    pinned: bool


@dataclass(frozen=True, slots=True)
class ResolvedStack:
    """A stack's file as Compose resolved it and its translation; nothing read from the host.

    `findings` are the file's own restricted uses, which a planning pass copies before it adds
    what it finds on the host.
    """

    loaded: _Loaded = field(repr=False)
    project: ResolvedProject = field(repr=False)
    delivery: _Delivery = field(repr=False)
    findings: tuple[StackFinding, ...]
    translation: Translation = field(repr=False)


@dataclass(frozen=True, slots=True)
class SwarmDeployPlan:
    """What a deploy or redeploy would do, bound to the digest a confirmation carries.

    `lines` are in execution order: networks, configs, secrets, services, services no longer in
    the file, replaced configs and secrets, networks no longer declared. `files` holds the
    (kind, name) -> (id, name) of every config and secret that exists now, stack-owned or
    external, and `external_networks` the name -> id of every external network. `pinned` maps
    each image reference as written to its credentials and digest, None for an image id.
    `warnings` are the collision check's, empty unless it was asked for. `resolved` is what a
    second plan of the same stored file can be made from.
    """

    stack_name: str
    resolved: ResolvedStack = field(repr=False)
    translation: Translation = field(repr=False)
    lines: tuple[PlanLine, ...]
    digest: str
    pinned: Mapping[str, PinnedImage | None] = field(repr=False)
    restricted: tuple[str, ...]
    compose_digest: str
    resolved_digest: str
    remove_orphans: bool
    services: tuple[PlannedService, ...] = ()
    warnings: tuple[str, ...] = ()
    files: Mapping[tuple[str, str], tuple[str, str]] = field(default_factory=dict, repr=False)
    external_networks: Mapping[str, str] = field(default_factory=dict)
    unpinned: tuple[str, ...] = ()
    image_moves: tuple[ImageMove, ...] = ()
    adopted_first_redeploy: bool = False
    members: int = 0
    jobs_rerun: tuple[str, ...] = ()

    def with_action(self, action: PlanAction, kind: PlanKind) -> tuple[PlanLine, ...]:
        """Return the lines of one action and kind, in plan order."""
        return tuple(line for line in self.lines if line.action == action and line.kind == kind)


@dataclass(frozen=True, slots=True)
class SwarmRemovePlan:
    """Every object carrying the stack's namespace, to be removed, and the volumes that stay.

    `digest` is the SHA-256 over the sorted member ids (the value a remove confirmation binds).
    """

    stack_id: int
    members: tuple[PlanLine, ...]
    digest: str
    volumes_kept: tuple[str, ...]


def plan_digest(lines: Sequence[PlanLine], extras: Sequence[str] = ()) -> str:
    """Return the SHA-256 over the sorted `action kind name` lines and any extra bound lines."""
    text = "\n".join(
        sorted([*(f"{line.action} {line.kind} {line.name}" for line in lines), *extras])
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# Held by the process alone: a plain hash of a specification would let a reader test guesses at
# the environment values in it.
_HELD_KEY: Final = os.urandom(32)


def _held_lines(plan: SwarmDeployPlan) -> list[str]:
    """Return a line for each existing service of the file that binds the spec it holds now."""
    ids = network_ids(plan)
    lines: list[str] = []
    for planned in plan.services:
        if planned.current_spec is not None:
            held = json.dumps(
                _comparable(planned.current_spec, ids), sort_keys=True, separators=(",", ":")
            )
            mac = hmac.new(_HELD_KEY, held.encode("utf-8"), hashlib.sha256).hexdigest()
            lines.append(f"held service {planned.item.name} {mac}")
    return lines


def bound_spec(
    plan: SwarmDeployPlan,
    planned: PlannedService,
    created: Mapping[tuple[str, str], tuple[str, str]] | None = None,
    *,
    force_update: int | None = None,
) -> dict[str, Any]:
    """Return the spec to send: the pinned image, config and secret ids, external network ids.

    `created` holds (kind, name) -> (id, name) of the configs and secrets the sequence created.
    `force_update` replaces the counter read when the plan was made; pass the one read under
    the service's lock. LookupError when a referenced config or secret is in neither mapping.
    """
    spec = bind_references(
        planned.item.spec,
        image=planned.image,
        files={**plan.files, **(created or {})},
        networks=plan.external_networks,
    )
    spec["TaskTemplate"]["ForceUpdate"] = (
        planned.force_update if force_update is None else force_update
    )
    return spec


def network_ids(plan: SwarmDeployPlan) -> dict[str, str]:
    """Return the id of every network the plan names that exists now, by name."""
    return {
        **{
            line.name: line.object_id
            for line in plan.lines
            if line.kind == "network" and line.object_id is not None
        },
        **plan.external_networks,
    }


_ROLLOUT_DEFAULTS: Final[dict[str, Any]] = {
    "Parallelism": 1,
    "FailureAction": "pause",
    "Monitor": 5_000_000_000,
    "MaxFailureRatio": 0,
    "Order": "stop-first",
}
_PRIVILEGES: Final = ("TaskTemplate", "ContainerSpec", "Privileges")
# Keyed by block path; a block must come before the blocks that enclose it.
_ENGINE_DEFAULTS: Final[dict[tuple[str, ...], dict[str, Any]]] = {
    ("TaskTemplate", "RestartPolicy"): {
        "Condition": "any",
        "Delay": 5_000_000_000,
        "MaxAttempts": 0,
    },
    _PRIVILEGES: {"CredentialSpec": None, "SELinuxContext": None, "NoNewPrivileges": False},
    ("TaskTemplate", "ContainerSpec"): {"Isolation": "default"},
    ("TaskTemplate",): {"Runtime": "container", "ForceUpdate": 0},
    ("UpdateConfig",): _ROLLOUT_DEFAULTS,
    ("RollbackConfig",): _ROLLOUT_DEFAULTS,
    ("EndpointSpec",): {"Mode": "vip"},
}


def _without_engine_defaults(
    spec: dict[str, Any], path: tuple[str, ...], defaults: Mapping[str, Any]
) -> None:
    parent: Any = spec
    for part in path[:-1]:
        parent = parent.get(part)
        if not isinstance(parent, dict):
            return
    block = parent.get(path[-1])
    if not isinstance(block, dict):
        return
    for key, default in defaults.items():
        # False == 0 in Python; a float ratio of 0.0 is the integer 0 in the Engine's JSON.
        if (
            key in block
            and block[key] == default
            and isinstance(block[key], bool) is isinstance(default, bool)
        ):
            del block[key]
    # The Engine adds no privileges block, so an empty one was sent by someone else.
    if not block and path != _PRIVILEGES:
        del parent[path[-1]]


def _comparable(spec: Mapping[str, Any], networks: Mapping[str, str]) -> dict[str, Any]:
    """Copy a service spec with the values the Engine fills in or rewrites made equal."""
    copied = copy.deepcopy(dict(spec))
    for path, defaults in _ENGINE_DEFAULTS.items():
        _without_engine_defaults(copied, path, defaults)
    task = copied.get("TaskTemplate")
    attachments = task.get("Networks") if isinstance(task, dict) else None
    if isinstance(attachments, list):
        for entry in attachments:
            if isinstance(entry, dict) and isinstance(entry.get("Target"), str):
                entry["Target"] = networks.get(entry["Target"], entry["Target"])
    return copied


def spec_differs(
    sent: Mapping[str, Any], held: Mapping[str, Any], networks: Mapping[str, str]
) -> bool:
    """Report whether two service specs differ once the Engine's own defaults are set aside.

    The Engine fills in the `_ENGINE_DEFAULTS` the file leaves out, so a missing key or block
    equals one that holds only defaults, except an empty privileges block. It stores a network
    attachment by id where the file names it; `networks` maps names to ids. Every other
    difference counts.
    """
    return _comparable(sent, networks) != _comparable(held, networks)


def _same_reference(running: str, written: str) -> bool:
    """Report whether a running image is a digest-pinned form of the reference the file names."""
    image = split_service_image(running)
    if image.kind != "tagged_digest":
        return False
    try:
        wanted = split_service_image(written).reference
        return (
            wanted is not None
            and image.reference is not None
            and parse_reference(image.reference).key == parse_reference(wanted).key
        )
    except ReferenceInvalid:
        return False


def rebinds_credential_set(pinned: PinnedImage | None) -> bool:
    """Report whether the caller chose a credential set other than the one the image is bound to."""
    if pinned is None or pinned.credentials.source != "choice":
        return False
    seen = pinned.credentials.seen
    return pinned.credentials.credential_set_id != (None if seen is None else seen.set_id)


def sends_service(
    plan: SwarmDeployPlan, planned: PlannedService, spec: Mapping[str, Any], held: Mapping[str, Any]
) -> bool:
    """Report whether a redeploy sends `spec` to a service that holds `held`."""
    return rebinds_credential_set(plan.pinned.get(planned.reference)) or spec_differs(
        spec, held, network_ids(plan)
    )


def _would_send(
    plan: SwarmDeployPlan, planned: PlannedService, *, image: str | None = None
) -> bool:
    """Report whether the plan sends an existing service, with `image` in place of its own.

    A service whose spec was not read, or cannot be built before the sequence creates what it
    names, is sent.
    """
    if planned.current_spec is None:
        return True
    try:
        sent = bound_spec(plan, planned)
    except LookupError:
        return True
    if image is not None:
        sent["TaskTemplate"]["ContainerSpec"]["Image"] = image
    return sends_service(plan, planned, sent, planned.current_spec)


def drifted_services(plan: SwarmDeployPlan) -> tuple[str, ...]:
    """Name the services to update whose running spec differs from the plan's, bar the image.

    The force-update counter and the image digest are the two things a redeploy is meant to
    change, so they are put back before comparing. A running image that is not a digest-pinned
    form of the file's own reference counts as drift. A service whose spec cannot be built or
    was not read counts as drifted.
    """
    found: list[str] = []
    for planned in plan.services:
        if planned.action != "update":
            continue
        current = planned.current_image
        moved = current if current != planned.image else None
        if (moved is not None and not _same_reference(moved, planned.reference)) or _would_send(
            plan, planned, image=moved
        ):
            found.append(planned.item.name)
    return tuple(found)


def _settled_plan(plan: SwarmDeployPlan, bound: Sequence[str]) -> SwarmDeployPlan:
    """Return the plan with each service that would not be sent marked, and its digest."""
    sent = {p.item.name: _would_send(plan, p) for p in plan.services if p.action == "update"}
    lines = tuple(
        replace(line, action="unchanged")
        if line.kind == "service" and line.action == "update" and not sent[line.name]
        else line
        for line in plan.lines
    )
    return replace(
        plan,
        lines=lines,
        digest=plan_digest(lines, [*bound, *_held_lines(plan)]),
        jobs_rerun=tuple(
            p.item.name
            for p in plan.services
            if sent.get(p.item.name) and mode_type(p.item.spec.get("Mode")) in JOB_MODES
        ),
    )


async def _owner_access(
    authority: AutomationAuthority, key: ResourceKey, level: Level
) -> EnvironmentPass:
    try:
        lock_key = ObjectKey(key.environment_id, key.resource_type, key.resource_id)
    except ValueError:
        raise PermissionDenied("insufficient access") from None
    if level == "write":
        return await authority.authorise(lock_key)
    return await authority.authorise_read(lock_key)


class SwarmStackPlanner:
    """Validates a Swarm stack and plans what a deploy, redeploy or remove would do.

    Nothing here changes the host or the database. Credentials are resolved here, so none of
    these methods may be called inside a write transaction.
    """

    def __init__(
        self,
        *,
        authoriser: Authoriser,
        inspector: EngineObjectInspector,
        hosts: HostClients,
        environments: EnvironmentRepository,
        stacks: StackRepository,
        inputs: StackInputs,
        names: StackNameChecks,
        offers: StackCredentialOffers,
        credentials: PullCredentialResolver,
        control_repo: ResourceControlRepository,
        tls: EnvironmentTlsRepository,
        locks: ObjectLockRegistry,
        poke: Callable[[int], None] | None = None,
        imported: ImportedVolumes | None = None,
    ) -> None:
        self._imported = imported
        self._authoriser = authoriser
        self._inspector = inspector
        self._hosts = hosts
        self._environments = environments
        self._stacks = stacks
        self._inputs = inputs
        self._names = names
        self._offers = offers
        self._credentials = credentials
        self._control_repo = control_repo
        self._tls = tls
        self._locks = locks
        self._poke = poke or _no_poke
        self._collisions = CollisionChecker(authoriser=authoriser, inspector=inspector)

    async def require_stack(
        self, actor: Acting, environment_id: int, name: str, level: Level = "read"
    ) -> StoredStack:
        """Return the managed Swarm stack the caller holds the level over, found by folded name.

        ResourceNotFound for a missing or hidden stack, a Compose stack, a malformed name, or an
        environment that is not a Swarm manager the caller may see, all alike; PermissionDenied
        for a caller who may see it but not at the level. An automation run is checked as the
        rule's owner is now.
        """
        return (await self.reach_stack(actor, environment_id, name, level))[1]

    async def reach_stack(
        self, actor: Acting, environment_id: int, name: str, level: Level = "read"
    ) -> tuple[EnvironmentPass, StoredStack]:
        """Return a pass for the stack's environment with what `require_stack` returns."""
        if isinstance(actor, Principal):
            await require_swarm(self._authoriser, self._hosts, actor, environment_id)
        else:
            await require_swarm_type(self._hosts, environment_id)
        if NAMESPACE_ROUTE.fullmatch(name) is None:
            raise ResourceNotFound("not found")
        row = await self._stacks.get_folded(environment_id, name)
        if row is None or row.kind != "swarm":
            raise ResourceNotFound("not found")
        return await self._require_stack_access(actor, environment_id, row, level), row

    async def _require_stack_access(
        self, actor: Acting, environment_id: int, row: StoredStack, level: Level
    ) -> EnvironmentPass:
        if isinstance(actor, AutomationAuthority):
            return await _owner_access(
                actor,
                ResourceKey(environment_id, "stack", canonical_stack_key(row.name)),
                level,
            )
        return await self._authoriser.require_access(
            actor, ResourceKey(environment_id, "stack", row.name), level
        )

    async def busy_error(
        self, actor: Principal, environment_id: int, name: str
    ) -> ObjectBusy | None:
        """Return the refusal an action on the stack would meet now, or None; needs read."""
        row = await self.require_stack(actor, environment_id, name, "read")
        holder = self._locks.holder_of(
            ObjectKey(environment_id, "stack", canonical_stack_key(row.name))
        )
        return None if holder is None else ObjectBusy(holder)

    async def validate(
        self,
        actor: Principal,
        environment_id: int,
        *,
        name: str,
        compose_text: str,
        variables: Sequence[VariableInput] | None,
        existing: bool = False,
        adopt: bool = False,
        choices: Mapping[str, CredentialChoice] | None = None,
        settle_credentials: bool = False,
        check_collisions: bool = False,
        files: Sequence[CompanionFile] | None = None,
    ) -> ValidationReport:
        """Check a candidate file and variables against the host; nothing is stored or created.

        See `candidate`.
        """
        return _report_of(
            await self.candidate(
                actor,
                environment_id,
                name=name,
                compose_text=compose_text,
                variables=variables,
                existing=existing,
                adopt=adopt,
                choices=choices,
                settle_credentials=settle_credentials,
                check_collisions=check_collisions,
                files=files,
            )
        )

    async def candidate(
        self,
        actor: Principal,
        environment_id: int,
        *,
        name: str,
        compose_text: str,
        variables: Sequence[VariableInput] | None,
        existing: bool = False,
        adopt: bool = False,
        choices: Mapping[str, CredentialChoice] | None = None,
        settle_credentials: bool = False,
        check_collisions: bool = False,
        files: Sequence[CompanionFile] | None = None,
    ) -> SwarmDeployPlan:
        """Plan a candidate file and variables against the host; nothing is stored or created.

        `existing` validates a change to the stack called `name`, which needs write and every
        member writable. `adopt` validates a file for the namespace called `name`, which only an
        administrator may do and which must exist. Otherwise the caller needs create and the name
        must be free across stacks, Compose projects and namespaces. With `settle_credentials`
        each image's credentials are chosen and authorised too, so a choice still needed is
        raised; no registry is asked for a digest. With `check_collisions` published ports are
        compared with the host: a port another service holds is refused, the rest are warnings on
        the report. `files` is the candidate companion file set; without it a stack's stored files
        are used and a new stack has none.
        StackRejected carries the fields, findings and Compose's scrubbed stderr.
        """
        environment_id = await require_swarm(self._authoriser, self._hosts, actor, environment_id)
        environment = await self._hosts.environment(environment_id)
        if existing and adopt:
            raise ValueError("a validation is for an existing stack or an adoption, not both")
        stack: StoredStack | None = None
        if existing:
            stack = await self.require_stack(actor, environment_id, name, "write")
            name = stack.name
        elif adopt:
            require_administrator(actor)
            name = _checked_name(name)
        else:
            await self._authoriser.require_create(actor, environment_id)
            name = _checked_name(name)
        client = await self._hosts.client(environment_id)
        if adopt:
            await self.require_adoptable(environment_id, name, client)
        elif stack is None:
            await self._names.require_free(environment_id, name, client)
        values = await self._inputs.variable_set(stack, variables)
        loaded = await self._load(
            environment_id,
            environment,
            client,
            stack,
            name,
            compose_text,
            values,
            submitted=variables is not None,
            candidate=files,
        )
        return await self._plan(
            actor,
            await self._resolve(actor, loaded),
            remove_orphans=False,
            choices=choices,
            pinning="credentials" if settle_credentials else "none",
            documents=False,
            check_collisions=check_collisions,
            adopt=adopt,
        )

    async def deploy_plan(
        self,
        actor: Acting,
        environment_id: int,
        stack: StoredStack,
        *,
        remove_orphans: bool,
        choices: Mapping[str, CredentialChoice] | None = None,
        resolve_images: bool = True,
        check_collisions: bool = False,
        resolved: ResolvedStack | None = None,
    ) -> SwarmDeployPlan:
        """Plan a deploy or redeploy of the stored file and variables against the host now.

        The caller needs write on the stack and, as a standard user, on every member. With
        `resolve_images` false no credential is resolved and nothing is pinned. With
        `check_collisions` the plan refuses a published port another service holds, and carries
        the warnings. `resolved`, from an earlier plan of this same row made under a lock still
        held, saves resolving the file again; access and the host are always read anew.
        """
        if isinstance(actor, Principal):
            await require_swarm(self._authoriser, self._hosts, actor, environment_id)
        else:
            await require_swarm_type(self._hosts, environment_id)
        environment = await self._hosts.environment(environment_id)
        if stack.kind != "swarm" or stack.environment_id != environment_id:
            raise ResourceNotFound("not found")
        environment_id = await self._require_stack_access(actor, environment_id, stack, "write")
        client = await self._hosts.client(environment_id)
        if resolved is None:
            values = await self._inputs.variable_set(stack, None)
            loaded = await self._load(
                environment_id,
                environment,
                client,
                stack,
                stack.name,
                stack.compose_file,
                values,
                submitted=False,
            )
            resolved = await self._resolve(actor, loaded)
        elif resolved.loaded.stack != stack:
            raise ValueError("a resolved file is used only for the row it was resolved from")
        else:
            _everyone(resolved.project, actor, resolved.delivery)
            resolved = replace(
                resolved,
                loaded=replace(
                    resolved.loaded,
                    environment_id=environment_id,
                    environment=environment,
                    client=client,
                ),
            )
        return await self._plan(
            actor,
            resolved,
            remove_orphans=remove_orphans,
            choices=choices,
            pinning="digests" if resolve_images else "none",
            documents=True,
            check_collisions=check_collisions,
        )

    async def remove_plan(
        self, actor: Principal, environment_id: int, stack: StoredStack
    ) -> SwarmRemovePlan:
        """Name every object carrying the stack's namespace on the host now.

        StackRejected (`restricted`) for a standard user who cannot change every one of them.
        """
        environment_id = await require_swarm(self._authoriser, self._hosts, actor, environment_id)
        if stack.kind != "swarm" or stack.environment_id != environment_id:
            raise ResourceNotFound("not found")
        if not actor.is_administrator:
            await self._authoriser.require_access(
                actor, ResourceKey(environment_id, "stack", stack.name), "write"
            )
        client = await self._hosts.client(environment_id)
        key = canonical_stack_key(stack.name)
        members = await read_whole_namespace(client, environment_id, self._poke, key)
        await self._require_writable(actor, environment_id, members)
        volumes = await read_namespace_volumes(client, key)
        return SwarmRemovePlan(
            stack_id=stack.id,
            members=_member_lines(members),
            digest=members_digest(members.ids),
            volumes_kept=tuple(volume.name for volume in volumes),
        )

    async def require_writable_members(
        self, actor: Principal, environment_id: EnvironmentPass, stack: StoredStack
    ) -> None:
        """Raise StackRejected (`restricted`) unless a standard user may change every member."""
        if actor.is_administrator:
            return
        client = await self._hosts.client(environment_id)
        members = await read_namespace(client, environment_id, self._poke, stack.name)
        await self._require_writable(actor, environment_id, members)

    async def credential_pickers(
        self, actor: Principal, environment_id: int, references: Sequence[str]
    ) -> tuple[CredentialOffer, ...]:
        """Describe the credential picker each image reference shows; none without registries."""
        return await self._offers.credential_pickers(actor, environment_id, references)

    def compose_status(self) -> ComposeStatus:
        """Describe Compose from what is already known; it never starts a process."""
        return self._inputs.compose_status()

    def server_paths(self) -> tuple[str, ...]:
        """Return the directories on this server that a stack must not name as a host path."""
        return self._inputs.server_paths()

    async def require_adoptable(
        self,
        environment_id: int,
        name: str,
        client: EngineClient,
        *,
        projects: Collection[str] | None = None,
        members: NamespaceMembers | None = None,
    ) -> None:
        """Raise unless a Swarm namespace spelled exactly `name` is on the host, uncovered.

        `projects` and `members` are the Compose projects on the host and the namespace's own
        objects when the caller has already read them.
        """
        key = canonical_stack_key(name)
        if await self._stacks.get_folded(environment_id, name) is not None:
            raise StackNameInUse
        if projects is None:
            projects = await host_projects(client, namespaces=False)
        if key in projects:
            raise StackNameInUse
        if members is None:
            members = await read_whole_namespace(client, environment_id, self._poke, key)
        spellings = members.spellings
        if not spellings:
            raise StackRejected(
                {"name": "No Swarm stack has this name on this environment."}, "invalid"
            )
        if name not in spellings:
            raise StackRejected(
                {"name": "Use the name exactly as the stack's objects spell it."}, "invalid"
            )

    async def _require_writable(
        self, actor: Acting, environment_id: int, members: NamespaceMembers
    ) -> None:
        if is_administrator(actor):
            return
        refs = members.refs(environment_id)
        if isinstance(actor, AutomationAuthority):
            for ref in refs:
                try:
                    await _owner_access(actor, ref.key, "write")
                except (ResourceNotFound, PermissionDenied):
                    raise StackRejected({"stack": UNWRITABLE_MEMBERS}, "restricted") from None
            return
        writable = await self._authoriser.filter_visible(actor, refs, "write")
        if len(writable) != len(refs):
            raise StackRejected({"stack": UNWRITABLE_MEMBERS}, "restricted")

    async def _load(
        self,
        environment_id: EnvironmentPass,
        environment: Environment,
        client: EngineClient,
        stack: StoredStack | None,
        name: str,
        text: str,
        values: VariableSet,
        *,
        submitted: bool,
        candidate: Sequence[CompanionFile] | None = None,
    ) -> _Loaded:
        if values.writes is not None:
            secret_names = frozenset(write.name for write in values.writes if write.is_secret)
        elif stack is not None:
            secret_names = frozenset(
                variable.name
                for variable in await self._stacks.variables(stack.id)
                if variable.is_secret
            )
        else:
            secret_names = frozenset()
        stored = await self._stacks.variable_tokens(stack.id) if stack is not None else {}
        tokens = {
            variable: stored.get(variable, PLACEHOLDER_TOKEN if submitted else "")
            for variable in secret_names
        }
        files = await self._inputs.stored_files(stack) if candidate is None else tuple(candidate)
        file_tokens = (
            {item.name: item.value_token for item in await self._stacks.files.files(stack.id)}
            if stack is not None and files and candidate is None
            else {}
        )
        return _Loaded(
            environment_id,
            environment,
            client,
            stack,
            name,
            text,
            values,
            secret_names,
            tokens,
            files,
            file_tokens,
        )

    async def _resolve(self, actor: Acting, loaded: _Loaded) -> ResolvedStack:
        """Run Compose over the file once and translate the result; the host is not read."""
        project, directory, delivery = await self._config(loaded)
        _everyone(project, actor, delivery)
        scanned = await asyncio.to_thread(scan, project, default_runtime=None, kind="swarm")
        translation = _translation(
            actor,
            loaded,
            project,
            directory,
            delivery,
            _Checks(findings=list(scanned.findings)),
            loaded.client,
            self._inputs.server_paths(),
        )
        _secret_in_output(translation, loaded.values.secrets | delivery.whole_files)
        return ResolvedStack(loaded, project, delivery, tuple(scanned.findings), translation)

    async def _plan(
        self,
        actor: Acting,
        resolved: ResolvedStack,
        *,
        remove_orphans: bool,
        choices: Mapping[str, CredentialChoice] | None,
        pinning: Pinning,
        documents: bool,
        check_collisions: bool = False,
        adopt: bool = False,
    ) -> SwarmDeployPlan:
        loaded, translation, delivery = resolved.loaded, resolved.translation, resolved.delivery
        environment_id, client, stack = loaded.environment_id, loaded.client, loaded.stack
        checks = _Checks(findings=list(resolved.findings))
        key = canonical_stack_key(loaded.name)
        if adopt:
            members = await read_whole_namespace(client, environment_id, self._poke, key)
        else:
            members = await read_namespace(client, environment_id, self._poke, loaded.name)
        cluster = await self._cluster(
            environment_id,
            client,
            translation,
            members,
            documents=stack is not None and (documents or not is_administrator(actor)),
        )
        if stack is not None:
            await self._require_writable(actor, environment_id, cluster.members)
        files, networks = await self._externals(
            actor, environment_id, client, translation, cluster, checks
        )
        manager, nodes = await self._pinned_nodes(
            actor, environment_id, client, translation, cluster, checks
        )
        if not is_administrator(actor):
            await self._standard_user(
                actor, environment_id, translation, cluster, files, networks, checks, manager, nodes
            )
            _raise_restricted(checks)
        elif checks.errors:
            raise StackRejected(dict(checks.errors), "invalid")
        await self._preexisting(environment_id, client, translation, cluster, key, nodes)
        _network_differences(translation, cluster)
        _mode_changes(translation, cluster)
        warnings = (
            await self._collisions_of(actor, loaded, translation, delivery.secrets)
            if check_collisions
            else ()
        )
        pins = await self._pins(actor, environment_id, client, translation, choices, pinning)
        return await asyncio.to_thread(
            self._assemble,
            resolved=resolved,
            project=hide_keys(resolved.project, delivery.secret_keys),
            cluster=cluster,
            pins=pins,
            files=files,
            networks=networks,
            checks=checks,
            remove_orphans=remove_orphans,
            actor=actor,
            warnings=warnings,
            secrets=delivery.secrets,
        )

    async def _collisions_of(
        self, actor: Acting, loaded: _Loaded, translation: Translation, secrets: frozenset[str]
    ) -> tuple[str, ...]:
        """Refuse a port another service holds; return the warnings."""
        if isinstance(actor, AutomationAuthority):
            raise ValueError("collision checks are for a user-initiated validation")
        report = await self._collisions.swarm(
            actor,
            loaded.environment_id,
            loaded.client,
            namespace=loaded.name,
            services=[(item.key, item.spec) for item in translation.services],
            scrubber=await make_scrubber(secrets),
            poke=self._poke,
        )
        return raise_if_refused(report)

    async def _config(self, loaded: _Loaded) -> tuple[ResolvedProject, Path, _Delivery]:
        cli = await self._inputs.ready()
        try:
            uses = await asyncio.to_thread(
                precheck,
                loaded.text,
                kind="swarm",
                files=loaded.files,
                secret_names={n for n in loaded.secret_names if loaded.values.values.get(n)},
            )
        except ComposeDocumentRejected as rejected:
            raise StackRejected(rejected.fields, rejected.reason, lines=rejected.lines) from None
        target = await build_target(loaded.environment, self._tls)
        sensitive = file_secret_values(loaded.files, uses)
        secrets = loaded.values.secrets | sensitive
        scrubber = await make_scrubber(secrets)
        async with self._inputs.scratch(
            canonical_stack_key(loaded.name), loaded.text, kind="swarm", files=loaded.files
        ) as project:
            delivery = _Delivery(
                {
                    name: Source(
                        item.section,
                        item.key,
                        item.content.encode("utf-8"),
                        item.secret,
                        loaded.file_tokens.get(item.file, PLACEHOLDER_TOKEN),
                        item.file,
                    )
                    for name, item in number_sources(project.sources)
                },
                tuple(f"{project.directory.as_posix()}/{item.name}" for item in loaded.files),
                secrets,
                secret_env_keys(loaded.files, uses),
                _whole_secret_files(loaded.files),
            )
            try:
                async with cli.invocation(project, target, loaded.values.values, scrubber) as run:
                    resolved = await run.config(slot_wait=CONFIG_SLOT_WAIT_SECONDS)
            except ComposeBusy:
                raise StackBusy from None
            except ComposeTimedOut as error:
                raise StackRejected(
                    {COMPOSE_FIELD: "Docker Compose did not finish checking this file in time."},
                    "invalid_compose",
                    stderr=error.stderr,
                ) from None
            except ComposeCommandFailed as error:
                raise StackRejected(
                    {COMPOSE_FIELD: "Docker Compose rejected this file."},
                    "invalid_compose",
                    stderr=error.stderr,
                ) from None
            except (ComposeOutputInvalid, ComposeOutputTooLarge):
                raise StackRejected(
                    {COMPOSE_FIELD: "Docker Compose returned a result dockmin cannot use."},
                    "invalid_compose",
                ) from None
            except ComposeError as error:
                raise compose_to_stack_error(error) from None
            return resolved, project.directory, delivery

    async def _cluster(
        self,
        environment_id: int,
        client: EngineClient,
        translation: Translation,
        members: NamespaceMembers,
        *,
        documents: bool,
    ) -> _Cluster:
        if not documents:
            return _Cluster(members, {})
        own = {service.spec.name: service.id for service in members.services}
        wanted = [(item.name, own[item.name]) for item in translation.services if item.name in own]
        reads = await settled_in_order(
            [partial(self._document, client, environment_id, held) for _, held in wanted],
            limit=HOST_READS,
        )
        found: dict[str, ServiceDocument] = {}
        for (name, service_id), read in zip(wanted, reads, strict=True):
            document = read.result()
            if document.id != service_id:
                raise ResourceNotFound("not found")
            found[name] = document
        return _Cluster(members, found)

    async def _document(
        self, client: EngineClient, environment_id: int, service_id: str
    ) -> ServiceDocument:
        return await swarm_read(
            client.swarm_services.document(service_id), environment_id, self._poke
        )

    async def _external_network(
        self, client: EngineClient, environment_id: EnvironmentPass, name: str
    ) -> Network | None:
        try:
            return await resolve_network(self._inspector, environment_id, name, client=client)
        except (ResourceNotFound, ObjectTooLarge):
            return None

    async def _external_file(
        self,
        client: EngineClient,
        environment_id: EnvironmentPass,
        kind: Literal["config", "secret"],
        name: str,
    ) -> tuple[str, str] | None:
        try:
            return await resolve_file(self._inspector, environment_id, kind, name, client=client)
        except (ResourceNotFound, ObjectTooLarge):
            return None

    async def _externals(
        self,
        actor: Acting,
        environment_id: EnvironmentPass,
        client: EngineClient,
        translation: Translation,
        cluster: _Cluster,
        checks: _Checks,
    ) -> tuple[dict[tuple[str, str], tuple[str, str]], dict[str, str]]:
        files: dict[tuple[str, str], tuple[str, str]] = {}
        networks: dict[str, str] = {}
        administrator = is_administrator(actor)
        names = dict.fromkeys(item.name for item in translation.networks if item.external)
        network_reads = await settled_in_order(
            [partial(self._external_network, client, environment_id, name) for name in names],
            limit=HOST_READS,
        )
        found_networks = dict(zip(names, network_reads, strict=True))
        for item in translation.networks:
            if not item.external:
                continue
            path = f"networks.{item.key}"
            network = found_networks[item.name].result()
            if network is None:
                checks.errors.setdefault(path, NETWORK_UNAVAILABLE)
                continue
            if network.scope != "swarm" and network.driver != "host":
                checks.errors.setdefault(path, EXTERNAL_NETWORK_UNUSABLE)
                continue
            users = _network_users(translation, item.name)
            added = any(not _holds_network(cluster, user.name, network.id) for user in users)
            if (
                not administrator
                and added
                and not await self._may(
                    actor, ResourceKey(environment_id, "network", network.id), "write"
                )
            ):
                checks.errors.setdefault(path, NETWORK_UNAVAILABLE)
                continue
            if network.driver == "host":
                checks.findings.append(StackFinding("network_host", path))
            networks[item.name] = network.id
        wanted = dict.fromkeys(
            (file.kind, file.name) for file in translation.files if file.external
        )
        file_reads = await settled_in_order(
            [
                partial(self._external_file, client, environment_id, kind, name)
                for kind, name in wanted
            ],
            limit=HOST_READS,
        )
        found_files = dict(zip(wanted, file_reads, strict=True))
        for file in translation.files:
            if not file.external:
                continue
            path = f"{file.kind}s.{file.key}"
            unavailable = CONFIG_UNAVAILABLE if file.kind == "config" else SECRET_UNAVAILABLE
            held = found_files[(file.kind, file.name)].result()
            if held is None:
                checks.errors.setdefault(path, unavailable)
                continue
            object_id, object_name = held
            users = _file_users(translation, file)
            added = any(
                not _holds_file(cluster, user.name, file.kind, object_id, object_name)
                for user in users
            )
            level: Level = "read" if file.kind == "config" else "write"
            if (
                not administrator
                and added
                and not await self._may(
                    actor, ResourceKey(environment_id, file.kind, object_id), level
                )
            ):
                checks.errors.setdefault(path, unavailable)
                continue
            files[(file.kind, file.name)] = (object_id, object_name)
        return files, networks

    async def _may(self, actor: Acting, key: ResourceKey, level: Level) -> bool:
        try:
            if isinstance(actor, AutomationAuthority):
                await _owner_access(actor, key, level)
            else:
                await self._authoriser.require_access(actor, key, level)
        except (ResourceNotFound, PermissionDenied):
            return False
        return True

    async def _volume_reach(
        self,
        actor: Acting,
        environment_id: EnvironmentPass,
        before: Mapping[str, Any] | None,
        spec: Mapping[str, Any],
        manager: str | None,
        node_environment: EnvironmentPass | None,
        slots: Mapping[str, Sequence[int]],
    ) -> tuple[list[Finding], dict[str, str]]:
        async def access(key: ResourceKey, level: Level) -> None:
            if isinstance(actor, AutomationAuthority):
                await _owner_access(actor, key, level)
            else:
                await self._authoriser.require_access(actor, key, level)

        return await volume_reach(
            access, self._inspector, environment_id, before, spec, manager, node_environment, slots
        )

    async def _pinned_nodes(
        self,
        actor: Acting,
        environment_id: EnvironmentPass,
        client: EngineClient,
        translation: Translation,
        cluster: _Cluster,
        checks: _Checks,
    ) -> tuple[str | None, dict[str, EnvironmentPass]]:
        """Return the manager's node id and, per service key, the environment of its pinned node.

        A standard user's unresolved pin is a field error on the service, an ambiguous one
        refuses the plan. For an administrator either leaves the service on the manager.
        """
        if not translation.volumes:
            return None, {}
        manager = await manager_node_id(client, environment_id, self._poke)
        strict = not is_administrator(actor)
        mounting = {use.service for use in translation.volumes}
        known: dict[str, EnvironmentPass | None] = {}
        nodes: dict[str, EnvironmentPass] = {}
        for item in translation.services:
            if item.key not in mounting:
                continue
            document = cluster.documents.get(item.name)
            try:
                found, errors = await volume_node_environment(
                    actor,
                    self._authoriser,
                    self._hosts,
                    self._environments,
                    environment_id,
                    document.spec if document is not None else None,
                    item.spec,
                    manager,
                    strict=strict,
                    known=known,
                )
            except NodeEnvironmentAmbiguous as ambiguous:
                path = compose_path(item, "TaskTemplate.Placement.Constraints")
                raise StackRejected({path: AMBIGUOUS_MESSAGE}, ambiguous.reason) from None
            if found is not None:
                nodes[item.key] = found
            for message in errors.values():
                checks.errors.setdefault(
                    compose_path(item, "TaskTemplate.Placement.Constraints"), message
                )
        return manager, nodes

    async def _standard_user(
        self,
        actor: Acting,
        environment_id: EnvironmentPass,
        translation: Translation,
        cluster: _Cluster,
        files: Mapping[tuple[str, str], tuple[str, str]],
        networks: Mapping[str, str],
        checks: _Checks,
        manager: str | None,
        nodes: Mapping[str, EnvironmentPass],
    ) -> None:
        placeholders = dict(files)
        for file in translation.files:
            placeholders.setdefault((file.kind, file.name), (PLACEHOLDER_ID, file.name))
        scanned_options = _options_by_service(checks.findings)
        for item in translation.services:
            spec = bind_references(
                item.spec, image=item.image, files=placeholders, networks=networks
            )
            for found in find_restricted_service(spec):
                if _covered(scanned_options, item.key, found.option):
                    continue
                checks.gaps += 1
                checks.findings.append(
                    StackFinding(found.option, compose_path(item, found.path), found.path)
                )
            document = cluster.documents.get(item.name)
            before = document.spec if document is not None else None
            reach, errors = await self._volume_reach(
                actor,
                environment_id,
                before,
                spec,
                manager,
                nodes.get(item.key),
                {},
            )
            for found in reach:
                checks.findings.append(
                    StackFinding(found.option, compose_path(item, found.path), found.path)
                )
            for field_name, message in errors.items():
                checks.errors.setdefault(_volume_error_path(item, field_name), message)
        if checks.gaps:
            logger.error("stack_scan_gap", extra={"count": checks.gaps})

    async def _preexisting(
        self,
        environment_id: EnvironmentPass,
        client: EngineClient,
        translation: Translation,
        cluster: _Cluster,
        key: str,
        nodes: Mapping[str, EnvironmentPass],
    ) -> None:
        members = cluster.members
        own_services = {s.spec.name for s in members.services}
        own_networks = {n.name for n in members.networks}
        configs = {c.name: c for c in members.configs}
        secrets = {s.name for s in members.secrets}
        wanted: list[tuple[str, Callable[[], Coroutine[Any, Any, bool]]]] = []
        for service in translation.services:
            if service.name not in own_services:
                read = partial(self._service_exists, client, environment_id, service.name)
                wanted.append((f"Service {service.name}", read))
        for network in translation.networks:
            if not network.external and network.name not in own_networks:
                read = partial(self._network_exists, client, environment_id, network.name)
                wanted.append((f"Network {network.name}", read))
        for file in translation.files:
            if file.external:
                continue
            if file.kind == "config":
                held = configs.get(file.name)
                if held is None:
                    read = partial(self._config_exists, client, environment_id, file.name)
                    wanted.append((f"Config {file.name}", read))
                else:
                    differs = partial(self._config_differs, client, environment_id, held.id, file)
                    wanted.append((f"Config {file.name}", differs))
            elif file.name not in secrets:
                read = partial(self._secret_exists, client, environment_id, file.name)
                wanted.append((f"Secret {file.name}", read))
        reads = await settled_in_order([read for _, read in wanted], limit=HOST_READS)
        foreign = [name for (name, _), read in zip(wanted, reads, strict=True) if read.result()]
        foreign += await self._foreign_volumes(environment_id, client, translation, key, nodes)
        if foreign:
            raise PreexistingObjects(sorted(dict.fromkeys(foreign)))

    async def _foreign_volumes(
        self,
        environment_id: EnvironmentPass,
        client: EngineClient,
        translation: Translation,
        key: str,
        nodes: Mapping[str, EnvironmentPass],
    ) -> list[str]:
        """Name the stack's volumes that exist and are another's, on the nodes it is pinned to."""
        wanted: dict[tuple[EnvironmentPass, str], EngineClient] = {}
        unreachable: ProductError | None = None
        for use in translation.volumes:
            if use.external or not use.source:
                continue
            node = nodes.get(use.service)
            try:
                holder = client if node is None else await self._hosts.client(node)
            except ProductError as error:
                # Raised only after the volumes before this one, whose own failure comes first.
                unreachable = error
                break
            wanted[(environment_id if node is None else node, use.source)] = holder
        reads = await settled_in_order(
            [partial(self._volume, holder, name) for (_, name), holder in wanted.items()],
            limit=HOST_READS,
        )
        foreign: list[str] = []
        for (on_node, name), read in zip(wanted, reads, strict=True):
            volume = read.result()
            if volume is None:
                continue
            if isinstance(volume, str) or await self._volume_foreign(volume, on_node, key):
                foreign.append(f"Volume {name}")
        if unreachable is not None:
            raise unreachable
        return foreign

    async def _service_exists(self, client: EngineClient, environment_id: int, name: str) -> bool:
        try:
            found = await swarm_read(
                client.swarm_services.inspect(name), environment_id, self._poke
            )
        except ResourceNotFound:
            return False
        except SwarmListTooLarge:
            return True
        return found.spec.name == name

    async def _config_exists(self, client: EngineClient, environment_id: int, name: str) -> bool:
        try:
            found = await swarm_read(client.swarm_configs.inspect(name), environment_id, self._poke)
        except ResourceNotFound:
            return False
        except SwarmListTooLarge:
            return True
        return found.config.name == name

    async def _config_differs(
        self, client: EngineClient, environment_id: int, config_id: str, file: FileItem
    ) -> bool:
        if file.data is None:
            return True
        try:
            document: ConfigDocument = await swarm_read(
                client.swarm_configs.inspect(config_id), environment_id, self._poke
            )
        except (ResourceNotFound, SwarmListTooLarge):
            return True
        return document.config.id != config_id or document.data != file.data.reveal()

    async def _secret_exists(self, client: EngineClient, environment_id: int, name: str) -> bool:
        try:
            found = await swarm_read(client.swarm_secrets.inspect(name), environment_id, self._poke)
        except ResourceNotFound:
            return False
        except SwarmListTooLarge:
            return True
        return found.name == name

    async def _network_exists(self, client: EngineClient, environment_id: int, name: str) -> bool:
        try:
            found = await client.networks.inspect(name)
        except EngineNotFound:
            return False
        except ResponseTooLarge:
            return True
        except EngineError as error:
            if error.status_code in (400, 409):
                return True
            raise unavailable_from(error) from None
        return found.name == name

    async def _volume(
        self, client: EngineClient, name: str
    ) -> Volume | Literal["unreadable"] | None:
        try:
            volume = await client.volumes.inspect(name)
        except EngineNotFound:
            return None
        except ResponseTooLarge:
            return "unreadable"
        except EngineError as error:
            raise unavailable_from(error) from None
        return volume if volume.name == name else None

    async def _volume_foreign(self, volume: Volume, environment_id: int, key: str) -> bool:
        carried = volume.labels.get(SWARM_NAMESPACE_LABEL)
        if self._imported is not None and self._imported.holds(environment_id, key, volume.name):
            own = self._imported.accepts(environment_id, key, volume.name, volume.created_at)
        else:
            own = bool(carried) and canonical_stack_key(carried or "") == key
        if not own:
            return True
        return await self._control_repo.get_for(environment_id, "volume", volume.name) is not None

    async def _pins(
        self,
        actor: Acting,
        environment_id: int,
        client: EngineClient,
        translation: Translation,
        choices: Mapping[str, CredentialChoice] | None,
        pinning: Pinning,
    ) -> dict[str, PinnedImage | None]:
        if pinning == "none":
            return {}
        pins: dict[str, PinnedImage | None] = {}
        problems: dict[str, str] = {}
        refused: dict[str, CredentialRefusal] = {}
        reason = "credential_choice_required"
        for reference, keys in translation.images.items():
            if not _is_image_id(reference):
                try:
                    parse_pull_reference(reference)
                except ValidationFailed:
                    problems[f"services.{keys[0]}.image"] = "This image reference is not valid."
                    reason = stronger_reason(reason, "invalid")
                    continue
            try:
                pins[reference] = await settle_image(
                    self._credentials,
                    actor,
                    environment_id,
                    reference,
                    (choices or {}).get(reference),
                )
            except CredentialChoiceRequired as error:
                problems[reference] = str(error)
            except CredentialSetMismatch as error:
                problems[reference] = str(error)
                refused[reference] = "credential_mismatch"
            except CredentialSetUnavailable as error:
                problems[reference] = str(error)
                refused[reference] = "credential_unavailable"
                reason = stronger_reason(reason, "credential_unavailable")
            except RebindRefused as error:
                problems[reference] = str(error)
                reason = stronger_reason(reason, "restricted")
            except CandidateListTooLarge as error:
                problems[reference] = str(error)
                reason = stronger_reason(reason, "invalid")
        if refused:
            raise StackCredentialsRefused(problems, reason, refused)
        if problems:
            raise StackRejected(problems, reason)
        if pinning == "credentials":
            return pins
        gates: defaultdict[str, asyncio.Semaphore] = defaultdict(
            lambda: asyncio.Semaphore(REGISTRY_LOOKUPS)
        )
        wanted = {name: pin for name, pin in pins.items() if pin is not None and not pin.pinned}
        lookups = await settled_in_order(
            [partial(pin_settled, client, environment_id, pin) for pin in wanted.values()],
            limit=HOST_READS,
            gates=[gates[pin.reference.registry_address] for pin in wanted.values()],
        )
        for reference, lookup in zip(wanted, lookups, strict=True):
            pins[reference] = lookup.result()
        return pins

    def _assemble(
        self,
        *,
        resolved: ResolvedStack,
        project: ResolvedProject,
        cluster: _Cluster,
        pins: Mapping[str, PinnedImage | None],
        files: Mapping[tuple[str, str], tuple[str, str]],
        networks: Mapping[str, str],
        checks: _Checks,
        remove_orphans: bool,
        actor: Acting,
        warnings: tuple[str, ...],
        secrets: frozenset[str],
    ) -> SwarmDeployPlan:
        members = cluster.members
        loaded, translation = resolved.loaded, resolved.translation
        stack = loaded.stack
        name = loaded.name
        prefix = f"{canonical_stack_key(name)}_"
        own_services = {s.spec.name: s for s in members.services}
        own_networks = {n.name: n for n in members.networks}
        own_configs = {c.name: c for c in members.configs}
        own_secrets = {s.name: s for s in members.secrets}
        lines: list[PlanLine] = []
        for network in translation.networks:
            if network.external:
                continue
            held = own_networks.get(network.name)
            lines.append(
                PlanLine("keep" if held else "create", "network", network.name, _id_of(held))
            )
        for file in translation.files:
            if file.external or file.kind != "config":
                continue
            held_config = own_configs.get(file.name)
            lines.append(
                PlanLine(
                    "keep" if held_config else "create",
                    "config",
                    file.name,
                    held_config.id if held_config else None,
                )
            )
        for file in translation.files:
            if file.external or file.kind != "secret":
                continue
            held_secret = own_secrets.get(file.name)
            lines.append(
                PlanLine(
                    "keep" if held_secret else "create",
                    "secret",
                    file.name,
                    held_secret.id if held_secret else None,
                )
            )
        planned: list[PlannedService] = []
        moves: list[ImageMove] = []
        for item in translation.services:
            pinned = pins.get(item.image)
            image = pinned.image if pinned is not None else item.image
            held_service = own_services.get(item.name)
            document = cluster.documents.get(item.name)
            current = _current_image(document, held_service)
            entry = PlannedService(
                item=item,
                action="update" if held_service else "create",
                image=image,
                reference=item.image,
                service_id=held_service.id if held_service else None,
                version=document.version if document else None,
                force_update=_force_update(document),
                current_image=current,
                current_spec=document.spec if document else None,
            )
            planned.append(entry)
            detail = ""
            if entry.image_changed:
                detail = "image changes"
                moves.append(
                    ImageMove(
                        item.name,
                        item.image,
                        current,
                        image,
                        pinned is not None and pinned.pinned,
                    )
                )
            lines.append(PlanLine(entry.action, "service", item.name, entry.service_id, detail))
        planned_services = {item.name for item in translation.services}
        staying: list[Any] = []
        for service in sorted(members.services, key=lambda s: s.spec.name):
            if service.spec.name in planned_services:
                continue
            if remove_orphans:
                lines.append(PlanLine("remove", "service", service.spec.name, service.id))
            else:
                staying.append(service)
                lines.append(
                    PlanLine("keep", "service", service.spec.name, service.id, "not in the file")
                )
        used = _referenced_by(staying)
        used_networks = _networks_of(staying)
        declared_files: set[tuple[str, str]] = {
            (file.kind, file.name) for file in translation.files
        }
        replaced: list[tuple[Literal["config", "secret"], SwarmConfig | SwarmSecret]] = [
            *(("config", held) for held in members.configs),
            *(("secret", held) for held in members.secrets),
        ]
        for kind, old in sorted(replaced, key=lambda pair: (pair[0], pair[1].name)):
            if (kind, old.name) in declared_files or not old.name.casefold().startswith(prefix):
                continue
            if old.id in used:
                lines.append(
                    PlanLine("keep", kind, old.name, old.id, "used by a service that stays")
                )
            else:
                lines.append(PlanLine("remove", kind, old.name, old.id, "replaced"))
        declared_networks = {n.name for n in translation.networks}
        for network_object in sorted(members.networks, key=lambda n: n.name):
            if network_object.name in declared_networks:
                continue
            if network_object.id in used_networks or network_object.name in used_networks:
                lines.append(
                    PlanLine(
                        "keep",
                        "network",
                        network_object.name,
                        network_object.id,
                        "used by a service that stays",
                    )
                )
            else:
                lines.append(PlanLine("remove", "network", network_object.name, network_object.id))
        unpinned = tuple(
            reference for reference, pin in pins.items() if pin is not None and not pin.pinned
        )
        restricted = refused_stack_options(checks.findings) if is_administrator(actor) else ()
        values_digest = resolved_digest(project, secrets)
        bound = [
            *(f"image service {entry.item.name} {entry.image}" for entry in planned),
            f"resolved {values_digest}",
        ]
        plan = SwarmDeployPlan(
            stack_name=name,
            resolved=resolved,
            translation=translation,
            lines=tuple(lines),
            digest="",
            pinned=dict(pins),
            restricted=restricted,
            compose_digest=file_digest(loaded.text),
            resolved_digest=values_digest,
            remove_orphans=remove_orphans,
            services=tuple(planned),
            files={**_own_files(members), **files},
            external_networks=dict(networks),
            unpinned=unpinned,
            image_moves=tuple(moves),
            adopted_first_redeploy=(
                stack is not None and stack.origin == "adopted" and stack.last_deployed_at is None
            ),
            members=members.count,
            warnings=warnings,
        )
        return _settled_plan(plan, bound)


def _member_lines(members: NamespaceMembers) -> tuple[PlanLine, ...]:
    return (
        *(PlanLine("remove", "service", s.spec.name, s.id) for s in members.services),
        *(PlanLine("remove", "network", n.name, n.id) for n in members.networks),
        *(PlanLine("remove", "config", c.name, c.id) for c in members.configs),
        *(PlanLine("remove", "secret", s.name, s.id) for s in members.secrets),
    )


def _report_of(plan: SwarmDeployPlan) -> ValidationReport:
    translation = plan.translation
    return ValidationReport(
        name=plan.stack_name,
        services=tuple(_summary_of(item) for item in translation.services),
        networks=tuple(sorted(n.name for n in translation.networks if not n.external)),
        volumes=tuple(sorted({use.source for use in translation.volumes if not use.external})),
        images=tuple(translation.images),
        to_pull=(),
        restricted=plan.restricted,
        compose_digest=plan.compose_digest,
        resolved_digest=plan.resolved_digest,
        restricted_options=tuple(
            RestrictedOption(option, stack_option_label(option)) for option in plan.restricted
        ),
        warnings=plan.warnings,
    )
