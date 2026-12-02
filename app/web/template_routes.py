"""Template browsing for signed-in users: the list and a template's page."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Annotated, Final, cast
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import HTMLResponse, Response
from starlette.datastructures import UploadFile

from app.auth.dependencies import CurrentUser, get_activity, get_runtime, require_user
from app.auth.errors import PermissionDenied, ResourceNotFound, ValidationFailed
from app.auth.services import AuthRuntime
from app.db.engine import Session, get_session
from app.db.repositories.custom_template import TemplateKind
from app.db.repositories.pagination import (
    CursorPosition,
    InvalidCursorError,
    Page,
    decode_cursor,
    encode_cursor,
)
from app.services.activity import ActivityRecorder
from app.services.app_template import CustomTemplateRef, template_ref
from app.services.assembly import CustomTemplates, TemplateReads, TemplateTargets
from app.services.custom_template_git import (
    CustomTemplateGitService,
    build_custom_template_git,
)
from app.services.custom_templates import (
    CustomTemplateView,
    TemplateDraft,
    TemplateRejected,
)
from app.services.git_source import GIT_MESSAGES, REF_KINDS, GitSourceForm, repository_origin
from app.services.stack_document import VariableInput, parse_variables
from app.services.template_prefill import architecture_note
from app.services.template_reader import DEFAULT_LIMIT, MAX_LIMIT, MAX_SEARCH_CHARS
from app.services.template_targets import TargetList, TemplateTarget
from app.web.flash import Flash
from app.web.identifiers import MAX_ID, PathId
from app.web.navigation import no_store
from app.web.object_pages import CURSOR_MAX, redirect, route
from app.web.pagination import Column, PageView
from app.web.stack_pages import VARIABLE_CAP, VARIABLE_FIELD, VariableRow, padded, rows_from_form
from app.web.templating import is_htmx_request, render_fragment, render_page

router = APIRouter(prefix="/templates", tags=["templates"], dependencies=[Depends(require_user)])

TABLE: Final = "app_templates/_table.html"
CATEGORY_MAX: Final = 64
KEY_MAX: Final = 64
ID_DIGITS: Final = len(str(MAX_ID))
COLUMNS: Final = (
    Column("title", "Application"),
    Column("catalogue", "Catalogue", width="medium"),
    Column("categories", "Categories", optional=True),
    Column("image", "Image", optional=True, wide_only=True),
)


def _offset_of(cursor: str | None) -> int:
    if cursor is None:
        return 0
    try:
        position = decode_cursor(cursor)
    except InvalidCursorError:
        raise HTTPException(status_code=400, detail="invalid cursor") from None
    if (
        isinstance(position.sort_value, bool)
        or not isinstance(position.sort_value, int)
        or position.sort_value < 0
        or position.row_id != 0
    ):
        raise HTTPException(status_code=400, detail="invalid cursor")
    return position.sort_value


def _catalogue_of(text: str) -> int | None:
    stripped = text.strip()
    if not stripped:
        return None
    if stripped.isascii() and stripped.isdigit() and 1 <= int(stripped) <= MAX_ID:
        return int(stripped)
    raise HTTPException(status_code=422, detail="invalid catalogue")


def _cursor_at(offset: int) -> str:
    return encode_cursor(CursorPosition(offset, 0))


@router.get("", response_class=HTMLResponse, name="templates")
async def list_templates(
    request: Request,
    reads: TemplateReads,
    actor: CurrentUser,
    q: Annotated[str, Query(max_length=MAX_SEARCH_CHARS)] = "",
    category: Annotated[str, Query(max_length=CATEGORY_MAX)] = "",
    catalogue: Annotated[str, Query(max_length=ID_DIGITS)] = "",
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    cursor: Annotated[str | None, Query(max_length=CURSOR_MAX)] = None,
) -> Response:
    """List the templates of the enabled catalogues with search and filters, or the table alone."""
    offset = _offset_of(cursor)
    catalogue_id = _catalogue_of(catalogue)
    term = q.strip()
    page = await reads.list_templates(
        actor,
        search=term,
        category=category.strip() or None,
        catalogue_id=catalogue_id,
        offset=offset,
        limit=limit,
    )
    carried = [
        (name, value)
        for name, value in (
            ("q", term),
            ("category", category.strip()),
            ("catalogue", "" if catalogue_id is None else str(catalogue_id)),
        )
        if value
    ]
    pager = PageView.of(
        Page(page.items, _cursor_at(offset + limit) if page.has_more else None),
        base_path=route(request, "templates"),
        limit=limit,
        cursor=cursor,
        params=carried,
    )
    filtered = bool(carried)
    if is_htmx_request(request):
        return no_store(
            render_fragment(
                request,
                TABLE,
                "templates_table",
                rows=page.items,
                columns=COLUMNS,
                pager=pager,
                filtered=filtered,
            )
        )
    return no_store(
        render_page(
            request,
            "app_templates/list.html",
            {
                "rows": page.items,
                "columns": COLUMNS,
                "pager": pager,
                "filtered": filtered,
                "total": page.total,
                "q": term,
                "category": category.strip(),
                "catalogue": catalogue_id,
                "categories": await reads.categories(actor),
                "catalogues": await reads.catalogues(actor),
                "can_add": actor.is_administrator,
            },
        )
    )


CUSTOM_LIST: Final = "custom_templates/list.html"
CUSTOM_TABLE: Final = "custom_templates/_table.html"
CUSTOM_FORM: Final = "custom_templates/form.html"
CUSTOM_DELETE: Final = "custom_templates/delete_confirm.html"
GIT_SOURCE_PAGE: Final = "custom_templates/git_source_edit.html"
GIT_DETACH_PAGE: Final = "custom_templates/git_detach_confirm.html"
STAMP_MAX: Final = 64
STACK_NAME_MAX: Final = 128
KIND_MAX: Final = 16
KINDS: Final = ("compose", "swarm")
GIT_UNAVAILABLE: Final = "Git sources unavailable"
CHECKED: Final = frozenset({"on", "true", "1", "yes"})
CUSTOM_COLUMNS: Final = (
    Column("title", "Template"),
    Column("kind", "Kind", width="short"),
    Column("source", "Source", width="medium"),
    Column("sharing", "Sharing", width="badge"),
    Column("updated", "Last changed", width="time"),
)
FORM_FIELDS: Final = frozenset(
    {
        "title",
        "description",
        "kind",
        "compose_file",
        "expected_updated_at",
        "expected_commit",
        "expected_title",
        "from_stack",
        "rows",
        "shared",
        "repository_url",
        "ref_kind",
        "ref",
        "compose_path",
        "username",
        "token",
    }
)
NOTICES: Final = {
    "created": "Template saved.",
    "updated": "Changes saved.",
    "unchanged": "Nothing changed.",
    "deleted": "Template deleted.",
    "shared": "The template is shared with every user.",
    "unshared": "The template is no longer shared.",
    "source_saved": "Source saved. The next refresh applies it.",
    "source_cleared": (
        "The stored token was removed because the repository is on another host. "
        "Enter a new token to use one."
    ),
    "detached": "The template no longer has a repository. Its text is now editable.",
}


@dataclass(frozen=True, slots=True)
class TemplateForm:
    """Everything the custom template form shows; `section` names the form the errors belong to."""

    title: str = ""
    description: str = ""
    kind: str = "compose"
    compose_text: str = ""
    rows: tuple[VariableRow, ...] = ()
    repository_url: str = ""
    ref_kind: str = "branch"
    ref: str = ""
    compose_path: str = "compose.yaml"
    username: str = ""
    from_stack: bool = False
    errors: Mapping[str, str] = field(default_factory=dict)
    lines: Mapping[str, int] = field(default_factory=dict)
    section: str = "local"


@dataclass(slots=True)
class Posted:
    """The fields of a posted template form, split into scalars and variable cells."""

    scalars: dict[str, str] = field(default_factory=dict)
    variables: dict[str, str] = field(default_factory=dict)

    def get(self, key: str) -> str:
        return self.scalars.get(key, "")

    def adding_rows(self) -> bool:
        return self.get("rows") == "variable"

    def inputs(self) -> tuple[VariableInput, ...]:
        return parse_variables(self.variables)

    def compose(self) -> str:
        return self.get("compose_file").replace("\r\n", "\n")

    def state(
        self,
        *,
        errors: Mapping[str, str] | None = None,
        lines: Mapping[str, int] | None = None,
        section: str = "local",
    ) -> TemplateForm:
        shown = errors or {}
        return TemplateForm(
            title=self.get("title").strip(),
            description=self.get("description"),
            kind=self.get("kind") or "compose",
            compose_text=self.compose(),
            rows=padded(rows_from_form(self.variables, shown), add=self.adding_rows()),
            repository_url=self.get("repository_url").strip(),
            ref_kind=self.get("ref_kind") or "branch",
            ref=self.get("ref").strip(),
            compose_path=self.get("compose_path").strip(),
            username=self.get("username").strip(),
            from_stack=self.get("from_stack") == "1",
            errors=shown,
            lines=lines or {},
            section=section,
        )


async def read_posted(request: Request) -> Posted:
    """Read a posted template form, taking only the fields the pages define."""
    posted = Posted()
    for key, value in (await request.form()).multi_items():
        if isinstance(value, UploadFile):
            continue
        if key in FORM_FIELDS:
            posted.scalars[key] = value
        elif VARIABLE_FIELD.fullmatch(key):
            posted.variables[key] = value
    return posted


async def get_template_git(
    request: Request,
    db: Annotated[Session, Depends(get_session)],
    runtime: Annotated[AuthRuntime, Depends(get_runtime)],
    activity: Annotated[ActivityRecorder, Depends(get_activity)],
) -> CustomTemplateGitService | None:
    """Provide the Git template service, or None when the instance has no fetch slots."""
    slots = getattr(request.app.state, "git_fetch_slots", None)
    if slots is None:
        return None
    return build_custom_template_git(db, runtime, request.app.state.vault, activity, slots)


TemplateGit = Annotated[CustomTemplateGitService | None, Depends(get_template_git)]


def _kind_of(text: str) -> TemplateKind | None:
    if text == "":
        return None
    if text in KINDS:
        return cast(TemplateKind, text)
    raise HTTPException(status_code=422, detail="invalid kind")


def _rows_of(view: CustomTemplateView | TemplateDraft) -> tuple[VariableRow, ...]:
    return tuple(
        VariableRow(index, item.name, item.default, item.secret, False, False)
        for index, item in enumerate(view.variables)
    )


def _check_text(code: str | None) -> str | None:
    if code is None:
        return None
    return GIT_MESSAGES.get(code) or code.replace("_", " ").capitalize() + "."


def _says(refused: ValidationFailed) -> str:
    return " ".join(refused.fields.values())


def _targets_of(view: CustomTemplateView, creatable: TargetList | None) -> list[TemplateTarget]:
    if creatable is None:
        return []
    swarm = view.kind == "swarm"
    return [target for target in creatable.items if (target.type == "swarm") is swarm]


def _use_links(
    request: Request, view: CustomTemplateView, targets: list[TemplateTarget]
) -> list[tuple[TemplateTarget, str]]:
    name = "environment_swarm_stack_new" if view.kind == "swarm" else "environment_stack_new"
    ref = CustomTemplateRef(view.id).text
    return [
        (target, f"{route(request, name, environment_id=target.id)}?template={quote(ref, safe='')}")
        for target in targets
    ]


async def _custom_new_page(
    request: Request, state: TemplateForm, git: CustomTemplateGitService | None, status: int = 200
) -> Response:
    return no_store(
        render_page(
            request,
            CUSTOM_FORM,
            {
                "mode": "new",
                "state": state if state.section == "local" else TemplateForm(rows=padded(())),
                "git_state": state if state.section == "git" else TemplateForm(rows=padded(())),
                "errors": state.errors,
                "variable_cap": VARIABLE_CAP,
                "git_available": git is not None,
                "git_unavailable": GIT_UNAVAILABLE,
                "ref_kinds": REF_KINDS,
                "kinds": KINDS,
                "view": None,
            },
            status_code=status,
        )
    )


async def _custom_edit_page(
    request: Request,
    customs: CustomTemplates,
    git: CustomTemplateGitService | None,
    targets: TemplateTargets,
    actor: CurrentUser,
    template_id: int,
    *,
    state: TemplateForm | None = None,
    errors: Mapping[str, str] | None = None,
    status: int = 200,
) -> Response:
    view = await customs.get(actor, template_id)
    source = None
    if git is not None and view.is_git:
        source = await git.source_view(actor, template_id)
    shown = state or TemplateForm(
        title=view.title,
        description=view.description,
        kind=view.kind,
        compose_text=view.compose_file,
        rows=padded(_rows_of(view)),
        errors=errors or {},
    )
    links = _use_links(request, view, _targets_of(view, await targets.creatable(actor)))
    return no_store(
        render_page(
            request,
            CUSTOM_FORM,
            {
                "mode": "edit" if view.can_edit else "view",
                "state": shown,
                "errors": shown.errors,
                "view": view,
                "source": source,
                "source_check": None if source is None else _check_text(source.last_check_code),
                "git_available": git is not None,
                "git_unavailable": GIT_UNAVAILABLE,
                "variable_cap": VARIABLE_CAP,
                "links": links,
            },
            status_code=status,
        )
    )


@router.get("/-/custom", response_class=HTMLResponse, name="custom_template_list")
async def list_custom_templates(
    request: Request,
    customs: CustomTemplates,
    actor: CurrentUser,
    q: Annotated[str, Query(max_length=128)] = "",
    kind: Annotated[str, Query(max_length=KIND_MAX)] = "",
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    cursor: Annotated[str | None, Query(max_length=CURSOR_MAX)] = None,
) -> Response:
    """List the custom templates the viewer may see with search and a kind filter."""
    offset = _offset_of(cursor)
    term = q.strip()
    chosen = _kind_of(kind.strip())
    page = await customs.page(
        actor,
        q=term or None,
        kind=chosen,
        cursor=str(offset) if offset else None,
        limit=limit,
    )
    carried = [(name, value) for name, value in (("q", term), ("kind", chosen or "")) if value]
    pager = PageView.of(
        Page(
            page.items,
            None if page.next_cursor is None else _cursor_at(int(page.next_cursor)),
        ),
        base_path=route(request, "custom_template_list"),
        limit=limit,
        cursor=cursor,
        params=carried,
    )
    filtered = bool(carried)
    if is_htmx_request(request):
        return no_store(
            render_fragment(
                request,
                CUSTOM_TABLE,
                "custom_templates_table",
                rows=page.items,
                columns=CUSTOM_COLUMNS,
                pager=pager,
                filtered=filtered,
            )
        )
    return no_store(
        render_page(
            request,
            CUSTOM_LIST,
            {
                "rows": page.items,
                "columns": CUSTOM_COLUMNS,
                "pager": pager,
                "filtered": filtered,
                "q": term,
                "kind": chosen or "",
                "kinds": KINDS,
            },
        )
    )


@router.get("/-/custom/new", response_class=HTMLResponse, name="custom_template_new")
async def new_custom_template_form(
    request: Request,
    customs: CustomTemplates,
    git: TemplateGit,
    actor: CurrentUser,
    environment_id: Annotated[int | None, Query(ge=1, le=MAX_ID)] = None,
    stack: Annotated[str, Query(max_length=STACK_NAME_MAX)] = "",
    kind: Annotated[str, Query(max_length=KIND_MAX)] = "",
) -> Response:
    """Show the new template forms, the first filled from a stack when one is named."""
    state = TemplateForm(rows=padded(()))
    if environment_id is not None and stack:
        stack_kind = _kind_of(kind) or "compose"
        draft = await customs.draft_from_stack(actor, environment_id, stack, stack_kind)
        state = TemplateForm(
            title=draft.title,
            description=draft.description,
            kind=draft.kind,
            compose_text=draft.compose_file,
            rows=padded(_rows_of(draft)),
            from_stack=True,
        )
    return await _custom_new_page(request, state, git)


@router.post("/-/custom/new", response_class=HTMLResponse, name="custom_template_new")
async def create_custom_template(
    request: Request, customs: CustomTemplates, git: TemplateGit, actor: CurrentUser
) -> Response:
    """Store a new template from the pasted file."""
    posted = await read_posted(request)
    if posted.adding_rows():
        return await _custom_new_page(request, posted.state(), git)
    try:
        template_id = await customs.create(
            actor,
            title=posted.get("title"),
            description=posted.get("description"),
            kind=cast(TemplateKind, posted.get("kind")),
            compose_file=posted.compose(),
            variables=posted.inputs(),
            from_stack=posted.get("from_stack") == "1",
        )
    except TemplateRejected as refused:
        return await _custom_new_page(
            request, posted.state(errors=refused.fields, lines=refused.lines), git, 422
        )
    except ValidationFailed as refused:
        return await _custom_new_page(request, posted.state(errors=refused.fields), git, 422)
    return redirect(
        request,
        route(request, "custom_template_edit", template_id=template_id),
        [Flash("ok", NOTICES["created"])],
    )


@router.get("/-/custom/git/new", response_class=HTMLResponse, name="custom_template_git_new")
async def new_git_template_form(request: Request, git: TemplateGit, actor: CurrentUser) -> Response:
    """Show the new template forms; the repository form is the second one."""
    return await _custom_new_page(request, TemplateForm(rows=padded(())), git)


@router.post("/-/custom/git/new", response_class=HTMLResponse, name="custom_template_git_new")
async def create_git_template(request: Request, git: TemplateGit, actor: CurrentUser) -> Response:
    """Fetch the Compose file from a repository and store it as a new template."""
    posted = await read_posted(request)
    if git is None:
        state = posted.state(errors={"form": GIT_UNAVAILABLE}, section="git")
        return await _custom_new_page(request, state, git, 503)
    if posted.adding_rows():
        return await _custom_new_page(request, posted.state(section="git"), git)
    try:
        form = GitSourceForm.parse(
            repository_url=posted.get("repository_url"),
            ref_kind=posted.get("ref_kind"),
            ref=posted.get("ref"),
            compose_path=posted.get("compose_path"),
            username=posted.get("username"),
            token=posted.get("token"),
        )
        template_id = await git.create_from_git(
            actor,
            title=posted.get("title"),
            description=posted.get("description"),
            kind=cast(TemplateKind, posted.get("kind")),
            form=form,
            variables=posted.inputs(),
        )
    except TemplateRejected as refused:
        state = posted.state(errors=refused.fields, lines=refused.lines, section="git")
        return await _custom_new_page(request, state, git, 422)
    except ValidationFailed as refused:
        state = posted.state(errors=refused.fields, section="git")
        return await _custom_new_page(request, state, git, 422)
    return redirect(
        request,
        route(request, "custom_template_edit", template_id=template_id),
        [Flash("ok", NOTICES["created"])],
    )


@router.get(
    "/-/custom/{template_id}/edit", response_class=HTMLResponse, name="custom_template_edit"
)
async def edit_custom_template_form(
    request: Request,
    customs: CustomTemplates,
    git: TemplateGit,
    targets: TemplateTargets,
    actor: CurrentUser,
    template_id: PathId,
) -> Response:
    """Show a template to its editors as a form, and to anyone else it is shared with as text."""
    return await _custom_edit_page(request, customs, git, targets, actor, template_id)


@router.post(
    "/-/custom/{template_id}/edit", response_class=HTMLResponse, name="custom_template_edit"
)
async def update_custom_template(
    request: Request,
    customs: CustomTemplates,
    git: TemplateGit,
    targets: TemplateTargets,
    actor: CurrentUser,
    template_id: PathId,
) -> Response:
    """Save a template if it is unchanged since the form was loaded."""
    posted = await read_posted(request)
    stored = await customs.get(actor, template_id)
    if posted.adding_rows():
        return await _custom_edit_page(
            request, customs, git, targets, actor, template_id, state=posted.state()
        )
    try:
        changed = await customs.update(
            actor,
            template_id,
            title=posted.get("title"),
            description=posted.get("description"),
            compose_file=stored.compose_file if stored.is_git else posted.compose(),
            variables=posted.inputs(),
            expected_updated_at=posted.get("expected_updated_at")[:STAMP_MAX],
        )
    except TemplateRejected as refused:
        if refused.reason == "changed_since_review":
            return await _custom_edit_page(
                request,
                customs,
                git,
                targets,
                actor,
                template_id,
                errors=refused.fields,
                status=422,
            )
        state = posted.state(errors=refused.fields, lines=refused.lines)
        return await _custom_edit_page(
            request, customs, git, targets, actor, template_id, state=state, status=422
        )
    return redirect(
        request,
        route(request, "custom_template_edit", template_id=template_id),
        [Flash("ok", NOTICES["updated" if changed else "unchanged"])],
    )


async def _delete_page(
    request: Request,
    customs: CustomTemplates,
    actor: CurrentUser,
    template_id: int,
    *,
    errors: Mapping[str, str] | None = None,
    status: int = 200,
) -> Response:
    view = await customs.get(actor, template_id)
    if not view.can_edit:
        raise PermissionDenied("only the owner or an administrator may delete a template")
    return no_store(
        render_page(
            request, CUSTOM_DELETE, {"view": view, "errors": errors or {}}, status_code=status
        )
    )


@router.get(
    "/-/custom/{template_id}/delete", response_class=HTMLResponse, name="custom_template_delete"
)
async def confirm_delete_custom_template(
    request: Request, customs: CustomTemplates, actor: CurrentUser, template_id: PathId
) -> Response:
    """Name the template a deletion removes; nothing is deleted by this page."""
    return await _delete_page(request, customs, actor, template_id)


@router.post(
    "/-/custom/{template_id}/delete", response_class=HTMLResponse, name="custom_template_delete"
)
async def delete_custom_template(
    request: Request, customs: CustomTemplates, actor: CurrentUser, template_id: PathId
) -> Response:
    """Delete the template while its title is still the reviewed one."""
    posted = await read_posted(request)
    try:
        await customs.delete(actor, template_id, expected_title=posted.get("expected_title"))
    except TemplateRejected as refused:
        return await _delete_page(
            request, customs, actor, template_id, errors=refused.fields, status=422
        )
    return redirect(
        request, route(request, "custom_template_list"), [Flash("ok", NOTICES["deleted"])]
    )


@router.post("/-/custom/{template_id}/share", name="custom_template_share")
async def share_custom_template(
    request: Request, customs: CustomTemplates, actor: CurrentUser, template_id: PathId
) -> Response:
    """Share a template with every user, or stop sharing it; administrators only."""
    shared = (await read_posted(request)).get("shared") in CHECKED
    await customs.set_shared(actor, template_id, shared=shared)
    return redirect(
        request,
        route(request, "custom_template_edit", template_id=template_id),
        [Flash("ok", NOTICES["shared" if shared else "unshared"])],
    )


def _edit_href(request: Request, template_id: int) -> str:
    return route(request, "custom_template_edit", template_id=template_id)


@router.post("/-/custom/{template_id}/refresh", name="custom_template_refresh")
async def refresh_custom_template(
    request: Request, git: TemplateGit, actor: CurrentUser, template_id: PathId
) -> Response:
    """Fetch the repository's current Compose file once and replace the stored text."""
    posted = await read_posted(request)
    here = _edit_href(request, template_id)
    if git is None:
        return redirect(request, here, [Flash("danger", GIT_UNAVAILABLE)])
    expected = posted.get("expected_commit")
    try:
        changed = await git.refresh_from_git(actor, template_id, expected_commit=expected)
    except TemplateRejected as refused:
        return redirect(request, here, [Flash("danger", _says(refused))])
    notice = "Compose file updated from the repository." if changed else f"Already at {expected}"
    return redirect(request, here, [Flash("ok", notice)])


async def _managed_view(
    customs: CustomTemplates, actor: CurrentUser, template_id: int
) -> CustomTemplateView:
    view = await customs.get(actor, template_id)
    if not view.can_edit or not view.is_git:
        raise ResourceNotFound("not found")
    return view


async def _source_page(
    request: Request,
    customs: CustomTemplates,
    git: CustomTemplateGitService | None,
    actor: CurrentUser,
    template_id: int,
    *,
    state: TemplateForm | None = None,
    status: int = 200,
) -> Response:
    view = await _managed_view(customs, actor, template_id)
    source = None if git is None else await git.source_view(actor, template_id)
    if git is not None and source is None:
        raise ResourceNotFound("not found")
    shown = state
    if shown is None and source is not None:
        shown = TemplateForm(
            repository_url=source.repository_url,
            ref_kind=source.ref_kind,
            ref=source.ref,
            compose_path=source.compose_path,
            username=source.username or "",
        )
    return no_store(
        render_page(
            request,
            GIT_SOURCE_PAGE,
            {
                "view": view,
                "source": source,
                "state": shown,
                "errors": {} if shown is None else shown.errors,
                "git_available": git is not None,
                "git_unavailable": GIT_UNAVAILABLE,
                "ref_kinds": REF_KINDS,
            },
            status_code=status if git is not None else 503,
        )
    )


@router.get(
    "/-/custom/{template_id}/git/source",
    response_class=HTMLResponse,
    name="custom_template_git_source",
)
async def edit_git_source_form(
    request: Request,
    customs: CustomTemplates,
    git: TemplateGit,
    actor: CurrentUser,
    template_id: PathId,
) -> Response:
    """Show the template's repository settings; the token is never shown."""
    return await _source_page(request, customs, git, actor, template_id)


@router.post(
    "/-/custom/{template_id}/git/source",
    response_class=HTMLResponse,
    name="custom_template_git_source",
)
async def update_git_source(
    request: Request,
    customs: CustomTemplates,
    git: TemplateGit,
    actor: CurrentUser,
    template_id: PathId,
) -> Response:
    """Save the repository settings without fetching; the next refresh applies them."""
    posted = await read_posted(request)
    if git is None:
        return await _source_page(request, customs, git, actor, template_id)
    before = await git.source_view(actor, template_id)
    await _managed_view(customs, actor, template_id)
    if before is None:
        raise ResourceNotFound("not found")
    try:
        form = GitSourceForm.parse(
            repository_url=posted.get("repository_url"),
            ref_kind=posted.get("ref_kind"),
            ref=posted.get("ref"),
            compose_path=posted.get("compose_path"),
            username=posted.get("username"),
            token=posted.get("token"),
        )
        changed = await git.update_source(
            actor,
            template_id,
            form=form,
            expected_updated_at=posted.get("expected_updated_at")[:STAMP_MAX],
        )
    except ValidationFailed as refused:
        state = posted.state(errors=refused.fields, section="git")
        return await _source_page(
            request, customs, git, actor, template_id, state=state, status=422
        )
    cleared = (
        before.has_token
        and form.token is None
        and repository_origin(before.repository_url) != repository_origin(form.repository_url)
    )
    flashes = [Flash("ok", NOTICES["source_saved" if changed else "unchanged"])]
    if cleared:
        flashes.append(Flash("warn", NOTICES["source_cleared"]))
    return redirect(request, _edit_href(request, template_id), flashes)


async def _detach_page(
    request: Request,
    customs: CustomTemplates,
    actor: CurrentUser,
    template_id: int,
    *,
    errors: Mapping[str, str] | None = None,
    status: int = 200,
) -> Response:
    view = await _managed_view(customs, actor, template_id)
    return no_store(
        render_page(
            request, GIT_DETACH_PAGE, {"view": view, "errors": errors or {}}, status_code=status
        )
    )


@router.get(
    "/-/custom/{template_id}/git/detach",
    response_class=HTMLResponse,
    name="custom_template_git_detach",
)
async def confirm_detach_form(
    request: Request, customs: CustomTemplates, actor: CurrentUser, template_id: PathId
) -> Response:
    """Name the template whose repository a detach removes; nothing changes on this page."""
    return await _detach_page(request, customs, actor, template_id)


@router.post(
    "/-/custom/{template_id}/git/detach",
    response_class=HTMLResponse,
    name="custom_template_git_detach",
)
async def detach_git_source(
    request: Request,
    customs: CustomTemplates,
    git: TemplateGit,
    actor: CurrentUser,
    template_id: PathId,
) -> Response:
    """Remove the repository link; the template keeps its text and becomes editable."""
    posted = await read_posted(request)
    if git is None:
        return redirect(
            request, _edit_href(request, template_id), [Flash("danger", GIT_UNAVAILABLE)]
        )
    await _managed_view(customs, actor, template_id)
    try:
        await git.detach(actor, template_id, expected_title=posted.get("expected_title"))
    except TemplateRejected as refused:
        return await _detach_page(
            request, customs, actor, template_id, errors=refused.fields, status=422
        )
    return redirect(request, _edit_href(request, template_id), [Flash("ok", NOTICES["detached"])])


@router.get("/{catalogue_id}/{key}", response_class=HTMLResponse, name="template_detail")
async def template_detail(
    request: Request,
    reads: TemplateReads,
    targets: TemplateTargets,
    actor: CurrentUser,
    catalogue_id: PathId,
    key: Annotated[str, Path(max_length=KEY_MAX)],
) -> Response:
    """Show what a template sets and the environments where it can be created."""
    entry = await reads.get_template(actor, template_ref(catalogue_id, key))
    if entry is None:
        raise ResourceNotFound("not found")
    creatable = await targets.creatable(actor)
    rows = [
        (target, architecture_note(entry.template.architectures, target.architecture))
        for target in creatable.items
    ]
    return no_store(
        render_page(
            request,
            "app_templates/detail.html",
            {
                "entry": entry,
                "template": entry.template,
                "targets": rows,
                "truncated": creatable.truncated,
                "swarm_noted": any(note and target.type == "swarm" for target, note in rows),
                "is_administrator": actor.is_administrator,
            },
        )
    )
