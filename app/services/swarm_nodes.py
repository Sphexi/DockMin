"""Audited changes to a node of a Swarm manager."""

import asyncio
import hashlib
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from typing import Any, Final

import anyio

from app.auth.errors import (
    SELF_PROTECTED_REASON,
    ProductError,
    ResourceNotFound,
    SelfIdentityIncomplete,
    SelfProtected,
    ValidationFailed,
)
from app.auth.principal import Principal
from app.db.engine import Database
from app.db.repositories.activity_event import DetailValue
from app.db.repositories.clocked import Clock
from app.docker_engine.client import EngineClient
from app.docker_engine.errors import (
    EngineError,
    NotFound,
)
from app.docker_engine.models import NodeDocument, SwarmNode, SwarmService
from app.logging import get_logger
from app.self_identity import SelfIdentitySource, no_identity
from app.services.access import SubmittedLabels
from app.services.activity import (
    ActivityRecorder,
    Arguments,
    UserActor,
    audited,
    current_audit,
    environment_argument,
)
from app.services.authorisation import Authoriser
from app.services.container_actions import engine_detail
from app.services.environment_pass import EnvironmentPass
from app.services.guards import require_administrator
from app.services.host_objects import (
    MAX_LABEL_VALUE_CHARS,
    audited_client,
    failure_reason,
    hold_all,
    run_shielded,
    settled,
    write_settled_row,
)
from app.services.object_inspector import (
    SWARM_OBJECT_ID,
    EngineObjectInspector,
    EnvironmentUnavailable,
    ObjectTooLarge,
    unavailable_from,
)
from app.services.object_locks import LockHolder, ObjectKey, ObjectLockRegistry
from app.services.service_restrictions import constraints_of, parse_constraint
from app.services.swarm import (
    AVAILABILITIES,
    SETTLE_SECONDS,
    LabelChange,
    NodeChanged,
    NodeChangedSinceReview,
    NodeChangeRefused,
    NodeGone,
    NodeLabelsChanged,
    NodeRefused,
    NodeRemoved,
    NodeRoleChanged,
    audited_swarm_read,
    engine_failure,
    hostname_text,
)
from app.services.swarm_configs import MAX_LABEL_CHARS, MAX_LABEL_KEY, MAX_LABELS
from app.services.swarm_gate import (
    require_swarm,
)

logger = get_logger(__name__)

ROLES: Final = ("manager", "worker")
KEYS_TEXT_CHARS: Final = 512

_LABEL_ROW: Final = re.compile(r"label-([0-9]{1,4})-(key|value)")
_CONTROL_CHARACTERS: Final = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_LABEL_CONSTRAINT: Final = re.compile(r"\s*node\.labels\.(.+?)\s*(?:==|!=)")
_LABEL_DESCRIPTOR_PREFIX: Final = "node.labels."
SELF_NODE_REMOVAL: Final = (
    "This node runs the container dockmin runs in. It cannot be removed from dockmin."
)


def quorum(managers: int) -> int:
    """Return how many managers must be reachable for the swarm to accept changes."""
    return managers // 2 + 1


def fault_tolerance(managers: int) -> int:
    """Return how many managers can fail while a quorum remains."""
    return max(managers - quorum(managers), 0)


@dataclass(frozen=True, slots=True)
class RolePlan:
    """The effect of a role change on the managers, and the refusal it earns, if any."""

    role_before: str
    role_after: str
    managers_before: int
    managers_after: int
    reachable_before: int
    reachable_after: int
    quorum_after: int
    fault_tolerance_before: int
    fault_tolerance_after: int
    refusal: str | None


def _reachable(node: SwarmNode) -> bool:
    status = node.manager_status
    return node.spec.role == "manager" and status is not None and status.reachability == "reachable"


def plan_role(
    nodes: Sequence[SwarmNode], node_id: str, role: str, connected_node_id: str | None
) -> RolePlan | None:
    """Work out a role change from one node list; None when the node is not in it."""
    node = next((n for n in nodes if n.id == node_id), None)
    if node is None:
        return None
    managers = sum(1 for n in nodes if n.spec.role == "manager")
    reachable = sum(1 for n in nodes if _reachable(n))
    before = node.spec.role
    managers_after, reachable_after, refusal = managers, reachable, None
    if role == "worker" and before == "manager":
        managers_after = managers - 1
        reachable_after = reachable - (1 if _reachable(node) else 0)
        if managers == 1:
            refusal = "last_manager"
        elif node_id == connected_node_id:
            refusal = "connected_manager"
        elif reachable_after < quorum(managers_after):
            refusal = "quorum_lost"
    elif role == "manager" and before != "manager":
        managers_after = managers + 1
        ready = node.status.state == "ready"
        reachable_after = reachable + (1 if ready else 0)
        if not ready:
            refusal = "node_not_ready"
    return RolePlan(
        role_before=before,
        role_after=role,
        managers_before=managers,
        managers_after=managers_after,
        reachable_before=reachable,
        reachable_after=reachable_after,
        quorum_after=quorum(managers_after),
        fault_tolerance_before=fault_tolerance(managers),
        fault_tolerance_after=fault_tolerance(managers_after),
        refusal=refusal,
    )


def role_lines(plan: RolePlan) -> tuple[str, ...]:
    """Return the confirmation sentences for a role change."""
    if plan.role_after == plan.role_before:
        return (f"The node is already a {plan.role_before}; nothing changes.",)
    counts = f"Managers: {plan.managers_before} now, {plan.managers_after} after."
    if plan.role_after == "worker":
        reach = f"Reachable after: {plan.reachable_after}. Quorum after: {plan.quorum_after}."
        survives = "" if plan.refusal else " Quorum survives."
        return (f"{counts} {reach}{survives}",)
    lines = [
        f"{counts} Failures tolerated: {plan.fault_tolerance_before} now, "
        f"{plan.fault_tolerance_after} after."
    ]
    if plan.managers_after % 2 == 0:
        lines.append("An even number of managers tolerates no more failures than one fewer.")
    return tuple(lines)


def labels_digest(labels: Mapping[str, str]) -> str:
    """Return the SHA-256 of the sorted `key=value` lines, which binds an edit to what was shown."""
    text = "\n".join(sorted(f"{key}={value}" for key, value in labels.items()))
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def labels_unfit(labels: Mapping[str, str]) -> bool:
    """Report whether stored labels exceed what the edit form can show and resubmit unchanged."""
    return (
        len(labels) > MAX_LABELS
        or sum(len(k) + len(v) for k, v in labels.items()) > MAX_LABEL_CHARS
        or any(len(k) > MAX_LABEL_KEY or len(v) > MAX_LABEL_VALUE_CHARS for k, v in labels.items())
    )


def parse_labels(form: Mapping[str, str]) -> dict[str, str]:
    """Read the `label-N-key` and `label-N-value` rows; ValidationFailed names each fault."""
    rows: dict[int, dict[str, str]] = {}
    for name, value in form.items():
        match = _LABEL_ROW.fullmatch(name)
        if match is not None:
            rows.setdefault(int(match[1]), {})[match[2]] = value
    labels: dict[str, str] = {}
    errors: dict[str, str] = {}
    chars = 0
    for index in sorted(rows):
        key, value = rows[index].get("key", ""), rows[index].get("value", "")
        if not key.strip() and not value.strip():
            continue
        key_field = f"label-{index}-key"
        if len(labels) >= MAX_LABELS:
            errors["labels"] = f"At most {MAX_LABELS} labels are allowed."
            break
        if not key.strip():
            errors[key_field] = "Label key is required."
        elif len(key) > MAX_LABEL_KEY or _CONTROL_CHARACTERS.search(key):
            errors[key_field] = (
                f"Label key must be at most {MAX_LABEL_KEY} characters without control characters."
            )
        elif key in labels:
            errors[key_field] = "Label keys must be unique."
        elif "\0" in value:
            errors[f"label-{index}-value"] = "Label value must not contain NUL."
        elif len(value) > MAX_LABEL_VALUE_CHARS:
            errors[f"label-{index}-value"] = (
                f"Label value must be at most {MAX_LABEL_VALUE_CHARS} characters."
            )
        else:
            labels[key] = value
            chars += len(key) + len(value)
    if chars > MAX_LABEL_CHARS:
        errors["labels"] = "Labels must total at most 64 KiB."
    try:
        SubmittedLabels(labels)
    except ValidationFailed as reserved:
        errors.update(reserved.fields)
    if errors:
        raise ValidationFailed(errors)
    return labels


def diff_labels(before: Mapping[str, str], after: Mapping[str, str]) -> tuple[LabelChange, ...]:
    """Return the added, changed and removed keys in key order."""
    return tuple(
        LabelChange(key, before.get(key), after.get(key))
        for key in sorted(before.keys() | after.keys())
        if before.get(key) != after.get(key)
    )


def keys_text(changes: Sequence[LabelChange]) -> str:
    """Return the changed keys, comma-joined and cut for an activity row."""
    return ",".join(change.key for change in changes)[:KEYS_TEXT_CHARS]


def count_changes(changes: Sequence[LabelChange]) -> tuple[int, int, int]:
    """Return how many of the changes add, change and remove a key."""
    added = sum(1 for c in changes if c.before is None)
    removed = sum(1 for c in changes if c.after is None)
    return added, len(changes) - added - removed, removed


def placement_readers(services: Sequence[SwarmService], keys: Sequence[str]) -> tuple[str, ...]:
    """Return the sorted names of services whose constraints or spread preferences name a key."""
    wanted = set(keys)
    names: set[str] = set()
    for service in services:
        placement = service.spec.task_template.get("Placement")
        if isinstance(placement, dict) and _reads(placement, wanted):
            names.add(service.spec.name)
    return tuple(sorted(names, key=lambda name: (name.casefold(), name)))


def _reads(placement: dict[str, Any], wanted: set[str]) -> bool:
    constraints = placement.get("Constraints")
    for constraint in constraints if isinstance(constraints, list) else ():
        match = _LABEL_CONSTRAINT.match(constraint) if isinstance(constraint, str) else None
        if match is not None and match[1] in wanted:
            return True
    preferences = placement.get("Preferences")
    for preference in preferences if isinstance(preferences, list) else ():
        spread = preference.get("Spread") if isinstance(preference, dict) else None
        descriptor = spread.get("SpreadDescriptor") if isinstance(spread, dict) else None
        if (
            isinstance(descriptor, str)
            and descriptor.startswith(_LABEL_DESCRIPTOR_PREFIX)
            and descriptor[len(_LABEL_DESCRIPTOR_PREFIX) :] in wanted
        ):
            return True
    return False


def placement_broken(
    constraints: Sequence[str],
    *,
    role: tuple[str, str] | None = None,
    labels: tuple[Mapping[str, str], Mapping[str, str]] | None = None,
) -> bool:
    """Report whether a (before, after) change of a node's role or labels breaks a constraint.

    Compares as Swarm does: a label key exactly, every other name and value without regard to
    case, and a missing label as an empty value. A constraint that cannot be parsed counts as
    broken.
    """
    for constraint in constraints:
        parsed = parse_constraint(constraint)
        if parsed is None:
            return True
        key, operator, value = parsed
        name = key.casefold()
        if role is not None and name == "node.role":
            before, after = role
        elif labels is not None and name.startswith(_LABEL_DESCRIPTOR_PREFIX):
            label = key[len(_LABEL_DESCRIPTOR_PREFIX) :]
            before, after = labels[0].get(label, ""), labels[1].get(label, "")
        else:
            continue
        matched, matches = (
            (text.casefold() == value.casefold()) is (operator == "==") for text in (before, after)
        )
        if matched and not matches:
            return True
    return False


def stored_labels(document: NodeDocument) -> dict[str, str]:
    """Return the labels a node document carries."""
    raw = document.spec.get("Labels")
    if not isinstance(raw, dict):
        return {}
    return {k: v for k, v in raw.items() if isinstance(k, str) and isinstance(v, str)}


def _node_argument(arguments: Arguments) -> str:
    return str(arguments["node_id"])[:25]


class NodeService:
    """Changes a node's availability, role, labels or membership, one audited operation each."""

    def __init__(
        self,
        *,
        database: Database,
        authoriser: Authoriser,
        inspector: EngineObjectInspector,
        locks: ObjectLockRegistry,
        activity: ActivityRecorder,
        clock: Clock,
        poke: Callable[[int], None],
        self_identity: SelfIdentitySource | None = None,
    ) -> None:
        self._database = database
        self._authoriser = authoriser
        self._inspector = inspector
        self._hosts = inspector.hosts
        self._locks = locks
        self._activity = activity
        self._clock = clock
        self._poke = poke
        self._self_identity = self_identity or no_identity

    @audited(
        action="node_availability_changed",
        target_type="node",
        target_id=_node_argument,
        environment_id=environment_argument,
    )
    async def set_availability(
        self,
        actor: Principal,
        environment_id: int,
        node_id: str,
        *,
        availability: str,
        expected_version: int,
        expected_availability: str,
    ) -> NodeChanged:
        """Set a node's availability to active, pause or drain; administrators only.

        `expected_version` and `expected_availability` are what the confirmation showed; a node
        that no longer matches refuses the change. Docker reschedules the tasks of a drained
        node; nothing is removed here. ValidationFailed keyed `availability` for another value.
        SelfProtected when asked to drain the node that runs the container dockmin runs in;
        SelfIdentityIncomplete when asked to drain any node while that one is unknown.
        """
        audit = current_audit()
        environment_id = await self._admit(actor, environment_id, node_id)
        if availability not in AVAILABILITIES:
            audit.reason = "invalid"
            raise ValidationFailed({"availability": "Choose active, pause or drain."})
        if availability == "drain":
            self._refuse_unknown(environment_id)
            if self._self_identity().protects_node(environment_id, node_id):
                audit.reason = SELF_PROTECTED_REASON
                raise SelfProtected.node()
        client = await audited_client(self._hosts, environment_id)
        holder = LockHolder(UserActor.of(actor), actor.username, "availability")
        async with hold_all(self._locks, [ObjectKey(environment_id, "node", node_id)], holder):
            node, document = await self._load(client, environment_id, node_id)
            hostname = hostname_text(node.description.hostname) or node.id[:12]
            before = str(document.spec.get("Availability") or "active")
            audit.detail.update(
                hostname=hostname,
                role=node.spec.role,
                availability_before=before,
                availability_after=availability,
            )
            if document.id != node_id or document.version != expected_version:
                audit.reason = "changed_since_review"
                raise NodeChangedSinceReview()
            if before != expected_availability:
                audit.reason = "changed_since_review"
                raise NodeChangedSinceReview()
            running = await self._running_tasks(client, environment_id, node_id)
            audit.detail["tasks_running"] = running
            if availability == before:
                audit.unchanged()
                return NodeChanged(
                    environment_id, node_id, hostname, before, availability, running, True
                )
            body: dict[str, Any] = dict(document.spec)
            body["Availability"] = availability
            await self._send(
                actor,
                client,
                environment_id,
                node_id,
                "node_availability_changed",
                partial(client.swarm_nodes.update, node_id, body, version=document.version),
                document.version,
            )
        return NodeChanged(environment_id, node_id, hostname, before, availability, running, False)

    @audited(
        action="node_role_changed",
        target_type="node",
        target_id=_node_argument,
        environment_id=environment_argument,
    )
    async def set_role(
        self,
        actor: Principal,
        environment_id: int,
        node_id: str,
        *,
        role: str,
        expected_version: int,
        expected_role: str,
    ) -> NodeRoleChanged:
        """Promote a ready worker or demote a manager; administrators only.

        `expected_version` and `expected_role` are what the confirmation showed. Refused before
        any Engine write, with NodeChangeRefused carrying the reason: `last_manager`,
        `connected_manager` (the manager this environment connects through), `quorum_lost`
        (fewer reachable managers than the new quorum) or `node_not_ready`. SelfProtected when
        the role breaks a placement constraint of the service dockmin runs as, on the node that
        runs it; SelfIdentityIncomplete for every role change while that node is unknown.
        """
        audit = current_audit()
        environment_id = await self._admit(actor, environment_id, node_id)
        if role not in ROLES:
            audit.reason = "invalid"
            raise ValidationFailed({"role": "Choose manager or worker."})
        self._refuse_unknown(environment_id)
        client = await audited_client(self._hosts, environment_id)
        holder = LockHolder(UserActor.of(actor), actor.username, "role")
        async with hold_all(self._locks, [ObjectKey(environment_id, "node", node_id)], holder):
            node, document = await self._load(client, environment_id, node_id)
            hostname = hostname_text(node.description.hostname) or node.id[:12]
            before = str(document.spec.get("Role") or node.spec.role)
            audit.detail.update(hostname=hostname, role_before=before, role_after=role)
            if (
                document.id != node_id
                or document.version != expected_version
                or before != expected_role
            ):
                audit.reason = "changed_since_review"
                raise NodeChangedSinceReview()
            nodes = await audited_swarm_read(client.swarm_nodes.list(), environment_id, self._poke)
            info = await audited_swarm_read(client.system.info(), environment_id, self._poke)
            plan = plan_role(nodes, node_id, role, info.swarm.node_id or None)
            if plan is None:
                audit.reason = "node_gone"
                raise NodeGone()
            if plan.role_before != before:
                audit.reason = "changed_since_review"
                raise NodeChangedSinceReview()
            audit.detail.update(
                managers_before=plan.managers_before,
                managers_after=plan.managers_after,
                reachable_before=plan.reachable_before,
                reachable_after=plan.reachable_after,
                quorum_after=plan.quorum_after,
                fault_tolerance_before=plan.fault_tolerance_before,
                fault_tolerance_after=plan.fault_tolerance_after,
            )
            result = NodeRoleChanged(
                environment_id,
                node_id,
                hostname,
                before,
                role,
                plan.managers_before,
                plan.managers_after,
                role == before,
            )
            if role == before:
                audit.unchanged()
                return result
            if plan.refusal is not None:
                audit.reason = plan.refusal
                raise NodeChangeRefused(plan.refusal)
            await self._refuse_eviction(client, environment_id, node_id, role=(before, role))
            body: dict[str, Any] = dict(document.spec)
            body["Role"] = role
            await self._send(
                actor,
                client,
                environment_id,
                node_id,
                "node_role_changed",
                partial(client.swarm_nodes.update, node_id, body, version=document.version),
                document.version,
            )
        return result

    @audited(
        action="node_labels_changed",
        target_type="node",
        target_id=_node_argument,
        environment_id=environment_argument,
    )
    async def set_labels(
        self,
        actor: Principal,
        environment_id: int,
        node_id: str,
        *,
        form: Mapping[str, str],
        expected_version: int,
        expected_labels: str,
    ) -> NodeLabelsChanged:
        """Replace a node's labels with the form's `label-N-key` and `label-N-value` rows.

        `expected_labels` is the digest the confirmation showed (`labels_digest` of the stored
        labels). ValidationFailed for a malformed or reserved label; NodeChangeRefused
        `labels_truncated` when the stored labels are too large to have been shown whole.
        SelfProtected when the labels break a placement constraint of the service dockmin runs
        as, on the node that runs it; SelfIdentityIncomplete while that node is unknown.
        """
        audit = current_audit()
        environment_id = await self._admit(actor, environment_id, node_id)
        try:
            labels = parse_labels(form)
        except ValidationFailed:
            audit.reason = "invalid"
            raise
        self._refuse_unknown(environment_id)
        client = await audited_client(self._hosts, environment_id)
        holder = LockHolder(UserActor.of(actor), actor.username, "labels")
        async with hold_all(self._locks, [ObjectKey(environment_id, "node", node_id)], holder):
            node, document = await self._load(client, environment_id, node_id)
            hostname = hostname_text(node.description.hostname) or node.id[:12]
            stored = stored_labels(document)
            audit.detail["hostname"] = hostname
            if labels_unfit(stored):
                audit.reason = "labels_truncated"
                raise NodeChangeRefused("labels_truncated")
            if (
                document.id != node_id
                or document.version != expected_version
                or labels_digest(stored) != expected_labels
            ):
                audit.reason = "changed_since_review"
                raise NodeChangedSinceReview()
            changes = diff_labels(stored, labels)
            added, changed, removed = count_changes(changes)
            affected: tuple[str, ...] = ()
            if changes:
                services = await audited_swarm_read(
                    client.swarm_services.list(), environment_id, self._poke
                )
                affected = placement_readers(services, [c.key for c in changes])
            audit.detail.update(
                labels_before=len(stored),
                labels_after=len(labels),
                labels_added=added,
                labels_changed=changed,
                labels_removed=removed,
                keys=keys_text(changes),
                services_affected=len(affected),
            )
            result = NodeLabelsChanged(
                environment_id, node_id, hostname, added, changed, removed, not changes
            )
            if not changes:
                audit.unchanged()
                return result
            await self._refuse_eviction(client, environment_id, node_id, labels=(stored, labels))
            body: dict[str, Any] = dict(document.spec)
            body["Labels"] = labels
            await self._send(
                actor,
                client,
                environment_id,
                node_id,
                "node_labels_changed",
                partial(client.swarm_nodes.update, node_id, body, version=document.version),
                document.version,
            )
        return result

    @audited(
        action="node_removed",
        target_type="node",
        target_id=_node_argument,
        environment_id=environment_argument,
    )
    async def remove(
        self,
        actor: Principal,
        environment_id: int,
        node_id: str,
        *,
        expected_version: int,
        expected_hostname: str,
    ) -> NodeRemoved:
        """Remove a worker whose status is down from the swarm; administrators only.

        Never forced. NodeChangeRefused with `node_is_manager` or `node_not_down`; SelfProtected
        for the node that runs the container dockmin runs in; SelfIdentityIncomplete while that
        node is unknown; NodeGone when the node is already absent.
        """
        audit = current_audit()
        environment_id = await self._admit(actor, environment_id, node_id)
        self._refuse_unknown(environment_id)
        if self._self_identity().protects_node(environment_id, node_id):
            audit.reason = SELF_PROTECTED_REASON
            raise SelfProtected(SELF_NODE_REMOVAL)
        client = await audited_client(self._hosts, environment_id)
        holder = LockHolder(UserActor.of(actor), actor.username, "remove")
        async with hold_all(self._locks, [ObjectKey(environment_id, "node", node_id)], holder):
            node, document = await self._load(client, environment_id, node_id)
            hostname = hostname_text(node.description.hostname) or node.id[:12]
            tasks = await audited_swarm_read(
                client.swarm_tasks.list(filters={"node": [node_id]}), environment_id, self._poke
            )
            audit.detail.update(
                hostname=hostname,
                role=node.spec.role,
                state=node.status.state,
                availability=node.spec.availability,
                tasks=len(tasks),
            )
            if node.spec.role == "manager":
                audit.reason = "node_is_manager"
                raise NodeChangeRefused("node_is_manager")
            if node.status.state != "down":
                audit.reason = "node_not_down"
                raise NodeChangeRefused("node_not_down")
            if (
                document.id != node_id
                or document.version != expected_version
                or hostname != expected_hostname
            ):
                audit.reason = "changed_since_review"
                raise NodeChangedSinceReview()
            await self._send(
                actor,
                client,
                environment_id,
                node_id,
                "node_removed",
                partial(client.swarm_nodes.remove, node_id),
                document.version,
            )
        return NodeRemoved(environment_id, node_id, hostname)

    def _refuse_unknown(self, environment_id: int) -> None:
        """Raise SelfIdentityIncomplete, recording it, while dockmin's own node is unknown."""
        if self._self_identity().swarm_unknown(environment_id):
            current_audit().reason = SelfIdentityIncomplete.reason
            raise SelfIdentityIncomplete.node()

    async def _refuse_eviction(
        self,
        client: EngineClient,
        environment_id: int,
        node_id: str,
        *,
        role: tuple[str, str] | None = None,
        labels: tuple[Mapping[str, str], Mapping[str, str]] | None = None,
    ) -> None:
        """Raise SelfProtected when the change makes Swarm move dockmin's own task off the node."""
        self._refuse_unknown(environment_id)
        identity = self._self_identity()
        own = identity.swarm_service.get(environment_id)
        if own is None or not identity.protects_node(environment_id, node_id):
            return
        audit = current_audit()
        try:
            service = await client.swarm_services.inspect(own)
        except EngineError as error:
            audit.reason = SELF_PROTECTED_REASON
            raise SelfProtected.node_unverified() from error
        constraints = constraints_of({"TaskTemplate": service.spec.task_template})
        if service.id != own or placement_broken(constraints, role=role, labels=labels):
            audit.reason = SELF_PROTECTED_REASON
            raise SelfProtected.node_placement()

    async def _admit(self, actor: Principal, environment_id: int, node_id: str) -> EnvironmentPass:
        checked = await require_swarm(self._authoriser, self._hosts, actor, environment_id)
        if SWARM_OBJECT_ID.fullmatch(node_id) is None:
            raise ResourceNotFound("not found")
        require_administrator(actor)
        return checked

    async def _load(
        self, client: EngineClient, environment_id: EnvironmentPass, node_id: str
    ) -> tuple[SwarmNode, NodeDocument]:
        audit = current_audit()
        self._inspector.forget_node(environment_id, node_id)
        try:
            node = await self._inspector.node(environment_id, node_id)
            document = await client.swarm_nodes.document(node_id)
        except ResourceNotFound:
            audit.reason = "node_gone"
            raise NodeGone() from None
        except EnvironmentUnavailable as error:
            audit.reason = error.kind
            raise
        except ObjectTooLarge:
            audit.reason = "too_large"
            raise
        except NotFound:
            audit.reason = "node_gone"
            raise NodeGone() from None
        except EngineError as error:
            raise self._failure(error, environment_id) from None
        return node, document

    async def _send(
        self,
        actor: Principal,
        client: EngineClient,
        environment_id: int,
        node_id: str,
        action: str,
        call: Callable[[], Awaitable[None]],
        version: int,
    ) -> None:
        try:
            await run_shielded(
                call, partial(self._interrupted, actor, environment_id, node_id, action)
            )
        except EngineError as error:
            raise await self._write_failure(
                error, client, environment_id, node_id, version
            ) from None
        self._inspector.forget_node(environment_id, node_id)

    async def _running_tasks(self, client: EngineClient, environment_id: int, node_id: str) -> int:
        tasks = await audited_swarm_read(
            client.swarm_tasks.list(filters={"node": [node_id]}), environment_id, self._poke
        )
        return sum(1 for t in tasks if t.status.state == "running" and t.desired_state == "running")

    def _failure(self, error: EngineError, environment_id: int) -> ProductError:
        audit = current_audit()
        classified = engine_failure(error, environment_id, self._poke)
        if classified is not None:
            audit.reason = classified[0]
            return classified[1]
        audit.reason = "engine_rejected"
        return unavailable_from(error)

    async def _write_failure(
        self,
        error: EngineError,
        client: EngineClient,
        environment_id: int,
        node_id: str,
        version: int,
    ) -> ProductError:
        audit = current_audit()
        logger.warning(
            "node_update_refused",
            extra={"error": type(error).__name__, "status": error.status_code},
        )
        if isinstance(error, NotFound):
            audit.reason = "node_gone"
            return NodeGone()
        classified = engine_failure(error, environment_id, self._poke)
        if classified is not None:
            audit.reason = classified[0]
            return classified[1]
        try:
            fresh = await client.swarm_nodes.document(node_id)
        except NotFound:
            audit.reason = "node_gone"
            return NodeGone()
        except EngineError:
            audit.reason = "engine_rejected"
            return NodeRefused(engine_detail(error))
        if fresh.version != version:
            audit.reason = "changed_since_review"
            return NodeChangedSinceReview()
        audit.reason = "engine_rejected"
        return NodeRefused(engine_detail(error))

    async def _interrupted(
        self,
        actor: Principal,
        environment_id: int,
        node_id: str,
        action: str,
        task: asyncio.Future[None],
    ) -> None:
        audit = current_audit()
        with anyio.CancelScope(shield=True):
            finished, error = await settled(task, SETTLE_SECONDS)
            detail: dict[str, DetailValue] = {**audit.detail, "interrupted": True}
            failure = None
            if not (finished and error is None):
                failure = failure_reason(error) if error is not None else "outcome_unknown"
            await write_settled_row(
                self._database,
                self._clock,
                actor,
                action=action,
                target_type="node",
                target_id=node_id,
                environment_id=environment_id,
                detail=detail,
                failure=failure,
            )
