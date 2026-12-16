"""Connections and bearer tokens shared by the registry requests of one call."""

import asyncio
from dataclasses import dataclass
from typing import Final

from app.registry_client.probe import RegistryLogin, RegistryTarget
from app.registry_client.token_flow import Endpoint

MAX_IDLE_PER_HOST: Final = 4


@dataclass(frozen=True, slots=True, eq=False)
class Connection:
    """An open TLS connection and the pinned endpoint it was made to."""

    endpoint: Endpoint
    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter

    @property
    def usable(self) -> bool:
        """Report whether the peer is still there and has sent nothing nobody asked for."""
        return (
            not self.writer.is_closing() and not self.reader.at_eof() and not _unread(self.reader)
        )

    def abort(self) -> None:
        self.writer.transport.abort()


def _unread(reader: asyncio.StreamReader) -> bool:
    """Report whether received bytes wait to be read; a read that has to wait shows none."""
    peek = reader.read(1)
    try:
        peek.send(None)
    except Exception:
        return True
    finally:
        peek.close()
    return False


class TokenSlot:
    """The bearer token of one repository scope; hold `lock` while a new one is fetched."""

    __slots__ = ("lock", "token")

    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self.token: str | None = None


class Partition:
    """What requests with the same credential set, login and TLS settings may share.

    Once closed it keeps nothing: a connection handed back is dropped and every token slot is new.
    """

    def __init__(self) -> None:
        self._idle: dict[tuple[str, int], list[Connection]] = {}
        self._tokens: dict[tuple[str, int, str], TokenSlot] = {}
        self._closed = False

    def take(self, host: str, port: int) -> Connection | None:
        """Remove and return an idle connection to the host, or None."""
        idle = self._idle.get((host, port), [])
        while idle:
            connection = idle.pop()
            if connection.usable:
                return connection
            connection.abort()
        return None

    def give(self, connection: Connection) -> None:
        """Keep a connection whose last reply was read to its end for a later request."""
        endpoint = connection.endpoint
        idle = self._idle.setdefault((endpoint.host, endpoint.port), [])
        if self._closed or not connection.usable or len(idle) >= MAX_IDLE_PER_HOST:
            connection.abort()
        else:
            idle.append(connection)

    def token_slot(self, endpoint: Endpoint, scope: str) -> TokenSlot:
        """Return the slot of a repository scope at one registry."""
        if self._closed:
            return TokenSlot()
        return self._tokens.setdefault((endpoint.host, endpoint.port, scope), TokenSlot())

    def close(self) -> None:
        """Drop every idle connection and token."""
        self._closed = True
        for idle in self._idle.values():
            for connection in idle:
                connection.abort()
        for slot in self._tokens.values():
            slot.token = None
        self._idle.clear()
        self._tokens.clear()


type _PartitionKey = tuple[int | None, RegistryLogin | None, str, str, bool, str | None, bool]


class CallReuse:
    """The connections and tokens of one call; close it when the call ends."""

    def __init__(self) -> None:
        self._partitions: dict[_PartitionKey, Partition] = {}
        self._closed = False

    def for_set(self, credential_set_id: int | None) -> "SetReuse":
        """Return the view for one credential set; None is an anonymous request."""
        return SetReuse(self, credential_set_id)

    def partition(
        self, credential_set_id: int | None, target: RegistryTarget, login: RegistryLogin | None
    ) -> Partition:
        key = (
            credential_set_id,
            login,
            target.provider,
            target.address,
            target.verify_tls,
            target.ca_bundle,
            target.public_only,
        )
        found = self._partitions.get(key)
        if found is None:
            found = Partition()
            if self._closed:
                found.close()
            else:
                self._partitions[key] = found
        return found

    def close(self) -> None:
        """Drop everything; a request still running finishes without sharing anything."""
        self._closed = True
        for partition in self._partitions.values():
            partition.close()
        self._partitions.clear()


@dataclass(frozen=True, slots=True)
class SetReuse:
    """What a digest check may share with the others of its call under the same credential set."""

    call: CallReuse
    credential_set_id: int | None

    def partition(self, target: RegistryTarget, login: RegistryLogin | None) -> Partition:
        return self.call.partition(self.credential_set_id, target, login)


__all__: Final = [
    "MAX_IDLE_PER_HOST",
    "CallReuse",
    "Connection",
    "Partition",
    "SetReuse",
    "TokenSlot",
]
