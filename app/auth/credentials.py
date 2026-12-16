"""What a request presents as proof of a user, read before the request is routed."""

import hmac
import sqlite3
from typing import Final

from starlette.requests import HTTPConnection

from app.auth import sessions, tokens
from app.auth.bearer import bearer_credentials, is_api_path
from app.auth.login import PASSWORD_METHOD
from app.auth.principal import Principal
from app.auth.services import AuthRuntime, build_session_service
from app.auth.token_format import token_pattern
from app.config import Settings
from app.db.engine import Database, DatabaseClosed, Session
from app.db.repositories.api_token import ApiTokenRepository
from app.db.repositories.clocked import parse_timestamp
from app.db.repositories.user import UserRepository

# The methods on which an access platform's header may open a session.
EXCHANGE_METHODS: Final = frozenset({"GET", "HEAD"})
_API_TOKEN: Final = token_pattern(tokens.TOKEN_MARK)


def carries_credential(connection: HTTPConnection) -> bool:
    """Report whether the request presents anything that could resolve to a user, valid or not."""
    state = connection.app.state
    settings: Settings = state.settings
    if _bearer(connection) is not None or sessions.session_cookie_name(settings) in (
        connection.cookies
    ):
        return True
    runtime: AuthRuntime = state.auth
    return (
        runtime.platform is not None
        and connection.scope["type"] == "http"
        and connection.scope["method"] in EXCHANGE_METHODS
        and not is_api_path(connection)
        and runtime.platform.header in connection.headers
    )


async def credential_is_valid(connection: HTTPConnection) -> bool:
    """Report whether the session cookie or API token presented belongs to an enabled user.

    Records no activity and opens no session, so it must not stand in for resolving the principal.
    A database that is absent, closed or busy makes the answer False.
    """
    state = connection.app.state
    database: Database | None = getattr(state, "database", None)
    presented = _bearer(connection)
    cookie = connection.cookies.get(sessions.session_cookie_name(state.settings))
    if database is None or (presented is None and cookie is None):
        return False
    try:
        async with database.session() as db:
            if presented is not None:
                return await _token_is_valid(db, state.auth, presented)
            if cookie is None or not sessions.is_well_formed(cookie):
                return False
            service = build_session_service(db, state.settings, state.auth)
            principal = await service.check(sessions.hash_token(cookie))
            return principal is not None and not password_session_restricted(
                principal, state.settings
            )
    except (DatabaseClosed, sqlite3.OperationalError):
        return False


def password_session_restricted(principal: Principal, settings: Settings) -> bool:
    """Report whether the session was opened by a password its user may no longer sign in with."""
    return (
        settings.jwt_enabled
        and settings.jwt_password_sign_in == "administrators"
        and principal.sign_in_method == PASSWORD_METHOD
        and principal.role != "administrator"
    )


def _bearer(connection: HTTPConnection) -> str | None:
    return bearer_credentials(connection) if connection.scope["type"] == "http" else None


async def _token_is_valid(db: Session, runtime: AuthRuntime, presented: str) -> bool:
    match = _API_TOKEN.fullmatch(presented)
    if match is None:
        return False
    record = await ApiTokenRepository(db, runtime.clock).get_by_prefix(match.group(1))
    if (
        record is None
        or not hmac.compare_digest(record.token_hash, tokens.hash_token(presented))
        or record.revoked_at is not None
        or (record.expires_at is not None and parse_timestamp(record.expires_at) <= runtime.clock())
    ):
        return False
    user = await UserRepository(db, runtime.clock).get(record.user_id)
    return user is not None and user.is_enabled
