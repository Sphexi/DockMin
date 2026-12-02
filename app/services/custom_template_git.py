"""Custom templates sourced from a Git repository: create, refresh, edit the source, detach."""

import ssl
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from app.auth.errors import ResourceNotFound
from app.auth.principal import Principal
from app.auth.services import AuthRuntime
from app.crypto.vault import Vault
from app.db.engine import Session
from app.db.repositories.clocked import Clock
from app.db.repositories.custom_template import (
    CustomTemplateRepository,
    StoredCustomTemplate,
    TemplateKind,
    TooManyTemplatesError,
)
from app.db.repositories.custom_template_git_source import (
    CustomTemplateGitSourceRepository,
    StoredTemplateGitSource,
)
from app.db.repositories.registry_credential import SecretUnreadableError
from app.db.repositories.stack_git_source import KEEP_TOKEN, GitSourceFields, RefKind
from app.git_remote.errors import GitCode, GitFailure
from app.git_remote.spec import GitSourceSpec
from app.services.activity import ActivityRecorder, audited, current_audit
from app.services.custom_templates import (
    CHANGED_SINCE_REVIEW,
    DELETE_CHANGED,
    TARGET_TYPE,
    TOO_MANY,
    TemplateRejected,
    named_reasons,
    plan_template,
    template_detail,
)
from app.services.git_snapshot import GitSnapshots
from app.services.git_source import GIT_MESSAGES, GitSourceForm
from app.services.git_sync import GitSlots, LazyGitSnapshots
from app.services.stack_document import ComposeDocumentRejected, VariableInput

__all__ = [
    "CustomTemplateGitService",
    "TemplateGitSourceView",
    "build_custom_template_git",
]

UNREADABLE_TOKEN: Final = "The stored token cannot be read. Enter a new one."
UNREADABLE_REASON: Final = "credential_unreadable"
_FIELD_OF: Final[Mapping[str, str]] = {
    "git_not_https": "repository_url",
    "git_userinfo_refused": "repository_url",
    "git_address_refused": "repository_url",
    "git_repository_not_found": "repository_url",
    "git_auth_failed": "token",
    "git_ref_not_found": "ref",
    "git_commit_not_fetchable": "ref",
    "git_path_not_found": "compose_path",
    "git_not_a_file": "compose_path",
    "git_symlink_refused": "compose_path",
    "git_submodule_refused": "compose_path",
    "git_lfs_refused": "compose_path",
    "git_file_too_large": "compose_path",
}


@dataclass(frozen=True, slots=True)
class TemplateGitSourceView:
    """A template's source as shown to its owner or an administrator; the token is never in it."""

    template_id: int
    repository_url: str
    ref_kind: RefKind
    ref: str
    compose_path: str
    username: str | None
    has_token: bool
    stored_commit: str | None
    last_checked_at: str | None
    last_check_code: str | None
    updated_at: str


def _spec(
    url: str, kind: RefKind, ref: str, username: str | None, token: str | None
) -> GitSourceSpec:
    return GitSourceSpec(
        url=url,
        ref_kind=kind,
        ref=ref,
        username=username if token is not None else None,
        token=token,
    )


def _git_rejection(failure: GitFailure) -> TemplateRejected:
    code: GitCode = failure.code
    field = _FIELD_OF.get(code, "form")
    return TemplateRejected({field: GIT_MESSAGES[code]}, code)


def _document_rejection(rejected: ComposeDocumentRejected) -> TemplateRejected:
    reason = "refused_construct" if rejected.reason == "refused_construct" else "invalid"
    return TemplateRejected(dict(rejected.fields), reason, path=rejected.path, lines=rejected.lines)


def _source_detail(
    source: StoredTemplateGitSource | GitSourceForm,
) -> dict[str, str | int | bool | None]:
    url = source.repository_url
    return {"repository": url, "ref_kind": source.ref_kind, "ref": source.ref}


class CustomTemplateGitService:
    """Applies the rules of Git-sourced templates; the repository is contacted only here.

    Opening, listing and using a template never reach this class. Fetches run outside any
    transaction, and only create and refresh fetch.
    """

    def __init__(
        self,
        db: Session,
        vault: Vault,
        clock: Clock,
        activity: ActivityRecorder,
        snapshots: GitSnapshots,
    ) -> None:
        self._db = db
        self._activity = activity
        self._snapshots = snapshots
        self._templates = CustomTemplateRepository(db, clock)
        self._sources = CustomTemplateGitSourceRepository(db, vault, clock)

    @audited(action="custom_template_created", target_type=TARGET_TYPE)
    async def create_from_git(
        self,
        actor: Principal,
        *,
        title: str,
        description: str,
        kind: TemplateKind,
        form: GitSourceForm,
        variables: Sequence[VariableInput],
    ) -> int:
        """Fetch the Compose file, then store the template and its source in one transaction."""
        audit = current_audit()
        audit.detail.update({"title": title.strip(), "kind": kind, "source": "git"})
        audit.detail.update(_source_detail(form))
        audit.detail["compose_path"] = form.compose_path
        with named_reasons():
            if kind not in ("compose", "swarm"):
                await plan_template(title, description, kind, "", variables)
            spec = _spec(form.repository_url, form.ref_kind, form.ref, form.username, form.token)
            try:
                commit, text = await self._snapshots.compose_only(
                    spec, user_id=actor.user_id, compose_path=form.compose_path, kind=kind
                )
            except GitFailure as failure:
                raise _git_rejection(failure) from None
            except ComposeDocumentRejected as rejected:
                raise _document_rejection(rejected) from None
            plan = await plan_template(title, description, kind, text, variables)
            fields = GitSourceFields(
                repository_url=form.repository_url,
                ref_kind=form.ref_kind,
                ref=form.ref,
                compose_path=form.compose_path,
                username=form.username,
            )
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
                await self._sources.insert(stored.id, fields, token=form.token)
                await self._sources.record_store(stored.id, commit=commit)
                await self._sources.record_check(stored.id, code=None)
                audit.target_id = str(stored.id)
                audit.detail.update(
                    template_detail(plan.title, kind, plan.compose_file, plan.variables)
                )
                audit.detail["commit"] = commit
        return stored.id

    @audited(
        action="custom_template_refreshed",
        target_type=TARGET_TYPE,
        target_id=lambda a: str(a["template_id"]),
    )
    async def refresh_from_git(
        self, actor: Principal, template_id: int, *, expected_commit: str
    ) -> bool:
        """Replace the stored Compose file with the repository's current one.

        Bound to the commit the page showed. False, with no activity row, when nothing differs.
        """
        audit = current_audit()
        with named_reasons():
            stored, source = await self._managed(actor, template_id)
            audit.detail.update({"title": stored.title, "repository": source.repository_url})
            audit.detail.update({"ref_kind": source.ref_kind, "ref": source.ref})
            if (source.stored_commit or "") != expected_commit:
                raise TemplateRejected({"form": CHANGED_SINCE_REVIEW}, "changed_since_review")
            token = await self._open(source)
            spec = _spec(source.repository_url, source.ref_kind, source.ref, source.username, token)
            try:
                commit, text = await self._snapshots.compose_only(
                    spec, user_id=actor.user_id, compose_path=source.compose_path, kind=stored.kind
                )
            except GitFailure as failure:
                await self._sources.record_check(template_id, code=failure.code)
                raise _git_rejection(failure) from None
            except ComposeDocumentRejected as rejected:
                refused = _document_rejection(rejected)
                await self._sources.record_check(template_id, code=refused.reason)
                raise refused from None
            audit.detail["commit_before"] = source.stored_commit
            audit.detail["commit_after"] = commit
            audit.detail["compose_digest"] = template_detail(stored.title, stored.kind, text, ())[
                "compose_digest"
            ]
            if commit == source.stored_commit and text == stored.compose_file:
                audit.unchanged()
                await self._write_check(template_id, None)
                return False
            await self._write_check(template_id, None, stored=stored, commit=commit, text=text)
        return True

    @audited(
        action="custom_template_git_source_updated",
        target_type=TARGET_TYPE,
        target_id=lambda a: str(a["template_id"]),
    )
    async def update_source(
        self,
        actor: Principal,
        template_id: int,
        *,
        form: GitSourceForm,
        expected_updated_at: str,
    ) -> bool:
        """Change the source without fetching; the next refresh applies it.

        A changed repository address drops the stored token unless the form carries a new one.
        A user name left blank while the token is kept stays as it was. False when nothing differs.
        """
        audit = current_audit()
        with named_reasons():
            stored, source = await self._managed(actor, template_id)
            audit.detail["title"] = stored.title
            if source.updated_at != expected_updated_at:
                raise TemplateRejected({"form": CHANGED_SINCE_REVIEW}, "changed_since_review")
            address_changed = source.repository_url != form.repository_url
            replaced = form.token is not None
            cleared = address_changed and not replaced and source.has_token
            token = form.token if replaced else (None if address_changed else KEEP_TOKEN)
            username = form.username
            if token is KEEP_TOKEN and username is None:
                username = source.username
            changes = [
                name
                for name, old, new in (
                    ("repository", source.repository_url, form.repository_url),
                    ("ref_kind", source.ref_kind, form.ref_kind),
                    ("ref", source.ref, form.ref),
                    ("compose_path", source.compose_path, form.compose_path),
                    ("username", source.username, username),
                )
                if old != new
            ]
            audit.detail.update(_source_detail(form))
            audit.detail["compose_path"] = form.compose_path
            audit.detail["changed"] = ",".join(changes)
            audit.detail["credential_changed"] = replaced
            audit.detail["credential_cleared"] = cleared
            if source.ref_kind != form.ref_kind:
                audit.detail["ref_kind_before"] = source.ref_kind
            if source.ref != form.ref:
                audit.detail["ref_before"] = source.ref
            if not changes and not replaced and not cleared:
                audit.unchanged()
                return False
            fields = GitSourceFields(
                repository_url=form.repository_url,
                ref_kind=form.ref_kind,
                ref=form.ref,
                compose_path=form.compose_path,
                username=username,
            )
            async with self._db.transaction():
                if not await self._sources.update(
                    template_id, fields, token=token, expected_updated_at=expected_updated_at
                ):
                    raise TemplateRejected({"form": CHANGED_SINCE_REVIEW}, "changed_since_review")
        return True

    @audited(
        action="custom_template_git_source_removed",
        target_type=TARGET_TYPE,
        target_id=lambda a: str(a["template_id"]),
    )
    async def detach(self, actor: Principal, template_id: int, *, expected_title: str) -> None:
        """Delete the source; the template keeps its text and becomes editable."""
        audit = current_audit()
        with named_reasons():
            stored, source = await self._managed(actor, template_id)
            audit.detail.update(
                {
                    "title": stored.title,
                    "repository": source.repository_url,
                    "stored_commit": source.stored_commit,
                }
            )
            if stored.title != expected_title:
                raise TemplateRejected({"form": DELETE_CHANGED}, "changed_since_review")
            async with self._db.transaction():
                if not await self._sources.delete(template_id):
                    raise ResourceNotFound("not found")

    async def source_view(self, actor: Principal, template_id: int) -> TemplateGitSourceView | None:
        """Return the source for the owner or an administrator; None for anyone else or no source.

        ResourceNotFound for a template the actor may not see.
        """
        stored = await self._templates.get(template_id)
        if stored is None or not stored.is_visible_to(
            actor.user_id, administrator=actor.is_administrator
        ):
            raise ResourceNotFound("not found")
        if not _may_manage(actor, stored):
            return None
        source = await self._sources.get(template_id)
        if source is None:
            return None
        return TemplateGitSourceView(
            template_id=template_id,
            repository_url=source.repository_url,
            ref_kind=source.ref_kind,
            ref=source.ref,
            compose_path=source.compose_path,
            username=source.username,
            has_token=source.has_token,
            stored_commit=source.stored_commit,
            last_checked_at=source.last_checked_at,
            last_check_code=source.last_check_code,
            updated_at=source.updated_at,
        )

    async def _managed(
        self, actor: Principal, template_id: int
    ) -> tuple[StoredCustomTemplate, StoredTemplateGitSource]:
        stored = await self._templates.get(template_id)
        if stored is None or not _may_manage(actor, stored):
            raise ResourceNotFound("not found")
        source = await self._sources.get(template_id)
        if source is None:
            raise ResourceNotFound("not found")
        return stored, source

    async def _open(self, source: StoredTemplateGitSource) -> str | None:
        try:
            return self._sources.open_credential(source)
        except SecretUnreadableError:
            await self._sources.record_check(source.template_id, code=UNREADABLE_REASON)
            raise TemplateRejected({"token": UNREADABLE_TOKEN}, UNREADABLE_REASON) from None

    async def _write_check(
        self,
        template_id: int,
        code: str | None,
        *,
        stored: StoredCustomTemplate | None = None,
        commit: str | None = None,
        text: str | None = None,
    ) -> None:
        async with self._db.transaction():
            if stored is not None and commit is not None and text is not None:
                if not await self._templates.update(
                    template_id,
                    title=stored.title,
                    description=stored.description,
                    compose_file=text,
                    variables=stored.variables,
                    expected_updated_at=stored.updated_at,
                ):
                    raise TemplateRejected({"form": CHANGED_SINCE_REVIEW}, "changed_since_review")
                await self._sources.record_store(template_id, commit=commit)
            await self._sources.record_check(template_id, code=code)


def _may_manage(actor: Principal, stored: StoredCustomTemplate) -> bool:
    return actor.is_administrator or stored.owner_user_id == actor.user_id


def build_custom_template_git(
    db: Session,
    runtime: AuthRuntime,
    vault: Vault,
    activity: ActivityRecorder,
    slots: GitSlots,
    trust: ssl.SSLContext | None = None,
) -> CustomTemplateGitService:
    """Wire the service around a session; the system trust store verifies unless trust is given."""
    snapshots = LazyGitSnapshots(slots, trust=trust)
    return CustomTemplateGitService(db, vault, runtime.clock, activity, snapshots)
