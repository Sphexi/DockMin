"""Lists and downloads files of a container through the Engine archive endpoint."""

import asyncio
import posixpath
import secrets
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Final, Protocol
from urllib.parse import quote

import anyio

from app.auth.errors import SELF_PROTECTED_REASON, ProductError, ResourceNotFound, SelfProtected
from app.auth.principal import Principal
from app.db.repositories.activity_event import DetailValue
from app.docker_engine.archive import (
    ArchiveError,
    DirectoryStream,
    FileStream,
    NotADirectory,
)
from app.docker_engine.archive_listing import ListingCap, ListingEntry
from app.docker_engine.errors import EngineError, EnvironmentUnreachable
from app.docker_engine.models import ContainerInspect
from app.logging import get_logger
from app.self_identity import SelfIdentity, SelfIdentitySource, no_identity
from app.services.access import ResourceKey
from app.services.activity import (
    ActivityRecorder,
    Arguments,
    audited,
    current_audit,
    environment_argument,
)
from app.services.authorisation import Authoriser
from app.services.container_names import display_name
from app.services.host_objects import audited_client, failure_reason
from app.services.object_inspector import (
    EngineObjectInspector,
    EnvironmentUnavailable,
    ObjectTooLarge,
    unavailable_from,
)

logger = get_logger(__name__)

__all__ = [
    "ContainerFileBusy",
    "ContainerFileRefused",
    "ContainerFileSlots",
    "ContainerFilesService",
    "DownloadBody",
    "DownloadStream",
    "Listing",
    "build_container_files",
]

LISTINGS_PER_USER: Final = 2
LISTINGS_PER_INSTANCE: Final = 8
DOWNLOADS_PER_ENVIRONMENT: Final = 1
DOWNLOADS_PER_INSTANCE: Final = 2
FILE_MEDIA_TYPE: Final = "application/octet-stream"
DIRECTORY_MEDIA_TYPE: Final = "application/gzip"
DIRECTORY_SUFFIX: Final = ".tar.gz"
ROOT_NAME: Final = "root"
STARTED_ACTION: Final = "container_file_download_started"
FINISHED_ACTION: Final = "container_file_downloaded"

_ID_LIMIT: Final = 64
_PATH_DETAIL_LIMIT: Final = 500
_GZIP_WBITS: Final = 31
_INTERRUPTED: Final = "interrupted"
_REFUSALS: Final = {
    "missing": "There is no file or directory at that path.",
    "not_regular_file": (
        "Only regular files and directories can be downloaded. "
        "This path is a device, pipe, socket or another special file."
    ),
    "symlink": "This path is a symbolic link. Links are listed but never followed or downloaded.",
    "invalid_path": (
        "The path must be absolute and normalised, with no repeated slashes, "
        "no . or .. components and no control characters."
    ),
    "malformed": "Docker returned a response for this path that could not be read.",
    "not_directory": "This path is not a directory.",
}
_CODE_OF_ARCHIVE_ERROR: Final = {
    "member_count": "malformed",
    "member_name": "malformed",
    "too_large": "malformed",
    "rejected": "malformed",
    "refused": "malformed",
}


class ContainerFileBusy(ProductError):
    """No listing or download slot is free; the message says which limit was reached."""


class ContainerFileRefused(ProductError):
    """The path cannot be listed or downloaded; `reason` is the stable code recorded on the row."""

    def __init__(self, reason: str) -> None:
        super().__init__(_REFUSALS[reason])
        self.reason = reason


class ContainerFileIncomplete(ProductError):
    """The download did not finish; raised only to leave the failure row."""


class DownloadSlot:
    """One running download's claim on the limits; releasing it twice is harmless."""

    def __init__(self, owner: "ContainerFileSlots", environment_id: int) -> None:
        self._owner: ContainerFileSlots | None = owner
        self._environment_id = environment_id

    def release(self) -> None:
        """Give the claim back."""
        owner, self._owner = self._owner, None
        if owner is not None:
            owner.give_back_download(self._environment_id)


class ContainerFileSlots:
    """Listings in flight per user and instance, and downloads per environment and instance."""

    def __init__(
        self,
        *,
        listings_per_user: int = LISTINGS_PER_USER,
        listings_per_instance: int = LISTINGS_PER_INSTANCE,
        downloads_per_environment: int = DOWNLOADS_PER_ENVIRONMENT,
        downloads_per_instance: int = DOWNLOADS_PER_INSTANCE,
    ) -> None:
        self._listings_per_user = listings_per_user
        self._listings_per_instance = listings_per_instance
        self._downloads_per_environment = downloads_per_environment
        self._downloads_per_instance = downloads_per_instance
        self._listing_users: dict[int, int] = {}
        self._downloads: dict[int, int] = {}

    @contextmanager
    def hold_listing(self, user_id: int) -> Iterator[None]:
        """Hold a listing slot for the user; ContainerFileBusy at once when none is free."""
        if self._listing_users.get(user_id, 0) >= self._listings_per_user:
            raise ContainerFileBusy(
                "You already have the most file listings running. Try again when one has finished."
            )
        if sum(self._listing_users.values()) >= self._listings_per_instance:
            raise ContainerFileBusy("Too many file listings are running. Try again shortly.")
        self._listing_users[user_id] = self._listing_users.get(user_id, 0) + 1
        try:
            yield
        finally:
            remaining = self._listing_users[user_id] - 1
            if remaining > 0:
                self._listing_users[user_id] = remaining
            else:
                del self._listing_users[user_id]

    def acquire_download(self, environment_id: int) -> DownloadSlot:
        """Claim a download slot; ContainerFileBusy when the environment or instance has none."""
        if self._downloads.get(environment_id, 0) >= self._downloads_per_environment:
            raise ContainerFileBusy(
                "A file download is already running on this environment. "
                "Try again when it has finished."
            )
        if sum(self._downloads.values()) >= self._downloads_per_instance:
            raise ContainerFileBusy("Too many file downloads are running. Try again shortly.")
        self._downloads[environment_id] = self._downloads.get(environment_id, 0) + 1
        return DownloadSlot(self, environment_id)

    def give_back_download(self, environment_id: int) -> None:
        """Release one download claim on an environment."""
        remaining = self._downloads.get(environment_id, 0) - 1
        if remaining > 0:
            self._downloads[environment_id] = remaining
        else:
            self._downloads.pop(environment_id, None)


@dataclass(frozen=True, slots=True)
class Listing:
    """The children of one directory, directories first and then by name."""

    environment_id: int
    container_id: str
    path: str
    entries: tuple[ListingEntry, ...]
    truncated: ListingCap | None
    bytes_read: int

    @property
    def parent(self) -> str | None:
        """The directory above this one, or None at `/`."""
        return None if self.path == "/" else posixpath.dirname(self.path)


class _Source(Protocol):
    def __aiter__(self) -> "_Source": ...

    async def __anext__(self) -> bytes: ...

    async def aclose(self) -> None: ...


class _Gzipped:
    """A directory's tar, compressed as it streams."""

    def __init__(self, source: DirectoryStream) -> None:
        self._source = source
        self._compressor = zlib.compressobj(wbits=_GZIP_WBITS)
        self._ended = False

    def __aiter__(self) -> "_Gzipped":
        return self

    async def __anext__(self) -> bytes:
        while not self._ended:
            try:
                chunk = await self._source.__anext__()
            except StopAsyncIteration:
                self._ended = True
                return await asyncio.to_thread(self._compressor.flush)
            packed = await asyncio.to_thread(self._compressor.compress, chunk)
            if packed:
                return packed
        raise StopAsyncIteration

    async def aclose(self) -> None:
        await self._source.aclose()


@dataclass(frozen=True, slots=True)
class _Outcome:
    actor: Principal
    environment_id: int
    container_id: str
    detail: dict[str, DetailValue]
    bytes_out: int
    completed: bool
    reason: str


class DownloadBody:
    """The chunks of one download; releases its slot and records how it ended when it closes.

    `aclose` ends it from outside and is safe to call after the last chunk or more than once.
    """

    def __init__(
        self,
        *,
        service: "ContainerFilesService",
        actor: Principal,
        environment_id: int,
        container_id: str,
        detail: dict[str, DetailValue],
        source: _Source,
        slot: DownloadSlot,
    ) -> None:
        self._service = service
        self._actor = actor
        self._environment_id = environment_id
        self._container_id = container_id
        self._detail = detail
        self._source = source
        self._slot = slot
        self._closed = False
        self._completed = False
        self._reason = _INTERRUPTED
        self.bytes_out = 0

    def __aiter__(self) -> "DownloadBody":
        return self

    async def __anext__(self) -> bytes:
        if self._closed:
            raise StopAsyncIteration
        try:
            chunk = await self._source.__anext__()
        except StopAsyncIteration:
            self._completed = True
            await self.aclose()
            raise
        except Exception as error:
            self._reason = _reason_of(error)
            await self.aclose()
            raise
        self.bytes_out += len(chunk)
        return chunk

    async def aclose(self) -> None:
        """End the download, release what it holds and record how it ended."""
        if self._closed:
            return
        self._closed = True
        with anyio.CancelScope(shield=True):
            try:
                await self._source.aclose()
            finally:
                self._slot.release()
                await self._service.record_end(self.snapshot)

    @property
    def snapshot(self) -> _Outcome:
        """The figures the finished row records."""
        return _Outcome(
            actor=self._actor,
            environment_id=self._environment_id,
            container_id=self._container_id,
            detail=dict(self._detail),
            bytes_out=self.bytes_out,
            completed=self._completed,
            reason=self._reason,
        )


@dataclass(frozen=True, slots=True)
class DownloadStream:
    """A download ready to send; closing `body` writes the finished row."""

    filename: str
    media_type: str
    headers: dict[str, str]
    body: DownloadBody
    size: int | None = field(default=None)

    async def aclose(self) -> None:
        """Close the body; safe to call more than once."""
        await self.body.aclose()


def _reason_of(error: Exception) -> str:
    if isinstance(error, ArchiveError):
        return _archive_reason(error)
    if isinstance(error, EnvironmentUnreachable):
        return "unreachable"
    if isinstance(error, EngineError):
        return failure_reason(error)
    return type(error).__name__


def _archive_reason(error: ArchiveError) -> str:
    return _CODE_OF_ARCHIVE_ERROR.get(error.code, error.code)


def content_disposition(filename: str) -> str:
    """Return an attachment header with an ASCII fallback name and an RFC 6266 filename*."""
    fallback = "".join(
        character
        if character.isascii() and character.isprintable() and character not in '"\\%;'
        else "_"
        for character in filename
    )
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename, safe='')}"


def _target_id(arguments: Arguments) -> str:
    return str(arguments["container_id"])[:_ID_LIMIT]


def _sorted(entries: tuple[ListingEntry, ...]) -> tuple[ListingEntry, ...]:
    return tuple(sorted(entries, key=lambda e: (e.kind != "directory", e.name.casefold(), e.name)))


class ContainerFilesService:
    """Lists container directories and opens downloads of container files; administrators only."""

    def __init__(
        self,
        *,
        authoriser: Authoriser,
        inspector: EngineObjectInspector,
        activity: ActivityRecorder,
        self_identity: SelfIdentitySource | None = None,
        slots: ContainerFileSlots | None = None,
    ) -> None:
        self._authoriser = authoriser
        self._inspector = inspector
        self._hosts = inspector.hosts
        self._activity = activity
        self._self_identity = self_identity or no_identity
        self._slots = ContainerFileSlots() if slots is None else slots

    async def list(
        self, actor: Principal, environment_id: int, container_id: str, path: str
    ) -> Listing:
        """List the immediate children of a directory of the container; no row is written.

        ResourceNotFound unless the caller is an administrator who can see the container;
        SelfProtected, ContainerFileRefused, ContainerFileBusy, EnvironmentUnavailable.
        """
        _require_administrator(actor)
        container = await self._readable(actor, environment_id, container_id)
        self._refuse_protected(environment_id, container)
        with self._slots.hold_listing(actor.user_id):
            client = await self._hosts.client(environment_id)
            try:
                found = await client.containers.list_directory(container_id, path)
            except ArchiveError as error:
                raise ContainerFileRefused(_archive_reason(error)) from None
            except EngineError as error:
                raise unavailable_from(error) from None
        return Listing(
            environment_id=environment_id,
            container_id=container_id,
            path=path,
            entries=_sorted(found.entries),
            truncated=found.truncated,
            bytes_read=found.bytes_read,
        )

    async def download(
        self, actor: Principal, environment_id: int, container_id: str, path: str
    ) -> DownloadStream:
        """Check the path, write the started row and return the stream; the caller closes it.

        Every refusal, and the started row, come before the first byte is read. A regular file
        streams its content; a directory streams its tar through gzip. ResourceNotFound,
        SelfProtected, ContainerFileRefused, ContainerFileBusy, EnvironmentUnavailable.
        """
        return await self._open(actor, environment_id, container_id, path)

    @audited(
        action=STARTED_ACTION,
        target_type="container",
        target_id=_target_id,
        environment_id=environment_argument,
    )
    async def _open(
        self, actor: Principal, environment_id: int, container_id: str, path: str
    ) -> DownloadStream:
        audit = current_audit()
        _require_administrator(actor)
        try:
            container = await self._readable(actor, environment_id, container_id)
        except (EnvironmentUnavailable, ObjectTooLarge):
            audit.refuse()
            raise
        download = secrets.token_hex(8)
        audit.detail.update(
            name=display_name([container.name], container.id),
            download=download,
            path=path[:_PATH_DETAIL_LIMIT],
        )
        try:
            self._refuse_protected(environment_id, container)
        except SelfProtected:
            audit.reason = SELF_PROTECTED_REASON
            raise
        try:
            slot = self._slots.acquire_download(environment_id)
        except ContainerFileBusy:
            audit.reason = "download_busy"
            raise
        try:
            source, filename, media_type, size = await self._source(
                environment_id, container_id, path
            )
        except BaseException as error:
            slot.release()
            _name_reason(error)
            raise
        audit.detail["kind"] = "file" if size is not None else "directory"
        if size is not None:
            audit.detail["size"] = size
        headers = {
            "Content-Disposition": content_disposition(filename),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        }
        if size is not None:
            headers["Content-Length"] = str(size)
        body = DownloadBody(
            service=self,
            actor=actor,
            environment_id=environment_id,
            container_id=container_id,
            detail=dict(audit.detail),
            source=source,
            slot=slot,
        )
        return DownloadStream(filename, media_type, headers, body, size)

    async def _source(
        self, environment_id: int, container_id: str, path: str
    ) -> tuple[_Source, str, str, int | None]:
        client = await audited_client(self._hosts, environment_id)
        base = posixpath.basename(path)
        try:
            directory = await client.containers.archive_directory(container_id, path)
        except NotADirectory:
            pass
        except ArchiveError as error:
            raise ContainerFileRefused(_archive_reason(error)) from None
        except EngineError as error:
            raise unavailable_from(error) from None
        else:
            return (
                _Gzipped(directory),
                (base or ROOT_NAME) + DIRECTORY_SUFFIX,
                (DIRECTORY_MEDIA_TYPE),
                None,
            )
        try:
            file: FileStream = await client.containers.open_file(container_id, path)
        except ArchiveError as error:
            raise ContainerFileRefused(_archive_reason(error)) from None
        except EngineError as error:
            raise unavailable_from(error) from None
        return file, base, FILE_MEDIA_TYPE, file.size

    @audited(
        action=FINISHED_ACTION,
        target_type="container",
        target_id=_target_id,
        environment_id=environment_argument,
    )
    async def _record_finish(
        self, actor: Principal, environment_id: int, container_id: str, outcome: _Outcome
    ) -> None:
        audit = current_audit()
        audit.detail.update(outcome.detail)
        audit.detail.update(bytes=outcome.bytes_out, completed=outcome.completed)
        if not outcome.completed:
            audit.reason = outcome.reason
            raise ContainerFileIncomplete("The download did not complete.")

    async def record_end(self, outcome: _Outcome) -> None:
        """Write the finished row of a download; a row that cannot be written is logged."""
        try:
            await self._record_finish(
                outcome.actor, outcome.environment_id, outcome.container_id, outcome
            )
        except ContainerFileIncomplete:
            pass
        except Exception as error:
            logger.error(
                "activity_event_write_failed",
                extra={"action": FINISHED_ACTION, "error": type(error).__name__},
                exc_info=error,
            )

    async def _readable(
        self, actor: Principal, environment_id: int, container_id: str
    ) -> ContainerInspect:
        await self._authoriser.require_access(
            actor, ResourceKey(environment_id, "container", container_id), "read"
        )
        return await self._inspector.inspect(environment_id, container_id)

    def _refuse_protected(self, environment_id: int, container: ContainerInspect) -> None:
        identity: SelfIdentity = self._self_identity()
        if identity.mounts_unknown(environment_id) or identity.protects_container(container.id):
            raise SelfProtected.files()
        for mount in container.mounts:
            if (
                mount.type == "volume"
                and mount.name
                and identity.protects_volume(environment_id, mount.name)
            ) or (mount.source and identity.protects_path(environment_id, mount.source)):
                raise SelfProtected.files()


def _require_administrator(actor: Principal) -> None:
    if not actor.is_administrator:
        raise ResourceNotFound("not found")


def _name_reason(error: BaseException) -> None:
    audit = current_audit()
    if isinstance(error, ContainerFileRefused):
        audit.reason = error.reason
    elif isinstance(error, EnvironmentUnavailable):
        audit.reason = error.kind


def build_container_files(
    authoriser: Authoriser,
    inspector: EngineObjectInspector,
    activity: ActivityRecorder,
    slots: ContainerFileSlots,
    self_identity: SelfIdentitySource | None = None,
) -> ContainerFilesService:
    """Wire the container files service over the instance's shared slots."""
    return ContainerFilesService(
        authoriser=authoriser,
        inspector=inspector,
        activity=activity,
        self_identity=self_identity,
        slots=slots,
    )
