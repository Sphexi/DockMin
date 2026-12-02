"""Custom stack templates: create, edit, share, delete and use, visible by owner and sharing."""

import asyncio
import hashlib
import unicodedata
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Final, Protocol

from app.auth.errors import PermissionDenied, ResourceNotFound, ValidationFailed
from app.auth.principal import Principal
from app.db.engine import Session
from app.db.repositories.clocked import Clock
from app.db.repositories.custom_template import (
    CustomTemplateRepository,
    StoredCustomTemplate,
    TemplateKind,
    TemplateVariable,
    TooManyTemplatesError,
)
from app.db.repositories.pagination import MAX_PAGE_SIZE, Page
from app.db.repositories.stack import StackRepository, StoredVariable
from app.netcheck import HIDDEN_CATEGORIES
from app.services.activity import ActivityRecorder, audited, current_audit
from app.services.app_template import parse_custom_template_ref
from app.services.guards import require_administrator
from app.services.stack_document import (
    COMPOSE_FIELD,
    ComposeDocumentRejected,
    VariableInput,
    check_variables,
    decode_compose,
    precheck,
)
from app.services.stack_queries import StackQueryService
from app.services.swarm_stack_plan import SwarmStackPlanner

__all__ = [
    "CustomTemplateService",
    "CustomTemplateUse",
    "CustomTemplateView",
    "RepositoryStackDrafts",
    "StackDraftInput",
    "StackDraftSource",
    "TemplateDraft",
    "TemplateRejected",
]

TITLE_MAX: Final = 128
DESCRIPTION_MAX: Final = 2000
QUERY_MAX: Final = 128
DEFAULT_PAGE_SIZE: Final = 25
KINDS: Final[tuple[TemplateKind, ...]] = ("compose", "swarm")
TARGET_TYPE: Final = "custom_template"
_DESCRIPTION_CONTROLS: Final = frozenset({"\n", "\t"})

CHANGED_SINCE_REVIEW: Final = "Changed since it was reviewed; nothing was saved."
DELETE_CHANGED: Final = "Changed since it was reviewed; nothing was deleted."
TOO_MANY: Final = "The template limit has been reached. Delete a template first."
GIT_MANAGED: Final = "The Compose file comes from the template's repository and cannot be edited."
SECRET_DEFAULT: Final = "A secret variable has no default value."
KIND_TEXT: Final = "Choose a template kind."
CURSOR_TEXT: Final = "The page cursor is not valid."


class TemplateRejected(ValidationFailed):
    """Raised for input a template cannot be saved with.

    reason is the activity failure reason; path and lines are those of a refused Compose
    construct, when there is one.
    """

    def __init__(
        self,
        fields: dict[str, str],
        reason: str,
        *,
        path: str | None = None,
        lines: Mapping[str, int] | None = None,
    ) -> None:
        super().__init__(fields)
        self.reason = reason
        self.path = path
        self.lines = dict(lines or {})


@dataclass(frozen=True, slots=True)
class CustomTemplateView:
    """A template as its pages show it; a Git source is never part of it."""

    id: int
    title: str
    description: str
    kind: TemplateKind
    compose_file: str
    variables: tuple[TemplateVariable, ...]
    shared: bool
    is_git: bool
    is_owner: bool
    can_edit: bool
    can_share: bool
    created_at: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class CustomTemplateUse:
    """What a stack form takes from a template: its stored text and variables."""

    id: int
    title: str
    kind: TemplateKind
    compose_file: str
    variables: tuple[TemplateVariable, ...]


@dataclass(frozen=True, slots=True)
class TemplateDraft:
    """The template form's starting values taken from a stack; nothing is stored."""

    title: str
    description: str
    kind: TemplateKind
    compose_file: str
    variables: tuple[TemplateVariable, ...]


@dataclass(frozen=True, slots=True)
class StackDraftInput:
    """A stack's Compose text and variables as stored; a secret carries no value."""

    compose_file: str
    variables: tuple[StoredVariable, ...]


class StackDraftSource(Protocol):
    """Reads a stack for a caller who holds read on it."""

    async def read(
        self, actor: Principal, environment_id: int, name: str, kind: TemplateKind
    ) -> StackDraftInput:
        """Return the stack; ResourceNotFound for a missing or hidden one."""
        ...


class RepositoryStackDrafts:
    """Reads Compose and Swarm stacks through the stack services' own read checks."""

    def __init__(
        self, queries: StackQueryService, planner: SwarmStackPlanner, stacks: StackRepository
    ) -> None:
        self._queries = queries
        self._planner = planner
        self._stacks = stacks

    async def read(
        self, actor: Principal, environment_id: int, name: str, kind: TemplateKind
    ) -> StackDraftInput:
        """Return the stack's file and variables; ResourceNotFound unless the caller may read it."""
        if kind == "compose":
            row = await self._queries.require_stack(actor, environment_id, name, "read")
        else:
            row = await self._planner.require_stack(actor, environment_id, name, "read")
        return StackDraftInput(row.compose_file, tuple(await self._stacks.variables(row.id)))


@dataclass(frozen=True, slots=True)
class _Plan:
    title: str
    description: str
    compose_file: str
    variables: tuple[TemplateVariable, ...]


@contextmanager
def named_reasons() -> Iterator[None]:
    try:
        yield
    except TemplateRejected as error:
        current_audit().reason = error.reason
        raise


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _title_problem(title: str) -> str | None:
    if not title:
        return "Enter a title."
    if len(title) > TITLE_MAX:
        return f"The title is at most {TITLE_MAX} characters."
    if any(unicodedata.category(char) in HIDDEN_CATEGORIES for char in title):
        return "The title may not contain control characters."
    return None


def _description_problem(description: str) -> str | None:
    if len(description) > DESCRIPTION_MAX:
        return f"The description is at most {DESCRIPTION_MAX} characters."
    for char in description:
        category = unicodedata.category(char)
        if category == "Cs" or (category == "Cc" and char not in _DESCRIPTION_CONTROLS):
            return "The description may not contain control characters."
    return None


def _variables_of(
    inputs: Sequence[VariableInput], problems: dict[str, str]
) -> tuple[TemplateVariable, ...]:
    kept = [item for item in inputs if not item.remove]
    try:
        check_variables(kept)
    except ComposeDocumentRejected as rejected:
        problems.update(rejected.fields)
        return ()
    found: list[TemplateVariable] = []
    for item in kept:
        if item.secret and item.value:
            problems.setdefault(f"variable-{item.row}-value", SECRET_DEFAULT)
        found.append(
            TemplateVariable(item.name, None if item.secret else item.value or "", item.secret)
        )
    return tuple(found)


def template_detail(
    title: str, kind: str, compose_file: str, variables: Sequence[TemplateVariable]
) -> dict[str, str | int | bool | None]:
    return {
        "title": title,
        "kind": kind,
        "compose_digest": _digest(compose_file),
        "variables": len(variables),
    }


class CustomTemplateService:
    """Applies custom template rules; every method takes the acting principal and decides itself."""

    def __init__(
        self,
        db: Session,
        clock: Clock,
        activity: ActivityRecorder,
        *,
        drafts: StackDraftSource | None = None,
    ) -> None:
        self._db = db
        self._activity = activity
        self._drafts = drafts
        self._templates = CustomTemplateRepository(db, clock)

    async def get(self, actor: Principal, template_id: int) -> CustomTemplateView:
        """Return a template the actor may see; ResourceNotFound for any other."""
        return self._view(actor, await self._visible(actor, template_id))

    async def page(
        self,
        actor: Principal,
        *,
        q: str | None = None,
        kind: TemplateKind | None = None,
        cursor: str | None = None,
        limit: int = DEFAULT_PAGE_SIZE,
    ) -> Page[CustomTemplateView]:
        """Return one page of the templates the actor may see, by title."""
        if not 1 <= limit <= MAX_PAGE_SIZE:
            raise ValueError("limit is out of range")
        text = (q or "").strip()
        if len(text) > QUERY_MAX:
            raise ValidationFailed({"q": f"The search is at most {QUERY_MAX} characters."})
        if kind is not None and kind not in KINDS:
            raise ValidationFailed({"kind": KIND_TEXT})
        found = await self._templates.page(
            user_id=actor.user_id,
            administrator=actor.is_administrator,
            q=text or None,
            kind=kind,
            offset=_offset_of(cursor),
            limit=limit,
        )
        return Page(
            [self._view(actor, item) for item in found.items],
            None if found.next_offset is None else str(found.next_offset),
        )

    async def get_for_use(self, actor: Principal, ref_text: str) -> CustomTemplateUse | None:
        """Resolve `custom:<id>` under the actor; None for any other text or an unseen template."""
        ref = parse_custom_template_ref(ref_text)
        if ref is None:
            return None
        row = await self._templates.get(ref.id)
        if row is None or not self._may_see(actor, row):
            return None
        return CustomTemplateUse(row.id, row.title, row.kind, row.compose_file, row.variables)

    async def draft_from_stack(
        self, actor: Principal, environment_id: int, name: str, kind: TemplateKind
    ) -> TemplateDraft:
        """Return the form's values from a stack the actor may read; stores nothing.

        Non-secret variables keep their values as defaults, secret ones come as names with no
        default, and companion files and any Git source are not carried.
        """
        if self._drafts is None or kind not in KINDS:
            raise ResourceNotFound("not found")
        stack = await self._drafts.read(actor, environment_id, name, kind)
        variables = tuple(
            TemplateVariable(
                each.name, None if each.is_secret else each.value or "", each.is_secret
            )
            for each in stack.variables
        )
        return TemplateDraft(name, "", kind, stack.compose_file, variables)

    @audited(action="custom_template_created", target_type=TARGET_TYPE)
    async def create(
        self,
        actor: Principal,
        *,
        title: str,
        description: str,
        kind: TemplateKind,
        compose_file: str,
        variables: Sequence[VariableInput],
        from_stack: bool = False,
    ) -> int:
        """Store a new unshared template owned by the actor and return its id."""
        audit = current_audit()
        with named_reasons():
            plan = await plan_template(title, description, kind, compose_file, variables)
            async with self._db.transaction():
                try:
                    stored = await self._templates.insert(
                        title=plan.title,
                        description=plan.description,
                        kind=kind,
                        compose_file=plan.compose_file,
                        variables=plan.variables,
                        owner_user_id=actor.user_id,
                    )
                except TooManyTemplatesError:
                    raise TemplateRejected({"form": TOO_MANY}, "too_many") from None
                audit.target_id = str(stored.id)
                audit.detail.update(
                    template_detail(plan.title, kind, plan.compose_file, plan.variables)
                )
                audit.detail["source"] = "local"
                if from_stack:
                    audit.detail["from_stack"] = True
        return stored.id

    @audited(
        action="custom_template_updated",
        target_type=TARGET_TYPE,
        target_id=lambda a: str(a["template_id"]),
    )
    async def update(
        self,
        actor: Principal,
        template_id: int,
        *,
        title: str,
        description: str,
        compose_file: str,
        variables: Sequence[VariableInput],
        expected_updated_at: str,
    ) -> bool:
        """Change a template the actor may edit if it is unchanged since the form was loaded.

        The kind never changes. A Git template's Compose file cannot be changed here. False when
        nothing differs.
        """
        audit = current_audit()
        with named_reasons():
            stored = await self._editable(actor, template_id)
            if stored.updated_at != expected_updated_at:
                raise TemplateRejected({"form": CHANGED_SINCE_REVIEW}, "changed_since_review")
            plan = await plan_template(title, description, stored.kind, compose_file, variables)
            if stored.is_git and plan.compose_file != stored.compose_file:
                raise TemplateRejected({COMPOSE_FIELD: GIT_MANAGED}, "git_managed")
            if (
                plan.title,
                plan.description,
                plan.compose_file,
                plan.variables,
            ) == (stored.title, stored.description, stored.compose_file, stored.variables):
                audit.unchanged()
                return False
            async with self._db.transaction():
                if not await self._templates.update(
                    template_id,
                    title=plan.title,
                    description=plan.description,
                    compose_file=plan.compose_file,
                    variables=plan.variables,
                    expected_updated_at=expected_updated_at,
                ):
                    await self._visible(actor, template_id)
                    raise TemplateRejected({"form": CHANGED_SINCE_REVIEW}, "changed_since_review")
                audit.detail.update(
                    template_detail(plan.title, stored.kind, plan.compose_file, plan.variables)
                )
        return True

    @audited(
        action="custom_template_shared",
        target_type=TARGET_TYPE,
        target_id=lambda a: str(a["template_id"]),
    )
    async def set_shared(self, actor: Principal, template_id: int, *, shared: bool) -> None:
        """Share a template with every user, or stop sharing it; administrators only."""
        audit = current_audit()
        stored = await self._visible(actor, template_id)
        require_administrator(actor)
        audit.detail.update(
            template_detail(stored.title, stored.kind, stored.compose_file, stored.variables)
        )
        audit.detail["shared"] = shared
        if stored.shared == shared:
            audit.unchanged()
            return
        async with self._db.transaction():
            if not await self._templates.set_shared(template_id, shared=shared):
                raise ResourceNotFound("not found")

    @audited(
        action="custom_template_deleted",
        target_type=TARGET_TYPE,
        target_id=lambda a: str(a["template_id"]),
    )
    async def delete(self, actor: Principal, template_id: int, *, expected_title: str) -> None:
        """Delete a template the actor may edit, only while its title is the one reviewed."""
        audit = current_audit()
        with named_reasons():
            stored = await self._editable(actor, template_id)
            audit.detail.update(
                template_detail(stored.title, stored.kind, stored.compose_file, stored.variables)
            )
            audit.detail["source"] = "git" if stored.is_git else "local"
            async with self._db.transaction():
                if not await self._templates.delete(template_id, title=expected_title):
                    await self._visible(actor, template_id)
                    raise TemplateRejected({"form": DELETE_CHANGED}, "changed_since_review")

    def _may_see(self, actor: Principal, stored: StoredCustomTemplate) -> bool:
        return stored.is_visible_to(actor.user_id, administrator=actor.is_administrator)

    def _may_edit(self, actor: Principal, stored: StoredCustomTemplate) -> bool:
        return actor.is_administrator or stored.owner_user_id == actor.user_id

    async def _visible(self, actor: Principal, template_id: int) -> StoredCustomTemplate:
        stored = await self._templates.get(template_id)
        if stored is None or not self._may_see(actor, stored):
            raise ResourceNotFound("not found")
        return stored

    async def _editable(self, actor: Principal, template_id: int) -> StoredCustomTemplate:
        stored = await self._visible(actor, template_id)
        if not self._may_edit(actor, stored):
            raise PermissionDenied("only the owner or an administrator may change a template")
        return stored

    def _view(self, actor: Principal, stored: StoredCustomTemplate) -> CustomTemplateView:
        return CustomTemplateView(
            id=stored.id,
            title=stored.title,
            description=stored.description,
            kind=stored.kind,
            compose_file=stored.compose_file,
            variables=stored.variables,
            shared=stored.shared,
            is_git=stored.is_git,
            is_owner=stored.owner_user_id == actor.user_id,
            can_edit=self._may_edit(actor, stored),
            can_share=actor.is_administrator,
            created_at=stored.created_at,
            updated_at=stored.updated_at,
        )


def _offset_of(cursor: str | None) -> int:
    if cursor is None:
        return 0
    if not cursor.isascii() or not cursor.isdigit() or len(cursor) > len(str(MAX_PAGE_SIZE * 1000)):
        raise ValidationFailed({"cursor": CURSOR_TEXT})
    return int(cursor)


async def plan_template(
    title: str,
    description: str,
    kind: TemplateKind,
    compose_file: str,
    variables: Sequence[VariableInput],
) -> _Plan:
    problems: dict[str, str] = {}
    reason = "invalid"
    path: str | None = None
    lines: Mapping[str, int] = {}
    cleaned_title = title.strip()
    for field, problem in (
        ("title", _title_problem(cleaned_title)),
        ("description", _description_problem(description)),
        ("kind", None if kind in KINDS else KIND_TEXT),
    ):
        if problem is not None:
            problems[field] = problem
    found = _variables_of(variables, problems)
    text = ""
    try:
        text = decode_compose(compose_file.encode("utf-8", "surrogatepass"))
        if kind in KINDS:
            await asyncio.to_thread(precheck, text, kind=kind)
    except ComposeDocumentRejected as rejected:
        if not problems:
            reason = "refused_construct" if rejected.reason == "refused_construct" else "invalid"
            path, lines = rejected.path, rejected.lines
        problems.update(rejected.fields)
    if problems:
        raise TemplateRejected(problems, reason, path=path, lines=lines)
    return _Plan(cleaned_title, description, text, found)
