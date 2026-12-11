# SPDX-License-Identifier: Apache-2.0
"""Which host names mean this machine."""

import ipaddress


def is_loopback(host: str) -> bool:
    """Whether `host`, a name or an address, is this machine: `localhost`, 127/8 or `::1`."""
    name = host.removeprefix("[").removesuffix("]")
    if name == "localhost":
        return True
    try:
        address = ipaddress.ip_address(name)
    except ValueError:
        return False
    # Not `is_loopback` alone: some Python versions also give it to `::ffff:127.0.0.1`.
    if isinstance(address, ipaddress.IPv6Address):
        return address == ipaddress.IPv6Address("::1")
    return address.is_loopback
