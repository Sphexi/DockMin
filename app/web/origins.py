"""Resolves the `from` parameter of an object page into the origin its second back button names."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request

from app.auth.dependencies import CurrentUser
from app.config import Settings, get_settings
from app.services.origins import LIST_KIND, OriginResolver
from app.web.origin_links import ORIGIN_PARAM
from app.wiring.providers.origins import build_origin_resolver
from app.wiring.providers.request import Parts

ROUTES: dict[str, str] = {
    "container": "environment_container_detail",
    "service": "environment_swarm_service_detail",
    "network": "environment_network_detail",
    "volume": "environment_volume_detail",
    "image": "environment_image_detail",
    "automation": "automation_rule_detail",
    "activity": "activity_event_detail",
    "config": "environment_swarm_config_detail",
    "secret": "environment_swarm_secret_detail",
    "environment": "environment_detail",
    "team": "team_detail",
}
PATH_PARAMETERS: dict[str, str] = {
    "container": "container_id",
    "service": "service_id",
    "network": "network_id",
    "volume": "volume_name",
    "image": "image_id",
    "automation": "rule_id",
    "activity": "event_id",
    "config": "object_id",
    "secret": "object_id",
    "environment": "environment_id",
    "team": "team_id",
}
STACK_ROUTES: dict[str, tuple[str, str]] = {
    "compose": ("environment_stack_detail", "stack_name"),
    "swarm": ("environment_swarm_stack_detail", "namespace"),
}
LIST_ROUTES: dict[str, str] = {
    "containers": "environment_container_list",
    "images": "environment_image_list",
    "volumes": "environment_volume_list",
    "networks": "environment_network_list",
    "services": "environment_swarm_service_list",
    "configs": "environment_swarm_config_list",
    "secrets": "environment_swarm_secret_list",
    "automation": "automation",
    "templates": "templates",
    "jobs": "jobs",
    "activity": "activity",
    "backups": "backups",
}


def _href_for(request: Request) -> Callable[[str, int | None, str, str], str]:
    def href_for(kind: str, environment_id: int | None, key: str, variant: str) -> str:
        arguments: dict[str, object] = {}
        if kind == LIST_KIND:
            route = LIST_ROUTES[key]
        elif kind == "stack":
            route, parameter = STACK_ROUTES[variant]
            arguments[parameter] = key
        else:
            route = ROUTES[kind]
            arguments[PATH_PARAMETERS[kind]] = key
        if environment_id is not None:
            arguments["environment_id"] = environment_id
        return str(request.app.url_path_for(route, **arguments))

    return href_for


async def get_origin_resolver(
    request: Request, parts: Parts, settings: Annotated[Settings, Depends(get_settings)]
) -> OriginResolver:
    """Provide the origin resolver, naming pages by this request's address."""
    return build_origin_resolver(parts, settings, _href_for(request))


async def resolve_request_origin(
    request: Request,
    actor: CurrentUser,
    resolver: Annotated[OriginResolver, Depends(get_origin_resolver)],
) -> None:
    """Set `request.state.origin` from the one `from` parameter, or to None."""
    request.state.origin = None
    given = request.query_params.getlist(ORIGIN_PARAM)
    if request.method == "GET" and len(given) == 1:
        request.state.origin = await resolver.resolve(actor, given[0])


RequestOrigin = Depends(resolve_request_origin)
