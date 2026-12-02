"""The Engine's plugin listing."""

import json

from pydantic import BaseModel, ConfigDict, Field

from app.docker_engine.engine_http import EngineHttp

PLUGIN_LIST_BYTES = 4 * 1024 * 1024


class Plugin(BaseModel):
    """One installed plugin from `GET /plugins`."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True, frozen=True)

    name: str = Field(alias="Name")
    enabled: bool = Field(default=False, alias="Enabled")


class PluginsApi:
    """Plugin listing."""

    def __init__(self, http: EngineHttp) -> None:
        self._http = http

    async def list(self, capability: str) -> list[Plugin]:
        """List the enabled plugins that implement a capability such as `networkdriver`.

        The reply is capped at 4 MiB and decoded in a worker thread. ResponseTooLarge past the
        cap; a partial list is never returned.
        """
        filters = {"capability": [capability], "enable": ["true"]}
        return await self._http.get_parsed_list(
            Plugin,
            "/plugins",
            params={"filters": json.dumps(filters)},
            max_bytes=PLUGIN_LIST_BYTES,
        )
