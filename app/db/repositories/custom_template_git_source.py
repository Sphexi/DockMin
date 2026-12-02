"""Repository for the Git source of a custom template: the only writer of its table."""

import sqlite3
from dataclasses import dataclass

from app.crypto.registry import TEMPLATE_GIT_SOURCE_DERIVED_SECRET, TEMPLATE_GIT_SOURCE_SECRET
from app.db.repositories.encrypted import EncryptedStr
from app.db.repositories.stack_git_source import (
    GitSourceRepository,
    StoredGitSource,
    check_code,
)

__all__ = ["CustomTemplateGitSourceRepository", "StoredTemplateGitSource"]

_SECRET = EncryptedStr(TEMPLATE_GIT_SOURCE_SECRET)
_DERIVED = EncryptedStr(TEMPLATE_GIT_SOURCE_DERIVED_SECRET)


@dataclass(frozen=True, slots=True)
class StoredTemplateGitSource(StoredGitSource):
    """The source of one template."""

    @property
    def template_id(self) -> int:
        """Return the template this source belongs to."""
        return self.owner_id


class CustomTemplateGitSourceRepository(GitSourceRepository[StoredTemplateGitSource]):
    """Reads and writes the Git source of each template."""

    _secret_columns = (_SECRET, _DERIVED)
    _table = "custom_template_git_source"
    _owner_column = "template_id"
    _entity = "template git source"
    _secret = _SECRET
    _derived = _DERIVED
    _columns = (
        "id, template_id, repository_url, ref_kind, ref_name, compose_path, username, "
        "secret_kind, secret_ciphertext, derived_secret_ciphertext, derived_secret_expires_at, "
        "derived_secret_refreshed_at, stored_commit, last_checked_at, last_check_code, "
        "created_at, updated_at"
    )

    def _map_row(self, row: sqlite3.Row) -> StoredTemplateGitSource:
        return StoredTemplateGitSource(**self._common(row))

    async def record_check(self, template_id: int, *, code: str | None) -> bool:
        """Record a check of the remote: None for success, else the reason code of the failure.

        The row's updated_at is left alone.
        """
        result = await self._execute(
            "UPDATE custom_template_git_source SET last_checked_at = ?, last_check_code = ? "
            "WHERE template_id = ?",
            (self._now(), check_code(code), template_id),
        )
        return result.rowcount > 0
