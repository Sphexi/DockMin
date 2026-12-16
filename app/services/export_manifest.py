"""The manifest of a stack or container export archive, and the layout of its members."""

import json
import re
from collections.abc import Collection
from datetime import datetime
from enum import StrEnum
from typing import Final, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.auth.errors import ProductError
from app.services.export_sealing import (
    IntegrityKey,
    SealedValues,
    SealError,
    is_valid_archive_id,
    open_archive,
    open_sealed,
    verify_sealed,
)
from app.services.volume_manifest import FORMAT_VERSION as VOLUME_FORMAT_VERSION
from app.services.volume_manifest import VolumeManifest

FORMAT_VERSION: Final = 2
INTEGRITY_RECORD_SINCE: Final = 2
MANIFEST_NAME: Final = "manifest.json"
STACK_FILE_MEMBER: Final = "stack/compose.yaml"
FILES_DIRECTORY: Final = "stack/files"
CONTEXTS_DIRECTORY: Final = "stack/contexts"
VOLUMES_DIRECTORY: Final = "volumes"

MANIFEST_MAX_BYTES: Final = 16 * 1024 * 1024
MAX_COMPOSE_FILE_BYTES: Final = 131_072
MAX_COMPANION_FILE_BYTES: Final = 65_536
MAX_CONTEXT_BYTES: Final = 16 * 1024 * 1024
MAX_CONTEXTS_BYTES: Final = 64 * 1024 * 1024
MAX_VARIABLES: Final = 1000
MAX_COMPANION_FILES: Final = 20
MAX_CONTEXTS: Final = 32
MAX_VOLUMES: Final = 64
MAX_ENVIRONMENT: Final = 100

NOT_EXPORTED: Final = (
    "resource controls and team grants",
    "automation rules and webhooks",
    "image bindings and credential sets",
    "activity rows",
    "dismissals",
)

type ExportKind = Literal["compose_stack", "swarm_stack", "container"]
type SecretsMode = Literal["none", "sealed", "omitted"]

_SHA256 = r"[0-9a-f]{64}"
_VOLUME_PREFIX = re.compile(rf"{VOLUMES_DIRECTORY}/[0-9]{{1,3}}")
_INDEX_PREFIX = re.compile(r"[0-9]{1,3}")


class ExportRefusal(StrEnum):
    """Why an export archive was refused."""

    NOT_GZIP = "not_gzip"
    MALFORMED = "malformed"
    NOT_AN_EXPORT = "not_an_export"
    MANIFEST_INVALID = "manifest_invalid"
    NEWER_VERSION = "newer_version"
    MEMBER_MISMATCH = "member_mismatch"
    TOO_LARGE = "too_large"


class ExportFormatError(ProductError):
    """An archive is not a readable export; `version` is set when a newer one was refused.

    `nested` marks a version refused in a volume's own manifest rather than the archive's.
    """

    def __init__(
        self, reason: ExportRefusal, version: int | None = None, *, nested: bool = False
    ) -> None:
        super().__init__(_message(reason, version, nested))
        self.reason = reason
        self.version = version
        self.nested = nested


def _message(reason: ExportRefusal, version: int | None, nested: bool) -> str:
    if reason is ExportRefusal.NEWER_VERSION and version is not None:
        if nested:
            return (
                f"A volume's format version in the archive is {version}; "
                f"this build reads up to {VOLUME_FORMAT_VERSION}."
            )
        return (
            f"The archive's format version is {version}; this build reads up to {FORMAT_VERSION}."
        )
    return _MESSAGES[reason]


_MESSAGES: Final = {
    ExportRefusal.NOT_GZIP: "The file is not a gzip archive.",
    ExportRefusal.MALFORMED: "The file is not a readable export archive.",
    ExportRefusal.NOT_AN_EXPORT: "The archive does not start with manifest.json.",
    ExportRefusal.MANIFEST_INVALID: "The archive's manifest.json is not a valid export manifest.",
    ExportRefusal.NEWER_VERSION: "The archive's format version is newer than this build reads.",
    ExportRefusal.MEMBER_MISMATCH: "The archive's members do not match its manifest.",
    ExportRefusal.TOO_LARGE: "The archive holds a member larger than the manifest allows.",
}


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class MemberRef(_Model):
    """A document member: its path in the archive, byte size and SHA-256."""

    member: str = Field(description="Path of the member in the archive.")
    size: int = Field(ge=1, description="Size of the member in bytes.")
    sha256: str = Field(pattern=_SHA256, description="SHA-256 of the member, 64 hex digits.")


class VariableEntry(_Model):
    """A stack variable; a plain value is inline, a secret's value is sealed or absent."""

    name: str = Field(pattern=r"[A-Za-z_][A-Za-z0-9_]{0,127}", description="Variable name.")
    secret: bool = Field(description="True when the value is sealed or left out of the archive.")
    value: str | None = Field(
        default=None,
        max_length=8192,
        repr=False,
        description="The plain value; absent for a secret variable.",
    )

    @model_validator(mode="after")
    def _plain_has_a_value_and_a_secret_has_none(self) -> Self:
        if self.secret == (self.value is not None):
            raise ValueError("a plain variable has a value and a secret has none")
        return self


class CompanionFile(_Model):
    """A companion file; a secret's content is sealed or absent and has no member or digest."""

    name: str = Field(pattern=r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", description="File name.")
    secret: bool = Field(description="True when the content is sealed or left out of the archive.")
    size: int = Field(ge=1, le=MAX_COMPANION_FILE_BYTES, description="Stored size in bytes.")
    member: str | None = Field(
        default=None,
        description="Member path `stack/files/{name}`; absent for a secret file.",
    )
    sha256: str | None = Field(
        default=None,
        pattern=_SHA256,
        description="SHA-256 of the member, 64 hex digits; absent for a secret file.",
    )

    @model_validator(mode="after")
    def _plain_files_have_a_member(self) -> Self:
        if self.secret:
            if self.member is not None or self.sha256 is not None:
                raise ValueError("a secret file has no member or digest")
        elif self.member != f"{FILES_DIRECTORY}/{self.name}" or self.sha256 is None:
            raise ValueError("a plain file has its member and digest")
        return self


class ContextEntry(_Model):
    """A build context archive exactly as stored; `member` is `stack/contexts/<index>`."""

    name: str = Field(min_length=1, max_length=128, description="Build context name.")
    member: str = Field(description="Member path `stack/contexts/{index}`.")
    compressed: bool = Field(description="True when the archive is gzip-compressed.")
    member_count: int = Field(
        ge=1, le=10_000, description="Number of entries in the context archive."
    )
    extracted_size: int = Field(ge=1, le=268_435_456, description="Total extracted size in bytes.")
    size: int = Field(
        ge=1, le=MAX_CONTEXT_BYTES, description="Size of the archive as uploaded, in bytes."
    )
    sha256: str = Field(pattern=_SHA256, description="SHA-256 of the archive, 64 hex digits.")

    @model_validator(mode="after")
    def _member_is_an_index(self) -> Self:
        directory, _, index = self.member.rpartition("/")
        if directory != CONTEXTS_DIRECTORY or _INDEX_PREFIX.fullmatch(index) is None:
            raise ValueError("a context member is stack/contexts/<index>")
        return self


class StackSection(_Model):
    """What a stack export carries of the stack."""

    stack_kind: Literal["compose", "swarm"] = Field(description="Kind of the stack.")
    compose_file: MemberRef = Field(description="The stack file, member `stack/compose.yaml`.")
    variables: list[VariableEntry] = Field(
        max_length=MAX_VARIABLES, description="Stack variables, sorted by name."
    )
    files: list[CompanionFile] = Field(
        max_length=MAX_COMPANION_FILES, description="Companion files, sorted by name."
    )
    contexts: list[ContextEntry] = Field(
        max_length=MAX_CONTEXTS, description="Build context archives."
    )

    @model_validator(mode="after")
    def _names_are_unique_and_contexts_fit(self) -> Self:
        for label, names in (
            ("variable", [item.name for item in self.variables]),
            ("file", [item.name.casefold() for item in self.files]),
            ("context", [item.name.casefold() for item in self.contexts]),
            ("context member", [item.member for item in self.contexts]),
        ):
            if len(set(names)) != len(names):
                raise ValueError(f"{label} names must be unique")
        if self.compose_file.member != STACK_FILE_MEMBER:
            raise ValueError("the stack file member is stack/compose.yaml")
        if self.compose_file.size > MAX_COMPOSE_FILE_BYTES:
            raise ValueError("the stack file exceeds 128 KiB")
        if sum(item.size for item in self.contexts) > MAX_CONTEXTS_BYTES:
            raise ValueError("build contexts exceed 64 MiB in total")
        return self


class EnvironmentEntry(_Model):
    """A container environment variable; the administrator marks which values are secret."""

    name: str = Field(min_length=1, max_length=512, description="Variable name.")
    secret: bool = Field(
        description="True when the value was marked secret; it is then sealed or left out."
    )
    value: str | None = Field(
        default=None,
        max_length=65_536,
        repr=False,
        description="The plain value; absent for a secret variable.",
    )

    @model_validator(mode="after")
    def _plain_has_a_value_and_a_secret_has_none(self) -> Self:
        if self.secret == (self.value is not None):
            raise ValueError("a plain variable has a value and a secret has none")
        return self


class IpamPoolEntry(_Model):
    """One address pool of a network."""

    subnet: str = Field(default="", description="Pool subnet; empty when not set.")
    gateway: str = Field(default="", description="Pool gateway; empty when not set.")
    ip_range: str = Field(default="", description="Pool address range; empty when not set.")


class NetworkEntry(_Model):
    """A user-defined network a container is attached to, with its create options.

    Options named as credentials, and the labels that grant access, are removed and listed.
    """

    name: str = Field(min_length=1, max_length=256, description="Network name.")
    driver: str = Field(description="Network driver.")
    internal: bool = Field(default=False, description="True for an internal network.")
    attachable: bool = Field(default=False, description="True when containers may attach later.")
    enable_ipv6: bool = Field(default=False, description="True when IPv6 is enabled.")
    ipam_driver: str = Field(default="", description="IPAM driver; empty for the default.")
    pools: list[IpamPoolEntry] = Field(
        default_factory=list, max_length=64, description="IPAM address pools."
    )
    labels: dict[str, str] = Field(
        default_factory=dict,
        description="Network labels, without the labels that grant access.",
    )
    options: dict[str, str] = Field(
        default_factory=dict, description="Driver options, with credentials removed."
    )
    removed_option_keys: list[str] = Field(
        default_factory=list,
        description="Keys of the options removed from `options`; never a value.",
    )


class ContainerSection(_Model):
    """What a container export carries: the create form's state and the networks it uses.

    `form` holds every form field except the environment rows, which are in `environment`.
    """

    form: dict[str, str] = Field(
        description=(
            "Strings keyed by the create form's field names; an empty value is absent. "
            "Repeated rows are keyed `{prefix}-{index}-{column}`."
        )
    )
    environment: list[EnvironmentEntry] = Field(
        max_length=MAX_ENVIRONMENT, description="Environment variables, in form order."
    )
    networks: list[NetworkEntry] = Field(
        max_length=16, description="User-defined networks the container is attached to."
    )

    @model_validator(mode="after")
    def _form_has_no_environment_rows(self) -> Self:
        if any(re.fullmatch(r"env-[0-9]+-(key|value)", key) for key in self.form):
            raise ValueError("environment rows belong in the environment list")
        return self


class ImageReference(_Model):
    """An image an exported object uses: as written, its tag and the digest present at export."""

    reference: str = Field(
        min_length=1, max_length=512, description="Image reference as the source writes it."
    )
    tag: str | None = Field(default=None, description="The reference's tag, when it has one.")
    digest: str | None = Field(
        default=None,
        pattern=rf"sha256:{_SHA256}",
        description="The `sha256:` digest present on the host at export; absent when none.",
    )
    used_by: list[str] = Field(
        default_factory=list,
        description="Names of the services, or of the container, that use the image.",
    )


class VolumeSection(_Model):
    """A volume's data and its own manifest; the members are laid out as a volume export."""

    prefix: str = Field(description="Member prefix `volumes/{index}`.")
    manifest: VolumeManifest = Field(description="The volume's own manifest.")

    @model_validator(mode="after")
    def _prefix_is_an_index(self) -> Self:
        if _VOLUME_PREFIX.fullmatch(self.prefix) is None:
            raise ValueError("a volume prefix is volumes/<index>")
        return self


class NotExportedGroup(_Model):
    """Fields of the source the create form cannot carry, with why they were not exported."""

    reason: str = Field(
        pattern=r"[a-z_]{1,40}",
        description=(
            "Why the items were not exported: `not_copied`, `dropped_invalid`, "
            "`labels_dropped`, `anonymous_volumes` or `converted`."
        ),
    )
    items: list[str] = Field(description="Names of the settings or keys.")


class ExportManifest(_Model):
    """What an archive records of the object it holds and of every member that follows it."""

    format_version: int = Field(
        ge=1,
        json_schema_extra={"const": FORMAT_VERSION},
        description="Archive format version.",
    )
    kind: ExportKind = Field(description="Kind of the exported object.")
    archive_id: str = Field(description="32 lowercase hexadecimal characters, new for each export.")
    exported_at: datetime = Field(description="UTC time of the export, ISO 8601.")
    instance_version: str = Field(description="dockmin version that wrote the archive.")
    name: str = Field(description="Name of the exported object.")
    description: str = Field(
        description="`Container {name}`, `Compose stack {name}` or `Swarm stack {name}`."
    )
    secrets: SecretsMode = Field(
        description=(
            "`none` when nothing is marked secret, `sealed` when secret values are encrypted "
            "under a passphrase, `omitted` when they are left out."
        )
    )
    sealed: SealedValues | None = Field(
        default=None,
        description="Sealing parameters and records; present when `secrets` is `sealed`.",
    )
    stack: StackSection | None = Field(
        default=None, description="The stack; present for a stack export."
    )
    container: ContainerSection | None = Field(
        default=None, description="The container; present for a container export."
    )
    images: list[ImageReference] = Field(
        default_factory=list, max_length=256, description="Images the exported object uses."
    )
    volumes: list[VolumeSection] = Field(
        default_factory=list,
        max_length=MAX_VOLUMES,
        description="One entry for each chosen volume.",
    )
    not_exported: list[str] = Field(
        default_factory=lambda: list(NOT_EXPORTED),
        description="Fixed list of what an export leaves out.",
    )
    not_exported_fields: list[NotExportedGroup] = Field(
        default_factory=list,
        description="Settings of the source the create form cannot carry; empty for a stack.",
    )

    @model_validator(mode="after")
    def _sections_match_the_kind(self) -> Self:
        if not is_valid_archive_id(self.archive_id):
            raise ValueError("archive_id must be 32 lowercase hexadecimal characters")
        if self.kind == "container":
            if self.container is None or self.stack is not None:
                raise ValueError("a container export carries a container section only")
        elif self.stack is None or self.container is not None:
            raise ValueError("a stack export carries a stack section only")
        elif self.stack.stack_kind != self.kind.removesuffix("_stack"):
            raise ValueError("the stack section does not match the kind")
        prefixes = [section.prefix for section in self.volumes]
        if len(set(prefixes)) != len(prefixes):
            raise ValueError("volume prefixes must be unique")
        return self

    @model_validator(mode="after")
    def _sealed_records_cover_the_secrets(self) -> Self:
        names = set(secret_names(self))
        match self.secrets:
            case "none":
                consistent = not names and self.sealed is None
            case "omitted":
                consistent = bool(names) and self.sealed is None
            case "sealed":
                consistent = (
                    bool(names)
                    and self.sealed is not None
                    and self.sealed.mac is not None
                    and {record.name for record in self.sealed.records} == names
                )
        if not consistent:
            raise ValueError("the secrets mode and sealed records do not match the secret entries")
        return self

    @property
    def has_integrity_record(self) -> bool:
        """Report whether an archive of this version ends with digests of its volumes."""
        return self.format_version >= INTEGRITY_RECORD_SINCE

    def documents(self) -> dict[str, MemberRef | CompanionFile | ContextEntry]:
        """Return the non-volume members the manifest declares, by member path."""
        found: dict[str, MemberRef | CompanionFile | ContextEntry] = {}
        if self.stack is not None:
            found[self.stack.compose_file.member] = self.stack.compose_file
            for item in self.stack.files:
                if item.member is not None:
                    found[item.member] = item
            for context in self.stack.contexts:
                found[context.member] = context
        return found


def sealed_name(kind: Literal["variable", "file", "environment"], key: str | int) -> str:
    """Return the name a secret is sealed under; an environment entry is keyed by its position."""
    return f"{kind}:{key}"


def secret_names(manifest: ExportManifest) -> list[str]:
    """Return the sealed name of every secret entry of the manifest, in a fixed order."""
    names: list[str] = []
    if manifest.stack is not None:
        names.extend(sealed_name("variable", v.name) for v in manifest.stack.variables if v.secret)
        names.extend(sealed_name("file", f.name) for f in manifest.stack.files if f.secret)
    if manifest.container is not None:
        names.extend(
            sealed_name("environment", index)
            for index, entry in enumerate(manifest.container.environment)
            if entry.secret
        )
    return names


def manifest_bytes(manifest: ExportManifest) -> bytes:
    """Encode the manifest as JSON with sorted keys."""
    document = manifest.model_dump(mode="json")
    return (json.dumps(document, sort_keys=True, indent=2) + "\n").encode("utf-8")


def authenticated_bytes(manifest: ExportManifest) -> bytes:
    """Return the bytes the MAC covers: the whole manifest except the MAC itself."""
    exclude = {"sealed": {"mac"}} if manifest.sealed is not None else None
    document = manifest.model_dump(mode="json", exclude=exclude)
    return json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")


def verify_manifest(manifest: ExportManifest, passphrase: str) -> None:
    """Check the manifest against its MAC; SealError for a modified or unprotected manifest.

    Blocking and memory-hungry: run it with `asyncio.to_thread`.
    """
    if manifest.sealed is None:
        raise SealError
    verify_sealed(manifest.sealed, passphrase, manifest.archive_id, authenticated_bytes(manifest))


def open_manifest_secrets(
    manifest: ExportManifest, passphrase: str, names: Collection[str] | None = None
) -> dict[str, bytes]:
    """Verify the manifest, then open its sealed values, with one key derivation.

    Blocking and memory-hungry: run it with `asyncio.to_thread`. SealError for a wrong
    passphrase, a modified manifest or sealed record, or a manifest with nothing sealed.
    """
    if manifest.sealed is None:
        raise SealError
    return open_sealed(
        manifest.sealed,
        passphrase,
        manifest.archive_id,
        names,
        authenticated=authenticated_bytes(manifest),
    )


def open_manifest(
    manifest: ExportManifest, passphrase: str
) -> tuple[dict[str, bytes], IntegrityKey]:
    """Open every sealed value as `open_manifest_secrets` does; return the record's key too."""
    if manifest.sealed is None:
        raise SealError
    return open_archive(
        manifest.sealed, passphrase, manifest.archive_id, authenticated_bytes(manifest)
    )


def parse_manifest(data: bytes) -> ExportManifest:
    """Parse a manifest, reading every version up to FORMAT_VERSION.

    ExportFormatError: NEWER_VERSION names the version of an archive written by a later release,
    MANIFEST_INVALID for anything else that is not a manifest of a version this build reads.
    """
    if len(data) > MANIFEST_MAX_BYTES:
        raise ExportFormatError(ExportRefusal.TOO_LARGE)
    try:
        document = json.loads(data)
    except (ValueError, RecursionError):
        raise ExportFormatError(ExportRefusal.MANIFEST_INVALID) from None
    version = document.get("format_version") if isinstance(document, dict) else None
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ExportFormatError(ExportRefusal.MANIFEST_INVALID)
    if version > FORMAT_VERSION:
        raise ExportFormatError(ExportRefusal.NEWER_VERSION, version)
    volumes = document.get("volumes")
    for section in volumes if isinstance(volumes, list) else ():
        nested = _nested_version(section)
        if nested > VOLUME_FORMAT_VERSION:
            raise ExportFormatError(ExportRefusal.NEWER_VERSION, nested, nested=True)
    try:
        return ExportManifest.model_validate(document)
    except (ValidationError, RecursionError):
        raise ExportFormatError(ExportRefusal.MANIFEST_INVALID) from None


def _nested_version(section: object) -> int:
    manifest = section.get("manifest") if isinstance(section, dict) else None
    version = manifest.get("format_version") if isinstance(manifest, dict) else None
    return version if isinstance(version, int) and not isinstance(version, bool) else 0
