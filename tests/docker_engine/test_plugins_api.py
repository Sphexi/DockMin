"""The plugin list call and the plugin names in the system info."""

import json
import threading

import pytest

import app.docker_engine.plugins as plugins_module
from app.docker_engine import EngineClient
from app.docker_engine.engine_http import EngineHttp
from app.docker_engine.errors import EngineError, ResponseTooLarge
from tests.docker_engine.container_engine import ContainerEngine
from tests.docker_engine.fake_engine import FakeEngine, Reply, json_reply

NETWORK_DRIVER = "networkdriver"
SMALL_CAP = 100
OVER_THE_SMALL_CAP = {"Content-Length": "1" + "0" * 12}
INSTALLED = [
    {"Name": "weave:latest", "Enabled": True, "Capabilities": [NETWORK_DRIVER]},
    {"Name": "idle:latest", "Enabled": False, "Capabilities": [NETWORK_DRIVER]},
    {"Name": "storage:latest", "Enabled": True, "Capabilities": ["volumedriver"]},
]


async def test_listing_a_capability_sends_the_capability_and_enable_filters(
    engine_client: EngineClient,
    engine: FakeEngine,
) -> None:
    engine.route("GET", "/plugins", json_reply([]))

    await engine_client.plugins.list(NETWORK_DRIVER)

    (call,) = engine.calls("GET", "/plugins")
    assert json.loads(call.query["filters"]) == {"capability": [NETWORK_DRIVER], "enable": ["true"]}


async def test_listing_returns_the_names_and_enabled_flags_the_engine_sends() -> None:
    engine = ContainerEngine()
    engine.plugins = INSTALLED
    client = EngineClient(7, engine.bundle())

    found = await client.plugins.list(NETWORK_DRIVER)
    await client.aclose()

    assert [(p.name, p.enabled) for p in found] == [("weave:latest", True)]


async def test_a_null_plugin_list_is_empty(engine_client: EngineClient, engine: FakeEngine) -> None:
    engine.route("GET", "/plugins", Reply(200, b"null", {"Content-Type": "application/json"}))

    assert await engine_client.plugins.list(NETWORK_DRIVER) == []


async def test_a_plugin_list_over_the_cap_raises_and_returns_nothing(
    engine_client: EngineClient, engine: FakeEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(plugins_module, "PLUGIN_LIST_BYTES", SMALL_CAP)
    engine.route("GET", "/plugins", Reply(200, b"[]", OVER_THE_SMALL_CAP))

    with pytest.raises(ResponseTooLarge):
        await engine_client.plugins.list(NETWORK_DRIVER)


async def test_a_failed_plugin_read_raises_the_clients_error(
    engine_client: EngineClient, engine: FakeEngine
) -> None:
    engine.route("GET", "/plugins", json_reply({"message": "boom"}, 500))

    with pytest.raises(EngineError):
        await engine_client.plugins.list(NETWORK_DRIVER)


async def test_a_plugin_list_is_decoded_in_a_worker_thread(
    engine_client: EngineClient, engine: FakeEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine.route("GET", "/plugins", json_reply([{"Name": "weave:latest", "Enabled": True}]))
    threads: list[int] = []
    decode = EngineHttp._decode_models

    def recording(*args: object, **kwargs: object) -> object:
        threads.append(threading.get_ident())
        return decode(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(EngineHttp, "_decode_models", recording)

    await engine_client.plugins.list(NETWORK_DRIVER)

    assert threads != [] and threading.get_ident() not in threads


async def test_system_info_carries_the_network_plugin_names() -> None:
    engine = ContainerEngine()
    engine.network_plugin_names = ["bridge", "weave:latest"]
    client = EngineClient(7, engine.bundle())

    info = await client.system.info()
    await client.aclose()

    assert info.plugins.network == ["bridge", "weave:latest"]


async def test_system_info_without_a_plugins_block_has_no_network_plugins(
    engine_client: EngineClient, engine: FakeEngine
) -> None:
    engine.route("GET", "/info", json_reply({"ID": "daemon", "Plugins": {"Network": None}}))

    info = await engine_client.system.info()

    assert info.plugins.network == []
