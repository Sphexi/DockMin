"""The key a client address is counted under."""

import ipaddress
from typing import Final

IPV6_PREFIX_BITS: Final = 64


def bucket_key(address: str) -> str:
    """Return the key an address is counted under: an IPv6 address by its /64, others as given."""
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return address
    if isinstance(parsed, ipaddress.IPv6Address):
        if parsed.ipv4_mapped is not None:
            return str(parsed.ipv4_mapped)
        return str(ipaddress.ip_network((parsed, IPV6_PREFIX_BITS), strict=False))
    return str(parsed)
