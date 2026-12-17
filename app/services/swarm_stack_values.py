"""Value parsers for the Compose-to-Swarm translator."""

import hashlib
import ipaddress
import json
import posixpath
import re
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from typing import Any, Final, Literal

from app.services.container_spec import (
    CAPABILITIES,
    DNS_LABEL,
    MAX_COMMAND_CHARS,
    USER_PATTERN,
)
from app.services.service_spec import (
    MAX_CPUS,
    MIN_NANO_CPUS,
)

_ESCAPED_DOLLAR: Final = "$$"
_MAX_NS: Final = 24 * 3600 * 1_000_000_000
_MIN_NS: Final = 1_000_000
_MAX_INT64: Final = 2**63 - 1
_FILE_MODE_MAX: Final = 0o7777
_ALIAS: Final = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9_.-]{0,62}[A-Za-z0-9])?")
_STOP_SIGNAL: Final = re.compile(r"(?:SIG)?[A-Za-z0-9+_-]{1,20}", re.IGNORECASE)
_DNS_OPTION: Final = re.compile(r"[A-Za-z0-9_:.-]{1,128}")
_SEARCH_DOMAIN: Final = re.compile(r"[A-Za-z0-9._-]{1,253}")
_FILE_MODE_TEXT: Final = re.compile(r"(?:0o|0)?[0-7]{1,4}")
_IPAM_DRIVER: Final = re.compile(r"[A-Za-z0-9_.-]{1,64}")
_PLATFORM_PART: Final = re.compile(r"[a-z0-9_]{1,32}")
_SECRET_DRIVER: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}")
_DIGEST_LENGTH: Final = 12
_GO_DURATION: Final = re.compile(r"(?:(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:ns|us|µs|ms|s|m|h))+")
_GO_PART: Final = re.compile(r"([0-9]+(?:\.[0-9]*)?|\.[0-9]+)(ns|us|µs|ms|s|m|h)")
_GO_UNITS: Final[Mapping[str, int]] = {
    "ns": 1,
    "us": 1_000,
    "µs": 1_000,
    "ms": 1_000_000,
    "s": 1_000_000_000,
    "m": 60_000_000_000,
    "h": 3_600_000_000_000,
}
_ULIMITS: Final = frozenset(
    {
        "core",
        "cpu",
        "data",
        "fsize",
        "locks",
        "memlock",
        "msgqueue",
        "nice",
        "nofile",
        "nproc",
        "rss",
        "rtprio",
        "rttime",
        "sigpending",
        "stack",
    }
)


class _Bad(Exception):
    def __init__(self, path: str, message: str, reason: str = "invalid") -> None:
        super().__init__(message)
        self.path = path
        self.message = message
        self.reason = reason


def _parse_go_duration(text: str) -> int | None:
    value = text.strip()
    if value == "0":
        return 0
    if len(value) > 64 or _GO_DURATION.fullmatch(value) is None:
        return None
    total = sum(
        (Decimal(number) * _GO_UNITS[unit] for number, unit in _GO_PART.findall(value)),
        Decimal(0),
    )
    return int(total)


def _plain(text: str) -> str:
    return text.replace(_ESCAPED_DOLLAR, "$")


def _text(value: object, path: str, *, empty: bool = False, limit: int = 4096) -> str:
    if not isinstance(value, str):
        raise _Bad(path, "Must be text.")
    text = _plain(value)
    if "\0" in text:
        raise _Bad(path, "Must not contain a NUL character.")
    if not text and not empty:
        raise _Bad(path, "Must not be empty.")
    if len(text) > limit:
        raise _Bad(path, f"Must be at most {limit} characters.")
    return text


def _integer(value: object, path: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise _Bad(path, f"Must be a whole number from {low} to {high}.")
    return value


def _flag(value: object, path: str) -> bool:
    if not isinstance(value, bool):
        raise _Bad(path, "Must be true or false.")
    return value


def _mapping(value: object, path: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise _Bad(path, "Must be a mapping.")
    return value


def _sequence(value: object, path: str, cap: int) -> list[Any]:
    if not isinstance(value, list | tuple):
        raise _Bad(path, "Must be a list.")
    if len(value) > cap:
        raise _Bad(path, f"At most {cap} entries are allowed.")
    return list(value)


def _duration(value: object, path: str) -> int:
    parsed = _parse_go_duration(value) if isinstance(value, str) else None
    if parsed is None or not (parsed == 0 or _MIN_NS <= parsed <= _MAX_NS):
        raise _Bad(path, "Must be 0 or a duration between 1ms and 24h, such as 30s or 1m30s.")
    return parsed


def _byte_count(value: object, path: str, minimum: int) -> int:
    if isinstance(value, bool):
        raise _Bad(path, "Must be a number of bytes.")
    if isinstance(value, int):
        count = value
    elif isinstance(value, str) and value.isascii() and value.isdigit():
        count = int(value)
    else:
        raise _Bad(path, "Must be a number of bytes.")
    if not minimum <= count <= _MAX_INT64:
        floor = f"{minimum // (1024 * 1024)} MiB" if minimum >= 1024 * 1024 else f"{minimum} byte"
        raise _Bad(path, f"Must be a number of bytes, at least {floor}.")
    return count


def _nano_cpus(value: object, path: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        raise _Bad(path, "Must be a number of CPUs such as 0.5 or 2.")
    try:
        amount = Decimal(repr(value) if isinstance(value, float) else str(value).strip())
    except InvalidOperation:
        raise _Bad(path, "Must be a number of CPUs such as 0.5 or 2.") from None
    if not amount.is_finite():
        raise _Bad(path, "Must be a number of CPUs such as 0.5 or 2.")
    nano = amount * 1_000_000_000
    if nano != nano.to_integral_value():
        raise _Bad(path, "Must be a number of CPUs with at most 9 decimal places.")
    if not MIN_NANO_CPUS <= nano <= MAX_CPUS * 1_000_000_000:
        raise _Bad(path, f"Must be between 0.001 and {MAX_CPUS} CPUs.")
    return int(nano)


def _file_mode(value: object, path: str) -> int:
    if isinstance(value, bool):
        raise _Bad(path, "Must be a file mode such as 0440.")
    if isinstance(value, int):
        if 0 <= value <= _FILE_MODE_MAX:
            return value
    elif isinstance(value, str) and _FILE_MODE_TEXT.fullmatch(value.strip()):
        return int(value.strip().removeprefix("0o"), 8)
    raise _Bad(path, "Must be a file mode such as 0440.")


def _absolute(value: object, path: str, *, root_ok: bool = False) -> str:
    text = _text(value, path)
    if not text.startswith("/") or text.startswith("//") or posixpath.normpath(text) != text:
        raise _Bad(path, "Must be an absolute, normalised path.")
    if text == "/" and not root_ok:
        raise _Bad(path, "Must not be /.")
    return text


def _string_map(
    value: object, path: str, *, cap: int, key: re.Pattern[str], limit: int = 1024
) -> dict[str, str]:
    entries = _mapping(value, path)
    if len(entries) > cap:
        raise _Bad(path, f"At most {cap} entries are allowed.")
    result: dict[str, str] = {}
    for name, content in entries.items():
        if not isinstance(name, str) or key.fullmatch(name) is None:
            raise _Bad(path, "Has a key that is not valid.")
        result[name] = _text(content, f"{path}.{name}", empty=True, limit=limit)
    return result


def _is_external(entry: Mapping[str, Any]) -> bool:
    external = entry.get("external")
    return external is True or (isinstance(external, Mapping) and bool(external))


def _safe(key: object) -> str:
    return key if isinstance(key, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", key) else "<key>"


def _optional_flag(value: object, path: str) -> bool:
    return False if value is None else _flag(value, path)


def _user(value: object, path: str) -> str:
    text = _text(value, path, limit=128)
    if USER_PATTERN.fullmatch(text) is None:
        raise _Bad(path, "Must be a user name or id, optionally with a group.")
    return text


def _working_dir(value: object, path: str) -> str:
    return _absolute(value, path, root_ok=True)


def _hostname(value: object, path: str) -> str:
    text = _text(value, path, limit=63)
    if DNS_LABEL.fullmatch(text) is None:
        raise _Bad(path, "Must be a host name.")
    return text


def _signal(value: object, path: str) -> str:
    text = _text(value, path, limit=24)
    if _STOP_SIGNAL.fullmatch(text) is None:
        raise _Bad(path, "Must be a signal name or number.")
    return text


def _capability(value: object, path: str) -> str:
    name = _text(value, path, limit=64).strip().upper().removeprefix("CAP_")
    if name != "ALL" and name not in CAPABILITIES:
        raise _Bad(path, "Must be Linux capability names such as NET_ADMIN, or ALL.")
    return name


def _address(value: object, path: str) -> str:
    try:
        return str(ipaddress.ip_address(_text(value, path, limit=64).strip()))
    except ValueError:
        raise _Bad(path, "Must be an IP address.") from None


def _search_domain(value: object, path: str) -> str:
    text = _text(value, path, limit=253)
    if _SEARCH_DOMAIN.fullmatch(text) is None:
        raise _Bad(path, "Must be a domain name.")
    return text


def _dns_option(value: object, path: str) -> str:
    text = _text(value, path, limit=128)
    if _DNS_OPTION.fullmatch(text) is None:
        raise _Bad(path, "Must be a resolver option such as ndots:2.")
    return text


def _extra_host(value: object, path: str) -> str:
    text = _text(value, path, limit=512)
    host, separator, address = text.partition("=")
    parts = host.split(".")
    if (
        not separator
        or not host
        or len(host) > 253
        or not all(DNS_LABEL.fullmatch(part) for part in parts)
    ):
        raise _Bad(path, "Must be a host name and an IP address.")
    try:
        literal = str(ipaddress.ip_address(address.strip()))
    except ValueError:
        raise _Bad(path, "The address must be an IPv4 or IPv6 literal.") from None
    return f"{literal} {host}"


def _ulimit(name: object, value: object, path: str) -> dict[str, Any]:
    where = f"{path}.{_safe(name)}"
    if not isinstance(name, str) or name not in _ULIMITS:
        raise _Bad(where, "Is not a known resource limit.")
    if isinstance(value, Mapping):
        soft = _integer(value.get("soft"), f"{where}.soft", -1, _MAX_INT64)
        hard = _integer(value.get("hard"), f"{where}.hard", -1, _MAX_INT64)
    else:
        soft = hard = _integer(value, where, -1, _MAX_INT64)
    return {"Name": name, "Soft": soft, "Hard": hard}


def _health_test(value: object, path: str) -> list[str]:
    words = [_text(item, path, empty=True) for item in _sequence(value, path, 64)]
    if not words:
        raise _Bad(path, "Must not be empty.")
    if sum(len(word) for word in words) > MAX_COMMAND_CHARS:
        raise _Bad(path, f"Must total at most {MAX_COMMAND_CHARS} characters.")
    form = words[0]
    if form == "NONE":
        if len(words) != 1:
            raise _Bad(path, "NONE takes no arguments.")
    elif form not in ("CMD", "CMD-SHELL") or len(words) < 2:
        raise _Bad(path, "Must start with CMD, CMD-SHELL or NONE and give a command.")
    return words


def _alias(value: object, path: str) -> str:
    text = _text(value, path, limit=64)
    if _ALIAS.fullmatch(text) is None:
        raise _Bad(path, "Must be a network alias.")
    return text


def _published(value: object, path: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise _Bad(path, "Must be a single port from 1 to 65535.")
    if isinstance(value, int):
        number = value
    elif isinstance(value, str) and value.isascii() and value.isdigit():
        number = int(value)
    else:
        raise _Bad(path, "Must be a single port from 1 to 65535.")
    if not 1 <= number <= 65535:
        raise _Bad(path, "Must be a single port from 1 to 65535.")
    return number


IPAM_KEYS: Final = frozenset({"Driver", "Config", "Subnet", "Gateway", "IPRange"})


def _ipam(value: object, path: str) -> dict[str, Any]:
    if value is None:
        return {}
    fields = _mapping(value, path)
    built: dict[str, Any] = {}
    driver = fields.get("driver")
    if driver is not None:
        name = _text(driver, f"{path}.driver", limit=64)
        if _IPAM_DRIVER.fullmatch(name) is None:
            raise _Bad(f"{path}.driver", "Must be an address driver name.")
        built["Driver"] = name
    pools: list[dict[str, str]] = []
    for ordinal, pool in enumerate(_sequence(fields.get("config") or [], f"{path}.config", 16)):
        where = f"{path}.config[{ordinal}]"
        entries = _mapping(pool, where)
        entry: dict[str, str] = {}
        try:
            subnet = ipaddress.ip_network(_text(entries.get("subnet"), f"{where}.subnet", limit=64))
        except ValueError:
            raise _Bad(f"{where}.subnet", "Must be a subnet such as 10.20.0.0/24.") from None
        entry["Subnet"] = str(subnet)
        if entries.get("gateway") is not None:
            gateway = _address(entries["gateway"], f"{where}.gateway")
            if ipaddress.ip_address(gateway) not in subnet:
                raise _Bad(f"{where}.gateway", "Must be inside the subnet.")
            entry["Gateway"] = gateway
        if entries.get("ip_range") is not None:
            try:
                pool_range = ipaddress.ip_network(
                    _text(entries["ip_range"], f"{where}.ip_range", limit=64)
                )
            except ValueError:
                raise _Bad(f"{where}.ip_range", "Must be a range such as 10.20.0.0/25.") from None
            if pool_range.version != subnet.version or not pool_range.subnet_of(subnet):  # type: ignore[arg-type]
                raise _Bad(f"{where}.ip_range", "Must be inside the subnet.")
            entry["IPRange"] = str(pool_range)
        pools.append(entry)
    if pools:
        built["Config"] = pools
    return built


def _platform(value: object, path: str) -> dict[str, str]:
    parts = _text(value, path, limit=80).split("/")
    if len(parts) != 2:
        raise _Bad(path, "Must be an operating system and an architecture, such as linux/amd64.")
    if any(_PLATFORM_PART.fullmatch(part) is None for part in parts):
        raise _Bad(path, "The operating system and architecture can use a-z, 0-9 and '_' only.")
    return {"OS": parts[0], "Architecture": parts[1]}


def _templating(value: object, path: str) -> Literal["golang"] | None:
    if value is None:
        return None
    if _text(value, path, limit=16) != "golang":
        raise _Bad(path, "Must be golang.")
    return "golang"


def _secret_driver(value: object, path: str) -> str:
    name = _text(value, path, limit=128)
    if _SECRET_DRIVER.fullmatch(name) is None:
        raise _Bad(path, "Must be a secret driver name.")
    return name


def _suffixed(payload: bytes, templating: str | None) -> str:
    if templating is not None:
        payload += b"\0template:" + templating.encode("ascii")
    return hashlib.sha256(payload).hexdigest()[:_DIGEST_LENGTH]


def config_suffix(data: bytes, templating: str | None) -> str:
    """Return the name suffix of a config: its content, and its templating when set."""
    return _suffixed(data, templating)


def secret_suffix(token: str, templating: str | None) -> str:
    """Return the name suffix of a secret: its value token, and its templating when set."""
    return token if templating is None else _suffixed(token.encode("ascii"), templating)


def driver_suffix(name: str, options: Mapping[str, str], templating: str | None) -> str:
    """Return the name suffix of a driver-backed secret from the driver and its sorted options."""
    encoded = json.dumps([name, sorted(options.items())], separators=(",", ":"))
    return _suffixed(encoded.encode("utf-8"), templating)
