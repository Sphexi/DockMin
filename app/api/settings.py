"""Unauthenticated instance settings the login page needs before anyone is signed in."""

from fastapi import Request
from pydantic import BaseModel, Field

from app.api.openapi_metadata import ApiRouter, Role, error_response, operation
from app.auth.dependencies import get_runtime
from app.config import Settings

router = ApiRouter(prefix="/api/settings", tags=["settings"])


# Every field is returned to unauthenticated callers; adding one discloses it to anyone.
class PublicSettings(BaseModel):
    """The public settings: the enabled authentication methods and the instance name."""

    authentication_methods: list[str] = Field(
        description='`["internal"]`, or `["internal", "jwt"]` while access platform sign-in is on.'
    )
    instance_name: str = Field(description="The instance name, set by `DOCKMIN_INSTANCE_NAME`.")


@router.get(
    "/public",
    **operation(
        Role.NONE,
        "Read the public settings",
        "Return the enabled authentication methods and the instance name, and no other field. "
        "Rate-limited per address when the limit is enforced.",
    ),
    responses={
        429: error_response(
            "The address's anonymous request bucket is empty; `Retry-After` gives the seconds"
        )
    },
)
async def public_settings(request: Request) -> PublicSettings:
    settings: Settings = request.app.state.settings
    runtime = get_runtime(request)
    methods = runtime.registry.names()
    if runtime.platform is not None:
        methods.append("jwt")
    return PublicSettings(
        authentication_methods=methods,
        instance_name=settings.instance_name,
    )
