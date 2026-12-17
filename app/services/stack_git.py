"""Create a stack from a Git repository, pull its files, edit its source and detach it."""

from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from functools import partial
from typing import Final

from app.auth.errors import ResourceNotFound
from app.auth.principal import Principal
from app.crypto.vault import Vault
from app.db.engine import Session, retry_busy
from app.db.repositories.activity_event import DetailValue
from app.db.repositories.clocked import Clock
from app.db.repositories.environment import EnvironmentRepository
from app.db.repositories.environment_tls import EnvironmentTlsRepository
from app.db.repositories.registry_credential import SecretUnreadableError
from app.db.repositories.stack import StackRepository, StoredStack
from app.db.repositories.stack_file import StackFileError
from app.db.repositories.stack_git_source import (
    KEEP_TOKEN,
    GitSourceFields,
    KeepToken,
    RefKind,
    StackGitSourceRepository,
    StoredStackGitSource,
)
from app.git_remote.errors import GitFailure
from app.git_remote.spec import GitSourceSpec
from app.logging import get_logger
from app.services.activity import (
    ActivityRecorder,
    Arguments,
    UserActor,
    audited,
    current_audit,
    environment_argument,
)
from app.services.authorisation import Authoriser
from app.services.compose_setup import ComposeRuntime, build_target
from app.services.environment_pass import EnvironmentPass
from app.services.git_snapshot import GitSnapshots
from app.services.git_source import GitSourceForm, GitSourceUnavailable, Snapshot
from app.services.host_objects import audited_client, hold_all, in_transaction
from app.services.object_inspector import EngineObjectInspector
from app.services.object_locks import LockHolder, ObjectLockRegistry
from app.services.stack_candidates import validation_request
from app.services.stack_deploy import ChangedSinceReview, StackRejected, StackValidator
from app.services.stack_document import ComposeDocumentRejected, VariableInput
from app.services.stack_file_views import stored_file_error
from app.services.stack_gate import StackGate
from app.services.stack_inputs import StackInputs
from app.services.stack_projects import stack_key
from app.services.stack_runs import merged_with_snapshot, named_reasons
from app.services.stack_views import StackCreated, checked_name
from app.services.stacks import StackService

__all__ = ["PullOutcome", "StackGitService"]

logger = get_logger(__name__)

NOT_GIT_BACKED: Final = "The stack is not deployed from a repository."
CREDENTIAL_UNREADABLE: Final = "git_auth_failed"
GIT_TRIGGER: Final = "git"


@dataclass(frozen=True, slots=True)
class PullOutcome:
    """The result of a pull; `changed` is false when the stored files already matched."""

    changed: bool
    commit: str


def _stack_name_of(arguments: Arguments) -> str | None:
    name = arguments.get("name")
    return name if isinstance(name, str) else None


def _spec(
    url: str, ref_kind: RefKind, ref: str, username: str | None, token: str | None
) -> GitSourceSpec:
    return GitSourceSpec(
        url,
        ref_kind,
        ref,
        username if token is not None else None,
        token,
    )


@contextmanager
def _reasons() -> Iterator[None]:
    """Put the failure reason of a stack error or a Git failure on the open audit scope."""
    with named_reasons():
        try:
            yield
        except GitFailure as failure:
            current_audit().reason = failure.code
            raise GitSourceUnavailable(failure.code) from None


def _as_rejection(error: ComposeDocumentRejected) -> StackRejected:
    return StackRejected(error.fields, error.reason)


class StackGitService:
    """The audited operations on a stack's Git source; fetches run outside any audit scope."""

    def __init__(
        self,
        *,
        db: Session,
        actions: StackService,
        authoriser: Authoriser,
        inspector: EngineObjectInspector,
        gate: StackGate,
        inputs: StackInputs,
        stacks: StackRepository,
        environments: EnvironmentRepository,
        validator: StackValidator,
        tls: EnvironmentTlsRepository,
        locks: ObjectLockRegistry,
        runtime: ComposeRuntime,
        activity: ActivityRecorder,
        clock: Clock,
        vault: Vault,
        snapshots: GitSnapshots,
    ) -> None:
        self._db = db
        self._actions = actions
        self._authoriser = authoriser
        self._hosts = inspector.hosts
        self._gate = gate
        self._inputs = inputs
        self._stacks = stacks
        self._environments = environments
        self._validator = validator
        self._tls = tls
        self._locks = locks
        self._runtime = runtime
        self._activity = activity
        self._sources = StackGitSourceRepository(db, vault, clock)
        self._snapshots = snapshots

    @audited(
        action="stack_created",
        target_type="stack",
        target_id=_stack_name_of,
        environment_id=environment_argument,
    )
    async def create_from_git(
        self,
        actor: Principal,
        environment_id: int,
        *,
        name: str,
        form: GitSourceForm,
        variables: Sequence[VariableInput] | None = None,
    ) -> StackCreated:
        """Read the repository, then store the stack and its source in one transaction; no deploy.

        The fetch runs before any transaction. A failed fetch leaves a failure row whose reason is
        the `git_*` code; the other refusals are those of a pasted file.
        """
        audit = current_audit()
        with _reasons():
            checked = checked_name(name)
            audit.target_id = checked
            audit.detail.update(
                source=GIT_TRIGGER,
                repository=form.repository_url,
                ref_kind=form.ref_kind,
                ref=form.ref,
                compose_path=form.compose_path,
            )
            await self._authoriser.require_create(actor, environment_id)
            spec = _spec(form.repository_url, form.ref_kind, form.ref, form.username, form.token)
            try:
                snapshot = await self._snapshots.take(
                    spec, user_id=actor.user_id, compose_path=form.compose_path
                )
            except ComposeDocumentRejected as rejected:
                raise _as_rejection(rejected) from None
            audit.detail["commit"] = snapshot.commit
            remove = self._db.before_commit(
                partial(self._insert_source, actor, environment_id, checked, form, snapshot),
                once=True,
            )
            try:
                return await self._actions.create_in_scope(
                    actor,
                    environment_id,
                    name=checked,
                    compose_text=snapshot.compose_text,
                    variables=variables,
                    files=snapshot.files,
                )
            finally:
                remove()

    async def _insert_source(
        self,
        actor: Principal,
        environment_id: int,
        name: str,
        form: GitSourceForm,
        snapshot: Snapshot,
    ) -> None:
        row = await self._stacks.get(environment_id, name)
        if row is None:
            raise RuntimeError("the stack row is written before its source")
        fields = GitSourceFields(
            repository_url=form.repository_url,
            ref_kind=form.ref_kind,
            ref=form.ref,
            compose_path=form.compose_path,
            username=form.username,
        )
        await self._sources.insert(row.id, fields, token=form.token)
        await self._sources.record_setter(row.id, actor.user_id)
        await self._sources.record_store(row.id, commit=snapshot.commit)
        await self._sources.record_check(row.id, remote_commit=snapshot.commit, code=None)

    @audited(
        action="stack_updated",
        target_type="stack",
        target_id=_stack_name_of,
        environment_id=environment_argument,
    )
    async def pull_from_git(
        self, actor: Principal, environment_id: int, name: str, *, expected_commit: str
    ) -> PullOutcome:
        """Fetch the source and store its file and plain files; no deploy.

        `expected_commit` is the stored commit when the page was shown; ChangedSinceReview when it
        no longer is. A failed fetch is recorded on the source and leaves a failure row whose
        reason is the `git_*` code. A pinned source is fetched like any other. No row when the
        stored files and commit already match.
        """
        audit = current_audit()
        with _reasons():
            environment_id, row = await self._gate.reach_stack(actor, environment_id, name, "write")
            audit.target_id = row.name
            audit.detail["stack_id"] = row.id
            source = await self._required_source(row)
            audit.detail.update(trigger=GIT_TRIGGER, ref_kind=source.ref_kind, ref=source.ref)
            snapshot = await self._fetch(actor, row, source)
            return await self._store_pulled(
                actor, environment_id, row, snapshot, expected_commit, source.updated_at
            )

    async def _fetch(
        self, actor: Principal, row: StoredStack, source: StoredStackGitSource
    ) -> Snapshot:
        try:
            token = self._sources.open_credential(source)
        except SecretUnreadableError:
            await self._sources.record_check(row.id, remote_commit=None, code=CREDENTIAL_UNREADABLE)
            raise GitFailure(CREDENTIAL_UNREADABLE) from None
        spec = _spec(source.repository_url, source.ref_kind, source.ref, source.username, token)
        try:
            snapshot = await self._snapshots.take(
                spec, user_id=actor.user_id, compose_path=source.compose_path
            )
        except GitFailure as failure:
            await self._sources.record_check(row.id, remote_commit=None, code=failure.code)
            raise
        except ComposeDocumentRejected as rejected:
            await self._sources.record_check(row.id, remote_commit=None, code=rejected.reason)
            raise _as_rejection(rejected) from None
        await self._sources.record_check(row.id, remote_commit=snapshot.commit, code=None)
        return snapshot

    async def _store_pulled(
        self,
        actor: Principal,
        environment_id: EnvironmentPass,
        row: StoredStack,
        snapshot: Snapshot,
        expected_commit: str,
        source_updated_at: str,
    ) -> PullOutcome:
        audit = current_audit()
        environment = await self._hosts.environment(environment_id)
        cli = await self._inputs.ready()
        client = await audited_client(self._hosts, environment_id)
        target = await build_target(environment, self._tls)
        holder = LockHolder(UserActor.of(actor), actor.username, "update")
        async with hold_all(self._locks, [stack_key(environment_id, row.name)], holder):
            row = await self._reread(environment_id, row.name)
            source = await self._required_source(row)
            await self._actions.require_writable_project(actor, row, client)
            audit.detail["commit_after"] = snapshot.commit
            if source.stored_commit is not None:
                audit.detail["commit_before"] = source.stored_commit
            if (source.stored_commit or "") != expected_commit:
                raise ChangedSinceReview
            if source.updated_at != source_updated_at:
                raise ChangedSinceReview
            held = {
                item.name: item.content or ""
                for item in await self._stacks.files.files(row.id)
                if not item.is_secret
            }
            incoming = {item.name: item.content for item in snapshot.files}
            written = sorted(n for n, c in incoming.items() if held.get(n) != c)
            removed = sorted(held.keys() - incoming.keys())
            file_changed = snapshot.compose_text != row.compose_file
            if not (file_changed or written or removed) and (
                source.stored_commit == snapshot.commit
            ):
                audit.unchanged()
                return PullOutcome(False, snapshot.commit)
            companions = merged_with_snapshot(await self._inputs.stored_files(row), snapshot)
            values = await self._inputs.variable_set(row, None)
            async with self._inputs.scratch(
                row.name,
                snapshot.compose_text,
                kind=row.kind,
                files=companions,
                builds=await self._inputs.build_check(row, actor),
            ) as project:
                validated = await self._validator.validate(
                    actor,
                    validation_request(
                        environment_id=environment_id,
                        environment=environment,
                        client=client,
                        cli=cli,
                        target=target,
                        project=project,
                        text=snapshot.compose_text,
                        values=values,
                        files=companions,
                        builds=await self._inputs.build_inputs(row),
                    ),
                )
            audit.detail.update(
                compose_digest=validated.compose_digest,
                file_changed=file_changed,
                files_written=len(written),
                files_removed=len(removed),
                compose_version=self._runtime.version_text or "",
            )
            await retry_busy(
                partial(
                    in_transaction,
                    self._db,
                    partial(
                        self._write_pulled,
                        environment_id,
                        row,
                        snapshot,
                        validated.compose_digest,
                        written,
                        removed,
                    ),
                )
            )
        return PullOutcome(True, snapshot.commit)

    async def _write_pulled(
        self,
        environment_id: int,
        row: StoredStack,
        snapshot: Snapshot,
        compose_digest: str,
        written: Sequence[str],
        removed: Sequence[str],
    ) -> None:
        if snapshot.compose_text != row.compose_file:
            await self._stacks.update_file(
                row.id, compose_file=snapshot.compose_text, compose_file_digest=compose_digest
            )
        for file_name in removed:
            await self._stacks.files.delete_file(row.id, file_name)
        contents = {item.name: item.content for item in snapshot.files}
        for file_name in written:
            try:
                await self._stacks.files.put_file(
                    row.id, file_name, content=contents[file_name], secret=False
                )
            except StackFileError as error:
                raise stored_file_error(error) from None
        await self._sources.record_store(row.id, commit=snapshot.commit)
        await self._environments.record_compose_version(
            environment_id, self._runtime.version_text or ""
        )

    @audited(
        action="stack_git_source_updated",
        target_type="stack",
        target_id=_stack_name_of,
        environment_id=environment_argument,
    )
    async def update_source(
        self,
        actor: Principal,
        environment_id: int,
        name: str,
        *,
        form: GitSourceForm,
        expected_updated_at: str,
    ) -> None:
        """Change where the stack's files come from; nothing is fetched and no file changes.

        A changed repository address drops the stored token unless the form carries a new one.
        An administrator who saves an unchanged source that another user set becomes its setter.
        ChangedSinceReview when the source changed since `expected_updated_at`.
        """
        audit = current_audit()
        with named_reasons():
            row = await self._gate.require_stack(actor, environment_id, name, "write")
            audit.target_id = row.name
            audit.detail["stack_id"] = row.id
            holder = LockHolder(UserActor.of(actor), actor.username, "update")
            async with hold_all(self._locks, [stack_key(environment_id, row.name)], holder):
                row = await self._reread(environment_id, row.name)
                source = await self._required_source(row)
                if source.updated_at != expected_updated_at:
                    raise ChangedSinceReview
                token, username, details = _credential_change(source, form)
                changed = [
                    label
                    for label, before, after in (
                        ("repository", source.repository_url, form.repository_url),
                        ("ref_kind", source.ref_kind, form.ref_kind),
                        ("ref", source.ref, form.ref),
                        ("compose_path", source.compose_path, form.compose_path),
                    )
                    if before != after
                ]
                audit.detail.update(
                    changed=",".join(changed),
                    repository=form.repository_url,
                    ref_kind=form.ref_kind,
                    ref=form.ref,
                    compose_path=form.compose_path,
                    **details,
                )
                if (source.ref_kind, source.ref) != (form.ref_kind, form.ref):
                    audit.detail.update(ref_kind_before=source.ref_kind, ref_before=source.ref)
                if not changed and not (
                    details["credential_changed"] or details["credential_cleared"]
                ):
                    if not actor.is_administrator or source.set_by_user_id == actor.user_id:
                        audit.unchanged()
                        return
                    audit.detail["source_confirmed"] = True
                    await retry_busy(
                        partial(
                            in_transaction,
                            self._db,
                            partial(self._confirm_source, row.id, actor.user_id),
                        )
                    )
                    return
                fields = GitSourceFields(
                    repository_url=form.repository_url,
                    ref_kind=form.ref_kind,
                    ref=form.ref,
                    compose_path=form.compose_path,
                    username=username,
                )
                await retry_busy(
                    partial(
                        in_transaction,
                        self._db,
                        partial(
                            self._write_source,
                            actor.user_id,
                            row.id,
                            fields,
                            token,
                            expected_updated_at,
                        ),
                    )
                )

    async def _confirm_source(self, stack_id: int, user_id: int) -> None:
        if not await self._sources.record_setter(stack_id, user_id):
            raise ChangedSinceReview

    async def _write_source(
        self,
        user_id: int,
        stack_id: int,
        fields: GitSourceFields,
        token: str | KeepToken | None,
        expected_updated_at: str,
    ) -> None:
        updated = await self._sources.update(
            stack_id, fields, token=token, expected_updated_at=expected_updated_at
        )
        if not updated:
            raise ChangedSinceReview
        await self._sources.record_setter(stack_id, user_id)

    @audited(
        action="stack_git_source_removed",
        target_type="stack",
        target_id=_stack_name_of,
        environment_id=environment_argument,
    )
    async def detach(
        self,
        actor: Principal,
        environment_id: int,
        name: str,
        *,
        expected_updated_at: str,
    ) -> None:
        """Delete the stack's source; its file and plain files stay and become editable."""
        audit = current_audit()
        with named_reasons():
            row = await self._gate.require_stack(actor, environment_id, name, "write")
            audit.target_id = row.name
            audit.detail["stack_id"] = row.id
            holder = LockHolder(UserActor.of(actor), actor.username, "update")
            async with hold_all(self._locks, [stack_key(environment_id, row.name)], holder):
                row = await self._reread(environment_id, row.name)
                source = await self._required_source(row)
                if source.updated_at != expected_updated_at:
                    raise ChangedSinceReview
                audit.detail.update(
                    repository=source.repository_url, stored_commit=source.stored_commit
                )
                await retry_busy(
                    partial(in_transaction, self._db, partial(self._delete_source, row.id))
                )

    async def _delete_source(self, stack_id: int) -> None:
        if not await self._sources.delete(stack_id):
            raise ChangedSinceReview

    async def _reread(self, environment_id: int, name: str) -> StoredStack:
        row = await self._stacks.get(environment_id, name)
        if row is None:
            raise ResourceNotFound("not found")
        return row

    async def _required_source(self, row: StoredStack) -> StoredStackGitSource:
        source = await self._sources.get(row.id)
        if source is None:
            raise StackRejected({"stack": NOT_GIT_BACKED}, "not_git_backed")
        return source


def _credential_change(
    source: StoredStackGitSource, form: GitSourceForm
) -> tuple[str | KeepToken | None, str | None, Mapping[str, DetailValue]]:
    """Return the token argument, the username to store and the credential detail keys."""
    address_changed = source.repository_url != form.repository_url
    if form.token is not None:
        return form.token, form.username, {"credential_changed": True, "credential_cleared": False}
    if address_changed:
        return (
            None,
            None,
            {"credential_changed": False, "credential_cleared": source.has_token},
        )
    username = form.username if source.has_token else None
    return (
        KEEP_TOKEN,
        username,
        {
            "credential_changed": source.has_token and username != source.username,
            "credential_cleared": False,
        },
    )
