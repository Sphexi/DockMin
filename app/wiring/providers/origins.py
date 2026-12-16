"""Wiring for the resolver of an object page's origin."""

from collections.abc import Awaitable, Callable

from app.auth.errors import ResourceNotFound
from app.auth.principal import Principal
from app.config import Settings
from app.services.origins import LIST_KIND, OriginResolver, OriginTarget, Reader, list_target
from app.wiring.administration import build_activity_log_service
from app.wiring.automation import build_job_services
from app.wiring.providers.hosts import (
    container_services_for,
    image_services_for,
    network_services_for,
    stack_services_for,
    swarm_services_for,
    volume_services_for,
)
from app.wiring.providers.request import RequestParts

type HrefFor = Callable[[str, int | None, str, str], str]


def _named(
    read: Callable[[Principal, int, str], Awaitable[str]], variant: str = ""
) -> Callable[[Principal, int | None, str, bool], Awaitable[OriginTarget]]:
    async def reader(
        actor: Principal, environment_id: int | None, key: str, reachable: bool
    ) -> OriginTarget:
        if environment_id is None:
            raise ResourceNotFound("not found")
        name = await read(actor, environment_id, key)
        return OriginTarget(name, key, variant)

    return reader


def build_origin_resolver(
    parts: RequestParts, settings: Settings, href_for: HrefFor
) -> OriginResolver:
    """Wire the origin resolver; each kind's services are built only when its origin is read."""
    access, inspector = parts.access, parts.inspector

    async def container(actor: Principal, environment_id: int, key: str) -> str:
        services = container_services_for(parts)
        return await services.queries.origin_name(actor, environment_id, key)

    async def network(actor: Principal, environment_id: int, key: str) -> str:
        services = network_services_for(parts)
        return await services.queries.origin_name(actor, environment_id, key)

    async def volume(actor: Principal, environment_id: int, key: str) -> str:
        services = volume_services_for(parts)
        return await services.queries.origin_name(actor, environment_id, key)

    async def image(actor: Principal, environment_id: int, key: str) -> str:
        services = image_services_for(parts, parts.state.require_registries())
        return await services.queries.origin_name(actor, environment_id, key)

    async def service(actor: Principal, environment_id: int, key: str) -> str:
        swarm = swarm_services_for(parts)
        return await swarm.services.origin_name(actor, environment_id, key)

    async def stack(
        actor: Principal, environment_id: int | None, key: str, reachable: bool
    ) -> OriginTarget:
        if environment_id is None:
            raise ResourceNotFound("not found")
        stacks = stack_services_for(parts)
        try:
            name = await stacks.queries.origin_name(actor, environment_id, key)
        except ResourceNotFound:
            if not reachable:
                raise
        else:
            return OriginTarget(name, name, "compose")
        swarm = swarm_services_for(parts)
        name = await swarm.stacks.origin_name(actor, environment_id, key)
        return OriginTarget(name, name, "swarm")

    async def automation(
        actor: Principal, environment_id: int | None, key: str, reachable: bool
    ) -> OriginTarget:
        jobs = build_job_services(
            parts.db,
            parts.runtime,
            access,
            parts.state.require_scheduler(),
            parts.activity,
            inspector,
            parts.engine,
        )
        return OriginTarget(await jobs.rules.origin_name(actor, int(key)), key)

    async def event(
        actor: Principal, environment_id: int | None, key: str, reachable: bool
    ) -> OriginTarget:
        log = build_activity_log_service(parts.db, parts.runtime, settings)
        await log.exists(actor, int(key))
        return OriginTarget("", key)

    async def config(actor: Principal, environment_id: int, key: str) -> str:
        swarm = swarm_services_for(parts)
        return await swarm.configs.origin_name(actor, environment_id, key)

    async def secret(actor: Principal, environment_id: int, key: str) -> str:
        swarm = swarm_services_for(parts)
        return await swarm.secrets.origin_name(actor, environment_id, key)

    async def environment(
        actor: Principal, environment_id: int | None, key: str, reachable: bool
    ) -> OriginTarget:
        await access.authoriser.require_environment(actor, int(key))
        return OriginTarget((await inspector.hosts.environment(int(key))).name, key)

    async def team(
        actor: Principal, environment_id: int | None, key: str, reachable: bool
    ) -> OriginTarget:
        return OriginTarget((await access.teams.get(actor, int(key))).team.name, key)

    async def environment_type(environment_id: int) -> str | None:
        return (await inspector.hosts.environment(environment_id)).type

    async def listing(
        actor: Principal, environment_id: int | None, key: str, reachable: bool
    ) -> OriginTarget:
        return await list_target(
            actor,
            environment_id,
            key,
            require_environment=access.authoriser.require_environment,
            environment_type=environment_type,
        )

    readers: dict[str, Reader] = {
        "container": _named(container),
        "network": _named(network),
        "volume": _named(volume),
        "image": _named(image),
        "service": _named(service),
        "stack": stack,
        "automation": automation,
        "activity": event,
        "config": _named(config),
        "secret": _named(secret),
        "environment": environment,
        "team": team,
        LIST_KIND: listing,
    }

    async def status_of(environment_id: int) -> str:
        return (await inspector.hosts.environment(environment_id)).status

    return OriginResolver(readers, status_of, href_for)
