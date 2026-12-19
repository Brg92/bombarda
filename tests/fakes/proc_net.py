# SPDX-License-Identifier: Apache-2.0
"""Synthetic rows of /proc/net/tcp and /proc/net/tcp6, written as the kernel does on this host.

An address is written as 32-bit words, each in the byte order of the host.
"""

import ipaddress
import sys

HEADER = "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt uid ..."
LISTEN = "0A"
ESTABLISHED = "01"


def encode(address: str) -> str:
    """The text the kernel writes for an address, IPv4 or IPv6."""
    raw = ipaddress.ip_address(address).packed
    return "".join(
        f"{int.from_bytes(raw[start : start + 4], sys.byteorder):08X}"
        for start in range(0, len(raw), 4)
    )


def row(address: str, port: int, inode: int, state: str = LISTEN) -> str:
    zero = "0" * len(encode(address))
    return (
        f"   0: {encode(address)}:{port:04X} {zero}:0000 {state} 00000000:00000000 "
        f"00:00000000 00000000 1000 0 {inode} 1"
    )


def table(*rows: str) -> str:
    return "\n".join([HEADER, *rows]) + "\n"
