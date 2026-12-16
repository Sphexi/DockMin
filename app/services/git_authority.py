"""Narrows an automation's authority to what the user who set a stack's Git source may do."""

from dataclasses import dataclass, replace
from typing import Final, Literal

from app.auth.errors import PermissionDenied
from app.auth.principal import Principal
from app.db.repositories.environment_access import EnvironmentAccessRepository
from app.db.repositories.registry_access import RegistryAccessRepository
from app.db.repositories.resource_control import AccessLevel
from app.db.repositories.stack_git_source import StoredStackGitSource
from app.db.repositories.user import User, UserRepository
from app.services.access import RESOURCE_TYPES, ResourceKey
from app.services.acting import AutomationAuthority
from app.services.authorisation import Authoriser
from app.services.environment_pass import EnvironmentPass
from app.services.object_locks import ObjectKey
from app.services.registry_resolution import CredentialSetUnavailable

type SetterRole = Literal["administrator", "standard", "unknown"]

ADMINISTRATOR: Final = "administrator"
STANDARD: Final = "standard"
UNKNOWN: Final = "unknown"


def setter_role(user: User | None) -> SetterRole:
    """Return the role a source counts as set by; a disabled administrator counts as standard."""
    if user is None:
        return UNKNOWN
    return ADMINISTRATOR if user.is_enabled and user.role == "administrator" else STANDARD


@dataclass(frozen=True, slots=True)
class SourceAuthority:
    """Builds the authority a fetched snapshot is checked under.

    The repository's content is chosen by whoever set the source, not by the rule's owner, so a
    snapshot is admitted only where both could have deployed it.
    """

    users: UserRepository
    authoriser: Authoriser
    environments: EnvironmentAccessRepository
    registries: RegistryAccessRepository

    async def narrowed(
        self, authority: AutomationAuthority, source: StoredStackGitSource, environment_id: int
    ) -> tuple[AutomationAuthority, SetterRole]:
        """Return the authority for the source's content, and the role its setter counts as.

        With no known setter there is nobody to check access for, so the role is lowered and no
        external volume or network is reachable.
        """
        user = (
            None if source.set_by_user_id is None else await self.users.get(source.set_by_user_id)
        )
        role = setter_role(user)
        if role == ADMINISTRATOR:
            return authority, role
        if user is None:

            async def refuse_external(key: ObjectKey) -> EnvironmentPass:
                if key.object_type in ("volume", "network"):
                    raise PermissionDenied("insufficient access")
                return await authority.authorise(key)

            async def refuse_external_read(key: ObjectKey) -> EnvironmentPass:
                if key.object_type in ("volume", "network"):
                    raise PermissionDenied("insufficient access")
                return await authority.authorise_read(key)

            return (
                replace(
                    authority,
                    authorise=refuse_external,
                    authorise_read=refuse_external_read,
                    owner_is_administrator=False,
                ),
                role,
            )
        principal = Principal(user_id=user.id, username=user.username, role="standard")

        async def require(key: ObjectKey, level: AccessLevel) -> EnvironmentPass:
            if key.object_type not in RESOURCE_TYPES:
                raise PermissionDenied("insufficient access")
            self.authoriser.forget_decisions()
            return await self.authoriser.require_access(
                principal, ResourceKey(key.environment_id, key.object_type, key.object_id), level
            )

        async def authorise(key: ObjectKey) -> EnvironmentPass:
            await authority.authorise(key)
            return await require(key, "write")

        async def authorise_read(key: ObjectKey) -> EnvironmentPass:
            await authority.authorise_read(key)
            return await require(key, "read")

        async def authorise_credential_set(set_id: int) -> None:
            await authority.authorise_credential_set(set_id)
            if await self.environments.gate(
                principal.user_id, environment_id
            ) is None or not await self.registries.user_may_use(set_id, principal.user_id):
                raise CredentialSetUnavailable("not_granted_user")

        return (
            replace(
                authority,
                authorise=authorise,
                authorise_read=authorise_read,
                authorise_credential_set=authorise_credential_set,
                owner_is_administrator=False,
            ),
            role,
        )
