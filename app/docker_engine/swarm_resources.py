"""The Swarm Engine calls: cluster, services, tasks, nodes, configs, secrets and distribution."""

import asyncio
import base64
import binascii
import re
from collections.abc import AsyncGenerator, Mapping
from contextlib import aclosing
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.docker_engine.engine_http import EngineHttp, Params
from app.docker_engine.errors import EngineError, EnvironmentUnreachable
from app.docker_engine.frames import (
    FrameDecodeError,
    LogFrame,
    LogFrameDecoder,
    TruncatedStream,
)
from app.docker_engine.labels import (
    budget_service,
    budget_services,
    budget_spec_object,
    budget_spec_objects,
)
from app.docker_engine.models import (
    ConfigDocument,
    DistributionDescriptor,
    NodeDocument,
    ObjectVersion,
    ServiceDocument,
    SwarmCluster,
    SwarmConfig,
    SwarmNode,
    SwarmSecret,
    SwarmService,
    SwarmTask,
)
from app.docker_engine.resources import (
    LOG_FRAME_BYTES,
    Filters,
    _encode_json,
    _filter_params,
    _json_object,
    _only_keys,
    _registry_auth_headers,
    _string_map,
    _time_bound,
)
from app.docker_engine.timeouts import Timeouts
from app.logging import get_logger

logger = get_logger(__name__)

_SWARM_NAMESPACE_LABEL = "com.docker.stack.namespace"
_SWARM_ID = re.compile(r"[0-9a-z]{25}")
_SERVICE_NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9_-]{0,61}[A-Za-z0-9])?")
_SWARM_OBJECT_NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9_.-]{0,62}[A-Za-z0-9])?")
_RAW_STREAM = "application/vnd.docker.raw-stream"
_MULTIPLEXED_STREAM = "application/vnd.docker.multiplexed-stream"
# Keys a service create or update body may carry.
_SERVICE_SPEC_KEYS = frozenset(
    {"Name", "Labels", "TaskTemplate", "Mode", "UpdateConfig", "RollbackConfig", "EndpointSpec"}
)
_NODE_SPEC_KEYS = frozenset({"Name", "Labels", "Role", "Availability"})
_REGISTRY_AUTH_SOURCES = frozenset({"spec", "previous-spec"})
_CONFIG_DATA_MAX_BYTES = 1_023_999
_SECRET_DATA_MAX_BYTES = 511_999
_DRIVER_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}")
_DRIVER_OPTION_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
MAX_DRIVER_OPTIONS = 16
MAX_DRIVER_OPTION_VALUE = 1024

SWARM_INSPECT_BYTES = 1024 * 1024
STACK_NAMESPACES_BYTES = 4 * 1024 * 1024
SERVICE_LIST_BYTES = 16 * 1024 * 1024
SERVICE_INSPECT_BYTES = 4 * 1024 * 1024
SWARM_WRITE_REPLY_BYTES = 64 * 1024
TASK_LIST_BYTES = 16 * 1024 * 1024
TASK_INSPECT_BYTES = 1024 * 1024
NODE_LIST_BYTES = 4 * 1024 * 1024
NODE_INSPECT_BYTES = 1024 * 1024
CONFIG_LIST_BYTES = 32 * 1024 * 1024
CONFIG_INSPECT_BYTES = 4 * 1024 * 1024
SECRET_LIST_BYTES = 16 * 1024 * 1024
SECRET_INSPECT_BYTES = 1024 * 1024
DISTRIBUTION_BYTES = 1024 * 1024


@dataclass(frozen=True, slots=True)
class SecretDriver:
    """A secret-provider plugin and the options it is called with."""

    name: str
    options: Mapping[str, str] = field(default_factory=dict, repr=False)


class _LabelledSpec(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True, frozen=True)

    labels: dict[str, str | None] | None = Field(default=None, alias="Labels")


class _LabelledService(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True, frozen=True)

    spec: _LabelledSpec = Field(default_factory=_LabelledSpec, alias="Spec")


class _SwarmCreateReply(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True, frozen=True)

    id: str = Field(alias="ID")
    warnings: list[str] | None = Field(default=None, alias="Warnings")


def _swarm_log_params(
    http: EngineHttp,
    *,
    follow: bool,
    stdout: bool,
    stderr: bool,
    since: int | str | None,
    until: int | str | None,
    tail: int | None,
) -> dict[str, str | int | bool]:
    params: dict[str, str | int | bool] = {
        "follow": follow,
        "stdout": stdout,
        "stderr": stderr,
        "timestamps": True,
        "details": True,
    }
    if since is not None:
        params["since"] = _time_bound(http, since)
    if until is not None:
        params["until"] = _time_bound(http, until)
    if tail is not None:
        if isinstance(tail, bool) or tail < 0:
            raise EngineError(http.environment_id, "log tail is out of range")
        params["tail"] = tail
    return params


def _swarm_id(http: EngineHttp, value: str) -> str:
    if not isinstance(value, str) or _SWARM_ID.fullmatch(value) is None:
        raise EngineError(http.environment_id, "invalid resource identifier")
    return value


def _version(http: EngineHttp, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 2**63 - 1:
        raise EngineError(http.environment_id, "object version is out of range")
    return value


def _swarm_created(http: EngineHttp, response: httpx.Response, subject: str) -> _SwarmCreateReply:
    reply = http.parse(_SwarmCreateReply, _json_object(http, response.content, subject))
    if _SWARM_ID.fullmatch(reply.id) is None:
        raise EngineError(http.environment_id, f"{subject} reply carries a malformed id")
    return reply


def _raw_object(
    http: EngineHttp, response: httpx.Response, subject: str
) -> tuple[str, int, dict[str, Any], dict[str, Any] | None]:
    document = _json_object(http, response.content, subject)
    identifier = document.get("ID")
    spec = document.get("Spec")
    previous = document.get("PreviousSpec")
    if (
        not isinstance(identifier, str)
        or not identifier
        or not isinstance(spec, dict)
        or not (previous is None or isinstance(previous, dict))
    ):
        raise EngineError(http.environment_id, f"{subject} reply did not match the expected shape")
    return identifier, http.parse(ObjectVersion, document.get("Version")).index, spec, previous


def _decode_service_document(http: EngineHttp, response: httpx.Response) -> ServiceDocument:
    identifier, version, spec, previous = _raw_object(http, response, "service")
    return ServiceDocument(identifier, version, spec, previous)


def _decode_node_document(http: EngineHttp, response: httpx.Response) -> NodeDocument:
    identifier, version, spec, _ = _raw_object(http, response, "node")
    return NodeDocument(identifier, version, spec)


def _decode_config(http: EngineHttp, response: httpx.Response) -> ConfigDocument:
    document = _json_object(http, response.content, "config")
    spec = document.get("Spec")
    encoded = spec.get("Data") if isinstance(spec, dict) else None
    config = http.parse(SwarmConfig, budget_spec_object(document))
    if encoded is None:
        return ConfigDocument(config, b"")
    if not isinstance(encoded, str):
        raise EngineError(http.environment_id, "config content is not base64")
    try:
        return ConfigDocument(config, base64.b64decode(encoded, validate=True))
    except (binascii.Error, ValueError):
        raise EngineError(http.environment_id, "config content is not base64") from None


def _decode_distribution(http: EngineHttp, response: httpx.Response) -> DistributionDescriptor:
    return http.parse(DistributionDescriptor, _json_object(http, response.content, "distribution"))


def _object_body(
    name: str,
    data: bytes | None,
    labels: dict[str, str],
    templating: str | None,
    driver: tuple[str, dict[str, str]] | None,
) -> bytes:
    body: dict[str, Any] = {"Name": name}
    if data is not None:
        body["Data"] = base64.b64encode(data).decode("ascii")
    if labels:
        body["Labels"] = labels
    if templating is not None:
        body["Templating"] = {"Name": templating}
    if driver is not None:
        driver_name, options = driver
        body["Driver"] = {"Name": driver_name, **({"Options": options} if options else {})}
    return _encode_json(body)


def _object_name(http: EngineHttp, name: str) -> str:
    if not isinstance(name, str) or _SWARM_OBJECT_NAME.fullmatch(name) is None:
        raise EngineError(http.environment_id, "invalid resource identifier")
    return name


def _templating(http: EngineHttp, templating: str | None, subject: str) -> str | None:
    if templating is not None and templating != "golang":
        raise EngineError(http.environment_id, f"{subject} templating is not supported")
    return templating


def _driver_body(http: EngineHttp, driver: SecretDriver) -> tuple[str, dict[str, str]]:
    if not isinstance(driver, SecretDriver):
        raise EngineError(http.environment_id, "secret driver is malformed")
    if not isinstance(driver.name, str) or _DRIVER_NAME.fullmatch(driver.name) is None:
        raise EngineError(http.environment_id, "secret driver name is invalid")
    options = _string_map(http, driver.options, "secret driver options")
    if len(options) > MAX_DRIVER_OPTIONS or not all(
        _DRIVER_OPTION_KEY.fullmatch(key) is not None and len(value) <= MAX_DRIVER_OPTION_VALUE
        for key, value in options.items()
    ):
        raise EngineError(http.environment_id, "secret driver options are out of range")
    return driver.name, options


async def _create_object(
    http: EngineHttp,
    path: str,
    subject: str,
    *,
    name: str,
    data: bytes | None,
    labels: Mapping[str, str] | None,
    max_bytes: int,
    templating: str | None = None,
    driver: SecretDriver | None = None,
) -> str:
    _object_name(http, name)
    if driver is None:
        if not isinstance(data, bytes) or not 0 < len(data) <= max_bytes:
            raise EngineError(http.environment_id, f"{subject} content size is out of range")
    elif data is not None:
        raise EngineError(http.environment_id, f"{subject} with a driver carries no content")
    tags = _string_map(http, labels, f"{subject} labels")
    kind = _templating(http, templating, subject)
    driver_body = None if driver is None else _driver_body(http, driver)
    encoded = await asyncio.to_thread(_object_body, name, data, tags, kind, driver_body)
    response = await http.request(
        "POST",
        path,
        content=encoded,
        headers={"Content-Type": "application/json"},
        max_bytes=SWARM_WRITE_REPLY_BYTES,
    )
    return _swarm_created(http, response, f"{subject} create").id


async def _update_object_labels(
    http: EngineHttp,
    collection: str,
    object_id: str,
    *,
    name: str,
    labels: Mapping[str, str],
    version: int,
) -> None:
    oid = _swarm_id(http, object_id)
    _object_name(http, name)
    tags = _string_map(http, labels, f"{collection} labels")
    body = {"Name": name, "Labels": tags}
    encoded = await asyncio.to_thread(_encode_json, body)
    await http.request(
        "POST",
        f"/{collection}/{oid}/update",
        params={"version": _version(http, version)},
        content=encoded,
        headers={"Content-Type": "application/json"},
        max_bytes=SWARM_WRITE_REPLY_BYTES,
    )


def _canonical_id_filter(
    http: EngineHttp, filters: Filters | None, key: str, subject: str
) -> frozenset[str] | None:
    if not filters or key not in filters:
        return None
    values = filters[key]
    if not values or not all(isinstance(v, str) and _SWARM_ID.fullmatch(v) for v in values):
        raise EngineError(http.environment_id, f"{subject} filter must name ids")
    return frozenset(values)


class _HasId(Protocol):
    @property
    def id(self) -> str: ...


def _canonical_entries[T: _HasId](items: list[T]) -> list[T]:
    return [item for item in items if _SWARM_ID.fullmatch(item.id) is not None]


def _raw_framing(content_type: str | None, tty_hint: bool) -> bool:
    kind = (content_type or "").split(";", 1)[0].strip().lower()
    if kind == _RAW_STREAM:
        return True
    if kind == _MULTIPLEXED_STREAM:
        return False
    return tty_hint


async def _framed_log_stream(
    http: EngineHttp,
    path: str,
    params: Params,
    *,
    tty_hint: bool,
    max_frame_bytes: int,
) -> AsyncGenerator[LogFrame, None]:
    """Yield log frames, choosing raw or multiplexed framing from the response's Content-Type.

    `tty_hint` applies only when the response names neither framing.
    """
    raw = tty_hint

    def choose(headers: Mapping[str, str]) -> None:
        nonlocal raw
        raw = _raw_framing(headers.get("content-type"), tty_hint)

    decoder = LogFrameDecoder(max_frame_bytes)
    async with aclosing(http.stream_bytes("GET", path, params=params, on_headers=choose)) as chunks:
        try:
            async for chunk in chunks:
                if raw:
                    for start in range(0, len(chunk), max_frame_bytes):
                        yield LogFrame("stdout", chunk[start : start + max_frame_bytes])
                else:
                    for frame in decoder.feed(chunk):
                        yield frame
            if not raw:
                decoder.finish()
        except TruncatedStream as exc:
            raise EnvironmentUnreachable(http.environment_id, str(exc)) from None
        except FrameDecodeError as exc:
            raise EngineError(http.environment_id, str(exc)) from None


class SwarmApi:
    """Swarm identity and counts; a daemon that is not a manager fails each with EngineError."""

    def __init__(self, http: EngineHttp) -> None:
        self._http = http

    async def inspect(self) -> SwarmCluster:
        """Fetch the cluster identity; the reply is capped at 1 MiB (ResponseTooLarge).

        The join tokens in the reply are never modelled.
        """
        return await self._http.get_parsed(SwarmCluster, "/swarm", max_bytes=SWARM_INSPECT_BYTES)

    async def count_nodes(self) -> int:
        """Count nodes from a size-limited reply; ResponseTooLarge past the limit."""
        return await self._http.count_items("/nodes")

    async def count_services(self) -> int:
        """Count services from a size-limited reply; ResponseTooLarge past the limit."""
        return await self._http.count_items("/services")

    async def stack_namespaces(self) -> frozenset[str]:
        """Return the case-folded stack namespaces that label a service.

        The Engine filters on the label key alone, the reply is capped at 4 MiB and decoded in a
        worker thread with the label budget applied, and only the namespace label is read.
        ResponseTooLarge past the cap; a partial set is never returned.
        """
        services = await self._http.get_parsed_list(
            _LabelledService,
            "/services",
            params=_filter_params({"label": [_SWARM_NAMESPACE_LABEL]}),
            max_bytes=STACK_NAMESPACES_BYTES,
            prepare=budget_services,
        )
        return frozenset(
            value.casefold()
            for service in services
            for key, value in (service.spec.labels or {}).items()
            if key == _SWARM_NAMESPACE_LABEL and value
        )


class ServicesApi:
    """Service listing, inspection, creation, update, removal and logs."""

    def __init__(self, http: EngineHttp) -> None:
        self._http = http

    async def list(self, *, filters: Filters | None = None) -> list[SwarmService]:
        """List services with their task counts.

        The reply is capped at 16 MiB and decoded in a worker thread, with the labels of each
        spec and container spec cut to a fixed budget before validation. ResponseTooLarge past the
        cap; a partial list is never returned.
        """
        return _canonical_entries(
            await self._http.get_parsed_list(
                SwarmService,
                "/services",
                params=_filter_params(filters, status=True),
                max_bytes=SERVICE_LIST_BYTES,
                prepare=budget_services,
            )
        )

    async def inspect(self, service_id: str) -> SwarmService:
        """Fetch one service for display; the reply is capped at 4 MiB (ResponseTooLarge).

        The Engine resolves the argument as an id, a name or an id prefix, so a caller that needs
        one of those checks the returned `id` against what it asked for. Labels are budgeted, so
        the result is never the basis of an update; use `document` for that.
        """
        sid = self._http.segment(service_id)
        return await self._http.get_parsed(
            SwarmService,
            f"/services/{sid}",
            max_bytes=SERVICE_INSPECT_BYTES,
            prepare=budget_service,
        )

    async def document(self, service_id: str) -> ServiceDocument:
        """Fetch one service's raw spec and previous spec, unbudgeted, for an update.

        The reply is capped at 4 MiB (ResponseTooLarge) and decoded in a worker thread. Every
        field of both specs is kept, unknown ones included. The `id` is the Engine's, to be
        checked by the caller as for `inspect`.
        """
        sid = self._http.segment(service_id)
        response = await self._http.request(
            "GET", f"/services/{sid}", max_bytes=SERVICE_INSPECT_BYTES
        )
        return await asyncio.to_thread(_decode_service_document, self._http, response)

    async def create(self, spec: Mapping[str, Any], *, registry_auth: SecretStr | None) -> str:
        """Create a service from a spec and return its id.

        `spec` may carry only Name, Labels, TaskTemplate, Mode, UpdateConfig, RollbackConfig and
        EndpointSpec, and its Name must be a valid service name; anything else is refused unsent.
        `registry_auth` is the base64 `X-Registry-Auth` value, sent only when given, never in a
        message or log line; a value outside the base64 alphabets is refused unsent. The body is
        encoded in a worker thread and the reply is capped at 64 KiB (ResponseTooLarge).
        EngineError when the returned id is not 25 lower-case base-36 characters. The Engine's
        warnings are counted in a debug log line and dropped. RequestOutcomeUnknown means the
        service may exist.
        """
        _only_keys(self._http, spec, _SERVICE_SPEC_KEYS, "service spec")
        name = spec.get("Name")
        if not isinstance(name, str) or _SERVICE_NAME.fullmatch(name) is None:
            raise EngineError(self._http.environment_id, "invalid resource identifier")
        headers = {"Content-Type": "application/json"}
        headers.update(_registry_auth_headers(self._http, registry_auth, always=False) or {})
        encoded = await asyncio.to_thread(_encode_json, spec)
        response = await self._http.request(
            "POST",
            "/services/create",
            content=encoded,
            headers=headers,
            timeouts=Timeouts.long(),
            max_bytes=SWARM_WRITE_REPLY_BYTES,
        )
        reply = _swarm_created(self._http, response, "service create")
        if reply.warnings:
            logger.debug(
                "service_create_warnings",
                extra={"environment_id": self._http.environment_id, "count": len(reply.warnings)},
            )
        return reply.id

    async def update(
        self,
        service_id: str,
        spec: Mapping[str, Any],
        *,
        version: int,
        registry_auth: SecretStr | None = None,
        registry_auth_from: Literal["spec", "previous-spec"] | None = None,
        rollback: bool = False,
    ) -> None:
        """Replace a service's spec, provided its version is still `version`.

        `service_id` must be a 25-character Swarm id, so a name or prefix can never resolve to
        another service. `spec` may carry only the keys `create` accepts. With `rollback` the
        Engine restores the previous spec and ignores the body's content, which must still be a
        spec. `registry_auth` and `registry_auth_from` are exclusive; the first is sent as
        `X-Registry-Auth` as for `create`, the second asks the Engine to reuse the credentials
        it holds. With neither, the empty auth document is sent: an update that names no
        credential source must not inherit the ones stored in the spec. Docker answers a stale
        version with HTTP 500, which arrives as an EngineError with that status code. The reply is
        capped at 64 KiB (ResponseTooLarge). RequestOutcomeUnknown means the update may have been
        applied.
        """
        sid = _swarm_id(self._http, service_id)
        _only_keys(self._http, spec, _SERVICE_SPEC_KEYS, "service spec")
        params: dict[str, str | int | bool] = {"version": _version(self._http, version)}
        if registry_auth is not None and registry_auth_from is not None:
            raise EngineError(self._http.environment_id, "registry credential source is ambiguous")
        if registry_auth_from is not None:
            if registry_auth_from not in _REGISTRY_AUTH_SOURCES:
                raise EngineError(
                    self._http.environment_id, "registry credential source is unknown"
                )
            params["registryAuthFrom"] = registry_auth_from
        if rollback:
            params["rollback"] = "previous"
        headers = {"Content-Type": "application/json"}
        headers.update(
            _registry_auth_headers(self._http, registry_auth, always=registry_auth_from is None)
            or {}
        )
        encoded = await asyncio.to_thread(_encode_json, spec)
        await self._http.request(
            "POST",
            f"/services/{sid}/update",
            params=params,
            content=encoded,
            headers=headers,
            timeouts=Timeouts.long(),
            max_bytes=SWARM_WRITE_REPLY_BYTES,
        )

    async def remove(self, service_id: str) -> None:
        """Remove a service; `service_id` must be a 25-character Swarm id."""
        sid = _swarm_id(self._http, service_id)
        await self._http.request("DELETE", f"/services/{sid}", max_bytes=SWARM_WRITE_REPLY_BYTES)

    async def logs(
        self,
        service_id: str,
        *,
        tty: bool,
        follow: bool = True,
        stdout: bool = True,
        stderr: bool = True,
        since: int | str | None = None,
        until: int | str | None = None,
        tail: int | None = None,
        max_frame_bytes: int = LOG_FRAME_BYTES,
    ) -> AsyncGenerator[LogFrame, None]:
        """Stream a service's output across its tasks as frames, each line carrying its details.

        Timestamps and details are always requested. The response's Content-Type decides whether
        frames are multiplexed or raw; `tty` is the fallback when it names neither. `since` and
        `until` are Unix seconds or `seconds.nanos` text (see `format_engine_timestamp`). `tail`
        is applied by the Engine per task. No frame is larger than `max_frame_bytes`: a
        multiplexed frame declaring more ends the stream with EngineError, and a raw chunk is
        split. Wrap in `contextlib.aclosing` to release the stream early.
        """
        sid = self._http.segment(service_id)
        if max_frame_bytes < 1:
            raise EngineError(self._http.environment_id, "log frame limit is not positive")
        params = _swarm_log_params(
            self._http,
            follow=follow,
            stdout=stdout,
            stderr=stderr,
            since=since,
            until=until,
            tail=tail,
        )
        async with aclosing(
            _framed_log_stream(
                self._http,
                f"/services/{sid}/logs",
                params,
                tty_hint=tty,
                max_frame_bytes=max_frame_bytes,
            )
        ) as frames:
            async for frame in frames:
                yield frame


class TasksApi:
    """Task listing, inspection and logs."""

    def __init__(self, http: EngineHttp) -> None:
        self._http = http

    async def list(self, *, filters: Filters | None = None) -> list[SwarmTask]:
        """List tasks, including the history Docker retains.

        A `service` or `node` filter must name 25-character Swarm ids, at least one, and the
        result keeps only tasks whose `service_id` or `node_id` is one of them: the Engine
        resolves names and prefixes in these filters, so its match is not exact. An entry whose
        id is not 25 lower-case base-36 characters is dropped. A removed service is NotFound. The
        reply is capped at 16 MiB and decoded in a worker thread; ResponseTooLarge past the cap,
        and a partial list is never returned.
        """
        services = _canonical_id_filter(self._http, filters, "service", "task service")
        nodes = _canonical_id_filter(self._http, filters, "node", "task node")
        tasks = _canonical_entries(
            await self._http.get_parsed_list(
                SwarmTask, "/tasks", params=_filter_params(filters), max_bytes=TASK_LIST_BYTES
            )
        )
        return [
            task
            for task in tasks
            if (services is None or task.service_id in services)
            and (nodes is None or task.node_id in nodes)
        ]

    async def inspect(self, task_id: str) -> SwarmTask:
        """Fetch one task; the reply is capped at 1 MiB (ResponseTooLarge).

        The Engine resolves the argument as an id, a name or an id prefix, so a caller that needs
        one of those checks the returned `id` against what it asked for.
        """
        tid = self._http.segment(task_id)
        return await self._http.get_parsed(SwarmTask, f"/tasks/{tid}", max_bytes=TASK_INSPECT_BYTES)

    async def logs(
        self,
        task_id: str,
        *,
        tty: bool,
        follow: bool = True,
        stdout: bool = True,
        stderr: bool = True,
        since: int | str | None = None,
        until: int | str | None = None,
        tail: int | None = None,
        max_frame_bytes: int = LOG_FRAME_BYTES,
    ) -> AsyncGenerator[LogFrame, None]:
        """Stream one task's output as frames, with the same options and framing as service logs."""
        tid = self._http.segment(task_id)
        if max_frame_bytes < 1:
            raise EngineError(self._http.environment_id, "log frame limit is not positive")
        params = _swarm_log_params(
            self._http,
            follow=follow,
            stdout=stdout,
            stderr=stderr,
            since=since,
            until=until,
            tail=tail,
        )
        async with aclosing(
            _framed_log_stream(
                self._http,
                f"/tasks/{tid}/logs",
                params,
                tty_hint=tty,
                max_frame_bytes=max_frame_bytes,
            )
        ) as frames:
            async for frame in frames:
                yield frame


class NodesApi:
    """Node listing, inspection and availability changes."""

    def __init__(self, http: EngineHttp) -> None:
        self._http = http

    async def list(self) -> list[SwarmNode]:
        """List nodes; the reply is capped at 4 MiB and decoded in a worker thread.

        An entry whose id is not 25 lower-case base-36 characters is dropped.
        """
        return _canonical_entries(
            await self._http.get_parsed_list(SwarmNode, "/nodes", max_bytes=NODE_LIST_BYTES)
        )

    async def inspect(self, node_id: str) -> SwarmNode:
        """Fetch one node; the reply is capped at 1 MiB (ResponseTooLarge).

        The Engine resolves the argument as an id, a hostname or an id prefix, so a caller that
        needs one of those checks the returned `id` against what it asked for.
        """
        nid = self._http.segment(node_id)
        return await self._http.get_parsed(SwarmNode, f"/nodes/{nid}", max_bytes=NODE_INSPECT_BYTES)

    async def document(self, node_id: str) -> NodeDocument:
        """Fetch one node's raw spec for an update; the reply is capped at 1 MiB."""
        nid = self._http.segment(node_id)
        response = await self._http.request("GET", f"/nodes/{nid}", max_bytes=NODE_INSPECT_BYTES)
        return await asyncio.to_thread(_decode_node_document, self._http, response)

    async def update(self, node_id: str, spec: Mapping[str, Any], *, version: int) -> None:
        """Replace a node's spec, provided its version is still `version`.

        `node_id` must be a 25-character Swarm id. `spec` may carry only Name, Labels, Role and
        Availability. Docker answers a stale version with HTTP 500, which arrives as an
        EngineError with that status code. RequestOutcomeUnknown means the update may have
        been applied.
        """
        nid = _swarm_id(self._http, node_id)
        _only_keys(self._http, spec, _NODE_SPEC_KEYS, "node spec")
        encoded = await asyncio.to_thread(_encode_json, spec)
        await self._http.request(
            "POST",
            f"/nodes/{nid}/update",
            params={"version": _version(self._http, version)},
            content=encoded,
            headers={"Content-Type": "application/json"},
            max_bytes=SWARM_WRITE_REPLY_BYTES,
        )

    async def remove(self, node_id: str) -> None:
        """Remove a node; `node_id` must be a 25-character Swarm id and no `force` is sent.

        The Engine refuses a node that is not down, and a manager.
        """
        nid = _swarm_id(self._http, node_id)
        await self._http.request("DELETE", f"/nodes/{nid}", max_bytes=SWARM_WRITE_REPLY_BYTES)


class ConfigsApi:
    """Config listing, inspection, creation and removal."""

    def __init__(self, http: EngineHttp) -> None:
        self._http = http

    async def list(self, *, filters: Filters | None = None) -> list[SwarmConfig]:
        """List configs without their content.

        The reply is capped at 32 MiB and decoded in a worker thread, where each config's
        content is dropped and its labels are cut to a fixed budget before validation.
        ResponseTooLarge past the cap; a partial list is never returned. An entry whose id is not
        25 lower-case base-36 characters is dropped.
        """
        return _canonical_entries(
            await self._http.get_parsed_list(
                SwarmConfig,
                "/configs",
                params=_filter_params(filters),
                max_bytes=CONFIG_LIST_BYTES,
                prepare=budget_spec_objects,
            )
        )

    async def inspect(self, config_id: str) -> ConfigDocument:
        """Fetch one config with its decoded content; the reply is capped at 4 MiB.

        Decoded in a worker thread (ResponseTooLarge past the cap). The Engine resolves the
        argument as an id, a name or an id prefix, so a caller that needs one of those checks
        the returned `config.id` against what it asked for. EngineError when the content is not
        base64.
        """
        cid = self._http.segment(config_id)
        response = await self._http.request(
            "GET", f"/configs/{cid}", max_bytes=CONFIG_INSPECT_BYTES
        )
        return await asyncio.to_thread(_decode_config, self._http, response)

    async def create(
        self,
        *,
        name: str,
        data: bytes,
        labels: Mapping[str, str] | None,
        templating: Literal["golang"] | None = None,
    ) -> str:
        """Create a config and return its id.

        The body carries only Name, Labels, Data and, when `templating` is given, Templating.
        `data` must be 1 to 1,023,999 bytes and `name` a valid config name, else EngineError
        unsent. The reply is capped at 64 KiB (ResponseTooLarge). EngineError when the returned
        id is not 25 lower-case base-36 characters. RequestOutcomeUnknown means the config may
        exist.
        """
        return await _create_object(
            self._http,
            "/configs/create",
            "config",
            name=name,
            data=data,
            labels=labels,
            max_bytes=_CONFIG_DATA_MAX_BYTES,
            templating=templating,
        )

    async def update_labels(
        self, config_id: str, *, name: str, labels: Mapping[str, str], version: int
    ) -> None:
        """Replace a config's labels, provided its version is still `version`.

        `config_id` must be a 25-character Swarm id and `name` the config's current name. The
        body carries only Name and Labels, which is the one change the Engine accepts. A stale
        version arrives as an EngineError with HTTP status 500. RequestOutcomeUnknown means the
        update may have been applied.
        """
        await _update_object_labels(
            self._http, "configs", config_id, name=name, labels=labels, version=version
        )

    async def remove(self, config_id: str) -> None:
        """Remove a config; `config_id` must be a 25-character Swarm id."""
        cid = _swarm_id(self._http, config_id)
        await self._http.request("DELETE", f"/configs/{cid}", max_bytes=SWARM_WRITE_REPLY_BYTES)


class SecretsApi:
    """Secret listing, inspection, creation and removal. No call returns a secret's value."""

    def __init__(self, http: EngineHttp) -> None:
        self._http = http

    async def list(self, *, filters: Filters | None = None) -> list[SwarmSecret]:
        """List secrets.

        The reply is capped at 16 MiB and decoded in a worker thread, where any `Spec.Data` a
        daemon sends is dropped and labels are cut to a fixed budget before validation.
        ResponseTooLarge past the cap; a partial list is never returned. An entry whose id is not
        25 lower-case base-36 characters is dropped.
        """
        return _canonical_entries(
            await self._http.get_parsed_list(
                SwarmSecret,
                "/secrets",
                params=_filter_params(filters),
                max_bytes=SECRET_LIST_BYTES,
                prepare=budget_spec_objects,
            )
        )

    async def inspect(self, secret_id: str) -> SwarmSecret:
        """Fetch one secret's metadata; the reply is capped at 1 MiB (ResponseTooLarge).

        The Engine resolves the argument as an id, a name or an id prefix, so a caller that needs
        one of those checks the returned `id` against what it asked for.
        """
        sid = self._http.segment(secret_id)
        return await self._http.get_parsed(
            SwarmSecret,
            f"/secrets/{sid}",
            max_bytes=SECRET_INSPECT_BYTES,
            prepare=budget_spec_object,
        )

    async def create(
        self,
        *,
        name: str,
        data: bytes | None,
        labels: Mapping[str, str] | None,
        templating: Literal["golang"] | None = None,
        driver: SecretDriver | None = None,
    ) -> str:
        """Create a secret and return its id.

        The body carries only Name, Labels, Templating, Driver and Data. With a `driver`, `data`
        must be None and Data is omitted; without one, `data` must be 1 to 511,999 bytes. `name`
        must be a valid secret name. Anything else is EngineError unsent. `data` and driver
        option values appear in no exception, log line or repr. The reply is capped at 64 KiB
        (ResponseTooLarge). EngineError when the returned id is not 25 lower-case base-36
        characters. RequestOutcomeUnknown means the secret may exist.
        """
        return await _create_object(
            self._http,
            "/secrets/create",
            "secret",
            name=name,
            data=data,
            labels=labels,
            max_bytes=_SECRET_DATA_MAX_BYTES,
            templating=templating,
            driver=driver,
        )

    async def update_labels(
        self, secret_id: str, *, name: str, labels: Mapping[str, str], version: int
    ) -> None:
        """Replace a secret's labels, provided its version is still `version`.

        Same contract as `ConfigsApi.update_labels`.
        """
        await _update_object_labels(
            self._http, "secrets", secret_id, name=name, labels=labels, version=version
        )

    async def remove(self, secret_id: str) -> None:
        """Remove a secret; `secret_id` must be a 25-character Swarm id."""
        sid = _swarm_id(self._http, secret_id)
        await self._http.request("DELETE", f"/secrets/{sid}", max_bytes=SWARM_WRITE_REPLY_BYTES)


class DistributionApi:
    """Registry lookups made by the daemon, which works on a worker as well as a manager."""

    def __init__(self, http: EngineHttp) -> None:
        self._http = http

    async def inspect(
        self, reference: str, *, registry_auth: SecretStr | None
    ) -> DistributionDescriptor:
        """Resolve an image reference to its content digest at its registry.

        `registry_auth` is the base64 `X-Registry-Auth` value, sent only when given, never in a
        message or log line; a value outside the base64 alphabets is refused unsent. The reply is
        capped at 1 MiB (ResponseTooLarge). EngineError when the digest is not `sha256:` and 64
        lower-case hex digits.
        """
        ref = self._http.segment(reference, image_ref=True)
        headers = _registry_auth_headers(self._http, registry_auth, always=False)
        response = await self._http.request(
            "GET", f"/distribution/{ref}/json", headers=headers, max_bytes=DISTRIBUTION_BYTES
        )
        return await asyncio.to_thread(_decode_distribution, self._http, response)
