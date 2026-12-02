"""Repository for custom stack templates: the only writer of custom_template."""

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Literal, cast

from app.db.repositories.base import like_prefix
from app.db.repositories.clocked import ClockedRepository
from app.db.repositories.errors import RepositoryError, constraints_as_domain_errors
from app.db.repositories.pagination import validate_limit

__all__ = [
    "MAX_PER_INSTANCE",
    "MAX_PER_OWNER",
    "CustomTemplateRepository",
    "OffsetPage",
    "StoredCustomTemplate",
    "TemplateKind",
    "TemplateVariable",
    "TooManyTemplatesError",
]

TemplateKind = Literal["compose", "swarm"]

MAX_PER_OWNER: Final = 100
MAX_PER_INSTANCE: Final = 1000

_SELECT = (
    "SELECT t.id, t.title, t.description, t.kind, t.compose_file, t.variables, "
    "t.owner_user_id, t.shared, t.created_at, t.updated_at, "
    "EXISTS (SELECT 1 FROM custom_template_git_source g WHERE g.template_id = t.id) AS is_git "
    "FROM custom_template t"
)
_VISIBLE = "(:administrator OR t.shared = 1 OR t.owner_user_id = :user_id)"


class TooManyTemplatesError(RepositoryError):
    """Raised when an insert would pass the per-owner or the per-instance cap."""


@dataclass(frozen=True, slots=True)
class TemplateVariable:
    """One variable of a template; a secret entry has no default."""

    name: str
    default: str | None
    secret: bool

    def __post_init__(self) -> None:
        if self.secret and self.default is not None:
            raise ValueError("a secret variable has no default")


@dataclass(frozen=True, slots=True)
class StoredCustomTemplate:
    """A template as stored; is_git is true when a Git source row exists for it."""

    id: int
    title: str
    description: str
    kind: TemplateKind
    compose_file: str
    variables: tuple[TemplateVariable, ...]
    owner_user_id: int | None
    shared: bool
    is_git: bool
    created_at: str
    updated_at: str

    def is_visible_to(self, user_id: int, *, administrator: bool) -> bool:
        """Report whether the user may see the template: an administrator, the owner, or shared."""
        return administrator or self.shared or self.owner_user_id == user_id


@dataclass(frozen=True, slots=True)
class OffsetPage[T]:
    """A bounded slice of results; next_offset is None on the last page."""

    items: list[T]
    next_offset: int | None


def _variables_json(variables: Sequence[TemplateVariable]) -> str:
    return json.dumps(
        [{"name": v.name, "default": v.default, "secret": v.secret} for v in variables],
        separators=(",", ":"),
    )


def _variables_from(text: str) -> tuple[TemplateVariable, ...]:
    return tuple(
        TemplateVariable(str(entry["name"]), entry["default"], bool(entry["secret"]))
        for entry in json.loads(text)
    )


class CustomTemplateRepository(ClockedRepository[StoredCustomTemplate]):
    """Reads and writes custom templates.

    Per-entry grammar of the variables, the 8 KiB limit per default and the 64 KiB total are the
    caller's to enforce; the table bounds only their count and the JSON size.
    """

    def _map_row(self, row: sqlite3.Row) -> StoredCustomTemplate:
        return StoredCustomTemplate(
            id=int(row["id"]),
            title=str(row["title"]),
            description=str(row["description"]),
            kind=cast(TemplateKind, row["kind"]),
            compose_file=str(row["compose_file"]),
            variables=_variables_from(str(row["variables"])),
            owner_user_id=row["owner_user_id"],
            shared=bool(row["shared"]),
            is_git=bool(row["is_git"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    async def get(self, template_id: int) -> StoredCustomTemplate | None:
        """Fetch a template by id, whoever may see it; the caller checks is_visible_to."""
        return await self._one(f"{_SELECT} WHERE t.id = ?", (template_id,))

    async def page(
        self,
        *,
        user_id: int,
        administrator: bool,
        q: str | None = None,
        kind: TemplateKind | None = None,
        offset: int = 0,
        limit: int,
    ) -> OffsetPage[StoredCustomTemplate]:
        """List the templates the user may see, by title, filtered by a text and a kind.

        q matches the title or the description, ignoring ASCII case.
        """
        validate_limit(limit)
        if offset < 0:
            raise ValueError("offset must not be negative")
        conditions = [_VISIBLE]
        params: dict[str, object] = {"administrator": int(administrator), "user_id": user_id}
        if q:
            conditions.append("(t.title LIKE :q ESCAPE '\\' OR t.description LIKE :q ESCAPE '\\')")
            params["q"] = "%" + like_prefix(q)
        if kind is not None:
            conditions.append("t.kind = :kind")
            params["kind"] = kind
        params.update(limit=limit + 1, offset=offset)
        rows = await self._session.fetch_limited(
            f"{_SELECT} WHERE {' AND '.join(conditions)} "
            "ORDER BY t.title COLLATE NOCASE, t.id LIMIT :limit OFFSET :offset",
            params,
            limit=limit + 1,
        )
        items = [self._map_row(row) for row in rows[:limit]]
        return OffsetPage(items, offset + limit if len(rows) > limit else None)

    async def count_for_owner(self, owner_user_id: int) -> int:
        """Count the templates a user owns."""
        row = await self._session.fetch_one(
            "SELECT count(*) AS total FROM custom_template WHERE owner_user_id = ?",
            (owner_user_id,),
        )
        assert row is not None
        return int(row["total"])

    async def count_all(self) -> int:
        """Count every template."""
        row = await self._session.fetch_one("SELECT count(*) AS total FROM custom_template")
        assert row is not None
        return int(row["total"])

    async def insert(
        self,
        *,
        title: str,
        description: str,
        kind: TemplateKind,
        compose_file: str,
        variables: Sequence[TemplateVariable],
        owner_user_id: int,
    ) -> StoredCustomTemplate:
        """Insert an unshared template unless an owner or instance cap is reached.

        TooManyTemplatesError past MAX_PER_OWNER or MAX_PER_INSTANCE, counted in the statement.
        MissingReferenceError if the owner does not exist.
        """
        now = self._now()
        with constraints_as_domain_errors("custom template"):
            result = await self._execute(
                "INSERT INTO custom_template (title, description, kind, compose_file, variables, "
                "owner_user_id, shared, created_at, updated_at) "
                "SELECT ?, ?, ?, ?, ?, ?, 0, ?, ? "
                "WHERE (SELECT count(*) FROM custom_template WHERE owner_user_id = ?) < ? "
                "AND (SELECT count(*) FROM custom_template) < ?",
                (
                    title,
                    description,
                    kind,
                    compose_file,
                    _variables_json(variables),
                    owner_user_id,
                    now,
                    now,
                    owner_user_id,
                    MAX_PER_OWNER,
                    MAX_PER_INSTANCE,
                ),
            )
        if result.rowcount == 0:
            raise TooManyTemplatesError("a template cap has been reached")
        return await self._created(result, self.get)

    async def update(
        self,
        template_id: int,
        *,
        title: str,
        description: str,
        compose_file: str,
        variables: Sequence[TemplateVariable],
        expected_updated_at: str | None = None,
    ) -> bool:
        """Change a template's content and stamp it; the kind, owner and sharing stay.

        With expected_updated_at the change applies only if the row still carries that stamp.
        False if no row matched.
        """
        sql = (
            "UPDATE custom_template SET title = ?, description = ?, compose_file = ?, "
            "variables = ?, updated_at = ? WHERE id = ?"
        )
        params: list[object] = [
            title,
            description,
            compose_file,
            _variables_json(variables),
            self._now(),
            template_id,
        ]
        if expected_updated_at is not None:
            sql += " AND updated_at = ?"
            params.append(expected_updated_at)
        return (await self._execute(sql, params)).rowcount > 0

    async def set_shared(self, template_id: int, *, shared: bool) -> bool:
        """Share a template with every user or stop sharing it; updated_at is left alone.

        False if the template is gone.
        """
        result = await self._execute(
            "UPDATE custom_template SET shared = ? WHERE id = ?", (int(shared), template_id)
        )
        return result.rowcount > 0

    async def delete(self, template_id: int, *, title: str) -> bool:
        """Delete a template only if its title is exactly this, byte for byte.

        False if the template is gone or its title differs. Its Git source goes with it.
        """
        result = await self._execute(
            "DELETE FROM custom_template WHERE id = ? AND title = ? COLLATE BINARY",
            (template_id, title),
        )
        return result.rowcount > 0
