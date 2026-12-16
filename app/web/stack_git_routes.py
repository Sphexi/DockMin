"""Git-backed stack pages: create from a repository, pull, edit the source and detach."""

from collections.abc import Mapping
from dataclasses import dataclass

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, Response

from app.auth.dependencies import CurrentUser, require_user
from app.auth.errors import PermissionDenied, ValidationFailed
from app.auth.principal import Principal
from app.services.git_source import GitSourceForm
from app.services.stack_git import StackGitService
from app.services.stack_views import GitSourceView, StackDetail, checked_name
from app.web.flash import Flash
from app.web.identifiers import PathId
from app.web.object_pages import page_response, problem_page, redirect, route, unavailable_page
from app.web.stack_git_pages import (
    NOT_GIT_BACKED,
    UNAVAILABLE_FAILURE,
    UNAVAILABLE_HOST,
    GitFormState,
    blank_state,
    git_code,
    git_failure,
    read_fields,
    state_of_post,
    state_of_source,
)
from app.web.stack_pages import FILE_CAP, VARIABLE_CAP, Problem, read_stack_form
from app.web.stack_routes import (
    MAX_FLASHED,
    STACK_ERRORS,
    StackName,
    compose_for,
    deploy_job,
    detail_path,
    list_path,
    problem_of,
    refusal_failure,
    stack_route,
)
from app.wiring.providers.hosts import Environments, Stacks
from app.wiring.stacks import StackServices

router = APIRouter(
    prefix="/environments/{environment_id}/stacks",
    tags=["stacks"],
    dependencies=[Depends(require_user)],
)

SHORT_COMMIT = 12
WRITE_REQUIRED = "write access required"


@dataclass(frozen=True, slots=True)
class _Loaded:
    service: StackGitService
    detail: StackDetail
    source: GitSourceView


def _git(stacks: StackServices) -> StackGitService | None:
    return stacks.git


def _parsed(posted: Mapping[str, str]) -> GitSourceForm:
    return GitSourceForm.parse(
        repository_url=posted.get("repository_url", ""),
        ref_kind=posted.get("ref_kind", ""),
        ref=posted.get("ref", ""),
        compose_path=posted.get("compose_path", ""),
        username=posted.get("username", ""),
        token=posted.get("token", ""),
    )


def _short(commit: str) -> str:
    return commit[:SHORT_COMMIT]


def _problem_of(error: Exception, stacks: StackServices, actor: Principal) -> Problem:
    code = git_code(error)
    if code is not None:
        failure = git_failure(code)
        return Problem(failure.status, failure=failure)
    return problem_of(error, stacks, actor)


def _known(error: Exception) -> None:
    """Re-raise an error no page answers."""
    if not isinstance(error, STACK_ERRORS) and git_code(error) is None:
        raise error


def _unavailable(request: Request, heading: str, back_href: str, back_label: str) -> Response:
    return problem_page(
        request,
        heading=heading,
        failure=UNAVAILABLE_FAILURE,
        back_href=back_href,
        back_label=back_label,
        region=None,
    )


async def _create_page(
    request: Request,
    stacks: StackServices,
    environments: Environments,
    actor: Principal,
    environment_id: int,
    state: GitFormState,
    problem: Problem | None = None,
) -> Response:
    environment = (await environments.environments.get(actor, environment_id)).summary
    return page_response(
        request,
        "stacks/git_new.html",
        {
            "form": state,
            "rejection": problem.rejection if problem else None,
            "environment": environment,
            "compose": compose_for(stacks),
            "post_href": route(request, "environment_stack_git_new", environment_id=environment_id),
            "cancel_href": list_path(request, environment_id),
            "variable_cap": VARIABLE_CAP,
            "file_cap": FILE_CAP,
        },
        problem.status if problem else 200,
    )


@router.get("/-/git/new", response_class=HTMLResponse, name="environment_stack_git_new")
async def new_from_git(
    request: Request,
    stacks: Stacks,
    environments: Environments,
    actor: CurrentUser,
    environment_id: PathId,
) -> Response:
    """Show the create-from-repository form; create access is needed."""
    await stacks.queries.create_context(actor, environment_id)
    if _git(stacks) is None:
        return _unavailable(
            request, "Create stack", list_path(request, environment_id), "Back to stacks"
        )
    return await _create_page(request, stacks, environments, actor, environment_id, blank_state())


@router.post("/-/git/new", response_class=HTMLResponse, name="environment_stack_git_new")
async def create_from_git(
    request: Request,
    stacks: Stacks,
    environments: Environments,
    actor: CurrentUser,
    environment_id: PathId,
) -> Response:
    """Read the repository, store the stack and start its first deployment as a job."""
    await stacks.queries.create_context(actor, environment_id)
    service = _git(stacks)
    if service is None:
        return _unavailable(
            request, "Create stack", list_path(request, environment_id), "Back to stacks"
        )
    form = await read_stack_form(request)
    posted = await read_fields(request)
    if form.adding_rows():
        return await _create_page(
            request, stacks, environments, actor, environment_id, state_of_post(form, posted)
        )
    errors: dict[str, str] = {}
    name = ""
    source: GitSourceForm | None = None
    try:
        name = checked_name(form.get("name"))
    except STACK_ERRORS as refused:
        errors.update(problem_of(refused, stacks, actor).errors)
    try:
        source = _parsed(posted)
    except ValidationFailed as refused:
        errors.update(refused.fields)
    if errors or source is None:
        return await _create_page(
            request,
            stacks,
            environments,
            actor,
            environment_id,
            state_of_post(form, posted, errors=errors),
            Problem(400, errors),
        )
    try:
        variables = form.variable_inputs()
        with stacks.jobs.reserve(actor):
            created = await service.create_from_git(
                actor, environment_id, name=name, form=source, variables=variables
            )
    except Exception as error:
        _known(error)
        problem = _problem_of(error, stacks, actor)
    else:
        return deploy_job(
            request,
            actor,
            environment_id,
            name,
            "create",
            lambda services, progress: services.actions.deploy(
                actor,
                environment_id,
                name,
                choices={},
                progress=progress,
                check_collisions=True,
            ),
            heading="Create stack",
            flashes=[Flash("warn", warning) for warning in created.warnings[:MAX_FLASHED]],
        )
    return await _create_page(
        request,
        stacks,
        environments,
        actor,
        environment_id,
        state_of_post(form, posted, errors=problem.errors, failure=problem.failure),
        problem,
    )


async def _load(
    request: Request,
    stacks: StackServices,
    actor: Principal,
    environment_id: int,
    stack_name: str,
    heading: str,
) -> _Loaded | Response:
    """Return a Git-backed stack the caller may change with its source, or the page to answer."""
    back_href = detail_path(request, environment_id, stack_name)
    service = _git(stacks)
    if service is None:
        return _unavailable(request, heading, back_href, "Back to the stack")
    try:
        detail = await stacks.queries.detail(actor, environment_id, stack_name)
    except UNAVAILABLE_HOST as unavailable:
        return unavailable_page(
            request, heading, unavailable, back_href, "Back to the stack", region=None
        )
    if not detail.can_write:
        raise PermissionDenied(WRITE_REQUIRED)
    if detail.git is None:
        return problem_page(
            request,
            heading=heading,
            failure=NOT_GIT_BACKED,
            back_href=back_href,
            back_label="Back to the stack",
            region=None,
        )
    return _Loaded(service, detail, detail.git)


def _refused_page(
    request: Request,
    heading: str,
    problem: Problem,
    error: Exception,
    environment_id: int,
    stack_name: str,
    review: str,
) -> Response:
    return problem_page(
        request,
        heading=heading,
        failure=refusal_failure(problem, error),
        back_href=detail_path(request, environment_id, stack_name),
        back_label="Back to the stack",
        review_href=review,
        region=None,
    )


@router.post(
    "/{stack_name}/git/pull", response_class=HTMLResponse, name="environment_stack_git_pull"
)
async def pull(
    stack_name: StackName,
    request: Request,
    stacks: Stacks,
    actor: CurrentUser,
    environment_id: PathId,
) -> Response:
    """Fetch the repository and store its files; nothing is deployed."""
    heading = "Pull from repository"
    service = _git(stacks)
    detail_href = detail_path(request, environment_id, stack_name)
    if service is None:
        return _unavailable(request, heading, detail_href, "Back to the stack")
    posted = await read_fields(request)
    try:
        outcome = await service.pull_from_git(
            actor, environment_id, stack_name, expected_commit=posted.get("expected_commit", "")
        )
    except Exception as error:
        _known(error)
        return _refused_page(
            request,
            heading,
            _problem_of(error, stacks, actor),
            error,
            environment_id,
            stack_name,
            detail_href,
        )
    if not outcome.changed:
        notice = Flash("ok", f"Already at {_short(outcome.commit)}.")
    else:
        notice = Flash(
            "ok",
            f"Pulled {_short(outcome.commit)}. The stored files are updated and nothing was "
            "deployed. Redeploy the stack to apply them.",
        )
    return redirect(request, detail_href, [notice])


async def _source_page(
    request: Request,
    detail: StackDetail,
    state: GitFormState,
    status_code: int = 200,
    problem: Problem | None = None,
) -> Response:
    row = detail.row
    return page_response(
        request,
        "stacks/git_source_edit.html",
        {
            "form": state,
            "rejection": problem.rejection if problem else None,
            "stack_name": row.name,
            "environment_name": detail.environment_name,
            "post_href": stack_route(
                request, "environment_stack_git_source", row.environment_id, row.name
            ),
            "cancel_href": detail_path(request, row.environment_id, row.name),
            "pinned": detail.git is not None and detail.git.pinned,
        },
        status_code,
    )


@router.get(
    "/{stack_name}/git/source", response_class=HTMLResponse, name="environment_stack_git_source"
)
async def source_form(
    stack_name: StackName,
    request: Request,
    stacks: Stacks,
    actor: CurrentUser,
    environment_id: PathId,
) -> Response:
    """Show where the stack's files come from, for editing; write access is needed."""
    loaded = await _load(request, stacks, actor, environment_id, stack_name, "Edit source")
    if isinstance(loaded, Response):
        return loaded
    return await _source_page(request, loaded.detail, state_of_source(loaded.source))


@router.post(
    "/{stack_name}/git/source", response_class=HTMLResponse, name="environment_stack_git_source"
)
async def source_save(
    stack_name: StackName,
    request: Request,
    stacks: Stacks,
    actor: CurrentUser,
    environment_id: PathId,
) -> Response:
    """Change the source; nothing is fetched, so the files change on the next pull."""
    heading = "Edit source"
    loaded = await _load(request, stacks, actor, environment_id, stack_name, heading)
    if isinstance(loaded, Response):
        return loaded
    form = await read_stack_form(request)
    posted = await read_fields(request)
    expected = posted.get("expected_updated_at", "")
    try:
        source = _parsed(posted)
    except ValidationFailed as refused:
        return await _source_page(
            request,
            loaded.detail,
            state_of_post(
                form,
                posted,
                errors=refused.fields,
                has_token=loaded.source.has_token,
                expected_updated_at=expected,
            ),
            400,
            Problem(400, refused.fields),
        )
    try:
        await loaded.service.update_source(
            actor, environment_id, stack_name, form=source, expected_updated_at=expected
        )
    except Exception as error:
        _known(error)
        return _refused_page(
            request,
            heading,
            _problem_of(error, stacks, actor),
            error,
            environment_id,
            stack_name,
            stack_route(request, "environment_stack_git_source", environment_id, stack_name),
        )
    return redirect(
        request,
        detail_path(request, environment_id, stack_name),
        [
            Flash(
                "ok",
                "Source saved. Nothing was fetched or changed on the host: pull to store the "
                "repository's files, then redeploy.",
            )
        ],
    )


@router.get(
    "/{stack_name}/git/detach", response_class=HTMLResponse, name="environment_stack_git_detach"
)
async def detach_confirm(
    stack_name: StackName,
    request: Request,
    stacks: Stacks,
    actor: CurrentUser,
    environment_id: PathId,
) -> Response:
    """Name the stack whose repository link is removed; write access is needed."""
    loaded = await _load(
        request, stacks, actor, environment_id, stack_name, "Detach from repository"
    )
    if isinstance(loaded, Response):
        return loaded
    return page_response(
        request,
        "stacks/git_detach_confirm.html",
        {
            "stack": loaded.detail.row.name,
            "environment_name": loaded.detail.environment_name,
            "git": loaded.source,
            "detail_href": detail_path(request, environment_id, stack_name),
            "run_href": stack_route(
                request, "environment_stack_git_detach", environment_id, stack_name
            ),
        },
    )


@router.post(
    "/{stack_name}/git/detach", response_class=HTMLResponse, name="environment_stack_git_detach"
)
async def detach(
    stack_name: StackName,
    request: Request,
    stacks: Stacks,
    actor: CurrentUser,
    environment_id: PathId,
) -> Response:
    """Remove the repository link; the stack keeps its file and files."""
    heading = "Detach from repository"
    service = _git(stacks)
    detail_href = detail_path(request, environment_id, stack_name)
    if service is None:
        return _unavailable(request, heading, detail_href, "Back to the stack")
    posted = await read_fields(request)
    try:
        await service.detach(
            actor,
            environment_id,
            stack_name,
            expected_updated_at=posted.get("expected_updated_at", ""),
        )
    except Exception as error:
        _known(error)
        return _refused_page(
            request,
            heading,
            _problem_of(error, stacks, actor),
            error,
            environment_id,
            stack_name,
            stack_route(request, "environment_stack_git_detach", environment_id, stack_name),
        )
    return redirect(
        request,
        detail_href,
        [Flash("ok", "Detached. The stack keeps its file and files, and they can now be edited.")],
    )
