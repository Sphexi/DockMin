"""Read-only views of service specifications and host configurations as the Engine sends them.

A part that is missing, null or of the wrong type reads as empty, so a check that must refuse
such a part reads the raw document.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

__all__ = [
    "ContainerSpecView",
    "HostConfigView",
    "ServiceSpecView",
    "TaskTemplateView",
    "entries_of",
    "items_of",
    "mapping_of",
]


def mapping_of(value: object) -> Mapping[str, Any]:
    """Return the value if it is a mapping, else an empty one."""
    return value if isinstance(value, Mapping) else {}


def items_of(value: object) -> Sequence[Any]:
    """Return the value if it is a list or tuple, else an empty sequence."""
    return value if isinstance(value, list | tuple) else ()


def entries_of(value: object) -> list[Mapping[str, Any]]:
    """Return the mapping items of a list or tuple, or an empty list for any other value."""
    return [entry for entry in items_of(value) if isinstance(entry, Mapping)]


@dataclass(frozen=True, slots=True)
class ContainerSpecView:
    """A task's `ContainerSpec`."""

    document: Mapping[str, Any] = field(repr=False)

    @property
    def image(self) -> str | None:
        """Return `Image`, None when it is not text."""
        image = self.document.get("Image")
        return image if isinstance(image, str) else None

    @property
    def labels(self) -> Mapping[str, Any]:
        """Return `Labels`."""
        return mapping_of(self.document.get("Labels"))

    @property
    def env(self) -> Sequence[Any]:
        """Return `Env`."""
        return items_of(self.document.get("Env"))

    @property
    def mounts(self) -> Sequence[Any]:
        """Return `Mounts`."""
        return items_of(self.document.get("Mounts"))

    @property
    def configs(self) -> Sequence[Any]:
        """Return `Configs`."""
        return items_of(self.document.get("Configs"))

    @property
    def secrets(self) -> Sequence[Any]:
        """Return `Secrets`."""
        return items_of(self.document.get("Secrets"))


@dataclass(frozen=True, slots=True)
class TaskTemplateView:
    """A service's `TaskTemplate`."""

    document: Mapping[str, Any] = field(repr=False)

    @property
    def container(self) -> ContainerSpecView:
        """Return `ContainerSpec`."""
        return ContainerSpecView(mapping_of(self.document.get("ContainerSpec")))

    @property
    def limits(self) -> Mapping[str, Any]:
        """Return `Resources.Limits`."""
        return mapping_of(mapping_of(self.document.get("Resources")).get("Limits"))

    @property
    def reservations(self) -> Mapping[str, Any]:
        """Return `Resources.Reservations`."""
        return mapping_of(mapping_of(self.document.get("Resources")).get("Reservations"))

    @property
    def restart_policy(self) -> Mapping[str, Any]:
        """Return `RestartPolicy`."""
        return mapping_of(self.document.get("RestartPolicy"))

    @property
    def placement(self) -> Mapping[str, Any]:
        """Return `Placement`."""
        return mapping_of(self.document.get("Placement"))

    @property
    def constraints(self) -> tuple[str, ...]:
        """Return the text entries of `Placement.Constraints`, as written."""
        constraints = items_of(self.placement.get("Constraints"))
        return tuple(item for item in constraints if isinstance(item, str))

    @property
    def spread_descriptors(self) -> tuple[Any, ...]:
        """Return the `Spread.SpreadDescriptor` of each entry of `Placement.Preferences`."""
        return tuple(
            mapping_of(mapping_of(entry).get("Spread")).get("SpreadDescriptor")
            for entry in items_of(self.placement.get("Preferences"))
        )

    @property
    def networks(self) -> Sequence[Any]:
        """Return `Networks`."""
        return items_of(self.document.get("Networks"))

    @property
    def force_update(self) -> int:
        """Return the `ForceUpdate` counter, 0 when it is not a count."""
        value = self.document.get("ForceUpdate")
        return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


@dataclass(frozen=True, slots=True)
class ServiceSpecView:
    """A `ServiceSpec`."""

    document: Mapping[str, Any] = field(repr=False)

    @property
    def labels(self) -> Mapping[str, Any]:
        """Return `Labels`."""
        return mapping_of(self.document.get("Labels"))

    @property
    def task(self) -> TaskTemplateView:
        """Return `TaskTemplate`."""
        return TaskTemplateView(mapping_of(self.document.get("TaskTemplate")))

    @property
    def mode(self) -> Mapping[str, Any]:
        """Return `Mode`."""
        return mapping_of(self.document.get("Mode"))

    @property
    def update_config(self) -> Mapping[str, Any]:
        """Return `UpdateConfig`."""
        return mapping_of(self.document.get("UpdateConfig"))

    @property
    def endpoint(self) -> Mapping[str, Any]:
        """Return `EndpointSpec`."""
        return mapping_of(self.document.get("EndpointSpec"))

    @property
    def ports(self) -> Sequence[Any]:
        """Return `EndpointSpec.Ports`."""
        return items_of(self.endpoint.get("Ports"))


@dataclass(frozen=True, slots=True)
class HostConfigView:
    """A container's `HostConfig`."""

    document: Mapping[str, Any] = field(repr=False)

    @property
    def network_mode(self) -> str:
        """Return `NetworkMode`, empty when it is not text."""
        mode = self.document.get("NetworkMode")
        return mode if isinstance(mode, str) else ""

    @property
    def binds(self) -> Sequence[Any]:
        """Return `Binds`."""
        return items_of(self.document.get("Binds"))

    @property
    def mounts(self) -> Sequence[Any]:
        """Return `Mounts`."""
        return items_of(self.document.get("Mounts"))
