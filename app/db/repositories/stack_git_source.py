"""Repository for the Git source of a stack: the only writer of stack_git_source."""

import re
import sqlite3
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, ClassVar, Final, Literal, cast

from app.crypto.envelope import DecryptionError
from app.crypto.registry import STACK_GIT_SOURCE_DERIVED_SECRET, STACK_GIT_SOURCE_SECRET
from app.db.engine import DatabaseError
from app.db.repositories.encrypted import EncryptedStr, SecretRepository
from app.db.repositories.errors import constraints_as_domain_errors
from app.db.repositories.registry_credential import SecretUnreadableError

__all__ = [
    "KEEP_TOKEN",
    "GitSourceFields",
    "GitSourceRepository",
    "KeepToken",
    "RefKind",
    "SecretKind",
    "StackGitSourceRepository",
    "StoredGitSource",
    "StoredStackGitSource",
    "check_code",
]

RefKind = Literal["branch", "tag", "commit"]
SecretKind = Literal["none", "static", "derived"]

_COMMIT: Final = re.compile(r"[0-9a-f]{40}")
_CHECK_CODE: Final = re.compile(r"[a-z_]{1,64}")
_SECRET = EncryptedStr(STACK_GIT_SOURCE_SECRET)
_DERIVED = EncryptedStr(STACK_GIT_SOURCE_DERIVED_SECRET)
_COMMON_COLUMNS = (
    "id, repository_url, ref_kind, ref_name, compose_path, username, secret_kind, "
    "secret_ciphertext, derived_secret_ciphertext, derived_secret_expires_at, "
    "derived_secret_refreshed_at, stored_commit, last_checked_at, last_check_code, "
    "created_at, updated_at"
)


class KeepToken(Enum):
    """The marker that an update leaves the stored token as it is."""

    KEEP = "keep"


KEEP_TOKEN: Final = KeepToken.KEEP


@dataclass(frozen=True, slots=True)
class GitSourceFields:
    """The columns an operator edits; a username is stored only alongside a token."""

    repository_url: str
    ref_kind: RefKind
    ref: str
    compose_path: str
    username: str | None = field(repr=False)


@dataclass(frozen=True, slots=True)
class StoredGitSource:
    """A source as stored; the secrets are present only as ciphertext."""

    id: int
    owner_id: int
    repository_url: str
    ref_kind: RefKind
    ref: str
    compose_path: str
    username: str | None = field(repr=False)
    secret_kind: SecretKind
    secret_ciphertext: str | None = field(repr=False)
    derived_secret_ciphertext: str | None = field(repr=False)
    derived_secret_expires_at: str | None
    derived_secret_refreshed_at: str | None
    stored_commit: str | None
    last_checked_at: str | None
    last_check_code: str | None
    created_at: str
    updated_at: str

    @property
    def has_token(self) -> bool:
        """Report whether a long-lived token is stored."""
        return self.secret_ciphertext is not None


@dataclass(frozen=True, slots=True)
class StoredStackGitSource(StoredGitSource):
    """The source of one stack, its remote and deployed commits, and who last set it."""

    remote_commit: str | None
    deployed_commit: str | None
    set_by_user_id: int | None = None

    @property
    def stack_id(self) -> int:
        """Return the stack this source belongs to."""
        return self.owner_id


def _commit(value: str) -> str:
    if _COMMIT.fullmatch(value) is None:
        raise ValueError("a commit id is 40 lower-case hexadecimal characters")
    return value


def check_code(value: str | None) -> str | None:
    """Return a stored check code, refusing text that is not a product reason code."""
    if value is not None and _CHECK_CODE.fullmatch(value) is None:
        raise ValueError("a check code is 1 to 64 lower-case letters and underscores")
    return value


class GitSourceRepository[T: StoredGitSource](SecretRepository[T]):
    """Shared reads and writes of a Git source table keyed by its owner's id.

    Secrets are sealed against the row id. The token is decrypted only by open_credential,
    outside any transaction.
    """

    _table: ClassVar[str]
    _owner_column: ClassVar[str]
    _entity: ClassVar[str]
    _columns: ClassVar[str]
    _secret: ClassVar[EncryptedStr]
    _derived: ClassVar[EncryptedStr]

    def _common(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": int(row["id"]),
            "owner_id": int(row[self._owner_column]),
            "repository_url": str(row["repository_url"]),
            "ref_kind": cast(RefKind, row["ref_kind"]),
            "ref": str(row["ref_name"]),
            "compose_path": str(row["compose_path"]),
            "username": row["username"],
            "secret_kind": cast(SecretKind, row["secret_kind"]),
            "secret_ciphertext": row["secret_ciphertext"],
            "derived_secret_ciphertext": row["derived_secret_ciphertext"],
            "derived_secret_expires_at": row["derived_secret_expires_at"],
            "derived_secret_refreshed_at": row["derived_secret_refreshed_at"],
            "stored_commit": row["stored_commit"],
            "last_checked_at": row["last_checked_at"],
            "last_check_code": row["last_check_code"],
            "created_at": str(row["created_at"]),
            "updated_at": str(row["updated_at"]),
        }

    async def get(self, owner_id: int) -> T | None:
        """Fetch the owner's source; its secrets stay encrypted."""
        return await self._one(
            f"SELECT {self._columns} FROM {self._table} WHERE {self._owner_column} = ?",
            (owner_id,),
        )

    async def insert(self, owner_id: int, fields: GitSourceFields, *, token: str | None) -> T:
        """Insert the owner's source, sealing the token against the id it receives.

        DuplicateError if the owner already has one; MissingReferenceError if the owner is gone.
        """
        token = _token(token)
        now = self._now()
        values: dict[str, Any] = {
            self._owner_column: owner_id,
            **self._edited(fields, "none" if token is None else "static"),
            "created_at": now,
            "updated_at": now,
        }
        with constraints_as_domain_errors(self._entity):
            source_id = await self._insert_with_secrets(self._table, values, {self._secret: token})
        return self._required(await self._one_by_id(source_id))

    async def update(
        self,
        owner_id: int,
        fields: GitSourceFields,
        *,
        token: str | KeepToken | None = KEEP_TOKEN,
        expected_updated_at: str | None = None,
    ) -> bool:
        """Change the source, clearing its cached derived secret and its last check.

        A str token replaces the stored one, None removes it, KEEP_TOKEN leaves it. With
        expected_updated_at the change applies only if the row still carries that stamp. False if
        no row matched. Stored and deployed commits are kept.
        """
        current = await self.get(owner_id)
        if current is None:
            return False
        expect: dict[str, Any] = {}
        secrets: dict[EncryptedStr, str | None] = {self._derived: None}
        if isinstance(token, KeepToken):
            kind: SecretKind = current.secret_kind
            expect["secret_kind"] = kind
        else:
            token = _token(token)
            kind = "none" if token is None else "static"
            secrets[self._secret] = token
        if expected_updated_at is not None:
            expect["updated_at"] = expected_updated_at
        values = {
            **self._edited(fields, kind),
            "derived_secret_expires_at": None,
            "derived_secret_refreshed_at": None,
            "last_checked_at": None,
            "last_check_code": None,
            "updated_at": self._now(),
            **self._cleared_check(),
        }
        with constraints_as_domain_errors(self._entity):
            return await self._update_with_secrets(
                self._table, current.id, values, secrets, expect=expect
            )

    async def delete(self, owner_id: int) -> bool:
        """Delete the owner's source; False if there was none."""
        result = await self._execute(
            f"DELETE FROM {self._table} WHERE {self._owner_column} = ?", (owner_id,)
        )
        return result.rowcount > 0

    async def record_store(self, owner_id: int, *, commit: str) -> bool:
        """Record the commit whose files are stored; the row's updated_at is left alone."""
        result = await self._execute(
            f"UPDATE {self._table} SET stored_commit = ? WHERE {self._owner_column} = ?",
            (_commit(commit), owner_id),
        )
        return result.rowcount > 0

    def open_credential(self, row: StoredGitSource) -> str | None:
        """Decrypt the row's token; None if it has none.

        DatabaseError inside a transaction. SecretUnreadableError if the keys held cannot open it.
        """
        if self._session.in_transaction:
            raise DatabaseError("a credential is opened outside any transaction")
        try:
            return self._secret.open(self._vault, row.id, row.secret_ciphertext)
        except DecryptionError:
            raise SecretUnreadableError("the stored token cannot be read") from None

    async def _one_by_id(self, source_id: int) -> T | None:
        return await self._one(
            f"SELECT {self._columns} FROM {self._table} WHERE id = ?", (source_id,)
        )

    def _edited(self, fields: GitSourceFields, kind: SecretKind) -> dict[str, Any]:
        return {
            "repository_url": fields.repository_url,
            "ref_kind": fields.ref_kind,
            "ref_name": fields.ref,
            "compose_path": fields.compose_path,
            "username": fields.username if kind != "none" else None,
            "secret_kind": kind,
        }

    def _cleared_check(self) -> dict[str, Any]:
        return {}


def _token(token: str | None) -> str | None:
    if token == "":
        raise ValueError("a token is not empty; None removes it")
    return token


class StackGitSourceRepository(GitSourceRepository[StoredStackGitSource]):
    """Reads and writes the Git source of each stack."""

    _secret_columns = (_SECRET, _DERIVED)
    _table = "stack_git_source"
    _owner_column = "stack_id"
    _entity = "stack git source"
    _secret = _SECRET
    _derived = _DERIVED
    _columns = f"{_COMMON_COLUMNS}, stack_id, remote_commit, deployed_commit, set_by_user_id"

    def _map_row(self, row: sqlite3.Row) -> StoredStackGitSource:
        return StoredStackGitSource(
            **self._common(row),
            remote_commit=row["remote_commit"],
            deployed_commit=row["deployed_commit"],
            set_by_user_id=row["set_by_user_id"],
        )

    def _cleared_check(self) -> dict[str, Any]:
        # An edit forgets who set the source, so a caller that omits record_setter fails closed.
        return {"remote_commit": None, "set_by_user_id": None}

    async def record_setter(self, stack_id: int, user_id: int) -> bool:
        """Record who set the source; the row's updated_at is left alone."""
        result = await self._execute(
            "UPDATE stack_git_source SET set_by_user_id = ? WHERE stack_id = ?",
            (user_id, stack_id),
        )
        return result.rowcount > 0

    async def record_check(
        self, stack_id: int, *, remote_commit: str | None, code: str | None
    ) -> bool:
        """Record a check of the remote: its commit, or the reason code of a failed one.

        A None remote_commit keeps the last one seen. The row's updated_at is left alone.
        """
        result = await self._execute(
            "UPDATE stack_git_source SET remote_commit = COALESCE(?, remote_commit), "
            "last_checked_at = ?, last_check_code = ? WHERE stack_id = ?",
            (
                None if remote_commit is None else _commit(remote_commit),
                self._now(),
                check_code(code),
                stack_id,
            ),
        )
        return result.rowcount > 0

    async def record_deploy(self, stack_id: int, *, commit: str) -> bool:
        """Record the commit last deployed; the row's updated_at is left alone."""
        result = await self._execute(
            "UPDATE stack_git_source SET deployed_commit = ? WHERE stack_id = ?",
            (_commit(commit), stack_id),
        )
        return result.rowcount > 0
