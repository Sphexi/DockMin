"""Checks of a candidate stack file and its variables, before anything is stored or run."""

from collections.abc import Mapping, Sequence

from app.auth.principal import Principal
from app.compose_cli.cli import ComposeCli, ComposeProject
from app.compose_cli.target import ComposeTarget
from app.db.repositories.environment import Environment
from app.db.repositories.environment_tls import EnvironmentTlsRepository
from app.db.repositories.stack import StoredStack
from app.db.repositories.stack_build_context import ContextWrite
from app.docker_engine.client import EngineClient
from app.services.authorisation import Authoriser
from app.services.compose_setup import ComposeRuntime, build_target
from app.services.environment_pass import EnvironmentPass
from app.services.guards import require_administrator
from app.services.object_inspector import EngineObjectInspector
from app.services.pull_credentials import CredentialChoice
from app.services.stack_build_plan import BuildInputs
from app.services.stack_builds import BuildAdmission
from app.services.stack_context_source import HeldContexts
from app.services.stack_deploy import (
    StackValidator,
    Validated,
    ValidationRequest,
    require_build_rights,
)
from app.services.stack_document import CompanionFile, ServiceBuildCheck, VariableInput
from app.services.stack_gate import StackGate
from app.services.stack_inputs import StackInputs
from app.services.stack_name_checks import StackNameChecks
from app.services.stack_restrictions import stack_option_label
from app.services.stack_views import RestrictedOption, ValidationReport, VariableSet, checked_name


class StackCandidates:
    """Validates a candidate for a caller who may create, change or adopt the stack."""

    def __init__(
        self,
        *,
        authoriser: Authoriser,
        inspector: EngineObjectInspector,
        gate: StackGate,
        inputs: StackInputs,
        names: StackNameChecks,
        validator: StackValidator,
        runtime: ComposeRuntime,
        tls: EnvironmentTlsRepository,
    ) -> None:
        self._authoriser = authoriser
        self._hosts = inspector.hosts
        self._gate = gate
        self._inputs = inputs
        self._names = names
        self._validator = validator
        self._runtime = runtime
        self._tls = tls

    async def validate(
        self,
        actor: Principal,
        environment_id: int,
        *,
        name: str,
        compose_text: str,
        variables: Sequence[VariableInput] | None,
        existing: bool = False,
        adopt: bool = False,
        deploy: bool = False,
        pull: bool = False,
        choices: Mapping[str, CredentialChoice] | None = None,
        check_collisions: bool = False,
        files: Sequence[CompanionFile] | None = None,
        rebuild: bool = False,
        contexts: Mapping[str, ContextWrite] | None = None,
    ) -> ValidationReport:
        """Check a candidate file and variables without storing or running anything.

        `existing` validates a change to the stack called `name`, which needs write. `adopt`
        validates a file for adopting the unmanaged project called `name`, which only an
        administrator may do. Otherwise the caller needs create and the name must be free.
        `deploy` also resolves the pull credentials, so a choice that is still needed is raised
        before anything is created. `check_collisions` also compares the file's container names
        and published ports with the host: a running holder refuses, a stopped one is a warning
        on the report. `files` is the candidate companion file set; without it a stack's stored
        files are used and a new stack has none. StackRejected carries the fields, findings and
        Compose's scrubbed stderr.
        """
        checked, validated = await self.resolve_candidate(
            actor,
            environment_id,
            name=name,
            compose_text=compose_text,
            variables=variables,
            existing=existing,
            adopt=adopt,
            deploy=deploy,
            pull=pull,
            choices=choices,
            check_collisions=check_collisions,
            files=files,
            rebuild=rebuild,
            contexts=contexts,
        )
        return _report_of(checked, validated)

    async def resolve_candidate(
        self,
        actor: Principal,
        environment_id: int,
        *,
        name: str,
        compose_text: str,
        variables: Sequence[VariableInput] | None,
        existing: bool = False,
        adopt: bool = False,
        deploy: bool = False,
        pull: bool = False,
        choices: Mapping[str, CredentialChoice] | None = None,
        check_collisions: bool = False,
        files: Sequence[CompanionFile] | None = None,
        rebuild: bool = False,
        contexts: Mapping[str, ContextWrite] | None = None,
    ) -> tuple[str, Validated]:
        """Run `validate` and return the checked name with everything the validation resolved.

        `contexts` are build contexts a new stack is about to be stored with; they admit and
        plan the file's builds as stored ones would.
        """
        stack: StoredStack | None = None
        if existing and adopt:
            raise ValueError("a validation is for an existing stack or an adoption, not both")
        if existing:
            environment_id, stack = await self._gate.reach_stack(
                actor, environment_id, name, "write"
            )
            if deploy:
                await require_build_rights(actor, compose_text)
        elif adopt:
            environment_id = await self._authoriser.require_environment(actor, environment_id)
            require_administrator(actor)
            name = checked_name(name)
        else:
            environment_id = await self._authoriser.require_create(actor, environment_id)
            name = checked_name(name)
        environment = await self._hosts.environment(environment_id)
        cli = await self._inputs.ready()
        values = await self._inputs.variable_set(stack, variables)
        client = await self._hosts.client(environment_id)
        target = await build_target(environment, self._tls)
        if adopt:
            await self._names.require_adoptable(environment_id, name, client)
        elif stack is None:
            await self._names.require_free(environment_id, name, client)
        companions = await self._inputs.stored_files(stack) if files is None else tuple(files)
        async with self._inputs.scratch(
            name,
            compose_text,
            kind="compose" if stack is None else stack.kind,
            files=companions,
            builds=await self._builds_for(stack, actor, contexts),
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
                    text=compose_text,
                    values=values,
                    deploy=deploy,
                    pull=pull,
                    choices=choices,
                    collisions=check_collisions,
                    files=companions,
                    builds=await self._inputs_for(stack, contexts, rebuild),
                ),
            )
        return name, validated

    async def _builds_for(
        self,
        stack: StoredStack | None,
        actor: Principal,
        contexts: Mapping[str, ContextWrite] | None,
    ) -> ServiceBuildCheck | None:
        if stack is not None:
            return await self._inputs.build_check(stack, actor)
        return BuildAdmission(frozenset(contexts)).check if contexts else None

    async def _inputs_for(
        self, stack: StoredStack | None, contexts: Mapping[str, ContextWrite] | None, rebuild: bool
    ) -> BuildInputs | None:
        if stack is not None:
            return await self._inputs.build_inputs(stack, rebuild=rebuild)
        if not contexts:
            return None
        return BuildInputs(
            HeldContexts(contexts), buildx_available=self._runtime.buildx.available, rebuild=rebuild
        )


def _report_of(name: str, validated: Validated) -> ValidationReport:
    return ValidationReport(
        name=name,
        services=validated.services,
        networks=validated.networks,
        volumes=validated.volumes,
        images=validated.images,
        to_pull=validated.to_pull,
        restricted=validated.restricted,
        compose_digest=validated.compose_digest,
        resolved_digest=validated.resolved_digest,
        restricted_options=tuple(
            RestrictedOption(option, stack_option_label(option)) for option in validated.restricted
        ),
        warnings=validated.warnings,
    )


def validation_request(
    *,
    environment_id: EnvironmentPass,
    environment: Environment,
    client: EngineClient,
    cli: ComposeCli,
    target: ComposeTarget,
    project: ComposeProject,
    text: str,
    values: VariableSet,
    deploy: bool = False,
    pull: bool = False,
    choices: Mapping[str, CredentialChoice] | None = None,
    collisions: bool = False,
    files: Sequence[CompanionFile] = (),
    builds: BuildInputs | None = None,
) -> ValidationRequest:
    """Build the validator's request from a resolved variable set."""
    return ValidationRequest(
        environment_id=environment_id,
        environment=environment,
        client=client,
        cli=cli,
        target=target,
        project=project,
        text=text,
        values=values.values,
        secrets=values.secrets,
        deploy=deploy,
        pull=pull,
        choices=choices or {},
        collisions=collisions,
        files=files,
        builds=builds,
    )
