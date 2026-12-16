"""Connections and tokens shared by the digest checks of one call, against loopback registries."""

import asyncio
import json
import logging
import socket
from collections.abc import AsyncIterator, Callable, Iterator, Sequence
from itertools import count
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import SecretStr

from app.netcheck import AddrInfo
from app.registry_client import wire
from app.registry_client.manifests import (
    ManifestCheckFailed,
    ManifestCheckKind,
    ManifestClient,
    ManifestTimeouts,
)
from app.registry_client.probe import RegistryLogin, RegistryTarget
from app.registry_client.providers import parse_extras
from app.registry_client.references import parse_reference
from app.registry_client.reuse import CallReuse, Connection
from tests.registry_client.conftest import Serve
from tests.registry_client.loopback import (
    LOOPBACK,
    REGISTRY_NAME,
    Answer,
    Certificates,
    Drop,
    Handler,
    Hangup,
    LoopbackServer,
    Request,
    Stall,
    kept_open,
)

DIGEST = "sha256:" + "a" * 64
LIMITS = ManifestTimeouts(dns=1.0, tcp=1.0, exchange=5.0, total=20.0)
IMPATIENT = ManifestTimeouts(dns=1.0, tcp=1.0, exchange=0.5, total=5.0)
SET_ID, OTHER_SET_ID = 1, 2
SECRET = "reuse-secret-marker-3305"
LOGIN = RegistryLogin("service-account", SecretStr(SECRET))
OTHER_LOGIN = RegistryLogin("service-account", SecretStr("rotated"))
TOKEN_PREFIX = "issued-token-marker"

type Ask = Callable[..., Any]


def digest_reply() -> bytes:
    return kept_open(200, b"", {"Docker-Content-Digest": DIGEST})


def token_service() -> Handler:
    """Issue a different token each time."""
    numbers = count(1)

    def reply(request: Request) -> bytes:
        return kept_open(200, json.dumps({"token": f"{TOKEN_PREFIX}-{next(numbers)}"}).encode())

    return reply


def token(number: int) -> str:
    return f"Bearer {TOKEN_PREFIX}-{number}"


def challenge(tokens: LoopbackServer) -> bytes:
    realm = f'Bearer realm="https://{LOOPBACK}:{tokens.port}/token",service="registry.test"'
    return kept_open(401, b"", {"WWW-Authenticate": realm})


def registry_behind(tokens: LoopbackServer) -> Handler:
    """Answer any bearer token with the digest and anything else with a challenge."""

    def reply(request: Request) -> bytes:
        bearer = (request.header("authorization") or "").startswith("Bearer ")
        return digest_reply() if bearer else challenge(tokens)

    return reply


def answering(*answers: Answer) -> Handler:
    """Give one answer after another."""
    remaining = iter(answers)
    return lambda request: next(remaining)


def authorisations(server: LoopbackServer) -> list[str | None]:
    return [request.header("authorization") for request in server.requests]


@pytest.fixture
async def call() -> AsyncIterator[CallReuse]:
    reuse = CallReuse()
    yield reuse
    reuse.close()


@pytest.fixture
async def manifests() -> AsyncIterator[ManifestClient]:
    client = ManifestClient(timeouts=LIMITS)
    yield client
    await client.aclose()


@pytest.fixture
def ask(manifests: ManifestClient, certificates: Certificates, call: CallReuse) -> Ask:
    async def run(
        server: LoopbackServer,
        tag: str = "1",
        *,
        repository: str = "org/app",
        set_id: int | None = SET_ID,
        login: RegistryLogin | None = None,
        within: CallReuse | None = None,
        host: str = LOOPBACK,
        client: ManifestClient | None = None,
    ) -> str:
        address = f"{host}:{server.port}"
        target = RegistryTarget(
            provider="custom",
            address=address,
            verify_tls=True,
            ca_bundle=certificates.ca_pem,
            extras=parse_extras("custom", {}),
        )
        return await (client or manifests).head_digest(
            target,
            parse_reference(f"{address}/{repository}:{tag}"),
            login,
            reuse=(within or call).for_set(set_id),
        )

    return run


@pytest.fixture
async def dialled(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Return the socket addresses connected to, in order."""
    loop = asyncio.get_running_loop()
    connect = loop.sock_connect
    addresses: list[Any] = []

    async def recording(sock: socket.socket, address: Any) -> None:
        addresses.append(address)
        await connect(sock, address)

    monkeypatch.setattr(loop, "sock_connect", recording)
    return addresses


async def test_two_tags_of_one_repository_take_one_connection_to_each_server_and_one_token(
    ask: Ask, servers: Serve, dialled: list[Any]
) -> None:
    tokens = await servers(token_service())
    registry = await servers(registry_behind(tokens))

    digests = [await ask(registry, "1"), await ask(registry, "2")]

    assert digests == [DIGEST, DIGEST]
    assert dialled == [(LOOPBACK, registry.port), (LOOPBACK, tokens.port)]
    assert (registry.connections, tokens.connections) == (1, 1)
    assert authorisations(registry) == [None, token(1), token(1)]
    assert {request.method for request in registry.requests} == {"HEAD"}
    assert len(tokens.requests) == 1


async def test_tags_checked_at_the_same_time_share_one_token_request(
    ask: Ask, servers: Serve
) -> None:
    tokens = await servers(token_service())
    registry = await servers(registry_behind(tokens))

    await asyncio.gather(ask(registry, "1"), ask(registry, "2"), ask(registry, "3"))

    assert len(tokens.requests) == 1


async def test_a_token_service_on_the_registrys_own_host_uses_the_same_connection(
    ask: Ask, servers: Serve
) -> None:
    issue = token_service()

    def reply(request: Request) -> Answer:
        return issue(request) if request.method == "GET" else registry_behind(registry)(request)

    registry = await servers(reply)

    digest = await ask(registry)

    assert digest == DIGEST
    assert [request.method for request in registry.requests] == ["HEAD", "GET", "HEAD"]
    assert registry.connections == 1


@pytest.mark.parametrize(
    "second",
    [
        pytest.param({"repository": "org/other"}, id="another-repository"),
        pytest.param({"set_id": OTHER_SET_ID}, id="another-credential-set"),
        pytest.param({"set_id": None, "login": None}, id="anonymous"),
        pytest.param({"login": OTHER_LOGIN}, id="a-rotated-secret"),
        pytest.param({"within": CallReuse()}, id="a-later-call"),
    ],
)
async def test_a_token_is_not_used_outside_its_repository_credential_set_and_call(
    ask: Ask, servers: Serve, second: dict[str, Any]
) -> None:
    tokens = await servers(token_service())
    registry = await servers(registry_behind(tokens))

    await ask(registry, login=LOGIN)
    await ask(registry, **{"login": LOGIN, **second})

    assert authorisations(registry) == [None, token(1), None, token(2)]


async def test_another_registry_never_receives_the_token_or_the_login(
    ask: Ask, servers: Serve
) -> None:
    tokens = await servers(token_service())
    registry = await servers(registry_behind(tokens))
    other = await servers(lambda request: digest_reply())

    await ask(registry, login=LOGIN)
    await ask(other, login=LOGIN)

    assert authorisations(other) == [None]


async def test_a_closed_call_drops_its_connections_and_tokens(
    ask: Ask, servers: Serve, call: CallReuse
) -> None:
    tokens = await servers(token_service())
    registry = await servers(registry_behind(tokens))

    await ask(registry)
    call.close()
    await ask(registry)

    assert authorisations(registry) == [None, token(1), None, token(2)]
    assert registry.connections == 2


async def test_a_reused_token_the_registry_refuses_is_replaced_once(
    ask: Ask, servers: Serve
) -> None:
    tokens = await servers(token_service())
    refused = challenge(tokens)
    registry = await servers(answering(refused, digest_reply(), refused, digest_reply()))

    await ask(registry, "1")
    digest = await ask(registry, "2")

    assert digest == DIGEST
    assert authorisations(registry) == [None, token(1), token(1), token(2)]


async def test_a_registry_that_refuses_every_token_gets_one_fresh_one_and_the_check_fails(
    ask: Ask, servers: Serve
) -> None:
    tokens = await servers(token_service())
    refused = challenge(tokens)
    registry = await servers(answering(refused, digest_reply(), refused, refused))

    await ask(registry, "1")
    with pytest.raises(ManifestCheckFailed) as raised:
        await ask(registry, "2")

    assert raised.value.kind is ManifestCheckKind.AUTHENTICATION
    assert len(tokens.requests) == 2
    assert len(registry.requests) == 4


async def test_a_reconnect_goes_to_the_address_checked_first_and_not_to_a_new_answer(
    ask: Ask, servers: Serve, dialled: list[Any]
) -> None:
    registry = await servers(
        answering(
            Drop(kept_open(401, b"", {"WWW-Authenticate": 'Basic realm="registry"'})),
            digest_reply(),
        )
    )
    lookups: Iterator[str] = iter([LOOPBACK, "192.0.2.1"])

    async def resolver(host: str, port: int) -> Sequence[AddrInfo]:
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (next(lookups), port))]

    client = ManifestClient(resolver=resolver, timeouts=LIMITS)
    digest = await ask(registry, login=LOGIN, host=REGISTRY_NAME, client=client)
    await client.aclose()

    assert digest == DIGEST
    assert dialled == [(LOOPBACK, registry.port)] * 2
    assert next(lookups) == "192.0.2.1"


async def test_a_reconnect_is_refused_once_the_policy_no_longer_covers_the_address(
    ask: Ask, servers: Serve, address_policy: Callable[..., None]
) -> None:
    def withdraw(request: Request) -> Answer:
        address_policy()
        return Drop(kept_open(401, b"", {"WWW-Authenticate": 'Basic realm="registry"'}))

    registry = await servers(withdraw)

    with pytest.raises(ManifestCheckFailed) as raised:
        await ask(registry, login=LOGIN)

    assert raised.value.kind is ManifestCheckKind.ADDRESS_REFUSED
    assert len(registry.requests) == 1


async def test_a_registry_that_hangs_up_on_a_reused_connection_is_asked_once_more(
    ask: Ask, servers: Serve
) -> None:
    registry = await servers(answering(digest_reply(), Hangup(), Hangup()))

    await ask(registry, "1")
    with pytest.raises(ManifestCheckFailed) as raised:
        await ask(registry, "2")

    assert raised.value.kind is ManifestCheckKind.PROTOCOL
    assert len(registry.requests) == 3


@pytest.mark.parametrize(
    ("answer", "kind"),
    [
        pytest.param(Stall(), ManifestCheckKind.TIMEOUT, id="stalled"),
        pytest.param(
            kept_open(200, b"", {"X-Pad": "x" * wire.MAX_HEAD_BYTES}),
            ManifestCheckKind.PROTOCOL,
            id="oversized",
        ),
    ],
)
async def test_the_time_and_size_limits_hold_on_a_reused_connection(
    ask: Ask, servers: Serve, answer: Answer, kind: ManifestCheckKind
) -> None:
    registry = await servers(answering(digest_reply(), answer))
    client = ManifestClient(timeouts=IMPATIENT)

    await ask(registry, "1", client=client)
    with pytest.raises(ManifestCheckFailed) as raised:
        await ask(registry, "2", client=client)
    await client.aclose()

    assert raised.value.kind is kind
    assert registry.connections == 1


async def test_tokens_and_secrets_are_neither_logged_nor_shown_by_the_shared_state(
    ask: Ask, servers: Serve, call: CallReuse, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    tokens = await servers(token_service())
    refused = challenge(tokens)
    registry = await servers(answering(refused, digest_reply(), refused, refused))

    await ask(registry, "1", login=LOGIN)
    with pytest.raises(ManifestCheckFailed):
        await ask(registry, "2", login=LOGIN)

    shown = caplog.text + "".join(str(vars(r)) for r in caplog.records) + repr(call.for_set(SET_ID))
    assert TOKEN_PREFIX not in shown
    assert SECRET not in shown


async def test_a_connection_with_bytes_nobody_asked_for_is_not_used_again() -> None:
    quiet, talkative = asyncio.StreamReader(), asyncio.StreamReader()
    talkative.feed_data(b"HTTP/1.1 200 OK")
    writer: Any = SimpleNamespace(is_closing=lambda: False)
    endpoint: Any = None

    assert Connection(endpoint, quiet, writer).usable
    assert not Connection(endpoint, talkative, writer).usable
    quiet.feed_data(b"late")
    assert not Connection(endpoint, quiet, writer).usable
