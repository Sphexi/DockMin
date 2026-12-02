"""What the Git stack pages share: the posted source fields, form state and refusal mapping."""

from collections.abc import Mapping
from dataclasses import dataclass, field, fields, replace
from typing import Final

from fastapi import Request

from app.services.assembly import StackServices
from app.services.containers import ContainerListTooLarge
from app.services.git_source import GIT_MESSAGES, GitSourceUnavailable
from app.services.host_objects import NetworkListTooLarge, VolumeListTooLarge
from app.services.object_inspector import EnvironmentUnavailable, ObjectTooLarge
from app.services.stack_views import GitSourceView, StackDetail
from app.web.object_pages import Failure, read_form, route
from app.web.stack_pages import StackForm, VariableRow, padded, rows_from_form

DEFAULT_COMPOSE_PATH: Final = "compose.yaml"
GIT_FIELDS: Final = frozenset(
    {
        "repository_url",
        "ref_kind",
        "ref",
        "compose_path",
        "username",
        "token",
        "expected_commit",
        "expected_updated_at",
    }
)
UNAVAILABLE_HOST: Final = (
    EnvironmentUnavailable,
    ContainerListTooLarge,
    NetworkListTooLarge,
    VolumeListTooLarge,
    ObjectTooLarge,
)
CORRECTABLE: Final = frozenset(
    {
        "git_not_https",
        "git_userinfo_refused",
        "git_address_refused",
        "git_auth_failed",
        "git_repository_not_found",
        "git_ref_not_found",
        "git_path_not_found",
        "git_not_a_file",
        "git_symlink_refused",
        "git_submodule_refused",
        "git_lfs_refused",
        "git_file_too_large",
        "git_commit_not_fetchable",
        "git_object_format_unsupported",
        "git_protocol_unsupported",
    }
)
BUSY_STATUS: Final = 429
CORRECTABLE_STATUS: Final = 400
UPSTREAM_STATUS: Final = 502
FAILURE_TITLE: Final = "The repository could not be used"
UNAVAILABLE_FAILURE: Final = Failure(
    503, "Git sources are not available", "This server is not set up to read Git repositories."
)
NOT_GIT_BACKED: Final = Failure(
    409, "Not deployed from a repository", "The stack takes its files from no repository."
)


@dataclass(frozen=True, slots=True)
class GitFormState:
    """What a Git source form shows; the token is never carried back."""

    name: str = ""
    repository_url: str = ""
    ref_kind: str = "branch"
    ref: str = ""
    compose_path: str = DEFAULT_COMPOSE_PATH
    username: str = ""
    rows: tuple[VariableRow, ...] = ()
    errors: Mapping[str, str] = field(default_factory=dict)
    failure: Failure | None = None
    has_token: bool = False
    expected_updated_at: str = ""


@dataclass(frozen=True, slots=True)
class GitCreatePanel:
    """The create page's "From a repository" form, or the reason it is not offered."""

    available: bool
    post_href: str
    state: GitFormState


@dataclass(frozen=True, slots=True)
class GitSourcePanel(GitSourceView):
    """A stack's source with the fixed wording for its last check."""

    last_check_message: str | None = None


def blank_state() -> GitFormState:
    return GitFormState(rows=padded([]))


def create_panel(request: Request, stacks: StackServices, environment_id: int) -> GitCreatePanel:
    """Describe the blank form the create page carries."""
    return GitCreatePanel(
        available=stacks.git is not None,
        post_href=route(request, "environment_stack_git_new", environment_id=environment_id),
        state=blank_state(),
    )


async def read_fields(request: Request) -> dict[str, str]:
    """Return the posted source fields, each as text."""
    return await read_form(request, GIT_FIELDS)


def state_of_post(
    form: StackForm,
    fields_: Mapping[str, str],
    *,
    errors: Mapping[str, str] | None = None,
    failure: Failure | None = None,
    has_token: bool = False,
    expected_updated_at: str = "",
) -> GitFormState:
    """Return the form as it was posted, so a refusal shows what was typed."""
    found = errors or {}
    return GitFormState(
        name=form.get("name").strip(),
        repository_url=fields_.get("repository_url", ""),
        ref_kind=fields_.get("ref_kind", "branch"),
        ref=fields_.get("ref", ""),
        compose_path=fields_.get("compose_path", ""),
        username=fields_.get("username", ""),
        rows=padded(rows_from_form(form.variables, found), add=form.get("rows") == "variable"),
        errors=found,
        failure=failure,
        has_token=has_token,
        expected_updated_at=expected_updated_at,
    )


def state_of_source(source: GitSourceView) -> GitFormState:
    """Return the stored source as the edit form's starting point."""
    return GitFormState(
        repository_url=source.repository,
        ref_kind=source.ref_kind,
        ref=source.ref,
        compose_path=source.compose_path,
        username=source.username or "",
        has_token=source.has_token,
        expected_updated_at=source.updated_at,
    )


def git_code(error: BaseException) -> str | None:
    """Return the code of a failed fetch, or None for any other error."""
    return error.code if isinstance(error, GitSourceUnavailable) else None


def git_failure(code: str) -> Failure:
    """Return the notice for a failed fetch, in the fixed wording of its code."""
    status = (
        BUSY_STATUS
        if code == "git_busy"
        else CORRECTABLE_STATUS
        if code in CORRECTABLE
        else UPSTREAM_STATUS
    )
    return Failure(status, FAILURE_TITLE, GIT_MESSAGES.get(code, code))


def presented(detail: StackDetail) -> StackDetail:
    """Return the detail with the source's last check worded for the panel."""
    source = detail.git
    if source is None:
        return detail
    values = {item.name: getattr(source, item.name) for item in fields(source)}
    message = GIT_MESSAGES.get(source.last_check_code or "")
    return replace(detail, git=GitSourcePanel(**values, last_check_message=message))
