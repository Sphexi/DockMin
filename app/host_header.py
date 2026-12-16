"""Syntax check of the Host header, shared by the listeners."""

import ipaddress
import re
from collections.abc import Iterable
from typing import Final

MAX_HOST_LENGTH: Final = 253
MAX_PORT_SUFFIX: Final = 6
MAX_PORT: Final = 65535

_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_DNS_HOST = re.compile(rf"(?:{_LABEL}\.)*{_LABEL}\.?")
# Docker service and container names reach a server as Host values and are not DNS names.
_NETWORK_NAME = re.compile(r"(?:[A-Za-z0-9_-]{1,63}\.)*[A-Za-z0-9_-]{1,63}\.?")
_IPV6_HOST = re.compile(r"\[([0-9A-Fa-f:.]{2,45})\]")
_PORT = re.compile(r"[0-9]{1,5}")


def host_values(headers: Iterable[tuple[bytes, bytes]]) -> list[bytes]:
    """Return the value of every Host header of an ASGI header list."""
    return [value for name, value in headers if name == b"host"]


def parse_host(value: bytes, *, container_names: bool = False) -> str | None:
    """Return the host of a `host[:port]` value as written, or None when it is malformed.

    With `container_names`, labels may also hold underscores and begin or end with a hyphen.
    """
    if len(value) > MAX_HOST_LENGTH + MAX_PORT_SUFFIX:
        return None
    try:
        authority = _split_authority(value.decode("ascii"))
    except UnicodeDecodeError:
        return None
    if authority is None:
        return None
    host, port = authority
    if (port is not None and int(port) > MAX_PORT) or len(host) > MAX_HOST_LENGTH:
        return None
    return host if _valid_host(host, _NETWORK_NAME if container_names else _DNS_HOST) else None


def _split_authority(raw: str) -> tuple[str, str | None] | None:
    if raw.startswith("["):
        end = raw.find("]")
        if end == -1:
            return None
        host, rest = raw[: end + 1], raw[end + 1 :]
    else:
        host, separator, port = raw.partition(":")
        rest = separator + port
    if rest in ("", ":"):
        return host, None
    if rest[0] != ":" or not _PORT.fullmatch(rest[1:]):
        return None
    return host, rest[1:]


def _valid_host(host: str, names: re.Pattern[str]) -> bool:
    if host.startswith("["):
        match = _IPV6_HOST.fullmatch(host)
        if match is None:
            return False
        try:
            ipaddress.IPv6Address(match[1])
        except ValueError:
            return False
        return True
    return names.fullmatch(host) is not None
