"""The Engine calls this product makes, grouped by resource, as thin typed methods."""

import asyncio
import json
import re
import time
from collections.abc import AsyncGenerator, AsyncIterator, Mapping, Sequence
from contextlib import aclosing
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.docker_engine.archive import (
    ArchiveEntry,
    DirectoryStream,
    FileStream,
    open_directory,
    open_file,
    read_archive,
    write_archive,
)
from app.docker_engine.archive_listing import DirectoryListing, list_container_directory
from app.docker_engine.engine_http import (
    ACTION_REPLY_BYTES,
    COUNT_RESPONSE_BYTES,
    EngineHttp,
    Params,
)
from app.docker_engine.errors import EngineError, RequestOutcomeUnknown
from app.docker_engine.frames import (
    FrameDecodeError,
    LineDecoder,
    LogFrame,
    LogFrameDecoder,
)
from app.docker_engine.labels import (
    budget_inspect,
    budget_networks,
    budget_summaries,
    budget_volumes,
)
from app.docker_engine.models import (
    ContainerInspect,
    ContainerStats,
    ContainerSummary,
    EngineEvent,
    ExecInspect,
    ImageDeleteItem,
    ImageDiskUsage,
    ImageHistoryEntry,
    ImageInspect,
    ImageSummary,
    Network,
    PullProgress,
    PushProgress,
    SystemInfo,
    Volume,
)
from app.docker_engine.streams import BackoffPolicy, decoded_stream, watch_events
from app.docker_engine.timeouts import Timeouts
from app.docker_engine.transport import HijackedConnection
from app.logging import get_logger

logger = get_logger(__name__)

type Filters = Mapping[str, list[str]]

_NOT_MODIFIED = frozenset({304})
_CONTAINER_ID = re.compile(r"[0-9a-f]{64}")
_NETWORK_ID = re.compile(r"[0-9a-f]{64}|[0-9a-z]{25}")
_RESOURCE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,254}")
_VOLUME_DRIVER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}")
_REGISTRY_AUTH = re.compile(r"[A-Za-z0-9_=+/-]+")
_IMAGE_TAG = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}")
_DEFAULT_PULL_TAG = "latest"
ANONYMOUS_REGISTRY_AUTH = "e30="
_DETACH_KEYS = re.compile(r"[A-Za-z0-9@^_,\[\]-]{1,64}")
_LOG_TIME_TEXT = re.compile(r"[0-9]{1,19}(\.[0-9]{1,9})?")
_NANOS_PER_SECOND = 1_000_000_000
_COMPOSE_PROJECT_LABEL = "com.docker.compose.project"
# Keys a network create or connect body may carry.
_NETWORK_CREATE_KEYS = frozenset(
    {"Name", "Driver", "Internal", "Attachable", "EnableIPv6", "IPAM", "Options", "Labels"}
)
_CONNECT_KEYS = frozenset({"Container", "EndpointConfig"})
_ENDPOINT_CONFIG_KEYS = frozenset({"Aliases", "IPAMConfig"})
_ENDPOINT_IPAM_KEYS = frozenset({"IPv4Address", "IPv6Address"})
# Everything an exec body may carry; Privileged and Env are deliberately absent.
_EXEC_BODY_KEYS = frozenset(
    {
        "Cmd",
        "ConsoleSize",
        "WorkingDir",
        "User",
        "DetachKeys",
        "Tty",
        "AttachStdin",
        "AttachStdout",
        "AttachStderr",
    }
)


class _LabelledContainer(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True, frozen=True)

    labels: dict[str, str | None] | None = Field(default=None, alias="Labels")


class _CreateReply(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True, frozen=True)

    id: str = Field(alias="Id")
    warnings: list[str] | None = Field(default=None, alias="Warnings")


INFO_RESPONSE_BYTES = COUNT_RESPONSE_BYTES
CONTAINER_LIST_BYTES = 32 * 1024 * 1024
CONTAINER_IDS_BYTES = 4 * 1024 * 1024
CONTAINER_INSPECT_BYTES = 4 * 1024 * 1024
VOLUME_INSPECT_BYTES = 4 * 1024 * 1024
IMAGE_INSPECT_BYTES = 4 * 1024 * 1024
IMAGE_LIST_BYTES = 16 * 1024 * 1024
DISK_USAGE_BYTES = 16 * 1024 * 1024
IMAGE_HISTORY_BYTES = 1024 * 1024
IMAGE_REMOVE_REPLY_BYTES = 1024 * 1024
MAX_HISTORY_ROWS = 512
PROGRESS_LINE_BYTES = 16 * 1024
PROGRESS_THREADED_BYTES = 256 * 1024
_NONE_PLACEHOLDERS = frozenset({"<none>:<none>", "<none>@<none>"})
NETWORK_INSPECT_BYTES = 4 * 1024 * 1024
NETWORK_LIST_BYTES = 16 * 1024 * 1024
NETWORK_WRITE_REPLY_BYTES = 64 * 1024
VOLUME_LIST_BYTES = 16 * 1024 * 1024
VOLUME_CREATE_REPLY_BYTES = 1024 * 1024
CONTAINER_CREATE_REPLY_BYTES = 64 * 1024
STATS_SAMPLE_BYTES = 1024 * 1024
STATS_FRAME_BYTES = 256 * 1024
LOG_FRAME_BYTES = 1024 * 1024
EXEC_INSPECT_BYTES = 64 * 1024
MAX_TERMINAL_ROWS = 500
MAX_TERMINAL_COLUMNS = 1000
DETACH_KEYS = "ctrl-@,ctrl-^,ctrl-@,ctrl-^"


def _encode_json(body: Mapping[str, Any]) -> bytes:
    return json.dumps(body, separators=(",", ":")).encode("utf-8")


def _filter_params(
    filters: Filters | None, **extra: str | int | bool
) -> dict[str, str | int | bool]:
    params: dict[str, str | int | bool] = dict(extra)
    if filters:
        params["filters"] = json.dumps(filters)
    return params


def _waiting(daemon_wait_seconds: int | None) -> Timeouts:
    if daemon_wait_seconds is None:
        return Timeouts.long()
    return Timeouts.long_for(max(daemon_wait_seconds, 0))


def format_engine_timestamp(nanoseconds: int) -> str:
    """Format Unix nanoseconds as the `seconds.nanoseconds` text the Engine's time filters read."""
    seconds, nanos = divmod(nanoseconds, _NANOS_PER_SECOND)
    return f"{seconds}.{nanos:09d}"


def _valid_terminal_size(rows: int, cols: int) -> bool:
    return (
        not isinstance(rows, bool)
        and not isinstance(cols, bool)
        and 1 <= rows <= MAX_TERMINAL_ROWS
        and 1 <= cols <= MAX_TERMINAL_COLUMNS
    )


def _terminal_size(http: EngineHttp, rows: int, cols: int) -> dict[str, int]:
    if not _valid_terminal_size(rows, cols):
        raise EngineError(http.environment_id, "terminal size is out of range")
    return {"h": rows, "w": cols}


def exec_create_body(
    command: Sequence[str],
    *,
    rows: int,
    cols: int,
    working_dir: str | None = None,
    user: str | None = None,
) -> dict[str, Any]:
    """Build the variable part of an exec body; `create_exec` adds the fixed terminal options.

    The command is an argument list and is never joined into a string. ValueError for an empty
    command or a size outside the bounds `resize` accepts.
    """
    if not command:
        raise ValueError("exec command is empty")
    if not _valid_terminal_size(rows, cols):
        raise ValueError("terminal size is out of range")
    body: dict[str, Any] = {"Cmd": list(command), "ConsoleSize": [rows, cols]}
    if working_dir is not None:
        body["WorkingDir"] = working_dir
    if user is not None:
        body["User"] = user
    return body


def _registry_auth_headers(
    http: EngineHttp, registry_auth: SecretStr | None, *, always: bool
) -> dict[str, str] | None:
    if registry_auth is None:
        return {"X-Registry-Auth": ANONYMOUS_REGISTRY_AUTH} if always else None
    value = registry_auth.get_secret_value()
    if not _REGISTRY_AUTH.fullmatch(value):
        raise EngineError(http.environment_id, "registry credential is not base64")
    return {"X-Registry-Auth": value}


def _time_bound(http: EngineHttp, value: int | str) -> int | str:
    valid = (
        _LOG_TIME_TEXT.fullmatch(value) is not None
        if isinstance(value, str)
        else not isinstance(value, bool) and value >= 0
    )
    if not valid:
        raise EngineError(http.environment_id, "log time bound is malformed")
    return value


def _created_reply(http: EngineHttp, response: httpx.Response, subject: str) -> _CreateReply:
    try:
        document = json.loads(response.content)
    except (ValueError, RecursionError):
        raise EngineError(http.environment_id, f"{subject} reply is not valid JSON") from None
    reply = http.parse(_CreateReply, document)
    if _CONTAINER_ID.fullmatch(reply.id) is None:
        raise EngineError(http.environment_id, f"{subject} reply carries a malformed id")
    return reply


async def _raw_stream(http: EngineHttp, connection: HijackedConnection) -> HijackedConnection:
    if connection.multiplexed:
        await connection.close()
        raise EngineError(http.environment_id, "the Engine offered a multiplexed stream")
    return connection


class ContainersApi:
    """Container lifecycle, inspection, logs and stats."""

    def __init__(self, http: EngineHttp) -> None:
        self._http = http

    async def list(
        self, *, all: bool = False, filters: Filters | None = None
    ) -> list[ContainerSummary]:
        """List containers; stopped ones only when `all` is set.

        The reply is capped at 32 MiB and decoded in a worker thread, with each container's
        labels cut to a fixed budget before validation. ResponseTooLarge past the cap; a partial
        list is never returned.
        """
        return await self._http.get_parsed_list(
            ContainerSummary,
            "/containers/json",
            params=_filter_params(filters, all=all),
            max_bytes=CONTAINER_LIST_BYTES,
            prepare=budget_summaries,
        )

    async def list_ids(
        self, *, all: bool = False, filters: Filters | None = None
    ) -> frozenset[str]:
        """Return only the ids of a listing; the reply is capped at 4 MiB (ResponseTooLarge)."""
        return await self._http.get_ids(
            "/containers/json",
            params=_filter_params(filters, all=all),
            max_bytes=CONTAINER_IDS_BYTES,
        )

    async def count(self, *, all: bool = False, filters: Filters | None = None) -> int:
        """Count containers from a size-limited reply; ResponseTooLarge past the limit."""
        return await self._http.count_items(
            "/containers/json", params=_filter_params(filters, all=all)
        )

    async def compose_projects(self) -> frozenset[str]:
        """Return the case-folded names of the Compose projects that own a container.

        Stopped containers count. The Engine filters on the label key alone, the reply is capped
        at 4 MiB and decoded in a worker thread with the label budget applied, and only the
        project label is read. ResponseTooLarge past the cap; a partial set is never returned.
        """
        containers = await self._http.get_parsed_list(
            _LabelledContainer,
            "/containers/json",
            params=_filter_params({"label": [_COMPOSE_PROJECT_LABEL]}, all=True),
            max_bytes=CONTAINER_IDS_BYTES,
            prepare=budget_summaries,
        )
        return frozenset(
            value.casefold()
            for container in containers
            for key, value in (container.labels or {}).items()
            if key == _COMPOSE_PROJECT_LABEL and value
        )

    async def inspect(self, container_id: str) -> ContainerInspect:
        """Fetch one container's detail; the reply is capped at 4 MiB (ResponseTooLarge)."""
        cid = self._http.segment(container_id)
        return await self._http.get_parsed(
            ContainerInspect,
            f"/containers/{cid}/json",
            max_bytes=CONTAINER_INSPECT_BYTES,
            prepare=budget_inspect,
        )

    async def inspect_document(self, container_id: str) -> dict[str, Any]:
        """Fetch one container's inspect document as the Engine sent it, capped at 4 MiB.

        Decoded in a worker thread. The Engine resolves names and id prefixes, so the caller
        checks the returned `Id`.
        """
        cid = self._http.segment(container_id)
        response = await self._http.request(
            "GET", f"/containers/{cid}/json", max_bytes=CONTAINER_INSPECT_BYTES
        )
        return await asyncio.to_thread(_json_object, self._http, response.content, "container")

    async def archive(self, container_id: str, path: str, *, limit: int) -> ArchiveEntry:
        """Read one regular file of a container, created or running, at an absolute path.

        Refused with an `ArchiveError` subclass unless the path is a regular file of at most
        `limit` bytes, found as exactly one tar member named after it. `container_id` must be a
        full 64-hex id.
        """
        return await read_archive(self._http, container_id, path, limit=limit)

    async def archive_directory(self, container_id: str, path: str) -> DirectoryStream:
        """Stream the tar of one directory of a container, created or running.

        The stat header is checked as a directory and the first chunk is read before this
        returns; the body is never held whole. No size cap and no total time limit; a read that
        receives nothing for 60 seconds fails. The caller must close the stream. `container_id`
        must be a full 64-hex id.
        """
        return await open_directory(self._http, container_id, path)

    async def list_directory(self, container_id: str, path: str) -> DirectoryListing:
        """List the immediate children of one directory of a container, `/` included.

        Bounded by the listing caps; a listing that hit one has `truncated` set. `container_id`
        must be a full 64-hex id.
        """
        return await list_container_directory(self._http, container_id, path)

    async def open_file(self, container_id: str, path: str) -> FileStream:
        """Stream the content of one regular file of a container, created or running.

        A link, device, FIFO or directory is refused from the stat header before any body byte.
        No size cap and no total time limit; a read that receives nothing for 60 seconds fails.
        The caller must close the stream. `container_id` must be a full 64-hex id.
        """
        return await open_file(self._http, container_id, path)

    async def put_archive(self, container_id: str, path: str, chunks: AsyncIterator[bytes]) -> None:
        """Extract a tar, sent as it is produced, into a directory of a container.

        An existing directory is never replaced by a non-directory or the reverse. Fails with
        an `ArchiveError` subclass when the Engine refuses the archive; a write that sends
        nothing for 60 seconds fails. `container_id` must be a full 64-hex id.
        """
        await write_archive(self._http, container_id, path, chunks)

    async def create(self, body: Mapping[str, Any], *, name: str | None = None) -> str:
        """Create a container from an Engine create body and return its id.

        The body is encoded in a worker thread. The reply is capped at 64 KiB
        (ResponseTooLarge). EngineError when the returned id is not 64 lower-case hex digits. The
        Engine's warnings are counted in a debug log line and dropped.
        """
        params: Params = {} if name is None else {"name": self._http.segment(name)}
        encoded = await asyncio.to_thread(_encode_json, body)
        response = await self._http.request(
            "POST",
            "/containers/create",
            params=params,
            content=encoded,
            headers={"Content-Type": "application/json"},
            max_bytes=CONTAINER_CREATE_REPLY_BYTES,
        )
        reply = _created_reply(self._http, response, "container create")
        if reply.warnings:
            logger.debug(
                "container_create_warnings",
                extra={"environment_id": self._http.environment_id, "count": len(reply.warnings)},
            )
        return reply.id

    async def rename(self, container_id: str, new_name: str) -> None:
        """Give a container a new name."""
        cid = self._http.segment(container_id)
        await self._http.request(
            "POST",
            f"/containers/{cid}/rename",
            params={"name": self._http.segment(new_name)},
            max_bytes=ACTION_REPLY_BYTES,
        )

    async def start(self, container_id: str) -> bool:
        """Start a container; False when it was already running, which is not an error."""
        cid = self._http.segment(container_id)
        response = await self._http.request(
            "POST",
            f"/containers/{cid}/start",
            also_ok=_NOT_MODIFIED,
            max_bytes=ACTION_REPLY_BYTES,
        )
        return response.status_code not in _NOT_MODIFIED

    async def stop(
        self,
        container_id: str,
        *,
        grace_seconds: int | None = None,
        daemon_wait_seconds: int | None = None,
    ) -> bool:
        """Stop a container; False when it was already stopped, which is not an error.

        `daemon_wait_seconds` is how long the daemon may wait before killing it; the read limit
        is extended to cover that.
        """
        cid = self._http.segment(container_id)
        params: Params = {} if grace_seconds is None else {"t": grace_seconds}
        response = await self._http.request(
            "POST",
            f"/containers/{cid}/stop",
            params=params,
            timeouts=_waiting(daemon_wait_seconds),
            also_ok=_NOT_MODIFIED,
            max_bytes=ACTION_REPLY_BYTES,
        )
        return response.status_code not in _NOT_MODIFIED

    async def restart(
        self,
        container_id: str,
        *,
        grace_seconds: int | None = None,
        daemon_wait_seconds: int | None = None,
    ) -> None:
        """Restart a container; `daemon_wait_seconds` extends the read limit as for `stop`."""
        cid = self._http.segment(container_id)
        params: Params = {} if grace_seconds is None else {"t": grace_seconds}
        await self._http.request(
            "POST",
            f"/containers/{cid}/restart",
            params=params,
            timeouts=_waiting(daemon_wait_seconds),
            max_bytes=ACTION_REPLY_BYTES,
        )

    async def kill(self, container_id: str, *, signal: str | None = None) -> None:
        """Send a signal to a container, SIGKILL by default."""
        cid = self._http.segment(container_id)
        params: Params = {} if signal is None else {"signal": signal}
        await self._http.request(
            "POST", f"/containers/{cid}/kill", params=params, max_bytes=ACTION_REPLY_BYTES
        )

    async def pause(self, container_id: str) -> None:
        """Freeze every process in a running container."""
        cid = self._http.segment(container_id)
        await self._http.request("POST", f"/containers/{cid}/pause", max_bytes=ACTION_REPLY_BYTES)

    async def unpause(self, container_id: str) -> None:
        """Resume a paused container."""
        cid = self._http.segment(container_id)
        await self._http.request("POST", f"/containers/{cid}/unpause", max_bytes=ACTION_REPLY_BYTES)

    async def remove(
        self, container_id: str, *, force: bool = False, volumes: bool = False
    ) -> None:
        """Remove a container, optionally with its anonymous volumes."""
        cid = self._http.segment(container_id)
        await self._http.request(
            "DELETE",
            f"/containers/{cid}",
            params={"force": force, "v": volumes},
            timeouts=Timeouts.long(),
            max_bytes=ACTION_REPLY_BYTES,
        )

    async def create_exec(self, container_id: str, body: Mapping[str, Any]) -> str:
        """Create an interactive TTY exec instance and return its id.

        `body` may carry only the keys of `exec_create_body`; any other key (`Privileged` and
        `Env` among them) is refused unsent. The terminal options and the detach keys are set
        here, whatever the body held. The reply is capped at 64 KiB (ResponseTooLarge).
        EngineError when the returned id is not 64 lower-case hex digits.
        """
        cid = self._http.segment(container_id)
        environment_id = self._http.environment_id
        if not body.keys() <= _EXEC_BODY_KEYS:
            raise EngineError(environment_id, "exec body carries an option that is not sent")
        command = body.get("Cmd")
        if (
            not isinstance(command, list | tuple)
            or not command
            or not all(isinstance(argument, str) for argument in command)
        ):
            raise EngineError(environment_id, "exec command must be a non-empty argument list")
        document = {
            **body,
            "Cmd": list(command),
            "AttachStdin": True,
            "AttachStdout": True,
            "AttachStderr": True,
            "Tty": True,
            "DetachKeys": DETACH_KEYS,
        }
        response = await self._http.request(
            "POST",
            f"/containers/{cid}/exec",
            content=_encode_json(document),
            headers={"Content-Type": "application/json"},
            max_bytes=CONTAINER_CREATE_REPLY_BYTES,
        )
        return _created_reply(self._http, response, "exec create").id

    async def attach(self, container_id: str, *, detach_keys: str) -> HijackedConnection:
        """Attach to the container's main process over a hijacked, raw (TTY) stream.

        Sends stdin and receives stdout and stderr, without replaying logs. The caller owns the
        connection and must close it; closing detaches and leaves the container running.
        EngineError when the Engine answers with a multiplexed stream, which only a container
        without a TTY produces.
        """
        cid = self._http.segment(container_id)
        if _DETACH_KEYS.fullmatch(detach_keys) is None:
            raise EngineError(self._http.environment_id, "detach keys are malformed")
        connection = await self._http.hijack(
            f"/containers/{cid}/attach",
            params={
                "stream": 1,
                "stdin": 1,
                "stdout": 1,
                "stderr": 1,
                "logs": 0,
                "detachKeys": detach_keys,
            },
        )
        return await _raw_stream(self._http, connection)

    async def resize(self, container_id: str, rows: int, cols: int) -> None:
        """Resize the terminal of the container's main process.

        EngineError when rows are outside 1-500 or columns outside 1-1000.
        """
        cid = self._http.segment(container_id)
        await self._http.request(
            "POST",
            f"/containers/{cid}/resize",
            params=_terminal_size(self._http, rows, cols),
            max_bytes=ACTION_REPLY_BYTES,
        )

    async def logs(
        self,
        container_id: str,
        *,
        tty: bool,
        follow: bool = True,
        stdout: bool = True,
        stderr: bool = True,
        since: int | str | None = None,
        until: int | str | None = None,
        tail: int | None = None,
        timestamps: bool = False,
        max_frame_bytes: int = LOG_FRAME_BYTES,
    ) -> AsyncGenerator[LogFrame, None]:
        """Stream container output as frames; `tty` must match the container's Tty setting.

        A TTY container's output is a raw byte stream with no frame headers, so the caller has
        to say which form to expect. `since` and `until` are Unix seconds or `seconds.nanos` text
        (see `format_engine_timestamp`). No frame is larger than `max_frame_bytes`: a multiplexed
        frame declaring more ends the stream with EngineError, and a raw chunk is split. Wrap in
        `contextlib.aclosing` to release the stream early.
        """
        cid = self._http.segment(container_id)
        if max_frame_bytes < 1:
            raise EngineError(self._http.environment_id, "log frame limit is not positive")
        params: dict[str, str | int | bool] = {
            "follow": follow,
            "stdout": stdout,
            "stderr": stderr,
            "timestamps": timestamps,
        }
        if since is not None:
            params["since"] = _time_bound(self._http, since)
        if until is not None:
            params["until"] = _time_bound(self._http, until)
        if tail is not None:
            params["tail"] = tail
        path = f"/containers/{cid}/logs"
        if tty:
            async with aclosing(self._http.stream_bytes("GET", path, params=params)) as chunks:
                async for chunk in chunks:
                    for start in range(0, len(chunk), max_frame_bytes):
                        yield LogFrame("stdout", chunk[start : start + max_frame_bytes])
            return
        async with aclosing(
            decoded_stream(self._http, LogFrameDecoder(max_frame_bytes), "GET", path, params=params)
        ) as frames:
            async for frame in frames:
                yield frame

    async def stats(self, container_id: str) -> AsyncGenerator[ContainerStats, None]:
        """Stream one stats object per frame until the container stops or the stream closes."""
        async with aclosing(self.stats_lines(container_id)) as lines:
            async for line in lines:
                yield self.parse_stats(line)

    async def stats_lines(self, container_id: str) -> AsyncGenerator[bytes, None]:
        """Stream the raw JSON line of each stats frame, none validated and none over 256 KiB.

        A caller that drops frames saves the cost of decoding them; `parse_stats` decodes one.
        """
        cid = self._http.segment(container_id)
        async with aclosing(
            decoded_stream(
                self._http,
                LineDecoder(STATS_FRAME_BYTES),
                "GET",
                f"/containers/{cid}/stats",
                params={"stream": True},
            )
        ) as lines:
            async for line in lines:
                yield line

    def parse_stats(self, line: bytes) -> ContainerStats:
        """Decode and validate one line of `stats_lines`; large lines belong in a worker thread."""
        try:
            document = json.loads(line)
        except (ValueError, RecursionError):
            raise EngineError(self._http.environment_id, "stats frame is not valid JSON") from None
        return self._http.parse(ContainerStats, document)

    async def stats_once(self, container_id: str) -> ContainerStats:
        """Fetch a single stats sample; the reply is capped at 1 MiB (ResponseTooLarge)."""
        cid = self._http.segment(container_id)
        return await self._http.get_parsed(
            ContainerStats,
            f"/containers/{cid}/stats",
            params={"stream": False, "one-shot": True},
            max_bytes=STATS_SAMPLE_BYTES,
        )


class ExecApi:
    """Exec instances created through `ContainersApi.create_exec`."""

    def __init__(self, http: EngineHttp) -> None:
        self._http = http

    async def start(self, exec_id: str) -> HijackedConnection:
        """Start an exec instance with a TTY over a hijacked, raw stream.

        The caller owns the connection and must close it, which hangs up the process's terminal.
        EngineError when the Engine answers with a multiplexed stream.
        """
        eid = self._http.segment(exec_id)
        connection = await self._http.hijack(
            f"/exec/{eid}/start", body=_encode_json({"Detach": False, "Tty": True})
        )
        return await _raw_stream(self._http, connection)

    async def resize(self, exec_id: str, rows: int, cols: int) -> None:
        """Resize the exec instance's terminal; rows 1-500, columns 1-1000, else EngineError."""
        eid = self._http.segment(exec_id)
        await self._http.request(
            "POST",
            f"/exec/{eid}/resize",
            params=_terminal_size(self._http, rows, cols),
            max_bytes=ACTION_REPLY_BYTES,
        )

    async def inspect(self, exec_id: str) -> ExecInspect:
        """Fetch whether the instance runs and how it exited; the reply is capped at 64 KiB."""
        eid = self._http.segment(exec_id)
        return await self._http.get_parsed(
            ExecInspect, f"/exec/{eid}/json", max_bytes=EXEC_INSPECT_BYTES
        )


def _without_placeholders(entries: Any) -> Any:
    if not isinstance(entries, list):
        return entries
    return [e for e in entries if not (isinstance(e, str) and e in _NONE_PLACEHOLDERS)]


def _prepare_image_list(document: Any) -> Any:
    if not isinstance(document, list):
        return document
    prepared: list[Any] = []
    for item in document:
        if isinstance(item, dict):
            item = {
                **item,
                "RepoTags": _without_placeholders(item.get("RepoTags")),
                "RepoDigests": _without_placeholders(item.get("RepoDigests")),
                "Labels": None,
            }
        prepared.append(item)
    return prepared


def _prepare_history(document: Any) -> Any:
    return document[:MAX_HISTORY_ROWS] if isinstance(document, list) else document


def _decode_lines(lines: Sequence[bytes]) -> list[dict[str, Any]]:
    objects: list[dict[str, Any]] = []
    for line in lines:
        value = json.loads(line)
        if not isinstance(value, dict):
            raise ValueError("progress line is not an object")
        objects.append(value)
    return objects


class ImagesApi:
    """Image listing, inspection, history, tagging, pulls, pushes and removal."""

    def __init__(self, http: EngineHttp) -> None:
        self._http = http

    async def list(self, *, all: bool = False, digests: bool = True) -> list[ImageSummary]:
        """List images; intermediate layers only when `all` is set.

        The reply is capped at 16 MiB and decoded in a worker thread. ResponseTooLarge past the
        cap; a partial list is never returned. Entries the Engine prints as `<none>:<none>` are
        dropped from the tags and digests, and labels are not read.
        """
        return await self._http.get_parsed_list(
            ImageSummary,
            "/images/json",
            params={"all": all, "digests": digests},
            max_bytes=IMAGE_LIST_BYTES,
            prepare=_prepare_image_list,
        )

    async def inspect(self, name: str) -> ImageInspect:
        """Fetch one image's detail by name, tag, digest or id; the reply is capped at 4 MiB.

        ResponseTooLarge past the cap.
        """
        ref = self._http.segment(name, image_ref=True)
        return await self._http.get_parsed(
            ImageInspect, f"/images/{ref}/json", max_bytes=IMAGE_INSPECT_BYTES
        )

    async def history(self, image_id: str) -> Sequence[ImageHistoryEntry]:
        """Fetch an image's layers, newest first, at most 512; the reply is capped at 1 MiB.

        ResponseTooLarge past the cap.
        """
        ref = self._http.segment(image_id, image_ref=True)
        return await self._http.get_parsed_list(
            ImageHistoryEntry,
            f"/images/{ref}/history",
            max_bytes=IMAGE_HISTORY_BYTES,
            prepare=_prepare_history,
        )

    async def tag(self, image_id: str, *, repository: str, tag: str) -> None:
        """Give an image another repository and tag."""
        ref = self._http.segment(image_id, image_ref=True)
        name = self._http.segment(repository, image_ref=True)
        if "@" in name or _IMAGE_TAG.fullmatch(tag) is None:
            raise EngineError(self._http.environment_id, "invalid resource identifier")
        await self._http.request(
            "POST",
            f"/images/{ref}/tag",
            params={"repo": name, "tag": tag},
            max_bytes=ACTION_REPLY_BYTES,
        )

    async def pull(
        self, image: str, *, tag: str | None = None, registry_auth: SecretStr | None = None
    ) -> AsyncGenerator[PullProgress, None]:
        """Pull an image, yielding progress; a failure the Engine reports mid-stream raises.

        `registry_auth` is the base64 `X-Registry-Auth` value. It is sent as a header and appears
        in no message or log line; a value outside the base64 alphabets is refused unsent. A
        progress line over 16 KiB, or a stream cut off mid-line, raises RequestOutcomeUnknown.
        """
        ref = self._http.segment(image, image_ref=True)
        params: dict[str, str | int | bool] = {"fromImage": ref}
        # Named with neither a tag nor a digest, the Engine pulls every tag of the repository.
        if tag is None and "@" not in ref and ":" not in ref.rpartition("/")[2]:
            tag = _DEFAULT_PULL_TAG
        if tag is not None:
            params["tag"] = self._http.segment(tag, image_ref=True)
        headers = self._auth_headers(registry_auth, always=False)
        async with aclosing(
            self._progress_lines("POST", "/images/create", params=params, headers=headers)
        ) as payloads:
            async for payload in payloads:
                if "error" in payload or "errorDetail" in payload:
                    # The registry's text can echo the request, so only the fact is reported.
                    raise EngineError(self._http.environment_id, "image pull failed")
                yield self._http.parse(PullProgress, payload)

    async def push(
        self, name: str, *, tag: str, registry_auth: SecretStr | None = None
    ) -> AsyncGenerator[PushProgress, None]:
        """Push a tag of a repository, yielding progress; a failure the Engine reports raises.

        The daemon refuses a push without credentials, so `X-Registry-Auth` is always sent and
        carries an empty document when `registry_auth` is None. The final `aux` object carries
        the pushed digest. Stream limits are those of `pull`.
        """
        repository = self._http.segment(name, image_ref=True)
        if "@" in repository or _IMAGE_TAG.fullmatch(tag) is None:
            raise EngineError(self._http.environment_id, "invalid resource identifier")
        headers = self._auth_headers(registry_auth, always=True)
        async with aclosing(
            self._progress_lines(
                "POST", f"/images/{repository}/push", params={"tag": tag}, headers=headers
            )
        ) as payloads:
            async for payload in payloads:
                if "error" in payload or "errorDetail" in payload:
                    raise EngineError(self._http.environment_id, "image push failed")
                yield self._http.parse(PushProgress, payload)

    async def remove(
        self, name: str, *, force: bool = False, noprune: bool = False
    ) -> tuple[ImageDeleteItem, ...]:
        """Remove an image or untag one reference, and return what the Engine says it did.

        The reply is capped at 1 MiB (ResponseTooLarge). `noprune` keeps untagged parent images.
        """
        ref = self._http.segment(name, image_ref=True)
        response = await self._http.request(
            "DELETE",
            f"/images/{ref}",
            params={"force": force, "noprune": noprune},
            timeouts=Timeouts.long(),
            max_bytes=IMAGE_REMOVE_REPLY_BYTES,
        )
        items = await asyncio.to_thread(self._removal_items, response)
        return tuple(items)

    def _removal_items(self, response: httpx.Response) -> Sequence[ImageDeleteItem]:
        try:
            document = json.loads(response.content)
        except (ValueError, RecursionError):
            raise EngineError(
                self._http.environment_id, "image removal reply is not valid JSON"
            ) from None
        return self._http.parse_list(ImageDeleteItem, document)

    def _auth_headers(
        self, registry_auth: SecretStr | None, *, always: bool
    ) -> dict[str, str] | None:
        return _registry_auth_headers(self._http, registry_auth, always=always)

    async def _progress_lines(
        self,
        method: str,
        path: str,
        *,
        params: Params,
        headers: Mapping[str, str] | None,
    ) -> AsyncGenerator[dict[str, Any], None]:
        """Yield the JSON object of each progress line, off the event loop when a batch is large."""
        environment_id = self._http.environment_id
        decoder = LineDecoder(PROGRESS_LINE_BYTES)
        async with aclosing(
            self._http.stream_bytes(
                method, path, params=params, headers=headers, timeouts=Timeouts.long()
            )
        ) as chunks:
            failed = False
            try:
                async for chunk in chunks:
                    lines = decoder.feed(chunk)
                    if sum(len(line) for line in lines) > PROGRESS_THREADED_BYTES:
                        batch = await asyncio.to_thread(_decode_lines, lines)
                    else:
                        batch = _decode_lines(lines)
                    for payload in batch:
                        yield payload
                decoder.finish()
            except (FrameDecodeError, ValueError, RecursionError):
                failed = True
            if failed:
                raise RequestOutcomeUnknown(environment_id, f"{method} {path} stream is not valid")


def _prepare_volume_list(document: Any) -> Any:
    """Unwrap the `Volumes` envelope and bound each volume's labels; anything else is refused."""
    if not isinstance(document, dict):
        return {}
    return budget_volumes(document.get("Volumes"))


def _network_created_id(http: EngineHttp, response: httpx.Response) -> str:
    try:
        document = json.loads(response.content)
    except (ValueError, RecursionError):
        raise EngineError(http.environment_id, "network create reply is not valid JSON") from None
    reply = http.parse(_CreateReply, document)
    if _NETWORK_ID.fullmatch(reply.id) is None:
        raise EngineError(http.environment_id, "network create reply carries a malformed id")
    return reply.id


def _decode_volume(http: EngineHttp, response: httpx.Response) -> Volume:
    try:
        document = json.loads(response.content)
    except (ValueError, RecursionError):
        raise EngineError(http.environment_id, "volume create reply is not valid JSON") from None
    return http.parse(Volume, document)


def _only_keys(http: EngineHttp, document: object, allowed: frozenset[str], subject: str) -> None:
    if not isinstance(document, Mapping) or not document.keys() <= allowed:
        raise EngineError(http.environment_id, f"{subject} carries an option that is not sent")


def _string_map(http: EngineHttp, value: Mapping[str, str] | None, subject: str) -> dict[str, str]:
    mapping = {} if value is None else dict(value)
    if not all(isinstance(k, str) and isinstance(v, str) for k, v in mapping.items()):
        raise EngineError(http.environment_id, f"{subject} must map strings to strings")
    return mapping


def _json_object(http: EngineHttp, content: bytes, subject: str) -> dict[str, Any]:
    try:
        document = json.loads(content)
    except (ValueError, RecursionError):
        raise EngineError(http.environment_id, f"{subject} reply is not valid JSON") from None
    if not isinstance(document, dict):
        raise EngineError(http.environment_id, f"{subject} reply is not an object")
    return document


class NetworksApi:
    """Network listing, inspection, creation, attachment and removal."""

    def __init__(self, http: EngineHttp) -> None:
        self._http = http

    async def list(self, *, filters: Filters | None = None) -> list[Network]:
        """List networks.

        The reply is capped at 16 MiB and decoded in a worker thread, with each network's labels
        cut to a fixed budget before validation. ResponseTooLarge past the cap; a partial list is
        never returned.
        """
        return await self._http.get_parsed_list(
            Network,
            "/networks",
            params=_filter_params(filters),
            max_bytes=NETWORK_LIST_BYTES,
            prepare=budget_networks,
        )

    async def count(self) -> int:
        """Count networks from a size-limited reply; ResponseTooLarge past the limit."""
        return await self._http.count_items("/networks")

    async def inspect(self, network_id: str) -> Network:
        """Fetch one network, including its attached containers; the reply is capped at 4 MiB.

        The Engine resolves the argument as an id, a name or an id prefix, so a caller that needs
        one of those checks the result against what it asked for. ResponseTooLarge past the cap.
        """
        nid = self._http.segment(network_id)
        return await self._http.get_parsed(
            Network, f"/networks/{nid}", max_bytes=NETWORK_INSPECT_BYTES
        )

    async def inspect_document(self, network_id: str) -> dict[str, Any]:
        """Fetch one network as the Engine sent it, capped at 4 MiB; the caller checks the `Id`."""
        nid = self._http.segment(network_id)
        response = await self._http.request(
            "GET", f"/networks/{nid}", max_bytes=NETWORK_INSPECT_BYTES
        )
        return await asyncio.to_thread(_json_object, self._http, response.content, "network")

    async def create(self, body: Mapping[str, Any]) -> str:
        """Create a network from an Engine create body and return its id.

        `body` may carry only Name, Driver, Internal, Attachable, EnableIPv6, IPAM, Options and
        Labels; any other key is refused unsent. EngineError when the returned id is neither 64
        lower-case hex digits nor 25 lower-case base-36 characters. The reply is capped at 64 KiB
        (ResponseTooLarge). RequestOutcomeUnknown means the network may exist.
        """
        _only_keys(self._http, body, _NETWORK_CREATE_KEYS, "network create body")
        name = body.get("Name")
        if not isinstance(name, str) or _RESOURCE_NAME.fullmatch(name) is None:
            raise EngineError(self._http.environment_id, "invalid resource identifier")
        encoded = await asyncio.to_thread(_encode_json, body)
        response = await self._http.request(
            "POST",
            "/networks/create",
            content=encoded,
            headers={"Content-Type": "application/json"},
            max_bytes=NETWORK_WRITE_REPLY_BYTES,
        )
        return _network_created_id(self._http, response)

    async def connect(self, network_id: str, body: Mapping[str, Any]) -> None:
        """Attach a container to a network.

        `body` is {"Container": id, "EndpointConfig": {"Aliases": [...], "IPAMConfig":
        {"IPv4Address": ..., "IPv6Address": ...}}} with EndpointConfig optional; any other key is
        refused unsent.
        """
        nid = self._http.segment(network_id)
        _only_keys(self._http, body, _CONNECT_KEYS, "connect body")
        container = body.get("Container")
        if not isinstance(container, str):
            raise EngineError(self._http.environment_id, "connect body names no container")
        self._http.segment(container)
        endpoint = body.get("EndpointConfig")
        if endpoint is not None:
            _only_keys(self._http, endpoint, _ENDPOINT_CONFIG_KEYS, "endpoint configuration")
            ipam = endpoint.get("IPAMConfig")
            if ipam is not None:
                _only_keys(self._http, ipam, _ENDPOINT_IPAM_KEYS, "endpoint address")
        encoded = await asyncio.to_thread(_encode_json, body)
        await self._http.request(
            "POST",
            f"/networks/{nid}/connect",
            content=encoded,
            headers={"Content-Type": "application/json"},
            max_bytes=NETWORK_WRITE_REPLY_BYTES,
        )

    async def disconnect(self, network_id: str, *, container_id: str) -> None:
        """Detach a container from a network; the Engine is never asked to force it."""
        nid = self._http.segment(network_id)
        cid = self._http.segment(container_id)
        await self._http.request(
            "POST",
            f"/networks/{nid}/disconnect",
            content=_encode_json({"Container": cid, "Force": False}),
            headers={"Content-Type": "application/json"},
            max_bytes=NETWORK_WRITE_REPLY_BYTES,
        )

    async def remove(self, network_id: str) -> None:
        """Remove a network."""
        nid = self._http.segment(network_id)
        await self._http.request("DELETE", f"/networks/{nid}", max_bytes=ACTION_REPLY_BYTES)


class VolumesApi:
    """Volume listing, inspection, creation and removal."""

    def __init__(self, http: EngineHttp) -> None:
        self._http = http

    async def list(self, *, filters: Filters | None = None) -> list[Volume]:
        """List volumes.

        The reply is capped at 16 MiB and decoded in a worker thread, with each volume's labels
        cut to a fixed budget before validation. ResponseTooLarge past the cap; a partial list is
        never returned.
        """
        return await self._http.get_parsed_list(
            Volume,
            "/volumes",
            params=_filter_params(filters),
            max_bytes=VOLUME_LIST_BYTES,
            prepare=_prepare_volume_list,
        )

    async def count(self) -> int:
        """Count volumes from a size-limited reply; ResponseTooLarge past the limit."""
        return await self._http.count_items("/volumes", key="Volumes")

    async def inspect(self, name: str) -> Volume:
        """Fetch one volume; the reply is capped at 4 MiB (ResponseTooLarge)."""
        vol = self._http.segment(name)
        return await self._http.get_parsed(
            Volume, f"/volumes/{vol}", max_bytes=VOLUME_INSPECT_BYTES
        )

    async def create(
        self,
        *,
        name: str,
        driver: str = "local",
        driver_opts: Mapping[str, str] | None = None,
        labels: Mapping[str, str] | None = None,
    ) -> Volume:
        """Create a volume and return what the Engine reports.

        The Engine answers an existing name of the same driver with that volume, not an error,
        so a caller that must not adopt one checks first. The reply is capped at 1 MiB
        (ResponseTooLarge). RequestOutcomeUnknown means the volume may exist.
        """
        environment_id = self._http.environment_id
        if _RESOURCE_NAME.fullmatch(name) is None:
            raise EngineError(environment_id, "invalid resource identifier")
        if _VOLUME_DRIVER.fullmatch(driver) is None:
            raise EngineError(environment_id, "volume driver name is malformed")
        body: dict[str, Any] = {"Name": name, "Driver": driver}
        options = _string_map(self._http, driver_opts, "volume driver options")
        if options:
            body["DriverOpts"] = options
        tags = _string_map(self._http, labels, "volume labels")
        if tags:
            body["Labels"] = tags
        encoded = await asyncio.to_thread(_encode_json, body)
        response = await self._http.request(
            "POST",
            "/volumes/create",
            content=encoded,
            headers={"Content-Type": "application/json"},
            max_bytes=VOLUME_CREATE_REPLY_BYTES,
        )
        return await asyncio.to_thread(_decode_volume, self._http, response)

    async def remove(self, name: str, *, force: bool = False) -> None:
        """Remove a volume."""
        vol = self._http.segment(name)
        await self._http.request(
            "DELETE", f"/volumes/{vol}", params={"force": force}, max_bytes=ACTION_REPLY_BYTES
        )


class SystemApi:
    """Host information and the events stream."""

    def __init__(self, http: EngineHttp) -> None:
        self._http = http

    async def info(self) -> SystemInfo:
        """Fetch host-level facts."""
        return await self._http.get_parsed(SystemInfo, "/info", max_bytes=INFO_RESPONSE_BYTES)

    async def image_disk_usage(self) -> ImageDiskUsage:
        """Fetch the bytes the host's images occupy, each shared layer counted once.

        Asks for image data only (`type=image`). The reply is capped at 16 MiB and decoded in a
        worker thread. ResponseTooLarge past the cap.
        """
        return await self._http.get_parsed(
            ImageDiskUsage,
            "/system/df",
            params={"type": "image"},
            max_bytes=DISK_USAGE_BYTES,
        )

    def events(
        self,
        *,
        since: int | None = None,
        filters: Filters | None = None,
        backoff: BackoffPolicy | None = None,
        replay_seconds: int | None = None,
    ) -> AsyncGenerator[EngineEvent, None]:
        """Stream events, reconnecting with backoff until the client closes.

        `replay_seconds` starts the first connection that far before now, which gives a reconnect
        before the first event a point to resume from; it excludes `since`. Wrap in
        `contextlib.aclosing` to release the stream early.
        """
        if replay_seconds is not None:
            if since is not None or replay_seconds < 0:
                raise ValueError("replay_seconds excludes since and is not negative")
            since = time.time_ns() // 1_000_000_000 - replay_seconds
        return watch_events(self._http, since=since, filters=filters, backoff=backoff)
