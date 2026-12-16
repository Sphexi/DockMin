"""Pure checks and projections of the Swarm stack planner."""

import ipaddress
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from app.compose_cli.parsers import ResolvedProject
from app.db.repositories.environment import Environment
from app.db.repositories.stack import StoredStack
from app.docker_engine.client import EngineClient
from app.docker_engine.models import (
    Network,
    ServiceDocument,
)
from app.services.access import SWARM_NAMESPACE_LABEL
from app.services.acting import Acting, is_administrator
from app.services.environment_pass import EnvironmentPass
from app.services.service_restrictions import KNOWN_FIELD_NAMES, references
from app.services.stack_deploy import (
    MIN_SECRET_TERM,
    FindingView,
    ServiceSummary,
    StackRejected,
)
from app.services.stack_document import (
    CompanionFile,
    ComposeDocumentRejected,
    path_part,
    swarm_stack_name,
)
from app.services.stack_restrictions import (
    StackFinding,
    limits,
    refused_stack_options,
    reserved_labels,
    swarm_refusals,
)
from app.services.stack_views import VariableSet
from app.services.swarm_stack_translate import (
    FileItem,
    ServiceItem,
    Source,
    Translation,
    TranslationInput,
    TranslationRejected,
    compose_path,
    translate,
)
from app.services.swarm_stacks import (
    NamespaceMembers,
)

VXLAN_OPTION: Final = "com.docker.network.driver.overlay.vxlanid_list"
NETWORK_DIFFERS: Final = (
    "This network exists with other settings, and Docker cannot change a network in place."
)
MODE_CHANGE: Final = (
    "A service cannot change between {old} and {new} mode. "
    "Remove it from the file, redeploy with orphan removal, then add it again."
)
JOB_MODES: Final = frozenset({"replicated-job", "global-job"})
SECRET_IN_CONFIG: Final = (
    "This config contains the value of a secret variable, which every reader of configs would see."
)
SECRET_IN_SERVICE: Final = (
    "This value contains the value of a secret variable, which every reader of services would see."
)
SECRET_IN_OBJECT: Final = (
    "This setting contains the value of a secret variable, which every reader of {kind} would see."
)
ENVIRONMENT_PATH: Final = "TaskTemplate.ContainerSpec.Env"
_USER_KEYED_MAPS: Final = frozenset({"Labels", "Sysctls", "Options", "DriverOpts"})
_NETWORK_SETTINGS: Final[Mapping[str, str]] = {
    "Driver": "driver",
    "Labels": "labels",
    "Options": "driver_opts",
    "IPAM": "ipam",
}
_FIXED_KEYS: Final = KNOWN_FIELD_NAMES | {
    "IPAM",
    "Driver",
    "Config",
    "Subnet",
    "Gateway",
    "IPRange",
}
_EQUIVALENT_OPTIONS: Final[Mapping[str, str]] = {"volume_driver": "volume_option"}


@dataclass(slots=True)
class _Loaded:
    """The inputs of one planning run after the cheap checks, before any Engine read."""

    environment_id: EnvironmentPass
    environment: Environment
    client: EngineClient
    stack: StoredStack | None
    name: str
    text: str
    values: VariableSet = field(repr=False)
    secret_names: frozenset[str]
    tokens: dict[str, str] = field(repr=False)
    files: tuple[CompanionFile, ...] = field(default=(), repr=False)
    file_tokens: dict[str, str] = field(default_factory=dict, repr=False)


@dataclass(frozen=True, slots=True)
class _Delivery:
    """What the companion files give a run: sources for the translator and strings to redact."""

    sources: Mapping[str, Source] = field(repr=False)
    companions: tuple[str, ...]
    secrets: frozenset[str] = field(repr=False)
    secret_keys: frozenset[str] = field(repr=False, default=frozenset())
    whole_files: frozenset[str] = field(repr=False, default=frozenset())


@dataclass(slots=True)
class _Checks:
    findings: list[StackFinding] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)
    gaps: int = 0


@dataclass(slots=True)
class _Cluster:
    members: NamespaceMembers
    documents: dict[str, ServiceDocument]


def _is_image_id(reference: str) -> bool:
    return reference.startswith("sha256:") and ":" not in reference[7:]


def _checked_name(name: str) -> str:
    try:
        return swarm_stack_name(name)
    except ComposeDocumentRejected as rejected:
        raise StackRejected(rejected.fields, rejected.reason) from None


def _id_of(item: Network | None) -> str | None:
    return item.id if item is not None else None


def _everyone(project: ResolvedProject, actor: Acting, delivery: _Delivery) -> None:
    refused = swarm_refusals(
        project,
        companions=delivery.companions,
        generated={(item.section, item.key): name for name, item in delivery.sources.items()},
    )
    if refused:
        raise StackRejected(refused, "refused_construct")
    problems = limits(project, kind="swarm", administrator=is_administrator(actor))
    if problems:
        raise StackRejected(problems, "invalid")
    labels = reserved_labels(project, kind="swarm")
    if labels:
        raise _restricted_error(labels, {})


def _translation(
    actor: Acting,
    loaded: _Loaded,
    project: ResolvedProject,
    directory: Path,
    delivery: _Delivery,
    checks: _Checks,
    client: EngineClient,
    protected: tuple[str, ...],
) -> Translation:
    try:
        return translate(
            TranslationInput(
                namespace=loaded.name,
                project=project,
                variables=loaded.values.values,
                secret_variables=loaded.secret_names,
                variable_tokens=loaded.tokens,
                project_directory=directory,
                api_version=_api_version(client),
                protected_paths=protected,
                sources=delivery.sources,
                companions=delivery.companions,
            )
        )
    except TranslationRejected as rejected:
        if not is_administrator(actor) and checks.findings:
            raise _restricted_error(checks.findings, rejected.fields) from None
        raise StackRejected(rejected.fields, rejected.reason) from None


def _api_version(client: EngineClient) -> tuple[int, int]:
    daemon = client.daemon
    if daemon is None:
        return 1, 0
    major, _, minor = daemon.negotiated_api_version.partition(".")
    if major.isdecimal() and minor.isdecimal():
        return int(major), int(minor)
    return 1, 0


def _whole_secret_files(files: Sequence[CompanionFile]) -> frozenset[str]:
    return frozenset(
        text
        for item in files
        if item.secret
        for text in (item.content, item.content.strip())
        if text
    )


def _secret_in_output(translation: Translation, secrets: frozenset[str]) -> None:
    """Refuse an object of the stack that would show a secret value to its readers.

    Values shorter than MIN_SECRET_TERM are not searched for: they occur by chance in ordinary
    names and images.
    """
    wanted = [value for value in secrets if len(value) >= MIN_SECRET_TERM]
    if not wanted:
        return
    found: dict[str, str] = {}
    encoded = [value.encode("utf-8") for value in wanted]
    for file in translation.files:
        if file.kind != "config" or file.external or file.data is None:
            continue
        content = file.data.reveal()
        if any(value in content for value in encoded):
            found[f"configs.{file.key}"] = SECRET_IN_CONFIG
    for kind, path, text in _object_strings(translation):
        if any(value in text for value in wanted):
            found.setdefault(path, SECRET_IN_OBJECT.format(kind=kind))
    for item in translation.services:
        for path, text in _readable_strings(item.spec, ""):
            if any(value in text for value in wanted):
                found.setdefault(compose_path(item, path), SECRET_IN_SERVICE)
    if found:
        raise StackRejected(found, "secret_in_config")


def _object_strings(translation: Translation) -> Iterator[tuple[str, str, str]]:
    """Yield each string sent in a network, config or secret, with its kind and Compose path.

    Object names are left out: every object is used by a service, whose specification names it.
    """
    for network in translation.networks:
        base = f"networks.{path_part(network.key)}"
        for key, value in network.body.items():
            if key != "Name":
                where = f"{base}.{_NETWORK_SETTINGS.get(key, key)}"
                for _, text in _readable_strings({key: value}, ""):
                    yield "networks", where, text
    for file in translation.files:
        if file.external:
            continue
        section = f"{file.kind}s"
        base = f"{section}.{path_part(file.key)}"
        driver = file.driver
        for setting, sent in (
            ("labels", {"Labels": file.labels}),
            ("driver", {"Name": driver.name if driver else None}),
            ("driver_opts", {"Options": driver.options if driver else None}),
        ):
            for _, text in _readable_strings(sent, ""):
                yield section, f"{base}.{setting}", text


def _readable_strings(
    value: Any, path: str, *, user_keyed: bool = False
) -> Iterator[tuple[str, str]]:
    """Yield every string the file can put before a reader of the object, with its Engine path.

    A key is left out only when it is the Engine's own field name outside a map whose keys the
    file writes (`user_keyed`), or the namespace label, which the file may not set. Environment
    values are left out: they carry secrets by design and are redacted when shown.
    """
    if path == ENVIRONMENT_PATH:
        return
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, Mapping):
        for key, entry in value.items():
            if isinstance(key, str):
                where = f"{path}.{key}" if path else key
                fixed = key == SWARM_NAMESPACE_LABEL if user_keyed else key in _FIXED_KEYS
                if not fixed:
                    yield where, key
                yield from _readable_strings(
                    entry, where, user_keyed=not user_keyed and key in _USER_KEYED_MAPS
                )
    elif isinstance(value, list | tuple):
        for ordinal, entry in enumerate(value):
            yield from _readable_strings(entry, f"{path}[{ordinal}]")


def _network_users(translation: Translation, name: str) -> list[ServiceItem]:
    return [
        item
        for item in translation.services
        if any(
            attachment.get("Target") == name
            for attachment in item.spec["TaskTemplate"].get("Networks", ())
        )
    ]


def _file_users(translation: Translation, file: FileItem) -> list[ServiceItem]:
    group, name_key = (
        ("Configs", "ConfigName") if file.kind == "config" else ("Secrets", "SecretName")
    )
    return [
        item
        for item in translation.services
        if any(
            reference.get(name_key) == file.name
            for reference in item.spec["TaskTemplate"]["ContainerSpec"].get(group, ())
        )
    ]


def _holds_network(cluster: _Cluster, service: str, network_id: str) -> bool:
    document = cluster.documents.get(service)
    return document is not None and any(
        target == network_id for target, _ in references(document.spec).networks
    )


def _holds_file(
    cluster: _Cluster, service: str, kind: str, object_id: str, object_name: str
) -> bool:
    document = cluster.documents.get(service)
    if document is None:
        return False
    held = references(document.spec)
    pairs = held.configs if kind == "config" else held.secrets
    return any((i, n) == (object_id, object_name) for i, n, _ in pairs)


def _options_by_service(findings: Sequence[StackFinding]) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for finding in findings:
        parts = finding.path.split(".")
        if len(parts) >= 2 and parts[0] == "services":
            found.setdefault(parts[1], set()).add(finding.option)
    return found


def _covered(options: Mapping[str, set[str]], service: str, option: str) -> bool:
    held = options.get(service, set())
    return option in held or _EQUIVALENT_OPTIONS.get(option) in held


def _volume_error_path(item: ServiceItem, field_name: str) -> str:
    ordinal = field_name.removeprefix("mount-").removesuffix("-source")
    if ordinal.isdecimal():
        return compose_path(item, f"TaskTemplate.ContainerSpec.Mounts[{ordinal}].Source")
    return f"services.{item.key}"


def _network_differences(translation: Translation, cluster: _Cluster) -> None:
    own = {network.name: network for network in cluster.members.networks}
    differs: dict[str, str] = {}
    for item in translation.networks:
        held = own.get(item.name)
        if not item.external and held is not None and _network_differs(held, item.body):
            differs[f"networks.{item.key}"] = NETWORK_DIFFERS
    if differs:
        raise StackRejected(differs, "network_differs")


def _network_differs(held: Network, body: Mapping[str, Any]) -> bool:
    """Compare what the Engine keeps of a network with what the file states.

    The Engine adds the vxlan id option, a gateway and, when no subnet is given, an allocated
    subnet, so an unstated subnet, gateway or range matches anything.
    """
    if (
        held.driver != body.get("Driver", "overlay")
        or held.internal != bool(body.get("Internal", False))
        or held.attachable != bool(body.get("Attachable", False))
        or held.enable_ipv6 != bool(body.get("EnableIPv6", False))
    ):
        return True
    options = {k: v for k, v in held.options.items() if k != VXLAN_OPTION}
    if options != dict(body.get("Options", {})):
        return True
    stated_driver = body.get("IPAM", {}).get("Driver")
    if stated_driver is not None and held.ipam_driver != stated_driver:
        return True
    stated = body.get("IPAM", {}).get("Config", ())
    pools = {_subnet(pool.subnet): pool for pool in held.ipam}
    for entry in stated:
        pool = pools.get(_subnet(entry["Subnet"]))
        if pool is None:
            return True
        if "Gateway" in entry and pool.gateway != entry["Gateway"]:
            return True
        if "IPRange" in entry and _subnet(pool.ip_range) != _subnet(entry["IPRange"]):
            return True
    return False


def _subnet(text: str) -> str:
    try:
        return str(ipaddress.ip_network(text, strict=False))
    except ValueError:
        return text


def mode_type(mode: Any) -> str | None:
    """Name the scheduling mode in a spec's `Mode`, telling the two job modes from the others."""
    if not isinstance(mode, Mapping):
        return None
    for key, name in (
        ("ReplicatedJob", "replicated-job"),
        ("GlobalJob", "global-job"),
        ("Replicated", "replicated"),
        ("Global", "global"),
    ):
        if key in mode:
            return name
    return None


def _mode_changes(translation: Translation, cluster: _Cluster) -> None:
    own = {service.spec.name: service for service in cluster.members.services}
    changed: dict[str, str] = {}
    for item in translation.services:
        held = own.get(item.name)
        if held is None:
            continue
        old = mode_type(held.spec.mode)
        new = mode_type(item.spec.get("Mode"))
        if old != new:
            changed[f"services.{item.key}.deploy.mode"] = MODE_CHANGE.format(
                old=old or "unknown", new=new or "unknown"
            )
    if changed:
        raise StackRejected(changed, "invalid")


def _current_image(document: ServiceDocument | None, held: Any) -> str | None:
    if document is not None:
        container = document.spec.get("TaskTemplate", {}).get("ContainerSpec", {})
        image = container.get("Image") if isinstance(container, Mapping) else None
        return image if isinstance(image, str) else None
    if held is not None:
        image = held.spec.task_template.get("ContainerSpec", {}).get("Image")
        return image if isinstance(image, str) else None
    return None


def _force_update(document: ServiceDocument | None) -> int:
    if document is None:
        return 0
    task = document.spec.get("TaskTemplate", {})
    counter = task.get("ForceUpdate") if isinstance(task, Mapping) else None
    return counter if isinstance(counter, int) and not isinstance(counter, bool) else 0


def _referenced_by(services: Sequence[Any]) -> set[str]:
    ids: set[str] = set()
    for service in services:
        container = service.spec.task_template.get("ContainerSpec", {})
        if not isinstance(container, Mapping):
            continue
        for group, id_key in (("Configs", "ConfigID"), ("Secrets", "SecretID")):
            for reference in container.get(group) or ():
                if isinstance(reference, Mapping) and isinstance(reference.get(id_key), str):
                    ids.add(reference[id_key])
    return ids


def _networks_of(services: Sequence[Any]) -> set[str]:
    targets: set[str] = set()
    for service in services:
        attachments = service.spec.task_template.get("Networks")
        if not isinstance(attachments, list):
            continue
        targets.update(
            entry["Target"]
            for entry in attachments
            if isinstance(entry, Mapping) and isinstance(entry.get("Target"), str)
        )
    return targets


def _own_files(members: NamespaceMembers) -> dict[tuple[str, str], tuple[str, str]]:
    return {
        **{("config", c.name): (c.id, c.name) for c in members.configs},
        **{("secret", s.name): (s.id, s.name) for s in members.secrets},
    }


def _restricted_error(findings: Sequence[StackFinding], errors: Mapping[str, str]) -> StackRejected:
    views = [FindingView(f.path, f.option, f.label, f.message) for f in findings]
    fields: dict[str, str] = {}
    for found in findings:
        message = found.message
        if found.engine_path:
            message = f"{message} ({found.engine_path})"
        fields[found.path] = message
    fields.update(errors)
    return StackRejected(
        fields, "restricted", findings=views, restricted=refused_stack_options(findings)
    )


def _raise_restricted(checks: _Checks) -> None:
    if checks.findings or checks.errors:
        raise _restricted_error(checks.findings, checks.errors)


def _summary_of(item: ServiceItem) -> ServiceSummary:
    spec = item.spec
    ports = tuple(
        f"{head}{port.get('TargetPort')}/{port.get('Protocol', 'tcp')}"
        for port in spec.get("EndpointSpec", {}).get("Ports", ())
        for head in [f"{port['PublishedPort']}:" if port.get("PublishedPort") else ""]
    )
    container = spec["TaskTemplate"]["ContainerSpec"]
    return ServiceSummary(
        name=item.key,
        image=item.image,
        ports=ports[:8],
        networks=tuple(a["Target"] for a in spec["TaskTemplate"].get("Networks", ())),
        volumes=len(container.get("Mounts", ())),
    )
