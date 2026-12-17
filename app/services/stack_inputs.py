"""What Compose needs to run a stack: the CLI, its variables, companion files and builds."""

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager

from app.compose_cli.cli import ComposeCli, ComposeProject
from app.compose_cli.errors import ComposeUnavailable, ComposeVersionUnsupported
from app.db.repositories.registry_credential import SecretUnreadableError
from app.db.repositories.stack import StackKind, StackRepository, StoredStack, VariableWrite
from app.services.acting import Acting, is_administrator
from app.services.compose_setup import ComposeRuntime, ComposeStatus
from app.services.stack_build_plan import BuildInputs, StoredContexts
from app.services.stack_builds import BuildAdmission
from app.services.stack_deploy import ComposeNotReady, StackRejected
from app.services.stack_document import (
    VARIABLE_NAME,
    CompanionFile,
    ComposeDocumentRejected,
    ServiceBuildCheck,
    VariableInput,
    check_variables,
    is_reserved_variable,
)
from app.services.stack_views import VariableSet


class StackInputs:
    """Assembles a stack's inputs, opening its secrets; a caller checks access to it first."""

    def __init__(self, *, stacks: StackRepository, runtime: ComposeRuntime) -> None:
        self._stacks = stacks
        self._runtime = runtime

    async def ready(self) -> ComposeCli:
        """Return the Compose CLI; ComposeNotReady when Compose is missing or below the floor."""
        try:
            return await self._runtime.ready()
        except ComposeUnavailable as error:
            raise ComposeNotReady(message=str(error)) from None
        except ComposeVersionUnsupported as error:
            raise ComposeNotReady(
                installed=error.installed, required=error.required, message=str(error)
            ) from None

    def compose_status(self) -> ComposeStatus:
        """Describe Compose from what is already known; it never starts a process."""
        return self._runtime.status()

    def server_paths(self) -> tuple[str, ...]:
        """Return the directories on this server that a stack must not name as a host path.

        The data directory, with the stack files and the Compose scratch homes beneath it.
        """
        files = self._runtime.files.base
        work = self._runtime.work_base
        return tuple(dict.fromkeys(path.as_posix() for path in (work.parent, work, files)))

    async def variable_set(
        self, stack: StoredStack | None, inputs: Sequence[VariableInput] | None
    ) -> VariableSet:
        """Combine the stored variables with a submission.

        With no submission the stored set is used as is. A submitted secret with no value keeps
        the stored one. StackRejected keyed by variable row when a name or value is refused, and
        keyed `variables` when a stored name is reserved or malformed.
        """
        stored_plain: dict[str, str] = {}
        stored_secret: dict[str, str] = {}
        if stack is not None:
            for variable in await self._stacks.variables(stack.id):
                if not variable.is_secret and variable.value is not None:
                    stored_plain[variable.name] = variable.value
            try:
                stored_secret = await self._stacks.reveal_secrets(stack.id)
            except SecretUnreadableError:
                raise StackRejected(
                    {"variables": "A stored secret cannot be read with this server's key."},
                    "secrets_unreadable",
                ) from None
        if inputs is None:
            if any(
                VARIABLE_NAME.fullmatch(name) is None or is_reserved_variable(name)
                for name in (*stored_plain, *stored_secret)
            ):
                raise StackRejected(
                    {
                        "variables": "A stored variable name is no longer accepted. "
                        "Edit the variables to rename or remove it."
                    },
                    "invalid",
                )
            return VariableSet(
                {**stored_plain, **stored_secret},
                frozenset(stored_secret.values()),
                None,
                len(stored_secret),
            )
        try:
            check_variables(inputs)
        except ComposeDocumentRejected as rejected:
            raise StackRejected(rejected.fields, rejected.reason) from None
        values: dict[str, str] = {}
        secret_values: set[str] = set()
        writes: list[VariableWrite] = []
        errors: dict[str, str] = {}
        for item in inputs:
            if item.remove:
                continue
            value = item.value
            if item.secret and value is None:
                value = stored_secret.get(item.name)
                if value is None:
                    errors[f"variable-{item.row}-value"] = "Enter a value for this secret."
                    continue
            values[item.name] = value or ""
            if item.secret:
                secret_values.add(value or "")
            writes.append(VariableWrite(item.name, item.secret, item.value))
        if errors:
            raise StackRejected(errors, "invalid")
        return VariableSet(
            values, frozenset(secret_values), tuple(writes), sum(w.is_secret for w in writes)
        )

    async def stored_files(self, stack: StoredStack | None) -> tuple[CompanionFile, ...]:
        """Return the stack's companion files with their content, secret ones decrypted.

        StackRejected (`secrets_unreadable`) when a secret file cannot be read with the keys
        this server holds.
        """
        if stack is None:
            return ()
        repository = self._stacks.files
        stored = await repository.files(stack.id)
        if not stored:
            return ()
        try:
            revealed = await repository.reveal_files(stack.id)
        except SecretUnreadableError:
            raise _unreadable_files() from None
        files: list[CompanionFile] = []
        for item in stored:
            content = revealed.get(item.name) if item.is_secret else item.content
            if content is None:
                raise _unreadable_files()
            files.append(CompanionFile(item.name, content, item.is_secret))
        return tuple(files)

    async def build_check(
        self, stack: StoredStack, actor: Acting | None = None
    ) -> ServiceBuildCheck | None:
        """Return the check that admits a service's `build` against the stack's contexts.

        With an `actor` the check is only for an administrator, and None is returned for anyone
        else; without one it is for reading a file already stored.
        """
        if actor is not None and not is_administrator(actor):
            return None
        names = frozenset(await StoredContexts(self._stacks.contexts, stack.id).digests())
        return BuildAdmission(names).check

    async def build_inputs(self, stack: StoredStack, *, rebuild: bool = False) -> BuildInputs:
        """Return what a validation of the stack needs to admit and plan its builds."""
        return BuildInputs(
            StoredContexts(self._stacks.contexts, stack.id),
            buildx_available=self._runtime.buildx.available,
            rebuild=rebuild,
        )

    @asynccontextmanager
    async def scratch(
        self,
        name: str,
        text: str,
        *,
        kind: StackKind,
        stack: StoredStack | None = None,
        files: Sequence[CompanionFile] | None = None,
        builds: ServiceBuildCheck | None = None,
    ) -> AsyncIterator[ComposeProject]:
        """Write the text and its companion files where a check can run them, and remove them.

        The directory is always a throwaway one, never the stack's own. Without `files` the
        stack's stored files are used. The sources are read as a `kind` document. `builds`
        admits a service's `build` section, as for `precheck`.
        """
        companions = await self.stored_files(stack) if files is None else files
        async with self._runtime.files.scratch(
            name, text, companions, kind=kind, builds=builds
        ) as project:
            yield project


def _unreadable_files() -> StackRejected:
    return StackRejected(
        {"files": "A stored secret file cannot be read with this server's key."},
        "secrets_unreadable",
    )
