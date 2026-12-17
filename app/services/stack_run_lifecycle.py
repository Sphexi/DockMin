"""The life of a stack run: shielding, lock release, recording and late settlement."""

import asyncio
import contextvars
from collections.abc import AsyncIterator, Callable, Coroutine, Sequence
from contextlib import AbstractAsyncContextManager, AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from functools import partial
from typing import Any, Final, Protocol

import anyio

from app.auth.principal import Principal
from app.compose_cli.process import uninterrupted
from app.crypto.vault import Vault
from app.db.engine import Database, Session, retry_busy
from app.db.repositories.activity_event import DetailValue
from app.db.repositories.clocked import Clock
from app.db.repositories.environment import EnvironmentRepository
from app.db.repositories.resource_control import ResourceControlRepository
from app.db.repositories.stack import (
    StackOperation,
    StackOutcome,
    StackRepository,
    StackStatus,
    StoredStack,
)
from app.logging import get_logger
from app.registry_client.references import ImageReference
from app.services.acting import Acting, actor_of
from app.services.activity import ActivityRecorder, Actor, AuditState, current_audit
from app.services.compose_setup import ComposeRuntime
from app.services.container_actions import retrieve_exception
from app.services.host_objects import in_transaction, settled
from app.services.image_bindings import ImageBindingService
from app.services.object_inspector import EnvironmentUnavailable
from app.services.pull_credentials import PullCredentials
from app.services.resource_controls import ResourceControlService
from app.services.stack_common import RECORDING_ERRORS
from app.services.stack_deploy import JobResult, StackError, StackOperationFailed

__all__ = [
    "Detail",
    "Pull",
    "RunPlan",
    "RunState",
    "StackJob",
    "StackRepos",
    "StackRunLifecycle",
]

logger = get_logger(__name__)

SETTLE_MARGIN_SECONDS: Final = 30.0

INTERRUPTED: Final = "The operation was interrupted before it finished."

NOT_RECORDED: Final = "The operation ran, but dockmin could not record the result."

type Detail = dict[str, DetailValue]

type Pull = tuple[ImageReference, PullCredentials, str | None]


class RunPlan(Protocol):
    """What the lifecycle reads of a plan; `record` is the operation the stack's row stores."""

    @property
    def operation(self) -> str: ...

    @property
    def record(self) -> StackOperation: ...

    @property
    def action(self) -> str: ...

    @property
    def actor(self) -> Acting: ...

    @property
    def environment_id(self) -> int: ...

    @property
    def stack(self) -> StoredStack: ...

    @property
    def timeout(self) -> float: ...


@dataclass(slots=True)
class RunState:
    """How far a run got."""

    abandoned: bool = False
    mutated: bool = False
    finished: bool = False
    observed: bool = False

    def begin(self) -> None:
        """Note that a command or request is about to change the host."""
        self.mutated = True


@dataclass(frozen=True, slots=True)
class StackRepos:
    """The repositories and services a result is recorded with, all on one session."""

    db: Session
    stacks: StackRepository
    environments: EnvironmentRepository
    controls: ResourceControlService
    control_repo: ResourceControlRepository
    bindings: ImageBindingService | None


@dataclass(frozen=True, slots=True)
class StackJob[P: RunPlan, R: RunState, O]:
    """One run and the hooks that carry it out, describe it and record it.

    `note` takes whether the run failed. `failure` returns the error to raise to the caller, the
    one given or one for it, and the outcome to store. `settled_error` returns the error that names
    the reason of an abandoned run. `partial_result` describes what a run that cannot be recorded
    did.
    """

    plan: P
    run: R
    sequence: Callable[[P, R], Coroutine[Any, Any, None]]
    finalise: Callable[[StackRepos, P, R, Detail], Coroutine[Any, Any, None]]
    note: Callable[[P, R, Detail, bool], None]
    failure: Callable[[P, R, Exception], tuple[Exception, StackOutcome]]
    settled_error: Callable[[BaseException], BaseException]
    pulls: Callable[[R], Sequence[Pull]]
    outcome: Callable[[P, R], O]
    partial_result: Callable[[P, R, str], JobResult | None]


def _binding_actor(plan: RunPlan) -> Actor | Principal:
    return plan.actor if isinstance(plan.actor, Principal) else actor_of(plan.actor)


async def _record_pulls(
    bindings: ImageBindingService, plan: RunPlan, pulls: Sequence[Pull]
) -> list[str]:
    return [
        await bindings.record_pull(
            _binding_actor(plan), plan.environment_id, reference, credentials, digest
        )
        for reference, credentials, digest in pulls
    ]


def _reason_of(error: BaseException | None) -> tuple[str, str | None]:
    if error is None:
        return "interrupted", INTERRUPTED
    if isinstance(error, StackError):
        return error.reason, str(error)
    if isinstance(error, EnvironmentUnavailable):
        return error.kind, str(error)
    return type(error).__name__, None


class StackRunLifecycle:
    """Runs a stack operation to its end and records how it ended, under the caller's locks."""

    def __init__(
        self,
        *,
        database: Database,
        clock: Clock,
        vault: Vault,
        runtime: ComposeRuntime,
        repos: StackRepos,
        bindings_factory: Callable[[Session, ActivityRecorder], ImageBindingService] | None,
        log_prefix: str,
        timed_out: str,
    ) -> None:
        self._database = database
        self._clock = clock
        self._vault = vault
        self._runtime = runtime
        self._request_repos = repos
        self._bindings_factory = bindings_factory
        self._log_prefix = log_prefix
        self._timed_out = timed_out
        self._background: set[asyncio.Future[None]] = set()

    async def execute[P: RunPlan, R: RunState, O](
        self, job: StackJob[P, R, O], held: AsyncExitStack
    ) -> O:
        """Run the host-changing sequence to its end even if the request is cancelled.

        The locks pass to this call: they are released once the sequence has ended and the
        request has finished with its result, whichever is later.
        """
        audit = current_audit()
        locks = held.pop_all()
        task: asyncio.Future[None] = asyncio.ensure_future(job.sequence(job.plan, job.run))
        task.add_done_callback(retrieve_exception)
        try:
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError:
                job.run.abandoned = True
                await self._interrupted(job, task)
                raise
            except Exception as error:
                failure, outcome = job.failure(job.plan, job.run, error)
                job.note(job.plan, job.run, audit.detail, True)
                await self._record_failure_state(job, outcome)
                await self._bind_pulled(job)
                if failure is error:
                    raise
                raise failure from None
            return await self._commit(job)
        finally:
            await self._release(task, locks)

    async def record_bindings(
        self, repos: StackRepos, plan: RunPlan, pulls: Sequence[Pull], detail: Detail
    ) -> None:
        """Bind the images a run pulled or sent, inside the transaction that records the run."""
        if not pulls:
            return
        outcomes = (
            [] if repos.bindings is None else await _record_pulls(repos.bindings, plan, pulls)
        )
        detail["binding"] = ",".join(outcomes) if outcomes else "not_recorded"

    async def _release(self, task: asyncio.Future[None], locks: AsyncExitStack) -> None:
        if task.done():
            await uninterrupted(locks.aclose())
        else:
            task.add_done_callback(partial(self._release_late, locks))

    def _release_late(self, locks: AsyncExitStack, _task: asyncio.Future[None]) -> None:
        self._spawn(locks.aclose())

    def _spawn(self, work: Coroutine[Any, Any, None]) -> None:
        future = asyncio.ensure_future(work)
        self._background.add(future)
        future.add_done_callback(self._background.discard)

    async def _apart[T](self, work: Callable[[], Coroutine[Any, Any, T]]) -> T:
        """Run work with no audit scope open, so it can open one on a session of its own."""
        task = asyncio.get_running_loop().create_task(work(), context=contextvars.Context())
        task.add_done_callback(retrieve_exception)
        return await asyncio.shield(task)

    def _scope(
        self, recorder: ActivityRecorder, plan: RunPlan
    ) -> AbstractAsyncContextManager[AuditState]:
        return recorder.audit(
            actor_of(plan.actor),
            action=plan.action,
            target_type="stack",
            target_id=plan.stack.name,
            environment_id=plan.environment_id,
        )

    @asynccontextmanager
    async def _own_session(self) -> AsyncIterator[tuple[ActivityRecorder, StackRepos]]:
        async with self._database.session() as db:
            recorder = ActivityRecorder(db, self._clock)
            control_repo = ResourceControlRepository(db, self._clock)
            factory = self._bindings_factory
            yield (
                recorder,
                StackRepos(
                    db=db,
                    stacks=StackRepository(db, self._vault, self._clock),
                    environments=EnvironmentRepository(db, self._clock),
                    controls=ResourceControlService(
                        db=db, controls=control_repo, activity=recorder
                    ),
                    control_repo=control_repo,
                    bindings=None if factory is None else factory(db, recorder),
                ),
            )

    def _log_error(
        self, event: str, plan: RunPlan, error: Exception, *, trace: bool = False
    ) -> None:
        logger.error(
            f"{self._log_prefix}_{event}",
            extra={"environment_id": plan.environment_id, "error": type(error).__name__},
            exc_info=error if trace else None,
        )

    async def _commit[P: RunPlan, R: RunState, O](self, job: StackJob[P, R, O]) -> O:
        audit = current_audit()
        job.note(job.plan, job.run, audit.detail, False)
        try:
            await self._finalise(job, self._request_repos, audit.detail)
        except asyncio.CancelledError:
            if audit.committed:
                await self._after_success(job.plan)
            else:
                await self._write_settled(job, {**audit.detail, "interrupted": True}, None)
            raise
        except RECORDING_ERRORS as error:
            self._log_error("finalise_retrying", job.plan, error)
            await self._finalise_fresh(job, audit.detail)
        await self._after_success(job.plan)
        return job.outcome(job.plan, job.run)

    async def _finalise[P: RunPlan, R: RunState, O](
        self, job: StackJob[P, R, O], repos: StackRepos, detail: Detail
    ) -> None:
        await retry_busy(
            partial(
                in_transaction,
                repos.db,
                partial(job.finalise, repos, job.plan, job.run, detail),
            )
        )

    async def _finalise_fresh[P: RunPlan, R: RunState, O](
        self, job: StackJob[P, R, O], detail: Detail
    ) -> None:
        try:
            await self._apart(partial(self._finalise_apart, job, detail))
        except RECORDING_ERRORS as error:
            self._log_error("finalise_failed", job.plan, error)
            raise StackOperationFailed(
                "outcome_unknown",
                NOT_RECORDED,
                result=job.partial_result(job.plan, job.run, NOT_RECORDED),
            ) from None

    async def _finalise_apart[P: RunPlan, R: RunState, O](
        self, job: StackJob[P, R, O], detail: Detail
    ) -> None:
        async with (
            self._own_session() as (recorder, repos),
            self._scope(recorder, job.plan) as state,
        ):
            state.unchanged()
            await self._finalise(job, repos, detail)

    async def _after_success(self, plan: RunPlan) -> None:
        if plan.operation == "remove":
            await asyncio.shield(self._runtime.files.discard(plan.stack.project_directory))

    async def _bind_pulled[P: RunPlan, R: RunState, O](self, job: StackJob[P, R, O]) -> None:
        """Bind the images a run pulled or sent before it failed; best effort."""
        pulls = job.pulls(job.run)
        if not pulls or self._bindings_factory is None:
            return
        try:
            await self._apart(partial(self._bind_apart, job.plan, pulls))
        except Exception as error:
            self._log_error("binding_failed", job.plan, error, trace=True)

    async def _bind_apart(self, plan: RunPlan, pulls: Sequence[Pull]) -> None:
        async with self._own_session() as (recorder, repos):
            if repos.bindings is None:
                return
            async with self._scope(recorder, plan) as state:
                state.unchanged()
                await retry_busy(
                    partial(
                        in_transaction,
                        repos.db,
                        partial(_record_pulls, repos.bindings, plan, pulls),
                    )
                )

    async def _record_failure_state[P: RunPlan, R: RunState, O](
        self, job: StackJob[P, R, O], outcome: StackOutcome
    ) -> None:
        if not job.run.mutated:
            return
        status: StackStatus = "partial" if outcome == "interrupted" else "error"
        with anyio.CancelScope(shield=True):
            try:
                async with self._own_session() as (_, repos):
                    await retry_busy(
                        partial(
                            in_transaction,
                            repos.db,
                            partial(
                                repos.stacks.record_operation,
                                job.plan.stack.id,
                                operation=job.plan.record,
                                outcome=outcome,
                                status=status,
                            ),
                        )
                    )
            except Exception as error:
                self._log_error("state_write_failed", job.plan, error, trace=True)

    async def _interrupted[P: RunPlan, R: RunState, O](
        self, job: StackJob[P, R, O], task: asyncio.Future[None]
    ) -> None:
        detail: Detail = {**current_audit().detail, "interrupted": True}
        with anyio.CancelScope(shield=True):
            finished, error = await settled(task, job.plan.timeout + SETTLE_MARGIN_SECONDS)
            if finished and (error is None or isinstance(error, asyncio.CancelledError)):
                if job.run.mutated:
                    await self._write_settled(job, detail, None)
                return
            if finished:
                await self._write_settled(job, detail, error)
                return
            await self._write_settled(job, detail, None, unknown=True)
            task.add_done_callback(partial(self._settle_late, job, detail))

    def _settle_late[P: RunPlan, R: RunState, O](
        self, job: StackJob[P, R, O], detail: Detail, task: asyncio.Future[None]
    ) -> None:
        if not task.cancelled():
            late: Detail = {**detail, "settled_late": True}
            self._spawn(self._write_settled(job, late, task.exception()))

    async def _write_settled[P: RunPlan, R: RunState, O](
        self,
        job: StackJob[P, R, O],
        detail: Detail,
        error: BaseException | None,
        *,
        unknown: bool = False,
    ) -> None:
        """Record how an operation that its request abandoned ended, on a session of its own."""
        plan, run = job.plan, job.run
        try:
            if error is None and run.finished and not unknown:
                await self._apart(partial(self._settle_success, job, detail))
                await self._after_success(plan)
                return
            if unknown:
                reason: str = "outcome_unknown"
                message: str | None = self._timed_out
            else:
                reason, message = _reason_of(None if error is None else job.settled_error(error))
            noted = dict(detail)
            job.note(plan, run, noted, True)
            async with self._database.session() as db:
                await ActivityRecorder(db, self._clock).record_failure(
                    actor_of(plan.actor),
                    action=plan.action,
                    target_type="stack",
                    target_id=plan.stack.name,
                    environment_id=plan.environment_id,
                    reason=reason,
                    detail=noted,
                    message=message,
                )
        except Exception as failure:
            logger.error(
                "activity_event_write_failed",
                extra={
                    "action": plan.action,
                    "actor_user_id": plan.actor.user_id
                    if isinstance(plan.actor, Principal)
                    else None,
                    "target_type": "stack",
                    "environment_id": plan.environment_id,
                    "error": type(failure).__name__,
                },
                exc_info=failure,
            )
            return
        if reason == "outcome_unknown":
            outcome: StackOutcome = "outcome_unknown"
        else:
            outcome = "interrupted" if error is None else "failure"
        await self._record_failure_state(job, outcome)
        await self._bind_pulled(job)

    async def _settle_success[P: RunPlan, R: RunState, O](
        self, job: StackJob[P, R, O], detail: Detail
    ) -> None:
        async with (
            self._own_session() as (recorder, repos),
            self._scope(recorder, job.plan) as state,
        ):
            state.detail.update(detail)
            job.note(job.plan, job.run, state.detail, False)
            await self._finalise(job, repos, state.detail)
