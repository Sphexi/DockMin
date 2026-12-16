"""The background job that deletes environments with a long activity history."""

from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from typing import Final

from fastapi import FastAPI

from app.auth.principal import Principal
from app.auth.services import AuthRuntime
from app.logging import request_id_var
from app.services.activity import ActivityRecorder, completed
from app.services.assembly import (
    EnvironmentServices,
    build_access_services,
    build_environment_services,
    build_host_clients,
    connections_changed_of,
)
from app.services.engine_setup import EngineRuntime
from app.services.environments import BatchDeleteResult
from app.services.image_jobs import JobProgress, JobResult
from app.services.object_inspector import EngineObjectInspector

DELETION_JOB: Final = "environment_delete"
RESULT_FLAG: Final = "result"
INCOMPLETE_FLAG: Final = "incomplete"


@asynccontextmanager
async def _open_services(app: FastAPI, engine: EngineRuntime) -> AsyncIterator[EnvironmentServices]:
    runtime: AuthRuntime = app.state.auth
    async with app.state.database.session() as db:
        activity = ActivityRecorder(db, runtime.clock)
        inspector = EngineObjectInspector(
            build_host_clients(db, runtime, engine), poke=engine.refresher.poke
        )
        access = build_access_services(db, runtime, inspector, activity)
        yield build_environment_services(
            db, runtime, engine, access.authoriser, activity, connections_changed_of(app)
        )


def start_environment_deletion(
    app: FastAPI,
    principal: Principal,
    environment_ids: Sequence[int],
    expected_names: Mapping[int, str],
    *,
    keep: Callable[[BatchDeleteResult], str],
) -> str:
    """Start deleting the environments and return the job id; TooManyJobs at the limits.

    `keep` stores the result and returns the token the job reports it under. A deletion under way
    when the job is cancelled reaches its own end first, which is soon once the process closes.
    """
    engine: EngineRuntime | None = getattr(app.state, "engine", None)
    if engine is None:
        raise RuntimeError("the Engine runtime has not been started")
    ids = tuple(environment_ids)
    names = dict(expected_names)
    request_id = request_id_var.get()

    async def run(progress: JobProgress) -> JobResult:
        request_id_var.set(request_id)
        done = 0
        async with _open_services(app, engine) as services:
            total = await services.environments.history_to_detach(principal, ids)
            progress.on_items(done, total)

            def detached(count: int) -> None:
                nonlocal done
                done += count
                progress.on_items(done, max(total, done))

            result = await completed(
                services.environments.delete_many(
                    principal, ids, expected_names=names, on_detached=detached
                )
            )
        flags = {RESULT_FLAG: keep(result)}
        if result.deleted < len(result.items):
            flags[INCOMPLETE_FLAG] = "true"
        return JobResult(f"{result.deleted} of {len(result.items)} deleted.", flags=flags)

    label = names.get(ids[0], "") if len(ids) == 1 else f"{len(ids)} environments"
    return engine.image_jobs.start(DELETION_JOB, principal, ids[0], label, run)
