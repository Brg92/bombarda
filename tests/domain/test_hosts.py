# SPDX-License-Identifier: Apache-2.0
"""Which host names mean this machine."""

import ipaddress

import pytest
from hypothesis import given
from hypothesis import strategies as st

from bombarda.domain.hosts import is_loopback


@pytest.mark.parametrize(
    ("host", "loopback"),
    [
        ("localhost", True),
        ("127.0.0.1", True),
        ("127.1.2.3", True),
        ("::1", True),
        ("[::1]", True),
        ("0.0.0.0", False),
        ("::ffff:127.0.0.1", False),
        ("192.0.2.1", False),
        ("localhost.example.test", False),
        ("127.0.0.1.example.test", False),
        ("x", False),
        ("", False),
    ],
)
def test_knows_the_loopback_hosts(host: str, loopback: bool) -> None:
    assert is_loopback(host) is loopback


@given(st.ip_addresses(v=4))
def test_an_ipv4_address_is_loopback_only_in_127(address: ipaddress.IPv4Address) -> None:
    assert is_loopback(str(address)) is (address.packed[0] == 127)
