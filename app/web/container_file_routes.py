"""Container file download: a file, or a directory as a gzip tar, streamed to an administrator."""

from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Annotated, Final

import anyio
from fastapi import APIRouter, Depends, FastAPI, Query, Request
from fastapi.responses import Response, StreamingResponse
from starlette.types import Receive, Scope, Send

from app.auth.dependencies import require_administrator_or_not_found, require_user
from app.auth.principal import Principal
from app.auth.services import AuthRuntime
from app.db.engine import Database
from app.self_identity import source_of
from app.services.activity import ActivityRecorder
from app.services.assembly import build_access_services, build_host_clients
from app.services.container_files import (
    ContainerFileBusy,
    ContainerFileRefused,
    ContainerFileSlots,
    ContainerFilesService,
    DownloadBody,
    DownloadStream,
    build_container_files,
)
from app.services.engine_setup import EngineRuntime
from app.services.object_inspector import EngineObjectInspector, EnvironmentUnavailable
from app.web.container_routes import ContainerId
from app.web.identifiers import PathId
from app.web.object_pages import Failure, problem_page, route
from app.web.problems import unreachable_copy

PATH_MAX: Final = 4096
RETRY_SECONDS: Final = "5"
HEADING: Final = "Download from container"
BACK_LABEL: Final = "Back to the container"
_STATUS_OF_REFUSAL: Final = {
    "missing": 404,
    "invalid_path": 400,
    "malformed": 502,
}
_CONFLICT: Final = 409

router = APIRouter(
    prefix="/environments/{environment_id}/containers",
    tags=["containers"],
    dependencies=[Depends(require_user)],
)

Administrator = Annotated[Principal, Depends(require_administrator_or_not_found)]
FilePath = Annotated[str, Query(min_length=1, max_length=PATH_MAX)]


@asynccontextmanager
async def open_service(app: FastAPI) -> AsyncIterator[ContainerFilesService]:
    engine: EngineRuntime | None = getattr(app.state, "engine", None)
    if engine is None:
        raise RuntimeError("the Engine runtime has not been started")
    runtime: AuthRuntime = app.state.auth
    database: Database = app.state.database
    slots: ContainerFileSlots = app.state.container_file_slots
    async with database.session() as db:
        activity = ActivityRecorder(db, runtime.clock)
        inspector = EngineObjectInspector(
            build_host_clients(db, runtime, engine), poke=engine.refresher.poke
        )
        access = build_access_services(db, runtime, inspector, activity)
        yield build_container_files(access.authoriser, inspector, activity, slots, source_of(app))


async def _chunks(body: DownloadBody) -> AsyncGenerator[bytes, None]:
    async for chunk in body:
        yield chunk


class DownloadResponse(StreamingResponse):
    """A download that closes the stream and its session on every way out.

    A client that leaves before the first chunk is requested never starts the generator, so
    the stream is closed here as well; a stream closed before it ended records an unfinished row.
    """

    def __init__(self, stream: DownloadStream, stack: AsyncExitStack) -> None:
        self._stream = stream
        self._stack = stack
        self._content = _chunks(stream.body)
        super().__init__(self._content, media_type=stream.media_type, headers=stream.headers)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            with anyio.CancelScope(shield=True):
                await self._content.aclose()
                await self._stream.aclose()
                await self._stack.aclose()


def _failure_of(error: Exception) -> Failure:
    if isinstance(error, ContainerFileRefused):
        status = _STATUS_OF_REFUSAL.get(error.reason, _CONFLICT)
        return Failure(status, "The path cannot be downloaded", str(error))
    return Failure(503, *unreachable_copy(error))


@router.get("/{container_id}/files/download", name="container_file_download")
async def container_file_download(
    container_id: ContainerId,
    request: Request,
    actor: Administrator,
    environment_id: PathId,
    path: FilePath,
) -> Response:
    """Stream a regular file, or a directory as a gzip tar; administrators only."""
    back_href = route(
        request,
        "environment_container_detail",
        environment_id=environment_id,
        container_id=container_id,
    )
    stack = AsyncExitStack()
    try:
        service = await stack.enter_async_context(open_service(request.app))
        stream = await service.download(actor, environment_id, container_id, path)
    except ContainerFileBusy as busy:
        await stack.aclose()
        refused = problem_page(
            request,
            heading=HEADING,
            failure=Failure(429, "The download was not started", str(busy)),
            back_href=back_href,
            back_label=BACK_LABEL,
            region=None,
        )
        refused.headers["Retry-After"] = RETRY_SECONDS
        return refused
    except (ContainerFileRefused, EnvironmentUnavailable) as error:
        await stack.aclose()
        return problem_page(
            request,
            heading=HEADING,
            failure=_failure_of(error),
            back_href=back_href,
            back_label=BACK_LABEL,
            region=None,
        )
    except BaseException:
        await stack.aclose()
        raise
    return DownloadResponse(stream, stack)
