"""The background job that deletes environments with a long activity history."""

from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import Final

from app.auth.principal import Principal
from app.logging import request_id_var
from app.services.activity import completed
from app.services.environments import BatchDeleteResult, EnvironmentService
from app.services.image_jobs import ImageJobRegistry, JobProgress, JobResult

DELETION_JOB: Final = "environment_delete"
RESULT_FLAG: Final = "result"
INCOMPLETE_FLAG: Final = "incomplete"


@dataclass(frozen=True, slots=True)
class DeletionHost:
    """Where deletions run, and how a job opens the environment service on its own session."""

    jobs: ImageJobRegistry
    environments: Callable[[], AbstractAsyncContextManager[EnvironmentService]]


def start_environment_deletion(
    host: DeletionHost,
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
    ids = tuple(environment_ids)
    names = dict(expected_names)
    request_id = request_id_var.get()

    async def run(progress: JobProgress) -> JobResult:
        request_id_var.set(request_id)
        done = 0
        async with host.environments() as environments:
            total = await environments.history_to_detach(principal, ids)
            progress.on_items(done, total)

            def detached(count: int) -> None:
                nonlocal done
                done += count
                progress.on_items(done, max(total, done))

            result = await completed(
                environments.delete_many(principal, ids, expected_names=names, on_detached=detached)
            )
        flags = {RESULT_FLAG: keep(result)}
        if result.deleted < len(result.items):
            flags[INCOMPLETE_FLAG] = "true"
        return JobResult(f"{result.deleted} of {len(result.items)} deleted.", flags=flags)

    label = names.get(ids[0], "") if len(ids) == 1 else f"{len(ids)} environments"
    return host.jobs.start(DELETION_JOB, principal, ids[0], label, run)
